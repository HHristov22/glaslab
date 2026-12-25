"""Fetch pinned assets and compile the missing extension for the Piper wheel."""

import hashlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "private/base"
REVISION = "26e71a442ade46b3d7d947aa35b11b531db9b3a4"
SOURCE = f"https://huggingface.co/datasets/rhasspy/piper-checkpoints/resolve/{REVISION}/bg/bg_BG/dimitar/medium"
WEIGHTS = "034dbb71521c8bd2943133ff8b8f70d32cd659ddfa332871088a3551e06bfb6a"
CONFIG = "83ecdc956e61abaa0231f9452f5e5c2ef9981806908d5a5d117377156f27e331"
CORE = "https://raw.githubusercontent.com/OHF-Voice/piper1-gpl/d38c23a6bfcd8f35341a01f44136883a622402bd/src/piper_tts/train/vits/monotonic_align/core.pyx"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(path, expected):
    if digest(path) != expected:
        raise ValueError(f"SHA256 mismatch for {path.name}")


def fetch(url, path, expected, size=None):
    if path.exists():
        verify(path, expected)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        dest = Path(temp) / "download"
        curl = ["curl", "-fsSL", "--retry", "4"]
        if size:

            def chunk(offset):
                part = Path(temp) / str(offset)
                end = min(offset + 9999999, size - 1)
                subprocess.run(
                    [*curl, "--range", f"{offset}-{end}", url, "-o", part], check=True
                )
                if part.stat().st_size != end - offset + 1:
                    raise ValueError("Incomplete checkpoint download")
                return part

            with ThreadPoolExecutor(6) as pool, dest.open("wb") as stream:
                for part in pool.map(chunk, range(0, size, 10000000)):
                    with part.open("rb") as src:
                        shutil.copyfileobj(src, stream)
        else:
            subprocess.run([*curl, url, "-o", dest], check=True)
        verify(dest, expected)
        dest.replace(path)


def build():
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Run in the dedicated ML environment")
    package = (
        Path(sysconfig.get_path("purelib"))
        / "piper_tts/train/vits/monotonic_align/monotonic_align"
    )
    package.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "core.pyx"
        fetch(
            CORE,
            source,
            "79c45161d0e9cba9a1c97b644260885f79eac5d0e982e427c7157a9b1e2e1673",
        )
        subprocess.run(
            [Path(sys.executable).parent / "cythonize", "-i", "core.pyx"],
            check=True,
            cwd=temp,
        )
        shutil.copy(next(Path(temp).glob("core*.so")), package)


if __name__ == "__main__":
    build()
    if "--extension-only" not in sys.argv:
        fetch(
            f"{SOURCE}/MODEL_CARD",
            BASE / "training-model-card",
            "88fd2a9181a24bb4dbd21b76e2f8aad9eafb43fd1d78cd1ef4a5bbd0ac2eb6f8",
        )
        fetch(f"{SOURCE}/config.json", BASE / "config.json", CONFIG)
        fetch(
            f"{SOURCE}/epoch%3D1999-step%3D132000.ckpt",
            BASE / "base.ckpt",
            WEIGHTS,
            849329588,
        )
