<#
.SYNOPSIS
Packages the release standalone build as an MSIX for the Microsoft Store.

.DESCRIPTION
Copies build/standalone/main.dist into build/msix/layout, renders the package
icons from assets/icons/icon-github-readme.svg with ImageMagick, writes AppxManifest.xml,
builds the resource index (resources.pri) with makepri, and packs
build/msix/plain-open-pdf-<version>.msix with makeappx. The layout functions
are in package_layout.ps1. The Store signs the package after upload, so the
.msix is left unsigned.

Run scripts/nuitka/standalone.ps1 first. The identity values come from Partner
Center: Product management > Product identity.

.PARAMETER IdentityName
Package/Identity/Name from Partner Center.

.PARAMETER Publisher
Package/Identity/Publisher from Partner Center, such as CN=XXXXXXXX-....

.PARAMETER PublisherDisplayName
Package/Properties/PublisherDisplayName from Partner Center.

.PARAMETER Register
Registers the unpacked layout for a local test instead of packing it. Needs
Developer Mode. Remove it afterwards with Remove-AppxPackage.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $IdentityName,
    [Parameter(Mandatory)] [string] $Publisher,
    [Parameter(Mandatory)] [string] $PublisherDisplayName,
    [string] $DisplayName = 'PlainOpenPDF',
    [switch] $Register
)

# Use the shared agent-workflow queue once, including for direct terminal runs.
$queueHook = Join-Path $PSScriptRoot '../../../../../../../_tools/agent-workflow/queue/hooks/queue-build.ps1'
if (Test-Path -LiteralPath $queueHook -PathType Leaf -ErrorAction Stop) {
    $buildRequest = @{ ScriptPath = $PSCommandPath; Parameters = $PSBoundParameters }
    & $queueHook $buildRequest
    if ($buildRequest.ContainsKey('ExitCode')) { exit $buildRequest.ExitCode }
    if (-not $buildRequest['RunHere']) { throw 'Missing PC build reservation.' }
} elseif (Get-Command agent-workflow -CommandType Application -ErrorAction SilentlyContinue) {
    throw 'The agent-workflow build queue is missing. Nothing started.'
}

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$windowsRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$repoRoot = Resolve-Path (Join-Path $windowsRoot '..\..')
$dist = Join-Path $windowsRoot 'build\standalone\main.dist'
$outDir = Join-Path $windowsRoot 'build\msix'
$layout = Join-Path $outDir 'layout'
# Desktop icons use the rounded README copy of the master icon (see AGENTS.md).
$iconSvg = Join-Path $repoRoot 'assets\icons\icon-github-readme.svg'
$exeName = 'plain-open-pdf.exe'

if (-not (Test-Path (Join-Path $dist $exeName))) {
    throw "Missing $dist\$exeName. Run scripts/nuitka/standalone.ps1 first."
}

$pyproject = Get-Content (Join-Path $windowsRoot 'pyproject.toml') -Raw
if ($pyproject -notmatch '(?m)^version\s*=\s*"(\d+)\.(\d+)\.(\d+)"') {
    throw 'Could not read a plain X.Y.Z version from pyproject.toml.'
}
# The Store requires the fourth part of an MSIX version to be 0.
$version = "$($Matches[1]).$($Matches[2]).$($Matches[3]).0"
$exeVersion = (Get-Item (Join-Path $dist $exeName)).VersionInfo.ProductVersion
if ($exeVersion -ne $version) {
    throw "Standalone build is $exeVersion but pyproject.toml says $version. Rebuild first."
}

. (Join-Path $PSScriptRoot 'package_layout.ps1')
$magick = (Get-Command magick -ErrorAction SilentlyContinue).Source
if (-not $magick) { throw 'ImageMagick (magick) is required to render the icons.' }
$makeappx = Find-SdkTool 'makeappx.exe'
$makepri = Find-SdkTool 'makepri.exe'

if (Test-Path $layout) { Remove-Item $layout -Recurse -Force }
New-Item -ItemType Directory -Force $layout | Out-Null
Copy-Item (Join-Path $dist '*') $layout -Recurse
$license = Join-Path $repoRoot 'LICENSE'
if (-not (Test-Path (Join-Path $layout 'LICENSE'))) { Copy-Item $license $layout }

New-PackageIcons -Assets (Join-Path $layout 'Assets') -IconSvg $iconSvg -Magick $magick
New-PackageManifest -Path (Join-Path $layout 'AppxManifest.xml') -IdentityName $IdentityName `
    -Publisher $Publisher -PublisherDisplayName $PublisherDisplayName -DisplayName $DisplayName `
    -Version $version -ExeName $exeName
# The resource index lets File Explorer pick a sized icon instead of scaling the 44-pixel one.
New-ResourceIndex -Layout $layout -Makepri $makepri
Test-ResourceIndex -Layout $layout -Makepri $makepri

if ($Register) {
    Add-AppxPackage -Register (Join-Path $layout 'AppxManifest.xml')
    Write-Host "Registered $IdentityName $version from $layout"
    return
}

$msix = Join-Path $outDir "plain-open-pdf-$($version.Substring(0, $version.Length - 2)).msix"
if (Test-Path $msix) { Remove-Item $msix -Force }
& $makeappx pack /d $layout /p $msix /o
if ($LASTEXITCODE -ne 0) { throw 'makeappx pack failed.' }
Write-Host "Packed $msix"
# Keep the current and the previous version of each build output; see
# scripts/clean_builds.ps1.
$cleanup = Join-Path $PSScriptRoot '..\clean_builds.ps1'
if (Test-Path -LiteralPath $cleanup) { & $cleanup }
