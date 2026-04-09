from backend.models.camera import Camera, CameraConfig


def test_camera_config_round_trips_reliability_fields():
    camera = Camera(
        id="cam-1",
        name="Critical Camera",
        ip="192.0.2.10",
        config=CameraConfig(
            critical_mode=True,
            target_alarm_latency_seconds=3.0,
            water_confirmation_frames=2,
            intrusion_confirmation_frames=2,
            indicator_confirmation_frames=3,
            meter_confirmation_frames=3,
            recovery_confirmation_frames=2,
            enable_roi_diagnostics=True,
        ),
    )

    restored = Camera.from_dict(camera.to_dict())

    assert restored.config.critical_mode is True
    assert restored.config.target_alarm_latency_seconds == 3.0
    assert restored.config.water_confirmation_frames == 2
    assert restored.config.intrusion_confirmation_frames == 2
    assert restored.config.indicator_confirmation_frames == 3
    assert restored.config.meter_confirmation_frames == 3
    assert restored.config.recovery_confirmation_frames == 2
    assert restored.config.enable_roi_diagnostics is True


def test_update_camera_merges_nested_config(client):
    created = client.post("/api/cameras", json={"name": "cam", "ip": "192.0.2.20"})
    assert created.status_code == 200
    camera_id = created.json()["id"]

    updated = client.put(
        f"/api/cameras/{camera_id}",
        json={
            "config": {
                "critical_mode": True,
                "water_confirmation_frames": 2,
                "indicator_confirmation_frames": 3,
            }
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["config"]["critical_mode"] is True
    assert body["config"]["water_confirmation_frames"] == 2
    assert body["config"]["indicator_confirmation_frames"] == 3
    assert body["config"]["analyze_interval"] == 5.0
