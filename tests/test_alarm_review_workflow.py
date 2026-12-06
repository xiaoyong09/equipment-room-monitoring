from datetime import datetime, timedelta

import main
from backend.models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType, create_system_alarm
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService
from tests.conftest import wait_for


def _seed_alarm(db: DatabaseService, alarm_id: str = "alarm-1") -> Alarm:
    alarm = Alarm(
        id=alarm_id,
        alarm_type=AlarmType.OTHER,
        level=AlarmLevel.WARNING,
        title="review alarm",
        source_type="system",
        source_id="system",
        source_name="system",
        occurred_at=datetime.now() - timedelta(hours=1),
    )
    db.save_alarm(alarm)
    return alarm


def test_mark_false_positive_records_review_metadata_and_stats(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    assert service.mark_false_positive(
        "alarm-1",
        reviewer="qa-user",
        reason="glare",
        note="camera glare matched ROI",
    ) is True

    stored = db.get_alarm("alarm-1")
    workflow = stored.data.get("workflow", {})
    review = workflow.get("review", {})

    assert stored.status == AlarmStatus.RESOLVED
    assert stored.handle_note == "camera glare matched ROI"
    assert review["classification"] == "false_positive"
    assert review["reviewer"] == "qa-user"
    assert review["reason"] == "glare"

    stats = service.get_stats(days=1)
    assert stats["review"]["reviewed_total"] == 1
    assert stats["review"]["false_positive_total"] == 1


def test_add_alarm_evidence_records_workflow_and_stats(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    evidence = service.add_evidence(
        "alarm-1",
        evidence_type="photo",
        label="现场抓拍",
        uri="/api/alarms/alarm-1/image",
        note="柜门开启时的抓拍",
        captured_by="shift-b",
        metadata={"camera_id": "cam-1"},
    )

    stored = db.get_alarm("alarm-1")
    workflow = stored.data.get("workflow", {})

    assert evidence is not None
    assert workflow["evidence_count"] == 1
    assert workflow["evidence"][0]["type"] == "photo"
    assert workflow["evidence"][0]["captured_by"] == "shift-b"
    assert stored.data["workflow"]["last_evidence_at"]

    stats = service.get_stats(days=1)
    assert stats["evidence"]["evidence_total"] == 1
    assert stats["evidence"]["alarms_with_evidence"] == 1
    assert stats["evidence"]["review_evidence_coverage_rate"] == 0.0
    assert stats["evidence"]["by_type"]["photo"] == 1


def test_alarm_evidence_stats_reports_review_coverage(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db, "alarm-with-evidence")
    _seed_alarm(db, "alarm-without-evidence")
    assert service.mark_false_positive("alarm-with-evidence", reviewer="qa-user", reason="glare")
    assert service.mark_false_positive("alarm-without-evidence", reviewer="qa-user", reason="glare")
    assert service.add_evidence(
        "alarm-with-evidence",
        evidence_type="photo",
        label="review evidence",
        uri="/api/alarms/alarm-with-evidence/image",
    )

    stats = service.get_evidence_stats(days=1)
    assert stats["reviewed_total"] == 2
    assert stats["reviewed_with_evidence"] == 1
    assert stats["review_evidence_coverage_rate"] == 0.5


def test_alarm_review_queue_lists_only_unreviewed_and_reports_gap(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db, "old-warning")
    _seed_alarm(db, "reviewed")
    critical = Alarm(
        id="critical-unreviewed",
        alarm_type=AlarmType.OTHER,
        level=AlarmLevel.CRITICAL,
        title="critical review alarm",
        source_type="system",
        source_id="system",
        source_name="system",
        occurred_at=datetime.now() - timedelta(hours=2),
    )
    db.save_alarm(critical)
    assert service.review_alarm("reviewed", reviewer="qa-user", classification="true_positive") is True

    queue = service.get_review_queue(days=1, limit=10)

    assert queue["total"] == 3
    assert queue["reviewed_total"] == 1
    assert queue["pending_total"] == 2
    assert queue["required_to_reach_95pct"] == 2
    assert [item["id"] for item in queue["items"]] == ["critical-unreviewed", "old-warning"]
    assert all(item["review_required"] is True for item in queue["items"])

    assert service.review_alarm("critical-unreviewed", reviewer="qa-user", classification="inconclusive") is True
    updated = service.get_review_queue(days=1, limit=10)
    assert [item["id"] for item in updated["items"]] == ["old-warning"]


def test_alarm_review_queue_endpoint_is_read_only(client):
    alarm = Alarm(
        id="api-review-queue-alarm",
        alarm_type=AlarmType.OTHER,
        level=AlarmLevel.WARNING,
        title="api review queue alarm",
        source_type="system",
        source_id="api-review-queue",
        source_name="system",
        occurred_at=datetime.now() - timedelta(minutes=5),
    )
    main.db_service.save_alarm(alarm)

    response = client.get("/api/alarms/review-queue", params={"days": 1, "limit": 20})

    assert response.status_code == 200
    payload = response.json()
    ids = {item["id"] for item in payload["items"]}
    assert "api-review-queue-alarm" in ids
    assert payload["pending_total"] >= 1
    refreshed = main.db_service.get_alarm("api-review-queue-alarm")
    assert "review" not in (refreshed.data.get("workflow") or {})


def test_add_note_template_persists_template_library(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    updated = service.apply_note_template("alarm-1", template_key="power_reset", note="已按断电复位模板处置")

    stored = db.get_alarm("alarm-1")
    workflow = stored.data.get("workflow", {})

    assert updated is True
    assert workflow["note_template_key"] == "power_reset"
    assert stored.handle_note == "已按断电复位模板处置"

    stats = service.get_stats(days=1)
    assert stats["note_templates"]["total_used"] == 1
    assert stats["note_templates"]["by_key"]["power_reset"] == 1


def test_alarm_review_endpoint_marks_false_positive(client):
    created = main.alarm_service.create_alarm(
        create_system_alarm(
            AlarmType.OTHER,
            title="review endpoint alarm",
            description="needs review",
            source_id="service-review",
            source_name="service",
        ),
        cooldown=0,
    )
    assert created is True
    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]

    response = client.post(
        f"/api/alarms/{alarm.id}/review",
        json={"reviewer": "qa-user", "reason": "glare", "note": "not a real alarm"},
    )

    assert response.status_code == 200
    refreshed = main.db_service.get_alarm(alarm.id)
    assert refreshed.status == AlarmStatus.RESOLVED
    assert refreshed.data["workflow"]["review"]["classification"] == "false_positive"
    assert refreshed.data["workflow"]["review"]["reviewer"] == "qa-user"


def test_alarm_review_endpoint_queues_camera_snapshot_for_annotation(client, tmp_path):
    snapshot_path = tmp_path / "camera-alarm.jpg"
    snapshot_path.write_bytes(b"camera-alarm")
    alarm = Alarm(
        id="camera-annotation-alarm",
        alarm_type=AlarmType.SMOKE,
        level=AlarmLevel.WARNING,
        title="camera review alarm",
        source_type="camera",
        source_id="camera-annotation",
        data={"snapshot_path": str(snapshot_path)},
    )
    main.db_service.save_alarm(alarm)

    first = client.post(
        f"/api/alarms/{alarm.id}/review",
        json={"reviewer": "qa-user", "classification": "false_positive", "reason": "glare"},
    )
    second = client.post(
        f"/api/alarms/{alarm.id}/review",
        json={"reviewer": "qa-user", "classification": "false_positive", "reason": "glare"},
    )

    assert first.status_code == 200
    assert first.json()["annotation_candidate"]["created"] is True
    assert second.status_code == 200
    assert second.json()["annotation_candidate"]["created"] is False
    items = main.annotation_service.list_items(status="queued")
    assert len(items) == 1
    assert items[0].alarm_id == alarm.id
    assert items[0].source_type == "alarm_review_candidate"


def test_alarm_evidence_endpoint_records_append_only_workflow(client):
    created = main.alarm_service.create_alarm(
        create_system_alarm(
            AlarmType.OTHER,
            title="evidence endpoint alarm",
            description="needs evidence",
            source_id="service-evidence",
            source_name="service",
        ),
        cooldown=0,
    )
    assert created is True
    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]

    response = client.post(
        f"/api/alarms/{alarm.id}/evidence",
        json={
            "type": "snapshot",
            "label": "现场抓拍",
            "uri": "/api/alarms/%s/image" % alarm.id,
            "note": "resolved with a photo",
            "captured_by": "qa-user",
            "metadata": {"source": "detail-panel"},
        },
    )

    assert response.status_code == 200
    refreshed = main.db_service.get_alarm(alarm.id)
    workflow = refreshed.data["workflow"]
    assert workflow["evidence_count"] == 1
    assert workflow["evidence"][0]["type"] == "snapshot"
    assert workflow["evidence"][0]["metadata"]["source"] == "detail-panel"
