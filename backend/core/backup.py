"""
Runtime backup helpers for delivery deployments.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from typing import Dict, Optional

from ..models.config import SystemConfig


def _sha256sum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_file(source: Path, destination: Path) -> Dict[str, object]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return {
        "exists": True,
        "source": str(source),
        "destination": str(destination),
        "size_bytes": destination.stat().st_size,
        "sha256": _sha256sum(destination),
    }


def _backup_sqlite_database(source: Path, destination: Path) -> Dict[str, object]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_connection:
        with sqlite3.connect(destination) as destination_connection:
            source_connection.backup(destination_connection)
    return {
        "exists": True,
        "source": str(source),
        "destination": str(destination),
        "size_bytes": destination.stat().st_size,
        "sha256": _sha256sum(destination),
    }


def _copy_directory(source: Path, destination: Path) -> Dict[str, object]:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    file_count = sum(1 for path in destination.rglob("*") if path.is_file())
    return {
        "exists": True,
        "source": str(source),
        "destination": str(destination),
        "file_count": file_count,
    }


def _allocate_backup_directory(target_root: Path, timestamp: str) -> Path:
    base_name = f"monitor-backup-{timestamp}"
    candidate = target_root / base_name
    suffix = 1
    while candidate.exists():
        candidate = target_root / f"{base_name}-{suffix}"
        suffix += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def _is_same_or_child_path(candidate: Path, parent: Path) -> bool:
    try:
        candidate.relative_to(parent)
        return True
    except ValueError:
        return False


def _path_has_git_part(path: Path) -> bool:
    return any(part.lower() == ".git" for part in path.parts)


def _looks_like_source_checkout(path: Path) -> bool:
    if not path.exists() or not path.is_dir():
        return False
    if (path / ".git").exists():
        return True
    source_markers = ["main.py", "backend", "frontend", "scripts", "tests"]
    return all((path / marker).exists() for marker in source_markers)


def _assert_safe_restore_root(backup_dir: Path, restore_root: Path) -> None:
    if _path_has_git_part(restore_root):
        raise ValueError(f"Unsafe restore root points inside Git metadata: {restore_root}")
    if _looks_like_source_checkout(restore_root):
        raise ValueError(f"Unsafe restore root looks like a source checkout: {restore_root}")
    if _is_same_or_child_path(restore_root, backup_dir):
        raise ValueError(f"Unsafe restore root is inside the backup directory: {restore_root}")
    if _is_same_or_child_path(backup_dir, restore_root):
        raise ValueError(f"Unsafe restore root contains the backup directory: {restore_root}")


def create_runtime_backup(
    system_config: SystemConfig,
    config_path: str,
    backup_root: Optional[Path] = None,
    include_model: bool = False,
    include_frontend: bool = False,
    frontend_dist: Optional[Path] = None,
) -> Dict[str, object]:
    config_file = Path(config_path).resolve()
    database_file = Path(system_config.db_path).resolve()
    model_file = Path(system_config.model_path).resolve()
    frontend_dist_path = Path(frontend_dist or "./frontend/dist").resolve()
    target_root = Path(backup_root or system_config.backup_path).resolve()
    target_root.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    backup_dir = _allocate_backup_directory(target_root, timestamp)

    issues = []
    files: Dict[str, Dict[str, object]] = {
        "config": {
            "exists": False,
            "source": str(config_file),
        },
        "database": {
            "exists": False,
            "source": str(database_file),
        },
        "model": {
            "exists": False,
            "source": str(model_file),
            "included": include_model,
        },
        "frontend_dist": {
            "exists": False,
            "source": str(frontend_dist_path),
            "included": include_frontend,
        },
    }

    if config_file.exists():
        files["config"] = _copy_file(config_file, backup_dir / "config" / config_file.name)
    else:
        issues.append({"check": "config_exists", "message": "Config file is missing."})

    if database_file.exists():
        files["database"] = _backup_sqlite_database(
            database_file,
            backup_dir / "data" / database_file.name,
        )
    else:
        issues.append({"check": "database_exists", "message": "Database file is missing."})

    if include_model:
        if model_file.exists():
            copied_model = _copy_file(model_file, backup_dir / "model" / model_file.name)
            copied_model["included"] = True
            files["model"] = copied_model
        else:
            issues.append({"check": "model_exists", "message": "Model file is missing."})

    if include_frontend:
        entrypoint = frontend_dist_path / "index.html"
        if frontend_dist_path.exists() and entrypoint.exists():
            copied_frontend = _copy_directory(frontend_dist_path, backup_dir / "frontend" / "dist")
            copied_frontend["included"] = True
            files["frontend_dist"] = copied_frontend
        else:
            issues.append({"check": "frontend_built", "message": "Frontend build output is missing."})

    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "ready": len(issues) == 0,
        "backup_dir": str(backup_dir),
        "config_path": str(config_file),
        "files": files,
        "issues": issues,
    }

    manifest_path = backup_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "ready": manifest["ready"],
        "backup_dir": str(backup_dir),
        "manifest_path": str(manifest_path),
        "issues": issues,
    }


def restore_runtime_backup(
    backup_dir: Path,
    restore_root: Path,
    overwrite: bool = False,
) -> Dict[str, object]:
    backup_dir = Path(backup_dir).resolve()
    restore_root = Path(restore_root).resolve()
    _assert_safe_restore_root(backup_dir, restore_root)
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Backup manifest is missing: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    restore_root.mkdir(parents=True, exist_ok=True)

    restored_paths: Dict[str, str] = {}
    issues = []

    config_backup_path = Path(manifest["files"]["config"].get("destination", ""))
    db_backup_path = Path(manifest["files"]["database"].get("destination", ""))
    model_backup_path = Path(manifest["files"]["model"].get("destination", ""))
    frontend_backup_path = Path(manifest["files"].get("frontend_dist", {}).get("destination", ""))

    target_config_path = restore_root / "config" / config_backup_path.name
    target_db_path = restore_root / "data" / db_backup_path.name
    target_model_path = restore_root / "assets" / "models" / model_backup_path.name if model_backup_path.name else None
    target_frontend_dist = restore_root / "frontend" / "dist"

    for target_path in [target_config_path, target_db_path, target_model_path]:
        if target_path and target_path.exists() and not overwrite:
            raise FileExistsError(f"Restore target already exists: {target_path}")
    if target_frontend_dist.exists() and not overwrite:
        raise FileExistsError(f"Restore target already exists: {target_frontend_dist}")

    if config_backup_path.exists():
        target_config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(config_backup_path, target_config_path)
        restored_paths["config"] = str(target_config_path)
    else:
        issues.append({"check": "config_backup_exists", "message": "Config artifact is missing in backup."})

    if db_backup_path.exists():
        target_db_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db_backup_path, target_db_path)
        restored_paths["database"] = str(target_db_path)
    else:
        issues.append({"check": "database_backup_exists", "message": "Database artifact is missing in backup."})

    model_included = bool(manifest["files"].get("model", {}).get("included"))
    if model_included and model_backup_path.exists() and target_model_path is not None:
        target_model_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(model_backup_path, target_model_path)
        restored_paths["model"] = str(target_model_path)
    elif model_included:
        issues.append({"check": "model_backup_exists", "message": "Model artifact is missing in backup."})

    frontend_included = bool(manifest["files"].get("frontend_dist", {}).get("included"))
    if frontend_included and frontend_backup_path.exists():
        if target_frontend_dist.exists():
            shutil.rmtree(target_frontend_dist)
        target_frontend_dist.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(frontend_backup_path, target_frontend_dist)
        restored_paths["frontend_dist"] = str(target_frontend_dist)
    elif frontend_included:
        issues.append({"check": "frontend_backup_exists", "message": "Frontend artifact is missing in backup."})

    if "config" in restored_paths:
        restored_config = SystemConfig.load(str(target_config_path))
        restored_config.db_path = f"./data/{target_db_path.name}"
        if "model" in restored_paths:
            restored_config.model_path = f"./assets/models/{Path(restored_paths['model']).name}"
        restored_config.save(str(target_config_path))

    return {
        "ready": len(issues) == 0,
        "restore_root": str(restore_root),
        "manifest_path": str(manifest_path),
        "restored_paths": restored_paths,
        "issues": issues,
    }
