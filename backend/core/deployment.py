import hashlib
import importlib.util
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Dict, List, Optional

from ..models.config import SystemConfig
from .security import DEFAULT_PASSWORD_HASH, DEFAULT_SESSION_SECRET


FRONTEND_BUILD_MANIFEST_NAME = "build-manifest.json"


def get_frontend_dist_path() -> Path:
    return Path(os.environ.get("MONITOR_FRONTEND_DIST", "./frontend/dist")).resolve()


def get_frontend_entrypoint() -> Path:
    return get_frontend_dist_path() / "index.html"


def get_frontend_build_manifest_path() -> Path:
    return get_frontend_dist_path() / FRONTEND_BUILD_MANIFEST_NAME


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


def get_frontend_source_path(config_path: str) -> Path:
    override = os.environ.get("MONITOR_FRONTEND_SOURCE", "").strip()
    if override:
        return Path(override).resolve()
    return (_get_deployment_root(config_path) / "frontend" / "src").resolve()


def _resolve_frontend_root(source_path: Path) -> tuple[Path, Path]:
    if source_path.name.lower() == "src":
        return source_path.parent.resolve(), source_path.resolve()
    candidate = (source_path / "src").resolve()
    if candidate.exists():
        return source_path.resolve(), candidate
    return source_path.resolve(), source_path.resolve()


def _iter_frontend_fingerprint_files(source_path: Path) -> List[Path]:
    frontend_root, source_root = _resolve_frontend_root(source_path)
    files: List[Path] = []
    for name in ("package.json", "package-lock.json", "vite.config.js", "vite.config.mjs", "vite.config.ts"):
        candidate = frontend_root / name
        if candidate.exists():
            files.append(candidate)
    if source_root.exists():
        files.extend(path for path in sorted(source_root.rglob("*")) if path.is_file())
    deduped: Dict[str, Path] = {}
    for path in files:
        deduped[path.resolve().as_posix()] = path
    return list(deduped.values())


def calculate_frontend_source_hash(source_path: Path) -> Optional[str]:
    if not source_path.exists():
        return None

    frontend_root, _ = _resolve_frontend_root(source_path)
    digest = hashlib.sha256()
    fingerprint_files = _iter_frontend_fingerprint_files(source_path)
    if not fingerprint_files:
        return None

    for path in fingerprint_files:
        relative = path.resolve().relative_to(frontend_root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def read_frontend_build_manifest(dist_path: Optional[Path] = None) -> Optional[Dict]:
    manifest_path = (dist_path or get_frontend_dist_path()) / FRONTEND_BUILD_MANIFEST_NAME
    if not manifest_path.exists():
        return None
    try:
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def write_frontend_build_manifest(dist_path: Path, source_path: Path) -> Dict:
    dist_path = dist_path.resolve()
    source_path = source_path.resolve()
    frontend_root, _ = _resolve_frontend_root(source_path)
    source_hash = calculate_frontend_source_hash(source_path)
    if not source_hash:
        raise ValueError(f"Unable to fingerprint frontend sources under {source_path}")

    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source_root": str(source_path),
        "frontend_root": str(frontend_root),
        "source_hash": source_hash,
    }
    manifest_path = dist_path / FRONTEND_BUILD_MANIFEST_NAME
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def validate_frontend_build_current(config_path: str) -> tuple[bool, Optional[str], Dict[str, Optional[str]]]:
    source_path = get_frontend_source_path(config_path)
    manifest_path = get_frontend_build_manifest_path()
    current_hash = calculate_frontend_source_hash(source_path) if source_path.exists() else None
    manifest = read_frontend_build_manifest()
    manifest_hash = str((manifest or {}).get("source_hash", "")).strip() or None

    details = {
        "frontend_source_path": str(source_path),
        "frontend_build_manifest_path": str(manifest_path),
        "frontend_source_hash": current_hash,
        "frontend_manifest_hash": manifest_hash,
    }

    if not source_path.exists():
        return True, None, details
    if current_hash is None:
        return False, "Frontend source files could not be fingerprinted.", details
    if manifest is None:
        return False, "Frontend build manifest is missing while frontend sources are present.", details
    if manifest_hash != current_hash:
        return False, "Frontend build output is stale compared to current sources.", details
    return True, None, details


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
        "frontend_manifest": get_frontend_build_manifest_path(),
        "frontend_source": get_frontend_source_path(config_path),
        "visual_model_file": _resolve_from_root(deployment_root, runtime_config.visual_model_path) if str(getattr(runtime_config, "visual_model_path", "")).strip() else None,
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


def detect_websocket_runtime_support() -> tuple[bool, str]:
    for module_name in ("websockets", "wsproto"):
        if importlib.util.find_spec(module_name) is not None:
            return True, module_name
    return False, ""


def collect_disk_space(path: Path, warning_threshold_gb: float) -> dict:
    usage = shutil.disk_usage(path)
    free_gb = usage.free / (1024 ** 3)
    return {
        "disk_total_bytes": int(usage.total),
        "disk_used_bytes": int(usage.used),
        "disk_free_bytes": int(usage.free),
        "disk_free_gb": round(free_gb, 2),
        "disk_free_warning_gb": float(warning_threshold_gb or 0),
        "disk_free_ok": free_gb >= float(warning_threshold_gb or 0),
    }


def collect_delivery_readiness(
    system_config: Optional[SystemConfig],
    config_path: str,
) -> Dict:
    runtime_config = system_config or SystemConfig()
    paths = resolve_runtime_paths(runtime_config, config_path)
    frontend_build_current, frontend_build_issue, frontend_build_details = validate_frontend_build_current(config_path)
    websocket_runtime_supported, websocket_runtime_provider = detect_websocket_runtime_support()
    disk_space = collect_disk_space(paths["deployment_root"], getattr(runtime_config, "disk_free_warning_gb", 5.0))

    checks = {
        "config_path": str(paths["config_file"]),
        "config_exists": paths["config_file"].exists(),
        "db_path": str(paths["db_file"]),
        "db_parent_writable": _is_directory_writable(paths["db_dir"]),
        "model_path": str(paths["model_file"]),
        "model_exists": paths["model_file"].exists(),
        "frontend_dist_path": str(paths["frontend_dist"]),
        "frontend_built": paths["frontend_entrypoint"].exists(),
        "frontend_source_path": str(paths["frontend_source"]),
        "frontend_manifest_path": str(paths["frontend_manifest"]),
        "frontend_build_current": frontend_build_current,
        "visual_model_path": str(paths["visual_model_file"]) if paths["visual_model_file"] else "",
        "visual_model_configured": bool(paths["visual_model_file"]),
        "visual_model_exists": bool(paths["visual_model_file"] and paths["visual_model_file"].exists()),
        "log_path": str(paths["log_dir"]),
        "log_path_writable": _is_directory_writable(paths["log_dir"]),
        "backup_path": str(paths["backup_dir"]),
        "backup_path_writable": _is_directory_writable(paths["backup_dir"]),
        "auth_enabled": bool(runtime_config.auth_enabled),
        "auth_password_hash_configured": bool(runtime_config.auth_password_hash and runtime_config.auth_password_hash != DEFAULT_PASSWORD_HASH),
        "session_secret_configured": bool(runtime_config.session_secret and runtime_config.session_secret != DEFAULT_SESSION_SECRET),
        "websocket_runtime_supported": websocket_runtime_supported,
        "websocket_runtime_provider": websocket_runtime_provider,
    }
    checks.update(disk_space)
    checks.update(frontend_build_details)

    issues: List[Dict[str, str]] = []
    if not checks["config_exists"]:
        issues.append({"check": "config_exists", "message": "Config file is missing."})
    if not checks["db_parent_writable"]:
        issues.append({"check": "db_parent_writable", "message": "Database directory is not writable."})
    if not checks["model_exists"]:
        issues.append({"check": "model_exists", "message": "Model file is missing."})
    if not checks["frontend_built"]:
        issues.append({"check": "frontend_built", "message": "Frontend build output is missing."})
    if checks["frontend_built"] and not checks["frontend_build_current"]:
        issues.append({"check": "frontend_build_current", "message": frontend_build_issue or "Frontend build output is stale."})
    if checks["visual_model_configured"] and not checks["visual_model_exists"]:
        issues.append({"check": "visual_model_exists", "message": "Configured visual model file is missing."})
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
    if not checks["websocket_runtime_supported"]:
        issues.append({"check": "websocket_runtime_supported", "message": "WebSocket runtime dependency is missing. Install websockets or wsproto."})
    if not checks["disk_free_ok"]:
        issues.append({"check": "disk_free_ok", "message": "Free disk space is below warning threshold."})

    return {
        "ready": len(issues) == 0,
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": checks,
        "issues": issues,
    }
