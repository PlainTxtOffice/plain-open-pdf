"""Write plain-text note exports on Windows."""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_notes_text(path: Path, text: str, *, replace_existing: bool) -> None:
    """Finish writing the UTF-8 copy before replacing any existing file."""
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text.encode("utf-8"))
        if replace_existing:
            temporary.replace(path)
        else:
            # Windows rename refuses to overwrite a .txt file the dialog
            # never asked about because we supplied the extension.
            temporary.rename(path)
    except BaseException:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
        raise
