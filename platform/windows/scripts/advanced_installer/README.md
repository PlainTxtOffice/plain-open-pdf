# Advanced Installer Builds

For an unsigned test installer, run from `platform/windows/` using
PowerShell 7.3 or newer.

```powershell
$env:ADVINST_COM = 'C:\Program Files (x86)\Caphyon\Advanced Installer 24.3\bin\x86\AdvancedInstaller.com'
./scripts/nuitka/standalone.ps1
./scripts/advanced_installer/build_installer.ps1
```

The build needs licensed Advanced Installer Professional, the project
`.venv/Scripts/python.exe` with Python 3.12 or newer, and the complete release
Nuitka payload. Follow the [Nuitka README](../nuitka/README.md) for compilation,
Commercial features, privacy checks, and release signing. Recompile after
changing application code or version. The installer script does not compile it.
The standalone payload must contain `plain-open-pdf.exe`. The persistent AIP's
file and shortcut references have been updated to this filename while retaining
the UpgradeCode, so the installer upgrades an installed Open PDF in place.
Rebuild the payload before running the installer script; payloads that still
hold the pre-rename `Open PDF.exe` or `open-pdf.exe` are rejected.

The x64 output is `build/installer/plain-open-pdf-<version>-setup.exe`. The
filename follows the project version; architecture is validated from the payload
rather than added to the name for this single-architecture download. The script
prints the exact installer and AIP paths and reports the Authenticode status
after verifying a fresh, nonempty artifact.

## Parameters and paths

| Parameter | Default |
| --- | --- |
| `ProjectRoot` | Two levels above the script directory |
| `SourceDirectory` | `build/standalone/main.dist` |
| `PackagingDirectory` | `dev-docs/packaging/advanced_installer` |
| `OutputDirectory` | `build/installer` |
| `AdvancedInstaller` | `ADVINST_COM`, with surrounding quotes accepted |

Relative directory overrides resolve against the Windows project root.
A relative `ProjectRoot` resolves against the script directory. An explicitly
supplied invalid CLI path fails without selecting a different installation.
The build is named `DefaultBuild`.

For example, call the script from a different working directory, substituting
your checkout's absolute path:

```powershell
Set-Location $env:TEMP
& 'C:\Projects\plain_open_pdf\platform\windows\scripts\advanced_installer\build_installer.ps1' -OutputDirectory 'build/installer review'
```

A separate packaging directory can initialize an isolated project for an
alternate release payload:

```powershell
./scripts/advanced_installer/build_installer.ps1 -SourceDirectory 'build/release candidate/main.dist' -PackagingDirectory 'build/installer candidate/project' -OutputDirectory 'build/installer candidate/output'
```

An isolated project has a different upgrade identity and is for testing only.
Distributed releases must keep using the persistent
`dev-docs/packaging/advanced_installer/plain-open-pdf.aip`. An existing AIP with
a different synchronized source fails clearly; deliberately edit its mapping in
Advanced Installer before using a new source directory. Keep source references
relative to the AIP so the checkout can move.

## Installation and upgrades

The installer installs Plain Open PDF per machine under
`[ProgramFiles64Folder]Plain Text Office\PlainOpenPDF` for x64, or the
corresponding 32-bit Program Files folder for x86. It requires elevation and
creates one Start menu shortcut. Running the application does not require
elevation. Application data stays in `%LOCALAPPDATA%/plain-open-pdf`; uninstall
leaves that data alone. Target PCs do not need Python installed separately.

The AIP owns the UpgradeCode, installation scope, shortcuts, synchronized
payload mapping, and upgrade policy; it holds no signing settings. Keep it in
version control. Rebuilds refresh the single APPDIR synchronization and update
the version and output paths without reimporting the payload or recreating
shortcuts. Major upgrades remove the old product before installing the new
product. Increment the version for every distributed update. Do not regenerate
the AIP or use this synchronization workflow for patches or overlapping
upgrades.

The installation folder is `Plain Text Office\PlainOpenPDF`: the company name
without "LLC", then the app name in PascalCase. Versions up to 2026-12-09
installed to `Plain Text Office LLC\PlainOpenPDF`; the major upgrade removes
that folder first. The persistent AIP keeps its Start menu folder built from
`[ProductName]`. Only newly initialized test or first-release projects use
`[ProgramMenuFolder]plain-open-pdf` instead. Creating an isolated test project
never replaces the persistent release AIP.

The persistent AIP's `OpenWith` component lists the app under File Explorer's
Open with for `.pdf`, through the ProgID `PlainOpenPDF.Document` and the
`.pdf\OpenWithProgids` key. It never sets the default app, and uninstalling
removes both entries. `tests/test_open_with.py` checks these rows.

Setup and Installed Apps both use `assets/plain_open_pdf.ico`, the same source
as Nuitka. Both references are refreshed through Advanced Installer's supported
commands after validating the existing project. The current installer project
was saved with Advanced Installer 24.3.

The script rejects architecture and identity mismatches, duplicate payload
entries, missing standalone dependencies, invalid MSI versions, and executable
versions that differ from `pyproject.toml`. Console debug and portable builds
are rejected. The existing release validator also rejects runtime data and
private inputs. Keep the complete `.dist` folder intact and smoke-test a copy.

The persistent AIP holds no signing settings. Advanced Installer builds the
setup file unsigned, and the script refuses an AIP whose own signing is
switched on. For GitHub Releases, get approval for the exact commit, version
and three signatures. First run `./scripts/nuitka/standalone.ps1 -Sign`.
Verify the signatures on `plain-open-pdf.exe` and `plain_open_pdf_engine.pyd`
in `build/standalone/main.dist`. Then build the installer with the third
signature.

```powershell
./scripts/advanced_installer/build_installer.ps1 -Sign
```

Without `-Sign` the setup file is unsigned and the script prints one warning.
Use that for test builds. With `-Sign` the script checks the signing tools
and the Azure sign-in before the build, signs the setup file with
`scripts/nuitka/ArtifactSignTool.ps1`, and stops unless it carries a valid,
timestamped signature from Plain Text Office LLC. The viewer and PDF engine
retain their own signatures after installation.

For the Microsoft Store, build the standalone folder without `-Sign`.
Verify that the viewer and engine are unsigned before packaging the MSIX.
Never sign a Store upload or send the GitHub installer to Partner Center.

The one-time machine setup is in
`dev-docs/packaging/code_signing/SETUP.md`. Keep certificate passwords and
keys out of the repository. Before publishing, verify the installer has
status `Valid`, a timestamp and the expected publisher. Stop on failure
and get fresh approval before signing again.

`build_installer.ps1` contains all installer-specific metadata, executable,
AIP validation, and build functions. No installer helper scripts are needed.
It still invokes Nuitka's shared `validate_release.ps1` before packaging.
Initial projects disable Advanced Installer's automatic AIP backups; no
script-level backup or cache is added.

## Validation before distribution

Inspect the generated MSI and extracted payload, then test installation and
Start menu launch on a disposable Windows machine without Python. Exercise PDF
opening and editing, upgrade from an older version, downgrade handling, repair,
and uninstall. Check that user data survives and obsolete application files do
not remain. Build validation alone does not establish these behaviors.

Retain final installers, complete standalone folders, and reusable Nuitka
intermediates; remove only verified disposable test output.
