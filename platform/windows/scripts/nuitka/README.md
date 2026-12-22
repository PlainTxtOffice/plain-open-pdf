# Nuitka Builds

| Interface | Format | Script | Entrypoint and output | Download filename | Release status |
| --- | --- | --- | --- | --- | --- |
| GUI | Standalone | `standalone.ps1` | `plain_open_pdf/main.py` → `build/standalone/main.dist/plain-open-pdf.exe` | None | Unsigned for Store and tests, signed with `-Sign` for GitHub |
| GUI | Microsoft Store | `../msix/build_msix.ps1` | Release `main.dist` → `build/msix/plain-open-pdf-<version>.msix` | None | Unsigned Store upload |
| GUI | Installer | `../advanced_installer/build_installer.ps1 -Sign` | Release `main.dist` → `build/installer/plain-open-pdf-<version>-setup.exe` | `plain-open-pdf-setup.exe` | Signed Windows download |
| GUI | Debug | `standalone-debug.ps1` | `plain_open_pdf/main.py` → `build/standalone-debug/main.dist/plain-open-pdf-debug.exe` | None | Local troubleshooting only |
| GUI | Dev | `dev.ps1` | `plain_open_pdf/dev.py` → `build/dev/dev.dist/plain-open-pdf-dev.exe` | None | Local side-by-side testing |

Plain Open PDF ships one desktop interface; there is no separate CLI download.
Local installer names follow the version in `pyproject.toml`. Standalone
executables use `plain-open-pdf.exe` for installation and shortcuts; the display
title is PlainOpenPDF. The debug build is `plain-open-pdf-debug.exe`: Windows
knows an application by its executable's file name, so a debug build with the
same name would be taken for the installed application in Open With.

Use PowerShell 7.3 or newer. Run from `platform/windows/`; scripts also resolve
their inputs correctly from other working directories. The build interpreter
defaults to `.venv/Scripts/python.exe` and must have Nuitka and the
application's dependencies installed. Pass `-PythonExecutable <path>` to select
another one. The release scripts first build the PDF engine into that
interpreter with [`scripts/engine/build.ps1`](../engine/README.md), so the Rust
toolchain must be installed.

```powershell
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
stdout and stderr. Unsigned builds use the report tag `test`, including
the standalone build used for the Store. A later unsigned build of the same
variant replaces that report. A signed GitHub build uses the application
version as its report tag. Record the tested commit and file hashes before
rebuilding.

## Options and storage

- `-OutputDirectory` and `-OutputFilename` override the output location and
  executable name. Relative paths resolve from the Windows project root.
- `-Compiler msvc|clang|mingw64` selects the compiler; local and hosted builds
  retain the established Visual Studio clang default. `-MsvcVersion` applies to
  MSVC. MinGW64 is rejected on Python 3.13+.
- `-Jobs`, `-Lto`, `-LowMemory`, and `-ShowBackendCommands` pass through to
  Nuitka.
- `-ResetRuntimeDefaults` explicitly deletes existing
  `%LOCALAPPDATA%/plain-open-pdf` data. It also deletes the folders left under
  the pre-rename names (`open-pdf` and `Open PDF`), because the built executable
  would otherwise adopt them at its first start. Without this switch, existing
  user data is preserved and only a warning is printed. Linked folders are
  refused during a reset.
- `-UseCurrentDefaultPaths` is rejected: there is no bundled defaults file.

The release and debug variants share `%LOCALAPPDATA%/plain-open-pdf`. Separate
build folders do not isolate application settings.

The debug launcher opens a console alongside the GUI. It does not enable the
compiler's `--debug` option or change application logging levels. Run its
executable from a terminal when startup output must remain visible after exit.

## PlainOpenPDF Dev

On the development PC, close only **PlainOpenPDF Dev**, commit the Windows
build inputs and run this command from `platform/windows/` in PowerShell 7.

```powershell
./scripts/dev/refresh.ps1
```

The command requests scheduling advice, then uses the local build queue and
capacity guard for one unsigned Nuitka build. It requires the Windows build
tools and the owner's local Windows Dev and Codex Advisor tools. After the
build it tests a staged copy offscreen, checks its files and refreshes the
per-user installation. A running Dev app or an unexpected file in a previous
installation blocks replacement. The Store edition can remain open.

- Start **PlainOpenPDF Dev** from the Start menu. The blue DEV icon, title
  and About dialog distinguish it from the Store edition. The title and
  About dialog include the Git revision and UTC build time.
- The program stays at
  `%LOCALAPPDATA%\Plain Text Office\PlainOpenPDF Dev\plain-open-pdf-dev.exe`.
  Updates preserve its settings, reading positions, remembered PDF passwords,
  OCR cache and logs under `%LOCALAPPDATA%\plain-open-pdf-dev`.
- Both editions can run at once. Another Dev launch goes to the Dev window.
  Editing the same PDF in both windows still affects the same file.
- In File Explorer, use **Open with** to try a PDF in Dev. To change the
  default, open **Settings > Apps > Default apps**, search for `.pdf` and
  choose **PlainOpenPDF Dev** or **PlainOpenPDF**. Refreshing Dev preserves
  the choice. The script registers only the Dev handler for this user.
- Regenerate the blue Windows icon with `./scripts/dev/make_icon.ps1` after
  regenerating the rounded master artwork. This step requires ImageMagick.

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
output and the build log. Generated compiler files and crash reports can
contain it or other environment values. Keep those files private.
Unsigned builds can fall back to Nuitka's default salt. Stop before
distribution if the configured salt is missing. Set it once with:

```powershell
[Environment]::SetEnvironmentVariable('NUITKA_DATA_HIDING_SALT', [guid]::NewGuid().ToString('N'), 'User')
```

With the `protection` plug-in the scripts also pass `--no-encrypt-tracebacks`,
so tracebacks stay readable as before. Nuitka then writes the generated key to
`main.dist.key` beside the output folder: a secret, never shipped or committed.

No bundled file currently needs embedding. The icon and optional local DejaVu
fonts remain ordinary files, and no build bundles the portable marker.
Traceback encryption is disabled until a key-management process is chosen.
Existing private `.key` files remain excluded from Git and release payloads.

### Release signing

Build with Nuitka Commercial and protection enabled for both release
channels. Keep third-party signatures intact. Both routes use the same
output directory by default. When preparing both, finish and verify the
unsigned Store package before building the signed GitHub files.

- **Microsoft Store** — Run `standalone.ps1` without `-Sign`. Verify
  `NotSigned` for `plain-open-pdf.exe` and `plain_open_pdf_engine.pyd`.
  Run [build_msix.ps1](../msix/build_msix.ps1) with the product's Partner
  Center identity. Verify that the MSIX is unsigned and the packaged
  files match the tested folder. Never sign a Store upload. Microsoft
  signs the package for distribution.
- **GitHub Releases** — Get approval for the exact commit, version, files
  and three metered signatures. Run `./scripts/nuitka/standalone.ps1 -Sign`.
  The script signs the native PDF engine and the viewer. Verify both
  before building the [installer](../advanced_installer/README.md) with
  `-Sign`. Setup receives the third signature. Check for a valid timestamp
  and Plain Text Office LLC as publisher on each file.

The one-time machine setup (the Artifact Signing Client Tools, the settings
file named by `ARTIFACT_SIGNING_METADATA`, and `az login`) is in
`dev-docs/packaging/code_signing/SETUP.md`. Three
files here are the same in every Plain Text Office app; keep them unchanged:

- `ReleaseSigning.psm1` finds the tools, makes the Nuitka signing arguments
  and checks a finished signature.
- `ArtifactSignTool.ps1` is a stand-in for `signtool.exe` that signs one file
  with Artifact Signing.
- `artifact-signtool.cmd` starts that script for Nuitka's `signtool` plugin.

Leave signing off for Dev, debug and test builds. If a signing step fails,
stop and request fresh approval before retrying.

The Windows build reads PDFs with the project's own MIT-licensed engine and
bundles no PyMuPDF or MuPDF files; see the repository README's license section.

## Build cleanup

`scripts/clean_builds.ps1` keeps the current and the previous version of
each installer, portable zip, Store package and `release-<version>`
folder under `build/` and deletes older ones. The installer and
MSIX scripts run it after a successful build. It also lists anything in
`build/` that no build script makes, and deletes those only with
`-RemoveLeftovers`. `-WhatIf` shows what it would delete, and `-Keep`
changes how many versions stay.

## Privacy and release checks

The build scripts contain their own metadata reading and bounded privacy scan;
no helper module is required. After compilation, they scan the unpacked
`main.dist` executables and text files for the
developer username, repository and project paths, and author emails in UTF-8 and
UTF-16LE. Each hit produces a warning. Only the icon and optional fonts
are bundled explicitly; screenshots, user settings, tests, logs,
and credentials are excluded.

Both standalone variants then run `validate_release.ps1`. This report-only
command fails for runtime data, portable markers, `.env` or `.key` files,
application test folders, a missing payload, or a missing or empty expected
executable. `-ExecutableName` overrides the validator's `plain-open-pdf.exe`
default when building under another name; the standalone script passes its
selected name automatically. Dependency-owned data and test folders are allowed.
The command never deletes or changes the payload.

## Distribution and installer

- Attach only the signed installer as `plain-open-pdf-setup.exe` to a Windows
  GitHub release. Include its SHA-256 hash in the release notes.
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

The Windows build workflow runs CI before building a free-Nuitka standalone
artifact. It runs manually or on version tags once published. Use that
unsigned artifact to check builds; produce Commercial distributions locally.
Publishing uses the repository's `github-repo-upload` selection.
