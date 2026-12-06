def _template_payload(name="Pump Cabinet Template"):
    return {
        "id": "pump-cabinet-template",
        "template_key": "pump-cabinet-template",
        "type": "custom_cabinet_roi_template",
        "name": name,
        "template_category": "pump_control",
        "source_camera_name": "Pump Camera A",
        "source_image": {"width": 640, "height": 480},
        "created_at": "2026-05-20T10:00:00Z",
        "indicators": [
            {
                "id": "run-light",
                "name": "Run Light",
                "box_ratio": {"x": 0.1, "y": 0.1, "width": 0.05, "height": 0.05},
                "alarm_rules": [
                    {
                        "id": "run-light-abnormal",
                        "enabled": True,
                        "condition": "state_not",
                        "state": "on",
                        "severity": "warning",
                    }
                ],
            }
        ],
        "meters": [],
        "switches": [],
        "water_leak_rois": [
            {
                "id": "floor-leak",
                "name": "Floor leak area",
                "box_ratio": {"x": 0.05, "y": 0.75, "width": 0.4, "height": 0.15},
                "diff_threshold": 20,
                "change_ratio_threshold": 0.25,
                "alarm_severity": "critical",
            }
        ],
    }


def _power_template_payload():
    payload = _template_payload(name="Power Cabinet Template")
    payload["id"] = "power-cabinet-template"
    payload["template_key"] = "power-cabinet-template"
    payload["template_category"] = "power_distribution"
    payload["source_camera_name"] = "Power Camera A"
    payload["indicators"][0]["id"] = "power-light"
    return payload


def test_cabinet_roi_template_library_saves_replaces_lists_and_deletes(client):
    assert client.get("/api/cabinet-roi-templates").json() == {"items": []}

    created = client.post("/api/cabinet-roi-templates", json=_template_payload())
    assert created.status_code == 200
    assert created.json()["id"] == "pump-cabinet-template"
    assert created.json()["name"] == "Pump Cabinet Template"

    replaced = client.post(
        "/api/cabinet-roi-templates",
        json=_template_payload(name="Pump Cabinet Template Updated"),
    )
    assert replaced.status_code == 200

    listed = client.get("/api/cabinet-roi-templates")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == "pump-cabinet-template"
    assert items[0]["name"] == "Pump Cabinet Template Updated"
    assert items[0]["template_category"] == "pump_control"
    assert items[0]["indicators"][0]["alarm_rules"][0]["state"] == "on"
    assert items[0]["water_leak_rois"][0]["alarm_severity"] == "critical"

    deleted = client.delete("/api/cabinet-roi-templates/pump-cabinet-template")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": "pump-cabinet-template"}
    assert client.get("/api/cabinet-roi-templates").json() == {"items": []}


def test_cabinet_roi_template_library_filters_and_updates_metadata_without_losing_payload(client):
    assert client.post("/api/cabinet-roi-templates", json=_template_payload()).status_code == 200
    assert client.post("/api/cabinet-roi-templates", json=_power_template_payload()).status_code == 200

    pump_items = client.get("/api/cabinet-roi-templates", params={"template_category": "pump_control"}).json()["items"]
    assert [item["id"] for item in pump_items] == ["pump-cabinet-template"]

    updated = client.put(
        "/api/cabinet-roi-templates/pump-cabinet-template",
        json={"name": "Pump Template Renamed", "template_category": "power_distribution"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Pump Template Renamed"
    assert updated.json()["template_category"] == "power_distribution"
    assert updated.json()["indicators"][0]["alarm_rules"][0]["state"] == "on"

    assert client.get("/api/cabinet-roi-templates", params={"template_category": "pump_control"}).json() == {"items": []}
    power_items = client.get("/api/cabinet-roi-templates", params={"template_category": "power_distribution"}).json()["items"]
    assert {item["id"] for item in power_items} == {"pump-cabinet-template", "power-cabinet-template"}

    missing = client.put("/api/cabinet-roi-templates/missing-template", json={"name": "Missing"})
    assert missing.status_code == 404


def test_cabinet_identity_roundtrip_search_and_patch(client):
    template = _template_payload()
    template["cabinet_identity"] = {
        "manufacturer": " 厂家甲 ", "model": "XL-21", "layout_version": "双泵 A",
        "template_version": "2.1", "project_scope": "小区甲", "room_type": "water_pump",
    }
    created = client.post("/api/cabinet-roi-templates", json=template)
    assert created.status_code == 200
    assert created.json()["cabinet_identity"]["manufacturer"] == "厂家甲"
    assert client.post("/api/cabinet-roi-templates", json=_power_template_payload()).status_code == 200
    for params in ({"query": "xl-21 双泵"}, {"manufacturer": "厂家甲", "model": "xl-21"},
                   {"project_scope": "小区甲", "room_type": "water_pump"}):
        assert [item["id"] for item in client.get("/api/cabinet-roi-templates", params=params).json()["items"]] == [template["id"]]
    assert client.get("/api/cabinet-roi-templates", params={"model": "unknown"}).json()["items"] == []
    updated = client.put(f"/api/cabinet-roi-templates/{template['id']}", json={"cabinet_identity": {"template_version": "2.2"}})
    assert updated.json()["cabinet_identity"]["model"] == "XL-21"
    assert updated.json()["cabinet_identity"]["template_version"] == "2.2"
    assert updated.json()["indicators"] == template["indicators"]
    assert client.post("/api/cabinet-roi-templates", json={**template, "cabinet_identity": "bad"}).status_code == 400
