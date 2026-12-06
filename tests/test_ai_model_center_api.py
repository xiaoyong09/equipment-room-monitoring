def test_ai_model_center_config_redacts_api_key(client):
    update = client.put(
        "/api/system/ai/llm-config",
        json={
            "enabled": True,
            "provider": "openai_compatible",
            "model": "gpt-test",
            "api_key": "secret-key",
            "local_model_url": "http://127.0.0.1:11434/v1/chat/completions",
            "parse_enabled": True,
        },
    )
    assert update.status_code == 200
    body = update.json()
    assert body["enabled"] is True
    assert body["provider"] == "openai_compatible"
    assert body["model"] == "gpt-test"
    assert body["api_key_set"] is True
    assert "secret-key" not in str(body)

    config = client.get("/api/config")
    assert config.status_code == 200
    assert config.json()["llm_api_key"] == ""
    assert config.json()["llm_api_key_set"] is True

    status = client.get("/api/copilot/llm/status")
    assert status.status_code == 200
    assert status.json()["status"]["enabled"] is True
    assert status.json()["status"]["parse_enabled"] is True


def test_ai_copywriting_compute_and_policy_api(client):
    copy = client.post(
        "/api/system/ai/copywriting",
        json={
            "kind": "remediation_advice",
            "context": {
                "room": "水泵房",
                "subject": "漏水识别",
                "severity": "critical",
            },
        },
    )
    assert copy.status_code == 200
    assert "水泵房" in copy.json()["content"]
    assert copy.json()["requires_manual_review"] is True

    compute = client.get("/api/system/ai/compute-status")
    assert compute.status_code == 200
    assert "host" in compute.json()
    assert "gpu" in compute.json()
    assert "inference" in compute.json()

    policy = client.get("/api/system/ai/inference-policy")
    assert policy.status_code == 200
    assert "local_visual_model" in policy.json()["policy"]
    assert "external_roi_service" in policy.json()["policy"]
    assert "llm_service" in policy.json()["policy"]

    updated = client.put(
        "/api/system/ai/inference-policy",
        json={
            "policy": {
                "local_visual_model": {"enabled": True, "role": "primary", "fallback": "external_roi_service"},
                "external_roi_service": {"enabled": False, "role": "standby", "fallback": "local_visual_model"},
                "llm_service": {"enabled": True, "role": "copywriting", "fallback": "rule_based_copilot"},
            }
        },
    )
    assert updated.status_code == 200
    assert updated.json()["policy"]["external_roi_service"]["enabled"] is False
