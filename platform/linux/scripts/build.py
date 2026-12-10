"""Build and smoke-test an Ubuntu x86-64 standalone archive with Nuitka."""

import importlib.metadata
import json
import platform
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

from build_engine import build_engine
from smoke_test import smoke_test

PROJECT = Path(__file__).resolve().parents[1]
#: Where Debian and Ubuntu's fonts-dejavu-core package puts the font that
#: draws PDF text whose own font is not embedded. The build copies it into
#: the app, so the archive does not depend on the target's font packages.
FALLBACK_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def compiler_arguments(fallback_font: Path = FALLBACK_FONT) -> list[str]:
    """Bundle the icon, the fallback font and the required runtime modules.

    - The PDF and OCR engine is one compiled module in site-packages, put
      there by `build_engine.py`; naming it makes a missing module a build
      error instead of a broken app.
    """
    return [
        sys.executable, "-m", "nuitka", "--mode=standalone",
        "--enable-plugin=pyside6", "--include-qt-plugins=sensible",
        "--include-module=keyring.backends.SecretService",
        "--include-module=plain_open_pdf_engine",
        "--include-data-files=plain_open_pdf/assets/plain_open_pdf.png=plain_open_pdf/assets/plain_open_pdf.png",
        f"--include-data-files={fallback_font.as_posix()}=plain_open_pdf/assets/fonts/{fallback_font.name}",
        "--output-dir=build/nuitka", "--output-filename=plain-open-pdf",
        "--report=build/compilation-report.xml", "--jobs=2", "--lto=no",
        "--assume-yes-for-downloads", "plain_open_pdf/main.py",
    ]


def package_archive(dist: Path, version: str) -> Path:
    """Archive the validated payload, retaining executable permissions."""
    name = f"plain-open-pdf-{version}-linux-x86_64"
    output = PROJECT / "build" / f"{name}.tar.gz"
    build_info = PROJECT / "build/build-info.json"
    build_info.write_text(json.dumps({
        "version": version,
        "python": platform.python_version(),
        "target": "Ubuntu 24.04 x86-64",
        "pdf_engine": "plain_open_pdf_engine (this repository, MIT)",
        "dependencies": {
            package: importlib.metadata.version(package)
            for package in ("Nuitka", "PySide6", "keyring", "SecretStorage")
        },
    }, indent=2) + "\n", encoding="utf-8")
    with tarfile.open(output, "w:gz") as archive:
        archive.add(dist, arcname=name)
        for path, target in (
            (PROJECT.parents[1] / "LICENSE", "LICENSE"),
            (PROJECT / "README.md", "README.md"),
            (PROJECT / "THIRD_PARTY.md", "THIRD_PARTY.md"),
            (PROJECT / "assets/com.plaintxtoffice.PlainOpenPDF.desktop",
             "com.plaintxtoffice.PlainOpenPDF.desktop"),
            (build_info, "build-info.json"),
        ):
            archive.add(path, arcname=f"{name}/{target}")
    return output


def main() -> None:
    """Fail before compilation on unsupported build hosts."""
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise SystemExit("Build on an x86-64 Linux host, such as ubuntu-24.04.")
    if not FALLBACK_FONT.is_file():
        raise SystemExit(
            f"{FALLBACK_FONT} is missing; install fonts-dejavu-core.",
        )
    metadata = tomllib.loads((PROJECT / "pyproject.toml").read_text("utf-8"))
    (PROJECT / "build").mkdir(exist_ok=True)
    # Build the engine into this interpreter, where Nuitka finds it.
    build_engine()
    subprocess.run(compiler_arguments(), cwd=PROJECT, check=True)
    dist = PROJECT / "build/nuitka/main.dist"
    executable = dist / "plain-open-pdf"
    if not executable.is_file():
        raise RuntimeError(f"Nuitka did not create {executable}")
    smoke_test([str(executable)])
    print(package_archive(dist, metadata["project"]["version"]))


if __name__ == "__main__":
    main()
