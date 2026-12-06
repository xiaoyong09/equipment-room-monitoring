import numpy as np

from backend.core.audio_anomaly import (
    build_baseline_profile,
    classify_audio_score,
    extract_audio_features,
    score_features_against_baseline,
)


def test_extract_audio_features_returns_stable_time_and_frequency_metrics():
    sample_rate = 16000
    t = np.arange(sample_rate, dtype=np.float32) / sample_rate
    samples = 0.5 * np.sin(2 * np.pi * 120 * t)

    features = extract_audio_features(samples, sample_rate=sample_rate)

    assert 0.30 < features["rms"] < 0.40
    assert 0.49 < features["peak"] < 0.51
    assert 0.0 < features["zero_crossing_rate"] < 0.05
    assert features["low_band_ratio"] > features["mid_band_ratio"]
    assert features["spectral_centroid_hz"] < 300


def test_baseline_profile_scores_normal_low_and_abnormal_high():
    rows = [
        {"rms": 0.20, "peak": 0.40, "zero_crossing_rate": 0.05, "high_band_ratio": 0.10},
        {"rms": 0.21, "peak": 0.41, "zero_crossing_rate": 0.052, "high_band_ratio": 0.11},
        {"rms": 0.19, "peak": 0.39, "zero_crossing_rate": 0.048, "high_band_ratio": 0.09},
        {"rms": 0.205, "peak": 0.405, "zero_crossing_rate": 0.051, "high_band_ratio": 0.105},
    ]

    profile = build_baseline_profile(rows, threshold_sigma=2.0, min_samples=3)
    normal_score = score_features_against_baseline(rows[0], profile)
    abnormal_score = score_features_against_baseline(
        {"rms": 0.45, "peak": 0.90, "zero_crossing_rate": 0.20, "high_band_ratio": 0.55},
        profile,
    )

    assert profile["status"] == "ready"
    assert profile["sample_count"] == 4
    assert normal_score < profile["warning_threshold"]
    assert abnormal_score > profile["critical_threshold"]
    assert classify_audio_score(normal_score, profile["warning_threshold"], profile["critical_threshold"]) == "normal"
    assert classify_audio_score(abnormal_score, profile["warning_threshold"], profile["critical_threshold"]) == "critical"


def test_baseline_profile_marks_too_few_samples_not_ready():
    profile = build_baseline_profile([{"rms": 0.2, "peak": 0.4}], min_samples=3)

    assert profile["status"] == "failed"
    assert profile["quality"]["ready"] is False
    assert "min_samples" in profile["quality"]["reasons"]


def test_baseline_profile_uses_mad_to_resist_anomalous_training_samples():
    rows = [
        {"rms": 0.20, "peak": 0.40},
        {"rms": 0.21, "peak": 0.41},
        {"rms": 0.19, "peak": 0.39},
        {"rms": 0.205, "peak": 0.405},
        {"rms": 1.00, "peak": 1.00},
    ]

    profile = build_baseline_profile(rows, threshold_sigma=3.0, min_samples=3)

    assert profile["estimator"] == "median_mad"
    assert profile["features"]["rms"]["median"] == 0.205
    assert profile["features"]["rms"]["robust_std"] < profile["features"]["rms"]["std"]
    assert score_features_against_baseline({"rms": 1.0, "peak": 1.0}, profile) > profile["critical_threshold"]
