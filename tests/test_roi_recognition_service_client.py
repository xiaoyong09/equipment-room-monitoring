import json
import urllib.error

from backend.services.roi_recognition_client import (
    RoiRecognitionServiceClient,
    build_roi_recognition_batch_request,
    build_roi_recognition_request,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def close(self):
        return None


def test_roi_recognition_client_is_disabled_without_env(monkeypatch):
    monkeypatch.delenv("ROI_RECOGNITION_SERVICE_URL", raising=False)

    client = RoiRecognitionServiceClient.from_env()

    assert client.configured is False
    assert client.status()["configured"] is False
    assert client.recognize({"roi_type": "meter"})["ok"] is False


def test_roi_recognition_client_reads_optional_token_from_env(monkeypatch):
    monkeypatch.setenv("ROI_RECOGNITION_SERVICE_URL", "http://127.0.0.1:9108")
    monkeypatch.setenv("ROI_RECOGNITION_SERVICE_TOKEN", "secret-token")

    client = RoiRecognitionServiceClient.from_env()

    assert client.api_token == "secret-token"


def test_roi_recognition_client_has_no_cross_project_imports():
    import backend.services.roi_recognition_client as module

    source = module.__loader__.get_source(module.__name__)

    assert "H:\\VisionOS" not in source
    assert "H:/VisionOS" not in source
    assert "sqlite3" not in source
    assert "DatabaseService" not in source
    assert "cv2" not in source


def test_build_roi_recognition_request_maps_meter_config():
    payload = build_roi_recognition_request(
        image_base64="abc",
        roi_type="meter",
        roi_config={
            "id": "meter-1",
            "x": 10,
            "y": 20,
            "width": 80,
            "height": 60,
            "meter_type": "digital",
            "scale_min": 0,
            "scale_max": 100,
            "threshold_max": 35,
            "digital_polarity": "bright",
            "digital_decimal_places": 1,
            "alarm_rules": [{"condition": "value_gt"}],
        },
    )

    assert payload["schema_version"] == "roi.v1"
    assert payload["roi_type"] == "meter"
    assert payload["roi"] == {"id": "meter-1", "x": 10, "y": 20, "width": 80, "height": 60}
    assert payload["config"]["type"] == "meter"
    assert payload["config"]["meter_type"] == "digital"
    assert payload["config"]["algorithm_profile"] == "equipment_room"
    assert payload["config"]["threshold_max"] == 35
    assert "alarm_rules" not in payload["config"]


def test_build_roi_recognition_request_preserves_algorithm_only_advanced_fields():
    payload = build_roi_recognition_request(
        image_base64="abc",
        roi_type="meter",
        roi_config={
            "id": "meter-advanced",
            "x": 0,
            "y": 0,
            "width": 120,
            "height": 80,
            "meter_type": "digital",
            "pointer_backend": "panel_pointer",
            "panel_detection_profile": "upper_vertical",
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_command": "ocr-tool {image}",
            "ocr_timeout_seconds": 5,
            "sub_displays": [{"name": "value", "is_primary": True}],
            "red_led_controller_text": "24.3",
            "ratio_threshold": 0.02,
            "alarm_rules": [{"condition": "value_gt"}],
            "database_table": "meter_readings",
        },
    )

    config = payload["config"]
    assert config["pointer_backend"] == "panel_pointer"
    assert config["panel_detection_profile"] == "upper_vertical"
    assert config["ocr_backend"] == "external_command"
    assert config["ocr_command"] == "ocr-tool {image}"
    assert config["ocr_timeout_seconds"] == 5
    assert config["sub_displays"] == [{"name": "value", "is_primary": True}]
    assert config["red_led_controller_text"] == "24.3"
    assert config["ratio_threshold"] == 0.02
    assert "alarm_rules" not in config
    assert "database_table" not in config


def test_build_roi_recognition_request_maps_indicator_hsv_range():
    payload = build_roi_recognition_request(
        image_base64="abc",
        roi_type="indicator",
        roi_config={
            "id": "light-1",
            "x": 1,
            "y": 2,
            "width": 30,
            "height": 30,
            "hsv_lower": [0, 80, 120],
            "hsv_upper": [12, 255, 255],
            "brightness_min": 160,
            "normal_state": "off",
        },
    )

    assert payload["config"]["type"] == "indicator"
    assert payload["config"]["hsv_range"] == [[0, 80, 120], [12, 255, 255]]
    assert payload["config"]["brightness_min"] == 160
    assert payload["config"]["normal_state"] == "off"


def test_build_roi_recognition_request_maps_switch_states():
    payload = build_roi_recognition_request(
        image_base64="abc",
        roi_type="switch",
        roi_config={
            "id": "switch-1",
            "x": 1,
            "y": 2,
            "width": 40,
            "height": 40,
            "detect_mode": "angle",
            "center_x": 20,
            "center_y": 20,
            "normal_state": "auto",
            "states": [
                {"code": "manual", "label": "manual", "angle": 180},
                {"code": "auto", "label": "auto", "angle": 0},
            ],
        },
    )

    assert payload["config"]["type"] == "switch"
    assert payload["config"]["detect_mode"] == "angle"
    assert payload["config"]["states"][1]["code"] == "auto"


def test_build_roi_recognition_batch_request_wraps_multiple_roi_requests():
    payload = build_roi_recognition_batch_request([
        {
            "image_base64": "abc",
            "roi_type": "meter",
            "roi_config": {"id": "m1", "x": 0, "y": 0, "width": 10, "height": 10, "meter_type": "digital"},
        },
        {
            "image_base64": "abc",
            "roi_type": "indicator",
            "roi_config": {"id": "i1", "x": 10, "y": 0, "width": 10, "height": 10},
        },
    ])

    assert payload["schema_version"] == "roi.v1"
    assert len(payload["items"]) == 2
    assert payload["items"][0]["roi_type"] == "meter"
    assert payload["items"][1]["config"]["type"] == "indicator"


def test_roi_recognition_client_posts_meter_request(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["content_type"] = request.headers.get("Content-type")
        captured["authorization"] = request.headers.get("Authorization")
        return FakeResponse({"roi_type": "meter", "value": 23.4, "state": "normal"})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = RoiRecognitionServiceClient("http://127.0.0.1:9108", timeout_seconds=1.5, api_token="secret-token")

    result = client.recognize({
        "schema_version": "roi.v1",
        "roi_type": "meter",
        "image_base64": "abc",
        "roi": {"id": "m1", "x": 0, "y": 0, "width": 1, "height": 1},
        "config": {"type": "meter"},
    })

    assert result["ok"] is True
    assert captured["url"] == "http://127.0.0.1:9108/roi/recognize/meter"
    assert captured["method"] == "POST"
    assert captured["timeout"] == 1.5
    assert captured["body"]["roi"]["id"] == "m1"
    assert captured["content_type"] == "application/json; charset=utf-8"
    assert captured["authorization"] == "Bearer secret-token"


def test_roi_recognition_client_reports_http_error(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url,
            400,
            "Bad Request",
            hdrs=None,
            fp=FakeResponse({"error": "invalid_roi", "message": "bad roi"}),
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = RoiRecognitionServiceClient("http://127.0.0.1:9108")

    try:
        client.recognize({"roi_type": "meter"})
    except RuntimeError as exc:
        assert "invalid_roi" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError")


def test_roi_recognition_service_status_api_disabled_by_default(client, monkeypatch):
    monkeypatch.delenv("ROI_RECOGNITION_SERVICE_URL", raising=False)

    response = client.get("/api/roi-recognition-service/status")

    assert response.status_code == 200
    assert response.json()["configured"] is False
