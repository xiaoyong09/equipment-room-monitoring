"""Log-Mel feature windows and lightweight linear autoencoder scoring."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import numpy as np


EPSILON = 1e-9
MIN_AUTOENCODER_WARNING_THRESHOLD = 0.05
MIN_AUTOENCODER_CRITICAL_THRESHOLD = 0.1


def extract_log_mel_windows(
    samples,
    *,
    sample_rate: int = 16000,
    mel_bins: int = 64,
    frame_count: int = 64,
    n_fft: int = 512,
    window_seconds: float = 0.64,
    stride_seconds: float = 0.64,
) -> np.ndarray:
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if audio.size == 0:
        return np.empty((0, int(mel_bins), int(frame_count)), dtype=np.float32)
    sample_rate = max(1, int(sample_rate or 16000))
    mel_bins = max(8, int(mel_bins or 64))
    frame_count = max(8, int(frame_count or 64))
    n_fft = max(64, int(n_fft or 512))
    segment_size = max(n_fft, int(sample_rate * max(0.1, float(window_seconds or 0.64))))
    stride_size = max(1, int(sample_rate * max(0.1, float(stride_seconds or window_seconds or 0.64))))
    if audio.size < segment_size:
        audio = np.pad(audio, (0, segment_size - audio.size))

    filters = _mel_filterbank(sample_rate=sample_rate, n_fft=n_fft, mel_bins=mel_bins)
    windows = []
    for start in range(0, audio.size - segment_size + 1, stride_size):
        segment = audio[start : start + segment_size]
        windows.append(_log_mel_image(segment, filters, n_fft=n_fft, frame_count=frame_count))
    if not windows:
        windows.append(_log_mel_image(audio[:segment_size], filters, n_fft=n_fft, frame_count=frame_count))
    return np.asarray(windows, dtype=np.float32)


def train_linear_autoencoder(
    windows: np.ndarray,
    *,
    latent_dim: int = 8,
    threshold_sigma: float = 3.0,
    min_samples: int = 5,
) -> Dict[str, Any]:
    data = _flatten_windows(windows)
    if data.shape[0] < int(min_samples):
        return {
            "status": "failed",
            "model_kind": "numpy_linear_autoencoder",
            "quality": {"ready": False, "reasons": ["min_samples"]},
            "sample_count": int(data.shape[0]),
            "input_shape": list(np.asarray(windows).shape[1:]) if np.asarray(windows).ndim >= 3 else [64, 64],
        }

    feature_mean = np.mean(data, axis=0)
    feature_std = np.maximum(np.std(data, axis=0), EPSILON)
    normalized = (data - feature_mean) / feature_std
    latent_dim = max(1, min(int(latent_dim or 8), normalized.shape[0], normalized.shape[1]))
    _, _, vt = np.linalg.svd(normalized, full_matrices=False)
    components = vt[:latent_dim].astype(np.float32)
    model = {
        "status": "ready",
        "model_kind": "numpy_linear_autoencoder",
        "quality": {"ready": True, "reasons": []},
        "sample_count": int(data.shape[0]),
        "input_shape": list(np.asarray(windows).shape[1:]),
        "latent_dim": int(latent_dim),
        "feature_mean": feature_mean.astype(np.float32),
        "feature_std": feature_std.astype(np.float32),
        "components": components,
        "threshold_sigma": float(threshold_sigma),
    }
    scores = score_windows_with_autoencoder(windows, model)
    score_mean = float(np.mean(scores)) if scores.size else 0.0
    score_std = float(np.std(scores)) if scores.size else 0.0
    warning = max(
        score_mean + float(threshold_sigma) * score_std,
        MIN_AUTOENCODER_WARNING_THRESHOLD,
    )
    critical = max(
        score_mean + (float(threshold_sigma) + 2.0) * score_std,
        warning * 1.5,
        warning + EPSILON,
        MIN_AUTOENCODER_CRITICAL_THRESHOLD,
    )
    model.update(
        {
            "score_mean": score_mean,
            "score_std": score_std,
            "warning_threshold": float(warning),
            "critical_threshold": float(critical),
        }
    )
    return model


def score_windows_with_autoencoder(windows: np.ndarray, model: Dict[str, Any]) -> np.ndarray:
    data = _flatten_windows(windows)
    if data.size == 0:
        return np.asarray([], dtype=np.float64)
    mean = np.asarray(model["feature_mean"], dtype=np.float32)
    std = np.maximum(np.asarray(model["feature_std"], dtype=np.float32), EPSILON)
    components = np.asarray(model["components"], dtype=np.float32)
    normalized = (data - mean) / std
    encoded = normalized @ components.T
    reconstructed = encoded @ components
    raw_error = np.mean(np.square(normalized - reconstructed), axis=1)
    return np.log1p(raw_error).astype(np.float32)


def save_autoencoder_model(model: Dict[str, Any], path: str | Path) -> Dict[str, Any]:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        target,
        feature_mean=np.asarray(model["feature_mean"], dtype=np.float32),
        feature_std=np.asarray(model["feature_std"], dtype=np.float32),
        components=np.asarray(model["components"], dtype=np.float32),
        input_shape=np.asarray(model.get("input_shape", [64, 64]), dtype=np.int32),
    )
    return _profile_from_model(model, target)


def load_autoencoder_model(path: str | Path, profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    loaded = np.load(Path(path), allow_pickle=False)
    model = {
        "status": "ready",
        "model_kind": "numpy_linear_autoencoder",
        "feature_mean": loaded["feature_mean"],
        "feature_std": loaded["feature_std"],
        "components": loaded["components"],
        "input_shape": [int(value) for value in loaded["input_shape"].tolist()],
    }
    if profile:
        for key in (
            "sample_count",
            "latent_dim",
            "threshold_sigma",
            "score_mean",
            "score_std",
            "warning_threshold",
            "critical_threshold",
        ):
            if key in profile:
                model[key] = profile[key]
    return model


def _profile_from_model(model: Dict[str, Any], path: Path) -> Dict[str, Any]:
    return {
        "status": str(model.get("status") or "failed"),
        "model_kind": "numpy_linear_autoencoder",
        "model_path": str(path),
        "onnx_model_path": "",
        "runtime": "numpy",
        "input_shape": list(model.get("input_shape") or [64, 64]),
        "latent_dim": int(model.get("latent_dim") or 0),
        "sample_count": int(model.get("sample_count") or 0),
        "threshold_sigma": float(model.get("threshold_sigma") or 3.0),
        "score_mean": float(model.get("score_mean") or 0.0),
        "score_std": float(model.get("score_std") or 0.0),
        "warning_threshold": float(model.get("warning_threshold") or 0.0),
        "critical_threshold": float(model.get("critical_threshold") or 0.0),
        "quality": dict(model.get("quality") or {"ready": model.get("status") == "ready", "reasons": []}),
    }


def _flatten_windows(windows: np.ndarray) -> np.ndarray:
    values = np.asarray(windows, dtype=np.float32)
    if values.ndim == 2:
        values = values.reshape(1, values.shape[0], values.shape[1])
    if values.ndim != 3:
        raise ValueError("log-mel windows must have shape (n, mel_bins, frame_count)")
    return values.reshape(values.shape[0], -1)


def _log_mel_image(segment: np.ndarray, filters: np.ndarray, *, n_fft: int, frame_count: int) -> np.ndarray:
    segment = np.asarray(segment, dtype=np.float32).reshape(-1)
    segment = segment - float(np.mean(segment))
    frame_starts = np.linspace(0, max(0, segment.size - n_fft), int(frame_count)).astype(np.int32)
    hanning = np.hanning(n_fft).astype(np.float32)
    frames = []
    for start in frame_starts:
        frame = segment[start : start + n_fft]
        if frame.size < n_fft:
            frame = np.pad(frame, (0, n_fft - frame.size))
        spectrum = np.square(np.abs(np.fft.rfft(frame * hanning)))
        frames.append(np.log1p(filters @ spectrum))
    return np.asarray(frames, dtype=np.float32).T


def _mel_filterbank(*, sample_rate: int, n_fft: int, mel_bins: int) -> np.ndarray:
    freq_count = n_fft // 2 + 1
    max_hz = sample_rate / 2.0
    mel_points = np.linspace(_hz_to_mel(0.0), _hz_to_mel(max_hz), mel_bins + 2)
    hz_points = _mel_to_hz(mel_points)
    bin_points = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)
    bin_points = np.clip(bin_points, 0, freq_count - 1)
    filters = np.zeros((mel_bins, freq_count), dtype=np.float32)
    for idx in range(mel_bins):
        left, center, right = bin_points[idx], bin_points[idx + 1], bin_points[idx + 2]
        if center <= left:
            center = min(left + 1, freq_count - 1)
        if right <= center:
            right = min(center + 1, freq_count - 1)
        if center > left:
            filters[idx, left:center] = (np.arange(left, center) - left) / max(center - left, 1)
        if right > center:
            filters[idx, center:right] = (right - np.arange(center, right)) / max(right - center, 1)
    return filters


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel):
    return 700.0 * (np.power(10.0, np.asarray(mel) / 2595.0) - 1.0)
