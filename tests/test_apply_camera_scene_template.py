import json
from pathlib import Path

from fastapi.testclient import TestClient

import main
from backend.core.security import hash_password
from backend.models.config import SystemConfig
from backend.models.camera import CameraROI
import scripts.apply_camera_scene_template as apply_script
import scripts.restore_camera_scene_template_backup as restore_script
from scripts.apply_camera_scene_template import (
    apply_scene_template,
    authenticate_client,
    load_template_bundle,
    validate_template_bundle,
)
from scripts.restore_camera_scene_template_backup import (
    load_camera_backup,
    restore_camera_from_backup,
)


def _write_template_bundle(tmp_path: Path) -> dict[str, Path]:
    config_path = tmp_path / "camera-config.json"
    indicators_path = tmp_path / "indicators.json"
    meters_path = tmp_path / "meters.json"
    switches_path = tmp_path / "switches.json"
    water_leak_rois_path = tmp_path / "water-leak-rois.json"

    config_path.write_text(
        json.dumps(
            {
                "config": {
                    "scene_name": "A01进线柜",
                    "cabinet_name": "1号低压进线柜",
                    "primary_task": "cabinet-status",
                    "scene_notes": "试点模板导入测试",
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
                    "normal_min": 20,
                    "normal_max": 70,
                    "warning_min": 10,
                    "warning_max": 80,
                    "display_precision": 1,
                    "needle_hsv_lower": [100, 80, 80],
                    "needle_hsv_upper": [130, 255, 255],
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
    water_leak_rois_path.write_text(
        json.dumps(
            [
                {
                    "id": "water-floor",
                    "name": "Pump floor",
                    "x": 30,
                    "y": 380,
                    "width": 240,
                    "height": 80,
                    "enabled": True,
                    "diff_threshold": 20,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                }
            ]
        ),
        encoding="utf-8",
    )
    return {
        "config_path": config_path,
        "indicators_path": indicators_path,
        "meters_path": meters_path,
        "switches_path": switches_path,
    }


def _reset_main_state() -> None:
    main.db_service = None
    main.alarm_service = None
    main.annotation_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.alarm_delivery_service = None
    main.operations_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_apply_scene_template_updates_camera_payloads(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam", "ip": "192.0.2.10"})
    camera_id = created.json()["id"]

    bundle_paths = _write_template_bundle(tmp_path)
    bundle = load_template_bundle(**bundle_paths)
    backup_dir = tmp_path / "backups"

    summary = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=backup_dir)

    assert summary["camera_id"] == camera_id
    assert summary["template_version"]
    assert len(summary["template_hash"]) == 64
    assert summary["template_validation"]["ok"] is True
    assert summary["template_validation"]["issues"] == []
    assert summary["dry_run"] is False
    assert summary["applied"]["config"] is True
    assert summary["applied"]["indicators"] == 1
    assert summary["applied"]["meters"] == 1
    assert summary["applied"]["switches"] == 1
    assert summary["backup"]["created"] is True
    assert Path(summary["backup"]["path"]).exists()

    fetched = client.get(f"/api/cameras/{camera_id}")
    payload = fetched.json()
    assert payload["config"]["scene_name"] == "A01进线柜"
    assert payload["config"]["cabinet_name"] == "1号低压进线柜"
    assert payload["config"]["primary_task"] == "cabinet-status"
    assert payload["indicators"][0]["on_meaning"] == "设备运行中"
    assert payload["meters"][0]["unit"] == "A"
    assert payload["meters"][0]["display_precision"] == 1
    assert payload["meters"][0]["needle_hsv_lower"] == [100, 80, 80]
    assert payload["meters"][0]["needle_hsv_upper"] == [130, 255, 255]
    assert payload["switches"][0]["normal_state"] == "auto"
    assert payload["switches"][0]["label_hint"] == "自动/手动"

    backup_payload = json.loads(Path(summary["backup"]["path"]).read_text(encoding="utf-8"))
    assert backup_payload["camera"]["id"] == camera_id
    assert backup_payload["camera"]["config"]["scene_name"] == ""
    assert backup_payload["camera"]["indicators"] == []
    assert backup_payload["camera"]["meters"] == []
    assert backup_payload["camera"]["switches"] == []


def test_scene_template_applies_explicit_water_leak_rois_and_preserves_them_on_rollback(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-water", "ip": "192.0.2.20"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)
    client.post(
        f"/api/cameras/{camera_id}/water-leak-rois",
        json=[{
            "id": "original-water",
            "name": "Original floor",
            "x": 1,
            "y": 2,
            "width": 30,
            "height": 40,
            "diff_threshold": 17,
            "change_ratio_threshold": 0.2,
            "alarm_severity": "warning",
        }],
    ).raise_for_status()
    baseline_path = tmp_path / "original-water-baseline.png"
    baseline_path.write_bytes(b"baseline")
    camera = main.camera_service.get_camera(camera_id)
    camera.rois = [
        CameraROI(
            id="original-water",
            name="Original floor",
            type="water_leak",
            x=1,
            y=2,
            width=30,
            height=40,
            enabled=True,
            config={
                "diff_threshold": 17,
                "change_ratio_threshold": 0.2,
                "alarm_severity": "warning",
                "baseline_image_path": str(baseline_path),
                "baseline_captured_at": "2026-07-25T10:00:00",
                "baseline_audit": [{"action": "capture", "at": "2026-07-25T10:00:00"}],
            },
        )
    ]
    main.camera_service.update_camera(camera)
    bundle = load_template_bundle(**bundle_paths)

    first = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "first-backup")
    assert first["applied"]["water_leak_rois"] == 0
    assert first["applied"]["water_leak_rois_applied"] is False

    water_bundle = load_template_bundle(
        **bundle_paths,
        water_leak_rois_path=tmp_path / "water-leak-rois.json",
    )
    applied = apply_scene_template(client, camera_id, water_bundle, dry_run=False, backup_dir=tmp_path / "water-backup")
    assert applied["applied"]["water_leak_rois"] == 1
    assert applied["applied"]["water_leak_rois_applied"] is True

    payload = client.get(f"/api/cameras/{camera_id}").json()
    water_roi = next(item for item in payload["rois"] if item["type"] == "water_leak")
    assert water_roi["config"]["diff_threshold"] == 20
    assert water_roi["config"]["change_ratio_threshold"] == 0.25

    restored = restore_camera_from_backup(client, load_camera_backup(applied["backup"]["path"]), dry_run=False)
    assert restored["restored"]["water_leak_rois"] == 1
    restored_roi = next(item for item in client.get(f"/api/cameras/{camera_id}").json()["rois"] if item["type"] == "water_leak")
    assert restored_roi["id"] == "original-water"
    assert restored_roi["config"]["diff_threshold"] == 17
    assert restored_roi["config"]["baseline_image_path"] == str(baseline_path)
    assert restored_roi["config"]["baseline_captured_at"] == "2026-07-25T10:00:00"


def test_scene_template_without_water_file_does_not_clear_existing_water_leak_roi(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-water-preserve", "ip": "192.0.2.21"})
    camera_id = created.json()["id"]
    client.post(
        f"/api/cameras/{camera_id}/water-leak-rois",
        json=[{
            "id": "existing-water",
            "name": "Existing floor",
            "x": 1,
            "y": 2,
            "width": 30,
            "height": 40,
            "diff_threshold": 18,
            "change_ratio_threshold": 0.2,
            "alarm_severity": "warning",
        }],
    ).raise_for_status()

    bundle = load_template_bundle(**_write_template_bundle(tmp_path))
    summary = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "backups")

    assert summary["applied"]["water_leak_rois_applied"] is False
    payload = client.get(f"/api/cameras/{camera_id}").json()
    water_roi = next(item for item in payload["rois"] if item["type"] == "water_leak")
    assert water_roi["id"] == "existing-water"
    assert water_roi["config"]["diff_threshold"] == 18


def test_apply_scene_template_expands_digital_meter_template_and_preserves_sub_displays(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-digital", "ip": "192.0.2.19"})
    camera_id = created.json()["id"]

    bundle_paths = _write_template_bundle(tmp_path)
    meters_path = bundle_paths["meters_path"]
    meters_path.write_text(
        json.dumps(
            [
                {
                    "id": "meter-panel-temp",
                    "name": "温控数字窗",
                    "x": 10,
                    "y": 20,
                    "width": 180,
                    "height": 60,
                    "enabled": True,
                    "unit": "C",
                    "threshold_min": 0,
                    "threshold_max": 90,
                    "digital_meter_template_id": "red-char-window-3field-v1",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    bundle = load_template_bundle(**bundle_paths)
    expanded_meter = bundle["meters"][0]

    assert expanded_meter["digital_meter_template_id"] == "red-char-window-3field-v1"
    assert expanded_meter["meter_type"] == "digital"
    assert len(expanded_meter["sub_displays"]) == 3
    assert expanded_meter["sub_displays"][0]["name"] == "status"
    assert expanded_meter["sub_displays"][0]["field_text_only"] is True
    assert expanded_meter["sub_displays"][1]["name"] == "value"
    assert expanded_meter["sub_displays"][1]["is_primary"] is True
    assert expanded_meter["sub_displays"][2]["name"] == "unit"

    issues = validate_template_bundle(bundle)
    assert issues == []

    summary = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "backups")
    assert summary["applied"]["meters"] == 1

    payload = client.get(f"/api/cameras/{camera_id}").json()
    saved_meter = payload["meters"][0]
    assert saved_meter["digital_meter_template_id"] == "red-char-window-3field-v1"
    assert saved_meter["meter_type"] == "digital"
    assert len(saved_meter["sub_displays"]) == 3
    assert saved_meter["sub_displays"][1]["ocr_backend"] == "red_led_char_window_field_v1"
    assert saved_meter["sub_displays"][2]["field_text_only"] is True


def test_apply_scene_template_dry_run_does_not_mutate_camera(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam", "ip": "192.0.2.11"})
    camera_id = created.json()["id"]
    before = client.get(f"/api/cameras/{camera_id}").json()

    bundle_paths = _write_template_bundle(tmp_path)
    bundle = load_template_bundle(**bundle_paths)

    summary = apply_scene_template(client, camera_id, bundle, dry_run=True, backup_dir=tmp_path / "backups")
    after = client.get(f"/api/cameras/{camera_id}").json()

    assert summary["dry_run"] is True
    assert summary["applied"]["config"] is False
    assert summary["applied"]["indicators"] == 0
    assert summary["applied"]["meters"] == 0
    assert summary["applied"]["switches"] == 0
    assert summary["backup"]["created"] is False
    assert summary["backup"]["reason"] == "dry_run"
    assert after["config"]["scene_name"] == before["config"]["scene_name"]
    assert after["indicators"] == before["indicators"]
    assert after["meters"] == before["meters"]
    assert after["switches"] == before["switches"]


def test_apply_scene_template_can_skip_backup(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-skip", "ip": "192.0.2.14"})
    camera_id = created.json()["id"]

    bundle_paths = _write_template_bundle(tmp_path)
    bundle = load_template_bundle(**bundle_paths)
    backup_dir = tmp_path / "backups"

    summary = apply_scene_template(
        client,
        camera_id,
        bundle,
        dry_run=False,
        backup_dir=backup_dir,
        skip_backup=True,
    )

    assert summary["backup"]["created"] is False
    assert summary["backup"]["reason"] == "skip_backup"
    assert list(backup_dir.glob("*before-scene-template-*.json")) == []


def test_authenticate_client_allows_template_apply_on_protected_api(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="apply-template-secret",
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app) as client:
        authenticate_client(client, username="admin", password="Monitor@123456")
        created = client.post("/api/cameras", json={"name": "cam-auth", "ip": "192.0.2.12"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        bundle_paths = _write_template_bundle(tmp_path)
        bundle = load_template_bundle(**bundle_paths)
        summary = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "auth-backups")

        assert summary["camera_id"] == camera_id
        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        assert fetched.json()["config"]["scene_name"] == "A01进线柜"

    _reset_main_state()


def test_main_outputs_dry_run_summary(client, tmp_path, monkeypatch, capsys):
    created = client.post("/api/cameras", json={"name": "cam-cli", "ip": "192.0.2.13"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)

    class _ClientContext:
        def __enter__(self):
            return client

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(apply_script, "build_client", lambda base_url, timeout_seconds=20.0: _ClientContext())

    exit_code = apply_script.main(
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
            "--dry-run",
        ]
    )

    captured = capsys.readouterr()
    body = json.loads(captured.out)

    assert exit_code == 0
    assert body["camera_id"] == camera_id
    assert body["dry_run"] is True
    assert body["applied"]["config"] is False
    assert body["backup"]["created"] is False
    assert body["backup"]["reason"] == "dry_run"


def test_validate_only_outputs_summary_without_http_client(tmp_path, monkeypatch, capsys):
    bundle_paths = _write_template_bundle(tmp_path)

    def fail_build_client(*args, **kwargs):
        raise AssertionError("validate-only must not open an HTTP client")

    monkeypatch.setattr(apply_script, "build_client", fail_build_client)

    exit_code = apply_script.main(
        [
            "--base-url",
            "http://testserver",
            "--camera-id",
            "cam-validate",
            "--config-path",
            str(bundle_paths["config_path"]),
            "--indicators-path",
            str(bundle_paths["indicators_path"]),
            "--meters-path",
            str(bundle_paths["meters_path"]),
            "--switches-path",
            str(bundle_paths["switches_path"]),
            "--validate-only",
        ]
    )

    captured = capsys.readouterr()
    body = json.loads(captured.out)

    assert exit_code == 0
    assert body["ok"] is True
    assert body["validate_only"] is True
    assert body["template_version"]
    assert len(body["template_hash"]) == 64
    assert body["template_validation"]["ok"] is True
    assert body["counts"] == {"indicators": 1, "meters": 1, "switches": 1, "water_leak_rois": 0}
    assert body["issues"] == []


def test_template_metadata_is_stable_for_same_bundle(tmp_path):
    bundle_paths = _write_template_bundle(tmp_path)
    first_bundle = load_template_bundle(**bundle_paths)
    second_bundle = load_template_bundle(**bundle_paths)

    first_summary = apply_script.build_validation_summary(first_bundle)
    second_summary = apply_script.build_validation_summary(second_bundle)

    assert first_summary["template_version"] == second_summary["template_version"]
    assert first_summary["template_hash"] == second_summary["template_hash"]
    assert first_summary["template_validation"]["counts"] == {
        "indicators": 1,
        "meters": 1,
        "switches": 1,
        "water_leak_rois": 0,
    }


def test_validate_template_bundle_rejects_meter_without_hsv_fields(tmp_path):
    bundle_paths = _write_template_bundle(tmp_path)
    meters = json.loads(bundle_paths["meters_path"].read_text(encoding="utf-8"))
    meters[0].pop("needle_hsv_lower")
    bundle_paths["meters_path"].write_text(json.dumps(meters), encoding="utf-8")

    bundle = load_template_bundle(**bundle_paths)

    issues = validate_template_bundle(bundle)

    assert any("needle_hsv_lower" in issue["message"] for issue in issues)


def test_validate_template_bundle_rejects_invalid_roi_dimensions_hsv_and_switch_states(tmp_path):
    bundle_paths = _write_template_bundle(tmp_path)
    indicators = json.loads(bundle_paths["indicators_path"].read_text(encoding="utf-8"))
    indicators[0]["width"] = 0
    indicators[0]["hsv_lower"] = [180, 60, 60]
    bundle_paths["indicators_path"].write_text(json.dumps(indicators), encoding="utf-8")

    meters = json.loads(bundle_paths["meters_path"].read_text(encoding="utf-8"))
    meters[0]["needle_hsv_upper"] = [130, 256, 255]
    bundle_paths["meters_path"].write_text(json.dumps(meters), encoding="utf-8")

    switches = json.loads(bundle_paths["switches_path"].read_text(encoding="utf-8"))
    switches[0]["states"] = [
        {"code": "auto", "label": "自动", "angle": 90},
        {"code": "auto", "label": "重复自动", "angle": 361},
    ]
    bundle_paths["switches_path"].write_text(json.dumps(switches), encoding="utf-8")

    bundle = load_template_bundle(**bundle_paths)

    issues = validate_template_bundle(bundle)
    messages = "\n".join(issue["message"] for issue in issues)

    assert "ROI width/height must be greater than 0" in messages
    assert "HSV H must be between 0 and 179" in messages
    assert "HSV S/V must be between 0 and 255" in messages
    assert "switch states code must be unique" in messages
    assert "switch state angle must be between -360 and 360" in messages
    assert all("message_zh" in issue and "message_en" in issue for issue in issues)


def test_apply_scene_template_rejects_invalid_template_before_http_mutation(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-invalid", "ip": "192.0.2.18"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)
    indicators = json.loads(bundle_paths["indicators_path"].read_text(encoding="utf-8"))
    indicators[0]["height"] = -1
    bundle_paths["indicators_path"].write_text(json.dumps(indicators), encoding="utf-8")
    bundle = load_template_bundle(**bundle_paths)

    try:
        apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "backups")
    except ValueError as exc:
        message = str(exc)
    else:
        raise AssertionError("invalid templates must be rejected before API mutation")

    assert "模板校验失败" in message
    assert "ROI width/height must be greater than 0" in message
    assert not list((tmp_path / "backups").glob("*.json"))


def test_restore_camera_from_backup_reverts_camera_payloads(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-restore", "ip": "192.0.2.15"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)
    bundle = load_template_bundle(**bundle_paths)

    applied = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "restore-backups")
    backup_path = Path(applied["backup"]["path"])

    restored = restore_camera_from_backup(client, load_camera_backup(backup_path), dry_run=False)

    assert restored["camera_id"] == camera_id
    assert restored["dry_run"] is False
    assert restored["restored"]["config"] is True
    assert restored["restored"]["indicators"] == 0
    assert restored["restored"]["meters"] == 0
    assert restored["restored"]["switches"] == 0

    payload = client.get(f"/api/cameras/{camera_id}").json()
    assert payload["config"]["scene_name"] == ""
    assert payload["config"]["cabinet_name"] == ""
    assert payload["indicators"] == []
    assert payload["meters"] == []
    assert payload["switches"] == []


def test_restore_camera_from_backup_dry_run_does_not_mutate_camera(client, tmp_path):
    created = client.post("/api/cameras", json={"name": "cam-restore-dry", "ip": "192.0.2.16"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)
    bundle = load_template_bundle(**bundle_paths)

    applied = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "restore-backups")
    before = client.get(f"/api/cameras/{camera_id}").json()

    restored = restore_camera_from_backup(client, load_camera_backup(applied["backup"]["path"]), dry_run=True)
    after = client.get(f"/api/cameras/{camera_id}").json()

    assert restored["dry_run"] is True
    assert restored["restored"]["config"] is False
    assert restored["restored"]["indicators"] == 0
    assert restored["restored"]["meters"] == 0
    assert restored["restored"]["switches"] == 0
    assert before["config"] == after["config"]
    assert before["indicators"] == after["indicators"]
    assert before["meters"] == after["meters"]
    assert before["switches"] == after["switches"]


def test_restore_main_outputs_dry_run_summary(client, tmp_path, monkeypatch, capsys):
    created = client.post("/api/cameras", json={"name": "cam-restore-cli", "ip": "192.0.2.17"})
    camera_id = created.json()["id"]
    bundle_paths = _write_template_bundle(tmp_path)
    bundle = load_template_bundle(**bundle_paths)
    applied = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=tmp_path / "restore-backups")

    class _ClientContext:
        def __enter__(self):
            return client

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(restore_script, "build_client", lambda base_url, timeout_seconds=20.0: _ClientContext())

    exit_code = restore_script.main(
        [
            "--base-url",
            "http://testserver",
            "--backup-path",
            applied["backup"]["path"],
            "--dry-run",
        ]
    )

    captured = capsys.readouterr()
    body = json.loads(captured.out)

    assert exit_code == 0
    assert body["camera_id"] == camera_id
    assert body["dry_run"] is True
    assert body["restored"]["config"] is False
    assert body["backup_path"] == str(Path(applied["backup"]["path"]).resolve())
