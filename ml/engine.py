"""One private, single-speaker Piper run. Invoked by the local worker."""

import csv
import hashlib
import json
import logging
import math
import os
import random
import re
import resource
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] = "1"

import torch
from piper_tts.phoneme_ids import DEFAULT_PHONEME_ID_MAP
from piper_tts.train.vits.dataset import UtteranceCollate, VitsDataModule
from piper_tts.train.vits.lightning import VitsModel
from setup_ml import BASE, CONFIG, REVISION, WEIGHTS, digest, verify

SEED = 316
PACKAGES = ("piper-tts", "torch", "lightning", "onnx", "onnxruntime")


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    temp.replace(path)


def fingerprint(config):
    dataset = Path(config["dataset"])
    csv_path = dataset / "metadata.csv"
    manifest_path = dataset / "manifest.json"
    if "manifest_sha256" in config:
        verify(manifest_path, config["manifest_sha256"])
    manifest = json.loads(manifest_path.read_text())
    if manifest["voice"] != config.get("voice_id", manifest["voice"]):
        raise ValueError("Wrong speaker")
    verify(csv_path, manifest["metadata_sha256"])
    train = {r["id"]: r["sha256"] for r in manifest["records"] if r["split"] == "train"}
    hasher = hashlib.sha256(csv_path.read_bytes())
    ids = set()
    with csv_path.open(newline="") as stream:
        for name, text in csv.reader(stream, delimiter="|"):
            if (
                not re.fullmatch(r"[a-zA-Z0-9_-]+", name)
                or name in ids
                or name not in train
                or not text.strip()
            ):
                raise ValueError("Invalid training metadata")
            ids.add(name)
            verify(dataset / "wav" / f"{name}.wav", train[name])
            hasher.update(bytes.fromhex(train[name]))
    if not ids or train.keys() != ids:
        raise ValueError("Empty or inconsistent training split")
    return hasher.hexdigest(), len(ids)


def prepare(run, config, expected):
    dataset = Path(config["dataset"])
    module = VitsDataModule(
        csv_path=dataset / "metadata.csv",
        cache_dir=run / "cache",
        audio_dir=dataset / "wav",
        voice_name=run.name,
        espeak_voice="bg",
        config_path=run / "piper.json",
        batch_size=config["batch_size"],
        num_workers=0,
        validation_split=0,
        num_test_examples=0,
        trim_silence=False,
    )
    module.prepare_data()
    module.setup("fit")
    if len(module.train_dataset) != expected:
        raise ValueError("Piper could not load every clip")
    return module.train_dataset


def warm_start(model):
    verify(BASE / "config.json", CONFIG)
    config = json.loads((BASE / "config.json").read_text())
    if (
        config["phoneme_id_map"] != DEFAULT_PHONEME_ID_MAP
        or config["audio"]["sample_rate"] != 22050
        or config["espeak"]["voice"] != "bg"
        or config["num_symbols"] != 256
        or config["num_speakers"] != 1
    ):
        raise ValueError("Incompatible phoneme map or audio configuration")
    path = BASE / "base.ckpt"
    verify(path, WEIGHTS)
    if path.stat().st_size != 849329588:
        raise ValueError("Invalid checkpoint size")
    # Never call the upstream warmstart helper, which requests unrestricted pickle.
    weights = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    model.load_state_dict(weights["state_dict"], strict=True)


def save(run, signature, model, optimizers, schedulers, stats):
    temp = run / "pending.ckpt"
    torch.save(
        {
            "signature": signature,
            "state_dict": model.state_dict(),
            "optimizers": [o.state_dict() for o in optimizers],
            "schedulers": [s.state_dict() for s in schedulers],
            "hyper_parameters": dict(model.hparams),
            "pytorch-lightning_version": version("lightning"),
            "stats": stats,
        },
        temp,
    )
    temp.replace(run / "last.ckpt")


def restore(run, signature, model, optimizers, schedulers):
    saved = torch.load(
        run / "last.ckpt", map_location="cpu", weights_only=True, mmap=True
    )
    if saved["signature"] != signature:
        raise ValueError("Run or dataset changed")
    model.load_state_dict(saved["state_dict"], strict=True)
    for targets, key in ((optimizers, "optimizers"), (schedulers, "schedulers")):
        for target, state in zip(targets, saved[key], strict=True):
            target.load_state_dict(state)
    return saved["stats"]


def step(model, optimizers, batch):
    for name, tensor in vars(batch).items():
        if tensor is not None:
            setattr(batch, name, tensor.to(model.device))
    if (batch.phoneme_lengths > batch.spectrogram_lengths).any():
        raise ValueError("Audio too short for transcript")
    loss_g, loss_d, metrics = model._compute_loss(batch)
    for opt, loss in zip(optimizers, (loss_g, loss_d), strict=True):
        if not loss.isfinite():
            raise ValueError("Non-finite training loss")
        opt.zero_grad()
        loss.backward()
        opt.step()
    return {
        "loss": loss_g.item(),
        "loss_d": loss_d.item(),
        "mel": metrics["mel"].item(),
    }


def train(run, config, signature, count, started):
    device = config["device"]
    batch_size = config["batch_size"]
    epochs = config["epochs"]
    if device not in ("mps", "cpu", "cuda") or config["base"] not in (
        "dimitar",
        "scratch",
    ):
        raise ValueError("Unsupported training option")
    if epochs < 1 or batch_size < 1:
        raise ValueError("Invalid training schedule")
    torch.manual_seed(SEED)
    data = prepare(run, config, count)
    warm = config["base"] == "dimitar"
    decay = 0.05 ** (1 / epochs)
    model = VitsModel(
        batch_size=batch_size,
        use_mrd=True,
        use_sdp=True,
        mos_metric=None,
        learning_rate=2e-5 if warm else 2e-4,
        learning_rate_d=1e-5 if warm else 1e-4,
        lr_decay=decay,
        lr_decay_d=decay,
    )
    resume = (run / "last.ckpt").exists()
    if warm and not resume:
        warm_start(model)
    model.to(device).train()
    optimizers, schedulers = model.configure_optimizers()
    stats = (
        restore(run, signature, model, optimizers, schedulers)
        if resume
        else {"step": 0, "seconds": 0}
    )
    previous = stats["seconds"]
    batches = math.ceil(count / batch_size)
    collate = UtteranceCollate(False, 8192)
    for epoch in range(stats["step"] // batches, epochs):
        order = list(range(count))
        random.Random(SEED + epoch).shuffle(order)
        for i in range(stats["step"] % batches, batches):
            torch.manual_seed(SEED + stats["step"])
            indices = order[i * batch_size : (i + 1) * batch_size]
            metrics = step(model, optimizers, collate([data[j] for j in indices]))
            if i + 1 == batches:
                for scheduler in schedulers:
                    scheduler.step()
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            rss *= 1 if sys.platform == "darwin" else 1024
            if device == "mps":
                stats["mps_driver_bytes"] = torch.mps.driver_allocated_memory()
            elif device == "cuda":
                stats["cuda_peak_bytes"] = torch.cuda.max_memory_allocated()
            stats.update(
                metrics,
                step=stats["step"] + 1,
                epoch=epoch + 1,
                status="training",
                seconds=previous + time.monotonic() - started,
                max_rss_bytes=max(rss, stats.get("max_rss_bytes", 0)),
            )
            stop = (run / "STOP").exists()
            if stop or stats["step"] % 100 == 0 or stats["step"] == epochs * batches:
                stats.update(checkpoint="last.ckpt", checkpoint_step=stats["step"])
                save(run, signature, model, optimizers, schedulers, stats)
            if stop:
                stats["status"] = "stopped"
            write(run / "progress.json", stats)
            if stop:
                return None
    return stats


def export(run, signature, stats):
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        output = Path(tmp) / "candidate"
        output.mkdir()
        onnx = output / "model.onnx"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "piper_tts.train.export_onnx",
                "--checkpoint",
                run / "last.ckpt",
                "--output-file",
                onnx,
            ],
            check=True,
        )
        config = json.loads((run / "piper.json").read_text())
        if signature["base_sha256"]:
            verify(BASE / "config.json", CONFIG)
            config["inference"] = json.loads((BASE / "config.json").read_text())[
                "inference"
            ]
        write(output / "model.onnx.json", config)
        probe = subprocess.check_output(
            [sys.executable, "-m", "validate_onnx", onnx], timeout=120
        )
        write(
            output / "manifest.json",
            {
                "signature": signature,
                "run": run.name,
                "metrics": {**stats, "status": "completed"},
                "training": {
                    k: v
                    for k, v in json.loads((run / "config.json").read_text()).items()
                    if k
                    in {
                        "voice_id",
                        "dataset_id",
                        "manifest_sha256",
                        "base",
                        "device",
                        "batch_size",
                        "epochs",
                    }
                },
                "cpu_test": json.loads(probe),
                "checkpoint_sha256": digest(run / "last.ckpt"),
                "files": {p.name: digest(p) for p in output.iterdir()},
            },
        )
        output.rename(run / "export")


def main(run):
    started = time.monotonic()
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    torch.set_num_threads(min(os.cpu_count() or 1, 6))
    config = json.loads((run / "config.json").read_text())
    dataset_hash, count = fingerprint(config)
    signature = {
        "dataset_sha256": dataset_hash,
        "clips": count,
        "seed": SEED,
        "config_sha256": digest(run / "config.json"),
        "versions": {package: version(package) for package in PACKAGES},
        "base_sha256": WEIGHTS if config["base"] == "dimitar" else None,
        "base_revision": REVISION if config["base"] == "dimitar" else None,
    }
    record = run / "signature.json"
    if record.exists() and json.loads(record.read_text()) != signature:
        raise ValueError("Run input has changed")
    write(record, signature)
    if (run / "export").exists():
        manifest = json.loads((run / "export/manifest.json").read_text())
        if manifest["signature"] != signature:
            raise ValueError("Export does not match run")
        stats = manifest["metrics"]
        for filename, expected in manifest["files"].items():
            verify(run / "export" / filename, expected)
    else:
        stats = train(run, config, signature, count, started)
        if stats is None:
            return
        stats["status"] = "exporting"
        write(run / "progress.json", stats)
        export(run, signature, stats)
    stats["status"] = "completed"
    write(run / "progress.json", stats)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
