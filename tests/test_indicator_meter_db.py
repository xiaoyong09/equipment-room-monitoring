import sqlite3
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.models.camera import Camera, CameraIndicator, CameraMeter
from backend.services.database import DatabaseService


def test_database_persists_indicator_meter(tmp_path):
    db_path = tmp_path / "test.db"
    db = DatabaseService(str(db_path))
    cam = Camera(id="1", name="t", ip="1.1.1.1")
    cam.indicators = [
        CameraIndicator(
            id="i1",
            name="L1",
            x=1,
            y=2,
            width=3,
            height=4,
            on_meaning="运行",
            normal_state="on",
        )
    ]
    cam.meters = [
        CameraMeter(
            id="m1",
            name="M1",
            x=5,
            y=6,
            width=7,
            height=8,
            meter_type="analog",
            unit="A",
            center_x=10.5,
            center_y=11.5,
            warning_max=90.0,
            needle_hsv_lower=[100, 80, 80],
            needle_hsv_upper=[130, 255, 255],
            pointer_backend="panel_pointer",
            panel_detection_profile="upper_vertical",
            scale_calibration_enabled=True,
            scale_major_divisions=3,
            scale_minor_per_major=5,
            scale_value_per_major=150.0,
            angle_calibration_points=[
                {"angle": 180.0, "value": 0.0},
                {"angle": 120.0, "value": 300.0},
                {"angle": 90.0, "value": 450.0},
            ],
        )
    ]
    db.save_camera(cam)

    loaded = db.get_camera("1")
    assert loaded is not None
    assert loaded.indicators[0].name == "L1"
    assert loaded.indicators[0].on_meaning == "运行"
    assert loaded.meters[0].meter_type == "analog"
    assert loaded.meters[0].unit == "A"
    assert loaded.meters[0].warning_max == 90.0
    assert loaded.meters[0].needle_hsv_lower == [100, 80, 80]
    assert loaded.meters[0].needle_hsv_upper == [130, 255, 255]
    assert loaded.meters[0].pointer_backend == "panel_pointer"
    assert loaded.meters[0].panel_detection_profile == "upper_vertical"
    assert loaded.meters[0].scale_calibration_enabled is True
    assert loaded.meters[0].scale_major_divisions == 3
    assert loaded.meters[0].scale_minor_per_major == 5
    assert loaded.meters[0].scale_value_per_major == 150.0
    assert loaded.meters[0].angle_calibration_points == [
        {"angle": 180.0, "value": 0.0},
        {"angle": 120.0, "value": 300.0},
        {"angle": 90.0, "value": 450.0},
    ]


def test_database_migrates_legacy_camera_table_for_indicator_meter_fields(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE cameras (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            ip TEXT DEFAULT '',
            port INTEGER DEFAULT 554,
            camera_type TEXT DEFAULT 'hikvision',
            username TEXT DEFAULT 'admin',
            password TEXT DEFAULT '',
            rtsp_url TEXT DEFAULT '',
            rtsp_main TEXT DEFAULT '',
            rtsp_sub TEXT DEFAULT '',
            location TEXT DEFAULT '',
            room TEXT DEFAULT '',
            floor TEXT DEFAULT '',
            status TEXT DEFAULT 'offline',
            is_enabled INTEGER DEFAULT 1,
            manufacturer TEXT DEFAULT '',
            model TEXT DEFAULT '',
            config TEXT DEFAULT '{}',
            rois TEXT DEFAULT '[]',
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    db = DatabaseService(str(db_path))
    cam = Camera(id="legacy-1", name="legacy", ip="1.1.1.1")
    cam.indicators = [CameraIndicator(id="i1", name="L1", x=1, y=2, width=3, height=4)]
    cam.meters = [CameraMeter(id="m1", name="M1", x=5, y=6, width=7, height=8, meter_type="analog")]

    db.save_camera(cam)

    loaded = db.get_camera("legacy-1")
    assert loaded is not None
    assert loaded.indicators[0].name == "L1"
    assert loaded.meters[0].meter_type == "analog"
