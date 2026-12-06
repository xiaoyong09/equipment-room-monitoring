import json
import subprocess
import sys
from pathlib import Path

from backend.core.distribution import WINDOWS_RUNTIME_SUPPORT_DLLS
from backend.models.config import SystemConfig


def _create_fake_python_runtime(runtime_root: Path) -> Path:
    (runtime_root / "DLLs").mkdir(parents=True)
    (runtime_root / "Lib" / "venv").mkdir(parents=True)
    (runtime_root / "Lib" / "ensurepip").mkdir(parents=True)
    (runtime_root / "Lib" / "site-packages" / "cv2").mkdir(parents=True)
    (runtime_root / "libs").mkdir(parents=True)

    (runtime_root / "python.exe").write_bytes(b"python")
    (runtime_root / "pythonw.exe").write_bytes(b"pythonw")
    (runtime_root / "python3.dll").write_bytes(b"dll")
    (runtime_root / "python312.dll").write_bytes(b"dll")
    (runtime_root / "python312._pth").write_text("Lib\n", encoding="utf-8")
    (runtime_root / "pyvenv.cfg").write_text("home = runtime\n", encoding="utf-8")
    for dll_name in WINDOWS_RUNTIME_SUPPORT_DLLS:
        (runtime_root / dll_name).write_bytes(b"dll")
    (runtime_root / "DLLs" / "_socket.pyd").write_bytes(b"dll")
    (runtime_root / "Lib" / "venv" / "__init__.py").write_text("", encoding="utf-8")
    (runtime_root / "Lib" / "ensurepip" / "__init__.py").write_text("", encoding="utf-8")
    (runtime_root / "Lib" / "site-packages" / "cv2" / "__init__.py").write_text(
        "__version__ = '4.8.1.78'\n",
        encoding="utf-8",
    )
    (runtime_root / "libs" / "python312.lib").write_bytes(b"lib")
    return runtime_root


def test_build_preinstalled_release_script_creates_archive_with_skip_dependency_install(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    python_runtime_root = _create_fake_python_runtime(tmp_path / "python-runtime")
    (project_root / "config").mkdir(parents=True)
    (project_root / "bin").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "samples" / "field-roi" / "images").mkdir(parents=True)
    (project_root / "assets" / "models").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "docs" / "pilot-camera-acceptance-runbook.md").write_text("# runbook", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-camera-config-patch.json").write_text('{"config": {}}', encoding="utf-8")
    (project_root / "docs" / "pilot-a01-indicators.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-switches.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "formal-delivery-acceptance-checklist.md").write_text("# formal acceptance checklist", encoding="utf-8")
    (project_root / "docs" / "site-acceptance-report-format.md").write_text("# site acceptance report format", encoding="utf-8")
    (project_root / "docs" / "火灾烟雾积水视觉识别测试SOP.md").write_text("# 火烟水 SOP", encoding="utf-8")
    (project_root / "docs" / "现场安装测试说明书.md").write_text("# manual", encoding="utf-8")
    (project_root / "docs" / "现场安装测试说明书.docx").write_bytes(b"docx")
    (project_root / "docs" / "现场复测操作手册.md").write_text("# field-retest-runbook", encoding="utf-8")
    (project_root / "docs" / "打包前最终检查清单.md").write_text("# prepackage-checklist", encoding="utf-8")
    (project_root / "docs" / "现场复测测试说明-2026-05-20-控制柜ROI报警规则人工映射.docx").write_bytes(b"retest-docx")
    (project_root / "docs" / "现场复测记录模板.md").write_text("# field-record-template", encoding="utf-8")
    (project_root / "docs" / "现场复测记录模板.docx").write_bytes(b"field-record-template-docx")
    (project_root / "samples" / "field-roi" / "manifest.json").write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "digital-meter-templates.json").write_text(
        '{"schema_version": 1, "templates": []}',
        encoding="utf-8",
    )
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text(
        (repo_root / "scripts" / "start_backend.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    for script_name in (
            "generate_audio_offline_samples.py",
            "generate_operations_acceptance_report.py",
            "generate_field_closure_pack.py",
            "site_acceptance.py",
            "run_site_acceptance.ps1",
            "apply_camera_scene_template.py",
            "load_digital_meter_template.py",
            "browser_smoke_core_pages.py",
            "browser_smoke_camera_scene_template.py",
            "run_pilot_scene_delivery.py",
            "replay_external_roi_service_samples.py",
            "replay_roi_samples.py",
            "compare_external_roi_service.py",
            "field_roi_coverage_summary.py",
            "digital_meter_ocr.py",
            "register_visual_model_package.py",
            "verify_production_release.py",
            "run_release_regression.py",
            "summarize_ops_health.py",
            "field_enhanced_acceptance.py",
            "generate_field_validation_tasks.py",
            "field_resource_closure_manifest.py",
            "smoke_postgresql_runtime.py",
            "run_postgresql_smoke_docker.py",
            "run_postgresql_smoke_local.py",
            "validate_gateway_protocol_package.py",
            "migrate_sqlite_to_postgresql.py",
            "drill_postgresql_cutover.py",
            "restore_camera_scene_template_backup.py",
            "drill_camera_scene_template_roundtrip.py",
        ):
        (project_root / "scripts" / script_name).write_text(
            (repo_root / "scripts" / script_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    (project_root / "bin" / "ffmpeg.exe").write_bytes(b"ffmpeg")
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")
    (project_root / "assets" / "models" / "fire-smoke.pt").write_bytes(b"fire-smoke")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path=str((project_root / "assets" / "models" / "model.pt").resolve()),
        fire_smoke_model_path=str((project_root / "assets" / "models" / "fire-smoke.pt").resolve()),
        ffmpeg_path=str((project_root / "bin" / "ffmpeg.exe").resolve()),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    output_root = tmp_path / "release-output"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/build_preinstalled_release.py",
            "--project-root",
            str(project_root),
            "--output-root",
            str(output_root),
            "--python-runtime-root",
            str(python_runtime_root),
            "--skip-dependency-install",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode == 0
    body = json.loads(result.stdout)
    bundle_root = Path(body["bundle_root"])
    archive_path = Path(body["archive_path"])
    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))
    distribution_config = json.loads((bundle_root / "runtime" / "config" / "system.json").read_text(encoding="utf-8"))

    assert bundle_root.exists()
    assert archive_path.exists()
    assert (bundle_root / "runtime" / "assets" / "models" / "fire-smoke.pt").exists()
    assert (bundle_root / "runtime" / "bin" / "ffmpeg.exe").exists()
    assert (bundle_root / "runtime" / "scripts" / "register_visual_model_package.py").exists()
    assert (bundle_root / "runtime" / "scripts" / "load_digital_meter_template.py").exists()
    assert (bundle_root / "runtime" / "scripts" / "digital_meter_ocr.py").exists()
    assert (bundle_root / "runtime" / "scripts" / "generate_operations_acceptance_report.py").exists()
    assert (bundle_root / "runtime" / "scripts" / "generate_field_closure_pack.py").exists()
    assert (bundle_root / "runtime" / "samples" / "field-roi" / "digital-meter-templates.json").exists()
    assert (bundle_root / "runtime" / "docs" / "火灾烟雾积水视觉识别测试SOP.md").exists()
    assert (bundle_root / "runtime" / "docs" / "现场安装测试说明书.docx").exists()
    assert (bundle_root / "runtime" / "docs" / "现场复测操作手册.md").exists()
    assert (bundle_root / "runtime" / "docs" / "打包前最终检查清单.md").exists()
    assert (bundle_root / "runtime" / "docs" / "现场复测测试说明-2026-05-20-控制柜ROI报警规则人工映射.docx").exists()
    assert (bundle_root / "runtime" / "docs" / "现场复测记录模板.md").exists()
    assert (bundle_root / "runtime" / "docs" / "现场复测记录模板.docx").exists()
    install_launcher_text = (bundle_root / "01-install-offline-runtime.cmd").read_text(encoding="utf-8")
    assert "-AllowReadinessWarnings" in install_launcher_text
    assert manifest["layout"] == "preinstalled-runtime"
    assert distribution_config["fire_smoke_model_path"] == "./assets/models/fire-smoke.pt"
    assert distribution_config["ffmpeg_path"] == "./bin/ffmpeg.exe"
    assert body["ready"] is True


def test_build_preinstalled_release_script_requires_runtime_root_for_skip_dependency_install(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "samples" / "field-roi" / "images").mkdir(parents=True)
    (project_root / "assets" / "models").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "checklist.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text(
        (repo_root / "scripts" / "start_backend.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")
    (project_root / "assets" / "models" / "fire-smoke.pt").write_bytes(b"fire-smoke")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path=str((project_root / "assets" / "models" / "model.pt").resolve()),
        fire_smoke_model_path=str((project_root / "assets" / "models" / "fire-smoke.pt").resolve()),
        enable_voice=False,
        enable_push=False,
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "scripts/build_preinstalled_release.py",
            "--project-root",
            str(project_root),
            "--output-root",
            str(tmp_path / "release-output"),
            "--skip-dependency-install",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode != 0
    assert "--python-runtime-root" in result.stderr


def test_build_preinstalled_release_script_rejects_incomplete_virtualenv_runtime(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    incomplete_runtime = tmp_path / "venv-like-runtime"
    (incomplete_runtime / "Scripts").mkdir(parents=True)
    (incomplete_runtime / "Lib" / "site-packages").mkdir(parents=True)
    (incomplete_runtime / "Scripts" / "python.exe").write_bytes(b"python")

    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "samples" / "field-roi" / "images").mkdir(parents=True)
    (project_root / "assets" / "models").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "docs" / "pilot-camera-acceptance-runbook.md").write_text("# runbook", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-camera-config-patch.json").write_text('{"config": {}}', encoding="utf-8")
    (project_root / "docs" / "pilot-a01-indicators.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-switches.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "火灾烟雾积水视觉识别测试SOP.md").write_text("# 火烟水 SOP", encoding="utf-8")
    (project_root / "docs" / "现场安装测试说明书.md").write_text("# manual", encoding="utf-8")
    (project_root / "docs" / "现场安装测试说明书.docx").write_bytes(b"docx")
    (project_root / "samples" / "field-roi" / "manifest.json").write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "digital-meter-templates.json").write_text('{"schema_version": 1, "templates": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text(
        (repo_root / "scripts" / "start_backend.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "scripts/build_preinstalled_release.py",
            "--project-root",
            str(project_root),
            "--output-root",
            str(tmp_path / "release-output"),
            "--python-runtime-root",
            str(incomplete_runtime),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode != 0
    assert (
        "not a complete Windows Python runtime root" in result.stderr
        or "does not point to a Windows Python runtime root containing python.exe" in result.stderr
    )
