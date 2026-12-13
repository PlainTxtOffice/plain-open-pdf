"""Exercise the build cleanup script on a made-up build folder."""

import subprocess

import pytest

from packaging_support import POWERSHELL, PROJECT

pytestmark = pytest.mark.skipif(not POWERSHELL, reason="PowerShell 7 is required")

SCRIPT = PROJECT / "scripts" / "clean_builds.ps1"


def make_build(tmp_path):
    build = tmp_path / "build"
    for version in ("1.1.2", "1.3.0", "1.3.2", "1.10.0"):
        for folder, name in (
            ("installer", f"plain-open-pdf-{version}-setup.exe"),
            ("onefile", f"plain-open-pdf-{version}-portable.exe"),
            ("portable", f"plain-open-pdf-{version}-portable.zip"),
            ("msix", f"plain-open-pdf-{version}.msix"),
        ):
            path = build / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        for kind in ("standalone", "onefile"):
            (build / f"nuitka-{kind}-report-{version}.xml").write_text("<r/>", encoding="utf-8")
        release = build / f"release-{version}"
        release.mkdir()
        (release / "SHA256SUMS.txt").write_text("sums", encoding="utf-8")
    (build / "release-1.1.2-logs").mkdir()
    (build / "installer" / "build-installer.log").write_text("log", encoding="utf-8")
    (build / "standalone" / "main.dist").mkdir(parents=True)
    (build / "nuitka-standalone-report.xml").write_text("<r/>", encoding="utf-8")
    (build / "nuitka-standalone-report-test.xml").write_text("<r/>", encoding="utf-8")
    (build / "nuitka-standalone-debug-report-test.xml").write_text("<r/>", encoding="utf-8")
    (build / "engine-check").mkdir()
    (build / "engine-check" / "probe.bin").write_bytes(b"x")
    (build / "icon-preview.png").write_bytes(b"x")
    return build


def run_cleanup(build, *args):
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT),
         "-BuildDirectory", str(build), *args],
        capture_output=True, text=True, check=False,
    )


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_cleanup_keeps_the_two_newest_versions_of_each_kind(tmp_path):
    build = make_build(tmp_path)
    result = run_cleanup(build)
    assert result.returncode == 0, result.stdout + result.stderr
    # 1.10.0 is newer than 1.3.2: versions are compared as numbers.
    assert names(build / "installer") == [
        "build-installer.log",
        "plain-open-pdf-1.10.0-setup.exe",
        "plain-open-pdf-1.3.2-setup.exe",
    ]
    assert names(build / "onefile") == [
        "plain-open-pdf-1.10.0-portable.exe",
        "plain-open-pdf-1.3.2-portable.exe",
    ]
    assert names(build / "portable") == [
        "plain-open-pdf-1.10.0-portable.zip",
        "plain-open-pdf-1.3.2-portable.zip",
    ]
    assert names(build / "msix") == [
        "plain-open-pdf-1.10.0.msix",
        "plain-open-pdf-1.3.2.msix",
    ]
    assert not (build / "release-1.1.2").exists()
    assert not (build / "release-1.1.2-logs").exists()
    assert not (build / "release-1.3.0").exists()
    assert (build / "release-1.3.2").is_dir()
    assert (build / "release-1.10.0").is_dir()
    # Other build outputs stay, and leftovers are only reported.
    assert (build / "standalone" / "main.dist").is_dir()
    # Build reports: the two newest versions stay, test reports always stay.
    assert sorted(path.name for path in build.glob("nuitka-*.xml")) == [
        "nuitka-onefile-report-1.10.0.xml",
        "nuitka-onefile-report-1.3.2.xml",
        "nuitka-standalone-debug-report-test.xml",
        "nuitka-standalone-report-1.10.0.xml",
        "nuitka-standalone-report-1.3.2.xml",
        "nuitka-standalone-report-test.xml",
        "nuitka-standalone-report.xml",
    ]
    assert "nuitka-" not in "".join(
        line for line in result.stdout.splitlines() if line.startswith("Leftover"))
    assert (build / "engine-check" / "probe.bin").is_file()
    assert "Leftover, not made by a build script: engine-check" in result.stdout
    assert "Leftover, not made by a build script: icon-preview.png" in result.stdout


def test_cleanup_deletes_leftovers_only_when_asked(tmp_path):
    build = make_build(tmp_path)
    result = run_cleanup(build, "-RemoveLeftovers", "-Keep", "1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (build / "engine-check").exists()
    assert not (build / "icon-preview.png").exists()
    assert names(build / "msix") == ["plain-open-pdf-1.10.0.msix"]
    assert (build / "standalone" / "main.dist").is_dir()


def test_cleanup_dry_run_deletes_nothing(tmp_path):
    build = make_build(tmp_path)
    before = sorted(str(path.relative_to(build)) for path in build.rglob("*"))
    result = run_cleanup(build, "-RemoveLeftovers", "-WhatIf")
    assert result.returncode == 0, result.stdout + result.stderr
    after = sorted(str(path.relative_to(build)) for path in build.rglob("*"))
    assert after == before
