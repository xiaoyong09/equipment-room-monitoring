"""Validate the optional dial quadrilateral before applying a homography."""

import math


def validate_meter_perspective(config):
    points = config.get("perspective_points")
    if points is None or points == []:
        return
    message = "仪表透视区域须填写 ROI 内按左上、右上、右下、左下顺序排列的四个角点；不得交叉、重合或超出范围。"
    if not isinstance(points, list) or len(points) != 4:
        raise ValueError(message)
    try:
        values = []
        for point in points:
            pair = []
            for key in ("x", "y"):
                raw = point[key]
                if isinstance(raw, bool) or raw is None or str(raw).strip() == "":
                    raise ValueError(message)
                number = float(raw)
                if not math.isfinite(number):
                    raise ValueError(message)
                pair.append(number)
            values.append(pair)
        normalized = all(0 <= x <= 1 and 0 <= y <= 1 for x, y in values)
        width, height = (1.0, 1.0) if normalized else (float(config["width"]), float(config["height"]))
        if not all(math.isfinite(v) and v > 0 for v in (width, height)):
            raise ValueError(message)
        relative = [(x / width, y / height) for x, y in values]
        if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in relative):
            raise ValueError(message)
        for index in range(4):
            a, b, c = (relative[(index + step) % 4] for step in range(3))
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if cross <= 1e-8:
                raise ValueError(message)
    except (TypeError, KeyError, OverflowError, ValueError):
        raise ValueError(message) from None
