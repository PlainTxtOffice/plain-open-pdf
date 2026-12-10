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
        print(listing[os.environ.get("TEST_COMMERCIAL", "")])
        sys.exit(0)
    # Nuitka prints its command-line options, salt included.
    print("Nuitka options:", *args)
    Path(os.environ["TEST_BUILD_ARGS"]).write_text(json.dumps(args), encoding="utf-8")
    if os.environ.get("TEST_BUILD_ERROR"):
        sys.exit(12)
    output = Path(next(a.split("=", 1)[1] for a in args if a.startswith("--output-dir=")))
    filename = next(a.split("=", 1)[1] for a in args if a.startswith("--output-filename="))
    dist = output / "main.dist"
    dist.mkdir(parents=True)
    (dist / filename).write_bytes(b"MZ")
    if "--onefile" in args:
        (output / filename).write_bytes(b"MZ")
    if os.environ.get("TEST_PRIVATE"):
        value = os.environ["USERNAME"]
        (dist / "notes.txt").write_bytes(value.encode("utf-16le"))
        # Straddle the bounded reader's one-megabyte boundary.
        (dist / "settings.json").write_bytes(b"x" * (1024 * 1024 - 3) + value.encode())
        (dist / "image.png").write_text(value, encoding="utf-8")
    if os.environ.get("TEST_DIRTY"):
        (dist / ".env").write_text("private", encoding="utf-8")
    sys.exit(0)
if args[:1] == ["-c"] and args[1] in ("import compression.zstd", "import zstandard"):
    wanted = "stdlib" if args[1] == "import compression.zstd" else "package"
    sys.exit(0 if os.environ.get("TEST_COMPRESSION", "stdlib") == wanted else 1)
sys.exit(subprocess.run([sys.executable, *args]).returncode)
'''

# Stands in for scripts/engine/build.ps1, which runs cargo and signtool: it
# records the interpreter it was asked to build the engine for and the
# certificate it was asked to sign the module with.
ENGINE_BUILD = '''param([string]$PythonExecutable, [switch]$Offline,
    [string]$CertificateThumbprint)
Set-Content -LiteralPath $env:TEST_ENGINE_BUILD -Value $PythonExecutable -Encoding utf8
Set-Content -LiteralPath $env:TEST_ENGINE_SIGN -Value $CertificateThumbprint -Encoding utf8
'''


def make_project(tmp_path):
    """Copy maintained scripts and minimal real app inputs into a fixture."""
    project = tmp_path / "repo" / "platform" / "windows"
    scripts = project / "scripts" / "nuitka"
    shutil.copytree(PROJECT / "scripts" / "nuitka", scripts)
    engine = project / "scripts" / "engine"
    engine.mkdir()
    (engine / "build.ps1").write_text(ENGINE_BUILD, encoding="utf-8")
    shutil.copy(PROJECT / "pyproject.toml", project)
    (project / "assets").mkdir()
    shutil.copy(PROJECT / "assets" / "plain_open_pdf.ico", project / "assets")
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


def run_script(project, shim, name, *args, **environment):
    """Exercise PowerShell without compiling, signing, or touching user data."""
    env = dict(os.environ)
    env.update(
        LOCALAPPDATA=str(project / "local-appdata"),
        USERNAME="test-private-user",
        TEST_BUILD_ARGS=str(project / "build-arguments.json"),
        TEST_ENGINE_BUILD=str(project / "engine-build.txt"),
        TEST_ENGINE_SIGN=str(project / "engine-sign.txt"),
        WINDOWS_CERTIFICATE_SHA1="A" * 40,
        NUITKA_DATA_HIDING_SALT=SALT,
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


def engine_signing_thumbprint(project):
    """Return the certificate the engine build was asked to sign with."""
    path = project / "engine-sign.txt"
    if not path.exists():
        return None
    return path.read_text("utf-8-sig").strip()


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
