"""Read-only projection of ROI results whose successful processing has stopped."""

from copy import deepcopy
import math


ROI_RESULT_MAX_AGE_SECONDS = 15.0


def project_roi_freshness(result, age_seconds=None, *, unavailable_reason=""):
    projected = deepcopy(result)
    valid_age = not isinstance(age_seconds, bool) and isinstance(age_seconds, (int, float)) and math.isfinite(age_seconds) and age_seconds >= 0
    fresh = valid_age and age_seconds <= ROI_RESULT_MAX_AGE_SECONDS and not unavailable_reason
    freshness = "fresh" if fresh else unavailable_reason or ("stale" if valid_age else "unverified")
    projected.update(roi_freshness=freshness,
                     roi_result_age_seconds=round(age_seconds, 3) if valid_age else None,
                     roi_result_max_age_seconds=ROI_RESULT_MAX_AGE_SECONDS)
    if fresh:
        return projected
    diagnostic = ("分析实例未运行，缓存结果不能代表当前状态。" if unavailable_reason == "inactive"
                  else "无法确认该识别结果的更新时间，请等待新的分析结果。" if not valid_age
                  else "ROI 识别结果超过 15 秒未更新，请检查视频连接和分析进程；旧结果不能代表当前设备状态。")
    for key in ("matched_rule", "rule_id", "rule_name", "rule_message", "rule_condition", "alarm_category",
                "meter_reference_value", "meter_last_good_value", "meter_rejected_value", "meter_instant_value",
                "pointer_angle", "pointer_confidence", "pointer_tip_x", "pointer_tip_y"):
        projected.pop(key, None)
    projected.update(value=None, display_value="", adjusted_value=None, raw_value=None, raw_text="", ocr_text="",
                     fields={}, text_value="", state="stale", state_label="结果已失效", operational_status="stale",
                     recognition_available=False, is_abnormal=False, confirmed=False, confirmation_count=0,
                     duration_confirmed=False, abnormal_duration_seconds=0, severity="warning", quality_ok=False,
                     quality_status="stale", quality_score=None, diagnostic_message=diagnostic)
    if projected.get("roi_type") == "meter":
        projected["meter_status"] = "unavailable"
    return projected
