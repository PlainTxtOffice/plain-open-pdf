"""Checks the Microsoft Store package's icons, manifest, and resource index.

File Explorer shows a file type's icon from the package's sized icons, which
it can find only through ``resources.pri``. These tests build the package
layout's icons and index the way ``scripts/msix/build_msix.ps1`` does.
"""

import shutil
import struct
import subprocess
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
LAYOUT_FUNCTIONS = PROJECT / "scripts" / "msix" / "package_layout.ps1"
ICON_SVG = REPO / "assets" / "icons" / "icon-github-readme.svg"
PWSH = shutil.which("pwsh")
MAGICK = shutil.which("magick")
SDK_BIN = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
MAKEPRI = max(SDK_BIN.glob("*/x64/makepri.exe"), default=None)
MAKEAPPX = max(SDK_BIN.glob("*/x64/makeappx.exe"), default=None)
TARGET_SIZES = (16, 24, 32, 48, 256)
NAMESPACES = {
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "uap3": "http://schemas.microsoft.com/appx/manifest/uap/windows10/3",
}

needs_pwsh = pytest.mark.skipif(PWSH is None, reason="needs PowerShell 7")
needs_tools = pytest.mark.skipif(
    None in (PWSH, MAGICK, MAKEPRI, MAKEAPPX),
    reason="needs PowerShell 7, ImageMagick, and the Windows SDK",
)


def _run(script: str) -> None:
    """Run PowerShell with the layout functions loaded."""
    command = f". '{LAYOUT_FUNCTIONS}'; $ErrorActionPreference = 'Stop'; {script}"
    result = subprocess.run(
        [str(PWSH), "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _png_size(path: Path) -> tuple[int, int]:
    width, height = struct.unpack(">II", path.read_bytes()[16:24])
    return width, height


def _write_manifest(layout: Path) -> Path:
    path = layout / "AppxManifest.xml"
    _run(
        f"New-PackageManifest -Path '{path}' "
        "-IdentityName 'PlainTxtOffice.PlainOpenPDF' -Publisher 'CN=Test' "
        "-PublisherDisplayName 'Plain Text Office LLC' "
        "-DisplayName 'PlainOpenPDF' -Version '1.4.1.0' "
        "-ExeName 'plain-open-pdf.exe'"
    )
    return path


@pytest.fixture(scope="module")
def rendered_assets(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Render the package icons once; rendering takes several seconds."""
    assets = tmp_path_factory.mktemp("rendered") / "Assets"
    _run(
        f"New-PackageIcons -Assets '{assets}' -IconSvg '{ICON_SVG}' "
        f"-Magick '{MAGICK}'"
    )
    return assets


@needs_pwsh
def test_store_package_lists_pdf_under_open_with_its_own_icon(
    tmp_path: Path,
) -> None:
    root = ElementTree.parse(_write_manifest(tmp_path)).getroot()
    (association,) = root.findall(".//uap3:FileTypeAssociation", NAMESPACES)

    # The schema wants the logo after the display name and before the types.
    assert [child.tag.split("}")[1] for child in association] == [
        "DisplayName",
        "Logo",
        "SupportedFileTypes",
    ]
    assert (
        association.findtext("uap:Logo", namespaces=NAMESPACES)
        == r"Assets\Square44x44Logo.png"
    )
    file_types = association.findall(".//uap:FileType", NAMESPACES)
    assert [item.text for item in file_types] == [".pdf"]


@needs_tools
def test_icons_come_in_every_size_file_explorer_asks_for(
    rendered_assets: Path,
) -> None:
    assert _png_size(rendered_assets / "Square44x44Logo.png") == (44, 44)
    for size in TARGET_SIZES:
        for name in (
            f"Square44x44Logo.targetsize-{size}.png",
            f"Square44x44Logo.targetsize-{size}_altform-unplated.png",
        ):
            assert _png_size(rendered_assets / name) == (size, size), name


@needs_tools
def test_layout_indexes_every_sized_icon_and_packs(
    tmp_path: Path,
    rendered_assets: Path,
) -> None:
    layout = tmp_path / "layout"
    shutil.copytree(rendered_assets, layout / "Assets")
    _write_manifest(layout)
    # Program files beside the icons must stay out of the index.
    (layout / "plain-open-pdf.exe").write_bytes(b"MZ")

    _run(
        f"New-ResourceIndex -Layout '{layout}' -Makepri '{MAKEPRI}'; "
        f"Test-ResourceIndex -Layout '{layout}' -Makepri '{MAKEPRI}'"
    )

    assert sorted(path.name for path in layout.iterdir()) == [
        "AppxManifest.xml",
        "Assets",
        "plain-open-pdf.exe",
        "resources.pri",
    ]
    # Packing checks the manifest against Microsoft's own rules.
    packed = subprocess.run(
        [str(MAKEAPPX), "pack", "/d", str(layout), "/p",
         str(tmp_path / "test.msix"), "/o"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert packed.returncode == 0, packed.stdout + packed.stderr


@needs_tools
def test_index_check_fails_when_a_size_is_missing(
    tmp_path: Path,
    rendered_assets: Path,
) -> None:
    shutil.copytree(rendered_assets, tmp_path / "Assets")
    _write_manifest(tmp_path)
    (tmp_path / "Assets" / "Square44x44Logo.targetsize-32.png").unlink()
    _run(f"New-ResourceIndex -Layout '{tmp_path}' -Makepri '{MAKEPRI}'")

    with pytest.raises(AssertionError, match="targetsize-32.png"):
        _run(f"Test-ResourceIndex -Layout '{tmp_path}' -Makepri '{MAKEPRI}'")
