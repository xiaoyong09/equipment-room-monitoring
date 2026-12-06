import numpy as np
import cv2
import base64
import json
import pytest

from backend.core.indicator_calibration import (
    IndicatorCalibrationStore,
    decode_indicator_samples,
    suggest_indicator_calibration,
)


def test_indicator_calibration_proposes_hysteresis_from_labelled_samples():
    on = np.full((12, 12, 3), (0, 255, 0), dtype=np.uint8)
    off = np.full((12, 12, 3), (5, 20, 5), dtype=np.uint8)

    result = suggest_indicator_calibration(
        [{"image": on, "expected_state": "on"}, {"image": off, "expected_state": "off"}]
    )

    assert result["ready"] is True
    assert result["approval_required"] is True
    proposal = result["proposal"]
    assert proposal["brightness_on_threshold"] > proposal["brightness_off_threshold"]
    assert len(proposal["hsv_lower"]) == 3


def test_indicator_calibration_refuses_unlabelled_or_incomplete_samples():
    result = suggest_indicator_calibration(
        [{"image": np.zeros((4, 4, 3), dtype=np.uint8), "expected_state": "on"}]
    )

    assert result["ready"] is False
    assert result["approval_required"] is True


def test_indicator_calibration_decodes_roi_and_requires_replay_approval(tmp_path):
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    frame[5:15, 5:15] = (0, 255, 0)
    ok, encoded = cv2.imencode(".png", frame)
    assert ok
    samples = decode_indicator_samples(
        [{"image_base64": base64.b64encode(encoded.tobytes()).decode("ascii"), "expected_state": "on"}],
        roi={"x": 5, "y": 5, "width": 10, "height": 10},
    )
    assert samples[0]["image"].shape[:2] == (10, 10)

    store = IndicatorCalibrationStore(tmp_path / "proposals")
    result = {
        "ready": True,
        "sample_count": 2,
        "on_sample_count": 1,
        "off_sample_count": 1,
        "proposal": {"hsv_lower": [1, 2, 3], "hsv_upper": [4, 5, 6], "brightness_on_threshold": 120, "brightness_off_threshold": 80},
    }
    proposal = store.create("cam-a", "led-a", "operator", result)
    with pytest.raises(ValueError):
        store.approve(proposal["proposal_id"], "approver", {"sample_total": 2, "before_pass_rate": 0.9, "after_pass_rate": 0.97, "report_path": str(tmp_path / "missing.json")})
    replay = tmp_path / "replay.json"
    replay.write_text(json.dumps({"ready": True}), encoding="utf-8")
    approved = store.approve(proposal["proposal_id"], "approver", {"sample_total": 2, "before_pass_rate": 0.98, "after_pass_rate": 0.99, "report_path": str(replay)})
    assert approved["status"] == "approved"
    assert store.mark_applied(proposal["proposal_id"])["status"] == "applied"
