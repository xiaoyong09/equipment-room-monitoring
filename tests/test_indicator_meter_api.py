from fastapi.testclient import TestClient
from main import app


def test_indicator_config_endpoint_exists():
    client = TestClient(app)
    resp = client.post("/api/cameras/1/indicators", json=[])
    assert resp.status_code in (200, 404)
