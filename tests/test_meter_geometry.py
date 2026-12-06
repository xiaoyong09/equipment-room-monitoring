from copy import deepcopy

import numpy as np
import cv2
import pytest

import main
from backend.core.meter_geometry import validate_meter_perspective
from backend.core.video_processor import ProcessorConfig, VideoProcessor


VALID = [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": 1}, {"x": 0, "y": 1}]
INVALID = [VALID[:3], [VALID[0]] * 4, [VALID[i] for i in (0, 2, 1, 3)],
           [{"x": -1, "y": 0}, *VALID[1:]], [{"x": None, "y": 0}, *VALID[1:]],
           [{"x": "nan", "y": 0}, *VALID[1:]], [{"x": True, "y": 0}, *VALID[1:]],
           [{"x": 0, "y": 0}, {"x": 200, "y": 0}, {"x": 200, "y": 200}, {"x": 0, "y": 200}]]


@pytest.mark.parametrize("points", INVALID)
def test_invalid_perspective_is_rejected(points):
    with pytest.raises(ValueError, match="透视区域"):
        validate_meter_perspective({"width": 100, "height": 100, "perspective_points": points})


def test_valid_pixel_and_normalized_corners_rectify_identically():
    frame = np.arange(100 * 80 * 3, dtype=np.uint8).reshape((80, 100, 3))
    pixels = [{"x": p["x"] * 100, "y": p["y"] * 80} for p in VALID]
    outputs = []
    for points in (VALID, pixels):
        config = {"width": 100, "height": 80, "perspective_points": points}
        validate_meter_perspective(config)
        rectified, corrected, _ = VideoProcessor._apply_meter_perspective(frame, config)
        assert corrected and rectified.shape == (80, 80, 3)
        outputs.append(rectified)
    assert np.array_equal(*outputs)


def test_bad_perspective_returns_unavailable_without_using_held_reading(monkeypatch):
    meter = {"id": "dial", "width": 100, "height": 100, "meter_type": "analog", "perspective_points": INVALID[2],
             "alarm_rules": [{"id": "missing", "condition": "unavailable"}]}
    detector = VideoProcessor(ProcessorConfig(meters=[meter], detect_types=[], meter_confirmation_frames=1))
    detector._meter_last_good["dial"] = {"value": 99}
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args: pytest.fail("invalid geometry reached recognizer"))
    result = detector._evaluate_indicator_meter(np.full((100, 100, 3), 80, dtype=np.uint8))[0]
    assert result["value"] is None and result["state"] == "unavailable"
    assert result["alarm_category"] == "recognition_unavailable" and result["confirmed"]
    assert "透视区域" in result["diagnostic_message"]


def test_real_synthetic_pointer_remains_consistent_after_uniform_geometry_resize():
    frame = np.full((480, 640, 3), 200, dtype=np.uint8)
    cv2.circle(frame, (210, 170), 40, (40, 40, 40), 1)
    cv2.line(frame, (210, 170), (227, 141), (0, 0, 220), 3)
    readings = []
    for factor in (1, 2):
        meter = {"id": "dial", "x": 160 * factor, "y": 120 * factor,
                 "width": 100 * factor, "height": 100 * factor,
                 "center_x": 210 * factor, "center_y": 170 * factor, "dial_radius": 40 * factor,
                 "meter_type": "analog", "angle_min": 0, "angle_max": 180, "scale_min": 0, "scale_max": 10,
                 "pointer_backend": "line_pointer", "pointer_min_confidence": 0.6,
                 "needle_hsv_lower": [0, 80, 80], "needle_hsv_upper": [10, 255, 255], "perspective_points": VALID}
        detector = VideoProcessor(ProcessorConfig(meters=[meter], detect_types=[]))
        result = detector._evaluate_indicator_meter(cv2.resize(frame, None, fx=factor, fy=factor))[0]
        assert result["value"] is not None and result["perspective_corrected"]
        readings.append(result["value"])
    # This is synthetic resize consistency, not an onsite accuracy tolerance.
    assert abs(readings[0] - readings[1]) < 0.15


def test_api_rejects_bad_geometry_without_replacing_saved_meter_or_preview(client):
    camera = main.camera_service.create_camera(name="geometry", ip="192.0.2.42")
    meter = {"id": "dial", "x": 0, "y": 0, "width": 100, "height": 100, "meter_type": "analog", "perspective_points": VALID}
    assert client.post(f"/api/cameras/{camera.id}/meters", json=[meter]).status_code == 200
    before = main.camera_service.get_camera(camera.id).to_dict()
    invalid = {**meter, "perspective_points": INVALID[2]}
    response = client.post(f"/api/cameras/{camera.id}/meters", json=[invalid])
    assert response.status_code == 400 and "透视区域" in response.json()["detail"]
    assert main.camera_service.get_camera(camera.id).to_dict() == before
    assert client.post(f"/api/cameras/{camera.id}/roi-preview", json={"meters": [invalid]}).status_code == 400
    assert main.camera_service.get_roi_preview(camera.id) is None
    template = {"id": "geometry", "name": "geometry", "source_image": {"width": 400, "height": 400},
                "meters": [{**deepcopy(meter), "box_ratio": {"x": 0, "y": 0, "width": 0.25, "height": 0.25}}]}
    assert client.post("/api/cabinet-roi-templates", json=template).status_code == 200
    template["meters"][0]["perspective_points"] = INVALID[2]
    assert client.post("/api/cabinet-roi-templates", json=template).status_code == 400
    stored = client.get("/api/cabinet-roi-templates").json()["items"][0]
    assert stored["meters"][0]["perspective_points"] == VALID
