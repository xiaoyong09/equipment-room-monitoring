"""Generate actionable P1 field-closure tasks from the readiness report.

This script does not synthesize calibration values or acceptance metrics. It
turns explicit P1 readiness blockers into asset-level tasks and keeps release
evidence blockers separate from field calibration blockers.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
P1_READINESS_FILENAME = "p1-recognition-readiness.json"
REPORT_JSON_FILENAME = "p1-field-closure-tasks.json"
REPORT_MARKDOWN_FILENAME = "p1-field-closure-tasks.md"


FIELD_PLAYBOOKS = {
    "indicator": {
        "objective": "Complete per-indicator ROI calibration and approval before applying to production.",
        "required_evidence": [
            "off/on/blink labelled samples",
            "day/night exposure samples",
            "HSV and brightness hysteresis proposal",
            "before/after replay report",
            "human approval record",
        ],
        "acceptance": "The indicator item passes P1 readiness and field_configuration_audit; low-quality frames remain unknown/unavailable.",
    },
    "meter": {
        "objective": "Complete meter geometry, pointer color, perspective, and Median+MAD stability calibration.",
        "required_evidence": [
            "manual reference readings",
            "dial center/radius and angle calibration export",
            "pointer HSV range",
            "MAD stability replay report",
        ],
        "acceptance": "The meter item passes P1 readiness; analog error is within the configured acceptance threshold on replay.",
    },
    "switch": {
        "objective": "Complete switch state range, confidence margin, hold time, and auxiliary-contact validation.",
        "required_evidence": [
            "per-state labelled samples",
            "angle range export",
            "confidence margin replay",
            "auxiliary-contact comparison if available",
        ],
        "acceptance": "Ambiguous visual states return unknown, state changes satisfy confirmation and minimum hold-time rules.",
    },
    "audio": {
        "objective": "Capture confirmed-normal mode-specific audio baselines and validate abnormal-window ratio rules.",
        "required_evidence": [
            "at least 30 minutes confirmed-normal baseline per source",
            "operating-mode labels",
            "stream quality probe",
            "abnormal-window ratio replay",
        ],
        "acceptance": "Audio source passes P1 readiness; no-track, silent, and clipped inputs do not create mechanical-fault alarms.",
    },
    "camera": {
        "objective": "Complete per-camera fire/smoke target-size, ROI diagnostics, and field hard-negative evidence.",
        "required_evidence": [
            "camera-specific normal-scene replay",
            "fire/smoke minimum-area configuration",
            "ROI diagnostics configuration",
            "reviewed field hard-negative samples",
            "independent field evaluation report",
        ],
        "acceptance": "Fire/smoke P1 readiness passes and production activation gate is no longer blocked by field evaluation.",
    },
}


RELEASE_PLAYBOOK = {
    "objective": "Close model release evidence for P1 fire/smoke retraining without auto-activating production.",
    "required_evidence": [
        "reviewed annotation export with grouped train/validation/test split",
        "independent evaluation metrics",
        "field fire/smoke evaluation report",
        "seven-day shadow report",
        "human release approval",
    ],
    "acceptance": "Candidate model is registered only after gates pass; production activation remains human-approved.",
}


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


def _safe_id(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.:-]+", "-", value.strip()).strip("-") or "unknown"


def _field_task(capability: dict, item: dict) -> dict:
    asset_type = str(item.get("asset_type") or "field")
    playbook = FIELD_PLAYBOOKS.get(asset_type, FIELD_PLAYBOOKS["camera"])
    item_id = str(item.get("id") or item.get("asset_id") or "unknown")
    return {
        "id": f"p1-field:{_safe_id(str(capability.get('id') or 'capability'))}:{_safe_id(item_id)}",
        "type": "field_calibration",
        "capability_id": str(capability.get("id") or ""),
        "capability_label": str(capability.get("label") or ""),
        "asset": {
            "type": asset_type,
            "id": str(item.get("asset_id") or ""),
            "label": str(item.get("label") or ""),
            "readiness_item_id": item_id,
        },
        "status": "open",
        "objective": playbook["objective"],
        "missing": list(item.get("missing") or []),
        "required_evidence": list(playbook["required_evidence"]),
        "acceptance": playbook["acceptance"],
    }


def _release_task(capability: dict, missing: list[str]) -> dict:
    return {
        "id": f"p1-release:{_safe_id(str(capability.get('id') or 'capability'))}",
        "type": "release_gate",
        "capability_id": str(capability.get("id") or ""),
        "capability_label": str(capability.get("label") or ""),
        "status": "open",
        "objective": RELEASE_PLAYBOOK["objective"],
        "missing": missing,
        "required_evidence": list(RELEASE_PLAYBOOK["required_evidence"]),
        "acceptance": RELEASE_PLAYBOOK["acceptance"],
    }


def build_p1_field_closure_tasks(p1_readiness: dict) -> dict:
    tasks: list[dict[str, Any]] = []
    for capability in list(p1_readiness.get("capabilities") or []):
        if not isinstance(capability, dict) or capability.get("ready") is True:
            continue
        field = capability.get("field") if isinstance(capability.get("field"), dict) else {}
        for item in list(field.get("blocked_items") or []):
            if isinstance(item, dict):
                tasks.append(_field_task(capability, item))
        release_missing = [
            str(value)
            for value in list(capability.get("missing") or [])
            if str(value) == "production_activation_ready" or str(value).startswith("release:")
        ]
        if capability.get("release_ready") is False or "production_activation_ready" in list(capability.get("missing") or []):
            missing = release_missing or ["production_activation_ready"]
            tasks.append(_release_task(capability, missing))
        if capability.get("software_ready") is False:
            tasks.append(
                {
                    "id": f"p1-software:{_safe_id(str(capability.get('id') or 'capability'))}",
                    "type": "software_gap",
                    "capability_id": str(capability.get("id") or ""),
                    "capability_label": str(capability.get("label") or ""),
                    "status": "open",
                    "objective": "Repair missing P1 software capability before field acceptance.",
                    "missing": list((capability.get("software") or {}).get("missing") or capability.get("missing") or []),
                    "required_evidence": ["code review", "targeted unit test", "P1 readiness rerun"],
                    "acceptance": "P1 readiness reports software_ready=true for this capability.",
                }
            )
    summary = {
        "total_open_tasks": len(tasks),
        "field_calibration": sum(task["type"] == "field_calibration" for task in tasks),
        "release_gate": sum(task["type"] == "release_gate" for task in tasks),
        "software_gap": sum(task["type"] == "software_gap" for task in tasks),
    }
    return {
        "schema_version": "p1-field-closure-tasks.v1",
        "generated_at": _utc_now(),
        "ready": summary["total_open_tasks"] == 0 and bool(p1_readiness.get("ready")),
        "source": {
            "schema_version": str(p1_readiness.get("schema_version") or ""),
            "ready": bool(p1_readiness.get("ready")),
            "generated_at": str(p1_readiness.get("generated_at") or ""),
        },
        "summary": summary,
        "tasks": tasks,
        "completion_rule": "Do not close a task until the evidence files exist and a fresh P1 readiness report marks the capability ready.",
    }


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# P1 Field Closure Tasks",
        "",
        f"- Ready: {payload.get('ready')}",
        f"- Generated at: {payload.get('generated_at', '')}",
        f"- Open tasks: {summary.get('total_open_tasks', 0)}",
        f"- Field calibration: {summary.get('field_calibration', 0)}",
        f"- Release gate: {summary.get('release_gate', 0)}",
        f"- Software gap: {summary.get('software_gap', 0)}",
        "",
        "## Tasks",
        "",
    ]
    tasks = list(payload.get("tasks") or [])
    if not tasks:
        lines.append("- None")
    for task in tasks:
        evidence = "; ".join(str(item) for item in list(task.get("required_evidence") or []))
        missing = "; ".join(str(item) for item in list(task.get("missing") or [])) or "-"
        asset = task.get("asset") if isinstance(task.get("asset"), dict) else {}
        asset_text = f"{asset.get('type', '')}:{asset.get('id', '')}" if asset else "-"
        lines.extend(
            [
                f"### {task.get('id', '')}",
                "",
                f"- Type: {task.get('type', '')}",
                f"- Capability: {task.get('capability_label', '')}",
                f"- Asset: {asset_text}",
                f"- Missing: {missing}",
                f"- Objective: {task.get('objective', '')}",
                f"- Required evidence: {evidence}",
                f"- Acceptance: {task.get('acceptance', '')}",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def write_reports(payload: dict, output_dir: str | Path) -> dict:
    directory = Path(output_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / REPORT_JSON_FILENAME
    markdown_path = directory / REPORT_MARKDOWN_FILENAME
    artifacts = {
        "json_report_path": str(json_path),
        "markdown_report_path": str(markdown_path),
    }
    payload_with_artifacts = dict(payload)
    payload_with_artifacts["artifacts"] = artifacts
    json_path.write_text(json.dumps(payload_with_artifacts, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload_with_artifacts), encoding="utf-8")
    return artifacts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate P1 field-closure tasks from readiness blockers.")
    parser.add_argument("--p1-readiness", default=str(PROJECT_ROOT / "logs" / "p1-recognition-readiness" / P1_READINESS_FILENAME))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "p1-field-closure-tasks"))
    args = parser.parse_args(argv)
    readiness = _load_json_dict(args.p1_readiness)
    payload = build_p1_field_closure_tasks(readiness)
    payload["source"]["path"] = str(Path(args.p1_readiness).resolve())
    payload["artifacts"] = write_reports(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
