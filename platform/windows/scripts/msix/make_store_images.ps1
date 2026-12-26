<#
.SYNOPSIS
Makes the raw window captures for the Microsoft Store listing.

.DESCRIPTION
Runs agent-workflow's store_capture.py with this app's scenes in
store_scenes.py: every scene in the light theme and the reading scene in the
dark theme. Each capture is the real main window with sample PDFs, 3072x1920
pixels (a 1280x800 window at 2.4x), saved as
assets/microsoft_store/captures/<scene>-<theme>.png.

store_capture.py never puts the window on screen, turns scaling by the
display off and fixes the font resolution, so the captures depend on neither
the display's size nor its scale setting. Run from anywhere; needs the
project's .venv with the PDF engine built, and agent-workflow in its usual
place beside the plaintxtoffice folder.

.PARAMETER Out
Folder for the captures. Default: assets/microsoft_store/captures, where a
run replaces the captures of the run before.
#>
param([string] $Out)
$ErrorActionPreference = 'Stop'
$windowsRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$out = $Out  # PowerShell reads $out and $Out as one variable; this names it.
if (-not $out) { $out = Join-Path $windowsRoot 'assets\microsoft_store\captures' }
$python = Join-Path $windowsRoot '.venv\Scripts\python.exe'
$scenes = Join-Path $PSScriptRoot 'store_scenes.py'
$capture = Join-Path $PSScriptRoot `
    '../../../../../../../_tools/agent-workflow/publishing/stores/microsoft_store/release/scripts/store_capture.py'
if (-not (Test-Path -LiteralPath $capture -PathType Leaf)) {
    throw "store_capture.py is missing at $capture. Nothing was captured."
}

& $python $capture --scenes $scenes --out $out --theme light
if ($LASTEXITCODE -ne 0) { throw 'store_capture.py failed for the light theme.' }
& $python $capture --scenes $scenes --out $out --theme dark --scene reading
if ($LASTEXITCODE -ne 0) { throw 'store_capture.py failed for the dark theme.' }
Get-ChildItem $out
