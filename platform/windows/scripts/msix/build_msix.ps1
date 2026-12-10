<#
.SYNOPSIS
Packages the release standalone build as an MSIX for the Microsoft Store.

.DESCRIPTION
Copies build/standalone/main.dist into build/msix/layout, renders the package
icons from assets/icons/icon-github-readme.svg with ImageMagick, writes AppxManifest.xml, and
packs build/msix/plain-open-pdf-<version>.msix with makeappx. The Store signs
the package after upload, so the .msix is left unsigned.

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

$magick = (Get-Command magick -ErrorAction SilentlyContinue).Source
if (-not $magick) { throw 'ImageMagick (magick) is required to render the icons.' }
$makeappx = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\makeappx.exe' |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
if (-not $makeappx) { throw 'makeappx.exe not found; install the Windows SDK.' }

if (Test-Path $layout) { Remove-Item $layout -Recurse -Force }
New-Item -ItemType Directory -Force $layout | Out-Null
Copy-Item (Join-Path $dist '*') $layout -Recurse
$license = Join-Path $repoRoot 'LICENSE'
if (-not (Test-Path (Join-Path $layout 'LICENSE'))) { Copy-Item $license $layout }

$assets = Join-Path $layout 'Assets'
New-Item -ItemType Directory -Force $assets | Out-Null
function New-Icon([string] $Name, [int] $Width, [int] $Height, [int] $IconSize) {
    & $magick -background none -density 384 $iconSvg -resize "${IconSize}x${IconSize}" `
        -gravity center -extent "${Width}x${Height}" (Join-Path $assets $Name)
    if ($LASTEXITCODE -ne 0) { throw "ImageMagick failed on $Name." }
}
New-Icon 'StoreLogo.png' 50 50 50
New-Icon 'Square44x44Logo.png' 44 44 44
New-Icon 'Square44x44Logo.targetsize-256_altform-unplated.png' 256 256 256
New-Icon 'Square44x44Logo.targetsize-48_altform-unplated.png' 48 48 48
New-Icon 'Square44x44Logo.targetsize-24_altform-unplated.png' 24 24 24
New-Icon 'Square44x44Logo.targetsize-16_altform-unplated.png' 16 16 16
New-Icon 'Square150x150Logo.png' 150 150 120
New-Icon 'Wide310x150Logo.png' 310 150 120

$esc = [System.Security.SecurityElement]
$manifest = @"
<?xml version="1.0" encoding="utf-8"?>
<Package
  xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:uap3="http://schemas.microsoft.com/appx/manifest/uap/windows10/3"
  xmlns:uap5="http://schemas.microsoft.com/appx/manifest/uap/windows10/5"
  xmlns:desktop="http://schemas.microsoft.com/appx/manifest/desktop/windows10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap uap3 uap5 desktop rescap">
  <Identity Name="$($esc::Escape($IdentityName))" Publisher="$($esc::Escape($Publisher))"
    Version="$version" ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>$($esc::Escape($DisplayName))</DisplayName>
    <PublisherDisplayName>$($esc::Escape($PublisherDisplayName))</PublisherDisplayName>
    <Logo>Assets\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="en-us" />
  </Resources>
  <Applications>
    <Application Id="PlainOpenPDF" Executable="$exeName" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="$($esc::Escape($DisplayName))"
        Description="Read, search and lightly edit PDF files."
        BackgroundColor="transparent"
        Square150x150Logo="Assets\Square150x150Logo.png"
        Square44x44Logo="Assets\Square44x44Logo.png">
        <uap:DefaultTile Wide310x150Logo="Assets\Wide310x150Logo.png" />
      </uap:VisualElements>
      <Extensions>
        <uap3:Extension Category="windows.fileTypeAssociation">
          <uap3:FileTypeAssociation Name="pdf">
            <uap:DisplayName>PDF document</uap:DisplayName>
            <uap:SupportedFileTypes>
              <uap:FileType>.pdf</uap:FileType>
            </uap:SupportedFileTypes>
          </uap3:FileTypeAssociation>
        </uap3:Extension>
        <uap5:Extension Category="windows.appExecutionAlias">
          <uap5:AppExecutionAlias>
            <uap5:ExecutionAlias Alias="$exeName" />
          </uap5:AppExecutionAlias>
        </uap5:Extension>
      </Extensions>
    </Application>
  </Applications>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
"@
Set-Content -Path (Join-Path $layout 'AppxManifest.xml') -Value $manifest -Encoding utf8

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
