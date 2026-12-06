"""Portable cabinet identity; site verification never belongs to a template."""

from copy import deepcopy


IDENTITY_FIELDS = (
    "manufacturer", "model", "layout_version", "template_version", "project_scope", "room_type",
)


def reset_copied_point_site_state(value, kind):
    """Copy portable parameters without claiming the target site was calibrated."""
    result = deepcopy(value)
    if kind == "indicator":
        result.update(hsv_calibrated=False, calibration_version="", calibrated_at="", calibrated_by="",
                      calibration_proposal_id="", calibration_replay_report_path="",
                      brightness_on_threshold=None, brightness_off_threshold=None, dedicated_closeup_camera_id="")
    elif kind == "meter":
        result["dedicated_closeup_camera_id"] = ""
        # Bounded mappings originate from this site's observed needle angles.
        # Keep ordinary manufacturer/panel scale mappings portable.
        if result.get("angle_calibration_outside_policy") == "unavailable":
            result.update(angle_calibration_points=[], angle_calibration_origin=None,
                          angle_calibration_outside_policy="clamp")
    elif kind == "switch":
        result.update(electrical_sensor_id="", electrical_state_map={})
    elif kind == "water_leak":
        result.update(baseline_image_path="", baseline_captured_at="",
                      wet_baseline_image_path="", wet_baseline_captured_at="")
    return result


def normalize_cabinet_identity(value=None):
    if value is not None and not isinstance(value, dict):
        raise ValueError("cabinet_identity must be an object")
    value = value or {}
    result = {key: str(value.get(key) or "").strip() for key in IDENTITY_FIELDS}
    result["template_version"] = result["template_version"] or "1.0"
    if any(len(text) > 200 for text in result.values()):
        raise ValueError("cabinet identity fields must not exceed 200 characters")
    return result


def normalize_cabinet_template_bindings(value=None):
    """Keep a small, portable snapshot of the template used for each point group."""
    if not isinstance(value, list):
        return []
    bindings = []
    for item in value:
        if not isinstance(item, dict):
            continue
        refs = []
        for ref in item.get("point_refs", []) if isinstance(item.get("point_refs"), list) else []:
            if not isinstance(ref, dict) or ref.get("roi_kind") not in {"indicator", "meter", "switch", "water_leak"}:
                continue
            roi_id = str(ref.get("roi_id") or "").strip()
            if roi_id:
                refs.append({"roi_kind": ref["roi_kind"], "roi_id": roi_id[:200]})
        template_id = str(item.get("template_id") or "").strip()
        if not template_id or not refs:
            continue
        bindings.append({
            "template_id": template_id[:200], "template_name": str(item.get("template_name") or template_id)[:200],
            "cabinet_identity": normalize_cabinet_identity(item.get("cabinet_identity")),
            "applied_at": str(item.get("applied_at") or "")[:80],
            "source_updated_at": str(item.get("source_updated_at") or "")[:80],
            "point_refs": refs,
        })
    return bindings


def matches_cabinet_template(template, query="", manufacturer="", model="", room_type="", project_scope=""):
    identity = normalize_cabinet_identity(template.get("cabinet_identity"))
    for key, requested in (("manufacturer", manufacturer), ("model", model),
                           ("room_type", room_type), ("project_scope", project_scope)):
        if requested and identity[key].casefold() != str(requested).strip().casefold():
            return False
    words = str(query or "").casefold().split()
    searchable = " ".join([str(template.get("name") or ""), str(template.get("template_category") or ""),
                           *identity.values()]).casefold()
    return all(word in searchable for word in words)
