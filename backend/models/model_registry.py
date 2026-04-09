"""Local visual model registry helpers."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable, Optional

from .camera import DEFAULT_CAMERA_DETECT_TYPES, normalize_detect_types


def get_visual_model_registry_index_path(registry_root: str | Path) -> Path:
    return Path(registry_root).resolve() / "index.json"


def load_visual_model_registry(registry_root: str | Path) -> dict:
    index_path = get_visual_model_registry_index_path(registry_root)
    if not index_path.exists():
        return {
            "active_model": "",
            "models": {},
            "updated_at": None,
        }
    return json.loads(index_path.read_text(encoding="utf-8"))


def save_visual_model_registry(registry_root: str | Path, registry: dict) -> dict:
    index_path = get_visual_model_registry_index_path(registry_root)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    registry = dict(registry)
    registry["updated_at"] = datetime.now(UTC).isoformat()
    index_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    return registry


def _canonical_registry_labels(labels: Optional[Iterable[str]]) -> list[str]:
    normalized = normalize_detect_types(list(labels or []))
    ordered = [label for label in DEFAULT_CAMERA_DETECT_TYPES if label in normalized]
    return ordered or list(DEFAULT_CAMERA_DETECT_TYPES)


def register_visual_model(
    registry_root: str | Path,
    model_name: str,
    model_path: str | Path,
    labels: Optional[Iterable[str]] = None,
    metrics_path: str | Path | None = None,
    source_dataset_path: str | Path | None = None,
) -> dict:
    registry = load_visual_model_registry(registry_root)
    models = dict(registry.get("models") or {})
    name = str(model_name or "").strip()
    if not name:
        raise ValueError("model_name is required")

    models[name] = {
        "model_name": name,
        "model_path": str(Path(model_path).resolve()),
        "labels": _canonical_registry_labels(labels),
        "metrics_path": str(Path(metrics_path).resolve()) if metrics_path else "",
        "source_dataset_path": str(source_dataset_path or ""),
        "registered_at": datetime.now(UTC).isoformat(),
    }
    registry["models"] = models
    if not registry.get("active_model"):
        registry["active_model"] = name
    return save_visual_model_registry(registry_root, registry)


def set_active_visual_model(registry_root: str | Path, model_name: str) -> dict:
    registry = load_visual_model_registry(registry_root)
    name = str(model_name or "").strip()
    if name not in (registry.get("models") or {}):
        raise ValueError(f"visual model is not registered: {name}")
    registry["active_model"] = name
    return save_visual_model_registry(registry_root, registry)
