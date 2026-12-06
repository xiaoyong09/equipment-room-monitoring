"""Create a field validation task sheet without fabricating field evidence."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _load_json_dict(path: str | Path | None) -> dict:
    if not path:
        return {}
    candidate = Path(path)
    if not candidate.exists() or not candidate.is_file():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _gap_task(item: dict) -> dict:
    asset_type = str(item.get("asset_type") or "")
    asset_id = str(item.get("asset_id") or "")
    missing = [str(value) for value in list(item.get("missing") or [])]
    playbooks = {
        "camera": {
            "objective": "Calibrate per-camera fire/smoke scene quality gates and minimum target sizes using retained normal and challenge samples.",
            "evidence": ["per-camera normal-scene replay", "fire/smoke field sample manifest", "exclusion-mask export", "calibration approval"],
        },
        "indicator": {
            "objective": "Calibrate the individual indicator ROI HSV range, on/off brightness hysteresis, and blink frequency from field samples.",
            "evidence": ["off/on/blink samples", "day/night and exposure samples", "HSV calibration export", "ROI replay"],
        },
        "meter": {
            "objective": "Calibrate the individual meter geometry, pointer color, and Median+MAD stability parameters against manual readings.",
            "evidence": ["manual reference readings", "dial center/radius/angle export", "pointer HSV export", "meter replay"],
        },
        "switch": {
            "objective": "Calibrate switch state angle ranges, confidence margin, frame confirmation, and state hold time.",
            "evidence": ["state samples", "angle range export", "auxiliary-contact comparison where available", "switch replay"],
        },
        "sensor": {
            "objective": "Verify physical range, rate limit, register mapping, and calibration record against the installed sensor.",
            "evidence": ["gateway register report", "calibration certificate", "raw-to-calibrated history export"],
        },
        "audio": {
            "objective": "Capture a confirmed-normal, mode-specific audio baseline and verify healthy-stream quality states.",
            "evidence": ["30-minute normal audio baseline", "operating-mode labels", "source probe", "baseline profile export"],
        },
    }
    playbook = playbooks.get(asset_type, {"objective": "Complete the site configuration gap.", "evidence": ["field evidence", "configuration export"]})
    return {
        "id": f"configuration-gap:{item.get('id')}",
        "area": asset_type or "configuration",
        "asset": {"type": asset_type, "id": asset_id, "label": str(item.get("label") or "")},
        "status": "open",
        "objective": playbook["objective"],
        "missing_configuration": missing,
        "evidence": playbook["evidence"],
        "acceptance": "A subsequent field configuration audit marks this asset pass; task evidence is archived with the site acceptance report.",
    }


def build_task_sheet(site_id: str = "", room: str = "", configuration_audit: dict | None = None) -> dict:
    context = {"site_id": str(site_id or "").strip(), "room": str(room or "").strip()}
    tasks = [
        {
            "id": "sensor-provenance",
            "area": "sensor",
            "objective": "Validate raw value, accepted value, timestamp, and quality reason.",
            "evidence": ["gateway payload", "history export", "calibration record"],
            "acceptance": "Rejected samples do not update live value or create a business alarm.",
        },
        {
            "id": "visual-roi-quality",
            "area": "visual",
            "objective": "Validate indicator, meter, switch, and water-leak ROI quality states; each indicator requires off, steady-on, blinking, exposure/white-balance, and night samples.",
            "evidence": ["ROI replay", "off/on/blink sample manifest", "day/night snapshots", "motion suppression result"],
            "acceptance": "Each indicator has a calibrated HSV range and center active region; low-quality or motion-suppressed frames are unavailable/suppressed and do not alarm.",
        },
        {
            "id": "meter-switch-stability",
            "area": "visual",
            "objective": "Validate meter spike/MAD filtering and switch confidence margins.",
            "evidence": ["annotated replay set", "manual reference reading", "configuration export"],
            "acceptance": "Known abnormal states alarm after confirmation; ambiguous states remain held or unknown.",
        },
        {
            "id": "fire-smoke-camera-gate",
            "area": "visual",
            "objective": "Validate per-camera fire/smoke minimum target size, exclusion masks, and field samples.",
            "evidence": ["camera-specific validation set", "mask configuration export", "false-alarm replay"],
            "acceptance": "Fire/smoke validation recall is at least 95%; normal-scene false alarms are no more than one per camera per day.",
        },
        {
            "id": "sample-library-coverage",
            "area": "data",
            "objective": "Archive de-identified samples by room, camera, ROI, day/night, load, obstruction, and fault type.",
            "evidence": ["sample manifest", "coverage report", "reviewer approval"],
            "acceptance": "Each key ROI covers normal, abnormal, reflective/obstructed, and low-light samples before field sign-off.",
        },
        {
            "id": "seven-day-stability",
            "area": "operations",
            "objective": "Run each pilot room continuously for seven days and retain real alert disposition evidence.",
            "evidence": ["seven-day runtime export", "monthly-quality report", "alarm disposition attachments", "site sign-off"],
            "acceptance": "The monthly report meets sensor data, review, and evidence thresholds; real incidents retain disposition evidence and site representatives sign the record.",
        },
        {
            "id": "audio-source-health",
            "area": "audio",
            "objective": "Validate normal, silent, clipped, and abnormal sound windows.",
            "evidence": ["source probe", "baseline report", "audio clip or waveform"],
            "acceptance": "Silent or clipped input is unavailable; only healthy confirmed anomalies can alarm.",
        },
        {
            "id": "alarm-closure-evidence",
            "area": "workflow",
            "objective": "Review alerts and attach at least one disposition evidence item.",
            "evidence": ["photo", "audio clip", "work order", "operator review"],
            "acceptance": "Reviewed-alert evidence coverage is 100% for the acceptance sample.",
        },
    ]
    audit = configuration_audit if isinstance(configuration_audit, dict) else {}
    configuration_gap_tasks = [
        _gap_task(item)
        for item in list(audit.get("items") or [])
        if isinstance(item, dict) and str(item.get("status") or "") == "external_required"
    ]
    tasks = [*configuration_gap_tasks, *tasks]
    return {
        "schema_version": "field-validation-tasks.v2",
        "generated_at": _utc_now(),
        "context": context,
        "tasks": tasks,
        "configuration_audit": {
            "source": str(audit.get("source") or ""),
            "available": bool(audit),
            "external_required_task_count": len(configuration_gap_tasks),
        },
        "completion_rule": "Mark a task complete only after its evidence artifacts are archived with the site acceptance report.",
    }


def write_task_sheet(payload: dict, output_dir: str | Path) -> dict:
    directory = Path(output_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    path = directory / f"field-validation-tasks-{timestamp}.json"
    latest = directory / "field-validation-tasks-latest.json"
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    path.write_text(content, encoding="utf-8")
    latest.write_text(content, encoding="utf-8")
    return {"json_path": str(path), "latest_json_path": str(latest)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate field validation tasks and acceptance criteria.")
    parser.add_argument("--site-id", default="")
    parser.add_argument("--room", default="")
    parser.add_argument("--configuration-audit", default="", help="Optional field-configuration-audit.json to expand into asset-specific tasks.")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "field-validation-tasks"))
    args = parser.parse_args(argv)
    audit = _load_json_dict(args.configuration_audit)
    if audit:
        audit["source"] = str(Path(args.configuration_audit).resolve())
    payload = build_task_sheet(args.site_id, args.room, audit)
    payload["artifacts"] = write_task_sheet(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
