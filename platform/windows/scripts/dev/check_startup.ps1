#requires -Version 7.3
# Test a staged copy, with a disposable profile and a unique launch endpoint.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Executable)

$ErrorActionPreference = 'Stop'
if ((Split-Path $Executable -Leaf) -ne 'plain-open-pdf-dev.exe' -or
    -not (Test-Path -LiteralPath (Join-Path (Split-Path $Executable) 'assets/dev-build.txt'))) {
    throw 'Expected the staged Dev executable.'
}
$testUser = "plainopenpdf-test-$([guid]::NewGuid().ToString('N'))"
$profileRoot = Join-Path ([IO.Path]::GetTempPath()) $testUser
$null = New-Item -ItemType Directory -Path $profileRoot
$start = [Diagnostics.ProcessStartInfo]::new($Executable)
$start.UseShellExecute = $false
$start.CreateNoWindow = $true
$start.WindowStyle = 'Hidden'
$start.WorkingDirectory = Split-Path $Executable
$start.Environment['QT_QPA_PLATFORM'] = 'offscreen'
$start.Environment['LOCALAPPDATA'] = $profileRoot
# getpass.getuser() considers these variables in order.
foreach ($variable in 'LOGNAME', 'USER', 'LNAME', 'USERNAME') { $start.Environment[$variable] = $testUser }
$digest = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($testUser))
$userKey = [Convert]::ToHexString($digest).Substring(0, 16).ToLowerInvariant()
$endpoint = "plainopenpdf.viewer.dev.$userKey.$([Diagnostics.Process]::GetCurrentProcess().SessionId)"
$socket = [IO.Pipes.NamedPipeClientStream]::new('.', $endpoint)
$primary = $secondary = $null
try {
    $primary = [Diagnostics.Process]::Start($start)
    $socket.Connect(30000)
    $socket.Dispose()
    if ($primary.HasExited) { throw 'Dev exited before it could accept a document.' }
    $secondary = [Diagnostics.Process]::Start($start)
    if (-not $secondary.WaitForExit(15000) -or $secondary.ExitCode -ne 0 -or $primary.HasExited) {
        throw 'A second Dev launch did not return to the first Dev instance.'
    }
    $log = Join-Path $profileRoot 'plain-open-pdf-dev/logs/PlainOpenPDF_Dev.log'
    if (-not (Test-Path -LiteralPath $log -PathType Leaf) -or
        (Test-Path -LiteralPath (Join-Path $profileRoot 'plain-open-pdf')) -or
        (Select-String -LiteralPath $log -Pattern ' ERROR | CRITICAL ' -Quiet)) {
        throw 'Unexpected Dev profile or startup error.'
    }
} catch {
    Write-Warning "Dev check failed. See $profileRoot"
    throw
} finally {
    $socket.Dispose()
    # Only these two child processes were started with our disposable profile.
    foreach ($child in $secondary, $primary) {
        if ($null -eq $child) { continue }
        if (-not $child.HasExited) { $child.Kill(); $child.WaitForExit() }
        $child.Dispose()
    }
}
$scratch = Get-Item -LiteralPath $profileRoot
if ($scratch.Parent.FullName -ne [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetTempPath()) -or
    $scratch.Name -ne $testUser -or $scratch.LinkType -or
    (Get-ChildItem -LiteralPath $profileRoot -Force -Recurse -Attributes ReparsePoint)) {
    throw "Unexpected Dev test directory. Left $profileRoot untouched."
}
Remove-Item -LiteralPath $scratch.FullName -Recurse -Force
Write-Host 'Dev started offscreen, used its own profile and received a second launch.'
