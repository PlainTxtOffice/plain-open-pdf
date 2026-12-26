"""Windows identities shared by startup and the viewer."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Edition:
    """Keep taskbar identity, launch forwarding and profiles together."""

    name: str
    app_id: str
    server: str
    build: str | None = None

    @property
    def build_number(self) -> str | None:
        """Show only the numeric part of a Dev stamp, if present."""
        if not self.build:
            return None
        number = self.build.rpartition(" | ")[2]
        return number if number.isascii() and number.isdecimal() else None

    @property
    def title(self) -> str:
        """Keep the development build visible even with a document open."""
        number = self.build_number
        return f"{self.name} [{number}]" if number else self.name


# Only the dedicated Dev entry point selects another identity, before startup.
# Renaming the executable or moving its folder cannot switch editions.
current = Edition(
    name="PlainOpenPDF",
    app_id="plainopenpdf.viewer.0",
    server="plainopenpdf.viewer.primary",
)


def development(build: str) -> Edition:
    """Give every Dev update the same identity, independent of the release."""
    return Edition(
        name="PlainOpenPDF Dev",
        app_id="PlainTextOffice.PlainOpenPDF.Dev",
        server="plainopenpdf.viewer.dev",
        build=build,
    )
