#requires -Version 7.3
# Report runtime data, private inputs, or keys inside a standalone .dist
# folder before Advanced Installer packages it. Never changes any file.
[CmdletBinding()]
param(
    [string]$DistPath = 'build/standalone/main.dist',
    [string]$PythonExecutable = '.venv/Scripts/python.exe',
    [string]$ExecutableName = 'plain-open-pdf.exe'
)
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
function Resolve-ProjectPath {
    param([string]$ProjectRoot, [string]$Path)
    if ([IO.Path]::IsPathRooted($Path)) { return [IO.Path]::GetFullPath($Path) }
    return [IO.Path]::GetFullPath((Join-Path $ProjectRoot $Path))
}
$validate = @'
"""Inspect installer inputs without changing the distribution."""

import json
import sys
from pathlib import Path


def validate(dist: Path, project: Path, executable: str) -> list[str]:
    """Reject runtime data, portable markers, and private build inputs.

    - Folder names come from the application's own path module, so a renamed
      storage folder stays covered.
    - The traceback-encryption key decrypts crash output; it must stay with
      the developer and never ship.
    """
    sys.path.insert(0, str(project))
    from plain_open_pdf.config import path_handler as paths  # noqa: PLC0415

    if not dist.is_dir():
        return [f"Distribution folder does not exist: {dist}"]
    # Runtime folders land at the bundle root; dependencies may ship their
    # own nested data/ or logs/ folders, so only the top level is checked.
    top_level = {
        name.casefold()
        for name in (
            paths.PORTABLE_DATA_DIR_NAME,
            paths.DATA_DIR.name,
            paths.LOGS_DIR.name,
        )
    }
    problems = [
        f"Runtime data or private input: {path.relative_to(dist)}"
        for path in dist.rglob("*")
        if (path.parent == dist and path.name.casefold() in top_level)
        or path.name.casefold() == paths.PORTABLE_MARKER_NAME
        or (path.name.casefold() == "tests"
            and path.parent in (dist, dist / "plain_open_pdf"))
        # A bare .env file has no suffix, so match the name's ending.
        or path.name.casefold().endswith((".env", ".key"))
    ]
    if Path(executable).name != executable or not executable.lower().endswith(".exe"):
        problems.append("ExecutableName must be an .exe filename without directories.")
    elif not (dist / executable).is_file() or not (dist / executable).stat().st_size:
        problems.append(f"Missing or empty release executable: {executable}")
    dev_stamp = dist / "assets" / "dev-build.txt"
    dev_exe = "plain-open-pdf-dev.exe"
    if executable.casefold() == dev_exe:
        if not dev_stamp.is_file() or not dev_stamp.read_text(encoding="utf-8").strip():
            problems.append("Dev build identification is missing.")
        if (dist / "plain-open-pdf.exe").exists():
            problems.append("Release executable in the Dev distribution.")
    elif dev_stamp.exists() or (dist / dev_exe).exists():
        problems.append("Dev files in a non-Dev distribution.")
    # Pre-rename executable names: the product was "Open PDF" before it
    # became Plain Open PDF, so a payload holding one was not rebuilt cleanly.
    for stale in ("Open PDF.exe", "open-pdf.exe"):
        if executable.casefold() != stale.casefold() and (dist / stale).exists():
            problems.append(f"Stale {stale} remains beside the renamed executable; rebuild a clean payload.")
    return problems


if __name__ == "__main__":
    sys.stdout.write(json.dumps(validate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])))
'@
$distPath = Resolve-ProjectPath $projectRoot $DistPath
$pythonPath = Resolve-ProjectPath $projectRoot $PythonExecutable
try {
    $problems = & $pythonPath -X utf8 -c $validate $distPath $projectRoot $ExecutableName
    if ($LASTEXITCODE -ne 0) { throw "Unable to inspect $distPath." }
    $problems = @($problems | ConvertFrom-Json)
    if ($problems.Count) {
        foreach ($problem in $problems) { Write-Host $problem }
        exit 1
    }
    Write-Host "Clean distribution: $distPath"
    exit 0
} catch {
    Write-Host $_.Exception.Message
    exit 1
}
