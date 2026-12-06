import json

from backend.models.camera import (
    Camera,
    CameraConfig,
    default_risk_profile_for_room_type,
    recommended_detect_types_for_profile,
)
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


def test_camera_config_defaults_detect_types_from_room_type():
    config = CameraConfig(room_type="water_pump")

    assert config.risk_profile == "water_intrusion"
    assert config.detect_types == ["water_leak", "intrusion"]


def test_camera_config_defaults_detect_types_from_risk_profile():
    config = CameraConfig(risk_profile="fire_smoke_intrusion", detect_types=[])

    assert config.detect_types == ["fire", "smoke", "intrusion"]


def test_camera_config_keeps_detect_types_empty_for_custom_profile():
    config = CameraConfig(room_type="custom", risk_profile="custom", detect_types=[])

    assert config.detect_types == []


def test_recommended_detect_types_for_mixed_risk_profile():
    assert recommended_detect_types_for_profile("mixed_risk") == [
        "fire",
        "smoke",
        "water_leak",
        "intrusion",
    ]


def test_default_risk_profile_for_room_type():
    assert default_risk_profile_for_room_type("power_distribution") == "fire_smoke_intrusion"
    assert default_risk_profile_for_room_type("fire_pump") == "water_intrusion"


def test_create_camera_persists_room_type_and_risk_profile(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(db, alarms)

    camera = service.create_camera(
        name="camera-risk-profile",
        ip="192.0.2.61",
        room="B01",
        location="door",
        config={
            "room_type": "power_distribution",
            "risk_profile": "fire_smoke_intrusion",
        },
    )

    persisted = service.get_camera(camera.id)

    assert persisted is not None
    assert persisted.config.room_type == "power_distribution"
    assert persisted.config.risk_profile == "fire_smoke_intrusion"
    assert persisted.config.detect_types == ["fire", "smoke", "intrusion"]


def test_database_ignores_unknown_legacy_camera_config_fields(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    camera = db.save_camera(
        Camera(
            id="cam-legacy-config",
            name="legacy-config-camera",
            ip="192.0.2.64",
        )
    )
    assert camera is True

    legacy_config = CameraConfig(room_type="water_pump").__dict__
    legacy_config["stream_open_timeout_ms"] = 1500
    legacy_config["stream_read_timeout_ms"] = 1500

    with db._get_connection() as conn:
        conn.execute(
            "UPDATE cameras SET config = ? WHERE id = ?",
            (json.dumps(legacy_config), "cam-legacy-config"),
        )

    restored = db.get_camera("cam-legacy-config")

    assert restored is not None
    assert restored.config.room_type == "water_pump"
    assert restored.config.detect_types == ["water_leak", "intrusion"]


def test_create_camera_api_returns_room_type_risk_profile_and_recommended_detect_types(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "camera-api-risk-profile",
            "ip": "192.0.2.62",
            "room": "B02",
            "location": "north wall",
            "config": {
                "room_type": "air_conditioning",
                "risk_profile": "mixed_risk",
            },
        },
    )

    payload = created.json()

    assert created.status_code == 200
    assert payload["config"]["room_type"] == "air_conditioning"
    assert payload["config"]["risk_profile"] == "mixed_risk"
    assert payload["config"]["detect_types"] == ["fire", "smoke", "water_leak", "intrusion"]


def test_create_camera_api_preserves_empty_detect_types_for_custom_camera(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "camera-api-custom-no-detect",
            "ip": "192.0.2.66",
            "config": {
                "room_type": "custom",
                "risk_profile": "custom",
                "detect_types": [],
            },
        },
    )

    payload = created.json()

    assert created.status_code == 200
    assert payload["config"]["room_type"] == "custom"
    assert payload["config"]["risk_profile"] == "custom"
    assert payload["config"]["detect_types"] == []


def test_bulk_upsert_preserves_camera_risk_profile_config(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(db, alarms)

    created = service.create_camera(
        name="camera-bulk-risk-profile",
        ip="192.0.2.63",
    )

    result = service.bulk_upsert(
        [
            {
                "id": created.id,
                "name": "camera-bulk-risk-profile",
                "config": {
                    "room_type": "generator",
                    "risk_profile": "fire_smoke_intrusion",
                },
            }
        ]
    )

    persisted = service.get_camera(created.id)

    assert result == {"requested": 1, "created": 0, "updated": 1}
    assert persisted is not None
    assert isinstance(persisted, Camera)
    assert persisted.config.room_type == "generator"
    assert persisted.config.risk_profile == "fire_smoke_intrusion"
    assert persisted.config.detect_types == ["fire", "smoke", "intrusion"]
