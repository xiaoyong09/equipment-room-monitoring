from pathlib import Path

import main

from backend.models.config import SystemConfig


def test_update_config_normalizes_alarm_delivery_settings(client):
    response = client.put(
        "/api/config",
        json={
            "alarm_snapshot_dir": "  ./custom/snapshots  ",
            "alarm_contacts": [
                {
                    "id": " ops-lead ",
                    "name": " Ops Lead ",
                    "role": " oncall ",
                    "webhook_url": " https://callbacks.example.com/ops-lead ",
                    "wechat_openid": " openid-ops-lead ",
                    "enabled": True,
                },
                {
                    "id": " standby ",
                    "name": " Standby ",
                    "enabled": False,
                },
            ],
            "alarm_dispatch_rules": [
                {
                    "id": " temp-high-a01 ",
                    "name": " Temp High A01 ",
                    "alarm_type": " temp_high ",
                    "room": " A01 ",
                    "source_type": " sensor ",
                    "contact_ids": [" ops-lead ", "", "ops-lead"],
                    "priority": " critical ",
                    "due_minutes": "15",
                    "enabled": True,
                },
                {
                    "id": " fallback ",
                    "name": " Fallback ",
                    "contact_ids": [" standby "],
                    "enabled": False,
                },
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["alarm_snapshot_dir"] == "./custom/snapshots"
    assert payload["alarm_contacts"] == [
        {
            "id": "ops-lead",
            "name": "Ops Lead",
            "role": "oncall",
            "webhook_url": "https://callbacks.example.com/ops-lead",
            "wechat_openid": "openid-ops-lead",
            "enabled": True,
        },
        {
            "id": "standby",
            "name": "Standby",
            "role": "",
            "webhook_url": "",
            "wechat_openid": "",
            "enabled": False,
        },
    ]
    assert payload["alarm_dispatch_rules"] == [
        {
            "id": "temp-high-a01",
            "name": "Temp High A01",
            "alarm_type": "temp_high",
            "room": "A01",
            "source_type": "sensor",
            "contact_ids": ["ops-lead"],
            "priority": "critical",
            "due_minutes": 15,
            "enabled": True,
        },
        {
            "id": "fallback",
            "name": "Fallback",
            "alarm_type": "",
            "room": "",
            "source_type": "",
            "contact_ids": ["standby"],
            "priority": "warning",
            "due_minutes": 30,
            "enabled": False,
        },
    ]

    persisted = SystemConfig.from_json(Path(main.get_config_path()).read_text(encoding="utf-8"))
    assert persisted.alarm_snapshot_dir == "./custom/snapshots"
    assert persisted.alarm_contacts == payload["alarm_contacts"]
    assert persisted.alarm_dispatch_rules == payload["alarm_dispatch_rules"]


def test_update_config_rejects_duplicate_alarm_contact_ids(client):
    response = client.put(
        "/api/config",
        json={
            "alarm_contacts": [
                {
                    "id": "ops-lead",
                    "name": "Ops Lead",
                    "webhook_url": "https://callbacks.example.com/ops-lead",
                    "enabled": True,
                },
                {
                    "id": " ops-lead ",
                    "name": "Ops Backup",
                    "webhook_url": "https://callbacks.example.com/ops-backup",
                    "enabled": True,
                },
            ],
        },
    )

    assert response.status_code == 400
    assert "duplicate" in response.json()["detail"].lower()


def test_update_config_rejects_enabled_contact_without_webhook(client):
    response = client.put(
        "/api/config",
        json={
            "alarm_contacts": [
                {
                    "id": "ops-lead",
                    "name": "Ops Lead",
                    "webhook_url": "   ",
                    "enabled": True,
                }
            ],
        },
    )

    assert response.status_code == 400
    assert "webhook" in response.json()["detail"].lower()


def test_update_config_rejects_enabled_rule_without_contacts(client):
    response = client.put(
        "/api/config",
        json={
            "alarm_contacts": [
                {
                    "id": "ops-lead",
                    "name": "Ops Lead",
                    "webhook_url": "https://callbacks.example.com/ops-lead",
                    "enabled": True,
                }
            ],
            "alarm_dispatch_rules": [
                {
                    "id": "temp-high-a01",
                    "name": "Temp High A01",
                    "contact_ids": [],
                    "enabled": True,
                }
            ],
        },
    )

    assert response.status_code == 400
    assert "contact" in response.json()["detail"].lower()


def test_update_config_rejects_invalid_due_minutes(client):
    response = client.put(
        "/api/config",
        json={
            "alarm_contacts": [
                {
                    "id": "ops-lead",
                    "name": "Ops Lead",
                    "webhook_url": "https://callbacks.example.com/ops-lead",
                    "enabled": True,
                }
            ],
            "alarm_dispatch_rules": [
                {
                    "id": "temp-high-a01",
                    "name": "Temp High A01",
                    "contact_ids": ["ops-lead"],
                    "due_minutes": 0,
                    "enabled": True,
                }
            ],
        },
    )

    assert response.status_code == 400
    assert "due" in response.json()["detail"].lower()


def test_update_config_persists_fire_smoke_model_path(client):
    response = client.put(
        "/api/config",
        json={
            "fire_smoke_model_path": " ./assets/models/fire-smoke-site.pt ",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["fire_smoke_model_path"] == "./assets/models/fire-smoke-site.pt"

    persisted = SystemConfig.from_json(Path(main.get_config_path()).read_text(encoding="utf-8"))
    assert persisted.fire_smoke_model_path == "./assets/models/fire-smoke-site.pt"


def test_update_config_persists_water_acceptance_report_retention_count(client):
    response = client.put(
        "/api/config",
        json={
            "water_acceptance_report_retention_count": "35",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["water_acceptance_report_retention_count"] == 35

    persisted = SystemConfig.from_json(Path(main.get_config_path()).read_text(encoding="utf-8"))
    assert persisted.water_acceptance_report_retention_count == 35


def test_update_config_persists_alarm_quality_policy(client):
    response = client.put(
        "/api/config",
        json={
            "alarm_correlation_require_category_match": False,
            "alarm_delivery_require_confirmation": True,
            "alarm_delivery_confirmation_alarm_types": [" fire ", "smoke", ""],
            "alarm_false_positive_recommendation_min_reviews": "5",
            "alarm_false_positive_recommendation_rate": "0.75",
            "alarm_false_positive_recommendation_window_days": "45",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["alarm_correlation_require_category_match"] is False
    assert payload["alarm_delivery_require_confirmation"] is True
    assert payload["alarm_delivery_confirmation_alarm_types"] == ["fire", "smoke"]
    assert payload["alarm_false_positive_recommendation_min_reviews"] == 5
    assert payload["alarm_false_positive_recommendation_rate"] == 0.75
    assert payload["alarm_false_positive_recommendation_window_days"] == 45
