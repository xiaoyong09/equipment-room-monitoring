import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Dict, List, Optional

from ..models.config import SystemConfig
from .security import DEFAULT_PASSWORD_HASH, DEFAULT_SESSION_SECRET


def get_frontend_dist_path() -> Path:
    return Path(os.environ.get("MONITOR_FRONTEND_DIST", "./frontend/dist")).resolve()


def get_frontend_entrypoint() -> Path:
    return get_frontend_dist_path() / "index.html"


def _get_deployment_root(config_path: str) -> Path:
    config_file = Path(config_path).resolve()
    if config_file.parent.name.lower() == "config":
        return config_file.parent.parent
    return config_file.parent


def _resolve_from_root(root: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate.resolve()
    return (root / candidate).resolve()


def resolve_frontend_path(request_path: str = "") -> Optional[Path]:
    dist_path = get_frontend_dist_path()
    entrypoint = get_frontend_entrypoint()
    if not entrypoint.exists():
        return None

    if not request_path:
        return entrypoint

    candidate = (dist_path / request_path).resolve()
    try:
        candidate.relative_to(dist_path)
    except ValueError:
        return None

    if candidate.is_file():
        return candidate

    return entrypoint


def resolve_runtime_paths(
    system_config: Optional[SystemConfig],
    config_path: str,
) -> Dict[str, Path]:
    runtime_config = system_config or SystemConfig()
    config_file = Path(config_path).resolve()
    deployment_root = _get_deployment_root(config_path)
    return {
        "config_file": config_file,
        "config_dir": config_file.parent,
        "deployment_root": deployment_root,
        "db_file": _resolve_from_root(deployment_root, runtime_config.db_path),
        "db_dir": _resolve_from_root(deployment_root, runtime_config.db_path).parent,
        "model_file": _resolve_from_root(deployment_root, runtime_config.model_path),
        "log_dir": _resolve_from_root(deployment_root, runtime_config.log_path),
        "backup_dir": _resolve_from_root(deployment_root, runtime_config.backup_path),
        "frontend_dist": get_frontend_dist_path(),
        "frontend_entrypoint": get_frontend_entrypoint(),
    }


def ensure_runtime_directories(
    system_config: Optional[SystemConfig],
    config_path: str,
) -> Dict[str, Path]:
    paths = resolve_runtime_paths(system_config, config_path)
    for key in ("config_dir", "db_dir", "log_dir", "backup_dir"):
        paths[key].mkdir(parents=True, exist_ok=True)
    return paths


def _is_directory_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def collect_delivery_readiness(
    system_config: Optional[SystemConfig],
    config_path: str,
) -> Dict:
    runtime_config = system_config or SystemConfig()
    paths = resolve_runtime_paths(runtime_config, config_path)

    checks = {
        "config_path": str(paths["config_file"]),
        "config_exists": paths["config_file"].exists(),
        "db_path": str(paths["db_file"]),
        "db_parent_writable": _is_directory_writable(paths["db_dir"]),
        "model_path": str(paths["model_file"]),
        "model_exists": paths["model_file"].exists(),
        "frontend_dist_path": str(paths["frontend_dist"]),
        "frontend_built": paths["frontend_entrypoint"].exists(),
        "log_path": str(paths["log_dir"]),
        "log_path_writable": _is_directory_writable(paths["log_dir"]),
        "backup_path": str(paths["backup_dir"]),
        "backup_path_writable": _is_directory_writable(paths["backup_dir"]),
        "auth_enabled": bool(runtime_config.auth_enabled),
        "auth_password_hash_configured": bool(runtime_config.auth_password_hash and runtime_config.auth_password_hash != DEFAULT_PASSWORD_HASH),
        "session_secret_configured": bool(runtime_config.session_secret and runtime_config.session_secret != DEFAULT_SESSION_SECRET),
    }

    issues: List[Dict[str, str]] = []
    if not checks["config_exists"]:
        issues.append({"check": "config_exists", "message": "Config file is missing."})
    if not checks["db_parent_writable"]:
        issues.append({"check": "db_parent_writable", "message": "Database directory is not writable."})
    if not checks["model_exists"]:
        issues.append({"check": "model_exists", "message": "Model file is missing."})
    if not checks["frontend_built"]:
        issues.append({"check": "frontend_built", "message": "Frontend build output is missing."})
    if not checks["log_path_writable"]:
        issues.append({"check": "log_path_writable", "message": "Log directory is not writable."})
    if not checks["backup_path_writable"]:
        issues.append({"check": "backup_path_writable", "message": "Backup directory is not writable."})
    if not checks["auth_enabled"]:
        issues.append({"check": "auth_enabled", "message": "Authentication is disabled."})
    if checks["auth_enabled"] and not checks["auth_password_hash_configured"]:
        issues.append({"check": "auth_password_hash_configured", "message": "Auth password hash is not configured."})
    if checks["auth_enabled"] and not checks["session_secret_configured"]:
        issues.append({"check": "session_secret_configured", "message": "Session secret is not configured."})

    return {
        "ready": len(issues) == 0,
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": checks,
        "issues": issues,
    }
