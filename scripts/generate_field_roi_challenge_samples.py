from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
IMAGE_ROOT = PROJECT_ROOT / "samples" / "field-roi" / "images"
SEGMENT_MAP = {
    "0": "abcefd",
    "1": "bc",
    "2": "abged",
    "3": "abgcd",
    "4": "fgbc",
    "5": "afgcd",
    "6": "afgecd",
    "7": "abc",
    "8": "abcdefg",
    "9": "abfgcd",
}


def _read_image(name: str):
    path = IMAGE_ROOT / name
    image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(path)
    return image


def _write_image(name: str, image) -> None:
    path = IMAGE_ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    success, encoded = cv2.imencode(".png", image)
    if not success:
        raise RuntimeError(f"Failed to encode image: {path}")
    try:
        encoded.tofile(path)
    except OSError as exc:
        raise RuntimeError(f"Failed to write image: {path}") from exc
    if not path.exists():
        raise RuntimeError(f"Failed to write image: {path}")


def build_indicator_low_light():
    image = _read_image("indicator_on.png")
    return cv2.convertScaleAbs(image, alpha=0.6, beta=0)


def build_indicator_glare():
    image = _read_image("indicator_on.png")
    cv2.circle(image, (70, 25), 12, (255, 255, 255), -1)
    return image


def build_indicator_occlusion():
    image = _read_image("indicator_on.png")
    cv2.rectangle(image, (10, 10), (40, 86), (0, 0, 0), -1)
    return image


def build_meter_low_light():
    image = _read_image("meter_mid.png")
    return cv2.convertScaleAbs(image, alpha=0.5, beta=0)


def build_meter_glare():
    image = _read_image("meter_mid.png")
    cv2.circle(image, (150, 70), 22, (255, 255, 255), -1)
    return image


def build_meter_blue_pointer():
    size = 220
    center = (size // 2, size // 2)
    radius = 85
    frame = np.full((size, size, 3), 255, dtype=np.uint8)
    cv2.circle(frame, center, radius, (40, 40, 40), 3)
    cv2.circle(frame, center, 5, (40, 40, 40), -1)
    radians = np.deg2rad(45.0)
    end_point = (
        int(center[0] + np.cos(radians) * (radius - 12)),
        int(center[1] - np.sin(radians) * (radius - 12)),
    )
    cv2.line(frame, center, end_point, (255, 0, 0), 4)
    return frame


def build_digital_meter_image(text: str, foreground=(0, 255, 80), background=(0, 0, 0)):
    digit_width = 32
    digit_height = 58
    gap = 8
    margin = 10
    width = margin * 2 + sum(10 if char == "." else digit_width for char in text) + gap * (len(text) - 1)
    frame = np.full((digit_height + margin * 2, width, 3), background, dtype=np.uint8)
    x = margin

    def draw_segment(offset_x: int, segment: str) -> None:
        segment_rects = {
            "a": (offset_x + 6, margin + 0, offset_x + digit_width - 6, margin + 6),
            "b": (offset_x + digit_width - 6, margin + 5, offset_x + digit_width, margin + digit_height // 2 - 2),
            "c": (offset_x + digit_width - 6, margin + digit_height // 2 + 2, offset_x + digit_width, margin + digit_height - 5),
            "d": (offset_x + 6, margin + digit_height - 6, offset_x + digit_width - 6, margin + digit_height),
            "e": (offset_x, margin + digit_height // 2 + 2, offset_x + 6, margin + digit_height - 5),
            "f": (offset_x, margin + 5, offset_x + 6, margin + digit_height // 2 - 2),
            "g": (offset_x + 6, margin + digit_height // 2 - 3, offset_x + digit_width - 6, margin + digit_height // 2 + 3),
        }
        x1, y1, x2, y2 = segment_rects[segment]
        cv2.rectangle(frame, (x1, y1), (x2, y2), foreground, -1)

    for char in text:
        if char == ".":
            cv2.circle(frame, (x + 4, margin + digit_height - 4), 3, foreground, -1)
            x += 10 + gap
            continue
        for segment in SEGMENT_MAP[char]:
            draw_segment(x, segment)
        x += digit_width + gap

    return frame


def build_switch_occlusion():
    image = _read_image("switch_auto.png")
    cv2.rectangle(image, (50, 0), (80, 35), (0, 0, 0), -1)
    return image


def build_switch_glare():
    image = _read_image("switch_auto.png")
    cv2.circle(image, (80, 80), 6, (255, 255, 255), -1)
    return image


def build_switch_label_nearby():
    image = _read_image("switch_auto.png")
    cv2.putText(image, "AUTO", (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (30, 30, 30), 1, cv2.LINE_AA)
    cv2.putText(image, "MAN", (4, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (30, 30, 30), 1, cv2.LINE_AA)
    return image


def build_water_shadow():
    image = _read_image("water_baseline.png")
    cv2.rectangle(image, (0, 0), (128, 10), (90, 90, 90), -1)
    return image


def build_water_baseline_low_light():
    image = _read_image("water_baseline.png")
    return cv2.convertScaleAbs(image, alpha=0.5, beta=0)


def build_water_dry_low_light():
    image = _read_image("water_dry.png")
    return cv2.convertScaleAbs(image, alpha=0.5, beta=0)


def build_water_baseline_glare():
    image = _read_image("water_baseline.png")
    cv2.circle(image, (64, 15), 16, (255, 255, 255), -1)
    return image


def build_water_wet_glare():
    image = _read_image("water_wet.png")
    cv2.circle(image, (64, 15), 16, (255, 255, 255), -1)
    return image


def main() -> int:
    outputs = {
        "indicator_on_low_light.png": build_indicator_low_light(),
        "indicator_on_glare.png": build_indicator_glare(),
        "indicator_on_occlusion.png": build_indicator_occlusion(),
        "meter_mid_low_light.png": build_meter_low_light(),
        "meter_mid_glare.png": build_meter_glare(),
        "meter_mid_blue_pointer.png": build_meter_blue_pointer(),
        "meter_digital_1234.png": build_digital_meter_image("1234"),
        "meter_digital_decimal_98_7.png": build_digital_meter_image("98.7"),
        "switch_auto_occlusion.png": build_switch_occlusion(),
        "switch_auto_glare.png": build_switch_glare(),
        "switch_auto_label_nearby.png": build_switch_label_nearby(),
        "water_dry_shadow.png": build_water_shadow(),
        "water_baseline_low_light.png": build_water_baseline_low_light(),
        "water_dry_low_light.png": build_water_dry_low_light(),
        "water_baseline_glare.png": build_water_baseline_glare(),
        "water_wet_glare.png": build_water_wet_glare(),
    }
    for name, image in outputs.items():
        _write_image(name, image)
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
