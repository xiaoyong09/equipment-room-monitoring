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
    return _enrich_visual_model_registry(registry)


def save_visual_model_registry(registry_root: str | Path, registry: dict) -> dict:
    index_path = get_visual_model_registry_index_path(registry_root)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    registry = _enrich_visual_model_registry(registry)
    registry.pop("active_entry", None)
    registry["updated_at"] = datetime.now(UTC).isoformat()
    index_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    return _enrich_visual_model_registry(registry)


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


def _normalize_model_entry(name: str, raw_item: dict) -> dict:
    item = dict(raw_item or {})
    model_name = str(item.get("model_name") or name or "").strip()
    stage = normalize_visual_model_stage(item.get("stage"), default="production")
    labels_path = str(item.get("labels_path") or "")
    raw_labels = list(item.get("labels") or []) or _load_labels_from_path(labels_path)
    metrics_path = str(item.get("metrics_path") or "")
    metrics = item.get("metrics")
    if not isinstance(metrics, dict):
        loaded_metrics = _load_json_payload(metrics_path)
        metrics = loaded_metrics if isinstance(loaded_metrics, dict) else {}
    return {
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
        "stage": stage,
        "registered_at": str(item.get("registered_at") or ""),
        "last_activated_at": str(item.get("last_activated_at") or ""),
    }


def _enrich_visual_model_registry(registry: dict) -> dict:
    result = dict(registry or {})
    raw_models = dict(result.get("models") or {})
    models = {
        str(name): _normalize_model_entry(str(name), dict(item or {}))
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
    result["active_entry"] = active_entry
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
    stage: str | None = DEFAULT_VISUAL_MODEL_STAGE,
) -> dict:
    registry = load_visual_model_registry(registry_root)
    models = dict(registry.get("models") or {})
    name = str(model_name or "").strip()
    if not name:
        raise ValueError("model_name is required")
    normalized_stage = normalize_visual_model_stage(stage)
    previous = dict(models.get(name) or {})
    labels_file = _resolve_path(labels_path)
    resolved_metrics_path = _resolve_path(metrics_path)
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
        "stage": normalized_stage,
        "registered_at": previous.get("registered_at") or datetime.now(UTC).isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    registry["models"] = models
    if not registry.get("active_model"):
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
    target = history.pop()
    models = dict(registry.get("models") or {})
    target_name = target["model_name"]
    if target_name not in models:
        raise ValueError(f"previous visual model is not registered: {target_name}")
    current_name = str(registry.get("active_model") or "").strip()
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
