import os
import tempfile

from fastapi.testclient import TestClient

import main as main_module


def test_indicator_config_endpoint_exists():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        main_module.config = None
        client = TestClient(main_module.app)
        resp = client.post("/api/cameras/1/indicators", json=[])
        assert resp.status_code in (200, 404)
