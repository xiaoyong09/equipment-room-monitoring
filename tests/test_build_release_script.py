from pathlib import Path


def test_build_release_runs_dependency_audit_after_clean_frontend_install() -> None:
    script = Path("scripts/build_release.ps1").read_text(encoding="utf-8")

    assert "$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'" in script
    assert "npm audit --audit-level=moderate" in script
    assert script.index("npm ci") < script.index("npm audit --audit-level=moderate")
