"""Write `core/assets/NOTICES.txt`, the licence notices both tablet apps show.

Run from anywhere with `python platform/tablet_core/scripts/make_notices.py`
after a change to the core's dependencies, the fallback font or the engine's
font metrics, and commit the result. `--check` writes nothing and exits 1
when the file is missing or out of date.

The crates listed are the ones compiled into the libraries the apps ship
(`cargo tree` without build and proc-macro dependencies), for the Android and
the iPad targets together. Cargo must have downloaded them already, which any
build of the core does.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parent.parent
REPOSITORY = WORKSPACE.parent.parent
ENGINE = REPOSITORY / "platform" / "windows" / "plain_open_pdf_engine"
OUTPUT = WORKSPACE / "core" / "assets" / "NOTICES.txt"
SHIPPED = (
    ("plain_open_pdf_core_jni", "aarch64-linux-android"),
    ("plain_open_pdf_core_c", "aarch64-apple-ios"),
)
# The first of these found in a crate is the text shown for it. Where a crate
# offers a choice of licences, the apps take MIT.
LICENCE_FILES = ("LICENSE-MIT", "LICENSE", "LICENSE.txt", "COPYRIGHT-RUST.txt")
RULE = "-" * 72


def run(*command: str) -> str:
    return subprocess.run(
        command, cwd=WORKSPACE, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


def shipped_crates() -> set[tuple[str, str]]:
    """Name and version of every crate compiled into a shipped library."""
    found: set[tuple[str, str]] = set()
    for package, target in SHIPPED:
        listing = run(
            "cargo", "tree", "--locked", "-p", package, "--target", target,
            "-e", "normal,no-proc-macro", "--prefix", "none", "--format", "{p}",
        )
        for line in listing.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                found.add((parts[0], parts[1].removeprefix("v")))
    return found


def third_party() -> list[dict]:
    """Cargo's facts about the shipped crates that come from crates.io."""
    metadata = json.loads(run("cargo", "metadata", "--locked", "--format-version", "1"))
    wanted = shipped_crates()
    crates = [
        package
        for package in metadata["packages"]
        if package["source"] and (package["name"], package["version"]) in wanted
    ]
    return sorted(crates, key=lambda package: (package["name"], package["version"]))


def licence_text(crate: dict) -> str:
    folder = Path(crate["manifest_path"]).parent
    for name in LICENCE_FILES:
        if (folder / name).is_file():
            return read(folder / name)
    raise SystemExit(f"no licence file found for {crate['name']} in {folder}")


def read(path: Path) -> str:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in text.strip("\n").split("\n"))


def font_metrics_notice() -> str:
    """The notice at the top of the engine's standard font metrics."""
    lines = []
    for line in read(ENGINE / "src" / "font" / "standard_metrics.rs").split("\n"):
        if not line.startswith("//!"):
            break
        lines.append(line[3:].removeprefix(" "))
    return "\n".join(lines).strip("\n")


def rust_library_notice() -> str:
    sysroot = Path(run("rustc", "--print", "sysroot").strip())
    return read(sysroot / "share" / "doc" / "rust" / "licenses" / "MIT.txt")


def section(title: str, about: str, text: str) -> str:
    return f"{RULE}\n{title}\n{about}\n{RULE}\n\n{text}\n"


def notices() -> str:
    parts = [
        "PlainOpenPDF Licence Notices\n\n"
        "PlainOpenPDF is open source under the MIT License. It reads, draws and\n"
        "recognizes PDFs with its own engines, and includes the works below.\n",
        section("PlainOpenPDF", "MIT License", read(REPOSITORY / "LICENSE")),
        section(
            "DejaVu Sans",
            "The font used for text whose own font is missing from a PDF.",
            read(WORKSPACE / "core" / "assets" / "DejaVuSans-LICENSE.txt"),
        ),
        section(
            "Adobe Core 14 Font Metrics",
            "Glyph widths of the 14 standard PDF fonts.",
            font_metrics_notice(),
        ),
        section(
            "Rust Standard Library",
            "MIT OR Apache-2.0, used under MIT. Copyright (c) The Rust Project Contributors.",
            rust_library_notice(),
        ),
    ]
    for crate in third_party():
        parts.append(
            section(
                f"{crate['name']} {crate['version']}",
                f"Rust crate, {crate['license']}."
                + (f" {crate['repository']}" if crate.get("repository") else ""),
                licence_text(crate),
            )
        )
    return "\n".join(parts)


def main() -> int:
    text = notices()
    if "--check" in sys.argv[1:]:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.is_file() else None
        if current != text:
            print(f"{OUTPUT} is missing or out of date; run make_notices.py")
            return 1
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
