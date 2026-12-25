"""Load verified synthesis packages privately without installing wheels into the user's environment."""

import importlib.util
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from threading import Lock

from .downloader import MANIFEST, digest

_lock = Lock()
_runtime = None


def _package(name, folder):
    key = f"glaslab._{name}"
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, folder / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(key, None)
            raise
    return sys.modules[key]


def load_runtime(name, root, files):
    global _runtime
    with _lock:
        if _runtime is None:
            _runtime = tempfile.TemporaryDirectory(prefix="glaslab-")
        folder = Path(_runtime.name)
        if not (folder / name).exists():
            expected = {root / e["path"]: e["sha256"] for e in MANIFEST}
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                stage = Path(tmp) / "code"
                stage.mkdir()
                for path in files:
                    if path.suffix != ".whl":
                        continue
                    local = Path(tmp) / path.name
                    shutil.copyfile(path, local)
                    if digest(local) != expected[path]:
                        raise RuntimeError("Невалиден файл за синтез.")
                    with zipfile.ZipFile(local) as z:
                        z.extractall(stage)
                stage.rename(folder / name)
        return _package(name, folder / name / name)
