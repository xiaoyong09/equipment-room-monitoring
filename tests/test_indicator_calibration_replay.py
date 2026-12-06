import cv2
import numpy as np

from backend.core.indicator_calibration import suggest_indicator_calibration
from backend.core.indicator_calibration_replay import replay_indicator_calibration
from backend.core.indicator_detector import detect_indicator_state


def _hsv_frame(hue, value=255, saturation=240, size=48):
    hsv = np.full((size, size, 3), (hue, saturation, value), dtype=np.uint8)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def _samples(on, off=None):
    return [{"observation_id": "on-sample", "image": on, "expected_state": "on"},
            {"observation_id": "off-sample", "image": np.full_like(on, 70) if off is None else off, "expected_state": "off"}]


def _runtime():
    return {"id": "lamp", "hsv_lower": [35, 60, 60], "hsv_upper": [95, 255, 255],
            "hsv_calibrated": False, "quality_min_brightness": 0, "quality_blur_threshold": 0,
            "quality_max_bright_ratio": 1, "brightness_min": 40}


def test_source_replay_checks_both_previous_states_and_exposure_variants():
    samples = _samples(_hsv_frame(60))
    proposal = suggest_indicator_calibration(samples)["proposal"]
    report = replay_indicator_calibration(samples, _runtime(), proposal)
    assert report["source_replay_passed"] is True
    assert report["before_passed"] == 0 and report["after_passed"] == 2
    assert report["robustness_passed"] is True
    assert report["robustness_total"] == 6
    assert report["robustness_failures"] == 0
    assert all(set(row["after"]) == {"on", "off"} for row in report["rows"])


def test_exposure_sensitivity_is_reported_separately_from_source_replay():
    samples = _samples(_hsv_frame(60, value=230))
    proposal = suggest_indicator_calibration(samples)["proposal"]
    report = replay_indicator_calibration(samples, _runtime(), proposal)
    assert report["source_replay_passed"] is True
    assert report["robustness_passed"] is False
    assert report["warnings"]
    assert any(item["variant"] == "exposure_90" and not item["passed"] for item in report["robustness"])


def test_proposal_that_cannot_reproduce_labelled_on_is_blocked():
    samples = _samples(_hsv_frame(60, value=200))
    fit = suggest_indicator_calibration(samples)
    assert fit["ready"] is True  # Parameter fit alone does not establish usability.
    report = replay_indicator_calibration(samples, _runtime(), fit["proposal"])
    assert report["source_replay_passed"] is False
    assert report["after_passed"] < report["sample_total"]


def test_quality_filter_is_preserved_in_replay():
    samples = _samples(_hsv_frame(60))
    report = replay_indicator_calibration(samples, {**_runtime(), "quality_blur_threshold": 20},
                                          suggest_indicator_calibration(samples)["proposal"])
    assert report["source_replay_passed"] is False
    assert report["rows"][0]["after"]["off"]["state"] == "unknown"


def test_captured_quality_failure_is_not_overridden_by_static_crop_replay():
    samples = _samples(_hsv_frame(60))
    samples[0]["capture_quality_ok"] = False
    report = replay_indicator_calibration(samples, _runtime(), suggest_indicator_calibration(samples)["proposal"])
    assert report["source_replay_passed"] is False
    assert report["rows"][0]["after"]["off"]["passed"] is True
    assert report["rows"][0]["after_passed"] is False


def test_red_across_hue_zero_stays_narrow_and_does_not_match_green():
    low, high = _hsv_frame(1), _hsv_frame(179)
    samples = _samples(low) + [{"observation_id": "red-high", "image": high, "expected_state": "on"}]
    fit = suggest_indicator_calibration(samples)
    assert fit["ready"] is True
    proposal = fit["proposal"]
    assert proposal["hsv_lower"][0] > proposal["hsv_upper"][0]
    report = replay_indicator_calibration(samples, _runtime(), proposal)
    assert report["source_replay_passed"] is True
    bounds = (tuple(proposal["hsv_lower"]), tuple(proposal["hsv_upper"]))
    assert detect_indicator_state(_hsv_frame(60), bounds, proposal["brightness_on_threshold"]) == "off"
    assert detect_indicator_state(high, bounds, proposal["brightness_on_threshold"]) == "on"


def test_active_region_ignores_bright_bezel_outside_the_lamp():
    on = np.full((80, 80, 3), 255, dtype=np.uint8)
    off = on.copy()
    yy, xx = np.ogrid[:80, :80]
    lamp = (xx - 39.5) ** 2 + (yy - 39.5) ** 2 < 33 ** 2
    on[lamp] = (0, 255, 0)
    off[lamp] = (40, 40, 40)
    samples = _samples(on, off)
    fit = suggest_indicator_calibration(samples)
    assert fit["ready"] is True
    runtime = {**_runtime(), "active_region_shape": "ellipse", "active_region_ratio": 0.8}
    assert replay_indicator_calibration(samples, runtime, fit["proposal"])["source_replay_passed"] is True


def test_mixed_colour_or_inseparable_labels_do_not_produce_a_ready_fit():
    mixed = _samples(_hsv_frame(60)) + [{"image": _hsv_frame(1), "expected_state": "on"}]
    assert suggest_indicator_calibration(mixed)["ready"] is False
    same = _samples(_hsv_frame(60, value=220), _hsv_frame(60, value=220))
    assert suggest_indicator_calibration(same)["ready"] is False


def test_margin_avoids_requiring_identical_brightness_to_the_fitting_image():
    samples = _samples(_hsv_frame(60, value=255))
    proposal = suggest_indicator_calibration(samples)["proposal"]
    assert proposal["brightness_on_threshold"] < 255
    bounds = (tuple(proposal["hsv_lower"]), tuple(proposal["hsv_upper"]))
    assert detect_indicator_state(_hsv_frame(60, value=240), bounds, proposal["brightness_on_threshold"]) == "on"
