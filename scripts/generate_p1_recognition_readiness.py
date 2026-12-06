"""Generate a P1 recognition-accuracy readiness report.

The report separates software capability closure from field evidence closure.
It deliberately fails closed when site calibration, reviewed samples, or release
evidence are missing.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORT_JSON_FILENAME = "p1-recognition-readiness.json"
REPORT_MARKDOWN_FILENAME = "p1-recognition-readiness.md"


CAPABILITY_DEFINITIONS = {
    "indicator_calibration_approval": {
        "label": "指示灯自动标定建议 + 人工审批下发",
        "field_asset_types": ["indicator"],
        "sentinels": {
            "backend/core/indicator_calibration.py": [
                "suggest_indicator_calibration",
                "approval-only calibration proposals",
                "replay evidence must include",
                "after pass rate >= 98%",
            ],
            "main.py": [
                "calibration-proposals",
                "indicator.calibration.apply",
            ],
        },
    },
    "meter_geometry_mad_filter": {
        "label": "仪表透视矫正 + 几何标定 + MAD 稳定过滤",
        "field_asset_types": ["meter"],
        "sentinels": {
            "backend/core/video_processor.py": [
                "cv2.getPerspectiveTransform",
                "warpPerspective",
                "meter_mad_multiplier",
                "median",
            ],
        },
    },
    "switch_margin_hold_auxiliary": {
        "label": "开关置信度差值 + 最短保持时间 + 辅助触点交叉验证",
        "field_asset_types": ["switch"],
        "sentinels": {
            "backend/core/video_processor.py": [
                "min_confidence_margin",
                "state_hold_seconds",
                "Electrical auxiliary contact overrides",
            ],
            "backend/services/camera_service.py": [
                "min_confidence_margin",
                "state_hold_seconds",
            ],
        },
    },
    "audio_multimode_ratio": {
        "label": "音频多工况基线 + 异常窗口占比",
        "field_asset_types": ["audio"],
        "sentinels": {
            "backend/services/audio_service.py": [
                "_select_baseline_profile",
                "operating_condition",
                "abnormal_window_ratio",
                "operating_condition_baseline_missing",
            ],
        },
    },
    "fire_smoke_tracking_negative_retraining": {
        "label": "火烟目标跟踪 + 现场负样本再训练",
        "field_asset_types": ["camera"],
        "sentinels": {
            "backend/core/video_processor.py": [
                "_assign_fire_smoke_tracks",
                "track_id",
                "track_length",
            ],
            "backend/core/annotation_export.py": [
                "negative_count",
                "reviewed",
            ],
            "scripts/build_fire_smoke_hybrid_dataset.py": [
                "negative_ratio",
                "supplemental_negative_images",
            ],
            "scripts/train_visual_model.py": [
                "--stage",
                "activated",
            ],
        },
    },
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


def _latest_matching(root: Path, pattern: str) -> Path | None:
    if not root.exists():
        return None
    matches = [path for path in root.rglob(pattern) if path.is_file()]
    if not matches:
        return None
    return max(matches, key=lambda path: path.stat().st_mtime)


def _check_software_sentinels(project_root: Path, sentinels: dict[str, list[str]]) -> dict:
    files: list[dict[str, Any]] = []
    missing: list[str] = []
    for relative_path, tokens in sentinels.items():
        path = project_root / relative_path
        file_result = {
            "path": str(path),
            "exists": path.exists() and path.is_file(),
            "missing_tokens": [],
        }
        text = ""
        if file_result["exists"]:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
        else:
            missing.append(f"{relative_path}:file_missing")
        for token in tokens:
            if token not in text:
                file_result["missing_tokens"].append(token)
                missing.append(f"{relative_path}:{token}")
        files.append(file_result)
    return {
        "ready": not missing,
        "files": files,
        "missing": missing,
    }


def _field_status_by_type(configuration_audit: dict, asset_types: list[str]) -> dict:
    items = [
        item
        for item in list(configuration_audit.get("items") or [])
        if isinstance(item, dict) and str(item.get("asset_type") or "") in set(asset_types)
    ]
    relevant = [item for item in items if str(item.get("status") or "") != "excluded"]
    external_required = [item for item in relevant if str(item.get("status") or "") == "external_required"]
    passed = [item for item in relevant if str(item.get("status") or "") == "pass"]
    return {
        "ready": bool(configuration_audit) and not external_required,
        "available": bool(configuration_audit),
        "pass": len(passed),
        "external_required": len(external_required),
        "relevant_total": len(relevant),
        "blocked_items": [
            {
                "id": str(item.get("id") or ""),
                "asset_type": str(item.get("asset_type") or ""),
                "asset_id": str(item.get("asset_id") or ""),
                "label": str(item.get("label") or ""),
                "missing": list(item.get("missing") or []),
            }
            for item in external_required
        ],
    }


def _release_gate(production_readiness: dict) -> dict:
    summary = production_readiness.get("summary") if isinstance(production_readiness.get("summary"), dict) else {}
    checks = production_readiness.get("checks") if isinstance(production_readiness.get("checks"), dict) else {}
    issues = production_readiness.get("issues") if isinstance(production_readiness.get("issues"), list) else []
    production_activation_ready = bool(summary.get("production_activation_ready") or checks.get("production_activation_ready"))
    return {
        "available": bool(production_readiness),
        "production_activation_ready": production_activation_ready,
        "active_model": str(summary.get("active_model") or checks.get("active_model") or ""),
        "active_stage": str(summary.get("active_stage") or checks.get("active_stage") or ""),
        "activation_block": str(checks.get("production_activation_block_text") or ""),
        "shadow_seven_day_ready": bool(summary.get("shadow_seven_day_ready") or checks.get("shadow_seven_day_ready")),
        "operations_acceptance_ready": bool(summary.get("operations_acceptance_ready") or checks.get("operations_acceptance_ready")),
        "issues": [
            {
                "check": str(item.get("check") or ""),
                "message": str(item.get("message") or ""),
            }
            for item in issues
            if isinstance(item, dict)
        ],
    }


def collect_p1_recognition_readiness(
    *,
    project_root: str | Path = PROJECT_ROOT,
    configuration_audit_path: str | Path | None = None,
    production_readiness_path: str | Path | None = None,
) -> dict:
    root = Path(project_root).resolve()
    config_path = Path(configuration_audit_path).resolve() if configuration_audit_path else root / "logs" / "field-configuration-audit" / "field-configuration-audit.json"
    prod_path = (
        Path(production_readiness_path).resolve()
        if production_readiness_path
        else _latest_matching(root / "logs" / "production-release-readiness", "production-release-readiness-*.json")
    )
    configuration_audit = _load_json_dict(config_path)
    production_readiness = _load_json_dict(prod_path) if prod_path else {}
    release_gate = _release_gate(production_readiness)

    capabilities: list[dict[str, Any]] = []
    for capability_id, definition in CAPABILITY_DEFINITIONS.items():
        software = _check_software_sentinels(root, definition["sentinels"])
        field = _field_status_by_type(configuration_audit, list(definition["field_asset_types"]))
        release_ready = True
        release_missing: list[str] = []
        if capability_id == "fire_smoke_tracking_negative_retraining":
            release_ready = bool(release_gate["production_activation_ready"])
            if not release_ready:
                release_missing.append("production_activation_ready")
            if not release_gate["available"]:
                release_missing.append("production_release_readiness_report")
        missing = [
            *software["missing"],
            *[f"field:{item['id']}:{','.join(item['missing'])}" for item in field["blocked_items"]],
            *release_missing,
        ]
        ready = software["ready"] and field["ready"] and release_ready
        if ready:
            status = "pass"
        elif software["ready"]:
            status = "external_required"
        else:
            status = "fail"
        capabilities.append(
            {
                "id": capability_id,
                "label": definition["label"],
                "status": status,
                "ready": ready,
                "software_ready": software["ready"],
                "field_ready": field["ready"],
                "release_ready": release_ready,
                "software": software,
                "field": field,
                "missing": missing,
            }
        )

    summary = {
        "pass": sum(item["status"] == "pass" for item in capabilities),
        "external_required": sum(item["status"] == "external_required" for item in capabilities),
        "fail": sum(item["status"] == "fail" for item in capabilities),
        "total": len(capabilities),
        "software_ready": all(item["software_ready"] for item in capabilities),
        "field_ready": all(item["field_ready"] for item in capabilities),
        "release_ready": all(item["release_ready"] for item in capabilities),
    }
    ready = summary["software_ready"] and summary["field_ready"] and summary["release_ready"]
    return {
        "schema_version": "p1-recognition-readiness.v1",
        "generated_at": _utc_now(),
        "ready": ready,
        "external_required": not ready and summary["software_ready"],
        "summary": summary,
        "capabilities": capabilities,
        "inputs": {
            "project_root": str(root),
            "configuration_audit_path": str(config_path),
            "configuration_audit_available": bool(configuration_audit),
            "production_readiness_path": str(prod_path or ""),
            "production_readiness_available": bool(production_readiness),
        },
        "release_gate": release_gate,
    }


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# P1 Recognition Readiness",
        "",
        f"- Ready: {payload.get('ready')}",
        f"- External required: {payload.get('external_required')}",
        f"- Generated at: {payload.get('generated_at', '')}",
        f"- Summary: pass {summary.get('pass', 0)}, external_required {summary.get('external_required', 0)}, fail {summary.get('fail', 0)}",
        "",
        "## Capabilities",
        "",
    ]
    for item in list(payload.get("capabilities") or []):
        missing = "; ".join(str(value) for value in list(item.get("missing") or [])) or "-"
        lines.extend(
            [
                f"### {item.get('label')}",
                "",
                f"- Status: {item.get('status')}",
                f"- Software ready: {item.get('software_ready')}",
                f"- Field ready: {item.get('field_ready')}",
                f"- Release ready: {item.get('release_ready')}",
                f"- Missing: {missing}",
                "",
            ]
        )
    release_gate = payload.get("release_gate") or {}
    lines.extend(
        [
            "## Release Gate",
            "",
            f"- Active model: {release_gate.get('active_model', '')}",
            f"- Active stage: {release_gate.get('active_stage', '')}",
            f"- Production activation ready: {release_gate.get('production_activation_ready')}",
            f"- Activation block: {release_gate.get('activation_block', '') or '-'}",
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
    parser = argparse.ArgumentParser(description="Generate P1 recognition-accuracy readiness report.")
    parser.add_argument("--configuration-audit", default="")
    parser.add_argument("--production-readiness", default="")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "p1-recognition-readiness"))
    args = parser.parse_args(argv)
    payload = collect_p1_recognition_readiness(
        configuration_audit_path=args.configuration_audit or None,
        production_readiness_path=args.production_readiness or None,
    )
    payload["artifacts"] = write_reports(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
