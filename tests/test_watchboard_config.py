from backend.models.config import SystemConfig


def test_system_config_serializes_watchboard_settings():
    config = SystemConfig(
        watchboard_page_size=6,
        watchboard_rotation_seconds=12,
        watchboard_priority_mode="all",
        watchboard_group_mode="room",
        watchboard_filter_mode="risk_only",
        watchboard_risk_type_filter="stale_frame",
        watchboard_saved_room="A01",
    )
    payload = config.to_dict()
    assert payload["watchboard_page_size"] == 6
    assert payload["watchboard_rotation_seconds"] == 12
    assert payload["watchboard_priority_mode"] == "all"
    assert payload["watchboard_group_mode"] == "room"
    assert payload["watchboard_filter_mode"] == "risk_only"
    assert payload["watchboard_risk_type_filter"] == "stale_frame"
    assert payload["watchboard_saved_room"] == "A01"
