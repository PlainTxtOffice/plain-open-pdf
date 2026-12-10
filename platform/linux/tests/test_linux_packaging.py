"""Check archive contents and data bundling without compiling on the host."""

import importlib.util
import sys
import tarfile
from pathlib import Path

import pytest


@pytest.fixture
def build_module(monkeypatch):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location("linux_build", scripts / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_archive_contains_full_payload_and_not_build_workspace(build_module, tmp_path, monkeypatch):
    project = tmp_path / "platform/linux"
    dist = project / "build/nuitka/main.dist"
    (dist / "plugins").mkdir(parents=True)
    (dist / "plain-open-pdf").write_bytes(b"executable")
    (dist / "plugins/libqxcb.so").write_bytes(b"plugin")
    (project / "build/private.env").write_text("not distributed", encoding="utf-8")
    (project / "assets").mkdir()
    for name in ("README.md", "THIRD_PARTY.md", "assets/com.plaintxtoffice.PlainOpenPDF.desktop"):
        (project / name).write_text("notice", encoding="utf-8")
    (tmp_path / "LICENSE").write_text("MIT", encoding="utf-8")
    monkeypatch.setattr(build_module, "PROJECT", project)
    monkeypatch.setattr(build_module.importlib.metadata, "version", lambda name: "1")
    archive_path = build_module.package_archive(dist, "0.1.0")
    with tarfile.open(archive_path) as archive:
        names = archive.getnames()
    root = "plain-open-pdf-0.1.0-linux-x86_64"
    assert f"{root}/plain-open-pdf" in names
    assert f"{root}/plugins/libqxcb.so" in names
    assert f"{root}/build-info.json" in names
    assert f"{root}/LICENSE" in names
    assert not any("private.env" in name for name in names)


def test_compiler_only_bundles_required_application_data(build_module):
    arguments = build_module.compiler_arguments()
    data_options = [arg for arg in arguments if arg.startswith("--include-data")]
    assert data_options == [
        "--include-data-files=plain_open_pdf/assets/plain_open_pdf.png=plain_open_pdf/assets/plain_open_pdf.png",
        "--include-data-files=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf=plain_open_pdf/assets/fonts/DejaVuSans.ttf",
    ]
    assert "--include-module=plain_open_pdf_engine" in arguments
    assert not any("windows" in arg.lower() for arg in arguments[2:])
    assert not any(
        name in arg.lower()
        for arg in arguments
        for name in ("pymupdf", "fitz", "tesseract", "package=pil")
    )


def test_engine_is_built_from_the_shared_crates_into_this_project(build_module):
    engine = sys.modules["build_engine"]
    arguments = engine.cargo_arguments()

    assert engine.MANIFEST.is_file()
    assert engine.MANIFEST.parts[-4:] == (
        "windows", "plain_open_pdf_engine", "python", "Cargo.toml",
    )
    assert arguments[:3] == ["cargo", "build", "--release"]
    assert str(engine.TARGET_DIR) in arguments
    assert engine.TARGET_DIR.is_relative_to(engine.PROJECT / "build")
    assert "--offline" in engine.cargo_arguments(offline=True)


def test_installing_the_engine_leaves_a_loaded_copy_alone(build_module, tmp_path):
    engine = sys.modules["build_engine"]
    built = tmp_path / "built.so"
    installed = tmp_path / "site-packages" / "plain_open_pdf_engine.abi3.so"
    installed.parent.mkdir()
    built.write_bytes(b"new module")
    installed.write_bytes(b"old module")

    # A process that has the module loaded holds the old file open.
    with installed.open("rb") as in_use:
        try:
            engine.install_module(built, installed)
        except PermissionError:
            pytest.skip("Windows cannot replace a file that is open")
        assert in_use.read() == b"old module"

    assert installed.read_bytes() == b"new module"
    assert [path.name for path in installed.parent.iterdir()] == [
        "plain_open_pdf_engine.abi3.so",
    ]


def test_engine_module_is_named_for_each_platform(build_module):
    engine = sys.modules["build_engine"]

    assert engine.built_library_name("linux") == "libplain_open_pdf_engine_python.so"
    assert engine.installed_module_name("linux") == "plain_open_pdf_engine.abi3.so"
    assert engine.built_library_name("win32") == "plain_open_pdf_engine_python.dll"
    assert engine.installed_module_name("win32") == "plain_open_pdf_engine.pyd"


def test_build_rejects_windows_before_compilation(build_module, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(SystemExit, match="x86-64 Linux"):
        build_module.main()
