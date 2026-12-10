# PlainOpenPDF for Linux

PlainOpenPDF is a Python/Qt PDF viewer and light editor for Linux. It supports
tabbed documents, search, bookmarks, notes, page editing, redaction, printing,
saving a document as one continuous page, and built-in text recognition (OCR).
It reads, draws, and edits PDFs with the project's own MIT-licensed PDF engine
and reads scanned pages with the project's own OCR engine; it does not use
PyMuPDF, MuPDF, or Tesseract.

This implementation has its own package, dependencies, tests, storage adapters,
and build tooling, and matches the features of the Windows app's version 1.4.0.
It does not import the Windows app. The one thing it shares is the engine: the
Rust sources every platform builds from are kept under
`platform/windows/plain_open_pdf_engine/` and
`platform/windows/plain_ocr_engine/`, and `scripts/build_engine.py` compiles
them for Linux.

## Download and run

The **Linux build** GitHub Actions workflow targets **Ubuntu 24.04 x86-64** with
Python 3.14. It runs after Linux or engine changes reach `main`, on pull
requests, and from the Actions tab. Successful runs provide the
`plain-open-pdf-linux-x86_64` artifact containing a `.tar.gz` archive. The
workflow first passed on 2026-12-10: it built the archive, extracted it, and
opened a PDF with it. There is no release download yet.

Extract the archive and run `./plain-open-pdf` from the extracted folder. Keep
the entire folder together: its Qt plugins and shared libraries are required.
Python, the PDF and OCR engine, and the DejaVu Sans font that draws text whose
own font is missing from a PDF are bundled; nothing else needs installing for
viewing, editing, or text recognition.

The target machine needs a graphical desktop and the Qt runtime libraries:

```bash
sudo apt-get install libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
  libxcb-randr0 libxcb-shape0 libxcb-sync1 libxcb-xfixes0 \
  libxcb-xinerama0 libxcb-xkb1 libx11-xcb1 libdbus-1-3 \
  libfontconfig1 libfreetype6 fonts-dejavu-core
```

Start under X11, or use XWayland from a Wayland desktop. Native Wayland sessions
and other distributions are not yet verified. Linux binaries depend on the build
system's libraries, so this archive is not advertised as universal. See
[Nuitka's Linux portability guidance](https://nuitka.net/user-documentation/common-issue-solutions.html#linux-standalone).

The included desktop entry expects `plain-open-pdf` on `PATH`. To register it
manually, add the extracted folder to your `PATH`, copy the desktop entry to
`~/.local/share/applications/`, and copy
`plain_open_pdf/assets/plain_open_pdf.png` to
`~/.local/share/icons/hicolor/256x256/apps/com.plaintxtoffice.PlainOpenPDF.png`.
Create those directories if needed. No automatic desktop or MIME changes occur.

## Run from source

From `platform/linux/` on Linux:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python scripts/build_engine.py
.venv/bin/python -m plain_open_pdf.main /path/to/document.pdf
```

`scripts/build_engine.py` compiles the PDF and OCR engine and installs it into
the virtual environment as the `plain_open_pdf_engine` module. It needs the
Rust toolchain, which [rustup](https://rustup.rs) installs, and a C linker
(`sudo apt-get install build-essential`). Run it again after the engine sources
change. Compiler output goes to `build/engine-target/`. Add `--offline` to
build without network access once the Rust crates have been downloaded.

Text recognition is part of the engine and reads English; there is nothing to
install for it. A run from source draws text whose font is not embedded in a
PDF with the system's DejaVu Sans (`sudo apt-get install fonts-dejavu-core`).

## Storage and passwords

Source and compiled launches use the same Linux locations:

| Content | Default location | Override |
| --- | --- | --- |
| Preferences | `~/.config/plain-open-pdf/` | `XDG_CONFIG_HOME` |
| Existing OCR cache | `~/.cache/plain-open-pdf/ocr/` | `XDG_CACHE_HOME` |
| Logs | `~/.local/state/plain-open-pdf/logs/` | `XDG_STATE_HOME` |

Overrides must be absolute paths. The application does not write beside the
executable or migrate Windows data. Removing the executable leaves user data.

Builds named "Open PDF" used `open-pdf` folders in the same locations. On first
start, PlainOpenPDF moves each of those folders to its new name unless the new
folder already holds data. Passwords remembered by those builds are found and
moved to the new keyring entry the next time their PDF is opened.

Remembered PDF passwords use the desktop **Secret Service** keyring, such as
GNOME Keyring. No password file or plaintext fallback is used. If the keyring
is absent, unavailable, or cannot be unlocked, enter the password when opening
the PDF. Filenames remain case-sensitive in the keyring. Passwords do not travel
with the extracted application folder.

## Validate and build

```bash
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy plain_open_pdf
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
sudo apt-get install build-essential patchelf xvfb xauth fonts-dejavu-core
.venv/bin/python -m pip install -e '.[dev,build]'
xvfb-run -a .venv/bin/python scripts/build.py
```

The build compiles the engine first, by calling `scripts/build_engine.py`, so
it needs the Rust toolchain too.

The build retains compiler intermediates in `build/nuitka/`. It smoke-tests the
compiled app by opening a temporary PDF, rendering its first page, and exiting.
The smoke test uses temporary XDG directories and does not change your settings.
The archive is created only after that test passes. Archiving before upload
preserves Linux executable permissions.

GitHub Actions uses free Nuitka and does not need private credentials. These
artifacts do not enable Nuitka Commercial code protection. No GitHub release is
published automatically. The workflow uses read-only repository permissions.

The source icon is repository `assets/icons/icon.svg`. Regenerate the
checked-in Linux PNG with `.venv/bin/python scripts/generate_icon.py` after an
SVG change. Ordinary builds use the existing PNG without conversion tools.

## License

PlainOpenPDF's original code is MIT licensed, including its PDF and OCR
engines. Qt and the other dependencies retain their own licenses. See
[third-party notices](THIRD_PARTY.md) and the repository's `LICENSE`.
