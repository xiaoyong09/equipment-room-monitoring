"""Local visual model registry helpers."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable, Optional

from .camera import DEFAULT_CAMERA_DETECT_TYPES, normalize_detect_types

VALID_VISUAL_MODEL_STAGES = {"pilot", "production"}
DEFAULT_VISUAL_MODEL_STAGE = "pilot"
MAX_ACTIVATION_HISTORY = 20
DEFAULT_VISUAL_MODEL_REGISTRATION_THRESHOLDS = {
    "min_evaluation_sample_count": 8,
    "min_map50": 0.70,
    "min_precision": 0.80,
    "min_recall": 0.80,
    "min_field_sample_count": 24,
    "min_field_pass_rate": 1.0,
    "min_fire_smoke_field_sample_count": 8,
    "max_fire_smoke_false_alarms_per_camera_day": 1.0,
}
FIELD_REPLAY_REPORT_FILENAME = "roi-sample-replay-report.json"
FIELD_COVERAGE_REPORT_FILENAME = "field-roi-coverage-summary.json"
FIRE_SMOKE_LABELS = {"fire", "smoke"}


def get_visual_model_registry_index_path(registry_root: str | Path) -> Path:
    return Path(registry_root).resolve() / "index.json"


def normalize_visual_model_stage(stage: str | None, default: str = DEFAULT_VISUAL_MODEL_STAGE) -> str:
    value = str(stage or default or DEFAULT_VISUAL_MODEL_STAGE).strip().lower()
    if value not in VALID_VISUAL_MODEL_STAGES:
        raise ValueError(f"visual model stage must be one of: {', '.join(sorted(VALID_VISUAL_MODEL_STAGES))}")
    return value


def _resolve_path(value: str | Path | None) -> str:
    if not value:
        return ""
    return str(Path(value).resolve())


def _load_json_payload(path: str | Path | None) -> Any:
    if not path:
        return None
    candidate = Path(path)
    if not candidate.exists():
        return None
    try:
        return json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _load_json_dict(path: str | Path | None) -> dict:
    payload = _load_json_payload(path)
    return payload if isinstance(payload, dict) else {}


def _load_labels_from_path(path: str | Path | None) -> list[str]:
    payload = _load_json_payload(path)
    if isinstance(payload, list):
        return [str(item) for item in payload]
    if isinstance(payload, dict):
        labels = payload.get("labels") or payload.get("names") or []
        if isinstance(labels, dict):
            labels = [labels[key] for key in sorted(labels.keys())]
        if isinstance(labels, list):
            return [str(item) for item in labels]
    return []


def _project_root_from_registry_root(registry_root: str | Path | None) -> Path | None:
    if not registry_root:
        return None
    candidate = Path(registry_root).resolve()
    for parent in [candidate, *candidate.parents]:
        if (parent / "logs").exists() or (parent / "samples").exists():
            return parent
    parents = list(candidate.parents)
    if len(parents) >= 3:
        return parents[2]
    if parents:
        return parents[-1]
    return candidate


def _latest_named_report(root: Path | None, filename: str) -> str:
    if not root or not root.exists():
        return ""
    candidates = [path for path in root.rglob(filename) if path.is_file()]
    if not candidates:
        return ""
    latest = max(candidates, key=lambda path: (path.stat().st_mtime, str(path)))
    return str(latest.resolve())


def _normalize_label_coverage(labels: Iterable[str], label_counts: dict[str, Any]) -> dict:
    normalized_counts: dict[str, int] = {}
    for raw_label, raw_count in dict(label_counts or {}).items():
        canonical = normalize_detect_types([str(raw_label)])
        if not canonical:
            continue
        label = canonical[0]
        try:
            count = int(raw_count)
        except (TypeError, ValueError):
            count = 0
        normalized_counts[label] = normalized_counts.get(label, 0) + max(count, 0)

    normalized_labels = normalize_detect_types([str(label) for label in labels if str(label).strip()])
    covered_labels = [label for label in normalized_labels if normalized_counts.get(label, 0) > 0]
    missing_labels = [label for label in normalized_labels if normalized_counts.get(label, 0) <= 0]
    return {
        "normalized_labels": normalized_labels,
        "normalized_label_counts": normalized_counts,
        "covered_labels": covered_labels,
        "missing_labels": missing_labels,
    }


def _metric_value(metrics: dict, key: str) -> float | None:
    try:
        value = float(metrics.get(key))
    except (TypeError, ValueError):
        return None
    return value if 0.0 <= value <= 1.0 else None


def _build_check(
    *,
    key: str,
    status: str,
    message: str,
    actual: Any = None,
    threshold: Any = None,
    evidence_path: str = "",
) -> dict:
    return {
        "key": key,
        "status": status,
        "message": message,
        "actual": actual,
        "threshold": threshold,
        "evidence_path": evidence_path,
    }


def _visual_model_registration_gate_summary(checks: list[dict]) -> str:
    if not checks:
        return "未生成门槛检查"
    state_order = {"pass": 0, "unknown": 1, "fail": 2}
    worst = max((state_order.get(check.get("status"), 1) for check in checks), default=1)
    if worst == 0:
        return "注册门槛达标"
    if worst == 1:
        return "注册门槛待补齐"
    return "注册门槛未达标"


def _visual_model_registration_gate_status(checks: list[dict]) -> str:
    if not checks:
        return "unknown"
    if all(check.get("status") == "pass" for check in checks):
        return "ready"
    if any(check.get("status") == "fail" for check in checks):
        return "blocked"
    return "incomplete"


def _visual_model_registration_gate_block_text(gate: dict) -> str:
    if not isinstance(gate, dict):
        return "registration gate evidence is unavailable"
    blocked = [
        str(check.get("key") or "unknown")
        for check in gate.get("checks", [])
        if str(check.get("status") or "unknown").lower() != "pass"
    ]
    summary = str(gate.get("summary_text") or "").strip()
    if blocked:
        return f"{summary or 'registration gate is not ready'}; blocked checks: {', '.join(blocked)}"
    return summary or "registration gate is not ready"


def describe_visual_model_activation_readiness(entry: dict, stage: str | None = None) -> dict:
    normalized_stage = normalize_visual_model_stage(
        stage,
        default=(entry or {}).get("stage") or DEFAULT_VISUAL_MODEL_STAGE,
    )
    gate = entry.get("registration_gate") if isinstance(entry, dict) else None
    requires_gate = normalized_stage == "production"
    ready = not requires_gate or (isinstance(gate, dict) and gate.get("ready") is True)
    return {
        "stage": normalized_stage,
        "ready": ready,
        "requires_registration_gate": requires_gate,
        "block_text": "" if ready else _visual_model_registration_gate_block_text(gate or {}),
        "registration_gate": gate if isinstance(gate, dict) else None,
    }


def _ensure_visual_model_activation_allowed(model_name: str, entry: dict, stage: str) -> None:
    readiness = describe_visual_model_activation_readiness(entry, stage)
    if readiness["ready"]:
        return
    raise ValueError(
        "production visual model activation requires registration gate ready "
        f"for {model_name}: {readiness['block_text']}"
    )


def _build_visual_model_registration_gate(
    entry: dict,
    *,
    registry_root: str | Path | None = None,
) -> dict:
    metrics = dict(entry.get("metrics") or {})
    evaluation_set = dict(metrics.get("evaluation_set") or {}) if isinstance(metrics.get("evaluation_set"), dict) else {}
    labels = list(entry.get("labels") or [])
    threshold = dict(DEFAULT_VISUAL_MODEL_REGISTRATION_THRESHOLDS)
    project_root = _project_root_from_registry_root(registry_root)
    logs_root = project_root / "logs" if project_root else None

    evaluation_sample_count = int(evaluation_set.get("sample_count") or 0)
    evaluation_label_counts = evaluation_set.get("label_counts") if isinstance(evaluation_set.get("label_counts"), dict) else {}
    label_coverage = _normalize_label_coverage(labels, evaluation_label_counts)
    required_labels = label_coverage["normalized_labels"]
    missing_labels = label_coverage["missing_labels"]

    field_replay_report_path = str(entry.get("field_replay_report_path") or "").strip()
    if not field_replay_report_path:
        field_replay_report_path = _latest_named_report(logs_root, FIELD_REPLAY_REPORT_FILENAME)
    field_replay_report = _load_json_dict(field_replay_report_path)
    field_replay_metrics = dict(field_replay_report.get("metrics") or {}) if isinstance(field_replay_report.get("metrics"), dict) else {}
    field_replay_by_type = dict(field_replay_metrics.get("by_roi_type") or {}) if isinstance(field_replay_metrics.get("by_roi_type"), dict) else {}
    field_replay_summary = dict(field_replay_report.get("summary") or {}) if isinstance(field_replay_report.get("summary"), dict) else {}

    field_coverage_report_path = str(entry.get("field_coverage_report_path") or "").strip()
    if not field_coverage_report_path:
        field_coverage_report_path = _latest_named_report(logs_root, FIELD_COVERAGE_REPORT_FILENAME)
    field_coverage_report = _load_json_dict(field_coverage_report_path)
    field_coverage_summary = dict(field_coverage_report.get("summary") or {}) if isinstance(field_coverage_report.get("summary"), dict) else {}

    checks: list[dict] = []

    if metrics:
        if evaluation_sample_count >= threshold["min_evaluation_sample_count"]:
            checks.append(
                _build_check(
                    key="evaluation_sample_count",
                    status="pass",
                    message="evaluation set sample count meets the minimum threshold.",
                    actual=evaluation_sample_count,
                    threshold=threshold["min_evaluation_sample_count"],
                    evidence_path=str(entry.get("metrics_path") or ""),
                )
            )
        elif evaluation_sample_count > 0:
            checks.append(
                _build_check(
                    key="evaluation_sample_count",
                    status="fail",
                    message="evaluation set sample count is below the minimum threshold.",
                    actual=evaluation_sample_count,
                    threshold=threshold["min_evaluation_sample_count"],
                    evidence_path=str(entry.get("metrics_path") or ""),
                )
            )
        else:
            checks.append(
                _build_check(
                    key="evaluation_sample_count",
                    status="unknown",
                    message="evaluation set sample count is unavailable.",
                    actual=None,
                    threshold=threshold["min_evaluation_sample_count"],
                    evidence_path=str(entry.get("metrics_path") or ""),
                )
            )
    else:
        checks.append(
            _build_check(
                key="evaluation_sample_count",
                status="unknown",
                message="model metrics are unavailable.",
                actual=None,
                threshold=threshold["min_evaluation_sample_count"],
                evidence_path=str(entry.get("metrics_path") or ""),
            )
        )

    if required_labels:
        if missing_labels:
            checks.append(
                _build_check(
                    key="label_coverage",
                    status="fail",
                    message="model labels are not fully covered by the evaluation set.",
                    actual={
                        "required_labels": required_labels,
                        "covered_labels": label_coverage["covered_labels"],
                        "missing_labels": missing_labels,
                    },
                    threshold="all labels covered",
                    evidence_path=str(entry.get("metrics_path") or ""),
                )
            )
        elif evaluation_sample_count > 0 or evaluation_label_counts:
            checks.append(
                _build_check(
                    key="label_coverage",
                    status="pass",
                    message="model labels are covered by the evaluation set.",
                    actual={
                        "required_labels": required_labels,
                        "covered_labels": label_coverage["covered_labels"],
                        "missing_labels": missing_labels,
                    },
                    threshold="all labels covered",
                    evidence_path=str(entry.get("metrics_path") or ""),
                )
            )
        else:
            checks.append(
                _build_check(
                    key="label_coverage",
                    status="unknown",
                    message="label coverage evidence is unavailable.",
                    actual={
                        "required_labels": required_labels,
                        "covered_labels": [],
                        "missing_labels": required_labels,
                    },
                    threshold="all labels covered",
                    evidence_path=str(entry.get("metrics_path") or ""),
                )
            )
    else:
        checks.append(
            _build_check(
                key="label_coverage",
                status="unknown",
                message="model labels are unavailable.",
                actual=None,
                threshold="all labels covered",
                evidence_path=str(entry.get("metrics_path") or ""),
            )
        )

    performance = {
        key: _metric_value(metrics, key)
        for key in ("mAP50", "precision", "recall")
    }
    performance_thresholds = {
        "mAP50": threshold["min_map50"],
        "precision": threshold["min_precision"],
        "recall": threshold["min_recall"],
    }
    missing_performance = [key for key, value in performance.items() if value is None]
    failed_performance = [
        key for key, value in performance.items()
        if value is not None and value < performance_thresholds[key]
    ]
    checks.append(
        _build_check(
            key="evaluation_performance",
            status="pass" if not missing_performance and not failed_performance else ("unknown" if missing_performance else "fail"),
            message=(
                "evaluation precision, recall, and mAP50 meet the minimum thresholds."
                if not missing_performance and not failed_performance
                else "evaluation performance evidence is missing or below the minimum threshold."
            ),
            actual=performance,
            threshold=performance_thresholds,
            evidence_path=str(entry.get("metrics_path") or ""),
        )
    )

    fire_smoke_labels = sorted(set(required_labels) & FIRE_SMOKE_LABELS)
    image_gate = metrics.get("gate")
    if isinstance(image_gate, dict) and image_gate.get("enabled"):
        checks.append(_build_check(
            key="evaluation_quality_gate",
            status="pass" if image_gate.get("ready") is True and not metrics.get("dry_run") else "fail",
            message="The declared evaluation quality gate must pass before production activation.",
            actual={"ready": image_gate.get("ready"), "blocked_checks": image_gate.get("blocked_checks", [])},
            threshold="ready=true, dry_run=false",
            evidence_path=str(entry.get("metrics_path") or ""),
        ))
    if fire_smoke_labels:
        field_evaluation = metrics.get("field_evaluation") if isinstance(metrics.get("field_evaluation"), dict) else {}
        field_count = int(field_evaluation.get("sample_count") or 0)
        field_counts = field_evaluation.get("label_counts") if isinstance(field_evaluation.get("label_counts"), dict) else {}
        field_coverage = _normalize_label_coverage(fire_smoke_labels, field_counts)
        field_recall = _metric_value(field_evaluation, "recall")
        field_false_alarm_rate = field_evaluation.get("false_alarms_per_camera_day")
        try:
            field_false_alarm_rate = float(field_false_alarm_rate)
        except (TypeError, ValueError):
            field_false_alarm_rate = None
        field_ready = (
            field_count >= threshold["min_fire_smoke_field_sample_count"]
            and not field_coverage["missing_labels"]
            and field_recall is not None
            and field_recall >= 0.95
            and field_false_alarm_rate is not None
            and field_false_alarm_rate <= threshold["max_fire_smoke_false_alarms_per_camera_day"]
            and str(field_evaluation.get("source") or "").strip().lower() == "field"
        )
        checks.append(
            _build_check(
                key="fire_smoke_field_evaluation",
                status="pass" if field_ready else ("unknown" if not field_evaluation else "fail"),
                message=(
                    "fire/smoke field evaluation meets event recall and normal-scene false-alarm thresholds."
                    if field_ready
                    else "fire/smoke production activation requires dedicated field evaluation evidence; generic ROI replay is not sufficient."
                ),
                actual={
                    "sample_count": field_count,
                    "covered_labels": field_coverage["covered_labels"],
                    "missing_labels": field_coverage["missing_labels"],
                    "recall": field_recall,
                    "false_alarms_per_camera_day": field_false_alarm_rate,
                    "source": str(field_evaluation.get("source") or ""),
                },
                threshold={
                    "min_sample_count": threshold["min_fire_smoke_field_sample_count"],
                    "min_recall": 0.95,
                    "max_false_alarms_per_camera_day": threshold["max_fire_smoke_false_alarms_per_camera_day"],
                    "source": "field",
                },
                evidence_path=str(entry.get("metrics_path") or ""),
            )
        )

    if field_replay_report:
        field_replay_pass_rate = field_replay_metrics.get("pass_rate")
        field_replay_ok = bool(field_replay_report.get("ok")) and field_replay_metrics.get("failed") == 0
        field_replay_by_type_pass = all(
            float((item or {}).get("pass_rate") or 0.0) >= threshold["min_field_pass_rate"]
            for item in field_replay_by_type.values()
            if item is not None
        )
        if field_replay_ok and field_replay_by_type_pass and field_replay_pass_rate is not None and float(field_replay_pass_rate) >= threshold["min_field_pass_rate"]:
            checks.append(
                _build_check(
                    key="field_replay",
                    status="pass",
                    message="field replay report meets the minimum threshold.",
                    actual={
                        "ok": bool(field_replay_report.get("ok")),
                        "pass_rate": field_replay_pass_rate,
                        "summary": field_replay_summary,
                    },
                    threshold=threshold["min_field_pass_rate"],
                    evidence_path=field_replay_report_path,
                )
            )
        else:
            checks.append(
                _build_check(
                    key="field_replay",
                    status="fail",
                    message="field replay report does not meet the minimum threshold.",
                    actual={
                        "ok": bool(field_replay_report.get("ok")),
                        "pass_rate": field_replay_pass_rate,
                        "summary": field_replay_summary,
                    },
                    threshold=threshold["min_field_pass_rate"],
                    evidence_path=field_replay_report_path,
                )
            )
    else:
        checks.append(
            _build_check(
                key="field_replay",
                status="unknown",
                message="field replay report is unavailable.",
                actual=None,
                threshold=threshold["min_field_pass_rate"],
                evidence_path="",
            )
        )

    if field_coverage_report:
        field_sample_count = int(field_coverage_summary.get("total_samples") or 0)
        coverage_gap_count = int(field_coverage_summary.get("coverage_gap_count") or 0)
        sample_pool_issue_count = int(field_coverage_summary.get("sample_pool_issue_count") or 0)
        if (
            field_sample_count >= threshold["min_field_sample_count"]
            and coverage_gap_count == 0
            and sample_pool_issue_count == 0
        ):
            checks.append(
                _build_check(
                    key="field_coverage",
                    status="pass",
                    message="field coverage report meets the minimum threshold.",
                    actual={
                        "total_samples": field_sample_count,
                        "coverage_gap_count": coverage_gap_count,
                        "sample_pool_issue_count": sample_pool_issue_count,
                    },
                    threshold={
                        "min_total_samples": threshold["min_field_sample_count"],
                        "max_coverage_gap_count": 0,
                        "max_sample_pool_issue_count": 0,
                    },
                    evidence_path=field_coverage_report_path,
                )
            )
        else:
            checks.append(
                _build_check(
                    key="field_coverage",
                    status="fail",
                    message="field coverage report does not meet the minimum threshold.",
                    actual={
                        "total_samples": field_sample_count,
                        "coverage_gap_count": coverage_gap_count,
                        "sample_pool_issue_count": sample_pool_issue_count,
                    },
                    threshold={
                        "min_total_samples": threshold["min_field_sample_count"],
                        "max_coverage_gap_count": 0,
                        "max_sample_pool_issue_count": 0,
                    },
                    evidence_path=field_coverage_report_path,
                )
            )
    else:
        checks.append(
            _build_check(
                key="field_coverage",
                status="unknown",
                message="field coverage report is unavailable.",
                actual=None,
                threshold={
                    "min_total_samples": threshold["min_field_sample_count"],
                    "max_coverage_gap_count": 0,
                    "max_sample_pool_issue_count": 0,
                },
                evidence_path="",
            )
        )

    ready = all(check.get("status") == "pass" for check in checks)
    status = _visual_model_registration_gate_status(checks)
    return {
        "status": status,
        "ready": ready,
        "summary_text": _visual_model_registration_gate_summary(checks),
        "thresholds": {
            **threshold,
            "min_required_labels": len(required_labels),
        },
        "checks": checks,
        "evidence": {
            "metrics_path": str(entry.get("metrics_path") or ""),
            "field_replay_report_path": field_replay_report_path,
            "field_coverage_report_path": field_coverage_report_path,
        },
        "summary": {
            "evaluation_sample_count": evaluation_sample_count,
            "evaluation_performance": performance,
            "required_labels": required_labels,
            "covered_labels": label_coverage["covered_labels"],
            "missing_labels": missing_labels,
            "fire_smoke_field_evaluation_required": bool(fire_smoke_labels),
            "field_replay_pass_rate": field_replay_metrics.get("pass_rate"),
            "field_replay_total": field_replay_summary.get("total", 0),
            "field_coverage_total_samples": field_coverage_summary.get("total_samples", 0),
            "field_coverage_gap_count": field_coverage_summary.get("coverage_gap_count", 0),
            "field_sample_pool_issue_count": field_coverage_summary.get("sample_pool_issue_count", 0),
        },
    }


def _prepare_visual_model_registry_for_save(registry: dict) -> dict:
    result = dict(registry or {})
    models = {}
    for name, item in dict(result.get("models") or {}).items():
        normalized = dict(item or {})
        normalized.pop("registration_gate", None)
        models[str(name)] = normalized
    result["models"] = models
    result.pop("active_entry", None)
    result.pop("registration_gate", None)
    return result


def load_visual_model_registry(registry_root: str | Path) -> dict:
    index_path = get_visual_model_registry_index_path(registry_root)
    if not index_path.exists():
        return {
            "active_model": "",
            "active_stage": "",
            "active_entry": None,
            "activation_history": [],
            "models": {},
            "updated_at": None,
        }
    registry = json.loads(index_path.read_text(encoding="utf-8"))
    return _enrich_visual_model_registry(registry, registry_root=registry_root, include_runtime_fields=True)


def save_visual_model_registry(registry_root: str | Path, registry: dict) -> dict:
    index_path = get_visual_model_registry_index_path(registry_root)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    registry = _enrich_visual_model_registry(registry, registry_root=registry_root, include_runtime_fields=False)
    registry = _prepare_visual_model_registry_for_save(registry)
    registry["updated_at"] = datetime.now(UTC).isoformat()
    index_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    return _enrich_visual_model_registry(registry, registry_root=registry_root, include_runtime_fields=True)


def _canonical_registry_labels(labels: Optional[Iterable[str]]) -> list[str]:
    normalized = normalize_detect_types(list(labels or []))
    ordered = [label for label in DEFAULT_CAMERA_DETECT_TYPES if label in normalized]
    return ordered or list(DEFAULT_CAMERA_DETECT_TYPES)


def _normalize_history(items: Iterable[dict] | None) -> list[dict]:
    normalized: list[dict] = []
    for raw_item in list(items or []):
        item = dict(raw_item or {})
        model_name = str(item.get("model_name") or "").strip()
        if not model_name:
            continue
        stage = normalize_visual_model_stage(item.get("stage"), default="production")
        normalized.append(
            {
                "model_name": model_name,
                "stage": stage,
                "model_path": str(item.get("model_path") or ""),
                "activated_at": str(item.get("activated_at") or ""),
                "deactivated_at": str(item.get("deactivated_at") or ""),
            }
        )
    return normalized[-MAX_ACTIVATION_HISTORY:]


def _normalize_model_entry(name: str, raw_item: dict, *, registry_root: str | Path | None = None, include_runtime_fields: bool = True) -> dict:
    item = dict(raw_item or {})
    model_name = str(item.get("model_name") or name or "").strip()
    stage = normalize_visual_model_stage(item.get("stage"), default="production")
    labels_path = str(item.get("labels_path") or "")
    raw_labels = list(item.get("labels") or []) or _load_labels_from_path(labels_path)
    metrics_path = str(item.get("metrics_path") or "")
    field_replay_report_path = str(item.get("field_replay_report_path") or "")
    field_coverage_report_path = str(item.get("field_coverage_report_path") or "")
    metrics = item.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        loaded_metrics = _load_json_payload(metrics_path)
        metrics = loaded_metrics if isinstance(loaded_metrics, dict) else (metrics if isinstance(metrics, dict) else {})
    normalized = {
        **item,
        "model_name": model_name,
        "model_path": str(item.get("model_path") or ""),
        "labels": _canonical_registry_labels(raw_labels),
        "labels_path": labels_path,
        "metrics_path": metrics_path,
        "metrics": metrics,
        "evaluation_report_path": str(item.get("evaluation_report_path") or metrics_path),
        "training_output_dir": str(item.get("training_output_dir") or ""),
        "source_dataset_path": str(item.get("source_dataset_path") or ""),
        "field_replay_report_path": field_replay_report_path,
        "field_coverage_report_path": field_coverage_report_path,
        "stage": stage,
        "registered_at": str(item.get("registered_at") or ""),
        "last_activated_at": str(item.get("last_activated_at") or ""),
    }
    if include_runtime_fields:
        normalized["registration_gate"] = _build_visual_model_registration_gate(normalized, registry_root=registry_root)
    else:
        normalized.pop("registration_gate", None)
    return normalized


def _enrich_visual_model_registry(
    registry: dict,
    *,
    registry_root: str | Path | None = None,
    include_runtime_fields: bool = True,
) -> dict:
    result = dict(registry or {})
    raw_models = dict(result.get("models") or {})
    models = {
        str(name): _normalize_model_entry(
            str(name),
            dict(item or {}),
            registry_root=registry_root,
            include_runtime_fields=include_runtime_fields,
        )
        for name, item in raw_models.items()
    }
    result["models"] = models
    result["activation_history"] = _normalize_history(result.get("activation_history") or [])
    active_model = str(result.get("active_model") or "").strip()
    active_entry = models.get(active_model) if active_model else None
    result["active_model"] = active_model if active_entry else ""
    result["active_stage"] = (
        normalize_visual_model_stage(result.get("active_stage"), default=active_entry.get("stage", "production"))
        if active_entry
        else ""
    )
    result["active_entry"] = active_entry if include_runtime_fields else None
    if include_runtime_fields:
        result["registration_gate"] = active_entry.get("registration_gate") if active_entry else None
    else:
        result.pop("registration_gate", None)
    result.setdefault("updated_at", None)
    return result


def register_visual_model(
    registry_root: str | Path,
    model_name: str,
    model_path: str | Path,
    labels: Optional[Iterable[str]] = None,
    labels_path: str | Path | None = None,
    metrics_path: str | Path | None = None,
    evaluation_report_path: str | Path | None = None,
    source_dataset_path: str | Path | None = None,
    training_output_dir: str | Path | None = None,
    field_replay_report_path: str | Path | None = None,
    field_coverage_report_path: str | Path | None = None,
    stage: str | None = DEFAULT_VISUAL_MODEL_STAGE,
) -> dict:
    registry = load_visual_model_registry(registry_root)
    models = dict(registry.get("models") or {})
    name = str(model_name or "").strip()
    if not name:
        raise ValueError("model_name is required")
    normalized_stage = normalize_visual_model_stage(stage)
    previous = dict(models.get(name) or {})
    project_root = _project_root_from_registry_root(registry_root)
    labels_file = _resolve_path(labels_path)
    resolved_metrics_path = _resolve_path(metrics_path)
    resolved_field_replay_report_path = _resolve_path(field_replay_report_path) or _latest_named_report(
        project_root / "logs" if project_root else None,
        FIELD_REPLAY_REPORT_FILENAME,
    )
    resolved_field_coverage_report_path = _resolve_path(field_coverage_report_path) or _latest_named_report(
        project_root / "logs" if project_root else None,
        FIELD_COVERAGE_REPORT_FILENAME,
    )
    resolved_labels = (
        list(labels or [])
        or _load_labels_from_path(labels_file)
        or list(previous.get("labels") or [])
    )

    models[name] = {
        **previous,
        "model_name": name,
        "model_path": _resolve_path(model_path),
        "labels": _canonical_registry_labels(resolved_labels),
        "labels_path": labels_file or str(previous.get("labels_path") or ""),
        "metrics_path": resolved_metrics_path or str(previous.get("metrics_path") or ""),
        "evaluation_report_path": _resolve_path(evaluation_report_path) or resolved_metrics_path or str(previous.get("evaluation_report_path") or ""),
        "source_dataset_path": _resolve_path(source_dataset_path) or str(previous.get("source_dataset_path") or ""),
        "training_output_dir": _resolve_path(training_output_dir) or str(previous.get("training_output_dir") or ""),
        "field_replay_report_path": resolved_field_replay_report_path or str(previous.get("field_replay_report_path") or ""),
        "field_coverage_report_path": resolved_field_coverage_report_path or str(previous.get("field_coverage_report_path") or ""),
        "stage": normalized_stage,
        "registered_at": previous.get("registered_at") or datetime.now(UTC).isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    registry["models"] = models
    if not registry.get("active_model"):
        initial_entry = _normalize_model_entry(name, models[name], registry_root=registry_root)
        initial_gate_ready = initial_entry.get("registration_gate", {}).get("ready") is True
        if normalized_stage == "production" and not initial_gate_ready:
            return save_visual_model_registry(registry_root, registry)
        registry["active_model"] = name
        registry["active_stage"] = normalized_stage
        models[name]["last_activated_at"] = datetime.now(UTC).isoformat()
    return save_visual_model_registry(registry_root, registry)


def set_active_visual_model(registry_root: str | Path, model_name: str, stage: str | None = None) -> dict:
    registry = load_visual_model_registry(registry_root)
    name = str(model_name or "").strip()
    if name not in (registry.get("models") or {}):
        raise ValueError(f"visual model is not registered: {name}")
    models = dict(registry.get("models") or {})
    selected = dict(models[name])
    selected_stage = normalize_visual_model_stage(stage, default=selected.get("stage") or DEFAULT_VISUAL_MODEL_STAGE)
    _ensure_visual_model_activation_allowed(name, selected, selected_stage)
    previous_name = str(registry.get("active_model") or "").strip()
    previous_stage = str(registry.get("active_stage") or "").strip()
    if previous_name and (previous_name != name or previous_stage != selected_stage):
        previous = dict(models.get(previous_name) or {})
        history = _normalize_history(registry.get("activation_history") or [])
        history.append(
            {
                "model_name": previous_name,
                "stage": previous_stage or previous.get("stage", "production"),
                "model_path": previous.get("model_path", ""),
                "activated_at": previous.get("last_activated_at", ""),
                "deactivated_at": datetime.now(UTC).isoformat(),
            }
        )
        registry["activation_history"] = history[-MAX_ACTIVATION_HISTORY:]
    selected["stage"] = selected_stage
    selected["last_activated_at"] = datetime.now(UTC).isoformat()
    models[name] = selected
    registry["models"] = models
    registry["active_model"] = name
    registry["active_stage"] = selected_stage
    return save_visual_model_registry(registry_root, registry)


def rollback_visual_model(registry_root: str | Path) -> dict:
    registry = load_visual_model_registry(registry_root)
    history = _normalize_history(registry.get("activation_history") or [])
    if not history:
        raise ValueError("no previous visual model activation is available")
    models = dict(registry.get("models") or {})
    current_name = str(registry.get("active_model") or "").strip()
    # Repeated activation records can leave the current model at the end of
    # history. A rollback must select an actual previous version.
    target_index = next(
        (index for index in range(len(history) - 1, -1, -1) if history[index]["model_name"] != current_name),
        None,
    )
    if target_index is None:
        raise ValueError("no distinct previous visual model activation is available")
    target = history.pop(target_index)
    target_name = target["model_name"]
    if target_name not in models:
        raise ValueError(f"previous visual model is not registered: {target_name}")
    if current_name and current_name in models:
        current = dict(models[current_name])
        history.append(
            {
                "model_name": current_name,
                "stage": registry.get("active_stage") or current.get("stage", DEFAULT_VISUAL_MODEL_STAGE),
                "model_path": current.get("model_path", ""),
                "activated_at": current.get("last_activated_at", ""),
                "deactivated_at": datetime.now(UTC).isoformat(),
            }
        )
    selected = dict(models[target_name])
    selected["stage"] = target["stage"]
    selected["last_activated_at"] = datetime.now(UTC).isoformat()
    models[target_name] = selected
    registry["models"] = models
    registry["active_model"] = target_name
    registry["active_stage"] = target["stage"]
    registry["activation_history"] = history[-MAX_ACTIVATION_HISTORY:]
    return save_visual_model_registry(registry_root, registry)
