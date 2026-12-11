# Nuitka Builds

| Interface | Format | Script | Entrypoint and output | Download filename | Release status |
| --- | --- | --- | --- | --- | --- |
| GUI | Portable | `onefile.ps1` | `plain_open_pdf/main.py` → `build/onefile/plain-open-pdf-1.3.0-portable.exe` | `plain-open-pdf-1.3.0-portable.exe` | Build target; validate before publishing |
| GUI | Standalone | `standalone.ps1` | `plain_open_pdf/main.py` → `build/standalone/main.dist/plain-open-pdf.exe` | None; installer input | Build target |
| GUI | Installer | `../advanced_installer/build_installer.ps1` | Release `main.dist` → `build/installer/plain-open-pdf-1.3.0-setup.exe` | `plain-open-pdf-1.3.0-setup.exe` | Build target; installation testing required |
| GUI | Debug | `standalone-debug.ps1` | `plain_open_pdf/main.py` → `build/standalone-debug/main.dist/plain-open-pdf-debug.exe` | None | Local troubleshooting only |

Plain Open PDF ships one desktop interface; there is no separate CLI download.
Download names follow the version in `pyproject.toml`. Standalone executables
use `plain-open-pdf.exe` for installation and shortcuts; the display title is
PlainOpenPDF. The debug build is `plain-open-pdf-debug.exe`: Windows knows an
application by its executable's file name, so a debug build with the same name
would be taken for the installed application in Open With.

Use PowerShell 7.3 or newer. Run from `platform/windows/`; scripts also resolve
their inputs correctly from other working directories. The build interpreter
defaults to `.venv/Scripts/python.exe` and must have Nuitka and the
application's dependencies installed. Pass `-PythonExecutable <path>` to select
another one. The release scripts first build the PDF engine into that
interpreter with [`scripts/engine/build.ps1`](../engine/README.md), so the Rust
toolchain must be installed. Onefile compression uses Python's
`compression.zstd` when available, or the `zstandard` package. If both are
absent, install `zstandard` in that interpreter.

```powershell
./scripts/nuitka/onefile.ps1
./scripts/nuitka/standalone.ps1
./scripts/nuitka/standalone-debug.ps1
```

The title, company, and copyright come from `[tool.plain-open-pdf.packaging]` in
`pyproject.toml`. The application version comes from `[project]`. The title is
also the executable's file description, which Windows shows as the app's name
in Open With and Task Manager.
The title is PlainOpenPDF, without spaces. Each variant writes
`build/nuitka-<variant>-report-<tag>.xml` and retains
`nuitka-<variant>-build.log` in its selected output directory, including both
stdout and stderr. The tag is `test` without `-Sign` and the application
version with it, so a test build never replaces a distribution build's report;
`scripts/clean_builds.ps1` keeps the versioned reports of the current and the
previous version.

## Options and storage

- `-OutputDirectory` and `-OutputFilename` override the output location and
  executable name. Relative paths resolve from the Windows project root.
- `-Compiler msvc|clang|mingw64` selects the compiler; local and hosted builds
  retain the established Visual Studio clang default. `-MsvcVersion` applies to
  MSVC. MinGW64 is rejected on Python 3.13+.
- `-Jobs`, `-Lto`, `-LowMemory`, and `-ShowBackendCommands` pass through to
  Nuitka.
- `-ResetRuntimeDefaults` explicitly deletes existing
  `%LOCALAPPDATA%/plain-open-pdf` data and, for onefile, the
  `plain-open-pdf-data` folder in the output directory. It also deletes the
  folders left under the pre-rename names (`open-pdf` and `Open PDF`, or
  `open-pdf-data` and `Open PDF Data`), because the built executable would
  otherwise adopt them at its first start. Without this switch,
  existing user data is preserved and only a warning is printed. Linked folders
  are refused during a reset.
- Onefile stops a running copy of its exact output executable before rebuilding;
  `-NoStopRunningOutput` disables that behavior.
- `-UseCurrentDefaultPaths` is rejected: there is no bundled defaults file.

Both standalone variants share `%LOCALAPPDATA%/plain-open-pdf`. Separate build
folders do not isolate application settings. Portable builds use
`plain-open-pdf-data` beside the executable, falling back to
`%LOCALAPPDATA%/plain-open-pdf` when necessary.

The debug launcher opens a console alongside the GUI. It does not enable the
compiler's `--debug` option or change application logging levels. Run its
executable from a terminal when startup output must remain visible after exit.

## Commercial detection and signing

The scripts inspect the selected interpreter's Nuitka plugin list once. When
`data-hiding` (Nuitka up to 4.3) or `protection` (Nuitka 4.4.2 on, where
`data-hiding` is gone) is available, all variants protect constants with
whichever plug-in the list names, and `data-hiding` wins when both appear.
Release variants also enable the anti-debugger; the debug variant omits it and
signing. Free Nuitka builds use no Commercial flags and warn that constants are
not encrypted.

Constant protection uses your own salt when `NUITKA_DATA_HIDING_SALT` is set
(in the session or as a user environment variable): at least 16 letters and
digits. The salt is a secret. The scripts replace it with `***` in the build
output and the build log, but a Nuitka crash report can still contain it, so
never share one unread. A build with `-Sign` stops without the salt; other
builds warn and use Nuitka's default. Set it once with:

```powershell
[Environment]::SetEnvironmentVariable('NUITKA_DATA_HIDING_SALT', [guid]::NewGuid().ToString('N'), 'User')
```

With the `protection` plug-in the scripts also pass `--no-encrypt-tracebacks`,
so tracebacks stay readable as before. Nuitka then writes the generated key to
`main.dist.key` beside the output folder: a secret, never shipped or committed.

No bundled file currently needs embedding. The icon and optional local DejaVu
fonts remain ordinary files, and the onefile portable marker stays detectable.
Traceback encryption is disabled until a key-management process is chosen.
Existing private `.key` files remain excluded from Git and release payloads.

Builds are unsigned unless you pass `-Sign`, because every signed file is a
metered cloud signing. Build and test unsigned, then make the distribution
build:

```powershell
./scripts/nuitka/standalone.ps1 -Sign
./scripts/nuitka/onefile.ps1 -Sign
```

Signing uses Microsoft Artifact Signing, which keeps the certificate at
Microsoft: there is no thumbprint and nothing in the Windows certificate
store. A build without `-Sign` prints one unsigned warning, whatever the
machine has configured. With `-Sign`, the scripts check Nuitka Commercial, the
signing tools and the Azure sign-in before the compile and stop when one is
missing, and after the compile they stop unless the executable carries a
valid, timestamped signature from Plain Text Office LLC. The debug build is
never signed and has no `-Sign` switch.

The one-time machine setup (the Artifact Signing Client Tools, the settings
file named by `ARTIFACT_SIGNING_METADATA`, and `az login`) is in
[Code Signing Setup](../../dev-docs/packaging/code_signing/SETUP.md). Three
files here are the same in every Plain Text Office app; keep them unchanged:

- `ReleaseSigning.psm1` finds the tools, makes the Nuitka signing arguments
  and checks a finished signature.
- `ArtifactSignTool.ps1` is a stand-in for `signtool.exe` that signs one file
  with Artifact Signing.
- `artifact-signtool.cmd` starts that script for Nuitka's `signtool` plugin.

The scripts never enable deep DLL signing.

Nuitka signs only the executable it creates. A signed release build therefore
also signs the PDF engine module, `plain_open_pdf_engine.pyd`:
`standalone.ps1` and `onefile.ps1` pass `-Sign` to
`scripts/engine/build.ps1`, which signs the module before Nuitka bundles it.
The debug build and development runs of the engine script leave it unsigned.
The other bundled DLLs keep their own publishers' signatures. A signed release
build uses two metered cloud signings, one for the module and one for the
executable.

The Windows build reads PDFs with the project's own MIT-licensed engine and
bundles no PyMuPDF or MuPDF files; see the repository README's license section.

## Build cleanup

`scripts/clean_builds.ps1` keeps the current and the previous version of
each installer, portable executable, Store package and `release-<version>`
folder under `build/` and deletes older ones. The onefile, installer and
MSIX scripts run it after a successful build. It also lists anything in
`build/` that no build script makes, and deletes those only with
`-RemoveLeftovers`. `-WhatIf` shows what it would delete, and `-Keep`
changes how many versions stay.

## Privacy and release checks

The build scripts contain their own metadata reading and bounded privacy scan;
no helper module is required. After compilation, they scan the unpacked
`main.dist` executables (including onefile's `main.dll`) and text files for the
developer username, repository and project paths, and author emails in UTF-8 and
UTF-16LE. Each hit produces a warning. Only the icon, optional fonts, and
onefile marker are bundled explicitly; screenshots, user settings, tests, logs,
and credentials are excluded.

Both standalone variants then run `validate_release.ps1`. This report-only
command fails for runtime data, portable markers, `.env` or `.key` files,
application test folders, a missing payload, or a missing or empty expected
executable. `-ExecutableName` overrides the validator's `plain-open-pdf.exe`
default when building under another name; the standalone script passes its
selected name automatically. Dependency-owned data and test folders are allowed.
The command never deletes or changes the payload.

## Distribution and installer

- Ship the portable `build/onefile/plain-open-pdf-<version>-portable.exe` alone,
  without its generated `plain-open-pdf-data` folder.
- Package the complete release `build/standalone/main.dist` folder for an
  installer. Keep the debug output for troubleshooting.
- Keep build intermediates for reuse, but never distribute them, compilation
  reports, build logs, or decryption keys.
- Run smoke tests on a copy of the `.dist` folder so tests cannot alter the
  installer input.

Build the installer with `scripts/advanced_installer/build_installer.ps1`; see
the [installer README](../advanced_installer/README.md). The persistent project
is `dev-docs/packaging/advanced_installer/plain-open-pdf.aip`. It installs under
Program Files and keeps user data in `%LOCALAPPDATA%/plain-open-pdf`;
uninstalling preserves that data. The installer script runs the release
validator before editing the AIP. When building through the Advanced Installer
GUI, run this check first with `platform/windows/` as the working directory:

```powershell
pwsh -NoProfile -File scripts/nuitka/validate_release.ps1
```

The Windows build workflow runs CI before building free-Nuitka standalone and
onefile artifacts. It runs manually or on version tags once published. Use those
unsigned artifacts to check builds; produce Commercial distributions locally.
Publishing uses the repository's `github-repo-upload` selection.

New downloads use the versioned names above. Before publishing them, update the
release's asset links, notes, and SHA-256 checksums together. Existing published
download aliases are historical assets and are not renamed by these scripts.
