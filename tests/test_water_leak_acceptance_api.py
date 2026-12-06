import json
from datetime import datetime, timedelta
from pathlib import Path

import main


def _sample_water_leak_acceptance_report():
    return {
        "report_type": "water_leak_acceptance",
        "checked_at": "2026-04-29T12:00:00",
        "overall_status": "manual_pending",
        "metadata": {
            "report_name": "水泵房A 水浸验收报告",
            "room_name": "水泵房A",
            "operator": "张三",
            "reviewer": "李四",
            "notes": "现场完成一轮干态基线和湿态触发验证。",
        },
        "summary": {
            "selected_camera_count": 1,
            "total_roi_count": 1,
            "captured_roi_count": 1,
            "pending_roi_count": 0,
            "file_missing_count": 0,
            "disabled_roi_count": 0,
            "no_roi_camera_count": 0,
        },
        "commissioning_summary": {
            "requested": 1,
            "processed": 1,
            "failed": 0,
            "items": [
                {
                    "camera_id": "cam-1",
                    "camera_name": "水泵房摄像机1",
                    "room": "水泵房A",
                    "location": "排水沟东侧",
                    "status": "success",
                    "water_leak_roi_count": 1,
                    "ready_roi_count": 1,
                    "pending_roi_count": 0,
                    "rois": [
                        {
                            "roi_id": "roi-1",
                            "roi_name": "排水沟 ROI",
                            "enabled": True,
                            "diff_threshold": 18,
                            "change_ratio_threshold": 0.25,
                            "alarm_severity": "critical",
                            "baseline_image_path": "C:/tmp/roi-1.png",
                            "baseline_captured_at": "2026-04-29T11:45:00",
                            "baseline_status": "captured",
                            "last_audit": {
                                "action": "capture",
                                "at": "2026-04-29T11:45:00",
                                "operator": "field-user",
                                "status": "success",
                            },
                        }
                    ],
                }
            ],
        },
        "checklist": [
            {"id": "dry_baseline", "label": "干态基线已采集", "status": "pass", "note": ""},
            {"id": "wet_alarm", "label": "湿态样本报警已核验", "status": "pass", "note": ""},
            {"id": "dry_recovery", "label": "干态恢复已核验", "status": "pending", "note": "待下午复测"},
        ],
        "rows": [
            {
                "camera_id": "cam-1",
                "camera_name": "水泵房摄像机1",
                "room": "水泵房A",
                "location": "排水沟东侧",
                "roi_id": "roi-1",
                "roi_name": "排水沟 ROI",
                "baseline_status": "captured",
                "baseline_status_text": "已采集",
                "baseline_captured_at": "2026-04-29T11:45:00",
                "diff_threshold": 18,
                "change_ratio_threshold": 0.25,
                "last_audit_action": "capture",
                "last_audit_operator": "field-user",
                "last_audit_at": "2026-04-29T11:45:00",
            }
        ],
    }


def test_save_water_leak_acceptance_report_persists_artifacts_and_history(client, test_config):
    response = client.post(
        "/api/cameras/bulk/water-leak-acceptance-reports",
        json={"report": _sample_water_leak_acceptance_report()},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["report_id"]
    assert body["report_name"] == "水泵房A 水浸验收报告"
    assert body["overall_status"] == "manual_pending"
    assert body["artifacts"]["json"]["available"] is True
    assert body["artifacts"]["markdown"]["available"] is True
    assert body["artifacts"]["docx"]["available"] is True
    assert body["artifacts"]["pdf"]["available"] is True

    report_dir = Path(body["report_dir"])
    assert report_dir.exists()
    assert (report_dir / "report.json").exists()
    assert (report_dir / "report.md").exists()
    assert (report_dir / "report.docx").exists()
    assert (report_dir / "report.pdf").exists()

    persisted = json.loads((report_dir / "report.json").read_text(encoding="utf-8"))
    assert persisted["metadata"]["room_name"] == "水泵房A"
    assert persisted["checklist"][2]["note"] == "待下午复测"

    history_index = Path(test_config.log_path) / "water-leak-acceptance" / "index.json"
    assert history_index.exists()


def test_water_leak_acceptance_report_history_supports_list_detail_and_download(client):
    created = client.post(
        "/api/cameras/bulk/water-leak-acceptance-reports",
        json={"report": _sample_water_leak_acceptance_report()},
    )
    assert created.status_code == 200
    report_id = created.json()["report_id"]

    listed = client.get("/api/cameras/bulk/water-leak-acceptance-reports")
    assert listed.status_code == 200
    list_body = listed.json()
    assert list_body["total"] == 1
    assert list_body["items"][0]["report_id"] == report_id

    detail = client.get(f"/api/cameras/bulk/water-leak-acceptance-reports/{report_id}")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["report"]["metadata"]["operator"] == "张三"
    assert detail_body["report"]["summary"]["captured_roi_count"] == 1

    markdown_download = client.get(
        f"/api/cameras/bulk/water-leak-acceptance-reports/{report_id}/download/markdown"
    )
    assert markdown_download.status_code == 200
    assert "text/markdown" in markdown_download.headers["content-type"]
    assert "积水验收报告" in markdown_download.text
    assert "总体状态" in markdown_download.text
    assert "已采集" in markdown_download.text

    pdf_download = client.get(
        f"/api/cameras/bulk/water-leak-acceptance-reports/{report_id}/download/pdf"
    )
    assert pdf_download.status_code == 200
    assert pdf_download.content.startswith(b"%PDF")


def test_water_leak_acceptance_report_delete_and_cleanup_controls_history(client):
    report_a = _sample_water_leak_acceptance_report()
    report_a["metadata"]["report_name"] = "Pump Room A"
    report_a["metadata"]["room_name"] = "pump-room-a"
    report_b = _sample_water_leak_acceptance_report()
    report_b["metadata"]["report_name"] = "Pump Room B"
    report_b["metadata"]["room_name"] = "pump-room-b"
    report_c = _sample_water_leak_acceptance_report()
    report_c["metadata"]["report_name"] = "Pump Room C"
    report_c["metadata"]["room_name"] = "pump-room-c"

    created_a = client.post("/api/cameras/bulk/water-leak-acceptance-reports", json={"report": report_a})
    created_b = client.post("/api/cameras/bulk/water-leak-acceptance-reports", json={"report": report_b})
    created_c = client.post("/api/cameras/bulk/water-leak-acceptance-reports", json={"report": report_c})
    assert created_a.status_code == 200
    assert created_b.status_code == 200
    assert created_c.status_code == 200

    deleted_dir = Path(created_a.json()["report_dir"])
    deleted = client.delete(
        f"/api/cameras/bulk/water-leak-acceptance-reports/{created_a.json()['report_id']}"
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert deleted_dir.exists() is False

    cleanup = client.post(
        "/api/cameras/bulk/water-leak-acceptance-reports/cleanup",
        json={"retention_count": 1},
    )
    assert cleanup.status_code == 200
    cleanup_body = cleanup.json()
    assert cleanup_body["deleted"] >= 1
    assert cleanup_body["remaining"] == 1

    listed = client.get("/api/cameras/bulk/water-leak-acceptance-reports")
    assert listed.status_code == 200
    list_body = listed.json()
    assert list_body["total"] == 1
    assert list_body["items"][0]["report_name"] == "Pump Room C"


def test_water_leak_acceptance_report_history_marks_report_refresh_needed_after_room_change(client):
    created_camera = client.post(
        "/api/cameras",
        json={
            "name": "pump-history-cam",
            "ip": "192.0.2.61",
            "room": "pump-room-history",
            "config": {"detect_types": ["water_leak"]},
        },
    )
    assert created_camera.status_code == 200
    camera_id = created_camera.json()["id"]

    baseline_path = Path(main.config.log_path) / "history-baseline.png"
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_bytes(b"baseline")
    baseline_captured_at = (datetime.now() - timedelta(minutes=10)).isoformat()

    camera = main.camera_service.get_camera(camera_id)
    camera.rois = [
        main.CameraROI(
            id="water-history",
            name="Drain History",
            type="water_leak",
            x=4,
            y=5,
            width=30,
            height=40,
            enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.2,
                    "alarm_severity": "critical",
                    "baseline_image_path": str(baseline_path),
                    "baseline_captured_at": baseline_captured_at,
                },
            )
        ]
    main.camera_service.update_camera(camera)

    report = _sample_water_leak_acceptance_report()
    report["overall_status"] = "pass"
    report["metadata"]["report_name"] = "pump-room-history-pass"
    report["metadata"]["room_name"] = "pump-room-history"
    report["summary"]["pending_roi_count"] = 0
    report["checklist"] = [
        {"id": "dry_baseline", "label": "Dry baseline captured", "status": "pass", "note": ""},
        {"id": "wet_alarm", "label": "Wet sample alarm verified", "status": "pass", "note": ""},
        {"id": "dry_recovery", "label": "Dry recovery verified", "status": "pass", "note": ""},
    ]

    created_report = client.post("/api/cameras/bulk/water-leak-acceptance-reports", json={"report": report})
    assert created_report.status_code == 200

    initial_history = client.get("/api/cameras/bulk/water-leak-acceptance-reports")
    assert initial_history.status_code == 200
    initial_item = next(
        item for item in initial_history.json()["items"]
        if item["report_id"] == created_report.json()["report_id"]
    )
    assert initial_item["report_freshness"] == "fresh"
    assert initial_item["report_needs_refresh"] is False

    updated_camera = main.camera_service.get_camera(camera_id)
    updated_camera.rois = [
        main.CameraROI(
            id="water-history",
            name="Drain History",
            type="water_leak",
            x=4,
            y=5,
            width=30,
            height=40,
            enabled=True,
            config={
                "diff_threshold": 22,
                "change_ratio_threshold": 0.2,
                "alarm_severity": "critical",
                "baseline_image_path": str(baseline_path),
                "baseline_captured_at": baseline_captured_at,
            },
        )
    ]
    main.camera_service.update_camera(updated_camera)

    refreshed_history = client.get("/api/cameras/bulk/water-leak-acceptance-reports")
    assert refreshed_history.status_code == 200
    refreshed_item = next(
        item for item in refreshed_history.json()["items"]
        if item["report_id"] == created_report.json()["report_id"]
    )
    assert refreshed_item["report_freshness"] == "stale"
    assert refreshed_item["report_needs_refresh"] is True
    assert refreshed_item["latest_room_activity_at"]


def test_operations_overview_includes_room_level_water_acceptance_summary(client):
    camera_a = client.post(
        "/api/cameras",
        json={
            "name": "pump-a-cam",
            "ip": "192.0.2.31",
            "room": "pump-room-a",
            "config": {"detect_types": ["water_leak"]},
        },
    )
    camera_b = client.post(
        "/api/cameras",
        json={
            "name": "pump-b-cam",
            "ip": "192.0.2.32",
            "room": "pump-room-b",
            "config": {"detect_types": ["water_leak"]},
        },
    )
    assert camera_a.status_code == 200
    assert camera_b.status_code == 200

    camera_a_id = camera_a.json()["id"]
    camera_b_id = camera_b.json()["id"]

    pending_camera = main.camera_service.get_camera(camera_a_id)
    pending_camera.rois = [
        main.CameraROI(
            id="water-a",
            name="Drain A",
            type="water_leak",
            x=1,
            y=2,
            width=30,
            height=40,
            enabled=True,
            config={"diff_threshold": 20, "change_ratio_threshold": 0.12, "alarm_severity": "warning"},
        )
    ]
    main.camera_service.update_camera(pending_camera)

    ready_baseline = Path(main.config.log_path) / "baseline-b.png"
    ready_baseline.parent.mkdir(parents=True, exist_ok=True)
    ready_baseline.write_bytes(b"baseline")

    ready_camera = main.camera_service.get_camera(camera_b_id)
    ready_camera.rois = [
        main.CameraROI(
            id="water-b",
            name="Drain B",
            type="water_leak",
            x=2,
            y=3,
            width=30,
            height=40,
            enabled=True,
            config={
                "diff_threshold": 18,
                "change_ratio_threshold": 0.2,
                "alarm_severity": "critical",
                "baseline_image_path": str(ready_baseline),
                "baseline_captured_at": "2026-04-29T10:00:00",
            },
        )
    ]
    main.camera_service.update_camera(ready_camera)

    pass_report = _sample_water_leak_acceptance_report()
    pass_report["overall_status"] = "pass"
    pass_report["metadata"]["report_name"] = "pump-room-b-pass"
    pass_report["metadata"]["room_name"] = "pump-room-b"
    pass_report["summary"]["pending_roi_count"] = 0
    pass_report["checklist"] = [
        {"id": "dry_baseline", "label": "Dry baseline captured", "status": "pass", "note": ""},
        {"id": "wet_alarm", "label": "Wet sample alarm verified", "status": "pass", "note": ""},
        {"id": "dry_recovery", "label": "Dry recovery verified", "status": "pass", "note": ""},
    ]
    saved_report = client.post("/api/cameras/bulk/water-leak-acceptance-reports", json={"report": pass_report})
    assert saved_report.status_code == 200

    response = client.get("/api/operations/overview")
    assert response.status_code == 200
    body = response.json()

    assert "water_acceptance" in body
    summary = body["water_acceptance"]["summary"]
    assert summary["room_count"] == 2
    assert summary["baseline_pending_count"] == 1
    assert summary["report_missing_count"] == 1
    assert summary["pass_count"] == 1

    rooms = {item["room_name"]: item for item in body["water_acceptance"]["rooms"]}
    assert rooms["pump-room-a"]["acceptance_state"] == "baseline_pending"
    assert rooms["pump-room-a"]["report_status"] == "report_missing"
    assert rooms["pump-room-b"]["acceptance_state"] == "pass"
    assert rooms["pump-room-b"]["report_status"] == "pass"
