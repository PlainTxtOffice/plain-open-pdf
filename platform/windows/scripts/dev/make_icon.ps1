#requires -Version 7.3
# Derive a blue Dev tile from the same clipped artwork as the Windows icon.
$ErrorActionPreference = 'Stop'
$project = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$original = Join-Path $project '../../assets/icons/icon-github-readme.svg'
$icon = Join-Path $project 'assets/plain_open_pdf_dev.ico'
$artwork = [IO.File]::ReadAllText($original)
$colors = @{
    '#EC4257' = '#1CA1F2'; '#A9142B' = '#1639AB'; '#6E0A1B' = '#102461'
    '#7A0D1F' = '#132964'; '#E5384F' = '#1582EB'
}
foreach ($color in $colors.Keys) {
    if (-not $artwork.Contains($color)) { throw "Check the new master icon palette for $color." }
    $artwork = $artwork.Replace($color, $colors[$color])
}
# Draw the letters as outlines so regeneration doesn't depend on installed fonts.
$badge = @'
<rect x="56" y="149" width="144" height="65" rx="13" fill="#0B2055" stroke="#C4EBFF" stroke-width="4"/>
<path fill="none" stroke="#FFFFFF" stroke-width="9" stroke-linejoin="round" stroke-linecap="square"
      d="M74 165V198H84Q101 198 101 181.5T84 165Z M140 165H116V198H140 M116 181H135 M154 165L167 198L181 165"/>
'@
$artwork = $artwork.Insert($artwork.LastIndexOf('</svg>'), $badge)
$artwork | magick -background none -density 384 svg:- -resize 256x256 `
    -define icon:auto-resize=256,128,64,48,32,24,16 $icon
if ($LASTEXITCODE -ne 0) { throw 'ImageMagick could not generate the Dev icon.' }
