"""Build the Cloud Shell upload from an explicit list of deployment files."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
package = root / "src/glaslab"
metadata = (root / "pyproject.toml").read_text(encoding="utf-8")
match = re.search(r'^version\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"$', metadata, re.MULTILINE)
if not match:
    raise ValueError("Expected a project version in major.minor.patch format.")
archive = root / f"dist/glaslab-public-v{match[1]}.zip"
archive.parent.mkdir(exist_ok=True)
files = [
    ".dockerignore",
    ".gcloudignore",
    "Dockerfile",
    "README.md",
    "cloud-requirements.txt",
    "docs/api.md",
    "docs/cloud-run.md",
    "pyproject.toml",
    "scripts/cloud-run.sh",
    "scripts/package-cloud.py",
    *(p.relative_to(root) for p in sorted((root / "tests").glob("*.py"))),
    "src/glaslab/models.json",
    *(p.relative_to(root) for p in sorted(package.glob("samples/*.mp3"))),
    *(p.relative_to(root) for p in sorted(package.glob("*.py"))),
]
with TemporaryDirectory(dir=archive.parent) as tmp:
    staged = Path(tmp) / archive.name
    with ZipFile(staged, "w", ZIP_DEFLATED) as output:
        for name in files:
            output.write(root / name, name)
    with ZipFile(staged) as check:
        if check.testzip() is not None:
            raise RuntimeError("Повреден ZIP архив.")
    staged.replace(archive)
print(archive)
