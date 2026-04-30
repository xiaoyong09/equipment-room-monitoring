from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_windows_service_e2e_script_verifies_uninstall_and_health():
    script = (PROJECT_ROOT / "scripts" / "validate_winsw_install.ps1").read_text(encoding="utf-8")

    assert "Wait-ServiceState -Name $ServiceName -DesiredStatus 'Running'" in script
    assert "Wait-ServiceState -Name $ServiceName -DesiredStatus 'Stopped'" in script
    assert "uninstall_windows_service.ps1" in script
    assert "service_removed" in script
    assert "post_uninstall_checked" in script


def test_clean_machine_offline_install_drill_script_documents_isolated_install():
    script_path = PROJECT_ROOT / "scripts" / "drill_clean_machine_offline_install.ps1"
    script = script_path.read_text(encoding="utf-8")

    assert "Expand-Archive" in script
    assert "install_offline_release.ps1" in script
    assert "-SkipDependencyInstall" in script
    assert "preflight_check.py" in script
    assert "clean_machine_simulated" in script
