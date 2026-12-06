"""Lightweight audio anomaly features and baseline scoring."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

import numpy as np


EPSILON = 1e-9


def _as_float_array(samples: Iterable[float]) -> np.ndarray:
    values = np.asarray(list(samples) if not isinstance(samples, np.ndarray) else samples, dtype=np.float32)
    return values.reshape(-1)


def extract_audio_features(samples: Iterable[float], sample_rate: int = 16000) -> Dict[str, float]:
    audio = _as_float_array(samples)
    if audio.size == 0:
        return {
            "rms": 0.0,
            "peak": 0.0,
            "clipping_ratio": 0.0,
            "crest_factor": 0.0,
            "zero_crossing_rate": 0.0,
            "spectral_centroid_hz": 0.0,
            "spectral_rolloff_85_hz": 0.0,
            "low_band_ratio": 0.0,
            "mid_band_ratio": 0.0,
            "high_band_ratio": 0.0,
        }

    clipping_ratio = float(np.mean(np.abs(audio) >= 0.99))
    audio = audio - float(np.mean(audio))
    abs_audio = np.abs(audio)
    rms = float(np.sqrt(np.mean(np.square(audio))))
    peak = float(np.max(abs_audio))
    crest_factor = float(peak / max(rms, EPSILON))
    zero_crossings = np.count_nonzero(np.diff(np.signbit(audio)))
    zero_crossing_rate = float(zero_crossings / max(audio.size - 1, 1))

    window = np.hanning(audio.size).astype(np.float32)
    spectrum = np.square(np.abs(np.fft.rfft(audio * window)))
    freqs = np.fft.rfftfreq(audio.size, d=1.0 / float(sample_rate))
    total_energy = float(np.sum(spectrum))
    if total_energy <= EPSILON:
        spectral_centroid = 0.0
        spectral_rolloff = 0.0
        low_ratio = 0.0
        mid_ratio = 0.0
        high_ratio = 0.0
    else:
        spectral_centroid = float(np.sum(freqs * spectrum) / total_energy)
        cumulative = np.cumsum(spectrum)
        rolloff_index = int(np.searchsorted(cumulative, total_energy * 0.85, side="left"))
        spectral_rolloff = float(freqs[min(rolloff_index, freqs.size - 1)])
        low_ratio = _band_ratio(freqs, spectrum, total_energy, 0.0, 300.0)
        mid_ratio = _band_ratio(freqs, spectrum, total_energy, 300.0, 3400.0)
        high_ratio = _band_ratio(freqs, spectrum, total_energy, 3400.0, float(sample_rate) / 2.0)

    return {
        "rms": rms,
        "peak": peak,
        "clipping_ratio": clipping_ratio,
        "crest_factor": crest_factor,
        "zero_crossing_rate": zero_crossing_rate,
        "spectral_centroid_hz": spectral_centroid,
        "spectral_rolloff_85_hz": spectral_rolloff,
        "low_band_ratio": low_ratio,
        "mid_band_ratio": mid_ratio,
        "high_band_ratio": high_ratio,
    }


def _band_ratio(freqs: np.ndarray, spectrum: np.ndarray, total_energy: float, low_hz: float, high_hz: float) -> float:
    mask = (freqs >= low_hz) & (freqs < high_hz)
    if not np.any(mask):
        return 0.0
    return float(np.sum(spectrum[mask]) / max(total_energy, EPSILON))


def _numeric_feature_keys(rows: List[Dict[str, Any]]) -> List[str]:
    keys = set()
    for row in rows:
        for key, value in (row or {}).items():
            if isinstance(value, bool):
                continue
            try:
                float(value)
            except (TypeError, ValueError):
                continue
            keys.add(str(key))
    return sorted(keys)


def build_baseline_profile(
    feature_rows: Iterable[Dict[str, Any]],
    *,
    threshold_sigma: float = 3.0,
    min_samples: int = 5,
    min_rms: float = 1e-5,
) -> Dict[str, Any]:
    rows = [dict(row or {}) for row in feature_rows]
    feature_keys = _numeric_feature_keys(rows)
    quality = {
        "ready": True,
        "reasons": [],
    }
    if len(rows) < int(min_samples):
        quality["ready"] = False
        quality["reasons"].append("min_samples")
    if not feature_keys:
        quality["ready"] = False
        quality["reasons"].append("no_numeric_features")

    stats: Dict[str, Dict[str, float]] = {}
    for key in feature_keys:
        values = np.asarray([float(row[key]) for row in rows if key in row and row[key] is not None], dtype=np.float64)
        if values.size == 0:
            continue
        mean = float(np.mean(values))
        std = float(np.std(values))
        median = float(np.median(values))
        mad = float(np.median(np.abs(values - median)))
        stats[key] = {
            "mean": mean,
            "std": max(std, abs(mean) * 0.01, EPSILON),
            "median": median,
            "mad": mad,
            "robust_std": max(mad * 1.4826, abs(median) * 0.01, EPSILON),
        }

    if "rms" in stats and stats["rms"]["mean"] < min_rms:
        quality["ready"] = False
        quality["reasons"].append("low_signal")

    profile: Dict[str, Any] = {
        "status": "ready" if quality["ready"] else "failed",
        "sample_count": len(rows),
        "feature_keys": list(stats.keys()),
        "features": stats,
        "threshold_sigma": float(threshold_sigma),
        "estimator": "median_mad",
        "quality": quality,
    }

    if not stats:
        profile["warning_threshold"] = None
        profile["critical_threshold"] = None
        return profile

    baseline_scores = np.asarray([score_features_against_baseline(row, profile) for row in rows], dtype=np.float64)
    score_mean = float(np.mean(baseline_scores)) if baseline_scores.size else 0.0
    score_std = float(np.std(baseline_scores)) if baseline_scores.size else 0.0
    score_median = float(np.median(baseline_scores)) if baseline_scores.size else 0.0
    score_mad = float(np.median(np.abs(baseline_scores - score_median))) if baseline_scores.size else 0.0
    score_robust_std = max(score_mad * 1.4826, score_median * 0.05, EPSILON)
    warning_threshold = max(score_median + float(threshold_sigma) * score_robust_std, 2.0)
    critical_threshold = max(score_median + (float(threshold_sigma) + 2.0) * score_robust_std, warning_threshold + 1.0)
    profile.update(
        {
            "score_mean": score_mean,
            "score_std": score_std,
            "score_median": score_median,
            "score_mad": score_mad,
            "score_robust_std": score_robust_std,
            "warning_threshold": float(warning_threshold),
            "critical_threshold": float(critical_threshold),
        }
    )
    return profile


def score_features_against_baseline(features: Dict[str, Any], baseline_profile: Dict[str, Any]) -> float:
    stats = dict((baseline_profile or {}).get("features") or {})
    z_scores = []
    for key, stat in stats.items():
        if key not in features:
            continue
        try:
            value = float(features[key])
        except (TypeError, ValueError):
            continue
        mean = float(stat.get("median", stat.get("mean", 0.0)))
        std = max(float(stat.get("robust_std", stat.get("std", EPSILON))), EPSILON)
        z_scores.append((value - mean) / std)
    if not z_scores:
        return 0.0
    return float(np.sqrt(np.mean(np.square(z_scores))))


def classify_audio_score(score: float, warning_threshold: Any = None, critical_threshold: Any = None) -> str:
    value = float(score or 0.0)
    warning = float(warning_threshold) if warning_threshold is not None else None
    critical = float(critical_threshold) if critical_threshold is not None else None
    if critical is not None and value >= critical:
        return "critical"
    if warning is not None and value >= warning:
        return "warning"
    return "normal"
