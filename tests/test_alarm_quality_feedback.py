from datetime import datetime, timedelta

from backend.models.alarm import Alarm, AlarmLevel, AlarmType, AlarmStatus
from backend.models.config import SystemConfig
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def make_reviewable_alarm(alarm_id, occurred_at):
    return Alarm(
        id=alarm_id,
        alarm_type=AlarmType.ABNORMAL,
        level=AlarmLevel.WARNING,
        title="cabinet indicator anomaly",
        source_type="camera",
        source_id="cam-a01",
        source_name="Camera A01",
        room="A01",
        occurred_at=occurred_at,
    )


def test_review_records_true_and_false_positive_without_auto_tuning(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(
        db,
        SystemConfig(
            alarm_false_positive_recommendation_min_reviews=3,
            alarm_false_positive_recommendation_rate=0.5,
        ),
    )
    now = datetime.now()
    alarms = [make_reviewable_alarm(f"alarm-{index}", now - timedelta(minutes=index)) for index in range(3)]
    for alarm in alarms:
        db.save_alarm(alarm)

    assert service.review_alarm("alarm-0", reviewer="operator", classification="true_positive")
    assert service.review_alarm("alarm-1", reviewer="operator", reason="glare", classification="false_positive")
    assert service.review_alarm("alarm-2", reviewer="operator", reason="glare", classification="false_positive")

    assert db.get_alarm("alarm-0").status == AlarmStatus.PENDING
    assert db.get_alarm("alarm-1").status == AlarmStatus.RESOLVED
    stats = service.get_stats(days=1)
    assert stats["review"]["reviewed_total"] == 3
    assert stats["review"]["false_positive_total"] == 2
    assert stats["quality"]["review_coverage_rate"] == 1.0
    assert len(stats["recommendations"]) == 1
    recommendation = stats["recommendations"][0]
    assert recommendation["source_id"] == "cam-a01"
    assert recommendation["false_positive_rate"] == 2 / 3
    assert recommendation["predominant_reason"] == "glare"
    assert recommendation["mode"] == "recommend_only"


def test_invalid_review_classification_is_rejected(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    db.save_alarm(make_reviewable_alarm("alarm-1", datetime.now()))

    try:
        service.review_alarm("alarm-1", classification="automatic_tune")
    except ValueError as exc:
        assert "Unsupported" in str(exc)
    else:
        raise AssertionError("invalid classification should fail")


def test_quality_summary_exposes_deduplication_and_delivery_suppression(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    existing = make_reviewable_alarm("alarm-existing", datetime.now())
    existing.data = {
        "observation_count": 4,
        "deduplication": {"reason": "open_alarm_merged", "open_alarm_merge_count": 3},
        "delivery": {"external_delivery_eligible": False, "external_delivery_reason": "awaiting_confirmation"},
    }
    db.save_alarm(existing)

    quality = service.get_quality_summary(days=1)

    assert quality["open_alarm_merge_total"] == 3
    assert quality["merged_observation_total"] == 3
    assert quality["external_delivery_suppressed_total"] == 1
