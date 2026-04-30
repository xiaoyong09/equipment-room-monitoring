import json
import subprocess
import sys
from pathlib import Path

from backend.models.config import SystemConfig


def test_build_preinstalled_release_script_creates_archive_with_skip_dependency_install(tmp_path):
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
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "docs" / "pilot-camera-acceptance-runbook.md").write_text("# runbook", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-camera-config-patch.json").write_text('{"config": {}}', encoding="utf-8")
    (project_root / "docs" / "pilot-a01-indicators.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-meters-blue-pointer.example.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "pilot-a01-switches.json").write_text("[]", encoding="utf-8")
    (project_root / "docs" / "现场安装测试说明书.md").write_text("# manual", encoding="utf-8")
    (project_root / "docs" / "现场安装测试说明书.docx").write_bytes(b"docx")
    (project_root / "samples" / "field-roi" / "manifest.json").write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")
    (project_root / "samples" / "field-roi" / "README.md").write_text("# samples", encoding="utf-8")
    (project_root / "samples" / "field-roi" / "images" / "sample.png").write_bytes(b"png")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text(
        (repo_root / "scripts" / "start_backend.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    for script_name in (
        "site_acceptance.py",
        "run_site_acceptance.ps1",
        "apply_camera_scene_template.py",
        "browser_smoke_camera_scene_template.py",
        "run_pilot_scene_delivery.py",
        "replay_roi_samples.py",
        "restore_camera_scene_template_backup.py",
        "drill_camera_scene_template_roundtrip.py",
    ):
        (project_root / "scripts" / script_name).write_text(
            (repo_root / "scripts" / script_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path=str((project_root / "assets" / "models" / "model.pt").resolve()),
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
            "--skip-dependency-install",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0
    body = json.loads(result.stdout)
    bundle_root = Path(body["bundle_root"])
    archive_path = Path(body["archive_path"])
    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))

    assert bundle_root.exists()
    assert archive_path.exists()
    assert (bundle_root / "runtime" / "docs" / "现场安装测试说明书.docx").exists()
    assert manifest["layout"] == "preinstalled-runtime"
    assert body["ready"] is True
