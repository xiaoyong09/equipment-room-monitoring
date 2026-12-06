from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import wave


SAMPLE_RATE = 16000


def build_samples(seconds: int, *, frequency: float, amplitude: float, harmonic: float = 0.04) -> bytes:
    frame_count = SAMPLE_RATE * max(1, int(seconds or 1))
    values = []
    for index in range(frame_count):
        t = index / SAMPLE_RATE
        value = amplitude * math.sin(2.0 * math.pi * frequency * t)
        value += harmonic * math.sin(2.0 * math.pi * frequency * 2.0 * t)
        value = max(-0.95, min(0.95, value))
        values.append(int(value * 32767))
    return b"".join(int(value).to_bytes(2, byteorder="little", signed=True) for value in values)


def write_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)


def generate_samples(output_dir: Path, *, seconds: int) -> list[dict]:
    specs = [
        ("normal_motor_120hz.wav", 120.0, 0.20, "normal"),
        ("normal_motor_125hz.wav", 125.0, 0.21, "normal"),
        ("abnormal_high_frequency_2400hz.wav", 2400.0, 0.60, "abnormal"),
    ]
    results = []
    for filename, frequency, amplitude, label in specs:
        path = output_dir / filename
        write_wav(path, build_samples(seconds, frequency=frequency, amplitude=amplitude))
        results.append(
            {
                "path": str(path),
                "label": label,
                "sample_rate": SAMPLE_RATE,
                "channels": 1,
                "sample_width_bytes": 2,
                "seconds": max(1, int(seconds or 1)),
                "frequency_hz": frequency,
            }
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate offline WAV fixtures for audio anomaly development.")
    parser.add_argument("--output-dir", default="samples/audio-offline", help="Directory for generated WAV samples.")
    parser.add_argument("--seconds", type=int, default=3, help="Length of each generated sample.")
    args = parser.parse_args()

    samples = generate_samples(Path(args.output_dir), seconds=args.seconds)
    print(json.dumps({"samples": samples}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
