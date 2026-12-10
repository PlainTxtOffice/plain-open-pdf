"""Build the PDF and OCR engine's Python module into this interpreter.

The engine is the project's own Rust code. Its sources are shared by every
platform and live under ``platform/windows/``; this script compiles them
for the machine it runs on and installs the result where the app, its tests
and Nuitka import it. It needs the Rust toolchain (https://rustup.rs).

Run it with the interpreter that will import the module::

    .venv/bin/python scripts/build_engine.py
"""

import argparse
import os
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
#: The crate that wraps both engines as the ``plain_open_pdf_engine`` module.
MANIFEST = PROJECT.parent / "windows/plain_open_pdf_engine/python/Cargo.toml"
#: Compiler output stays in this project's git-ignored build folder, apart
#: from the Windows and macOS builds of the same crates.
TARGET_DIR = PROJECT / "build/engine-target"
MODULE = "plain_open_pdf_engine"
_CRATE = "plain_open_pdf_engine_python"


def built_library_name(platform: str = sys.platform) -> str:
    """Return the file name cargo gives the compiled library."""
    if platform == "win32":
        return f"{_CRATE}.dll"
    if platform == "darwin":
        return f"lib{_CRATE}.dylib"
    return f"lib{_CRATE}.so"


def installed_module_name(platform: str = sys.platform) -> str:
    """Return the file name Python imports the module from.

    - The module uses Python's stable ABI, so one build serves every
      supported Python version; ``.abi3.so`` says so on Linux and macOS.
    """
    return f"{MODULE}.pyd" if platform == "win32" else f"{MODULE}.abi3.so"


def cargo_arguments(*, offline: bool = False) -> list[str]:
    """Return the cargo command that builds the release library."""
    arguments = [
        "cargo", "build", "--release",
        "--manifest-path", str(MANIFEST),
        "--target-dir", str(TARGET_DIR),
    ]
    if offline:
        arguments.append("--offline")
    return arguments


def install_module(built: Path, installed: Path) -> None:
    """Put the built library in place without touching a copy in use.

    - The new file is written beside the old one and then swapped in, so a
      process that already imported the module, such as `build.py`, keeps
      its own copy. Overwriting the file in place changed the code under a
      running process and crashed the first hosted build.
    """
    staged = installed.with_name(f"{installed.name}.new")
    shutil.copyfile(built, staged)
    os.replace(staged, installed)


def build_engine(*, offline: bool = False) -> Path:
    """Compile the module, install it, and check that it imports."""
    if shutil.which("cargo") is None:
        raise SystemExit(
            "cargo was not found. Install the Rust toolchain from "
            "https://rustup.rs.",
        )
    # PyO3 builds against the interpreter that will import the module.
    environment = {**os.environ, "PYO3_PYTHON": sys.executable}
    subprocess.run(cargo_arguments(offline=offline), env=environment, check=True)
    built = TARGET_DIR / "release" / built_library_name()
    installed = Path(sysconfig.get_paths()["platlib"]) / installed_module_name()
    install_module(built, installed)
    subprocess.run(
        [sys.executable, "-c",
         f"import {MODULE}; print('Installed', {MODULE}.__file__)"],
        check=True,
    )
    return installed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--offline", action="store_true",
        help="Build without network access, from crates already downloaded.",
    )
    build_engine(offline=parser.parse_args().offline)
