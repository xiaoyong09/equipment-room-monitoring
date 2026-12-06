import json
import importlib.util
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_windows_service_e2e_script_verifies_uninstall_and_health():
    script = (PROJECT_ROOT / "scripts" / "validate_winsw_install.ps1").read_text(encoding="utf-8")

    assert "Wait-ServiceState -Name $ServiceName -DesiredStatus 'Running'" in script
    assert "Wait-ServiceState -Name $ServiceName -DesiredStatus 'Stopped'" in script
    assert "uninstall_windows_service.ps1" in script
    assert "service_removed" in script
    assert "post_uninstall_checked" in script


def test_background_worker_windows_service_scripts_render_worker_entry_and_restart_policy():
    install = (PROJECT_ROOT / "scripts" / "install_background_worker_service.ps1").read_text(encoding="utf-8")
    uninstall = (PROJECT_ROOT / "scripts" / "uninstall_background_worker_service.ps1").read_text(encoding="utf-8")
    template = (PROJECT_ROOT / "deploy" / "windows" / "monitoring-worker-service.xml.template").read_text(encoding="utf-8")

    assert "run_background_worker.py" in install
    assert "monitoring-worker-service.xml.template" in install
    assert "MONITOR_BACKGROUND_WORKER_MODE" in template
    assert 'onfailure action="restart"' in template
    assert "--node-id" in template
    assert "uninstall" in uninstall


def test_clean_machine_offline_install_drill_script_documents_isolated_install():
    script_path = PROJECT_ROOT / "scripts" / "drill_clean_machine_offline_install.ps1"
    script = script_path.read_text(encoding="utf-8")

    assert "Expand-Archive" in script
    assert "install_offline_release.ps1" in script
    assert "-SkipDependencyInstall" in script
    assert "preflight_check.py" in script
    assert "clean_machine_simulated" in script


def test_site_acceptance_wrapper_refreshes_roi_replay_evidence_before_python_report():
    script = (PROJECT_ROOT / "scripts" / "run_site_acceptance.ps1").read_text(encoding="utf-8")

    assert "replay_roi_samples.py" in script
    assert "visual.roi_replay_refresh" in script
    assert "roi-sample-replay" in script


def test_site_acceptance_wrapper_parses_in_powershell():
    script_path = PROJECT_ROOT / "scripts" / "run_site_acceptance.ps1"
    parser_command = (
        "$errors=$null; $tokens=$null; "
        "[System.Management.Automation.Language.Parser]::ParseFile("
        f"'{script_path}', [ref]$tokens, [ref]$errors"
        ") | Out-Null; "
        "if ($errors.Count -gt 0) { "
        "$errors | ForEach-Object { $_.Message } | Out-String | Write-Output; "
        "exit 1 "
        "}"
    )

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            parser_command,
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_browser_smoke_wrapper_passes_password_env_and_seed_gateway():
    script_path = PROJECT_ROOT / "scripts" / "run_browser_smoke.ps1"
    script = script_path.read_text(encoding="utf-8")

    assert "browser_smoke_core_pages.py" in script
    assert "--password-env" in script
    assert "--seed-gateway" in script
    assert "browser-smoke-" in script


def test_runtime_ready_smoke_script_waits_for_health_ready_endpoint():
    script_path = PROJECT_ROOT / "scripts" / "verify_runtime_ready.ps1"
    script = script_path.read_text(encoding="utf-8")

    assert "/api/health/ready" in script
    assert "Invoke-RestMethod" in script
    assert "Start-Sleep" in script
    assert "did not become ready" in script


def test_browser_smoke_wrapper_dry_run_builds_expected_arguments():
    script_path = PROJECT_ROOT / "scripts" / "run_browser_smoke.ps1"
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-BaseUrl",
            "http://127.0.0.1:8012",
            "-AuthUsername",
            "admin",
            "-AuthPasswordEnv",
            "BROWSER_SMOKE_PASSWORD",
            "-SeedGateway",
            "-DryRun",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    args = payload["arguments"]
    assert "scripts\\browser_smoke_core_pages.py" in args
    assert "--base-url" in args
    assert "http://127.0.0.1:8012" in args
    assert "--password-env" in args
    assert "BROWSER_SMOKE_PASSWORD" in args
    assert "--seed-gateway" in args
    assert payload["output_dir"].endswith(payload["output_dir_name"])


def test_release_build_script_checks_native_command_exit_codes():
    script = (PROJECT_ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")

    assert "function Invoke-ExternalStep" in script
    assert "$LASTEXITCODE" in script
    assert "Invoke-ExternalStep -StepName 'Run backend tests'" in script
    assert "Invoke-ExternalStep -StepName 'Run frontend unit tests'" in script
    assert "Invoke-ExternalStep -StepName 'Run delivery preflight check'" in script
    assert "Invoke-ExternalStep -StepName 'Run PostgreSQL runtime smoke'" in script
    assert "Invoke-ExternalStep -StepName 'Run production release readiness check'" in script
    assert "verify_production_release.py" in script
    assert "--require-alarm-evidence" in script
    assert "smoke_postgresql_runtime.py" in script
    assert "production-release-evidence" in script
    assert "compare_external_roi_service.py" in script
    assert "[switch]$SkipProductionReleaseCheck" in script


def test_release_build_script_can_activate_visual_model_package_before_preflight():
    script = (PROJECT_ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")

    assert "$VisualModelPackageRoot" in script
    assert "register_visual_model_package.py" in script
    assert "--activate" in script
    assert "Invoke-ExternalStep -StepName 'Activate visual model package'" in script
    assert script.index("Activate visual model package") < script.index("Run delivery preflight check")
    assert script.index("Run delivery preflight check") < script.index("Run production release readiness check")


def test_offline_release_build_script_checks_native_command_exit_codes():
    script = (PROJECT_ROOT / "scripts" / "build_offline_release.ps1").read_text(encoding="utf-8")

    assert "function Invoke-ExternalStep" in script
    assert "$LASTEXITCODE" in script
    assert "Invoke-ExternalStep -StepName 'Build offline release scaffold'" in script
    assert "Invoke-ExternalStep -StepName 'Download runtime dependencies'" in script


def test_offline_release_build_script_joins_multiline_json_before_convertfrom_json():
    script = (PROJECT_ROOT / "scripts" / "build_offline_release.ps1").read_text(encoding="utf-8")

    assert "ConvertFrom-Json" in script
    assert "-join [Environment]::NewLine" in script


def test_offline_release_build_script_captures_scaffold_json_from_invoke_external_step():
    script = (PROJECT_ROOT / "scripts" / "build_offline_release.ps1").read_text(encoding="utf-8")

    assert "$script:bundleJson" not in script
    assert "$bundleJson = (Invoke-ExternalStep -StepName 'Build offline release scaffold'" in script


def test_offline_release_scaffold_cli_emits_ascii_json_for_powershell_paths(monkeypatch, capsys):
    script_path = PROJECT_ROOT / "scripts" / "build_offline_release.py"
    spec = importlib.util.spec_from_file_location("build_offline_release_cli", script_path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    def fake_build_offline_release_bundle(**kwargs):
        return {
            "ready": True,
            "bundle_root": r"H:\设备机房监控系统\deploy\output\monitoring-offline-release",
        }

    monkeypatch.setattr(module, "build_offline_release_bundle", fake_build_offline_release_bundle)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_offline_release.py",
            "--project-root",
            r"H:\设备机房监控系统",
            "--output-root",
            r"H:\设备机房监控系统\deploy\output",
        ],
    )

    assert module.main() == 0
    output = capsys.readouterr().out

    assert "设备机房监控系统" not in output
    assert "\\u8bbe\\u5907\\u673a\\u623f" in output
    assert json.loads(output)["bundle_root"].startswith(r"H:\设备机房监控系统")


def test_offline_release_build_script_uses_bundle_local_temp_and_disables_pip_cache():
    script = (PROJECT_ROOT / "scripts" / "build_offline_release.ps1").read_text(encoding="utf-8")

    assert ".pip-temp" in script
    assert "$env:TEMP = $downloadTempRoot" in script
    assert "$env:TMP = $downloadTempRoot" in script
    assert "--no-cache-dir" in script


def test_preinstalled_release_build_script_disables_pip_cache_for_wheelhouse_download():
    script = (PROJECT_ROOT / "scripts" / "build_preinstalled_release.py").read_text(encoding="utf-8")

    assert "--no-cache-dir" in script
    assert '"TMP"' in script
    assert '"TEMP"' in script


def test_offline_release_build_script_can_activate_visual_model_package_before_scaffold():
    script = (PROJECT_ROOT / "scripts" / "build_offline_release.ps1").read_text(encoding="utf-8")

    assert "$VisualModelPackageRoot" in script
    assert "register_visual_model_package.py" in script
    assert "--activate" in script
    assert "Invoke-ExternalStep -StepName 'Activate visual model package'" in script
    assert script.index("Activate visual model package") < script.index("Build offline release scaffold")


def test_install_offline_release_script_announces_progress_for_interactive_steps():
    script = (PROJECT_ROOT / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8")

    assert "Write-StepBanner" in script
    assert "Prepare offline runtime files" in script
    assert "Resolve Python runtime" in script
    assert "Install offline runtime dependencies" in script
    assert "Run offline runtime preflight check" in script


def _prepare_minimal_install_runtime(tmp_path, preflight_source: str) -> Path:
    runtime_root = tmp_path / "offline-runtime"
    scripts_dir = runtime_root / "scripts"
    config_dir = runtime_root / "config"
    scripts_dir.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    (scripts_dir / "install_offline_release.ps1").write_text(
        (PROJECT_ROOT / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(preflight_source, encoding="utf-8")
    (config_dir / "system.json").write_text(
        json.dumps(
            {
                "auth_enabled": False,
                "auth_password_hash": "",
                "session_secret": "",
            }
        ),
        encoding="utf-8",
    )
    return runtime_root


def _run_minimal_install(runtime_root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(runtime_root / "scripts" / "install_offline_release.ps1"),
            "-InPlace",
            "-SkipDependencyInstall",
            "-PythonExe",
            sys.executable,
            "-AllowReadinessWarnings",
        ],
        cwd=runtime_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def test_install_offline_release_allows_fire_smoke_readiness_warning_during_install(tmp_path):
    runtime_root = _prepare_minimal_install_runtime(
        tmp_path,
        """
import json
import sys

print(json.dumps({
    "ready": False,
    "issues": [
        {
            "check": "fire_smoke_runtime_ready",
            "message": "Active cameras request fire/smoke detection. Run register_visual_model_package.py or disable fire/smoke detect types."
        }
    ]
}, ensure_ascii=False, indent=2))
raise SystemExit(1)
""",
    )

    result = _run_minimal_install(runtime_root)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "fire/smoke" in output
    assert "register_visual_model_package.py" in output
    assert "disable fire/smoke detect types" in output


def test_install_offline_release_still_fails_hard_preflight_blockers(tmp_path):
    runtime_root = _prepare_minimal_install_runtime(
        tmp_path,
        """
import json
import sys

print(json.dumps({
    "ready": False,
    "issues": [
        {
            "check": "model_exists",
            "message": "Model file is missing."
        }
    ]
}, ensure_ascii=False, indent=2))
raise SystemExit(1)
""",
    )

    result = _run_minimal_install(runtime_root)

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Model file is missing." in output


def test_install_offline_release_script_documents_install_only_readiness_warnings():
    script = (PROJECT_ROOT / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8")

    assert "[switch]$AllowReadinessWarnings" in script
    assert "fire_smoke_runtime_ready" in script
    assert "register_visual_model_package.py" in script
    assert "disable fire/smoke detect types" in script


def test_simulate_release_install_passes_bootstrap_credentials_to_avoid_interactive_hang():
    script = (PROJECT_ROOT / "scripts" / "simulate_release_install.ps1").read_text(encoding="utf-8")

    assert "install_offline_release.ps1" in script
    assert "'-BootstrapUsername'," in script
    assert "$AuthUsername" in script
    assert "'-BootstrapPassword'," in script
    assert "$AuthPassword" in script
