$script:Publisher = 'Plain Text Office LLC'

function Get-ArtifactSigningTools {
    <#
    .SYNOPSIS
    Finds what a signing with Microsoft Artifact Signing needs on this machine.
    #>
    [CmdletBinding()]
    param()

    $metadata = [Environment]::GetEnvironmentVariable('ARTIFACT_SIGNING_METADATA', 'User')
    if (-not $metadata) { $metadata = $env:ARTIFACT_SIGNING_METADATA }
    if (-not $metadata) {
        throw '-Sign needs ARTIFACT_SIGNING_METADATA set to the path of the Artifact Signing settings file.'
    }
    if (-not (Test-Path -LiteralPath $metadata -PathType Leaf)) {
        throw "ARTIFACT_SIGNING_METADATA names a file that does not exist: $metadata"
    }
    $settings = Get-Content -LiteralPath $metadata -Raw | ConvertFrom-Json
    foreach ($name in 'Endpoint', 'CodeSigningAccountName', 'CertificateProfileName') {
        if (-not $settings.$name) { throw "The Artifact Signing settings file has no $name`: $metadata" }
    }

    $dlib = $env:ARTIFACT_SIGNING_DLIB
    if (-not $dlib) {
        $dlib = Join-Path $env:LOCALAPPDATA 'Microsoft\MicrosoftArtifactSigningClientTools\Azure.CodeSigning.Dlib.dll'
    }
    if (-not (Test-Path -LiteralPath $dlib -PathType Leaf)) {
        throw "The Artifact Signing library was not found: $dlib. Install it with: winget install -e --id Microsoft.Azure.ArtifactSigningClientTools"
    }

    $signTool = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe' -ErrorAction SilentlyContinue |
        Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1
    if (-not $signTool) { throw 'The 64-bit signtool.exe of the Windows SDK was not found.' }

    $azureCli = (Get-Command az.cmd -ErrorAction SilentlyContinue).Source
    if (-not $azureCli) { $azureCli = 'C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd' }
    if (-not (Test-Path -LiteralPath $azureCli -PathType Leaf)) {
        throw 'The Azure command-line tool was not found. Install it with: winget install -e --id Microsoft.AzureCLI'
    }

    [pscustomobject]@{ Metadata = $metadata; Dlib = $dlib; SignTool = $signTool.FullName; AzureCli = $azureCli }
}

function Get-ReleaseSigningArguments {
    <#
    .SYNOPSIS
    Returns the Nuitka arguments that sign the build, or nothing without -Sign.
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$PythonExecutable, [switch]$Sign)

    # Signing is opt-in: a test build has no use for a publisher signature.
    if (-not $Sign) {
        Write-Warning 'Building unsigned. Pass -Sign for a distribution build.'
        return
    }

    $plugins = & $PythonExecutable -m nuitka --plugin-list
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect the selected Nuitka installation (exit $LASTEXITCODE)."
    }
    if (-not ($plugins -match '^\s*signtool(?:\s|$)')) {
        throw '-Sign needs Nuitka Commercial, which provides the signtool plugin.'
    }

    $tools = Get-ArtifactSigningTools

    # Find a missing or expired Azure sign-in now, not after the long compile.
    # Only the expiry time is read; the token itself is never printed.
    $expires = & $tools.AzureCli account get-access-token --resource 'https://codesigning.azure.net' --query expiresOn --output tsv 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $expires) {
        throw '-Sign needs an Azure sign-in. Sign in with az login as the code signing setup guide describes, then build again.'
    }

    # The plugin signs only when it is given a certificate. The stand-in
    # signtool ignores the name: Artifact Signing supplies the certificate.
    $wrapper = Join-Path $PSScriptRoot 'artifact-signtool.cmd'
    return @('--enable-plugin=signtool', "--windows-signing-tool-path=$wrapper", "--windows-certificate-name=$script:Publisher")
}

function Assert-ReleaseSignature {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Expected signed executable was not produced: $Path"
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
    # Artifact Signing issues a new short-lived certificate every few days, so
    # the publisher is checked by name, not by thumbprint.
    $publisher = [regex]::Escape($script:Publisher)
    if ($signature.Status -ne 'Valid' -or
        $signature.SignerCertificate.Subject -notmatch "(^|, )O=$publisher(,|$)" -or
        $signature.SignerCertificate.Issuer -notmatch 'O=Microsoft Corporation' -or
        -not $signature.TimeStamperCertificate) {
        throw "Expected a valid, timestamped signature from $script:Publisher on '$Path' (status: $($signature.Status))."
    }
    Write-Host "Verified timestamped signature from $($signature.SignerCertificate.Subject) on '$Path'."
}

Export-ModuleMember -Function Get-ArtifactSigningTools, Get-ReleaseSigningArguments, Assert-ReleaseSignature
