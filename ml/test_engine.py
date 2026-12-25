import json

import pytest
from engine import fingerprint, write
from setup_ml import digest, verify


def test_reject_altered_or_held_out_data(tmp_path):
    wav = tmp_path / "wav"
    wav.mkdir()
    audio = wav / "clip.wav"
    audio.write_bytes(b"fixture")
    csv = tmp_path / "metadata.csv"
    csv.write_text("clip|Hello\n")
    manifest = tmp_path / "manifest.json"
    data = {
        "voice": "sample",
        "metadata_sha256": digest(csv),
        "records": [{"id": "clip", "split": "train", "sha256": digest(audio)}],
    }
    write(manifest, data)
    config = {
        "dataset": str(tmp_path),
        "voice_id": "sample",
        "manifest_sha256": digest(manifest),
    }
    assert fingerprint(config)[1] == 1
    data["records"][0]["split"] = "test"
    write(manifest, data)
    with pytest.raises(ValueError):
        fingerprint(config)
    config.update(manifest_sha256=digest(manifest))
    with pytest.raises((KeyError, ValueError)):
        fingerprint(config)
    data["records"][0]["split"] = "train"
    write(manifest, data)
    config.update(manifest_sha256=digest(manifest))
    audio.write_bytes(b"changed")
    with pytest.raises(ValueError):
        fingerprint(config)


def test_wrong_hash_refused(tmp_path):
    target = tmp_path / "model.ckpt"
    target.write_bytes(b"fixture")
    with pytest.raises(ValueError):
        verify(target, "0" * 64)


def test_atomic_status(tmp_path):
    path = tmp_path / "progress.json"
    write(path, {"step": 1})
    with pytest.raises(ValueError):
        write(path, {"loss": float("nan")})
    assert json.loads(path.read_text()) == {"step": 1}
