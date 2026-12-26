"""Run packaging scripts against isolated inputs and a simulated compiler."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("pwsh")
SALT = "Salt0123456789abcdef"
PUBLISHER = "Plain Text Office LLC"
# -Sign looks for the Windows SDK's signtool before it compiles.
HAS_SIGNTOOL = any(
    Path(r"C:\Program Files (x86)\Windows Kits\10\bin").glob("*/x64/signtool.exe"))

COMPILER = '''import json, os, subprocess, sys
from pathlib import Path

args = sys.argv[1:]
if args[:2] == ["-m", "nuitka"]:
    if "--plugin-list" in args:
        if os.environ.get("TEST_PLUGIN_ERROR"):
            sys.exit(9)
        listing = {
            "": "pyside6",
            "yes": "data-hiding Commercial: Hide constants (commercial, protection)",
            "protection": "protection Commercial: Protect binaries from inspection. (commercial, protection)",
            # Old lists end other plug-ins' lines with the word protection.
            "decoy": "anti-debugger Commercial: Debugger checks (commercial, protection)",
        }
        commercial = os.environ.get("TEST_COMMERCIAL", "")
        print(listing[commercial])
        if commercial in ("yes", "protection"):
            print(" signtool  Commercial: Sign the created binaries. (commercial)")
        sys.exit(0)
    # Nuitka prints its command-line options, salt included.
    print("Nuitka options:", *args)
    Path(os.environ["TEST_BUILD_ARGS"]).write_text(json.dumps(args), encoding="utf-8")
    if os.environ.get("TEST_BUILD_ERROR"):
        sys.exit(12)
    output = Path(next(a.split("=", 1)[1] for a in args if a.startswith("--output-dir=")))
    filename = next(a.split("=", 1)[1] for a in args if a.startswith("--output-filename="))
    dist = output / (Path(args[-1]).stem + ".dist")
    dist.mkdir(parents=True)
    (dist / filename).write_bytes(b"MZ")
    for arg in args:
        if arg.startswith("--include-data-files=") and arg.endswith("=assets/dev-build.txt"):
            stamp = Path(arg.split("=", 2)[1])
            (dist / "assets").mkdir()
            (dist / "assets" / stamp.name).write_bytes(stamp.read_bytes())
    if os.environ.get("TEST_PRIVATE"):
        value = os.environ["USERNAME"]
        (dist / "notes.txt").write_bytes(value.encode("utf-16le"))
        # Straddle the bounded reader's one-megabyte boundary.
        (dist / "settings.json").write_bytes(b"x" * (1024 * 1024 - 3) + value.encode())
        (dist / "image.png").write_text(value, encoding="utf-8")
    if os.environ.get("TEST_DIRTY"):
        (dist / ".env").write_text("private", encoding="utf-8")
    sys.exit(0)
sys.exit(subprocess.run([sys.executable, *args]).returncode)
'''

# Stands in for scripts/engine/build.ps1, which runs cargo and signtool: it
# records the interpreter it was asked to build the engine for and whether it
# was asked to sign the module.
ENGINE_BUILD = '''param([string]$PythonExecutable, [switch]$Offline, [switch]$Sign)
Set-Content -LiteralPath $env:TEST_ENGINE_BUILD -Value $PythonExecutable -Encoding utf8
Set-Content -LiteralPath $env:TEST_ENGINE_SIGN -Value ([string][bool]$Sign) -Encoding utf8
'''

# Stands in for agent-workflow's queue/hooks/queue-build.ps1, which a build
# script asks before it starts: it records which script asked and answers
# "build here", as the real one does once a build has its turn.
QUEUE_HOOK = '''param([hashtable]$Request)
Add-Content -LiteralPath $env:TEST_QUEUE_REQUESTS -Value $Request.ScriptPath -Encoding utf8
$Request.RunHere = $true
'''


def fake_signing_setup(root, signed_in=True):
    """Stand-ins for the Artifact Signing settings, library and Azure tool."""
    folder = root / "fake-signing"
    folder.mkdir(exist_ok=True)
    (folder / "metadata.json").write_text(json.dumps({
        "Endpoint": "https://example.invalid", "CodeSigningAccountName": "account",
        "CertificateProfileName": "profile"}), encoding="utf-8")
    (folder / "Azure.CodeSigning.Dlib.dll").write_bytes(b"")
    line = "@echo 2099-01-01 00:00:00.000000" if signed_in else "@exit /b 1"
    (folder / "az.cmd").write_text(line + "\r\n", encoding="ascii", newline="")
    return folder


def make_project(tmp_path):
    """Copy maintained scripts and minimal real app inputs into a fixture."""
    # A build script finds the queue seven folders above itself, so the
    # fixture is as deep as the real folders: work, plaintxtoffice and
    # applications above the repository, under short names that keep
    # Windows paths short. Without the stand-in queue, a computer that has
    # agent-workflow installed refuses to build from the fixture.
    project = tmp_path / "w" / "p" / "a" / "repo" / "platform" / "windows"
    scripts = project / "scripts" / "nuitka"
    shutil.copytree(PROJECT / "scripts" / "nuitka", scripts)
    hook = queue_hook(project)
    hook.parent.mkdir(parents=True)
    hook.write_text(QUEUE_HOOK, encoding="utf-8")
    engine = project / "scripts" / "engine"
    engine.mkdir()
    (engine / "build.ps1").write_text(ENGINE_BUILD, encoding="utf-8")
    shutil.copy(PROJECT / "pyproject.toml", project)
    (project / "assets").mkdir()
    shutil.copy(PROJECT / "assets" / "plain_open_pdf.ico", project / "assets")
    shutil.copy(PROJECT / "assets" / "plain_open_pdf_dev.ico", project / "assets")
    config = project / "plain_open_pdf" / "config"
    config.mkdir(parents=True)
    shutil.copy(PROJECT / "plain_open_pdf" / "config" / "path_handler.py", config)
    compiler = project / "compiler.py"
    compiler.write_text(COMPILER, encoding="utf-8")
    shim = project / "python.ps1"
    python = sys.executable.replace("'", "''")
    script = str(compiler).replace("'", "''")
    shim.write_text(f"& '{python}' '{script}' @args\n", encoding="utf-8")
    return project, shim


def queue_hook(project):
    """Return where the fixture's build scripts look for the queue."""
    work = project.parents[4]
    return work / "_tools" / "agent-workflow" / "queue" / "hooks" / "queue-build.ps1"


def queue_requests(project):
    """Return the names of the scripts that asked the stand-in queue."""
    path = project / "queue-requests.txt"
    if not path.exists():
        return []
    return [Path(line).name for line in path.read_text("utf-8-sig").splitlines()]


def run_script(project, shim, name, *args, signed_in=True, **environment):
    """Exercise PowerShell without compiling, signing, or touching user data."""
    env = dict(os.environ)
    signing = fake_signing_setup(project, signed_in=signed_in)
    env.update(
        LOCALAPPDATA=str(project / "local-appdata"),
        USERNAME="test-private-user",
        TEST_BUILD_ARGS=str(project / "build-arguments.json"),
        TEST_ENGINE_BUILD=str(project / "engine-build.txt"),
        TEST_ENGINE_SIGN=str(project / "engine-sign.txt"),
        TEST_QUEUE_REQUESTS=str(project / "queue-requests.txt"),
        # The old SSL.com thumbprint variable must change nothing.
        WINDOWS_CERTIFICATE_SHA1="A" * 40,
        NUITKA_DATA_HIDING_SALT=SALT,
        ARTIFACT_SIGNING_METADATA=str(signing / "metadata.json"),
        ARTIFACT_SIGNING_DLIB=str(signing / "Azure.CodeSigning.Dlib.dll"),
        PATH=str(signing) + os.pathsep + os.environ.get("PATH", ""),
    )
    env.update(environment)
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-File",
         str(project / "scripts" / "nuitka" / name),
         "-PythonExecutable", str(shim), *args],
        cwd=project.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def engine_build_interpreter(project):
    """Return the interpreter the engine was built for, or None."""
    path = project / "engine-build.txt"
    if not path.exists():
        return None
    return path.read_text("utf-8-sig").strip()


def engine_signing_requested(project):
    """Return whether the engine build was asked to sign the module."""
    path = project / "engine-sign.txt"
    if not path.exists():
        return None
    return path.read_text("utf-8-sig").strip() == "True"


def arguments(project):
    """Read arguments captured at the external compiler boundary."""
    return json.loads((project / "build-arguments.json").read_text("utf-8"))


def user_environment_has(name):
    """Report whether the User environment defines a variable (Windows)."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            winreg.QueryValueEx(key, name)
    except (ImportError, OSError):
        return False
    return True
