def test_diagnostics_cleanup_status_endpoint_returns_last_cleanup(client):
    client.post("/api/system/diagnostics/export", params={"redaction": "standard"})
    client.post("/api/system/diagnostics/cleanup")

    response = client.get("/api/system/diagnostics/cleanup-status")
    assert response.status_code == 200
    payload = response.json()
    assert "deleted" in payload
    assert "remaining" in payload
    assert payload["ran_at"] is not None


def test_diagnostics_cleanup_status_endpoint_returns_defaults_before_cleanup(client):
    response = client.get("/api/system/diagnostics/cleanup-status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["deleted"] == 0
    assert payload["remaining"] == 0
    assert payload["ran_at"] is None
