from backend.models.config import SystemConfig


def test_monitoring_only_is_immutable_and_round_trips():
    config = SystemConfig.from_dict(
        {
            "monitoring_only": False,
            "audio_monitoring_autostart": "true",
            "audio_monitoring_interval_seconds": "15",
            "audio_monitoring_sample_seconds": "2",
        }
    )

    assert config.monitoring_only is True
    payload = config.to_dict()
    assert payload["monitoring_only"] is True
    assert payload["audio_monitoring_autostart"] is True
    assert payload["audio_monitoring_interval_seconds"] == 15
    assert payload["audio_monitoring_sample_seconds"] == 2


def test_health_router_declares_read_only_capabilities():
    from backend.api.routers.health import health_check

    # The route implementation is intentionally inspected as a contract here:
    # the runtime health response must expose the safety boundary even when
    # no device-control integration exists.
    source = health_check.__code__.co_consts
    assert any("monitoring_only" in str(item) for item in source)
