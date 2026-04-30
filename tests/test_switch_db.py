import sqlite3
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.models.camera import Camera, CameraSwitch
from backend.services.database import DatabaseService


def test_database_persists_switches(tmp_path):
    db_path = tmp_path / "test.db"
    db = DatabaseService(str(db_path))
    camera = Camera(id="cam-1", name="Camera 1", ip="192.0.2.10")
    camera.switches = [
        CameraSwitch(
            id="switch-1",
            name="转换开关",
            x=10,
            y=20,
            width=30,
            height=40,
            switch_type="selector",
            detect_mode="angle",
            states=[
                {"code": "auto", "label": "自动", "angle": 90.0},
                {"code": "manual", "label": "手动", "angle": 270.0},
            ],
            normal_state="auto",
            label_hint="自动/手动",
        )
    ]

    db.save_camera(camera)
    loaded = db.get_camera(camera.id)

    assert loaded is not None
    assert loaded.switches[0].switch_type == "selector"
    assert loaded.switches[0].states[1]["label"] == "手动"


def test_database_migrates_legacy_camera_table_for_switch_fields(tmp_path):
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
            indicators TEXT DEFAULT '[]',
            meters TEXT DEFAULT '[]',
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    db = DatabaseService(str(db_path))
    camera = Camera(id="legacy-switch-1", name="Legacy Camera", ip="192.0.2.11")
    camera.switches = [
        CameraSwitch(
            id="switch-1",
            name="主断路器",
            x=5,
            y=6,
            width=7,
            height=8,
            switch_type="breaker",
            detect_mode="endpoint",
            states=[
                {"code": "on", "label": "合", "y": 0.1},
                {"code": "off", "label": "分", "y": 0.9},
            ],
            normal_state="on",
        )
    ]

    db.save_camera(camera)
    loaded = db.get_camera(camera.id)

    assert loaded is not None
    assert loaded.switches[0].switch_type == "breaker"
    assert loaded.switches[0].states[0]["code"] == "on"
