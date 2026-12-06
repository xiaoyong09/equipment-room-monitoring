import json
import subprocess
import sys
from pathlib import Path
import shutil
import pytest

from backend.core.distribution import (
    WINDOWS_RUNTIME_SUPPORT_DLLS,
    _copy_python_runtime,
    build_offline_release_bundle,
    build_preinstalled_release_bundle,
    _bundle_asset_path,
)


def test_model_assets_with_same_filename_cannot_overwrite_active_weights(tmp_path):
    first, second = tmp_path / "model-a" / "best.pt", tmp_path / "model-b" / "best.pt"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_bytes(b"active-weights")
    second.write_bytes(b"candidate-weights")
    destination = tmp_path / "bundle" / "assets" / "models"
    cache = {}
    first_path = _bundle_asset_path(tmp_path, str(first), destination, cache)
    second_path = _bundle_asset_path(tmp_path, str(second), destination, cache)
    assert first_path != second_path
    assert (tmp_path / "bundle" / first_path).read_bytes() == b"active-weights"
    assert (tmp_path / "bundle" / second_path).read_bytes() == b"candidate-weights"
    assert _bundle_asset_path(tmp_path, str(first), destination, cache) == first_path
from backend.core.deployment import write_frontend_build_manifest
from backend.core.security import verify_password
from backend.models.config import SystemConfig
from backend.models.model_registry import register_visual_model, set_active_visual_model


def _create_fake_python_runtime(runtime_root: Path, *, include_site_packages: bool = False) -> Path:
    (runtime_root / "DLLs").mkdir(parents=True)
    (runtime_root / "Lib" / "venv").mkdir(parents=True)
    (runtime_root / "Lib" / "ensurepip").mkdir(parents=True)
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
    (runtime_root / "libs" / "python312.lib").write_bytes(b"lib")

    if include_site_packages:
        (runtime_root / "Lib" / "site-packages" / "cv2").mkdir(parents=True)
        (runtime_root / "Lib" / "site-packages" / "cv2" / "__init__.py").write_text(
            "__version__ = '4.8.1.78'\n",
            encoding="utf-8",
        )

    return runtime_root


def _create_minimal_preinstalled_project(project_root: Path, repo_root: Path) -> None:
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
    (project_root / "docs" / "formal-delivery-acceptance-checklist.md").write_text("# formal acceptance checklist", encoding="utf-8")
    (project_root / "docs" / "site-acceptance-report-format.md").write_text("# site acceptance report format", encoding="utf-8")
    (project_root / "docs" / "formal-delivery-acceptance-checklist.md").write_text("# formal acceptance checklist", encoding="utf-8")
    (project_root / "docs" / "site-acceptance-report-format.md").write_text("# site acceptance report format", encoding="utf-8")
    (project_root / "docs" / "formal-delivery-acceptance-checklist.md").write_text("# formal acceptance checklist", encoding="utf-8")
    (project_root / "docs" / "site-acceptance-report-format.md").write_text("# site acceptance report format", encoding="utf-8")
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
    (project_root / "samples" / "field-roi" / "manifest.json").write_text(
        '{"schema_version": 1, "samples": []}',
        encoding="utf-8",
    )
    (project_root / "samples" / "field-roi" / "digital-meter-templates.json").write_text(
        '{"schema_version": 1, "templates": []}',
        encoding="utf-8",
    )
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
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
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")
    (project_root / "assets" / "models" / "fire-smoke.pt").write_bytes(b"fire-smoke")


def _seed_frontend_sources_with_manifest(project_root: Path) -> None:
    (project_root / "frontend" / "src").mkdir(parents=True, exist_ok=True)
    (project_root / "frontend" / "src" / "main.js").write_text("console.log('ui')\n", encoding="utf-8")
    (project_root / "frontend" / "package.json").write_text("{}", encoding="utf-8")
    (project_root / "frontend" / "package-lock.json").write_text("{}", encoding="utf-8")
    (project_root / "frontend" / "vite.config.js").write_text("export default {}\n", encoding="utf-8")
    write_frontend_build_manifest(project_root / "frontend" / "dist", project_root / "frontend" / "src")


def test_copy_python_runtime_skips_test_payloads_and_site_packages(tmp_path):
    source_root = tmp_path / "python-runtime-source"
    destination_root = tmp_path / "python-runtime-dest"
    _create_fake_python_runtime(source_root)
    (source_root / "Lib" / "test" / "test_importlib" / "namespace_pkgs").mkdir(parents=True)
    (source_root / "Lib" / "site-packages").mkdir(parents=True)
    (
        source_root
        / "Lib"
        / "test"
        / "test_importlib"
        / "namespace_pkgs"
        / "resource.txt"
    ).write_text("skip me", encoding="utf-8")
    (source_root / "Lib" / "site-packages" / "skip.py").write_text("print('skip')", encoding="utf-8")

    copied = _copy_python_runtime(source_root=source_root, destination_root=destination_root)

    assert copied is True
    assert (destination_root / "python.exe").exists()
    assert (destination_root / "DLLs" / "_socket.pyd").exists()
    assert (destination_root / "Lib" / "venv" / "__init__.py").exists()
    assert (destination_root / "Lib" / "ensurepip" / "__init__.py").exists()
    for dll_name in WINDOWS_RUNTIME_SUPPORT_DLLS:
        assert (destination_root / dll_name).exists()
    assert not (destination_root / "Lib" / "test").exists()
    assert not (destination_root / "Lib" / "site-packages").exists()


def test_build_offline_release_bundle_creates_install_scaffold(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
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
    (project_root / "requirements.txt").write_text("fastapi==0.104.1", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("onnxruntime==1.18.0", encoding="utf-8")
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
    (project_root / "docs" / "2026-06-01-现场复测补充说明-ROI预览与音频点位.md").write_text("# roi-audio supplement", encoding="utf-8")
    (project_root / "docs" / "火烟数据源实验结论-2026-06-02.md").write_text("# fire smoke data notes", encoding="utf-8")
    (project_root / "docs" / "现场仪表配置测试详细说明-2026-06-01.docx").write_bytes(b"meter-config")
    (project_root / "docs" / "海康声纹采集链路现场排障单-2026-06-02.docx").write_bytes(b"audio-troubleshooting-cn")
    (project_root / "docs" / "audio-troubleshooting-2026-06-02.docx").write_bytes(b"audio-troubleshooting-en")
    (project_root / "samples" / "field-roi" / "manifest.json").write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "digital-meter-templates.json").write_text(
        '{"schema_version": 1, "templates": []}',
        encoding="utf-8",
    )
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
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

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        ffmpeg_path="./bin/ffmpeg.exe",
        enable_voice=False,
        enable_push=True,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
        push_webhook="https://live.example.com/webhook",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")
    _seed_frontend_sources_with_manifest(project_root)

    output_root = tmp_path / "release-output"
    result = build_offline_release_bundle(project_root=project_root, output_root=output_root)

    bundle_root = Path(result["bundle_root"])
    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))
    distribution_config = json.loads((bundle_root / "config" / "system.json").read_text(encoding="utf-8"))

    assert result["ready"] is True
    assert (bundle_root / "scripts" / "install_offline_release.ps1").exists()
    assert (bundle_root / "scripts" / "bootstrap_runtime_security.py").exists()
    assert (bundle_root / "scripts" / "site_acceptance.py").exists()
    assert (bundle_root / "scripts" / "run_site_acceptance.ps1").exists()
    assert (bundle_root / "scripts" / "apply_camera_scene_template.py").exists()
    assert (bundle_root / "scripts" / "load_digital_meter_template.py").exists()
    assert (bundle_root / "scripts" / "browser_smoke_core_pages.py").exists()
    assert (bundle_root / "scripts" / "browser_smoke_camera_scene_template.py").exists()
    assert (bundle_root / "scripts" / "run_pilot_scene_delivery.py").exists()
    assert (bundle_root / "scripts" / "replay_roi_samples.py").exists()
    assert (bundle_root / "scripts" / "compare_external_roi_service.py").exists()
    assert (bundle_root / "scripts" / "field_roi_coverage_summary.py").exists()
    assert (bundle_root / "scripts" / "digital_meter_ocr.py").exists()
    assert (bundle_root / "scripts" / "generate_operations_acceptance_report.py").exists()
    assert (bundle_root / "scripts" / "generate_field_closure_pack.py").exists()
    assert (bundle_root / "scripts" / "register_visual_model_package.py").exists()
    assert (bundle_root / "scripts" / "verify_production_release.py").exists()
    assert (bundle_root / "scripts" / "run_release_regression.py").exists()
    assert (bundle_root / "scripts" / "summarize_ops_health.py").exists()
    assert (bundle_root / "scripts" / "field_enhanced_acceptance.py").exists()
    assert (bundle_root / "scripts" / "generate_field_validation_tasks.py").exists()
    assert (bundle_root / "scripts" / "field_resource_closure_manifest.py").exists()
    assert (bundle_root / "scripts" / "replay_external_roi_service_samples.py").exists()
    assert (bundle_root / "scripts" / "smoke_postgresql_runtime.py").exists()
    assert (bundle_root / "scripts" / "run_postgresql_smoke_docker.py").exists()
    assert (bundle_root / "scripts" / "run_postgresql_smoke_local.py").exists()
    assert (bundle_root / "scripts" / "validate_gateway_protocol_package.py").exists()
    assert (bundle_root / "scripts" / "migrate_sqlite_to_postgresql.py").exists()
    assert (bundle_root / "scripts" / "drill_postgresql_cutover.py").exists()
    assert (bundle_root / "scripts" / "restore_camera_scene_template_backup.py").exists()
    assert (bundle_root / "scripts" / "verify_runtime_ready.ps1").exists()
    assert (bundle_root / "samples" / "field-roi" / "manifest.json").exists()
    assert (bundle_root / "samples" / "field-roi" / "digital-meter-templates.json").exists()
    assert (bundle_root / "scripts" / "drill_camera_scene_template_roundtrip.py").exists()
    assert (bundle_root / "bin" / "ffmpeg.exe").exists()
    assert (bundle_root / "docs" / "pilot-camera-acceptance-runbook.md").exists()
    assert (bundle_root / "docs" / "pilot-a01-camera-config-patch.json").exists()
    assert (bundle_root / "docs" / "pilot-a01-indicators.json").exists()
    assert (bundle_root / "docs" / "pilot-a01-meters.json").exists()
    assert (bundle_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").exists()
    assert (bundle_root / "docs" / "pilot-a01-switches.json").exists()
    assert (bundle_root / "docs" / "formal-delivery-acceptance-checklist.md").exists()
    assert (bundle_root / "docs" / "site-acceptance-report-format.md").exists()
    assert (bundle_root / "docs" / "火灾烟雾积水视觉识别测试SOP.md").exists()
    assert (bundle_root / "docs" / "现场安装测试说明书.md").exists()
    assert (bundle_root / "docs" / "现场安装测试说明书.docx").exists()
    assert (bundle_root / "docs" / "现场复测操作手册.md").exists()
    assert (bundle_root / "docs" / "打包前最终检查清单.md").exists()
    assert (bundle_root / "docs" / "现场复测测试说明-2026-05-20-控制柜ROI报警规则人工映射.docx").exists()
    assert (bundle_root / "docs" / "现场复测记录模板.md").exists()
    assert (bundle_root / "docs" / "现场复测记录模板.docx").exists()
    assert (bundle_root / "docs" / "2026-06-01-现场复测补充说明-ROI预览与音频点位.md").exists()
    assert (bundle_root / "docs" / "火烟数据源实验结论-2026-06-02.md").exists()
    assert (bundle_root / "docs" / "现场仪表配置测试详细说明-2026-06-01.docx").exists()
    assert (bundle_root / "docs" / "海康声纹采集链路现场排障单-2026-06-02.docx").exists()
    assert (bundle_root / "docs" / "audio-troubleshooting-2026-06-02.docx").exists()
    assert (bundle_root / "01-install-offline-runtime.cmd").exists()
    assert (bundle_root / "02-start-monitoring-system.cmd").exists()
    assert (bundle_root / "03-verify-running-system.cmd").exists()
    assert (bundle_root / "README-START.txt").exists()
    assert (bundle_root / "wheelhouse").is_dir()
    install_script_text = (bundle_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8")
    install_launcher_text = (bundle_root / "01-install-offline-runtime.cmd").read_text(encoding="utf-8")
    start_launcher_text = (bundle_root / "02-start-monitoring-system.cmd").read_text(encoding="utf-8")
    verify_launcher_text = (bundle_root / "03-verify-running-system.cmd").read_text(encoding="utf-8")
    assert not (bundle_root / "01-install-offline-runtime.cmd").read_bytes().startswith(b"\xef\xbb\xbf")
    assert not (bundle_root / "02-start-monitoring-system.cmd").read_bytes().startswith(b"\xef\xbb\xbf")
    assert not (bundle_root / "03-verify-running-system.cmd").read_bytes().startswith(b"\xef\xbb\xbf")
    assert "Assert-SafeTargetRoot" in install_script_text
    assert "Unsafe target root" in install_script_text
    assert install_launcher_text.startswith("@echo off")
    assert start_launcher_text.startswith("@echo off")
    assert verify_launcher_text.startswith("@echo off")
    assert ".\\scripts\\install_offline_release.ps1" in install_launcher_text
    assert ".\\runtime\\scripts\\start_backend.ps1" in start_launcher_text
    assert "Backend startup failed" in start_launcher_text
    assert "pause" in start_launcher_text
    assert ".\\runtime\\scripts\\verify_runtime_ready.ps1" in verify_launcher_text
    readme_text = (bundle_root / "README-START.txt").read_text(encoding="utf-8")
    assert "如果控制台停在“管理员密码”输入提示处，说明脚本正在等待输入。" in readme_text
    assert "输入密码时屏幕不会回显字符。" in readme_text
    assert "runtime\\secrets\\bootstrap-credentials.json 会在初始化完成后生成。" in readme_text
    assert "03-verify-running-system.cmd" in readme_text
    assert distribution_config["auth_password_hash"] == ""
    assert distribution_config["session_secret"] == "change-this-session-secret-before-delivery"
    assert distribution_config["push_webhook"] == ""
    assert distribution_config["ffmpeg_path"] == "./bin/ffmpeg.exe"
    assert manifest["paths"]["wheelhouse"].endswith("wheelhouse")
    assert manifest["paths"]["frontend_dist"].endswith("frontend/dist")


def test_build_offline_release_bundle_rejects_missing_frontend_build_manifest(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    _create_minimal_preinstalled_project(project_root, repo_root)
    (project_root / "frontend" / "src").mkdir(parents=True, exist_ok=True)
    (project_root / "frontend" / "src" / "main.js").write_text("console.log('ui')\n", encoding="utf-8")
    (project_root / "frontend" / "package.json").write_text("{}", encoding="utf-8")
    (project_root / "frontend" / "package-lock.json").write_text("{}", encoding="utf-8")
    (project_root / "frontend" / "vite.config.js").write_text("export default {}\n", encoding="utf-8")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        enable_voice=False,
        enable_push=False,
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    with pytest.raises(ValueError, match="Frontend build manifest is missing"):
        build_offline_release_bundle(
            project_root=project_root,
            output_root=tmp_path / "release-output",
        )


def test_build_offline_release_bundle_rewrites_absolute_model_path_to_bundled_asset(tmp_path):
    project_root = tmp_path / "project"
    absolute_model_root = tmp_path / "absolute-models"
    absolute_model_root.mkdir(parents=True)
    absolute_model_path = absolute_model_root / "field-model.pt"
    absolute_model_path.write_bytes(b"model")

    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text("Write-Host start", encoding="utf-8")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path=str(absolute_model_path),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    output_root = tmp_path / "release-output"
    result = build_offline_release_bundle(project_root=project_root, output_root=output_root)
    bundle_root = Path(result["bundle_root"])
    distribution_config = json.loads((bundle_root / "config" / "system.json").read_text(encoding="utf-8"))

    assert (bundle_root / "assets" / "models" / "field-model.pt").exists()
    assert distribution_config["model_path"] == "./assets/models/field-model.pt"


def test_build_offline_release_bundle_rewrites_fire_smoke_model_path_to_bundled_asset(tmp_path):
    project_root = tmp_path / "project"
    absolute_model_root = tmp_path / "absolute-models"
    absolute_model_root.mkdir(parents=True)
    fire_smoke_model_path = absolute_model_root / "fire-smoke-field.pt"
    fire_smoke_model_path.write_bytes(b"fire-smoke")

    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)
    (project_root / "assets" / "models").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text("Write-Host start", encoding="utf-8")
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        fire_smoke_model_path=str(fire_smoke_model_path),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    output_root = tmp_path / "release-output"
    result = build_offline_release_bundle(project_root=project_root, output_root=output_root)
    bundle_root = Path(result["bundle_root"])
    distribution_config = json.loads((bundle_root / "config" / "system.json").read_text(encoding="utf-8"))

    assert (bundle_root / "assets" / "models" / "fire-smoke-field.pt").exists()
    assert distribution_config["fire_smoke_model_path"] == "./assets/models/fire-smoke-field.pt"


def test_build_offline_release_bundle_rewrites_visual_model_registry_to_bundled_assets(tmp_path):
    project_root = tmp_path / "project"
    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)
    (project_root / "assets" / "models" / "registry").mkdir(parents=True)

    model_path = project_root / "assets" / "models" / "fire-smoke-prod.pt"
    labels_path = project_root / "assets" / "models" / "fire-smoke-prod-labels.json"
    metrics_path = project_root / "assets" / "models" / "fire-smoke-prod-metrics.json"
    report_path = project_root / "assets" / "models" / "fire-smoke-prod-report.md"
    replay_path = project_root / "logs" / "release-bundle" / "roi-sample-replay-report.json"
    coverage_path = project_root / "logs" / "release-bundle" / "field-roi-coverage-summary.json"

    model_path.write_bytes(b"fire-smoke")
    labels_path.write_text(json.dumps(["fire", "smoke"], ensure_ascii=False), encoding="utf-8")
    metrics_path.write_text(
        json.dumps(
            {
                "evaluation_set": {
                    "sample_count": 6,
                    "label_counts": {"fire": 3, "smoke": 3},
                },
                "mAP50": 0.88,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    report_path.write_text("# report\n", encoding="utf-8")
    replay_path.parent.mkdir(parents=True, exist_ok=True)
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    replay_path.write_text(
        json.dumps(
            {
                "ok": True,
                "summary": {"total": 27, "passed": 27, "failed": 0, "skipped": 0},
                "metrics": {
                    "total": 27,
                    "evaluated": 27,
                    "passed": 27,
                    "failed": 0,
                    "skipped": 0,
                    "pass_rate": 1.0,
                    "by_roi_type": {
                        "indicator": {"pass_rate": 1.0},
                        "meter": {"pass_rate": 1.0},
                        "switch": {"pass_rate": 1.0},
                        "water_leak": {"pass_rate": 1.0},
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    coverage_path.write_text(
        json.dumps(
            {"summary": {"total_samples": 27, "roi_type_count": 4, "coverage_gap_count": 0, "sample_pool_issue_count": 0}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text("Write-Host start", encoding="utf-8")

    register_visual_model(
        registry_root=project_root / "assets" / "models" / "registry",
        model_name="fire-smoke-prod",
        model_path=model_path,
        labels=["fire", "smoke"],
        labels_path=labels_path,
        metrics_path=metrics_path,
        evaluation_report_path=report_path,
        field_replay_report_path=replay_path,
        field_coverage_report_path=coverage_path,
        stage="production",
    )
    set_active_visual_model(
        registry_root=project_root / "assets" / "models" / "registry",
        model_name="fire-smoke-prod",
        stage="production",
    )

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/fire-smoke-prod.pt",
        fire_smoke_model_path="./assets/models/fire-smoke-prod.pt",
        visual_model_name="fire-smoke-prod",
        visual_model_path="./assets/models/fire-smoke-prod.pt",
        visual_model_stage="production",
        visual_model_labels=["fire", "smoke"],
        visual_model_metrics_path="./assets/models/fire-smoke-prod-metrics.json",
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    output_root = tmp_path / "release-output"
    result = build_offline_release_bundle(project_root=project_root, output_root=output_root)
    bundle_root = Path(result["bundle_root"])

    registry_payload = json.loads((bundle_root / "assets" / "models" / "registry" / "index.json").read_text(encoding="utf-8"))
    entry = registry_payload["models"]["fire-smoke-prod"]

    assert entry["model_path"] == "./assets/models/fire-smoke-prod.pt"
    assert entry["labels_path"] == "./assets/models/fire-smoke-prod-labels.json"
    assert entry["metrics_path"] == "./assets/models/fire-smoke-prod-metrics.json"
    assert entry["evaluation_report_path"] == "./assets/models/fire-smoke-prod-report.md"
    assert registry_payload["active_model"] == "fire-smoke-prod"
    assert registry_payload["active_stage"] == "production"
    assert (bundle_root / "assets" / "models" / "registry" / "index.json").exists()
    assert (bundle_root / "assets" / "models" / "fire-smoke-prod.pt").exists()
    assert (bundle_root / "assets" / "models" / "fire-smoke-prod-labels.json").exists()
    assert (bundle_root / "assets" / "models" / "fire-smoke-prod-metrics.json").exists()
    assert (bundle_root / "assets" / "models" / "fire-smoke-prod-report.md").exists()


def test_build_preinstalled_release_bundle_creates_runtime_scaffold(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    python_runtime_root = _create_fake_python_runtime(tmp_path / "python-runtime", include_site_packages=True)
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
        "compare_external_roi_service.py",
        "load_digital_meter_template.py",
        "browser_smoke_core_pages.py",
        "browser_smoke_camera_scene_template.py",
        "run_pilot_scene_delivery.py",
        "replay_external_roi_service_samples.py",
        "replay_roi_samples.py",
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
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")
    (project_root / "assets" / "models" / "fire-smoke.pt").write_bytes(b"fire-smoke")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path=str((project_root / "assets" / "models" / "model.pt").resolve()),
        fire_smoke_model_path=str((project_root / "assets" / "models" / "fire-smoke.pt").resolve()),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    output_root = tmp_path / "release-output"
    result = build_preinstalled_release_bundle(
        project_root=project_root,
        output_root=output_root,
        python_runtime_root=python_runtime_root,
        skip_dependency_install=True,
    )

    bundle_root = Path(result["bundle_root"])
    runtime_root = bundle_root / "runtime"
    distribution_config = json.loads((runtime_root / "config" / "system.json").read_text(encoding="utf-8"))
    install_launcher_text = (bundle_root / "01-install-offline-runtime.cmd").read_text(encoding="utf-8")
    start_script_text = (runtime_root / "scripts" / "start_backend.ps1").read_text(encoding="utf-8")
    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))

    assert runtime_root.exists()
    assert (runtime_root / "python-runtime" / "python.exe").exists()
    for dll_name in WINDOWS_RUNTIME_SUPPORT_DLLS:
        assert (runtime_root / "python-runtime" / dll_name).exists()
    assert (runtime_root / "assets" / "models" / "model.pt").exists()
    assert (runtime_root / "assets" / "models" / "fire-smoke.pt").exists()
    assert (runtime_root / "scripts" / "site_acceptance.py").exists()
    assert (runtime_root / "scripts" / "run_site_acceptance.ps1").exists()
    assert (runtime_root / "scripts" / "apply_camera_scene_template.py").exists()
    assert (runtime_root / "scripts" / "load_digital_meter_template.py").exists()
    assert (runtime_root / "scripts" / "browser_smoke_core_pages.py").exists()
    assert (runtime_root / "scripts" / "browser_smoke_camera_scene_template.py").exists()
    assert (runtime_root / "scripts" / "run_pilot_scene_delivery.py").exists()
    assert (runtime_root / "scripts" / "replay_roi_samples.py").exists()
    assert (runtime_root / "scripts" / "compare_external_roi_service.py").exists()
    assert (runtime_root / "scripts" / "field_roi_coverage_summary.py").exists()
    assert (runtime_root / "scripts" / "digital_meter_ocr.py").exists()
    assert (runtime_root / "scripts" / "register_visual_model_package.py").exists()
    assert (runtime_root / "scripts" / "verify_production_release.py").exists()
    assert (runtime_root / "scripts" / "run_release_regression.py").exists()
    assert (runtime_root / "scripts" / "summarize_ops_health.py").exists()
    assert (runtime_root / "scripts" / "field_enhanced_acceptance.py").exists()
    assert (runtime_root / "scripts" / "generate_field_validation_tasks.py").exists()
    assert (runtime_root / "scripts" / "field_resource_closure_manifest.py").exists()
    assert (runtime_root / "scripts" / "replay_external_roi_service_samples.py").exists()
    assert (runtime_root / "scripts" / "smoke_postgresql_runtime.py").exists()
    assert (runtime_root / "scripts" / "run_postgresql_smoke_docker.py").exists()
    assert (runtime_root / "scripts" / "run_postgresql_smoke_local.py").exists()
    assert (runtime_root / "scripts" / "validate_gateway_protocol_package.py").exists()
    assert (runtime_root / "scripts" / "migrate_sqlite_to_postgresql.py").exists()
    assert (runtime_root / "scripts" / "drill_postgresql_cutover.py").exists()
    assert (runtime_root / "scripts" / "restore_camera_scene_template_backup.py").exists()
    assert (runtime_root / "scripts" / "verify_runtime_ready.ps1").exists()
    assert (runtime_root / "samples" / "field-roi" / "manifest.json").exists()
    assert (runtime_root / "samples" / "field-roi" / "digital-meter-templates.json").exists()
    assert (runtime_root / "scripts" / "drill_camera_scene_template_roundtrip.py").exists()
    assert (runtime_root / "docs" / "pilot-camera-acceptance-runbook.md").exists()
    assert (runtime_root / "docs" / "pilot-a01-camera-config-patch.json").exists()
    assert (runtime_root / "docs" / "pilot-a01-indicators.json").exists()
    assert (runtime_root / "docs" / "pilot-a01-meters.json").exists()
    assert (runtime_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").exists()
    assert (runtime_root / "docs" / "pilot-a01-switches.json").exists()
    assert (runtime_root / "docs" / "formal-delivery-acceptance-checklist.md").exists()
    assert (runtime_root / "docs" / "site-acceptance-report-format.md").exists()
    assert (runtime_root / "docs" / "火灾烟雾积水视觉识别测试SOP.md").exists()
    assert (runtime_root / "docs" / "现场安装测试说明书.md").exists()
    assert (runtime_root / "docs" / "现场安装测试说明书.docx").exists()
    assert (runtime_root / "docs" / "现场复测操作手册.md").exists()
    assert (runtime_root / "docs" / "打包前最终检查清单.md").exists()
    assert (runtime_root / "docs" / "现场复测测试说明-2026-05-20-控制柜ROI报警规则人工映射.docx").exists()
    assert (runtime_root / "docs" / "现场复测记录模板.md").exists()
    assert (runtime_root / "docs" / "现场复测记录模板.docx").exists()
    assert distribution_config["model_path"] == "./assets/models/model.pt"
    assert distribution_config["fire_smoke_model_path"] == "./assets/models/fire-smoke.pt"
    assert (bundle_root / "03-verify-running-system.cmd").exists()
    assert "-InPlace" in install_launcher_text
    assert "-SkipDependencyInstall" in install_launcher_text
    assert "python-runtime\\python.exe" in start_script_text
    readme_text = (bundle_root / "README-START.txt").read_text(encoding="utf-8")
    assert "如果控制台停在“管理员密码”输入提示处，说明脚本正在等待输入。" in readme_text
    assert "输入密码时屏幕不会回显字符。" in readme_text
    assert "runtime\\secrets\\bootstrap-credentials.json 会在初始化完成后生成。" in readme_text
    assert "03-verify-running-system.cmd" in readme_text
    assert manifest["layout"] == "preinstalled-runtime"
    assert manifest["paths"]["runtime_root"].endswith("runtime")


def test_build_preinstalled_release_bundle_keeps_site_packages_when_skipping_dependency_install(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    python_runtime_root = _create_fake_python_runtime(tmp_path / "python-runtime", include_site_packages=True)
    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "samples" / "field-roi" / "images").mkdir(parents=True)
    (project_root / "assets" / "models").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("opencv-python==4.8.1.78", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "checklist.md").write_text("# checklist", encoding="utf-8")
    (project_root / "docs" / "pilot-camera-acceptance-runbook.md").write_text("# runbook", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-camera-config-patch.json").write_text('{"config": {}}', encoding="utf-8")
    (project_root / "docs" / "pilot-a01-indicators.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-switches.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "field-sop.md").write_text("# sop", encoding="utf-8")
    (project_root / "docs" / "manual.md").write_text("# manual", encoding="utf-8")
    (project_root / "docs" / "manual.docx").write_bytes(b"docx")
    (project_root / "docs" / "retest.docx").write_bytes(b"retest-docx")
    (project_root / "samples" / "field-roi" / "manifest.json").write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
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
        "compare_external_roi_service.py",
        "browser_smoke_core_pages.py",
        "browser_smoke_camera_scene_template.py",
        "run_pilot_scene_delivery.py",
        "replay_external_roi_service_samples.py",
        "replay_roi_samples.py",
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

    result = build_preinstalled_release_bundle(
        project_root=project_root,
        output_root=tmp_path / "release-output",
        python_runtime_root=python_runtime_root,
        skip_dependency_install=True,
    )

    site_packages = Path(result["bundle_root"]) / "runtime" / "python-runtime" / "Lib" / "site-packages"
    assert site_packages.exists()
    assert any(site_packages.iterdir())


def test_build_preinstalled_release_bundle_excludes_portable_unsafe_pth_files(tmp_path):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    _create_minimal_preinstalled_project(project_root, repo_root)
    python_runtime_root = _create_fake_python_runtime(tmp_path / "python-runtime", include_site_packages=True)
    site_packages = python_runtime_root / "Lib" / "site-packages"
    (site_packages / "distutils-precedence.pth").write_text("import _distutils_hack\n", encoding="utf-8")
    (site_packages / "pywin32.pth").write_text("import pywin32_bootstrap\n", encoding="utf-8")
    (site_packages / "__editable__.demo-0.1.0.pth").write_text("import __editable___demo_0_1_0_finder\n", encoding="utf-8")
    (site_packages / "__editable___demo_0_1_0_finder.py").write_text("raise RuntimeError('host-path only')\n", encoding="utf-8")

    result = build_preinstalled_release_bundle(
        project_root=project_root,
        output_root=tmp_path / "output",
        python_runtime_root=python_runtime_root,
        wheelhouse_root=None,
        skip_dependency_install=True,
    )

    bundled_site_packages = Path(result["bundle_root"]) / "runtime" / "python-runtime" / "Lib" / "site-packages"
    assert bundled_site_packages.exists()
    assert not (bundled_site_packages / "distutils-precedence.pth").exists()
    assert not (bundled_site_packages / "pywin32.pth").exists()
    assert not (bundled_site_packages / "__editable__.demo-0.1.0.pth").exists()
    assert not (bundled_site_packages / "__editable___demo_0_1_0_finder.py").exists()


def test_build_preinstalled_release_bundle_requires_explicit_runtime_when_skipping_dependency_install(tmp_path):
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
    (project_root / "docs" / "pilot-camera-acceptance-runbook.md").write_text("# runbook", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-camera-config-patch.json").write_text('{"config": {}}', encoding="utf-8")
    (project_root / "docs" / "pilot-a01-indicators.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-switches.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "field-sop.md").write_text("# sop", encoding="utf-8")
    (project_root / "docs" / "manual.md").write_text("# manual", encoding="utf-8")
    (project_root / "docs" / "manual.docx").write_bytes(b"docx")
    (project_root / "docs" / "retest.docx").write_bytes(b"retest-docx")
    (project_root / "samples" / "field-roi" / "manifest.json").write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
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
        "compare_external_roi_service.py",
        "browser_smoke_core_pages.py",
        "browser_smoke_camera_scene_template.py",
        "run_pilot_scene_delivery.py",
        "replay_external_roi_service_samples.py",
        "replay_roi_samples.py",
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

    try:
        build_preinstalled_release_bundle(
            project_root=project_root,
            output_root=tmp_path / "release-output",
            skip_dependency_install=True,
        )
    except ValueError as exc:
        assert "python_runtime_root" in str(exc)
    else:
        raise AssertionError("expected build_preinstalled_release_bundle to require python_runtime_root")

def test_install_offline_release_surfaces_preflight_failures(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "print('{\"ready\": false}')\nraise SystemExit(1)\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(scripts_dir / "install_offline_release.ps1"),
            "-TargetRoot",
            str(target_root),
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode != 0


def test_install_offline_release_rejects_source_checkout_target(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    scripts_dir.mkdir(parents=True)
    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    source_checkout = tmp_path / "source-checkout"
    (source_checkout / ".git").mkdir(parents=True)
    (source_checkout / "backend").mkdir()
    (source_checkout / "frontend").mkdir()
    (source_checkout / "scripts").mkdir()
    (source_checkout / "tests").mkdir()
    (source_checkout / "main.py").write_text("print('source')", encoding="utf-8")

    fake_python = tmp_path / "python.cmd"
    fake_python.write_text("@echo python should not be invoked\r\nexit /b 87\r\n", encoding="utf-8")

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(scripts_dir / "install_offline_release.ps1"),
            "-TargetRoot",
            str(source_checkout),
            "-PythonExe",
            str(fake_python),
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    combined_output = f"{result.stdout}\n{result.stderr}"
    assert result.returncode != 0
    assert "Unsafe target root" in combined_output
    assert "python should not be invoked" not in combined_output


def test_install_offline_release_can_bootstrap_before_preflight(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    config_dir = bundle_root / "config"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)
    config_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (config_dir / "system.json").write_text(
        json.dumps(
            {
                "auth_enabled": True,
                "auth_username": "admin",
                "auth_password_hash": "",
                "session_secret": "change-this-session-secret-before-delivery",
            }
        ),
        encoding="utf-8",
    )
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                "config = json.loads(Path('config/system.json').read_text(encoding='utf-8'))",
                "ready = config.get('auth_password_hash') == 'hash-ok' and config.get('session_secret') == 'secret-ok'",
                "print(json.dumps({'ready': ready}))",
                "raise SystemExit(0 if ready else 1)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (scripts_dir / "bootstrap_runtime_security.py").write_text(
        "\n".join(
            [
                "import json",
                "import sys",
                "from pathlib import Path",
                "",
                "args = sys.argv[1:]",
                "def get_arg(name, default=''):",
                "    try:",
                "        index = args.index(name)",
                "    except ValueError:",
                "        return default",
                "    if index + 1 >= len(args):",
                "        return default",
                "    return args[index + 1]",
                "",
                "config_path = Path(get_arg('--config-path'))",
                "credentials_output = Path(get_arg('--credentials-output'))",
                "username = get_arg('--username', 'admin')",
                "password = get_arg('--password', '')",
                "config = json.loads(config_path.read_text(encoding='utf-8'))",
                "config['auth_username'] = username",
                "config['auth_password_hash'] = 'hash-ok'",
                "config['session_secret'] = 'secret-ok'",
                "config['trusted_hosts'] = [args[index + 1] for index, value in enumerate(args) if value == '--trusted-host' and index + 1 < len(args)]",
                "config_path.write_text(json.dumps(config), encoding='utf-8')",
                "credentials_output.parent.mkdir(parents=True, exist_ok=True)",
                "credentials_output.write_text(json.dumps({'username': username, 'password': password, 'session_secret': 'secret-ok'}), encoding='utf-8')",
                "print(json.dumps(config))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(scripts_dir / "install_offline_release.ps1"),
            "-TargetRoot",
            str(target_root),
            "-SkipDependencyInstall",
            "-PythonExe",
            sys.executable,
            "-BootstrapUsername",
            "site-admin",
            "-BootstrapPassword",
            "StrongPassword123",
            "-TrustedHost",
            "127.0.0.1",
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode == 0
    installed_config = json.loads((target_root / "config" / "system.json").read_text(encoding="utf-8"))
    assert installed_config["auth_username"] == "site-admin"
    assert installed_config["auth_password_hash"] == "hash-ok"
    assert installed_config["session_secret"] == "secret-ok"
    assert installed_config["trusted_hosts"] == ["127.0.0.1"]


def test_install_offline_release_reads_utf8_config_with_chinese_notes(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    config_dir = bundle_root / "config"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)
    config_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    config = SystemConfig.load(str(project_root / "deploy" / "output" / "package-system-selfcontained.json"))
    (config_dir / "system.json").write_text(config.to_json(), encoding="utf-8")
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                "config = json.loads(Path('config/system.json').read_text(encoding='utf-8'))",
                "ready = config.get('auth_password_hash') == 'hash-ok' and config.get('session_secret') == 'secret-ok'",
                "print(json.dumps({'ready': ready}))",
                "raise SystemExit(0 if ready else 1)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (scripts_dir / "bootstrap_runtime_security.py").write_text(
        "\n".join(
            [
                "import json",
                "import sys",
                "from pathlib import Path",
                "",
                "args = sys.argv[1:]",
                "def get_arg(name, default=''):",
                "    try:",
                "        index = args.index(name)",
                "    except ValueError:",
                "        return default",
                "    if index + 1 >= len(args):",
                "        return default",
                "    return args[index + 1]",
                "",
                "config_path = Path(get_arg('--config-path'))",
                "credentials_output = Path(get_arg('--credentials-output'))",
                "username = get_arg('--username', 'admin')",
                "password = get_arg('--password', '')",
                "config = json.loads(config_path.read_text(encoding='utf-8'))",
                "config['auth_username'] = username",
                "config['auth_password_hash'] = 'hash-ok'",
                "config['session_secret'] = 'secret-ok'",
                "config_path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')",
                "credentials_output.parent.mkdir(parents=True, exist_ok=True)",
                "credentials_output.write_text(json.dumps({'username': username, 'password': password, 'session_secret': 'secret-ok'}), encoding='utf-8')",
                "print(json.dumps(config, ensure_ascii=False))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    command = "\n".join(
        [
            "function Read-Host {",
            "    param([string]$Prompt, [switch]$AsSecureString)",
            "    if ($AsSecureString) {",
            "        return ConvertTo-SecureString 'StrongPassword123' -AsPlainText -Force",
            "    }",
            "    return 'site-admin'",
            "}",
            f"& '{(scripts_dir / 'install_offline_release.ps1').as_posix()}' -TargetRoot '{target_root.as_posix()}' -PythonExe '{sys.executable}'",
            "exit $LASTEXITCODE",
        ]
    )
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ],
        cwd=str(bundle_root),
        capture_output=True,
        timeout=300,
    )

    assert result.returncode == 0, (result.stdout + b"\n" + result.stderr).decode("utf-8", errors="replace")
    installed_config = json.loads((target_root / "config" / "system.json").read_text(encoding="utf-8"))
    assert installed_config["auth_username"] == "site-admin"
    assert installed_config["auth_password_hash"] == "hash-ok"
    assert installed_config["session_secret"] == "secret-ok"


def test_install_offline_release_prompts_for_bootstrap_when_auth_is_enabled(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    config_dir = bundle_root / "config"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)
    config_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (config_dir / "system.json").write_text(
        json.dumps(
            {
                "auth_enabled": True,
                "auth_username": "admin",
                "auth_password_hash": "",
                "session_secret": "change-this-session-secret-before-delivery",
            }
        ),
        encoding="utf-8",
    )
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                "config = json.loads(Path('config/system.json').read_text(encoding='utf-8'))",
                "ready = config.get('auth_password_hash') == 'hash-ok' and config.get('session_secret') == 'secret-ok'",
                "print(json.dumps({'ready': ready}))",
                "raise SystemExit(0 if ready else 1)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (scripts_dir / "bootstrap_runtime_security.py").write_text(
        "\n".join(
            [
                "import json",
                "import sys",
                "from pathlib import Path",
                "",
                "args = sys.argv[1:]",
                "def get_arg(name, default=''):",
                "    try:",
                "        index = args.index(name)",
                "    except ValueError:",
                "        return default",
                "    if index + 1 >= len(args):",
                "        return default",
                "    return args[index + 1]",
                "",
                "config_path = Path(get_arg('--config-path'))",
                "credentials_output = Path(get_arg('--credentials-output'))",
                "username = get_arg('--username', 'admin')",
                "config = json.loads(config_path.read_text(encoding='utf-8'))",
                "config['auth_username'] = username",
                "config['auth_password_hash'] = 'hash-ok'",
                "config['session_secret'] = 'secret-ok'",
                "config_path.write_text(json.dumps(config), encoding='utf-8')",
                "credentials_output.parent.mkdir(parents=True, exist_ok=True)",
                "credentials_output.write_text(json.dumps({'username': username, 'password': 'StrongPassword123', 'session_secret': 'secret-ok'}), encoding='utf-8')",
                "print(json.dumps(config))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    command = "\n".join(
        [
            "function Read-Host {",
            "    param([string]$Prompt, [switch]$AsSecureString)",
            "    if ($AsSecureString) {",
            "        return ConvertTo-SecureString 'StrongPassword123' -AsPlainText -Force",
            "    }",
            "    return 'site-admin'",
            "}",
            f"& '{(scripts_dir / 'install_offline_release.ps1').as_posix()}' -TargetRoot '{target_root.as_posix()}' -PythonExe '{sys.executable}'",
            "exit $LASTEXITCODE",
        ]
    )
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode == 0
    assert "如果控制台停在“管理员密码”输入提示处，说明脚本正在等待输入。" in result.stdout
    assert "输入密码时屏幕不会回显字符，输入完成后按回车即可。" in result.stdout
    assert "已生成凭据文件：.\\secrets\\bootstrap-credentials.json" in result.stdout
    installed_config = json.loads((target_root / "config" / "system.json").read_text(encoding="utf-8"))
    assert installed_config["auth_username"] == "site-admin"
    assert installed_config["auth_password_hash"] == "hash-ok"
    assert installed_config["session_secret"] == "secret-ok"


def test_install_offline_release_preserves_special_character_passwords(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    config_dir = bundle_root / "config"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)
    config_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (config_dir / "system.json").write_text(
        json.dumps(
            {
                "auth_enabled": True,
                "auth_username": "admin",
                "auth_password_hash": "",
                "session_secret": "change-this-session-secret-before-delivery",
            }
        ),
        encoding="utf-8",
    )
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "\n".join(
            [
                "print('{\"ready\": true}')",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (scripts_dir / "bootstrap_runtime_security.py").write_text(
        (project_root / "scripts" / "bootstrap_runtime_security.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bundle_root / "backend" / "core").mkdir(parents=True)
    (bundle_root / "backend" / "models").mkdir(parents=True)
    (bundle_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (bundle_root / "backend" / "core" / "__init__.py").write_text("", encoding="utf-8")
    (bundle_root / "backend" / "models" / "__init__.py").write_text("", encoding="utf-8")
    (bundle_root / "backend" / "core" / "distribution.py").write_text(
        (project_root / "backend" / "core" / "distribution.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bundle_root / "backend" / "core" / "security.py").write_text(
        (project_root / "backend" / "core" / "security.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bundle_root / "backend" / "models" / "config.py").write_text(
        (project_root / "backend" / "models" / "config.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bundle_root / "backend" / "models" / "camera.py").write_text(
        (project_root / "backend" / "models" / "camera.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bundle_root / "backend" / "models" / "model_registry.py").write_text(
        (project_root / "backend" / "models" / "model_registry.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bundle_root / "fastapi").mkdir(parents=True)
    (bundle_root / "fastapi" / "__init__.py").write_text("", encoding="utf-8")
    (bundle_root / "fastapi" / "responses.py").write_text(
        "\n".join(
            [
                "class JSONResponse:",
                "    def __init__(self, status_code=200, content=None):",
                "        self.status_code = status_code",
                "        self.content = content",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    command = "\n".join(
        [
            "function Read-Host {",
            "    param([string]$Prompt, [switch]$AsSecureString)",
            "    if ($AsSecureString) {",
            "        return ConvertTo-SecureString 'FieldTest@123456' -AsPlainText -Force",
            "    }",
            "    return 'site-admin'",
            "}",
            f"& '{(scripts_dir / 'install_offline_release.ps1').as_posix()}' -TargetRoot '{target_root.as_posix()}' -PythonExe '{sys.executable}'",
            "exit $LASTEXITCODE",
        ]
    )
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr

    installed_config = SystemConfig.load(str(target_root / "config" / "system.json"))
    credentials = json.loads((target_root / "secrets" / "bootstrap-credentials.json").read_text(encoding="utf-8"))

    assert installed_config.auth_username == "site-admin"
    assert verify_password("FieldTest@123456", installed_config.auth_password_hash)
    assert credentials["username"] == "site-admin"
    assert credentials["password"] == "FieldTest@123456"


def test_build_offline_release_bundle_discovers_ffmpeg_from_system_path_when_config_is_blank(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[1]
    _create_minimal_preinstalled_project(project_root, repo_root)

    model_path = project_root / "assets" / "models" / "model.pt"
    model_path.write_bytes(b"model")
    system_ffmpeg = tmp_path / "system-tools" / "ffmpeg.exe"
    system_ffmpeg.parent.mkdir(parents=True)
    system_ffmpeg.write_bytes(b"ffmpeg")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        ffmpeg_path="",
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    monkeypatch.setattr(shutil, "which", lambda name: str(system_ffmpeg) if name == "ffmpeg" else None)

    output_root = tmp_path / "release-output"
    result = build_offline_release_bundle(project_root=project_root, output_root=output_root)

    bundle_root = Path(result["bundle_root"])
    distribution_config = json.loads((bundle_root / "config" / "system.json").read_text(encoding="utf-8"))
    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))

    assert (bundle_root / "bin" / "ffmpeg.exe").exists()
    assert distribution_config["ffmpeg_path"] == "./bin/ffmpeg.exe"
    assert manifest["copied"]["ffmpeg"] is True


