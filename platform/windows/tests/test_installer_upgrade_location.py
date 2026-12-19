"""Check that upgrades install to the current folder, not the old version's.

Advanced Installer's AI_RESTORE_LOCATION action copies the installed
product's folder into APPDIR. On a major upgrade that keeps the new version in
the old version's folder, wherever it was, instead of Plain Text Office\\PlainOpenPDF.
The build script limits the action to repair, change, and removal of the same
product.
"""

import shutil
import subprocess
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

WINDOWS_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = WINDOWS_ROOT / "scripts" / "advanced_installer" / "build_installer.ps1"
PROJECT = WINDOWS_ROOT / "dev-docs" / "packaging" / "advanced_installer" / "plain-open-pdf.aip"
CONDITION = 'APPDIR="" AND Installed'
SEQUENCES = ("MsiInstExSeqComponent", "MsiInstallUISequenceComponent")
POWERSHELL = shutil.which("pwsh")
needs_powershell = pytest.mark.skipif(not POWERSHELL, reason="PowerShell 7 is required")

SAMPLE_PROJECT = """<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<DOCUMENT Type="Advanced Installer">
  <COMPONENT cid="caphyon.advinst.msicomp.MsiInstExSeqComponent">
    <ROW Action="AI_RESTORE_LOCATION" Condition="APPDIR=&quot;&quot;" Sequence="749" />
  </COMPONENT>
  <COMPONENT cid="caphyon.advinst.msicomp.MsiInstallUISequenceComponent">
    <ROW Action="AI_RESTORE_LOCATION" Condition="APPDIR=&quot;&quot;" Sequence="749" />
  </COMPONENT>
</DOCUMENT>
"""

# Load only the build script's functions, without running the build.
LOAD_FUNCTIONS = """
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$null)
$assignment = $ast.FindAll({ param($node)
    $node -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $node.Left.Extent.Text -eq '$RestoreLocationCondition' }, $false) | Select-Object -First 1
Invoke-Expression $assignment.Extent.Text
foreach ($function in $ast.FindAll({ param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $false)) {
    Invoke-Expression $function.Extent.Text
}
"""


def restore_conditions(path):
    document = ElementTree.parse(path).getroot()
    conditions = {}
    for sequence in SEQUENCES:
        component = document.find(f"COMPONENT[@cid='caphyon.advinst.msicomp.{sequence}']")
        assert component is not None, sequence
        rows = component.findall("ROW[@Action='AI_RESTORE_LOCATION']")
        assert len(rows) == 1, sequence
        conditions[sequence] = rows[0].get("Condition")
    return conditions


def run_functions(folder, body, *arguments):
    # -File, not -Command: only a script file receives its arguments in $args.
    runner = folder / "run.ps1"
    runner.write_text(LOAD_FUNCTIONS + body, encoding="utf-8")
    return subprocess.run(
        [str(POWERSHELL), "-NoProfile", "-NonInteractive", "-File",
         str(runner), str(SCRIPT), *map(str, arguments)],
        capture_output=True, text=True, check=False,
    )


@pytest.mark.skipif(
    not PROJECT.is_file() and not (WINDOWS_ROOT / "dev-docs").exists(),
    reason="The public source omits the Advanced Installer project",
)
def test_committed_project_restores_location_only_for_the_installed_product():
    assert restore_conditions(PROJECT) == dict.fromkeys(SEQUENCES, CONDITION)


@needs_powershell
def test_build_script_limits_restore_location_to_installed_product(tmp_path):
    project = tmp_path / "app.aip"
    project.write_text(SAMPLE_PROJECT, encoding="utf-8")
    result = run_functions(
        tmp_path,
        "Set-AipUpgradeLocation $args[1]; Assert-AipUpgradeLocation ([xml](Get-Content -LiteralPath $args[1] -Raw))",
        project,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert restore_conditions(project) == dict.fromkeys(SEQUENCES, CONDITION)


@needs_powershell
def test_build_script_rejects_project_that_restores_old_folder(tmp_path):
    project = tmp_path / "app.aip"
    project.write_text(SAMPLE_PROJECT, encoding="utf-8")
    result = run_functions(
        tmp_path,
        "Assert-AipUpgradeLocation ([xml](Get-Content -LiteralPath $args[1] -Raw))", project
    )
    assert result.returncode != 0
    assert "previous version's folder" in result.stdout + result.stderr
