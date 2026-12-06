import main

import numpy as np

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
            fire_confirmation_window=7,
            smoke_confirmation_window=9,
            fire_recovery_frames=4,
            smoke_recovery_frames=6,
            water_required_duration_seconds=8.0,
            fire_expansion_ratio=0.2,
            smoke_temporal_change_ratio=0.08,
            enable_roi_diagnostics=True,
            fire_min_area_ratio=0.01,
            smoke_min_area_ratio=0.02,
            fire_smoke_day_night_profiles={
                "enabled": True,
                "night_brightness_threshold": 80,
                "day": {"fire_confidence_threshold": 0.72, "fire_min_area_ratio": 0.01},
                "night": {"fire_confidence_threshold": 0.8, "fire_min_area_ratio": 0.02},
            },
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
    assert restored.config.fire_confirmation_window == 7
    assert restored.config.smoke_confirmation_window == 9
    assert restored.config.fire_recovery_frames == 4
    assert restored.config.smoke_recovery_frames == 6
    assert restored.config.water_required_duration_seconds == 8.0
    assert restored.config.fire_expansion_ratio == 0.2
    assert restored.config.smoke_temporal_change_ratio == 0.08
    assert restored.config.enable_roi_diagnostics is True
    assert restored.config.fire_min_area_ratio == 0.01
    assert restored.config.smoke_min_area_ratio == 0.02
    assert restored.config.fire_smoke_day_night_profiles["night"]["fire_confidence_threshold"] == 0.8


def test_video_processor_uses_configured_fire_smoke_day_night_profiles():
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="cam-day-night",
            confidence_threshold=0.6,
            fire_min_area_ratio=0.001,
            fire_smoke_day_night_profiles={
                "enabled": True,
                "night_brightness_threshold": 80,
                "day": {"fire_confidence_threshold": 0.7, "fire_min_area_ratio": 0.002},
                "night": {"fire_confidence_threshold": 0.82, "fire_min_area_ratio": 0.004},
            },
        )
    )

    day_name, day_profile = processor._get_fire_smoke_threshold_profile(np.full((4, 4, 3), 180, dtype=np.uint8))
    night_name, night_profile = processor._get_fire_smoke_threshold_profile(np.full((4, 4, 3), 20, dtype=np.uint8))

    assert day_name == "day"
    assert night_name == "night"
    assert processor._get_detection_confidence_threshold("fire", day_profile) == 0.7
    assert processor._get_detection_confidence_threshold("fire", night_profile) == 0.82
    assert processor._get_detection_min_area_ratio("fire", night_profile) == 0.004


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
                "fire_smoke_day_night_profiles": {
                    "enabled": True,
                    "day": {"confidence_threshold": 0.7},
                    "night": {"confidence_threshold": 0.8},
                },
                "fire_confirmation_window": 5,
                "smoke_recovery_frames": 5,
                "water_required_duration_seconds": 7.0,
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
    assert body["config"]["fire_smoke_day_night_profiles"]["night"]["confidence_threshold"] == 0.8
    assert body["config"]["fire_confirmation_window"] == 5
    assert body["config"]["smoke_recovery_frames"] == 5
    assert body["config"]["water_required_duration_seconds"] == 7.0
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
                "smoke_confirmation_window": 7,
                "smoke_recovery_frames": 6,
                "fire_smoke_day_night_profiles": {"enabled": True, "day": {}, "night": {}},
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
    assert processor.config.smoke_confirmation_window == 7
    assert processor.config.smoke_recovery_frames == 6
    assert processor.config.fire_smoke_day_night_profiles["enabled"] is True
    assert processor.motion_detector.threshold == 0.25


def test_update_camera_normalizes_camera_type_preserves_password_and_rebuilds_stream_urls(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "cam-edit-flow",
            "ip": "192.0.2.31",
            "camera_type": "dahua",
            "username": "admin",
            "password": "secret123",
        },
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    updated = client.put(
        f"/api/cameras/{camera_id}",
        json={
            "ip": "192.0.2.41",
            "camera_type": "hikvision",
            "username": "operator",
            "password": "",
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["camera_type"] == "hikvision"
    assert body["rtsp_sub"] == "rtsp://operator:secret123@192.0.2.41:554/h264/ch1/sub/av_stream"
    assert body["rtsp_main"] == "rtsp://operator:secret123@192.0.2.41:554/h264/ch1/main/av_stream"

    persisted = main.camera_service.get_camera(camera_id)
    assert persisted is not None
    assert persisted.password == "secret123"
    assert persisted.camera_type.value == "hikvision"
    assert persisted.rtsp_url == "rtsp://operator:secret123@192.0.2.41:554/h264/ch1/sub/av_stream"
