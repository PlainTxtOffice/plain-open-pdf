<#
.SYNOPSIS
Functions that build the MSIX package's icons, manifest, and resource index.

.DESCRIPTION
Dot-sourced by build_msix.ps1, and by tests/test_msix_layout.py on its own,
so the package layout can be checked without a Nuitka build.

File Explorer draws the icon of a file type the app owns from
Square44x44Logo at the size of the view, such as 256 pixels for Extra large
icons. It finds the sized copies only through the package's resource index,
resources.pri; without one it scales the 44-pixel image up, which looks
blurry.
#>

Set-StrictMode -Version Latest

# Sizes, in pixels, that File Explorer, the taskbar, and Start ask for.
$script:IconTargetSizes = @(16, 24, 32, 48, 256)

function Find-SdkTool([string] $Name) {
    $tool = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\$Name" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
    if (-not $tool) { throw "$Name not found; install the Windows SDK." }
    return $tool
}

function New-PackageIcons([string] $Assets, [string] $IconSvg, [string] $Magick) {
    New-Item -ItemType Directory -Force $Assets | Out-Null
    function New-Icon([string] $Name, [int] $Width, [int] $Height, [int] $IconSize) {
        & $Magick -background none -density 384 $IconSvg -resize "${IconSize}x${IconSize}" `
            -gravity center -extent "${Width}x${Height}" (Join-Path $Assets $Name)
        if ($LASTEXITCODE -ne 0) { throw "ImageMagick failed on $Name." }
    }
    New-Icon 'StoreLogo.png' 50 50 50
    New-Icon 'Square44x44Logo.png' 44 44 44
    foreach ($size in $script:IconTargetSizes) {
        # Plain copies for file type icons, unplated ones for the taskbar and Start.
        New-Icon "Square44x44Logo.targetsize-$size.png" $size $size $size
        New-Icon "Square44x44Logo.targetsize-${size}_altform-unplated.png" $size $size $size
    }
    New-Icon 'Square150x150Logo.png' 150 150 120
    New-Icon 'Wide310x150Logo.png' 310 150 120
}

function New-PackageManifest {
    param(
        [Parameter(Mandatory)] [string] $Path,
        [Parameter(Mandatory)] [string] $IdentityName,
        [Parameter(Mandatory)] [string] $Publisher,
        [Parameter(Mandatory)] [string] $PublisherDisplayName,
        [Parameter(Mandatory)] [string] $DisplayName,
        [Parameter(Mandatory)] [string] $Version,
        [Parameter(Mandatory)] [string] $ExeName
    )
    $esc = [System.Security.SecurityElement]
    # The file type association lists the app under Open with in File Explorer.
    # It never becomes the default app unless the user chooses it.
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
    Version="$Version" ProcessorArchitecture="x64" />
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
    <Application Id="PlainOpenPDF" Executable="$ExeName" EntryPoint="Windows.FullTrustApplication">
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
            <uap:Logo>Assets\Square44x44Logo.png</uap:Logo>
            <uap:SupportedFileTypes>
              <uap:FileType>.pdf</uap:FileType>
            </uap:SupportedFileTypes>
          </uap3:FileTypeAssociation>
        </uap3:Extension>
        <uap5:Extension Category="windows.appExecutionAlias">
          <uap5:AppExecutionAlias>
            <uap5:ExecutionAlias Alias="$ExeName" />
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
    Set-Content -Path $Path -Value $manifest -Encoding utf8
}

function New-ResourceIndex([string] $Layout, [string] $Makepri) {
    # Index only the icons and the manifest, not the thousands of program files,
    # in a staging folder; the paths it records match the layout's.
    $staging = Join-Path ([System.IO.Path]::GetTempPath()) "plain-open-pdf-pri-$([guid]::NewGuid())"
    New-Item -ItemType Directory $staging | Out-Null
    try {
        New-Item -ItemType Directory (Join-Path $staging 'Assets') | Out-Null
        Copy-Item (Join-Path $Layout 'Assets\*.png') (Join-Path $staging 'Assets')
        Copy-Item (Join-Path $Layout 'AppxManifest.xml') $staging
        $config = Join-Path $staging 'priconfig.xml'
        & $Makepri createconfig /cf $config /dq en-US /o | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'makepri createconfig failed.' }
        $index = Join-Path $staging 'resources.pri'
        & $Makepri new /pr $staging /cf $config /mn (Join-Path $staging 'AppxManifest.xml') /of $index /o | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'makepri new failed.' }
        Copy-Item $index (Join-Path $Layout 'resources.pri') -Force
    } finally {
        Remove-Item $staging -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Test-ResourceIndex([string] $Layout, [string] $Makepri) {
    # Fails unless the index lists every sized icon, plain and unplated.
    $index = Join-Path $Layout 'resources.pri'
    if (-not (Test-Path $index)) { throw "Missing $index." }
    $dump = Join-Path ([System.IO.Path]::GetTempPath()) "plain-open-pdf-pri-$([guid]::NewGuid()).xml"
    try {
        & $Makepri dump /if $index /of $dump /dt detailed /o | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'makepri dump failed.' }
        $text = Get-Content $dump -Raw
        foreach ($size in $script:IconTargetSizes) {
            foreach ($name in "Square44x44Logo.targetsize-$size.png", "Square44x44Logo.targetsize-${size}_altform-unplated.png") {
                if ($text -notmatch [regex]::Escape("<Value>Assets\$name</Value>")) {
                    throw "resources.pri does not list Assets\$name."
                }
            }
        }
    } finally {
        Remove-Item $dump -Force -ErrorAction SilentlyContinue
    }
}
