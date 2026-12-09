<#
.SYNOPSIS
Makes the raw window captures for the Microsoft Store listing.

.DESCRIPTION
Runs store_screenshot.py for every scene in the light theme and for the
reading scene in the dark theme. Each capture is the real main window with
sample PDFs, 3072x1920 pixels (a 1280x800 window at 2.4x), saved as
assets/microsoft_store/captures/<scene>-<theme>.png.

The window is never put on screen, so the captures do not depend on the
display's size. Scaling by the display is turned off and the font resolution
is fixed, so they do not depend on its scale setting either. Run from
anywhere; needs the project's .venv with the PDF engine built.
#>
$ErrorActionPreference = 'Stop'
$windowsRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$out = Join-Path $windowsRoot 'assets\microsoft_store\captures'
$python = Join-Path $windowsRoot '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'store_screenshot.py'

$env:PYTHONPATH = $windowsRoot
$env:QT_QPA_PLATFORM = 'windows'
$env:QT_ENABLE_HIGHDPI_SCALING = '0'
$env:QT_SCALE_FACTOR = '2.4'
$env:QT_FONT_DPI = '96'

& $python $script $out all light
if ($LASTEXITCODE -ne 0) { throw 'store_screenshot.py failed for the light theme.' }
& $python $script $out reading dark
if ($LASTEXITCODE -ne 0) { throw 'store_screenshot.py failed for the dark theme.' }
Get-ChildItem $out
