#requires -Version 7.3
<#
.SYNOPSIS
Keeps the newest versions of each build output and deletes the older ones.

.DESCRIPTION
The build folder holds one installer, portable zip, Store package,
release folder and set of build reports per version, and they add up. This
script keeps the newest versions of each kind and deletes the rest. Released
files stay available on GitHub, so the local copies are not the only ones.

It also lists anything in the build folder that no build script makes, such
as a folder left by a one-off test, and deletes those only with
-RemoveLeftovers. It never touches anything outside the build folder.

The build scripts run it after a successful build.

.PARAMETER Keep
How many versions of each kind to keep: the newest and the ones before it.
The default, 2, keeps the current version and one previous version.

.PARAMETER BuildDirectory
The build folder. Defaults to build under the Windows project root.

.PARAMETER RemoveLeftovers
Also deletes the listed leftovers. Without it they are only reported.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateRange(1, 20)] [int]$Keep = 2,
    [string]$BuildDirectory,
    [switch]$RemoveLeftovers
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
if (-not $BuildDirectory) { $BuildDirectory = Join-Path $projectRoot 'build' }
$buildRoot = [IO.Path]::GetFullPath($BuildDirectory)
if (-not (Test-Path -LiteralPath $buildRoot -PathType Container)) {
    Write-Host "No build folder: $buildRoot"
    return
}

# Folders and files the build scripts make. Anything else is a leftover.
$knownFolders = @('installer', 'portable', 'onefile', 'msix', 'standalone', 'standalone-debug', 'nuitka-inputs')
# Build reports: -test from a test build, a version from a distribution build
# (kept like the other versioned outputs), and the older unversioned name.
$knownFilePattern = '^nuitka-.*-report(?:-test|-\d+(?:\.\d+){1,3})?\.xml$'
# Each kind of versioned output: where it is and how its name holds the version.
$kinds = @(
    @{ Name = 'installer'; Folder = 'installer'; Pattern = '^.+-(\d+(?:\.\d+){1,3})-setup\.exe$' }
    @{ Name = 'portable zip'; Folder = 'portable'; Pattern = '^.+-(\d+(?:\.\d+){1,3})-portable\.zip$' }
    # Old onefile builds, kept so their files still get cleaned.
    @{ Name = 'portable executable'; Folder = 'onefile'; Pattern = '^.+-(\d+(?:\.\d+){1,3})-portable\.exe$' }
    @{ Name = 'Store package'; Folder = 'msix'; Pattern = '^.+-(\d+(?:\.\d+){1,3})\.msix$' }
    @{ Name = 'release folder'; Folder = ''; Pattern = '^release-(\d+(?:\.\d+){1,3})(?:-.+)?$' }
    @{ Name = 'build report'; Folder = ''; Pattern = '^nuitka-.+-report-(\d+(?:\.\d+){1,3})\.xml$' }
)

function Get-ItemSize {
    param([IO.FileSystemInfo]$Item)
    if ($Item -is [IO.FileInfo]) { return $Item.Length }
    $sum = [long]0
    foreach ($file in Get-ChildItem -LiteralPath $Item.FullName -Recurse -File -Force) {
        $sum += $file.Length
    }
    return $sum
}

function Format-Size {
    param([long]$Bytes)
    return '{0:N0} MB' -f [math]::Round($Bytes / 1MB)
}

$freed = [long]0
foreach ($kind in $kinds) {
    $folder = if ($kind.Folder) { Join-Path $buildRoot $kind.Folder } else { $buildRoot }
    if (-not (Test-Path -LiteralPath $folder -PathType Container)) { continue }
    $versioned = foreach ($item in Get-ChildItem -LiteralPath $folder -Force) {
        if ($item.Name -match $kind.Pattern) {
            [pscustomobject]@{ Item = $item; Version = [version]$Matches[1] }
        }
    }
    # A release folder and its logs folder share a version and go together.
    $versions = @($versioned | ForEach-Object { $_.Version } | Sort-Object -Unique -Descending)
    $kept = @($versions | Select-Object -First $Keep)
    foreach ($entry in $versioned) {
        if ($kept -contains $entry.Version) { continue }
        $size = Get-ItemSize $entry.Item
        if ($PSCmdlet.ShouldProcess($entry.Item.FullName, "Delete old $($kind.Name)")) {
            Remove-Item -LiteralPath $entry.Item.FullName -Recurse -Force
            $freed += $size
            Write-Host "Deleted old $($kind.Name): $($entry.Item.Name) ($(Format-Size $size))"
        }
    }
}

$releasePattern = ($kinds | Where-Object { $_.Name -eq 'release folder' }).Pattern
foreach ($item in Get-ChildItem -LiteralPath $buildRoot -Force) {
    $known = if ($item -is [IO.DirectoryInfo]) {
        $knownFolders -contains $item.Name -or $item.Name -match $releasePattern
    } else {
        $item.Name -match $knownFilePattern
    }
    if ($known) { continue }
    $size = Get-ItemSize $item
    if (-not $RemoveLeftovers) {
        Write-Host "Leftover, not made by a build script: $($item.Name) ($(Format-Size $size)). Pass -RemoveLeftovers to delete it."
        continue
    }
    if ($PSCmdlet.ShouldProcess($item.FullName, 'Delete leftover')) {
        Remove-Item -LiteralPath $item.FullName -Recurse -Force
        $freed += $size
        Write-Host "Deleted leftover: $($item.Name) ($(Format-Size $size))"
    }
}
Write-Host "Build cleanup freed $(Format-Size $freed), keeping $Keep version(s) of each kind."
