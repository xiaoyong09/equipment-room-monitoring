import main

from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.models.camera import Camera, CameraConfig


def test_camera_config_round_trips_reliability_fields():
    camera = Camera(
        id="cam-1",
        name="Critical Camera",
        ip="192.0.2.10",
        config=CameraConfig(
            critical_mode=True,
            target_alarm_latency_seconds=3.0,
            fire_confirmation_frames=2,
            smoke_confirmation_frames=3,
            water_confirmation_frames=2,
            intrusion_confirmation_frames=2,
            indicator_confirmation_frames=3,
            meter_confirmation_frames=3,
            recovery_confirmation_frames=2,
            enable_roi_diagnostics=True,
            fire_min_area_ratio=0.01,
            smoke_min_area_ratio=0.02,
        ),
    )

    restored = Camera.from_dict(camera.to_dict())

    assert restored.config.critical_mode is True
    assert restored.config.target_alarm_latency_seconds == 3.0
    assert restored.config.fire_confirmation_frames == 2
    assert restored.config.smoke_confirmation_frames == 3
    assert restored.config.water_confirmation_frames == 2
    assert restored.config.intrusion_confirmation_frames == 2
    assert restored.config.indicator_confirmation_frames == 3
    assert restored.config.meter_confirmation_frames == 3
    assert restored.config.recovery_confirmation_frames == 2
    assert restored.config.enable_roi_diagnostics is True
    assert restored.config.fire_min_area_ratio == 0.01
    assert restored.config.smoke_min_area_ratio == 0.02


def test_update_camera_merges_nested_config(client):
    created = client.post("/api/cameras", json={"name": "cam", "ip": "192.0.2.20"})
    assert created.status_code == 200
    camera_id = created.json()["id"]

    updated = client.put(
        f"/api/cameras/{camera_id}",
        json={
            "config": {
                "critical_mode": True,
                "fire_confirmation_frames": 2,
                "water_confirmation_frames": 2,
                "indicator_confirmation_frames": 3,
                "smoke_min_area_ratio": 0.015,
            }
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["config"]["critical_mode"] is True
    assert body["config"]["fire_confirmation_frames"] == 2
    assert body["config"]["water_confirmation_frames"] == 2
    assert body["config"]["indicator_confirmation_frames"] == 3
    assert body["config"]["smoke_min_area_ratio"] == 0.015
    assert body["config"]["analyze_interval"] == 5.0


def test_update_camera_hot_applies_running_processor_config(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "cam-live-sync",
            "ip": "192.0.2.30",
            "rtsp_url": "rtsp://192.0.2.30/sub",
        },
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    processor = VideoProcessor(
        ProcessorConfig(
            camera_id=camera_id,
            stream_url="rtsp://192.0.2.30/sub",
            detect_types=["fire", "smoke", "intrusion", "water_leak"],
            motion_threshold=0.1,
        )
    )
    processor.model = object()
    processor.fire_smoke_model = object()
    main.camera_service._processors[camera_id] = processor

    updated = client.put(
        f"/api/cameras/{camera_id}",
        json={
            "config": {
                "critical_mode": True,
                "fire_confirmation_frames": 2,
                "smoke_confirmation_frames": 3,
                "motion_threshold": 0.25,
                "smoke_min_area_ratio": 0.015,
            }
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["runtime_sync"]["applied"] is True
    assert body["runtime_sync"]["restart_required"] is False
    assert processor.config.critical_mode is True
    assert processor.config.fire_confirmation_frames == 2
    assert processor.config.smoke_confirmation_frames == 3
    assert processor.config.smoke_min_area_ratio == 0.015
    assert processor.motion_detector.threshold == 0.25
