#requires -Version 7.3
# Compile the local GUI with its dedicated entry point and a clean build stamp.
[CmdletBinding()]
param(
    [string]$PythonExecutable = '.venv/Scripts/python.exe',
    [ValidateSet('msvc', 'clang', 'mingw64')]
    [string]$Compiler = 'clang',
    [string]$MsvcVersion = 'latest',
    [ValidateRange(1, 4)]
    [int]$Jobs = 4,
    [ValidateSet('yes', 'no', 'auto')]
    [string]$Lto = 'no',
    [switch]$LowMemory,
    [switch]$ShowBackendCommands
)

$ErrorActionPreference = 'Stop'
$project = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))

function Get-DevRevision {
    $changes = git -C $project status --porcelain -- plain_open_pdf plain_open_pdf_engine plain_ocr_engine `
        pyproject.toml scripts assets/plain_open_pdf_dev.ico
    if ($LASTEXITCODE -ne 0 -or $changes) { throw "Commit the Windows build inputs first. $changes" }
    $revision = git -C $project rev-parse --short=10 HEAD
    if ($LASTEXITCODE -ne 0 -or $revision -notmatch '^[0-9a-f]{10,40}$') { throw 'Cannot identify the Dev revision.' }
    return $revision
}

$revision = Get-DevRevision
# Show a short, stable number for this revision. Keep the full stamp for verification.
$buildNumber = git -C $project rev-list --count $revision
if ($LASTEXITCODE -ne 0 -or $buildNumber -notmatch '^[1-9][0-9]*$') { throw 'Cannot determine the Dev build number.' }
$stamp = "$revision | $([DateTime]::UtcNow.ToString('yyyy-MM-dd HH:mm')) UTC | $buildNumber"
& (Join-Path $PSScriptRoot 'standalone.ps1') @PSBoundParameters -DevBuild $stamp
if ($LASTEXITCODE -ne 0) { throw 'Dev compilation failed.' }
if ($revision -ne (Get-DevRevision)) { throw 'Source changed during compilation. Rebuild before installing.' }
$builtStamp = Join-Path $project 'build/dev/dev.dist/assets/dev-build.txt'
if ([IO.File]::ReadAllText($builtStamp).Trim() -cne $stamp) { throw 'The Dev build stamp is stale.' }
Write-Host "Built PlainOpenPDF Dev [$stamp]"
