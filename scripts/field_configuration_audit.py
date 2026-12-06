"""Audit field-only calibration and configuration evidence without inventing values."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.config import SystemConfig
from backend.services.database import DatabaseService


REPORT_JSON_FILENAME = "field-configuration-audit.json"
REPORT_MARKDOWN_FILENAME = "field-configuration-audit.md"
EVIDENCE_MANIFEST_SCHEMA = "field-evidence-manifest.v1"
ROI_COVERAGE_CLASSES = ("normal", "abnormal", "glare_or_occlusion", "low_light")
FIRE_SMOKE_NEGATIVE_CATEGORIES = (
    "reflection",
    "lighting",
    "steam",
    "passing_person",
    "compression_noise",
    "low_light",
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _configured(value: Any) -> bool:
    return value not in (None, "", [], {})


def _item(item_id: str, asset_type: str, asset_id: str, label: str, missing: list[str]) -> dict:
    return {
        "id": item_id,
        "asset_type": asset_type,
        "asset_id": asset_id,
        "label": label,
        "status": "pass" if not missing else "external_required",
        "missing": missing,
    }


def _is_test_fixture(*values: Any) -> bool:
    text = " ".join(str(value or "") for value in values).lower()
    return any(token in text for token in ("site-e2e", "e2e", "fixture", "test-fixture"))


def _exclude_test_items(items: list[dict]) -> list[dict]:
    for item in items:
        item["status"] = "excluded"
        item["exclusion_reason"] = "non_field_test_fixture"
    return items


def _load_evidence_manifest(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict) or payload.get("schema_version") != EVIDENCE_MANIFEST_SCHEMA:
        return {}
    return payload


def _field_file(entry: Any, manifest_path: Path, *, path_key: str = "path") -> bool:
    if not isinstance(entry, dict):
        return False
    source = str(entry.get("source") or "").strip().lower()
    value = str(entry.get(path_key) or "").strip()
    if source not in {"field", "field_capture"} or not value:
        return False
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = manifest_path.parent / candidate
    return candidate.is_file() and candidate.stat().st_size > 0


def _roi_evidence_missing(
    manifest: dict,
    manifest_path: Path,
    *,
    camera_id: str,
    roi_type: str,
    roi_id: str,
) -> list[str]:
    if not manifest:
        return ["field_evidence_manifest"]
    record = next(
        (
            item
            for item in list(manifest.get("roi_evidence") or [])
            if isinstance(item, dict)
            and str(item.get("camera_id") or "") == camera_id
            and str(item.get("roi_type") or "").strip().lower() == roi_type
            and str(item.get("roi_id") or "") == roi_id
        ),
        None,
    )
    if not record:
        return ["field_evidence_record"]
    missing = []
    samples = list(record.get("samples") or [])
    for coverage_class in ROI_COVERAGE_CLASSES:
        sample = next(
            (
                item
                for item in samples
                if isinstance(item, dict)
                and str(item.get("coverage_class") or "").strip().lower() == coverage_class
                and _field_file(item, manifest_path)
            ),
            None,
        )
        if not sample:
            missing.append(f"sample_coverage:{coverage_class}")
    if not _field_file({"source": "field", "path": record.get("replay_report_path")}, manifest_path):
        missing.append("replay_report")
    approval = record.get("approval") if isinstance(record.get("approval"), dict) else {}
    if not _field_file({"source": "field", "path": approval.get("record_path")}, manifest_path):
        missing.append("approval_record")
    if str(approval.get("decision") or "").strip().lower() != "approved":
        missing.append("approval_decision")
    if not str(approval.get("approved_by") or "").strip() or not str(approval.get("approved_at") or "").strip():
        missing.append("approval_metadata")
    if roi_type == "meter":
        acceptance = record.get("meter_acceptance") if isinstance(record.get("meter_acceptance"), dict) else {}
        if not bool(acceptance.get("perspective_correction")):
            missing.append("meter_acceptance:perspective_correction")
        if not bool(acceptance.get("geometry_calibrated")):
            missing.append("meter_acceptance:geometry_calibrated")
        if not bool(acceptance.get("mad_stability_filter")):
            missing.append("meter_acceptance:mad_stability_filter")
        if not str(acceptance.get("closeup_camera_recommendation") or "").strip():
            missing.append("meter_acceptance:closeup_camera_recommendation")
    return missing


def _fire_smoke_evidence_missing(manifest: dict, manifest_path: Path, camera_id: str) -> list[str]:
    if not manifest:
        return ["field_evidence_manifest"]
    library = next(
        (
            item
            for item in list(manifest.get("camera_negative_libraries") or [])
            if isinstance(item, dict) and str(item.get("camera_id") or "") == camera_id
        ),
        None,
    )
    if not library:
        return ["fire_smoke_negative_library"]
    samples = list(library.get("samples") or [])
    return [
        f"fire_smoke_negative:{category}"
        for category in FIRE_SMOKE_NEGATIVE_CATEGORIES
        if not any(
            isinstance(item, dict)
            and str(item.get("category") or "").strip().lower() == category
            and _field_file(item, manifest_path)
            for item in samples
        )
    ]


def _audit_camera(camera: Any, evidence_manifest: dict, evidence_manifest_path: Path) -> list[dict]:
    items: list[dict] = []
    camera_id = str(camera.id)
    config = camera.config
    detect_types = {str(item).strip().lower() for item in list(getattr(config, "detect_types", []) or [])}
    if detect_types & {"fire", "smoke"}:
        missing = []
        if not bool(getattr(config, "enable_roi_diagnostics", False)):
            missing.append("enable_roi_diagnostics")
        if "fire" in detect_types and float(getattr(config, "fire_min_area_ratio", 0.0) or 0.0) <= 0:
            missing.append("fire_min_area_ratio")
        if "smoke" in detect_types and float(getattr(config, "smoke_min_area_ratio", 0.0) or 0.0) <= 0:
            missing.append("smoke_min_area_ratio")
        day_night_profiles = getattr(config, "fire_smoke_day_night_profiles", {})
        if not isinstance(day_night_profiles, dict) or not bool(day_night_profiles.get("enabled")):
            missing.append("fire_smoke_day_night_profiles")
        elif not isinstance(day_night_profiles.get("day"), dict) or not isinstance(day_night_profiles.get("night"), dict):
            missing.append("valid_fire_smoke_day_night_profiles")
        missing.extend(_fire_smoke_evidence_missing(evidence_manifest, evidence_manifest_path, camera_id))
        items.append(_item(f"camera:{camera_id}:fire-smoke", "camera", camera_id, camera.name, missing))

    for indicator in [item for item in camera.indicators if item.enabled]:
        missing = []
        if not bool(indicator.hsv_calibrated):
            missing.append("hsv_calibrated")
        if indicator.brightness_on_threshold is None or indicator.brightness_off_threshold is None:
            missing.append("brightness_on_threshold/brightness_off_threshold")
        elif float(indicator.brightness_on_threshold) <= float(indicator.brightness_off_threshold):
            missing.append("valid_brightness_hysteresis")
        if not bool(indicator.blink_enabled):
            missing.append("blink_enabled")
        elif float(indicator.blink_min_hz or 0.0) <= 0 or float(indicator.blink_max_hz or 0.0) < float(indicator.blink_min_hz or 0.0):
            missing.append("blink_min_hz/blink_max_hz")
        missing.extend(_roi_evidence_missing(
            evidence_manifest,
            evidence_manifest_path,
            camera_id=camera_id,
            roi_type="indicator",
            roi_id=str(indicator.id),
        ))
        items.append(_item(f"indicator:{camera_id}:{indicator.id}", "indicator", str(indicator.id), indicator.name, missing))

    for meter in [item for item in camera.meters if item.enabled]:
        missing = []
        meter_type = str(meter.meter_type or "analog").lower()
        if meter_type == "analog":
            for field in ("center_x", "center_y", "dial_radius", "angle_min", "angle_max"):
                if getattr(meter, field) is None:
                    missing.append(field)
            if len(list(meter.angle_calibration_points or [])) < 2:
                missing.append("at_least_two_angle_calibration_points")
            if not _configured(meter.needle_hsv_lower) or not _configured(meter.needle_hsv_upper):
                missing.append("needle_hsv_range")
            if meter.pointer_min_confidence is None:
                missing.append("pointer_min_confidence")
            if len(list(meter.perspective_points or [])) < 4:
                missing.append("perspective_points")
        elif meter_type == "digital":
            crop = (meter.digital_display_crop_x, meter.digital_display_crop_y, meter.digital_display_crop_width, meter.digital_display_crop_height)
            if crop == (0.0, 0.0, 1.0, 1.0):
                missing.append("digital_display_crop")
            if meter.digital_value_min is None or meter.digital_value_max is None:
                missing.append("digital_value_min/digital_value_max")
            if int(meter.digital_min_digits or 0) <= 0 or int(meter.digital_max_digits or 0) <= 0:
                missing.append("digital_digit_constraints")
        if int(meter.meter_stability_window or 0) < 3 or meter.meter_mad_multiplier is None:
            missing.append("median_mad_stability")
        missing.extend(_roi_evidence_missing(
            evidence_manifest,
            evidence_manifest_path,
            camera_id=camera_id,
            roi_type="meter",
            roi_id=str(meter.id),
        ))
        items.append(_item(f"meter:{camera_id}:{meter.id}", "meter", str(meter.id), meter.name, missing))

    for switch in [item for item in camera.switches if item.enabled]:
        missing = []
        for field in ("center_x", "center_y"):
            if getattr(switch, field) is None:
                missing.append(field)
        if not list(switch.states or []):
            missing.append("state_angle_ranges")
        if switch.min_confidence is None or switch.min_confidence_margin is None:
            missing.append("confidence_and_margin")
        if int(switch.state_confirmation_window or 0) < 3 or int(switch.state_confirmation_required or 0) < 3:
            missing.append("state_confirmation")
        if float(switch.state_hold_seconds or 0.0) <= 0:
            missing.append("state_hold_seconds")
        missing.extend(_roi_evidence_missing(
            evidence_manifest,
            evidence_manifest_path,
            camera_id=camera_id,
            roi_type="switch",
            roi_id=str(switch.id),
        ))
        items.append(_item(f"switch:{camera_id}:{switch.id}", "switch", str(switch.id), switch.name, missing))

    for roi in [item for item in camera.rois if item.enabled and str(item.type or "").strip().lower() == "water_leak"]:
        missing = _roi_evidence_missing(
            evidence_manifest,
            evidence_manifest_path,
            camera_id=camera_id,
            roi_type="water_leak",
            roi_id=str(roi.id),
        )
        items.append(_item(f"water-leak:{camera_id}:{roi.id}", "water_leak", str(roi.id), roi.name, missing))
    return items


def _audit_sensor(sensor: Any) -> dict:
    missing = []
    if sensor.physical_min_value is None or sensor.physical_max_value is None:
        missing.append("physical_min_value/physical_max_value")
    if sensor.max_change_per_minute_override is None:
        missing.append("max_change_per_minute_override")
    if not str(sensor.calibration_version or "").strip() or sensor.calibrated_at is None:
        missing.append("calibration_version/calibrated_at")
    if str(sensor.register_mapping_quality or "").strip().lower() not in {"good", "verified", "not_applicable"}:
        missing.append("register_mapping_quality")
    return _item(f"sensor:{sensor.id}", "sensor", str(sensor.id), sensor.name, missing)


def _audit_audio(source: Any) -> dict:
    missing = []
    profile = dict(source.baseline_profile or {})
    if str(source.baseline_status or "").lower() != "ready":
        missing.append("baseline_status=ready")
    required_conditions = {
        "day", "night", "no_load", "full_load", "pump_start_stop", "fan_start_stop",
        "air_conditioner_start_stop", "normal_inspection",
    }
    profiles = profile.get("operating_profiles") if isinstance(profile.get("operating_profiles"), dict) else {}
    captured = set(profiles)
    missing_conditions = sorted(required_conditions - captured)
    if missing_conditions:
        missing.append("operating_conditions:" + ",".join(missing_conditions))
    short_conditions = sorted(
        name for name in required_conditions
        if float((profiles.get(name) or {}).get("capture_duration_seconds") or 0) < 1800
    )
    if short_conditions:
        missing.append("confirmed_normal_baseline_duration_seconds>=1800:" + ",".join(short_conditions))
    if any(not bool((profiles.get(name) or {}).get("confirmed_normal")) for name in required_conditions if name in profiles):
        missing.append("confirmed_normal_operating_profiles")
    if source.warning_threshold is None or source.critical_threshold is None:
        missing.append("warning_threshold/critical_threshold")
    return _item(f"audio:{source.id}", "audio", str(source.id), source.name, missing)


def collect_field_configuration_audit(*, config_path: str | Path, evidence_manifest_path: str | Path | None = None) -> dict:
    path = Path(config_path).resolve()
    config = SystemConfig.load(str(path)) if path.exists() else SystemConfig()
    database_path = Path(str(config.db_path or "./data/monitor.db"))
    if not database_path.is_absolute():
        database_path = (path.parent.parent / database_path).resolve()
    items: list[dict] = []
    if not database_path.exists():
        return {
            "schema_version": "field-configuration-audit.v1",
            "checked_at": _utc_now(),
            "ready": False,
            "external_required": True,
            "summary": {"pass": 0, "external_required": 1, "total": 1},
            "items": [_item("runtime-database", "runtime", "database", "Runtime database", ["runtime_database_available"])],
            "config_path": str(path),
        }
    manifest_path = Path(evidence_manifest_path).resolve() if evidence_manifest_path else path.parent / "field-evidence-manifest.json"
    evidence_manifest = _load_evidence_manifest(manifest_path)
    database = DatabaseService(str(database_path))
    for camera in database.get_all_cameras(enabled_only=True):
        camera_items = _audit_camera(camera, evidence_manifest, manifest_path)
        items.extend(_exclude_test_items(camera_items) if _is_test_fixture(camera.id, camera.name, camera.room) else camera_items)
    for sensor in database.get_all_sensors():
        sensor_item = _audit_sensor(sensor)
        items.append(_exclude_test_items([sensor_item])[0] if _is_test_fixture(sensor.id, sensor.name, sensor.room) else sensor_item)
    for source in database.get_all_audio_sources(enabled_only=True):
        audio_item = _audit_audio(source)
        items.append(_exclude_test_items([audio_item])[0] if _is_test_fixture(source.id, source.name, source.room) else audio_item)
    counts = {
        "pass": sum(item["status"] == "pass" for item in items),
        "external_required": sum(item["status"] == "external_required" for item in items),
    }
    excluded = sum(item["status"] == "excluded" for item in items)
    if excluded:
        counts["excluded"] = excluded
    counts["total"] = len(items)
    return {
        "schema_version": "field-configuration-audit.v1",
        "checked_at": _utc_now(),
        "ready": counts["external_required"] == 0,
        "external_required": counts["external_required"] > 0,
        "summary": counts,
        "items": items,
        "config_path": str(path),
        "database_path": str(database_path),
        "evidence_manifest_path": str(manifest_path),
        "evidence_manifest_loaded": bool(evidence_manifest),
    }


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Field Configuration Audit",
        "",
        f"- Ready: `{payload.get('ready')}`",
        f"- Checked at: `{payload.get('checked_at', '')}`",
        f"- Items: `{summary.get('total', 0)}`, pass `{summary.get('pass', 0)}`, external_required `{summary.get('external_required', 0)}`",
        "",
        "## Items",
        "",
    ]
    for item in list(payload.get("items") or []):
        missing = ", ".join(item.get("missing") or []) or "-"
        suffix = f" ({item.get('exclusion_reason')})" if item.get("exclusion_reason") else ""
        lines.append(f"- `{item.get('status')}` `{item.get('asset_type')}:{item.get('asset_id')}` {item.get('label')}: {missing}{suffix}")
    return "\n".join(lines) + "\n"


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / REPORT_JSON_FILENAME
    markdown_path = target / REPORT_MARKDOWN_FILENAME
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    return {"json_report_path": str(json_path), "markdown_report_path": str(markdown_path)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit site-specific monitoring configuration completeness.")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config" / "system.json"))
    parser.add_argument("--evidence-manifest", default=None)
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "field-configuration-audit"))
    args = parser.parse_args(argv)
    payload = collect_field_configuration_audit(config_path=args.config, evidence_manifest_path=args.evidence_manifest)
    artifacts = write_report(payload, args.output_dir)
    print(json.dumps({"ready": payload["ready"], "summary": payload["summary"], "artifacts": artifacts}, ensure_ascii=False, indent=2))
    return 0 if payload["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
