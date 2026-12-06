import importlib.util
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from backend.models.alarm import Alarm, AlarmLevel, AlarmType
from backend.models.sensor import SensorType
from backend.services.database import DatabaseService
from backend.services.sensor_service import SensorService


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "generate_monthly_quality_report.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("generate_monthly_quality_report", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_replay(path: Path, pass_rate: float, actual_state: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "sample_set": "room-a",
                "manifest_path": "room-a/manifest.json",
                "metrics": {"pass_rate": pass_rate, "by_roi_type": {}},
                "results": [
                    {
                        "expected": {"state": "on"},
                        "actual": {"state": actual_state},
                    }
                ],
                "state_accuracy_report": {},
            }
        ),
        encoding="utf-8",
    )


def test_monthly_report_tracks_repeat_alarms_calibration_replay_and_drift(tmp_path):
    module = _load_module()
    db_path = tmp_path / "monitor.db"
    db = DatabaseService(str(db_path))
    sensor_service = SensorService(db, alarm_service=None)
    sensor_service.create_sensor(
        name="Temperature",
        sensor_type=SensorType.TEMPERATURE,
        calibrated_at=datetime.now() - timedelta(days=400),
        calibration_interval_days=365,
    )

    occurred_at = datetime.now() - timedelta(minutes=10)
    for index, offset in enumerate((0, 60), start=1):
        db.save_alarm(
            Alarm(
                id=f"alarm-{index}",
                alarm_type=AlarmType.FIRE,
                level=AlarmLevel.CRITICAL,
                title="Fire",
                source_type="camera",
                source_id="cam-1",
                occurred_at=occurred_at + timedelta(seconds=offset),
            )
        )

    baseline = tmp_path / "logs" / "baseline" / "roi-sample-replay-report.json"
    current = tmp_path / "logs" / "current" / "roi-sample-replay-report.json"
    _write_replay(baseline, 0.9, "on")
    _write_replay(current, 0.8, "unavailable")
    os.utime(baseline, (1000, 1000))
    os.utime(current, (2000, 2000))

    report = module.build_report(str(db_path), days=30, project_root=tmp_path)

    assert report["schema_version"] == "monthly-monitoring-quality.v4"
    assert report["metrics"]["alarms"]["repeat_alarm_total"] == 1
    assert report["metrics"]["sensors"]["calibration"]["overdue_total"] == 1
    assert report["metrics"]["roi_replay"]["unknown_or_unavailable_total"] == 1
    assert report["metrics"]["roi_replay"]["potential_false_negative_total"] == 1
    assert report["metrics"]["model_drift"]["drift_detected"] is True
    assert report["metrics"]["active_learning"]["available"] is True
    assert report["metrics"]["model_release"]["available"] is False
    assert "room" in report["metrics"]["stratification"]["dimensions"]
    assert report["metrics"]["distribution_drift"]["status"] == "insufficient_history"
    assert report["acceptance"]["ready"] is False


def test_monthly_report_does_not_pass_missing_replay_evidence(tmp_path):
    module = _load_module()
    db_path = tmp_path / "monitor.db"
    DatabaseService(str(db_path))

    report = module.build_report(str(db_path), project_root=tmp_path)

    assert report["metrics"]["roi_replay"]["status"] == "unavailable"
    assert report["metrics"]["model_drift"]["status"] == "insufficient_history"
    assert report["acceptance"]["requirements"]["roi_replay_evidence_available"] is False
    assert report["acceptance"]["requirements"]["model_drift_not_detected"] is False
