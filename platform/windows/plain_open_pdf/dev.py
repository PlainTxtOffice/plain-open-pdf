"""Start the local Windows Dev edition with its own profile and identity."""

from plain_open_pdf.config import edition
from plain_open_pdf.config.path_handler import ASSETS_DIR


def run() -> int:
    """Select the edition before importing the desktop application."""
    stamp = ASSETS_DIR / "dev-build.txt"
    edition.current = edition.development(
        stamp.read_text(encoding="utf-8").strip(),
    )
    from plain_open_pdf.main import main  # noqa: PLC0415

    return main()


if __name__ == "__main__":
    raise SystemExit(run())
