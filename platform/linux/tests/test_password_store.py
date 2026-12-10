"""Remembered passwords use Secret Service with case-sensitive identities."""

from keyring.errors import KeyringLocked

from plain_open_pdf.adapters.persistence.passwords import DocumentPasswordStore


def test_case_distinct_paths_have_separate_credentials(tmp_path):
    store = DocumentPasswordStore()
    first, second = tmp_path / "Report.pdf", tmp_path / "report.pdf"
    assert store.remember(path=first, password="first")
    assert store.remember(path=second, password="second")
    assert store.recall(first) == "first"
    assert store.recall(second) == "second"
    assert list(tmp_path.iterdir()) == []


def test_unavailable_keyring_never_writes_a_password_file(tmp_path):
    store = DocumentPasswordStore()
    store._backend = None
    path = tmp_path / "document.pdf"
    assert not store.remember(path=path, password="secret")
    assert store.recall(path) is None
    store.forget(path)
    assert list(tmp_path.iterdir()) == []


def test_locked_keyring_allows_manual_password_entry(tmp_path, monkeypatch):
    store = DocumentPasswordStore()

    def locked(*args):
        raise KeyringLocked("User cancelled unlock")

    monkeypatch.setattr(store._backend, "get_password", locked)
    monkeypatch.setattr(store._backend, "set_password", locked)
    path = tmp_path / "document.pdf"
    assert store.recall(path) is None
    assert not store.remember(path=path, password="secret")


def test_rename_keeps_old_password_if_new_entry_cannot_be_saved(tmp_path, monkeypatch):
    store = DocumentPasswordStore()
    old, new = tmp_path / "old.pdf", tmp_path / "new.pdf"
    assert store.remember(path=old, password="secret")
    monkeypatch.setattr(store, "remember", lambda **kwargs: False)
    store.move(source_path=old, target_path=new)
    assert store.recall(old) == "secret"


def test_rename_moves_password_and_removes_old_entry(tmp_path):
    store = DocumentPasswordStore()
    old, new = tmp_path / "old.pdf", tmp_path / "new.pdf"
    assert store.remember(path=old, password="secret")
    store.move(source_path=old, target_path=new)
    assert store.recall(old) is None
    assert store.recall(new) == "secret"


# Pre-rename keyring service name, still read so saved passwords survive.
_LEGACY_SERVICE = "com.plaintxtoffice.OpenPDF"
_SERVICE = "com.plaintxtoffice.PlainOpenPDF"


def test_password_saved_before_rename_is_recalled_and_moved(tmp_path):
    store = DocumentPasswordStore()
    path = tmp_path / "document.pdf"
    key = store._key(path)
    store._backend.set_password(_LEGACY_SERVICE, key, "secret")
    assert store.recall(path) == "secret"
    assert store._backend.get_password(_SERVICE, key) == "secret"
    assert store._backend.get_password(_LEGACY_SERVICE, key) is None
    assert store.recall(path) == "secret"


def test_current_password_wins_over_one_saved_before_rename(tmp_path):
    store = DocumentPasswordStore()
    path = tmp_path / "document.pdf"
    key = store._key(path)
    store._backend.set_password(_LEGACY_SERVICE, key, "old")
    assert store.remember(path=path, password="new")
    assert store.recall(path) == "new"


def test_forget_also_removes_password_saved_before_rename(tmp_path):
    store = DocumentPasswordStore()
    path = tmp_path / "document.pdf"
    key = store._key(path)
    store._backend.set_password(_LEGACY_SERVICE, key, "old")
    store.forget(path)
    assert store.recall(path) is None
    assert store._backend.get_password(_LEGACY_SERVICE, key) is None


def test_legacy_password_is_still_returned_when_it_cannot_be_moved(tmp_path, monkeypatch):
    store = DocumentPasswordStore()
    path = tmp_path / "document.pdf"
    key = store._key(path)
    store._backend.set_password(_LEGACY_SERVICE, key, "secret")

    def locked(*args):
        raise KeyringLocked("User cancelled unlock")

    monkeypatch.setattr(store._backend, "set_password", locked)
    assert store.recall(path) == "secret"
    assert store._backend.get_password(_LEGACY_SERVICE, key) == "secret"
