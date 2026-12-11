<#
.SYNOPSIS
Stand-in for signtool.exe that signs with Microsoft Artifact Signing.

.DESCRIPTION
The signtool plugin of Nuitka Commercial calls signtool with a certificate
from the Windows certificate store. Artifact Signing has no certificate in the
store: signtool reaches it through Microsoft's signing library and a settings
file. The build scripts give this script to the plugin as its signtool. It
signs the file the plugin names, the last argument, and ignores the plugin's
certificate and timestamp arguments.

The settings file is the one in the ARTIFACT_SIGNING_METADATA user environment
variable. The signing library comes with the Artifact Signing Client Tools;
ARTIFACT_SIGNING_DLIB overrides its path. See README.md beside this script.
#>
$ErrorActionPreference = 'Stop'

if ($args.Count -lt 2 -or $args[0] -ne 'sign') {
    Write-Error 'ArtifactSignTool.ps1 only handles: sign <options> <file>'
    exit 2
}
$file = [string]$args[-1]

Import-Module (Join-Path $PSScriptRoot 'ReleaseSigning.psm1') -ErrorAction Stop
$tools = Get-ArtifactSigningTools

# The signing library signs in through the Azure command-line tool.
$azFolder = Split-Path -Parent $tools.AzureCli
if (($env:PATH -split ';') -notcontains $azFolder) { $env:PATH = "$azFolder;$env:PATH" }

& $tools.SignTool sign /fd SHA256 /tr 'http://timestamp.acs.microsoft.com' /td SHA256 `
    /dlib $tools.Dlib /dmdf $tools.Metadata $file
exit $LASTEXITCODE
