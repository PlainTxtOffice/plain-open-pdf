#requires -Version 7.3
# One local command for the owner's guarded PC. Never build outside the queue.
[CmdletBinding()]
param(
    [string]$AdvisorRoot = (Join-Path $PSScriptRoot '../../../../../../../_tools/agent-workflow/scripts/coordination'),
    [string]$Queue = (Join-Path $AdvisorRoot '../computer_reservations.py')
)

$ErrorActionPreference = 'Stop'
$guard = Join-Path (Get-Item -LiteralPath $Queue).DirectoryName 'guard_build.py'
$advisor = (Resolve-Path -LiteralPath (Join-Path $AdvisorRoot 'advisor/plan_jobs.py')).Path
$queueScript = (Resolve-Path -LiteralPath $Queue).Path
if (Get-Process -Name 'plain-open-pdf-dev' -ErrorAction SilentlyContinue) {
    throw 'Close PlainOpenPDF Dev first. The Store edition can stay open.'
}
Push-Location (Join-Path $PSScriptRoot '../..')
try {
    $advice = python -I -B $advisor nuitka
    if ($LASTEXITCODE -ne 0) { throw 'Could not get scheduling advice for the Dev build.' }
    $request = ($advice | ConvertFrom-Json).requests[0]
    Write-Host "Nuitka scheduling advice: $($request.decision). $($request.detail)"
    # FIFO and the live guard decide when the one requested build can start.
    python -B $queueScript run --label 'PlainOpenPDF Dev' --minutes 20 -- `
        python -I -B $guard --project plain_open_pdf --kind nuitka -- ./scripts/nuitka/dev.ps1
    if ($LASTEXITCODE -ne 0) { throw "Dev build stopped ($LASTEXITCODE). The installed copy is unchanged." }
    & (Join-Path $PSScriptRoot 'install.ps1')
} finally { Pop-Location }
