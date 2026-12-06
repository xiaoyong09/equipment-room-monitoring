"""Conservative pointer-angle fitting from human-labelled, frozen samples."""

import math
from statistics import median


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def validate_meter_sample_mapping(config):
    policy = config.get("angle_calibration_outside_policy") or "clamp"
    if policy not in {"clamp", "unavailable"}:
        raise ValueError("超出标定区间策略无效")
    origin = config.get("angle_calibration_origin")
    if origin is not None and (_number(origin) is None or not 0 <= float(origin) < 360):
        raise ValueError("标定角度原点必须是 0 到 360 之间的有限数值（不含 360）")
    if policy != "unavailable":
        return
    points = config.get("angle_calibration_points") or []
    if config.get("meter_type", "analog") != "analog" or not isinstance(points, list) or len(points) < 2:
        raise ValueError("实测区间保护需要指针表及至少两个角度标定点")
    pairs = [(_number(point.get("angle")), _number(point.get("value")))
             if isinstance(point, dict) else (None, None) for point in points]
    lower, upper = _number(config.get("scale_min", 0)), _number(config.get("scale_max", 100))
    if lower is None or upper is None or upper <= lower or any(a is None or v is None for a, v in pairs):
        raise ValueError("标定角度、读数及量程必须是有效有限数值")
    pairs.sort()
    if any(not lower <= v <= upper for _, v in pairs):
        raise ValueError("标定读数必须位于量程内")
    deltas = [r[1] - l[1] for l, r in zip(pairs, pairs[1:])]
    if not (all(d > 0 for d in deltas) or all(d < 0 for d in deltas)) or any(r[0] <= l[0] for l, r in zip(pairs, pairs[1:])):
        raise ValueError("标定角度必须互异且读数严格单调")
    if pairs[-1][0] - pairs[0][0] >= 360 or (origin is not None and not float(origin) <= pairs[0][0] <= pairs[-1][0] < float(origin) + 360):
        raise ValueError("实测标定点必须位于同一圈的有效角度区间内")
    if origin is None and (pairs[0][0] < 0 or pairs[-1][0] >= 360):
        raise ValueError("跨 0° 的实测标定需要角度展开原点，请重新生成样本标定建议")


def suggest_meter_sample_calibration(records, *, scale_min, scale_max, minimum_confidence=0.6):
    lower, upper = _number(scale_min), _number(scale_max)
    if lower is None or upper is None or upper <= lower:
        raise ValueError("请先保存有效仪表量程")
    groups = {}
    excluded = []
    for record in records:
        reading, review = record.get("result") or {}, record.get("review") or {}
        value = _number(review.get("actual_value"))
        angle = _number(reading.get("pointer_angle"))
        confidence = _number(reading.get("pointer_confidence"))
        eligible = (reading.get("quality_ok") is True and value is not None and lower <= value <= upper
                    and angle is not None and confidence is not None and minimum_confidence <= confidence <= 1
                    and reading.get("state") in {"normal", "low", "high"}
                    and not reading.get("pointer_rejected_reason"))
        # A confidently detected needle beyond an earlier fitted interval is
        # useful for extending calibration, though it cannot pass verification.
        if reading.get("pointer_rejected_reason") == "outside_calibration_range":
            eligible = (reading.get("quality_ok") is True and value is not None and lower <= value <= upper
                        and angle is not None and confidence is not None and minimum_confidence <= confidence <= 1)
        if not eligible:
            excluded.append(record["id"])
            continue
        groups.setdefault(value, []).append((angle % 360, record["id"]))
    if len(groups) < 3:
        raise ValueError("至少需要 3 个不同人工读数，且各样本指针置信度达标；不可判读或低置信度样本不能用于角度标定")
    values = sorted(groups)
    coverage = (values[-1] - values[0]) / (upper - lower)
    if coverage < 0.2:
        raise ValueError("实际读数覆盖不足量程的 20%，请补充不同负载工况的样本")
    angles = []
    source_ids = []
    for value in values:
        group = groups[value]
        reference = group[0][0]
        local = [reference + ((angle - reference + 180) % 360 - 180) for angle, _ in group]
        if max(local) - min(local) > 5:
            raise ValueError("相同人工读数的指针角度差超过 5°，请先检查表心、反光及指针识别")
        angle = median(local) % 360
        if angles:
            delta = (angle - angles[-1] + 180) % 360 - 180
            if abs(delta) < 1 or abs(delta) >= 175:
                raise ValueError("相邻读数的指针角度过近或存在方向歧义，请增加中间读数样本")
            angle = angles[-1] + delta
        angles.append(angle)
        source_ids.extend(item[1] for item in group)
    changes = [right - left for left, right in zip(angles, angles[1:])]
    if not (all(change > 0 for change in changes) or all(change < 0 for change in changes)):
        raise ValueError("指针角度与人工读数不单调，请检查点位或人工标注，不能生成建议")
    span = max(angles) - min(angles)
    if not 10 <= span <= 330:
        raise ValueError("实测角度跨度应在 10° 到 330° 之间，请补充可靠样本")
    origin = round(min(angles) % 360, 6) % 360
    shift = origin - min(angles)
    points = sorted([{"angle": round(angle + shift, 6), "value": value}
                     for angle, value in zip(angles, values)], key=lambda point: point["angle"])
    return {
        "proposal": {"angle_calibration_points": points, "angle_calibration_origin": origin,
                     "angle_calibration_outside_policy": "unavailable", "scale_calibration_enabled": False},
        "source_observation_ids": source_ids, "excluded_observation_ids": excluded,
        "observed_value_min": values[0], "observed_value_max": values[-1],
        "scale_coverage_ratio": round(coverage, 4), "angle_span_degrees": round(span, 4),
        "minimum_pointer_confidence": minimum_confidence,
        "scope": "仅在实测读数区间内分段插值；拟合样本不代表独立精度验收，区间外返回不可判读。",
    }
