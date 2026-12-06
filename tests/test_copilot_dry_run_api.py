METER_HIGH_MESSAGE = "\u5e2e\u6211\u76d1\u6d4b\u914d\u7535\u623f\u6e29\u5ea6\u8868\uff0c\u8d85\u8fc7 35 \u5ea6\u62a5\u8b66"
METER_LOW_MESSAGE = "\u76d1\u63a7\u6c34\u6cf5\u623f\u538b\u529b\u8868\uff0c\u4f4e\u4e8e 0.2MPa \u62a5\u8b66"
INDICATOR_MESSAGE = "\u914d\u7535\u67dc\u6545\u969c\u6307\u793a\u706f\u4eae\u8d77\u65f6\u62a5\u8b66"
SWITCH_MESSAGE = "\u6c34\u6cf5\u63a7\u5236\u67dc\u624b\u81ea\u52a8\u5f00\u5173\u5fc5\u987b\u4fdd\u6301\u81ea\u52a8\u72b6\u6001"
WATER_MESSAGE = "\u53d1\u73b0\u6c34\u6cf5\u623f\u5730\u9762\u79ef\u6c34\u8d85\u8fc7 10 \u79d2\u4e25\u91cd\u62a5\u8b66"


def test_copilot_parse_meter_dry_run_does_not_write_camera_config(client):
    created = client.post(
        "/api/cameras",
        json={"name": "\u914d\u7535\u623f\u6444\u50cf\u673a", "ip": "1.1.1.1", "room": "\u914d\u7535\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    response = client.post(
        "/api/copilot/parse",
        json={"message": METER_HIGH_MESSAGE, "camera_id": camera_id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "copilot.roi.v1"
    assert body["dry_run"] is True
    assert body["will_write"] is False
    assert len(body["apply_token"]) == 64
    assert body["intent"]["roi_type"] == "meter"
    assert body["intent"]["details"]["condition"] == "value_gt"
    assert body["intent"]["details"]["threshold"] == 35
    assert body["plan"]["status"] == "ready"
    assert body["plan"]["target_camera"]["id"] == camera_id

    meters = body["plan"]["payload"]["meters"]
    assert len(meters) == 1
    assert meters[0]["threshold_max"] == 35
    assert meters[0]["alarm_rules"][0]["condition"] == "value_gt"
    assert meters[0]["alarm_rules"][0]["threshold"] == 35
    assert body["diff_preview"]["append"][0]["collection"] == "meters"
    assert body["diff_preview"]["append"][0]["reason"] == "new_roi"
    assert body["diff_preview"]["conflicts"] == []

    fetched = client.get(f"/api/cameras/{camera_id}")
    assert fetched.status_code == 200
    assert fetched.json().get("meters", []) == []


def test_copilot_parse_indicator_and_switch_rules(client):
    created = client.post(
        "/api/cameras",
        json={"name": "\u6c34\u6cf5\u623f\u6444\u50cf\u673a", "ip": "1.1.1.2", "room": "\u6c34\u6cf5\u623f"},
    )
    assert created.status_code == 200

    indicator = client.post(
        "/api/copilot/parse",
        json={"message": INDICATOR_MESSAGE},
    )
    assert indicator.status_code == 200
    indicator_body = indicator.json()
    assert indicator_body["intent"]["roi_type"] == "indicator"
    indicator_payload = indicator_body["plan"]["payload"]["indicators"][0]
    assert indicator_payload["normal_state"] == "off"
    assert indicator_payload["alarm_rules"][0]["condition"] == "state_is"
    assert indicator_payload["alarm_rules"][0]["state"] == "on"

    switch = client.post(
        "/api/copilot/parse",
        json={"message": SWITCH_MESSAGE},
    )
    assert switch.status_code == 200
    switch_body = switch.json()
    assert switch_body["intent"]["roi_type"] == "switch"
    switch_payload = switch_body["plan"]["payload"]["switches"][0]
    assert switch_payload["normal_state"] == "auto"
    assert switch_payload["alarm_rules"][0]["condition"] == "state_not"
    assert switch_payload["alarm_rules"][0]["state"] == "auto"


def test_copilot_parse_water_leak_duration_and_severity(client):
    created = client.post(
        "/api/cameras",
        json={"name": "\u6c34\u6cf5\u623f\u6444\u50cf\u673a", "ip": "1.1.1.22", "room": "\u6c34\u6cf5\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    response = client.post(
        "/api/copilot/parse",
        json={"message": WATER_MESSAGE, "camera_id": camera_id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["intent"]["roi_type"] == "water_leak"
    assert body["intent"]["details"]["duration_seconds"] == 10
    assert body["intent"]["details"]["severity"] == "critical"
    water_roi = body["plan"]["payload"]["water_leak_rois"][0]
    assert water_roi["alarm_rules"][0]["condition"] == "state_is"
    assert water_roi["alarm_rules"][0]["state"] == "wet"
    assert water_roi["alarm_rules"][0]["duration_seconds"] == 10
    assert water_roi["alarm_rules"][0]["severity"] == "critical"
    assert body["diff_preview"]["append"][0]["collection"] == "water_leak_rois"


def test_copilot_marks_existing_roi_modification_as_needs_input(client):
    response = client.post(
        "/api/copilot/parse",
        json={"message": "\u628a\u5df2\u6709\u6e29\u5ea6\u8868\u9608\u503c\u6539\u4e3a 40 \u5ea6"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["intent"]["operation"] == "modify_existing"
    assert body["plan"]["status"] == "needs_input"
    assert any("\u6682\u4e0d\u652f\u6301\u4fee\u6539\u5df2\u6709 ROI" in item for item in body["plan"]["missing_inputs"])


def test_copilot_execute_requires_safety_fields_for_prepared_apply(client):
    created = client.post(
        "/api/cameras",
        json={"name": "\u6d4b\u8bd5\u6444\u50cf\u673a", "ip": "1.1.1.3", "room": "\u8bbe\u5907\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    dry_run = client.post(
        "/api/copilot/execute",
        json={
            "message": METER_LOW_MESSAGE,
            "camera_id": camera_id,
            "dry_run": True,
        },
    )
    assert dry_run.status_code == 200
    assert dry_run.json()["dry_run"] is True
    assert dry_run.json()["will_write"] is False
    assert len(dry_run.json()["apply_token"]) == 64
    assert dry_run.json()["plan"]["payload"]["meters"][0]["threshold_min"] == 0.2

    blocked = client.post(
        "/api/copilot/execute",
        json={
            "message": METER_LOW_MESSAGE,
            "camera_id": camera_id,
            "dry_run": False,
        },
    )
    assert blocked.status_code == 400
    detail = blocked.json()["detail"]
    assert detail["message"] == "Copilot execute safety validation failed."
    codes = {error["code"] for error in detail["safety"]["errors"]}
    assert "confirm_apply_required" in codes
    assert "apply_token_required" in codes


def test_copilot_execute_prepares_apply_report_without_persisting(client):
    created = client.post(
        "/api/cameras",
        json={"name": "cam", "ip": "1.1.1.5", "room": "\u8bbe\u5907\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    dry_run = client.post(
        "/api/copilot/execute",
        json={"message": METER_HIGH_MESSAGE, "camera_id": camera_id, "dry_run": True},
    )
    assert dry_run.status_code == 200
    token = dry_run.json()["apply_token"]

    prepared = client.post(
        "/api/copilot/execute",
        json={
            "message": METER_HIGH_MESSAGE,
            "camera_id": camera_id,
            "dry_run": False,
            "confirm_apply": True,
            "apply_token": token,
            "mode": "append_only",
        },
    )
    assert prepared.status_code == 200
    body = prepared.json()
    assert body["dry_run"] is False
    assert body["will_write"] is False
    assert body["safety"]["ok"] is True
    assert body["prepared_apply"]["will_persist"] is False
    assert body["prepared_apply"]["applied_changes"][0]["collection"] == "meters"

    fetched = client.get(f"/api/cameras/{camera_id}")
    assert fetched.status_code == 200
    assert fetched.json().get("meters", []) == []


def test_copilot_api_rejects_persist_when_runtime_config_disables_it(client):
    created = client.post(
        "/api/cameras",
        json={"name": "cam", "ip": "1.1.1.55", "room": "\u8bbe\u5907\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    dry_run = client.post(
        "/api/copilot/execute",
        json={"message": METER_HIGH_MESSAGE, "camera_id": camera_id, "dry_run": True},
    )
    assert dry_run.status_code == 200

    blocked = client.post(
        "/api/copilot/execute",
        json={
            "message": METER_HIGH_MESSAGE,
            "camera_id": camera_id,
            "dry_run": False,
            "confirm_apply": True,
            "apply_token": dry_run.json()["apply_token"],
            "mode": "append_only",
            "enable_persist": True,
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "copilot_persist_disabled"


def test_copilot_workflow_api_creates_water_leak_plan(client):
    created = client.post(
        "/api/cameras",
        json={"name": "\u6c34\u6cf5\u623f\u6444\u50cf\u673a", "ip": "1.1.1.66", "room": "\u6c34\u6cf5\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    response = client.post(
        "/api/copilot/workflows",
        json={"message": "\u5e2e\u6211\u751f\u6210\u6c34\u6cf5\u623f\u6f0f\u6c34\u8bc6\u522b\u7b97\u6cd5", "camera_id": camera_id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["intent"]["roi_type"] == "water_leak"
    assert body["algorithm_plan"]["algorithm_type"] == "fixed_roi_baseline_diff"
    assert any(stage["key"] == "train_model" and stage["status"] == "skipped" for stage in body["stages"])

    listed = client.get("/api/copilot/workflows", params={"camera_id": camera_id})
    assert listed.status_code == 200
    assert listed.json()["total"] >= 1
    filtered = client.get("/api/copilot/workflows", params={"camera_id": camera_id, "roi_type": "water_leak"})
    assert filtered.status_code == 200
    assert all(item["roi_type"] == "water_leak" for item in filtered.json()["items"])

    detail = client.get(f"/api/copilot/workflows/{body['workflow_id']}")
    assert detail.status_code == 200
    assert detail.json()["workflow_id"] == body["workflow_id"]

    auto_response = client.post(
        "/api/copilot/workflows",
        json={"message": "\u5e2e\u6211\u751f\u6210\u6c34\u6cf5\u623f\u6f0f\u6c34\u8bc6\u522b\u7b97\u6cd5"},
    )
    assert auto_response.status_code == 200
    assert auto_response.json()["camera_id"]

    action = client.post(
        f"/api/copilot/workflows/{body['workflow_id']}/actions/import_roi_draft",
        json={"status": "done", "result": {"draft_count": 1}},
    )
    assert action.status_code == 200
    assert action.json()["status"] == "in_progress"
    assert action.json()["action_state"]["import_roi_draft"]["result"]["draft_count"] == 1

    report_action = client.post(
        f"/api/copilot/workflows/{body['workflow_id']}/actions/write_acceptance_report",
        json={"status": "done"},
    )
    assert report_action.status_code == 200
    report_result = report_action.json()["action_state"]["write_acceptance_report"]["result"]
    assert report_result["report_id"]
    assert report_result["overall_status"] == "manual_pending"

    reports = client.get("/api/cameras/bulk/water-leak-acceptance-reports")
    assert reports.status_code == 200
    assert any(item["report_id"] == report_result["report_id"] for item in reports.json()["items"])

    unknown_action = client.post(
        f"/api/copilot/workflows/{body['workflow_id']}/actions/unknown_action",
        json={"status": "done"},
    )
    assert unknown_action.status_code == 400
    assert unknown_action.json()["detail"]["code"] == "unknown_workflow_action"


def test_copilot_diff_preview_skips_existing_active_rule(client):
    created = client.post(
        "/api/cameras",
        json={"name": "cam", "ip": "1.1.1.4", "room": "\u8bbe\u5907\u623f"},
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    first = client.post(
        "/api/copilot/parse",
        json={"message": METER_HIGH_MESSAGE, "camera_id": camera_id},
    )
    assert first.status_code == 200
    meter = first.json()["plan"]["payload"]["meters"][0]
    created_meter = client.post(f"/api/cameras/{camera_id}/meters", json=[meter])
    assert created_meter.status_code == 200

    second = client.post(
        "/api/copilot/parse",
        json={"message": METER_HIGH_MESSAGE, "camera_id": camera_id},
    )
    assert second.status_code == 200
    diff = second.json()["diff_preview"]
    assert diff["append"] == []
    assert diff["skip"][0]["collection"] == "meters"
    assert diff["skip"][0]["reason"] == "active_rule_exists"
    assert diff["conflicts"] == []
