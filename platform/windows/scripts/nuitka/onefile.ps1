#requires -Version 7.3
# Build Plain Open PDF; paths resolve from platform/windows, not the caller.
[CmdletBinding()]
param(
    [string]$PythonExecutable = '.venv/Scripts/python.exe',
    [string]$OutputDirectory,
    [string]$OutputFilename,
    [switch]$UseCurrentDefaultPaths,
    [switch]$ResetRuntimeDefaults,
    [switch]$Sign,
    [ValidateSet('msvc', 'clang', 'mingw64')]
    [string]$Compiler = 'clang',
    [string]$MsvcVersion = 'latest',
    [ValidateRange(1, 64)]
    [int]$Jobs = 4,
    [ValidateSet('yes', 'no', 'auto')]
    [string]$Lto = 'no',
    [switch]$LowMemory,
    [switch]$ShowBackendCommands,
    [switch]$NoStopRunningOutput
)

function Resolve-ProjectPath {
    param([string]$ProjectRoot, [string]$Path)
    if ([IO.Path]::IsPathRooted($Path)) { return [IO.Path]::GetFullPath($Path) }
    return [IO.Path]::GetFullPath((Join-Path $ProjectRoot $Path))
}

function Get-BuildConfiguration {
    param([string]$ProjectRoot, [string]$PythonExecutable, [string]$OutputDirectory,
          [string]$OutputFilename, [string]$Variant)
    $pythonPath = Resolve-ProjectPath $ProjectRoot $PythonExecutable
    if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
        throw "Build interpreter does not exist: $pythonPath. Pass -PythonExecutable to use another interpreter."
    }
    $pyprojectPath = Join-Path $ProjectRoot 'pyproject.toml'
    $metadata = & $pythonPath -X utf8 -c 'import json,sys,tomllib; print(json.dumps(tomllib.load(open(sys.argv[1], "rb"))))' $pyprojectPath
    if ($LASTEXITCODE -ne 0) { throw "Cannot read project metadata from $pyprojectPath." }
    $metadata = $metadata | ConvertFrom-Json
    $product = $metadata.tool.'plain-open-pdf'.packaging
    foreach ($key in @('title', 'company-name', 'copyright')) {
        if (-not $product.$key) { throw "Set $key under [tool.plain-open-pdf.packaging] in $pyprojectPath." }
    }
    $version = $metadata.project.version
    if ($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$' -or
        @($version.Split('.') | Where-Object { [decimal]$_ -gt 65535 }).Count) {
        throw "Project version '$version' is not valid Windows version metadata."
    }
    if ($metadata.project.name -notmatch '^[a-z0-9]+(?:-[a-z0-9]+)*$') {
        throw 'Project name must be a lowercase hyphenated slug for download filenames.'
    }
    # The version resource ships to users, so template placeholders must not.
    foreach ($value in @($version, $product.title, $product.'company-name', $product.copyright)) {
        if ($value -match 'replace-me') { throw "Project metadata '$value' is still a placeholder." }
    }
    if (-not $OutputFilename) { $OutputFilename = "$($metadata.project.name)-$version-portable.exe" }
    if ([IO.Path]::GetFileName($OutputFilename) -ne $OutputFilename -or
        [IO.Path]::GetExtension($OutputFilename) -ne '.exe') {
        throw 'OutputFilename must be a filename ending in .exe, without directories.'
    }
    if (-not $OutputDirectory) { $OutputDirectory = "build/$Variant" }
    $icon = Join-Path $ProjectRoot 'assets/plain_open_pdf.ico'
    if (-not (Test-Path -LiteralPath $icon -PathType Leaf)) {
        throw "Missing icon: $icon. Generate it from assets/icons/icon.svg at the repository root."
    }
    # The DejaVu fonts are git-ignored downloads; bundle them only when present.
    $fonts = @(Get-ChildItem -LiteralPath (Join-Path $ProjectRoot 'assets/fonts') -Filter '*.ttf' -File -ErrorAction SilentlyContinue)
    [PSCustomObject]@{
        Python = $pythonPath; Output = Resolve-ProjectPath $ProjectRoot $OutputDirectory
        Filename = $OutputFilename; Variant = $Variant
        Report = Join-Path $ProjectRoot "build/nuitka-$Variant-report.xml"
        Title = $product.title; Version = $version
        Company = $product.'company-name'; Copyright = $product.copyright
        AppDataName = $metadata.tool.'plain-open-pdf'.'app-data-dir'; Icon = $icon; Fonts = $fonts
        RepositoryRoot = [IO.Path]::GetFullPath((Join-Path $ProjectRoot '../..'))
    }
}

function Test-ClangCompiler {
    if (Get-Command 'clang-cl.exe' -ErrorAction SilentlyContinue) { return $true }
    $vswhere = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { return $false }
    foreach ($installPath in @(& $vswhere -products * -property installationPath)) {
        if (Test-Path -LiteralPath (Join-Path $installPath 'VC\Tools\Llvm\x64\bin\clang-cl.exe')) { return $true }
    }
    return $false
}

function Get-CompilerArguments {
    param($Configuration, [string]$Compiler, [string]$MsvcVersion)
    switch ($Compiler) {
        'msvc' { return @("--msvc=$MsvcVersion") }
        'clang' {
            if (-not (Test-ClangCompiler)) {
                throw "Visual Studio clang-cl was not found. Install Visual Studio's clang component or pass -Compiler msvc."
            }
            return @('--clang')
        }
        'mingw64' {
            $pythonVersion = & $Configuration.Python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'
            if ([version]$pythonVersion -ge [version]'3.13') {
                throw "Nuitka cannot use MinGW64 with Python $pythonVersion. Pass -Compiler msvc or -Compiler clang."
            }
            return @('--mingw64')
        }
    }
}

function Get-SigningThumbprint {
    param([switch]$Commercial)
    # Signing is opt-in: each signed file is one metered cloud signing.
    if (-not $Commercial) { throw '-Sign needs Nuitka Commercial, which provides the signtool plugin.' }
    $thumbprint = $env:WINDOWS_CERTIFICATE_SHA1
    if (-not $thumbprint) {
        $thumbprint = [Environment]::GetEnvironmentVariable('WINDOWS_CERTIFICATE_SHA1', 'User')
    }
    if (-not $thumbprint) { throw '-Sign needs WINDOWS_CERTIFICATE_SHA1; see scripts/nuitka/README.md.' }
    $thumbprint = $thumbprint -replace '\s', ''
    if ($thumbprint -notmatch '^[0-9a-fA-F]{40}$') {
        throw 'WINDOWS_CERTIFICATE_SHA1 must contain 40 hexadecimal characters.'
    }
    return $thumbprint
}

function Get-NuitkaArguments {
    param($Configuration, [string]$ConsoleMode, [string[]]$CompilerArguments, [int]$Jobs,
          [string]$Lto, [switch]$LowMemory, [switch]$ShowBackendCommands, [switch]$Commercial, [switch]$DebugBuild,
          [string]$Thumbprint, [string]$ProtectionPlugin, [string]$Salt)
    $arguments = @(
        '-m', 'nuitka', '--enable-plugin=pyside6', "--windows-console-mode=$ConsoleMode",
        '--assume-yes-for-downloads', "--jobs=$Jobs", "--lto=$Lto",
        "--output-filename=$($Configuration.Filename)", "--output-dir=$($Configuration.Output)",
        "--report=$($Configuration.Report)",
        "--windows-icon-from-ico=$($Configuration.Icon)",
        "--product-name=$($Configuration.Title)", "--file-version=$($Configuration.Version)",
        # Windows names the app by its file description in Open With and
        # Task Manager, so it carries the title, not the long description.
        "--product-version=$($Configuration.Version)", "--file-description=$($Configuration.Title)",
        "--company-name=$($Configuration.Company)", "--copyright=$($Configuration.Copyright)",
        # Bundle data files one by one so screenshots and local state never ship.
        "--include-data-files=$($Configuration.Icon)=assets/plain_open_pdf.ico"
    )
    foreach ($font in $Configuration.Fonts) {
        $arguments += "--include-data-files=$($font.FullName)=assets/fonts/$($font.Name)"
    }
    $arguments += $CompilerArguments
    if ($LowMemory) { $arguments += '--low-memory' }
    if ($ShowBackendCommands) { $arguments += '--show-scons' }
    if ($Commercial) {
        $arguments += "--enable-plugin=$ProtectionPlugin"
        # The protection plug-in also encrypts tracebacks unless told not to.
        if ($ProtectionPlugin -eq 'protection') { $arguments += '--no-encrypt-tracebacks' }
        if ($Salt) { $arguments += "--data-hiding-salt-value=$Salt" }
    }
    if ($Commercial -and -not $DebugBuild) {
        $arguments += '--enable-plugin=anti-debugger'
    }
    if ($Thumbprint) {
        $arguments += '--enable-plugin=signtool', "--windows-certificate-sha1=$Thumbprint"
    } elseif (-not $DebugBuild) {
        Write-Warning 'Building unsigned. Pass -Sign for a distribution build.'
    }
    return $arguments
}

function Show-PersistedData {
    param($Configuration, [switch]$Portable, [switch]$ResetRuntimeDefaults)
    $localRoot = $env:LOCALAPPDATA
    if (-not $localRoot) { $localRoot = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'AppData/Local' }
    $appDataName = $Configuration.AppDataName
    if ($appDataName -ne 'plain-open-pdf') {
        throw "Unexpected application data folder '$appDataName'; review the reset targets before building."
    }
    # The names after the current one are pre-rename names: a compiled build
    # adopts such a folder at startup, so a reset must cover them too. Keep
    # them in sync with LEGACY_*_DIR_NAMES in plain_open_pdf/config/path_handler.py.
    $localNames = @($appDataName, 'open-pdf', 'Open PDF')
    $portableNames = @("$appDataName-data", 'open-pdf-data', 'Open PDF Data')
    $allowed = $localNames + $portableNames
    $paths = @($localNames | ForEach-Object { Join-Path $localRoot $_ })
    if ($Portable) { $paths += $portableNames | ForEach-Object { Join-Path $Configuration.Output $_ } }
    foreach ($path in $paths) {
        $absolutePath = [IO.Path]::GetFullPath($path)
        if (-not (Test-Path -LiteralPath $absolutePath)) { continue }
        if (-not $ResetRuntimeDefaults) {
            Write-Warning "Persisted data at $absolutePath may affect smoke tests. Pass -ResetRuntimeDefaults to delete it."
            continue
        }
        $target = Get-Item -LiteralPath $absolutePath -Force
        $resolved = [IO.Path]::GetFullPath($target.FullName)
        if ($resolved -ne $absolutePath -or $target.Name -notin $allowed -or -not $target.PSIsContainer) {
            throw "Refusing unexpected reset target: $resolved"
        }
        $entries = @($target) + @(Get-ChildItem -LiteralPath $resolved -Recurse -Force)
        if ($entries | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }) {
            throw "Refusing to reset linked application data: $resolved"
        }
        try { Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction Stop }
        catch { throw "Cannot reset $resolved. Close running instances of $($Configuration.Title) and retry. $_" }
    }
}

function Stop-RunningOutput {
    param([string]$ExecutablePath)
    $running = @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
            try { $_.Path -eq $ExecutablePath } catch { $false }
        })
    if ($running.Count -eq 0) { return }
    $processIds = @($running | ForEach-Object { $_.Id })
    Stop-Process -Id $processIds -Force -ErrorAction Stop
    Wait-Process -Id $processIds -Timeout 10 -ErrorAction SilentlyContinue
}

function Invoke-Nuitka {
    param($Configuration, [string[]]$NuitkaArguments, [string]$ProjectRoot, [string]$Salt)
    $null = New-Item -ItemType Directory -Path $Configuration.Output -Force
    [IO.Directory]::CreateDirectory((Split-Path $Configuration.Report)) | Out-Null
    $logPath = Join-Path $Configuration.Output "nuitka-$($Configuration.Variant)-build.log"
    Write-Host "Output directory: $($Configuration.Output) (build log: $logPath)"
    Push-Location $ProjectRoot
    try {
        $pythonPath = $Configuration.Python
        # Native stderr becomes ErrorRecord objects; display their text normally.
        # Nuitka prints its options, so keep the salt out of the output and log.
        & $pythonPath @NuitkaArguments 2>&1 |
            ForEach-Object { if ($Salt) { $_.ToString().Replace($Salt, '***') } else { $_.ToString() } } |
            Tee-Object -FilePath $logPath | Out-Host
        $nuitkaExitCode = $LASTEXITCODE
        if ($nuitkaExitCode -ne 0) { throw "Nuitka failed with exit code $nuitkaExitCode. See $logPath." }
    } finally { Pop-Location }
}

function Invoke-PrivacyScan {
    param($Configuration, [string]$ProjectRoot, [string]$DistPath)
    $scan = @'
"""Report developer identifiers in unpacked distribution files."""

import json
import os
import sys
import tomllib
from pathlib import Path

SCANNED_SUFFIXES = {".exe", ".json", ".toml", ".ini", ".cfg", ".txt", ".env"}


def scan(dist: Path, project: Path, repository: Path) -> list[dict[str, str]]:
    """Scan bounded chunks for UTF-8 and UTF-16LE identifiers."""
    if not dist.is_dir():
        message = f"Distribution folder does not exist: {dist}"
        raise ValueError(message)
    metadata = tomllib.loads(
        (project / "pyproject.toml").read_text(encoding="utf-8"),
    )
    terms = {os.environ.get("USERNAME", ""), str(project), str(repository)}
    terms.update(
        author.get("email", "")
        for author in metadata["project"].get("authors", [])
    )
    terms.update({project.as_posix(), repository.as_posix()})
    patterns = [
        (term, term.encode(encoding))
        for term in terms
        if term
        for encoding in ("utf-8", "utf-16le")
    ]
    overlap = max(len(pattern) for _, pattern in patterns) - 1
    hits: list[dict[str, str]] = []
    for path in dist.rglob("*"):
        if not path.is_file() or (
            path.suffix.lower() not in SCANNED_SUFFIXES
            and path.name.lower() != "main.dll"
        ):
            continue
        found: set[str] = set()
        with path.open("rb") as stream:
            tail = b""
            while chunk := stream.read(1024 * 1024):
                block = tail + chunk
                found.update(
                    term for term, pattern in patterns if pattern in block
                )
                tail = block[-overlap:]
        hits.extend({"term": term, "file": str(path)} for term in sorted(found))
    return hits


if __name__ == "__main__":
    sys.stdout.write(
        json.dumps(scan(*(Path(arg).resolve() for arg in sys.argv[1:]))),
    )
'@
    $hits = & $Configuration.Python -X utf8 -c $scan $DistPath $ProjectRoot $Configuration.RepositoryRoot
    if ($LASTEXITCODE -ne 0) { throw "Privacy scan could not inspect $DistPath." }
    foreach ($hit in @($hits | ConvertFrom-Json)) {
        Write-Warning "Privacy scan found '$($hit.term)' in $($hit.file)"
    }
}

function Test-CommercialNuitka {
    param([string]$PythonPath)
    $plugins = & $PythonPath -m nuitka --plugin-list 2>&1
    if ($LASTEXITCODE -ne 0) { throw 'Cannot list Nuitka plugins. Install Nuitka in the selected interpreter.' }
    # Nuitka Commercial lists data-hiding up to 4.3. From 4.4.2 that plug-in is
    # gone and its options belong to protection. Match the name at the start of
    # a line: other plug-ins' lines end with "(commercial, protection)".
    $pluginText = $plugins -join "`n"
    $protectionPlugin = ''
    foreach ($name in 'data-hiding', 'protection') {
        if (-not $protectionPlugin -and $pluginText -match ('(?m)^\s*{0}(?:\s|$)' -f $name)) {
            $protectionPlugin = $name
        }
    }
    if (-not $protectionPlugin) { Write-Warning 'Nuitka Commercial was not detected; program constants are not encrypted.' }
    return $protectionPlugin
}

function Get-ProtectionSalt {
    param([string]$ProtectionPlugin, [switch]$Sign)
    if (-not $ProtectionPlugin) { return '' }
    $salt = $env:NUITKA_DATA_HIDING_SALT
    if (-not $salt) { $salt = [Environment]::GetEnvironmentVariable('NUITKA_DATA_HIDING_SALT', 'User') }
    if ($salt) {
        if ($salt -notmatch '^[0-9A-Za-z]{16,}$') { throw 'NUITKA_DATA_HIDING_SALT must be at least 16 letters and digits.' }
        return $salt
    }
    if ($Sign) { throw '-Sign needs NUITKA_DATA_HIDING_SALT, your own salt for constant protection. See scripts/nuitka/README.md.' }
    Write-Warning "NUITKA_DATA_HIDING_SALT is not set: constants are protected with Nuitka's default salt."
    return ''
}

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$config = Get-BuildConfiguration $projectRoot $PythonExecutable $OutputDirectory $OutputFilename 'onefile'
$pythonPath = $config.Python
Write-Host "Building $($config.Title): onefile"
if ($UseCurrentDefaultPaths) {
    throw 'Plain Open PDF has no bundled defaults file, so -UseCurrentDefaultPaths is unsupported; live settings are never bundled.'
}
& $pythonPath -c 'import compression.zstd' *> $null
if ($LASTEXITCODE -ne 0) {
    & $pythonPath -c 'import zstandard' *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Onefile compression needs zstd support. Run: & '$pythonPath' -m pip install zstandard"
    }
}

$protectionPlugin = Test-CommercialNuitka $config.Python
$Commercial = [bool]$protectionPlugin
# Build the PDF engine into the build interpreter, where Nuitka finds it.
$engineArguments = @{ PythonExecutable = $config.Python }
$salt = Get-ProtectionSalt $protectionPlugin -Sign:$Sign
$thumbprint = if ($Sign) { Get-SigningThumbprint -Commercial:$Commercial } else { '' }
# Nuitka signs only the executable, so a signed release also signs the engine
# module it bundles. The onefile payload cannot be signed after packing.
if ($thumbprint) { $engineArguments.CertificateThumbprint = $thumbprint }
& (Join-Path $PSScriptRoot '../engine/build.ps1') @engineArguments
Show-PersistedData $config -Portable -ResetRuntimeDefaults:$ResetRuntimeDefaults
if (-not $NoStopRunningOutput) {
    Stop-RunningOutput (Join-Path $config.Output $config.Filename)
}
# The bundled marker makes this build portable: path_handler keeps data in
# plain-open-pdf-data beside the executable when it is present.
$inputPath = Join-Path $projectRoot 'build/nuitka-inputs'
$null = New-Item -ItemType Directory -Path $inputPath -Force
[IO.File]::WriteAllBytes((Join-Path $inputPath 'portable.marker'), [byte[]]@())
$compilerArguments = Get-CompilerArguments $config $Compiler $MsvcVersion
$nuitkaArguments = @(Get-NuitkaArguments $config 'disable' $compilerArguments $Jobs $Lto `
    -LowMemory:$LowMemory -ShowBackendCommands:$ShowBackendCommands -Commercial:$Commercial -Thumbprint $thumbprint `
    -ProtectionPlugin $protectionPlugin -Salt $salt)
$nuitkaArguments += @(
    '--onefile',
    '--include-data-files=build/nuitka-inputs/portable.marker=portable.marker',
    'plain_open_pdf/main.py'
)
Invoke-Nuitka $config $nuitkaArguments $projectRoot $salt
$artifact = Join-Path $config.Output $config.Filename
if (-not (Test-Path -LiteralPath $artifact -PathType Leaf) -or
    (Get-Item -LiteralPath $artifact).Length -eq 0) {
    throw "Nuitka did not produce the portable executable: $artifact"
}
# The onefile payload is compressed; scan the folder it was packed from.
$distPath = Join-Path $config.Output 'main.dist'
if (-not (Test-Path -LiteralPath (Join-Path $distPath 'main.dll')) -and
    -not (Test-Path -LiteralPath (Join-Path $distPath $config.Filename))) {
    throw "Missing onefile staging executable or main.dll in $distPath."
}
Invoke-PrivacyScan $config $projectRoot $distPath
# Keep the current and the previous version of each build output; see
# scripts/clean_builds.ps1.
$cleanup = Join-Path $PSScriptRoot '..\clean_builds.ps1'
if (Test-Path -LiteralPath $cleanup) { & $cleanup }
