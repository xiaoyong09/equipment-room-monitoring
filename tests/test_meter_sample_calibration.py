import math

import pytest

from backend.core.meter_sample_calibration import suggest_meter_sample_calibration, validate_meter_sample_mapping
from backend.core.meter_detector import _map_angle_to_value_from_config


def records(pairs):
    return [{"id": f"sample-{index}", "result": {"pointer_angle": angle, "pointer_confidence": 0.9,
              "quality_ok": True, "state": "normal"}, "review": {"actual_value": value}}
            for index, (angle, value) in enumerate(pairs)]


def test_nonuniform_mapping_covers_only_observed_interval():
    result = suggest_meter_sample_calibration(records([(40, 2), (100, 4.5), (160, 8)]), scale_min=0, scale_max=10)
    config = {"meter_type": "analog", "scale_min": 0, "scale_max": 10, **result["proposal"]}
    validate_meter_sample_mapping(config)
    assert _map_angle_to_value_from_config(130, config)[0] == pytest.approx(6.25)
    assert _map_angle_to_value_from_config(10, config) == (None, "outside_calibration_range")
    assert result["scale_coverage_ratio"] == 0.6
    assert result["observed_value_min"] == 2 and result["observed_value_max"] == 8


@pytest.mark.parametrize("pairs,query,expected", [
    ([(350, 0), (30, 5), (90, 10)], 10, 2.5),
    ([(90, 0), (30, 5), (350, 10)], 10, 7.5),
    ([(180, 0), (130, 5), (90, 10)], 110, 7.5),
])
def test_wrapped_and_reverse_scales(pairs, query, expected):
    fit = suggest_meter_sample_calibration(records(pairs), scale_min=0, scale_max=10)
    config = {"scale_min": 0, "scale_max": 10, **fit["proposal"]}
    validate_meter_sample_mapping(config)
    assert _map_angle_to_value_from_config(query, config)[0] == pytest.approx(expected)
    assert _map_angle_to_value_from_config(240, config)[0] is None


@pytest.mark.parametrize("pairs", [
    [(40, 1), (80, 2)],  # Not enough distinct readings.
    [(40, 1), (80, 1.1), (120, 1.2)],  # Narrow operating range.
    [(40, 1), (80, 4), (60, 8)],  # Non-monotonic pairing.
    [(40, 1), (40.2, 4), (120, 8)],  # Angle ambiguity.
    [(40, 1), (220, 4), (240, 8)],  # Direction ambiguity.
    [(40, 1), (46, 1), (80, 4), (120, 8)],  # Repeated-value needle instability.
])
def test_ambiguous_or_insufficient_samples_rejected(pairs):
    with pytest.raises(ValueError):
        suggest_meter_sample_calibration(records(pairs), scale_min=0, scale_max=10)


def test_low_quality_or_low_confidence_samples_are_excluded():
    samples = records([(40, 2), (100, 4.5), (160, 8), (170, 9), (180, 10)])
    samples[3]["result"]["pointer_confidence"] = 0.2
    samples[4]["result"]["quality_ok"] = False
    fit = suggest_meter_sample_calibration(samples, scale_min=0, scale_max=10)
    assert fit["source_observation_ids"] == ["sample-0", "sample-1", "sample-2"]
    assert fit["excluded_observation_ids"] == ["sample-3", "sample-4"]


def test_confident_outside_interval_reading_can_extend_calibration():
    samples = records([(40, 2), (100, 4.5), (160, 8)])
    samples[2]["result"].update(state="unavailable", pointer_rejected_reason="outside_calibration_range")
    fit = suggest_meter_sample_calibration(samples, scale_min=0, scale_max=10)
    assert len(fit["source_observation_ids"]) == 3


@pytest.mark.parametrize("patch", [
    {"angle_calibration_origin": math.nan}, {"angle_calibration_origin": 360},
    {"angle_calibration_outside_policy": "guess"}, {"angle_calibration_points": []},
    {"angle_calibration_points": [{"angle": 0, "value": 0}, {"angle": 0, "value": 10}]},
    {"angle_calibration_points": [{"angle": 0, "value": 0}, {"angle": 20, "value": 11}]},
    {"angle_calibration_points": [{"angle": 0, "value": 0}, {"angle": 20, "value": math.inf}]},
    {"angle_calibration_origin": None, "angle_calibration_points": [{"angle": -10, "value": 0}, {"angle": 30, "value": 10}]},
])
def test_invalid_bounded_mapping_rejected(patch):
    config = {"meter_type": "analog", "scale_min": 0, "scale_max": 10,
              "angle_calibration_origin": 0, "angle_calibration_outside_policy": "unavailable",
              "angle_calibration_points": [{"angle": 0, "value": 0}, {"angle": 90, "value": 10}], **patch}
    with pytest.raises(ValueError):
        validate_meter_sample_mapping(config)
