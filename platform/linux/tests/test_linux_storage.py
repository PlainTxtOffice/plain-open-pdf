"""Linux paths must respect XDG and never create files during import."""

import runpy
from pathlib import Path

import pytest

from plain_open_pdf.application.startup import prepare_storage
from plain_open_pdf.config import path_handler as paths


@pytest.mark.parametrize("override", ["", "relative/path"])
def test_invalid_override_uses_home_default(tmp_path, override):
    default = tmp_path / ".config"
    assert paths.xdg_directory({"XDG_CONFIG_HOME": override},
                               "XDG_CONFIG_HOME", default) == default / "plain-open-pdf"


def test_absolute_override_is_used(tmp_path):
    override = tmp_path / "config"
    assert paths.xdg_directory({"XDG_CONFIG_HOME": str(override)},
                               "XDG_CONFIG_HOME", tmp_path) == override / "plain-open-pdf"


def test_import_does_not_touch_filesystem(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Import must not create storage")

    monkeypatch.setattr(Path, "mkdir", unexpected)
    runpy.run_path(paths.__file__)


def test_startup_creates_only_xdg_directories(tmp_path, monkeypatch):
    from plain_open_pdf.application import startup

    directories = [tmp_path / name for name in ("config", "cache", "logs")]
    for name, directory in zip(("CONFIG_DIR", "CACHE_DIR", "LOGS_DIR"), directories):
        monkeypatch.setattr(startup, name, directory)
    prepare_storage()
    assert set(tmp_path.iterdir()) == set(directories)
    assert all(directory.is_dir() for directory in directories)


def test_assets_are_inside_installable_package():
    assert paths.ASSETS_DIR == Path(paths.__file__).resolve().parents[1] / "assets"
    assert (paths.ASSETS_DIR / "plain_open_pdf.png").is_file()


def test_legacy_directory_names_are_the_pre_rename_ones(tmp_path):
    # "open-pdf" is the pre-rename folder name that existing users have.
    assert paths.LEGACY_APP_DATA_DIR_NAME == "open-pdf"
    assert paths.xdg_directory(
        {}, "XDG_CONFIG_HOME", tmp_path, paths.LEGACY_APP_DATA_DIR_NAME,
    ) == tmp_path / "open-pdf"
    assert paths.LEGACY_CONFIG_DIR.parent == paths.CONFIG_DIR.parent
    assert paths.LEGACY_CACHE_DIR.parent == paths.CACHE_DIR.parent
    assert paths.LEGACY_ROOT_DIR.parent == paths.ROOT_DIR.parent


def _patch_storage(monkeypatch, tmp_path):
    from plain_open_pdf.application import startup

    for name in ("CONFIG", "CACHE", "ROOT"):
        base = tmp_path / name.lower()
        monkeypatch.setattr(startup, f"{name}_DIR", base / "plain-open-pdf")
        # Pre-rename folder name.
        monkeypatch.setattr(startup, f"LEGACY_{name}_DIR", base / "open-pdf")
    monkeypatch.setattr(
        startup, "LOGS_DIR", tmp_path / "root" / "plain-open-pdf" / "logs",
    )
    return startup


def test_startup_moves_pre_rename_folders_to_the_new_name(tmp_path, monkeypatch):
    startup = _patch_storage(monkeypatch, tmp_path)
    (startup.LEGACY_CONFIG_DIR).mkdir(parents=True)
    (startup.LEGACY_CONFIG_DIR / "ui-state.json").write_text("{}", encoding="utf-8")
    (startup.LEGACY_CACHE_DIR / "ocr").mkdir(parents=True)
    (startup.LEGACY_CACHE_DIR / "ocr" / "page.json").write_text("[]", encoding="utf-8")
    (startup.LEGACY_ROOT_DIR / "logs").mkdir(parents=True)
    (startup.LEGACY_ROOT_DIR / "logs" / "Open_PDF.log").write_text("old", encoding="utf-8")

    prepare_storage()

    assert (startup.CONFIG_DIR / "ui-state.json").read_text(encoding="utf-8") == "{}"
    assert (startup.CACHE_DIR / "ocr" / "page.json").is_file()
    assert (startup.LOGS_DIR / "Open_PDF.log").is_file()
    for legacy in (startup.LEGACY_CONFIG_DIR, startup.LEGACY_CACHE_DIR,
                   startup.LEGACY_ROOT_DIR):
        assert not legacy.exists()


def test_startup_adopts_legacy_data_into_an_empty_new_folder(tmp_path, monkeypatch):
    startup = _patch_storage(monkeypatch, tmp_path)
    startup.CONFIG_DIR.mkdir(parents=True)
    startup.LEGACY_CONFIG_DIR.mkdir(parents=True)
    (startup.LEGACY_CONFIG_DIR / "ui-state.json").write_text("old", encoding="utf-8")

    prepare_storage()

    assert (startup.CONFIG_DIR / "ui-state.json").read_text(encoding="utf-8") == "old"


def test_startup_never_replaces_data_already_under_the_new_name(tmp_path, monkeypatch):
    startup = _patch_storage(monkeypatch, tmp_path)
    startup.CONFIG_DIR.mkdir(parents=True)
    (startup.CONFIG_DIR / "ui-state.json").write_text("new", encoding="utf-8")
    startup.LEGACY_CONFIG_DIR.mkdir(parents=True)
    (startup.LEGACY_CONFIG_DIR / "ui-state.json").write_text("old", encoding="utf-8")

    prepare_storage()

    assert (startup.CONFIG_DIR / "ui-state.json").read_text(encoding="utf-8") == "new"
    assert (startup.LEGACY_CONFIG_DIR / "ui-state.json").read_text(encoding="utf-8") == "old"


def test_startup_copies_legacy_data_when_it_cannot_be_moved(tmp_path, monkeypatch):
    startup = _patch_storage(monkeypatch, tmp_path)
    startup.LEGACY_CONFIG_DIR.mkdir(parents=True)
    (startup.LEGACY_CONFIG_DIR / "ui-state.json").write_text("old", encoding="utf-8")

    def cannot_rename(self, target):
        raise OSError("different filesystem")

    monkeypatch.setattr(Path, "rename", cannot_rename)
    prepare_storage()

    assert (startup.CONFIG_DIR / "ui-state.json").read_text(encoding="utf-8") == "old"
    assert (startup.LEGACY_CONFIG_DIR / "ui-state.json").is_file()
