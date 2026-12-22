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
    def title(self) -> str:
        """Keep the development build visible even with a document open."""
        return f"{self.name} [{self.build}]" if self.build else self.name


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
