import subprocess
import sys
import wave
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_generate_audio_samples_script_creates_offline_wav_fixtures(tmp_path):
    output_dir = tmp_path / "audio-samples"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/generate_audio_offline_samples.py",
            "--output-dir",
            str(output_dir),
            "--seconds",
            "1",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    expected_files = [
        output_dir / "normal_motor_120hz.wav",
        output_dir / "normal_motor_125hz.wav",
        output_dir / "abnormal_high_frequency_2400hz.wav",
    ]
    for wav_path in expected_files:
        assert wav_path.exists()
        with wave.open(str(wav_path), "rb") as wav:
            assert wav.getframerate() == 16000
            assert wav.getnchannels() == 1
            assert wav.getsampwidth() == 2
            assert wav.getnframes() == 16000

    assert "normal_motor_120hz.wav" in result.stdout
