import json
from pathlib import Path

import scripts.drill_camera_scene_template_roundtrip as drill_script
from scripts.apply_camera_scene_template import load_template_bundle
from scripts.drill_camera_scene_template_roundtrip import (
    render_markdown_report,
    run_roundtrip_drill,
    write_report,
)


def _write_template_bundle(tmp_path: Path) -> dict[str, Path]:
    config_path = tmp_path / "camera-config.json"
    indicators_path = tmp_path / "indicators.json"
    meters_path = tmp_path / "meters.json"
    switches_path = tmp_path / "switches.json"

    config_path.write_text(
        json.dumps(
            {
                "config": {
                    "scene_name": "A01进线柜",
                    "cabinet_name": "1号低压进线柜",
                    "primary_task": "cabinet-status",
                    "scene_notes": "闭环演练测试",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    indicators_path.write_text(
        json.dumps(
            [
                {
                    "id": "indicator-run",
                    "name": "运行绿灯",
                    "x": 100,
                    "y": 100,
                    "width": 24,
                    "height": 24,
                    "enabled": True,
                    "hsv_lower": [35, 60, 60],
                    "hsv_upper": [95, 255, 255],
                    "brightness_min": 110,
                    "blink_enabled": False,
                    "blink_min_hz": 0,
                    "blink_max_hz": 0,
                    "threshold_min": 1,
                    "threshold_max": 1,
                    "on_meaning": "设备运行中",
                    "off_meaning": "设备停止或失电",
                    "blink_meaning": "",
                    "normal_state": "on",
                    "alarm_severity": "warning",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    meters_path.write_text(
        json.dumps(
            [
                {
                    "id": "meter-line-current",
                    "name": "A相电流表",
                    "x": 220,
                    "y": 220,
                    "width": 160,
                    "height": 160,
                    "enabled": True,
                    "meter_type": "analog",
                    "scale_min": 0,
                    "scale_max": 100,
                    "threshold_min": 0,
                    "threshold_max": 80,
                    "unit": "A",
                    "center_x": 300,
                    "center_y": 300,
                    "angle_min": -120,
                    "angle_max": 120,
                    "needle_hsv_lower": [],
                    "needle_hsv_upper": [],
                    "normal_min": 20,
                    "normal_max": 70,
                    "warning_min": 10,
                    "warning_max": 80,
                    "display_precision": 1,
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    switches_path.write_text(
        json.dumps(
            [
                {
                    "id": "switch-mode",
                    "name": "自动/手动转换开关",
                    "x": 420,
                    "y": 220,
                    "width": 120,
                    "height": 120,
                    "enabled": True,
                    "switch_type": "selector",
                    "detect_mode": "angle",
                    "center_x": 480,
                    "center_y": 280,
                    "angle_min": -150,
                    "angle_max": 150,
                    "states": [
                        {"code": "auto", "label": "自动", "angle": 90},
                        {"code": "manual", "label": "手动", "angle": -90},
                    ],
                    "normal_state": "auto",
                    "alarm_severity": "warning",
                    "label_hint": "自动/手动",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return {
        "config_path": config_path,
        "indicators_path": indicators_path,
        "meters_path": meters_path,
        "switches_path": switches_path,
    }


def test_run_roundtrip_drill_restores_original_camera_state(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-drill", "ip": "192.0.2.21"})
    camera_id = created.json()["id"]
    bundle = load_template_bundle(**_write_template_bundle(tmp_path))

    report = run_roundtrip_drill(
        client=client,
        base_url="http://testserver",
        camera_id=camera_id,
        bundle=bundle,
        backup_dir=tmp_path / "drill-backups",
    )

    assert report["overall_status"] == "pass"
    assert report["summary"]["fail"] == 0
    step_status = {item["id"]: item["status"] for item in report["steps"]}
    assert step_status["apply.dry_run"] == "pass"
    assert step_status["apply.commit"] == "pass"
    assert step_status["restore.dry_run"] == "pass"
    assert step_status["restore.commit"] == "pass"
    assert step_status["restore.verify"] == "pass"

    payload = client.get(f"/api/cameras/{camera_id}").json()
    assert payload["config"]["scene_name"] == ""
    assert payload["config"]["cabinet_name"] == ""
    assert payload["indicators"] == []
    assert payload["meters"] == []
    assert payload["switches"] == []


def test_write_roundtrip_report_persists_json_and_markdown(tmp_path):
    report = {
        "base_url": "http://127.0.0.1:8000",
        "camera_id": "cam-1",
        "overall_status": "pass",
        "summary": {"pass": 5, "fail": 0},
        "steps": [
            {"id": "apply.dry_run", "status": "pass", "summary": "Dry run apply ok", "detail": ""}
        ],
        "artifacts": {"backup_path": "C:/tmp/backup.json"},
    }

    output = write_report(report, tmp_path)
    markdown = Path(output["markdown_path"]).read_text(encoding="utf-8")
    persisted = json.loads(Path(output["json_path"]).read_text(encoding="utf-8"))

    assert Path(output["json_path"]).exists()
    assert Path(output["markdown_path"]).exists()
    assert "apply.dry_run" in markdown
    assert "backup.json" in markdown
    assert persisted["overall_status"] == "pass"


def test_render_markdown_report_includes_roundtrip_sections():
    report = {
        "base_url": "http://127.0.0.1:8000",
        "camera_id": "cam-1",
        "camera_name": "CAM-A01-进线柜正面",
        "overall_status": "pass",
        "summary": {"pass": 5, "fail": 0},
        "steps": [
            {"id": "apply.dry_run", "status": "pass", "summary": "Dry run apply ok", "detail": ""},
            {"id": "restore.verify", "status": "pass", "summary": "Restore matches backup", "detail": ""},
        ],
        "artifacts": {"backup_path": "C:/tmp/backup.json"},
    }

    markdown = render_markdown_report(report)

    assert "# Camera Scene Roundtrip Drill Report" in markdown
    assert "apply.dry_run" in markdown
    assert "restore.verify" in markdown
    assert "backup.json" in markdown


def test_main_outputs_report_paths(client, tmp_path, monkeypatch, capsys):
    created = client.post("/api/cameras", json={"name": "cam-drill-cli", "ip": "192.0.2.22"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)

    class _ClientContext:
        def __enter__(self):
            return client

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(drill_script, "build_client", lambda base_url, timeout_seconds=20.0: _ClientContext())

    exit_code = drill_script.main(
        [
            "--base-url",
            "http://testserver",
            "--camera-id",
            camera_id,
            "--config-path",
            str(bundle_paths["config_path"]),
            "--indicators-path",
            str(bundle_paths["indicators_path"]),
            "--meters-path",
            str(bundle_paths["meters_path"]),
            "--switches-path",
            str(bundle_paths["switches_path"]),
            "--backup-dir",
            str(tmp_path / "drill-backups"),
            "--output-dir",
            str(tmp_path / "drill-output"),
        ]
    )

    captured = capsys.readouterr()
    body = json.loads(captured.out)

    assert exit_code == 0
    assert body["overall_status"] == "pass"
    assert Path(body["json_path"]).exists()
    assert Path(body["markdown_path"]).exists()
