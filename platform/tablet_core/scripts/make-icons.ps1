<#
.SYNOPSIS
Generates the tablet apps' icons from the master, assets/icons/icon.svg.

.DESCRIPTION
iPad: one opaque 1024-pixel PNG in the app's AppIcon set; iPadOS applies the
rounded shape. Android: the foreground layer of the adaptive icon at each
density, the master's artwork without its red tile, scaled so that the
master's square fills the 72dp an adaptive icon always shows. The red tile
itself is the background layer, res/drawable/ic_launcher_background.xml.

The About screens show the icon with its rounded corners, so both platforms
also get a 512-pixel PNG made from assets/icons/icon-github-readme.svg, the
master clipped to rounded corners, which keeps its transparency: the iPad
image set AboutIcon and Android's res/drawable-nodpi/about_icon.png.

Run from anywhere after the master changes, then commit the results. Never
edit the generated files by hand. Needs ImageMagick 7 (`magick`).
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$platform = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$master = Join-Path (Split-Path -Parent $platform) 'assets\icons\icon.svg'
$svg = Get-Content -Raw $master

# iPad.
$appIcon = Join-Path $platform 'ios\PlainOpenPDF\Assets.xcassets\AppIcon.appiconset\AppIcon.png'
magick -background none -density 600 $master -resize 1024x1024 -alpha off $appIcon
if ($LASTEXITCODE -ne 0) { throw 'magick failed for the iPad icon.' }

# About screens: the rounded master at 512 pixels, transparent corners kept.
$rounded = Join-Path (Split-Path -Parent $platform) 'assets\icons\icon-github-readme.svg'
$aboutSet = Join-Path $platform 'ios\PlainOpenPDF\Assets.xcassets\AboutIcon.imageset'
New-Item -ItemType Directory -Force $aboutSet | Out-Null
magick -background none -density 600 $rounded -resize 512x512 -depth 8 (Join-Path $aboutSet 'AboutIcon.png')
if ($LASTEXITCODE -ne 0) { throw 'magick failed for the iPad About icon.' }
$contents = @'
{
  "images" : [
    {
      "filename" : "AboutIcon.png",
      "idiom" : "universal"
    }
  ],
  "info" : {
    "author" : "xcode",
    "version" : 1
  }
}
'@
Set-Content -Path (Join-Path $aboutSet 'Contents.json') -Value $contents -Encoding utf8NoBOM
$aboutAndroid = Join-Path $platform 'android\app\src\main\res\drawable-nodpi'
New-Item -ItemType Directory -Force $aboutAndroid | Out-Null
magick -background none -density 600 $rounded -resize 512x512 -depth 8 (Join-Path $aboutAndroid 'about_icon.png')
if ($LASTEXITCODE -ne 0) { throw 'magick failed for the Android About icon.' }

# Android: drop the tile and widen the view so 224 units span 72 of 108dp.
$tile = '<rect x="16" y="16" width="224" height="224" fill="url(#tile)"/>'
if (-not $svg.Contains($tile)) { throw 'The master no longer has the tile this script removes.' }
$foreground = $svg.Replace($tile, '').Replace('viewBox="16 16 224 224"', 'viewBox="-40 -40 336 336"')
if (-not $foreground.Contains('viewBox="-40 -40 336 336"')) { throw 'The master view box changed.' }
$temporary = Join-Path ([IO.Path]::GetTempPath()) 'plain-open-pdf-icon-foreground.svg'
Set-Content -Path $temporary -Value $foreground -Encoding utf8
try {
    $densities = @{ mdpi = 108; hdpi = 162; xhdpi = 216; xxhdpi = 324; xxxhdpi = 432 }
    foreach ($density in $densities.GetEnumerator()) {
        $folder = Join-Path $platform "android\app\src\main\res\mipmap-$($density.Key)"
        New-Item -ItemType Directory -Force $folder | Out-Null
        $size = $density.Value
        magick -background none -density 600 $temporary -resize "${size}x${size}" (Join-Path $folder 'ic_launcher_foreground.png')
        if ($LASTEXITCODE -ne 0) { throw "magick failed for $($density.Key)." }
    }
}
finally {
    Remove-Item $temporary -ErrorAction SilentlyContinue
}
Write-Host 'Icons written.'
