"""Camera runtime configuration builders."""

from typing import Dict, List

from ..models.camera import (
    DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD,
    DEFAULT_WATER_LEAK_DIFF_THRESHOLD,
    normalize_detect_types,
    normalize_risk_profile,
    normalize_room_type,
)
from ..models.config import SystemConfig


class CameraRuntimeConfigBuilder:
    """Builds VideoProcessor-compatible config from a Camera aggregate."""

    def __init__(self, system_config: SystemConfig):
        self.system_config = system_config

    @staticmethod
    def build_indicator(indicator) -> Dict:
        return {
            "id": indicator.id,
            "name": indicator.name,
            "x": indicator.x,
            "y": indicator.y,
            "width": indicator.width,
            "height": indicator.height,
            "enabled": indicator.enabled,
            "hsv_lower": list(indicator.hsv_lower),
            "hsv_upper": list(indicator.hsv_upper),
            "brightness_min": indicator.brightness_min,
            "brightness_on_threshold": getattr(indicator, "brightness_on_threshold", None),
            "brightness_off_threshold": getattr(indicator, "brightness_off_threshold", None),
            "hsv_calibrated": getattr(indicator, "hsv_calibrated", False),
            "active_region_shape": getattr(indicator, "active_region_shape", "ellipse"),
            "active_region_ratio": getattr(indicator, "active_region_ratio", 0.8),
            "blink_window_frames": getattr(indicator, "blink_window_frames", 15),
            "abnormal_confirmation_frames": getattr(indicator, "abnormal_confirmation_frames", 3),
            "quality_min_brightness": getattr(indicator, "quality_min_brightness", 10.0),
            "quality_max_bright_ratio": getattr(indicator, "quality_max_bright_ratio", 0.6),
            "quality_blur_threshold": getattr(indicator, "quality_blur_threshold", 20.0),
            "min_roi_width_px": getattr(indicator, "min_roi_width_px", 0),
            "min_roi_height_px": getattr(indicator, "min_roi_height_px", 0),
            "closeup_required": getattr(indicator, "closeup_required", False),
            "dedicated_closeup_camera_id": getattr(indicator, "dedicated_closeup_camera_id", ""),
            "motion_suppression_threshold": getattr(indicator, "motion_suppression_threshold", None),
            "occlusion_edge_density_threshold": getattr(indicator, "occlusion_edge_density_threshold", None),
            "blink_enabled": indicator.blink_enabled,
            "blink_min_hz": indicator.blink_min_hz,
            "blink_max_hz": indicator.blink_max_hz,
            "threshold_min": indicator.threshold_min,
            "threshold_max": indicator.threshold_max,
            "on_meaning": indicator.on_meaning,
            "off_meaning": indicator.off_meaning,
            "blink_meaning": indicator.blink_meaning,
            "normal_state": indicator.normal_state,
            "alarm_severity": indicator.alarm_severity,
            "alarm_rules": [dict(rule) for rule in (getattr(indicator, "alarm_rules", []) or []) if isinstance(rule, dict)],
        }

    @staticmethod
    def build_meter(meter) -> Dict:
        return {
            "id": meter.id,
            "name": meter.name,
            "x": meter.x,
            "y": meter.y,
            "width": meter.width,
            "height": meter.height,
            "meter_type": meter.meter_type,
            "enabled": meter.enabled,
            "scale_min": meter.scale_min,
            "scale_max": meter.scale_max,
            "threshold_min": meter.threshold_min,
            "threshold_max": meter.threshold_max,
            "unit": meter.unit,
            "center_x": meter.center_x,
            "center_y": meter.center_y,
            "dial_radius": getattr(meter, "dial_radius", None),
            "angle_min": meter.angle_min,
            "angle_max": meter.angle_max,
            "normal_min": meter.normal_min,
            "normal_max": meter.normal_max,
            "warning_min": meter.warning_min,
            "warning_max": meter.warning_max,
            "needle_hsv_lower": list(meter.needle_hsv_lower),
            "needle_hsv_upper": list(meter.needle_hsv_upper),
            "pointer_backend": getattr(meter, "pointer_backend", "legacy_farthest_point"),
            "pointer_min_confidence": getattr(meter, "pointer_min_confidence", 0.6),
            "panel_detection_profile": getattr(meter, "panel_detection_profile", ""),
            "scale_calibration_enabled": getattr(meter, "scale_calibration_enabled", False),
            "scale_calibration_mode": getattr(meter, "scale_calibration_mode", "major"),
            "scale_major_divisions": getattr(meter, "scale_major_divisions", 0),
            "scale_minor_per_major": getattr(meter, "scale_minor_per_major", 0),
            "scale_value_per_major": getattr(meter, "scale_value_per_major", 0.0),
            "angle_calibration_points": [dict(point) for point in getattr(meter, "angle_calibration_points", [])],
            "angle_calibration_origin": getattr(meter, "angle_calibration_origin", None),
            "angle_calibration_outside_policy": getattr(meter, "angle_calibration_outside_policy", "clamp"),
            "display_precision": meter.display_precision,
            "digital_decimal_places": getattr(meter, "digital_decimal_places", 0),
            "digital_scale": getattr(meter, "digital_scale", 1.0),
            "digital_offset": getattr(meter, "digital_offset", 0.0),
            "digital_polarity": getattr(meter, "digital_polarity", "auto"),
            "digital_min_digits": getattr(meter, "digital_min_digits", 0),
            "digital_max_digits": getattr(meter, "digital_max_digits", 0),
            "digital_value_min": getattr(meter, "digital_value_min", None),
            "digital_value_max": getattr(meter, "digital_value_max", None),
            "digital_require_decimal_point": getattr(meter, "digital_require_decimal_point", False),
            "digital_forbid_decimal_point": getattr(meter, "digital_forbid_decimal_point", False),
            "digital_forbidden_patterns": list(getattr(meter, "digital_forbidden_patterns", []) or []),
            "digital_display_crop_required": getattr(meter, "digital_display_crop_required", True),
            "digital_display_crop_x": getattr(meter, "digital_display_crop_x", 0.0),
            "digital_display_crop_y": getattr(meter, "digital_display_crop_y", 0.0),
            "digital_display_crop_width": getattr(meter, "digital_display_crop_width", 1.0),
            "digital_display_crop_height": getattr(meter, "digital_display_crop_height", 1.0),
            "meter_max_delta": getattr(meter, "meter_max_delta", None),
            "meter_max_change_ratio": getattr(meter, "meter_max_change_ratio", None),
            "meter_mad_multiplier": getattr(meter, "meter_mad_multiplier", None),
            "meter_mad_min_delta": getattr(meter, "meter_mad_min_delta", None),
            "meter_stability_window": getattr(meter, "meter_stability_window", 5),
            "meter_hold_last_good_frames": getattr(meter, "meter_hold_last_good_frames", 3),
            "perspective_points": [dict(point) for point in getattr(meter, "perspective_points", []) if isinstance(point, dict)],
            "min_roi_width_px": getattr(meter, "min_roi_width_px", 0),
            "min_roi_height_px": getattr(meter, "min_roi_height_px", 0),
            "closeup_required": getattr(meter, "closeup_required", False),
            "dedicated_closeup_camera_id": getattr(meter, "dedicated_closeup_camera_id", ""),
            "motion_suppression_threshold": getattr(meter, "motion_suppression_threshold", None),
            "occlusion_edge_density_threshold": getattr(meter, "occlusion_edge_density_threshold", None),
            "ocr_enabled": getattr(meter, "ocr_enabled", False),
            "ocr_backend": getattr(meter, "ocr_backend", "opencv_digit"),
            "ocr_min_confidence": getattr(meter, "ocr_min_confidence", 0.75),
            "ocr_digits_only": getattr(meter, "ocr_digits_only", True),
            "ocr_command": getattr(meter, "ocr_command", ""),
            "ocr_timeout_seconds": getattr(meter, "ocr_timeout_seconds", 8.0),
            "sub_displays": [
                dict(item)
                for item in (getattr(meter, "sub_displays", []) or [])
                if isinstance(item, dict)
            ],
            "digital_meter_template_id": getattr(meter, "digital_meter_template_id", ""),
            "field_text_only": getattr(meter, "field_text_only", False),
            "alarm_rules": [dict(rule) for rule in (getattr(meter, "alarm_rules", []) or []) if isinstance(rule, dict)],
        }

    @staticmethod
    def build_switch(switch) -> Dict:
        return {
            "id": switch.id,
            "name": switch.name,
            "x": switch.x,
            "y": switch.y,
            "width": switch.width,
            "height": switch.height,
            "enabled": switch.enabled,
            "switch_type": switch.switch_type,
            "detect_mode": switch.detect_mode,
            "center_x": switch.center_x,
            "center_y": switch.center_y,
            "angle_min": switch.angle_min,
            "angle_max": switch.angle_max,
            "states": [dict(state) for state in switch.states],
            "normal_state": switch.normal_state,
            "alarm_severity": switch.alarm_severity,
            "label_hint": switch.label_hint,
            "min_confidence": getattr(switch, "min_confidence", None),
            "min_confidence_margin": getattr(switch, "min_confidence_margin", None),
            "state_hold_seconds": getattr(switch, "state_hold_seconds", 0.0),
            "state_confirmation_window": getattr(switch, "state_confirmation_window", 5),
            "state_confirmation_required": getattr(switch, "state_confirmation_required", 3),
            "electrical_sensor_id": getattr(switch, "electrical_sensor_id", ""),
            "electrical_state_map": dict(getattr(switch, "electrical_state_map", {}) or {}),
            "electrical_preferred": getattr(switch, "electrical_preferred", True),
            "motion_suppression_threshold": getattr(switch, "motion_suppression_threshold", None),
            "occlusion_edge_density_threshold": getattr(switch, "occlusion_edge_density_threshold", None),
            "alarm_rules": [dict(rule) for rule in (getattr(switch, "alarm_rules", []) or []) if isinstance(rule, dict)],
        }

    @staticmethod
    def build_water_leak_roi(roi) -> Dict:
        config = dict(getattr(roi, "config", {}) or {})
        return {
            "id": roi.id,
            "name": roi.name,
            "x": roi.x,
            "y": roi.y,
            "width": roi.width,
            "height": roi.height,
            "enabled": roi.enabled,
            "config": config,
            "diff_threshold": int(config.get("diff_threshold", DEFAULT_WATER_LEAK_DIFF_THRESHOLD) or DEFAULT_WATER_LEAK_DIFF_THRESHOLD),
            "change_ratio_threshold": float(
                config.get("change_ratio_threshold", DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD)
                or DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD
            ),
            "alarm_severity": str(config.get("alarm_severity", "warning") or "warning"),
            "baseline_image_path": str(config.get("baseline_image_path", "") or "").strip(),
            "baseline_captured_at": str(config.get("baseline_captured_at", "") or "").strip(),
        }

    def build(self, camera) -> Dict:
        config = {
            "model_path": self.system_config.model_path,
            "fire_smoke_model_path": getattr(self.system_config, "fire_smoke_model_path", ""),
            "use_gpu": self.system_config.use_gpu,
            "analyze_interval": camera.config.analyze_interval,
            "fast_interval": camera.config.fast_interval,
            "motion_trigger_interval": camera.config.fast_interval,
            "confidence_threshold": camera.config.confidence_threshold,
            "motion_threshold": camera.config.motion_threshold,
            "use_roi": camera.config.use_roi and len(camera.rois) > 0,
            "use_sub_stream": camera.config.use_sub_stream,
            "detect_types": normalize_detect_types(camera.config.detect_types),
            "room_type": normalize_room_type(getattr(camera.config, "room_type", "")),
            "risk_profile": normalize_risk_profile(getattr(camera.config, "risk_profile", "")),
            "scene_name": getattr(camera.config, "scene_name", ""),
            "cabinet_name": getattr(camera.config, "cabinet_name", ""),
            "primary_task": getattr(camera.config, "primary_task", ""),
            "cabinet_template_category": getattr(camera.config, "cabinet_template_category", ""),
            "scene_notes": getattr(camera.config, "scene_notes", ""),
            "critical_mode": getattr(camera.config, "critical_mode", False),
            "target_alarm_latency_seconds": getattr(camera.config, "target_alarm_latency_seconds", 3.0),
            "fire_confirmation_frames": getattr(camera.config, "fire_confirmation_frames", 3),
            "smoke_confirmation_frames": getattr(camera.config, "smoke_confirmation_frames", 3),
            "water_confirmation_frames": getattr(camera.config, "water_confirmation_frames", 2),
            "intrusion_confirmation_frames": getattr(camera.config, "intrusion_confirmation_frames", 2),
            "indicator_confirmation_frames": getattr(camera.config, "indicator_confirmation_frames", 3),
            "meter_confirmation_frames": getattr(camera.config, "meter_confirmation_frames", 3),
            "recovery_confirmation_frames": getattr(camera.config, "recovery_confirmation_frames", 3),
            "fire_confirmation_window": getattr(camera.config, "fire_confirmation_window", 5),
            "smoke_confirmation_window": getattr(camera.config, "smoke_confirmation_window", 5),
            "intrusion_confirmation_window": getattr(camera.config, "intrusion_confirmation_window", 5),
            "indicator_confirmation_window": getattr(camera.config, "indicator_confirmation_window", 5),
            "meter_confirmation_window": getattr(camera.config, "meter_confirmation_window", 5),
            "fire_recovery_frames": getattr(camera.config, "fire_recovery_frames", 3),
            "smoke_recovery_frames": getattr(camera.config, "smoke_recovery_frames", 5),
            "water_recovery_frames": getattr(camera.config, "water_recovery_frames", 5),
            "intrusion_recovery_frames": getattr(camera.config, "intrusion_recovery_frames", 3),
            "indicator_recovery_frames": getattr(camera.config, "indicator_recovery_frames", 3),
            "meter_recovery_frames": getattr(camera.config, "meter_recovery_frames", 3),
            "water_required_duration_seconds": getattr(camera.config, "water_required_duration_seconds", 5.0),
            "fire_expansion_ratio": getattr(camera.config, "fire_expansion_ratio", 0.1),
            "smoke_temporal_change_ratio": getattr(camera.config, "smoke_temporal_change_ratio", 0.05),
            "enable_roi_diagnostics": getattr(camera.config, "enable_roi_diagnostics", False),
            "fire_min_area_ratio": getattr(camera.config, "fire_min_area_ratio", 0.0),
            "smoke_min_area_ratio": getattr(camera.config, "smoke_min_area_ratio", 0.0),
            "roi_dark_threshold": getattr(camera.config, "roi_dark_threshold", 10.0),
            "roi_bright_threshold": getattr(camera.config, "roi_bright_threshold", 245.0),
            "roi_blur_threshold": getattr(camera.config, "roi_blur_threshold", 0.0),
            "roi_quality_failure_frames": getattr(camera.config, "roi_quality_failure_frames", 3),
            "roi_motion_suppression_threshold": getattr(camera.config, "roi_motion_suppression_threshold", 0.0),
            "roi_occlusion_edge_density_threshold": getattr(camera.config, "roi_occlusion_edge_density_threshold", 0.0),
            "fire_smoke_exclusion_masks": list(getattr(camera.config, "fire_smoke_exclusion_masks", []) or []),
            "fire_smoke_day_night_profiles": dict(getattr(camera.config, "fire_smoke_day_night_profiles", {}) or {}),
            "indicators": [self.build_indicator(i) for i in camera.indicators],
            "meters": [self.build_meter(m) for m in camera.meters],
            "switches": [self.build_switch(s) for s in getattr(camera, "switches", [])],
            "water_leak_rois": [
                self.build_water_leak_roi(r)
                for r in camera.rois
                if getattr(r, "type", "") == "water_leak" and getattr(r, "enabled", True)
            ],
        }

        detection_roi = next((r for r in camera.rois if r.type == "detection"), None)
        if detection_roi:
            config["roi_x1"] = detection_roi.x
            config["roi_y1"] = detection_roi.y
            config["roi_x2"] = detection_roi.x + detection_roi.width
            config["roi_y2"] = detection_roi.y + detection_roi.height

        return config
