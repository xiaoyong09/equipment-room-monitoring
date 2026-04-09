from backend.models.config import SystemConfig


def test_alarm_note_template_endpoints_read_and_update_runtime_config(client):
    get_response = client.get("/api/alarms/note-templates")
    assert get_response.status_code == 200
    assert isinstance(get_response.json()["items"], list)

    patch_response = client.put("/api/alarms/note-templates", json={
        "items": [
            {"key": "network", "label": "检查网络", "note": "已检查网络链路。"},
            {"key": "reboot", "label": "断电重启", "note": "已执行断电重启。"}
        ]
    })
    assert patch_response.status_code == 200
    body = patch_response.json()
    assert len(body["items"]) == 2
    assert body["items"][0]["key"] == "network"


def test_runtime_config_serializes_note_templates():
    config = SystemConfig(
        alarm_note_templates=[
            {"key": "network", "label": "检查网络", "note": "已检查网络链路。"}
        ]
    )
    payload = config.to_dict()
    assert payload["alarm_note_templates"][0]["key"] == "network"
