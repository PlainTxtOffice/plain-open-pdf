<#
.SYNOPSIS
Builds the tablet core libraries that the Android tablet app loads through JNI.

.DESCRIPTION
Cross-compiles platform/tablet_core/ffi_jni for each Android ABI and copies
the results to platform/android/app/src/main/jniLibs, where Gradle packages
them. The libraries are not committed: run this after cloning and after any
change to the tablet core or the engines, before a Gradle build.

Needs: rustup with the Android targets named below and the Android NDK. The
SDK location is read from platform/android/local.properties.
#>
[CmdletBinding()]
param(
    [string]$NdkVersion = '28.2.13676358',
    [int]$ApiLevel = 29
)

# Use the shared agent-workflow queue once, including for direct terminal runs.
$queueHook = Join-Path $PSScriptRoot '../../../../../../_tools/agent-workflow/queue/hooks/queue-build.ps1'
if (Test-Path -LiteralPath $queueHook -PathType Leaf -ErrorAction Stop) {
    $buildRequest = @{ ScriptPath = $PSCommandPath; Parameters = $PSBoundParameters }
    & $queueHook $buildRequest
    if ($buildRequest.ContainsKey('ExitCode')) { exit $buildRequest.ExitCode }
    if (-not $buildRequest['RunHere']) { throw 'Missing PC build reservation.' }
} elseif (Get-Command agent-workflow -CommandType Application -ErrorAction SilentlyContinue) {
    throw 'The agent-workflow build queue is missing. Nothing started.'
}

$ErrorActionPreference = 'Stop'
$core = Split-Path -Parent $PSScriptRoot
$androidRoot = Join-Path (Split-Path -Parent $core) 'android'

$sdkLine = Get-Content (Join-Path $androidRoot 'local.properties') | Where-Object { $_ -match '^sdk\.dir=' }
if (-not $sdkLine) { throw 'platform/android/local.properties has no sdk.dir line.' }
$sdk = ($sdkLine -replace '^sdk\.dir=', '') -replace '\\\\', '\' -replace '\\:', ':'
$bin = Join-Path $sdk "ndk\$NdkVersion\toolchains\llvm\prebuilt\windows-x86_64\bin"
if (-not (Test-Path $bin)) { throw "NDK $NdkVersion is not installed under $sdk." }

# Android ABI, Rust target, and the NDK's compiler prefix for it: 64-bit ARM
# for tablets, x86_64 for the emulator.
$abis = @(
    @('arm64-v8a', 'aarch64-linux-android', 'aarch64-linux-android'),
    @('x86_64', 'x86_64-linux-android', 'x86_64-linux-android')
)

# Google Play requires libraries that load on devices with 16 KB memory pages.
$env:RUSTFLAGS = '-C link-arg=-Wl,-z,max-page-size=16384'
Push-Location $core
try {
    foreach ($abi in $abis) {
        $name, $target, $prefix = $abi
        $variable = 'CARGO_TARGET_' + $target.ToUpper().Replace('-', '_') + '_LINKER'
        Set-Item "env:$variable" (Join-Path $bin "$prefix$ApiLevel-clang.cmd")
        cargo build --release --locked -p plain_open_pdf_core_jni --target $target
        if ($LASTEXITCODE -ne 0) { throw "cargo build failed for $target." }
        $out = Join-Path $androidRoot "app\src\main\jniLibs\$name"
        New-Item -ItemType Directory -Force $out | Out-Null
        $library = Join-Path $out 'libplain_open_pdf_core.so'
        Copy-Item (Join-Path $core "target\$target\release\libplain_open_pdf_core.so") $library -Force
        $alignments = & (Join-Path $bin 'llvm-readelf.exe') -l $library |
            Select-String 'LOAD' | ForEach-Object { ($_.Line -split '\s+')[-1] } | Sort-Object -Unique
        if ($alignments | Where-Object { [Convert]::ToInt64($_, 16) -lt 0x4000 }) {
            throw "$name is not aligned for 16 KB pages: $alignments"
        }
        $size = [math]::Round((Get-Item $library).Length / 1MB, 2)
        Write-Host "$name built, $size MB, aligned to $($alignments -join ', ')"
    }
}
finally {
    Pop-Location
    Remove-Item env:RUSTFLAGS -ErrorAction SilentlyContinue
}
