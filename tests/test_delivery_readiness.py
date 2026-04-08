from pathlib import Path


def test_readiness_endpoint_reports_missing_delivery_dependencies(client, monkeypatch, tmp_path):
    missing_frontend_dist = tmp_path / "frontend-dist"
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(missing_frontend_dist))

    response = client.get("/api/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    failed_checks = {issue["check"] for issue in body["issues"]}
    assert "model_exists" in failed_checks
    assert "frontend_built" in failed_checks


def test_root_and_spa_routes_serve_frontend_build(client, monkeypatch, tmp_path):
    frontend_dist = tmp_path / "frontend-dist"
    assets_dir = frontend_dist / "assets"
    assets_dir.mkdir(parents=True)
    (frontend_dist / "index.html").write_text(
        "<html><body>formal-delivery-ui</body></html>",
        encoding="utf-8",
    )
    (assets_dir / "main.js").write_text(
        "console.log('formal-delivery');",
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))

    root_response = client.get("/")
    asset_response = client.get("/assets/main.js")
    spa_response = client.get("/cameras")

    assert root_response.status_code == 200
    assert "formal-delivery-ui" in root_response.text
    assert asset_response.status_code == 200
    assert asset_response.text == "console.log('formal-delivery');"
    assert spa_response.status_code == 200
    assert "formal-delivery-ui" in spa_response.text
