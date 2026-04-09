def test_diagnostics_export_returns_redaction_metadata(client):
    response = client.post("/api/system/diagnostics/export", params={"redaction": "strict"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["redaction"] == "strict"
    assert "redacted_fields" in payload
    assert "session_secret" in payload["redacted_fields"]


def test_diagnostics_cleanup_endpoint_returns_cleanup_stats(client):
    client.post("/api/system/diagnostics/export", params={"redaction": "standard"})
    response = client.post("/api/system/diagnostics/cleanup")
    assert response.status_code == 200
    body = response.json()
    assert "deleted" in body
    assert "remaining" in body
