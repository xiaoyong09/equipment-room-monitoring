from pathlib import Path


def test_diagnostics_export_supports_redaction_and_history_listing(client):
    response = client.post("/api/system/diagnostics/export", params={"redaction": "strict"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["archive_path"]
    assert payload["redaction"] == "strict"

    history_response = client.get("/api/system/diagnostics/history")
    assert history_response.status_code == 200
    history = history_response.json()["items"]
    assert len(history) >= 1
    assert history[0]["redaction"] == "strict"


def test_diagnostics_download_by_name_returns_zip(client):
    export_response = client.post("/api/system/diagnostics/export", params={"redaction": "standard"})
    assert export_response.status_code == 200
    bundle_name = Path(export_response.json()["archive_path"]).name

    download_response = client.get(f"/api/system/diagnostics/history/{bundle_name}")
    assert download_response.status_code == 200
    assert download_response.headers["content-type"] in {"application/zip", "application/x-zip-compressed"}


def test_diagnostics_history_supports_redaction_and_time_filters(client):
    strict_response = client.post("/api/system/diagnostics/export", params={"redaction": "strict"})
    assert strict_response.status_code == 200

    standard_response = client.post("/api/system/diagnostics/export", params={"redaction": "standard"})
    assert standard_response.status_code == 200

    filtered = client.get("/api/system/diagnostics/history", params={"redaction": "strict", "page": 1, "page_size": 5})
    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] >= 1
    assert body["page"] == 1
    assert body["page_size"] == 5
    assert all(item["redaction"] == "strict" for item in body["items"])

    future_filtered = client.get("/api/system/diagnostics/history", params={"date_from": "2099-01-01T00:00:00+00:00"})
    assert future_filtered.status_code == 200
    assert future_filtered.json()["items"] == []
