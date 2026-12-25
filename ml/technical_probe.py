"""Reproduce the isolated CC0 test, pause after one update, then resume."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from setup_ml import BASE, digest, fetch

SAMPLE = "https://raw.githubusercontent.com/OHF-Voice/voice-datasets/master/bg_BG/dimitar/0000000001.mp3"
CHECKSUM = "d8820a7dacbde7dc152b6c2c6d1c5978f02bbb127875ba2ebacaf3fb001d11d0"
TRANSCRIPT = "Рискът от изгаряне е голям, а е доказано, че най-рисков фактор за рак на кожата са изгарянията в детската възраст."


def dataset(folder):
    folder.mkdir(exist_ok=True)
    (folder / "wav").mkdir(exist_ok=True)
    fetch(SAMPLE, folder / "1.mp3", CHECKSUM)
    audio = folder / "wav/1.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-i",
            folder / "1.mp3",
            "-ac",
            "1",
            "-ar",
            "22050",
            audio,
        ],
        check=True,
    )
    csv = folder / "metadata.csv"
    csv.write_text(f"1|{TRANSCRIPT}\n")
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "origin": SAMPLE,
                "license": "CC0",
                "voice": "dimitar_probe",
                "metadata_sha256": digest(csv),
                "records": [{"id": "1", "split": "train", "sha256": digest(audio)}],
            }
        )
    )


if __name__ == "__main__":
    device, base = sys.argv[1:]
    run = Path(tempfile.mkdtemp(prefix=f"probe-{device}-{base}-", dir=BASE.parent))
    print(run, flush=True)
    dataset(run / "data")
    (run / "config.json").write_text(
        json.dumps(
            {
                "dataset": str(run / "data"),
                "epochs": 2,
                "device": device,
                "base": base,
                "batch_size": 1,
            }
        )
    )
    (run / "STOP").touch()
    command = [sys.executable, "-m", "engine", run]
    subprocess.run(command, check=True)
    first = json.loads((run / "progress.json").read_text())
    print(first, flush=True)
    assert first["step"] == 1 and first["status"] == "stopped"
    (run / "STOP").unlink()
    subprocess.run(command, check=True)
    final = json.loads((run / "progress.json").read_text())
    print(final, flush=True)
    assert final["step"] == 2 and final["status"] == "completed"
    print(json.loads((run / "export/manifest.json").read_text())["cpu_test"])
