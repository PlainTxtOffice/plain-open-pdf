"""Check build variants, preflights, and privacy at the compiler boundary."""

import os
import re
import subprocess
import tomllib

import pytest

from packaging_support import (
    HAS_SIGNTOOL,
    POWERSHELL,
    PUBLISHER,
    SALT,
    arguments,
    engine_build_interpreter,
    engine_signing_requested,
    make_project,
    queue_hook,
    queue_requests,
    run_script,
    user_environment_has,
)

pytestmark = pytest.mark.skipif(not POWERSHELL, reason="PowerShell 7 is required")


@pytest.mark.parametrize("variant", ["standalone", "standalone-debug"])
@pytest.mark.parametrize("commercial", ["", "yes", "protection"])
@pytest.mark.parametrize("sign", [False, True])
def test_build_variant_flags(tmp_path, variant, commercial, sign):
    debug = variant == "standalone-debug"
    if sign and (debug or not commercial):
        pytest.skip("covered by test_sign_switch_refusals")
    if sign and not HAS_SIGNTOOL:
        pytest.skip("-Sign needs the Windows SDK's signtool")
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, variant + ".ps1", "-Compiler", "msvc",
                        *(["-Sign"] if sign else []), TEST_COMMERCIAL=commercial)
    if sign:
        # The simulated compiler's executable is unsigned, so the check
        # after the build must refuse it.
        assert result.returncode != 0
        assert re.search(r"Expected (a valid, timestamped signature|signed executable)",
                         re.sub(r"\x1b\[[0-9;]*m", "", result.stderr))
    else:
        assert result.returncode == 0, result.stdout + result.stderr
    assert engine_build_interpreter(project) == str(shim)
    args = arguments(project)
    # The installer needs the full standalone folder.
    assert "--onefile" not in args
    assert "--standalone" in args
    assert [a for a in args if a.startswith("--windows-console-mode=")] == [
        "--windows-console-mode=" + ("force" if debug else "disable")]
    assert not any("portable.marker=" in a for a in args)
    version = tomllib.loads((project / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    assert f"--product-version={version}" in args
    assert f"--file-version={version}" in args  # A source archive has no Git count.
    filename = {
        "standalone": "plain-open-pdf.exe",
        "standalone-debug": "plain-open-pdf-debug.exe",
    }[variant]
    assert f"--output-filename={filename}" in args
    assert "--file-description=PlainOpenPDF" in args
    assert "--output-dir=" + str(project / "build" / variant) in args
    plugin = "protection" if commercial == "protection" else "data-hiding"
    other = "data-hiding" if plugin == "protection" else "protection"
    assert (f"--enable-plugin={plugin}" in args) == bool(commercial)
    assert f"--enable-plugin={other}" not in args
    # Only the protection plug-in knows this option; data-hiding rejects it.
    assert ("--no-encrypt-tracebacks" in args) == (commercial == "protection")
    assert (f"--data-hiding-salt-value={SALT}" in args) == bool(commercial)
    assert "Nuitka options:" in result.stdout
    assert SALT not in result.stdout + result.stderr
    assert (project / "build" / variant / f"nuitka-{variant}-build.log").read_text("utf-8").count(SALT) == 0
    assert ("--enable-plugin=anti-debugger" in args) == bool(commercial and not debug)
    # Signing is opt-in and goes through Artifact Signing: the old SSL.com
    # thumbprint variable alone never signs a build.
    assert ("--enable-plugin=signtool" in args) == sign
    assert (f"--windows-certificate-name={PUBLISHER}" in args) == sign
    wrapper = project / "scripts" / "nuitka" / "artifact-signtool.cmd"
    assert (f"--windows-signing-tool-path={wrapper}" in args) == sign
    assert not any(a.startswith("--windows-certificate-sha1") for a in args)
    assert ("Building unsigned. Pass -Sign" in result.stderr + result.stdout) == (
        not sign and not debug)
    # Nuitka signs only the executable, so a signed build also asks the
    # engine build to sign the module it bundles.
    assert engine_signing_requested(project) is sign
    assert not any("traceback-encryption" in a or "--embed-data" in a for a in args)
    # A test build's report is named -test; one with -Sign carries the version.
    tag = version if sign else "test"
    assert "--report=" + str(project / "build" / f"nuitka-{variant}-report-{tag}.xml") in args
    assert result.stdout.count("Building PlainOpenPDF:") == 1
    assert result.stdout.count("Output directory:") == 1


def test_standalone_embeds_git_count_only_in_file_version(tmp_path):
    """Use an isolated history and the simulated compiler for this build."""
    project, shim = make_project(tmp_path)
    repository = project.parents[1]
    git = ["git", "-C", str(repository), "-c", "user.name=Test",
           "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false"]
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_DIR=str(repository / ".git"), GIT_WORK_TREE=str(repository),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    options = dict(check=True, capture_output=True, env=env,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    subprocess.run([*git, "init", "--quiet"], **options)
    for message in ("first", "second"):
        subprocess.run([*git, "commit", "--allow-empty", "-m", message], **options)
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc")
    assert result.returncode == 0, result.stdout + result.stderr
    version = tomllib.loads((project / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    args = arguments(project)
    assert f"--file-version={version}.2" in args
    assert f"--product-version={version}" in args


def test_plugin_name_must_start_a_line(tmp_path):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc",
                        TEST_COMMERCIAL="decoy")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Nuitka Commercial was not detected" in result.stderr + result.stdout
    args = arguments(project)
    assert not any("protection" in a or "data-hiding" in a for a in args)


def test_dev_build_has_separate_inputs_and_outputs(tmp_path):
    project, shim = make_project(tmp_path)
    stamp = "123456789a | 2026-12-20 14:00 UTC | 851"
    result = run_script(
        project, shim, "standalone.ps1", "-Compiler", "msvc", "-DevBuild", stamp,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    options = arguments(project)
    assert options[-1] == "plain_open_pdf/dev.py"
    assert "--windows-console-mode=disable" in options
    assert "--output-filename=plain-open-pdf-dev.exe" in options
    assert "--file-description=PlainOpenPDF Dev" in options
    assert "--product-name=PlainOpenPDF Dev" in options
    assert any(arg.endswith("plain_open_pdf_dev.ico=assets/plain_open_pdf.ico") for arg in options)
    assert not engine_signing_requested(project)
    assert not (project / "build" / "standalone").exists()
    dist = project / "build" / "dev" / "dev.dist"
    assert (dist / "assets" / "dev-build.txt").read_text().strip() == stamp


@pytest.mark.parametrize("option", ["-Console", "-Sign", "-ResetRuntimeDefaults"])
def test_dev_build_rejects_unsafe_combinations(tmp_path, option):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, "standalone.ps1", "-DevBuild", "123456789a", option)
    assert result.returncode != 0
    assert "Dev builds have dedicated outputs" in result.stderr
    assert engine_build_interpreter(project) is None


@pytest.mark.parametrize("variant", ["standalone", "standalone-debug"])
@pytest.mark.parametrize("commercial", ["yes", "protection"])
def test_salt_must_be_letters_and_digits(tmp_path, variant, commercial):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, variant + ".ps1", "-Compiler", "msvc",
                        TEST_COMMERCIAL=commercial, NUITKA_DATA_HIDING_SALT="too short!")
    assert result.returncode != 0
    assert "at least 16 letters and digits" in result.stderr
    assert not (project / "build-arguments.json").exists()
    assert engine_build_interpreter(project) is None


@pytest.mark.parametrize("variant", ["standalone"])
def test_missing_salt_warns_and_stops_a_signed_build(tmp_path, variant):
    if user_environment_has("NUITKA_DATA_HIDING_SALT"):
        pytest.skip("this machine has a salt, so a build without one cannot be simulated")
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, variant + ".ps1", "-Compiler", "msvc",
                        TEST_COMMERCIAL="protection", NUITKA_DATA_HIDING_SALT="")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NUITKA_DATA_HIDING_SALT is not set" in result.stderr + result.stdout
    assert not any(a.startswith("--data-hiding-salt-value") for a in arguments(project))
    (project / "build-arguments.json").unlink()
    (project / "engine-build.txt").unlink()
    result = run_script(project, shim, variant + ".ps1", "-Compiler", "msvc", "-Sign",
                        TEST_COMMERCIAL="protection", NUITKA_DATA_HIDING_SALT="")
    assert result.returncode != 0
    assert "-Sign needs NUITKA_DATA_HIDING_SALT" in result.stderr
    assert not (project / "build-arguments.json").exists()
    assert engine_build_interpreter(project) is None


@pytest.mark.parametrize(("variant", "commercial", "signed_in", "message"), [
    ("standalone", "", True, "-Sign needs Nuitka Commercial"),
    ("standalone", "yes", False, "-Sign needs an Azure sign-in"),
    ("standalone-debug", "yes", True, "Debug builds are never signed"),
])
def test_sign_switch_refusals(tmp_path, variant, commercial, signed_in, message):
    if not signed_in and not HAS_SIGNTOOL:
        pytest.skip("-Sign needs the Windows SDK's signtool")
    project, shim = make_project(tmp_path)
    debug = variant == "standalone-debug"
    script = "standalone.ps1" if debug else variant + ".ps1"
    result = run_script(project, shim, script, "-Compiler", "msvc", "-Sign",
                        *(["-Console"] if debug else []),
                        signed_in=signed_in, TEST_COMMERCIAL=commercial)
    assert result.returncode != 0
    assert message in re.sub(r"\x1b\[[0-9;]*m", "", result.stderr)
    assert not (project / "build-arguments.json").exists()
    assert engine_build_interpreter(project) is None


def test_debug_forwards_output_overrides(tmp_path):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, "standalone-debug.ps1", "-Compiler", "msvc",
                        "-OutputDirectory", "build/custom", "-OutputFilename", "Reader.exe")
    assert result.returncode == 0, result.stdout + result.stderr
    args = arguments(project)
    assert "--output-dir=" + str(project / "build" / "custom") in args
    assert "--output-filename=Reader.exe" in args


@pytest.mark.parametrize("failure", ["TEST_PLUGIN_ERROR", "TEST_BUILD_ERROR", "TEST_DIRTY"])
def test_build_and_validation_failures_propagate(tmp_path, failure):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc",
                        **{failure: "yes"})
    assert result.returncode != 0
    if failure == "TEST_PLUGIN_ERROR":
        assert not (project / "build-arguments.json").exists()
    if failure == "TEST_DIRTY":
        assert "Runtime data or private input: .env" in result.stdout
        assert (project / "build" / "standalone" / "main.dist" / ".env").exists()


def test_privacy_scan_encodings_and_chunk_boundary(tmp_path):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc", TEST_PRIVATE="yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Privacy scan found 'test-private-user'") == 2
    assert "notes.txt" in result.stdout
    assert "settings.json" in result.stdout
    assert "image.png" not in result.stdout


def test_build_asks_the_queue_before_it_starts(tmp_path):
    project, shim = make_project(tmp_path)
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc")
    assert result.returncode == 0, result.stdout + result.stderr
    assert queue_requests(project) == ["standalone.ps1"]


def test_build_refuses_when_the_queue_is_missing(tmp_path):
    """A computer set up for the queue never builds outside it."""
    project, shim = make_project(tmp_path)
    queue_hook(project).unlink()
    # The script takes a computer with this command to be set up for the
    # queue. A stand-in makes the test the same with or without the real one.
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "agent-workflow.cmd").write_text(
        "@exit /b 0\r\n", encoding="ascii", newline="")
    result = run_script(
        project, shim, "standalone.ps1", "-Compiler", "msvc",
        PATH=str(tools) + os.pathsep + os.environ.get("PATH", ""))
    assert result.returncode != 0
    assert "build queue is missing" in result.stdout + result.stderr
    assert not (project / "build-arguments.json").exists()


def test_persisted_data_is_preserved_by_default(tmp_path):
    project, shim = make_project(tmp_path)
    data = project / "local-appdata" / "plain-open-pdf"
    data.mkdir(parents=True)
    settings = data / "settings.json"
    settings.write_text("private preferences", encoding="utf-8")
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Persisted data at" in result.stdout
    assert settings.read_text("utf-8") == "private preferences"


# "open-pdf" and "Open PDF" are pre-rename names that a compiled build adopts
# at startup, so a reset has to remove them as well.
def test_reset_also_deletes_pre_rename_data_folders(tmp_path):
    from plain_open_pdf.config import path_handler

    project, shim = make_project(tmp_path)
    local = [
        project / "local-appdata" / name
        for name in ("plain-open-pdf", *path_handler.LEGACY_APP_DATA_DIR_NAMES)
    ]
    unrelated = project / "local-appdata" / "other-app"
    for folder in (*local, unrelated):
        folder.mkdir(parents=True)
        (folder / "settings.json").write_text("old", encoding="utf-8")

    result = run_script(
        project, shim, "standalone.ps1", "-Compiler", "msvc", "-ResetRuntimeDefaults"
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert [folder.name for folder in local if folder.exists()] == []
    assert unrelated.is_dir()


def test_pre_rename_data_folders_are_reported_without_reset(tmp_path):
    project, shim = make_project(tmp_path)
    data = project / "local-appdata" / "open-pdf"
    data.mkdir(parents=True)
    result = run_script(project, shim, "standalone.ps1", "-Compiler", "msvc")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Persisted data at" in result.stdout
    assert data.is_dir()
