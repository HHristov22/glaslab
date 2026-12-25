"""Fetch only the assets pinned in the installed distribution."""

import hashlib
import json
import os
import shutil
import ssl
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

import certifi

MANIFEST = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))


def cache_directory(directory=None):
    if directory is None:
        directory = os.getenv("GLASLAB_CACHE_DIR")
    # An editable installation can reuse the original server cache.
    source = Path(__file__).resolve().parents[1]
    if directory is None and source.name == "src" and (source.parent / "models").is_dir():
        directory = source.parent / "models"
    if directory is None:
        directory = Path.home() / ".cache" / "glaslab" / "models"
    return Path(directory).expanduser().resolve()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _download(url, dest):
    context = ssl.create_default_context(cafile=certifi.where())
    for attempt in range(3):
        try:
            with urlopen(url, timeout=90, context=context) as response, dest.open("wb") as stream:
                if not response.url.startswith("https://"):
                    raise RuntimeError("Невалиден адрес за изтегляне.")
                shutil.copyfileobj(response, stream, length=1024**2)
            return
        except OSError:
            if attempt == 2:
                raise RuntimeError("Изтеглянето на ресурсите за гласа не успя.") from None


def _install(entry, root, offline):
    target = root / entry["path"]
    if target.is_file() and digest(target) == entry["sha256"]:
        return target
    if offline:
        raise RuntimeError(f"Липсващ или повреден файл: {target}. Изпълни glaslab download онлайн.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        download = Path(tmp) / "download"
        _download(entry["url"], download)
        if digest(download) != entry["sha256"]:
            raise RuntimeError(f"Невалидна контролна сума: {target.name}")
        download.replace(target)
    return target


def ensure_model(name, root, offline=False):
    entries = [e for e in MANIFEST if e["path"].startswith(name + "/")]
    if not entries:
        raise ValueError("Непознат гласов ресурс.")
    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(lambda entry: _install(entry, root, offline), entries))
