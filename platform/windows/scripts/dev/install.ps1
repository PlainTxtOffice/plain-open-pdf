#requires -Version 7.3
# Verify first, then replace only an intact per-user Dev installation.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$project = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$dist = Join-Path $project 'build/dev/dev.dist'
$registration = Join-Path $PSScriptRoot 'register.ps1'
$plan = & $registration -Preview
$dest = Split-Path $plan.Executable
$filename = Split-Path $plan.Executable -Leaf
$vendor = Split-Path $dest
$manifest = 'dev-files.sha256'

function Get-DevFiles([string]$Folder) {
    $root = Get-Item -LiteralPath $Folder -Force
    if (-not $root.PSIsContainer -or $root.LinkType) { throw "Unexpected folder: $Folder" }
    foreach ($item in (Get-ChildItem -LiteralPath $Folder -Force -Recurse | Sort-Object FullName)) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked file: $item" }
        $relative = [IO.Path]::GetRelativePath($root.FullName, $item.FullName)
        if ($item.PSIsContainer -or $relative -eq $manifest) { continue }
        $hash = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
        "$hash  $relative"
    }
}

function Assert-DevInstall([string]$Folder) {
    $item = Get-Item -LiteralPath $Folder -Force
    if ($item.Parent.FullName -ne $vendor -or $item.LinkType -or
        $item.Name -notmatch '^PlainOpenPDF Dev(?:\.replacing-[0-9a-f]{32})?$') {
        throw "Refusing to replace an unexpected Dev location: $Folder"
    }
    $inventory = @(Get-DevFiles $Folder)
    $receipt = Get-Content -LiteralPath (Join-Path $Folder $manifest)
    if (-not (Test-Path -LiteralPath (Join-Path $Folder $filename) -PathType Leaf) -or
        -not $receipt -or (Compare-Object $inventory $receipt -CaseSensitive)) {
        throw "The Dev folder contains unrecognized changes. Left $Folder untouched."
    }
}

function Assert-DevClosed {
    if (Get-Process -Name 'plain-open-pdf-dev' -ErrorAction SilentlyContinue) {
        throw 'Close PlainOpenPDF Dev and retry. The Microsoft Store copy can stay open.'
    }
}

Assert-DevClosed
$revision = git -C $project rev-parse --short=10 HEAD
$stamp = [IO.File]::ReadAllText((Join-Path $dist 'assets/dev-build.txt')).Trim()
if ($LASTEXITCODE -ne 0 -or -not $revision -or -not $stamp.StartsWith("$revision | ")) {
    throw 'The Dev build is not from the current commit. Run refresh.ps1.'
}
$metadata = (Get-Item -LiteralPath (Join-Path $dist $filename)).VersionInfo
$version = & (Join-Path $project '.venv/Scripts/python.exe') -I -B -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1],"rb"))["project"]["version"])' (Join-Path $project 'pyproject.toml')
if ($LASTEXITCODE -ne 0 -or -not $version -or $metadata.FileDescription -cne 'PlainOpenPDF Dev' -or
    $metadata.ProductName -cne 'PlainOpenPDF Dev' -or $metadata.ProductVersion -notin @($version, "$version.0") -or
    $metadata.FileVersion -notin @($version, "$version.0")) {
    throw "Unexpected Dev executable identity or version. $metadata"
}
& (Join-Path $project 'scripts/nuitka/validate_release.ps1') -DistPath $dist -ExecutableName $filename
if ($LASTEXITCODE -ne 0) { throw 'Invalid Dev payload.' }
$files = @(Get-DevFiles $dist)
if ((Test-Path -LiteralPath (Join-Path $dist $manifest)) -or
    -not (Test-Path -LiteralPath (Join-Path $dist 'PySide6/qt-plugins/platforms/qoffscreen.dll'))) {
    throw 'Unexpected Dev distribution or missing offscreen Qt plugin.'
}
if (-not (Test-Path -LiteralPath $vendor)) { $null = New-Item -ItemType Directory -Path $vendor }
if ((Get-Item -LiteralPath $vendor -Force).LinkType) { throw "Linked vendor folder: $vendor" }
$updating = Test-Path -LiteralPath $dest
if ($updating) { Assert-DevInstall $dest }

$token = [guid]::NewGuid().ToString('N')
$stage = "$dest.staging-$token"
$previous = "$dest.replacing-$token"
if ((Test-Path -LiteralPath $stage) -or (Test-Path -LiteralPath $previous)) { throw 'Staging collision.' }
Write-Host "Testing a copy in $stage"
Copy-Item -LiteralPath $dist -Destination $stage -Recurse -Force
& (Join-Path $PSScriptRoot 'check_startup.ps1') -Executable (Join-Path $stage $filename)
if ((Compare-Object $files @(Get-DevFiles $stage) -CaseSensitive) -or
    (Compare-Object $files @(Get-DevFiles $dist) -CaseSensitive)) {
    throw 'Dev files changed during startup validation.'
}
[IO.File]::WriteAllLines((Join-Path $stage $manifest), [string[]]$files)
Assert-DevClosed
if ($updating) {
    Assert-DevInstall $dest
    Rename-Item -LiteralPath $dest -NewName (Split-Path $previous -Leaf)
}
try {
    Rename-Item -LiteralPath $stage -NewName (Split-Path $dest -Leaf)
} catch {
    if ($updating) { Rename-Item -LiteralPath $previous -NewName (Split-Path $dest -Leaf) }
    throw
}
Assert-DevInstall $dest
& $registration
if ($updating) {
    Assert-DevInstall $previous
    Remove-Item -LiteralPath $previous -Recurse -Force
}
Write-Host "Installed PlainOpenPDF Dev $version [$stamp] at $($plan.Executable)"
