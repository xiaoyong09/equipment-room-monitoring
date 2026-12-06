from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_run_backend_tests_script_sets_project_local_temp_environment():
    script = (PROJECT_ROOT / "scripts" / "run_backend_tests.ps1").read_text(encoding="utf-8")

    assert ".pytest_tmp" in script
    assert "$env:TMP" in script
    assert "$env:TEMP" in script
    assert "$env:PYTEST_DEBUG_TEMPROOT" in script
    assert "pytest" in script
