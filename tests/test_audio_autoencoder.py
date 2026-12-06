import numpy as np

from backend.core.audio_autoencoder import (
    extract_log_mel_windows,
    score_windows_with_autoencoder,
    train_linear_autoencoder,
)


def make_tone(sample_rate=16000, seconds=4, frequency=120, amplitude=0.2):
    timeline = np.arange(sample_rate * seconds, dtype=np.float32) / sample_rate
    return amplitude * np.sin(2 * np.pi * frequency * timeline)


def test_log_mel_windows_are_fixed_shape_and_finite():
    windows = extract_log_mel_windows(make_tone(seconds=2), sample_rate=16000)

    assert windows.ndim == 3
    assert windows.shape[1:] == (64, 64)
    assert windows.shape[0] >= 2
    assert np.isfinite(windows).all()


def test_linear_autoencoder_scores_known_normal_lower_than_different_sound():
    normal = extract_log_mel_windows(make_tone(seconds=5, frequency=120), sample_rate=16000)
    abnormal = extract_log_mel_windows(make_tone(seconds=2, frequency=2200, amplitude=0.5), sample_rate=16000)

    model = train_linear_autoencoder(normal, latent_dim=3, threshold_sigma=2.0, min_samples=3)
    normal_scores = score_windows_with_autoencoder(normal, model)
    abnormal_scores = score_windows_with_autoencoder(abnormal, model)

    assert model["status"] == "ready"
    assert model["model_kind"] == "numpy_linear_autoencoder"
    assert model["input_shape"] == [64, 64]
    assert float(np.median(normal_scores)) < model["warning_threshold"]
    assert float(np.max(abnormal_scores)) > model["warning_threshold"]


def test_linear_autoencoder_keeps_thresholds_and_scores_field_readable_for_clean_offline_samples():
    normal = np.concatenate(
        [
            make_tone(seconds=2, frequency=120, amplitude=0.2),
            make_tone(seconds=2, frequency=125, amplitude=0.2),
        ]
    )
    abnormal = make_tone(seconds=2, frequency=2400, amplitude=0.5)

    normal_windows = extract_log_mel_windows(normal, sample_rate=16000)
    abnormal_windows = extract_log_mel_windows(abnormal, sample_rate=16000)

    model = train_linear_autoencoder(normal_windows, latent_dim=4, threshold_sigma=2.0, min_samples=3)
    abnormal_scores = score_windows_with_autoencoder(abnormal_windows, model)

    assert model["status"] == "ready"
    assert model["warning_threshold"] >= 0.05
    assert model["critical_threshold"] >= 0.1
    assert float(np.max(abnormal_scores)) < 100
