from __future__ import annotations

from pathlib import Path
import re


def test_build_script_uses_pyinstaller_onedir() -> None:
    script_path = Path(__file__).resolve().parents[1] / "packaging" / "build_r10.ps1"

    assert script_path.exists()
    script = script_path.read_text(encoding="utf-8")

    assert "param(" in script
    assert "pyinstaller" in script.lower()
    assert "--onedir" in script
    assert "main.py" in script
    assert "config" in script
    assert "journal_presets.json" in script
    assert "1.2.2" in script
    assert "filevers=(1, 2, 2, 0)" in script
    assert "prodvers=(1, 2, 2, 0)" in script
    assert ".scratch" in script
    assert "--icon" in script
    assert "sciefig_app_icon.ico" in script
    assert "--hidden-import" in script
    assert "czifile" in script
    assert "nd2" in script
    assert "openpyxl" in script
    assert "tifffile" in script
    assert "--collect-all" in script
    assert "ui.local_style_extraction" in script
    assert "pymupdf" in script
    assert "StyleRuntimeDir" in script
    assert "local_style_runtime" in script
    assert "tesseract.exe" in script
    assert "matplotlib.backends.backend_svg" in script


def test_inno_setup_script_consumes_dist_only_and_registers_shortcuts() -> None:
    script_path = Path(__file__).resolve().parents[1] / "packaging" / "ScieFig_R10.iss"

    assert script_path.exists()
    script = script_path.read_text(encoding="utf-8")

    assert "AppId={{0C73A76E-0E1D-49D2-A2D1-9809DE8926BE}" in script
    assert "AppName=ScieFig" in script
    assert "AppVersion=1.2.2" in script
    assert "OutputBaseFilename=ScieFig_1.2.2_Setup" in script
    assert "DefaultDirName={autopf}\\ScieFig" in script
    assert "#include FilesList" in script
    listing = (script_path.parent / 'installer_files.py').read_text(encoding='utf-8')
    assert 'DistDir' in listing and '{app}' in listing and 'ignoreversion' in listing
    assert "Name: \"{autoprograms}\\ScieFig\"" in script
    assert "Name: \"{autoprograms}\\ScieFig Getting Started\"" in script
    assert "LicenseFile=..\\LICENSE" in script
    assert "_internal\\resources\\Getting_Started.txt" in script
    assert "Name: \"{autodesktop}\\ScieFig\"" in script
    assert "SetupIconFile={#IconFile}" in script
    assert "sciefig_app_icon.ico" in script


def test_build_script_finds_user_scope_inno_setup_when_iscc_is_not_on_path() -> None:
    script_path = Path(__file__).resolve().parents[1] / "packaging" / "build_r10.ps1"

    script = script_path.read_text(encoding="utf-8")

    assert "$env:LOCALAPPDATA" in script
    assert "Programs\\Inno Setup 6\\ISCC.exe" in script


def test_build_script_excludes_frozen_internal_icuuc_before_iscc() -> None:
    script_path = Path(__file__).resolve().parents[1] / "packaging" / "build_r10.ps1"
    script = script_path.read_text(encoding="utf-8")

    pyinstaller_done = script.find("PyInstaller failed")
    icuuc = script.find("_internal\\icuuc.dll")
    iscc_block = script.find("if (-not $SkipInstaller)")
    assert pyinstaller_done != -1
    assert icuuc != -1
    assert iscc_block != -1
    assert pyinstaller_done < icuuc < iscc_block
    cleanup = re.search(
        r"(?ms)^\$bundledIcuuc\s*=\s*[^\n]+\n\s*if\s*\(Test-Path\s+-LiteralPath\s+\$bundledIcuuc\)\s*\{(?P<body>.*?)^\}",
        script,
    )
    assert cleanup is not None
    assert cleanup.end() < iscc_block
    snippet = cleanup.group(0)
    assert "Remove-Item -LiteralPath $bundledIcuuc -Force" in snippet
    assert "Copy-Item" not in snippet
    assert "System32" not in snippet
    icuuc_references = [line for line in script.splitlines() if "$bundledIcuuc" in line or "icuuc.dll" in line.lower()]
    assert not any("Copy-Item" in line for line in icuuc_references)
    assert "icuuc.dll" not in script[iscc_block:]


def test_getting_started_and_build_instructions() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "resources/Getting_Started.txt").read_text(encoding="utf-8").strip()
    readme = (root / "packaging/README.md").read_text(encoding="utf-8")
    for item in ("PyInstaller", "Inno Setup", "build_r10.ps1", "sciefig_app_icon.ico", "czifile", "openpyxl"):
        assert item in readme
