import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Dict, List, Optional

from ..models.camera import build_camera_config, CameraConfig
from ..models.config import SystemConfig
from ..services.database import DatabaseConnectionFactory
from .distribution import WINDOWS_RUNTIME_SUPPORT_DLLS
from .gateway_adapter import validate_gateway_protocol_plugin_package
from .security import DEFAULT_PASSWORD_HASH, is_secure_session_secret


FRONTEND_BUILD_MANIFEST_NAME = "build-manifest.json"
FIRE_SMOKE_DETECT_TYPES = {"fire", "smoke"}
CAMERA_CONFIG_FIELD_NAMES = {field.name for field in fields(CameraConfig)}
REQUIRED_RUNTIME_ENTRYPOINT_FILES = (
    "scripts/generate_operations_acceptance_report.py",
    "scripts/generate_field_closure_pack.py",
)


def _truthy_env(value: str) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _resolve_local_command_path(raw_path: str) -> str:
    candidate = str(raw_path or "").strip()
    if not candidate:
        return ""
    path = Path(candidate)
    if path.is_absolute():
        return str(path.resolve()) if path.exists() else ""
    resolved = Path.cwd() / path
    if resolved.exists():
        return str(resolved.resolve())
    return ""


def probe_postgresql_connection(factory: DatabaseConnectionFactory) -> Dict[str, str | bool]:
    connection = None
    try:
        connection = factory.connect()
        cursor = connection.cursor()
        cursor.execute("SELECT 1 AS ok")
        row = cursor.fetchone()
        if isinstance(row, dict):
            ok_value = row.get("ok")
        elif hasattr(row, "__getitem__"):
            try:
                ok_value = row["ok"]
            except Exception:
                ok_value = row[0]
        else:
            ok_value = 0
        return {"ok": int(ok_value) == 1, "error": ""}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def resolve_ffmpeg_command(runtime_config: Optional[SystemConfig] = None) -> str:
    system_config = runtime_config or SystemConfig()
    configured = str(getattr(system_config, "ffmpeg_path", "") or "").strip()
    env_override = str(os.environ.get("MONITOR_FFMPEG_PATH", "") or "").strip()

    candidates: List[str] = []
    if env_override:
        candidates.append(env_override)
    if configured:
        candidates.append(configured)
    candidates.extend(
        [
            "./bin/ffmpeg.exe",
            "./bin/ffmpeg",
            "./runtime/bin/ffmpeg.exe",
            "./runtime/bin/ffmpeg",
        ]
    )

    for raw_candidate in candidates:
        resolved = _resolve_local_command_path(raw_candidate)
        if resolved:
            return resolved

    return "ffmpeg"


def is_ffmpeg_available(runtime_config: Optional[SystemConfig] = None) -> bool:
    command = resolve_ffmpeg_command(runtime_config)
    if command.lower() == "ffmpeg":
        return shutil.which("ffmpeg") is not None
    return Path(command).exists()


def get_frontend_dist_path(
    config_path: Optional[str] = None,
    dist_path: Optional[str | Path] = None,
) -> Path:
    if dist_path is not None:
        return Path(dist_path).resolve()

    override = os.environ.get("MONITOR_FRONTEND_DIST", "").strip()
    if override:
        return Path(override).resolve()

    if config_path:
        return (_get_deployment_root(config_path) / "frontend" / "dist").resolve()

    return Path("./frontend/dist").resolve()


def get_frontend_entrypoint(
    config_path: Optional[str] = None,
    dist_path: Optional[str | Path] = None,
) -> Path:
    return get_frontend_dist_path(config_path=config_path, dist_path=dist_path) / "index.html"


def get_frontend_build_manifest_path(
    config_path: Optional[str] = None,
    dist_path: Optional[str | Path] = None,
) -> Path:
    return get_frontend_dist_path(config_path=config_path, dist_path=dist_path) / FRONTEND_BUILD_MANIFEST_NAME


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


def get_frontend_source_path(
    config_path: str,
    source_path: Optional[str | Path] = None,
) -> Path:
    if source_path is not None:
        return Path(source_path).resolve()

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


def read_frontend_build_manifest(
    dist_path: Optional[Path] = None,
    config_path: Optional[str] = None,
) -> Optional[Dict]:
    manifest_path = get_frontend_build_manifest_path(config_path=config_path, dist_path=dist_path)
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


def validate_frontend_build_current(
    config_path: str,
    dist_path: Optional[str | Path] = None,
    source_path: Optional[str | Path] = None,
) -> tuple[bool, Optional[str], Dict[str, Optional[str]]]:
    source_path = get_frontend_source_path(config_path, source_path=source_path)
    manifest_path = get_frontend_build_manifest_path(config_path=config_path, dist_path=dist_path)
    current_hash = calculate_frontend_source_hash(source_path) if source_path.exists() else None
    manifest = read_frontend_build_manifest(
        dist_path=manifest_path.parent,
        config_path=config_path,
    )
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
        "alarm_audio_dir": _resolve_from_root(deployment_root, getattr(runtime_config, "alarm_audio_dir", "./data/alarm_audio")),
        "frontend_dist": get_frontend_dist_path(config_path),
        "frontend_entrypoint": get_frontend_entrypoint(config_path),
        "frontend_manifest": get_frontend_build_manifest_path(config_path),
        "frontend_source": get_frontend_source_path(config_path),
        "visual_model_file": _resolve_from_root(deployment_root, runtime_config.visual_model_path) if str(getattr(runtime_config, "visual_model_path", "")).strip() else None,
        "fire_smoke_model_file": _resolve_from_root(deployment_root, runtime_config.fire_smoke_model_path) if str(getattr(runtime_config, "fire_smoke_model_path", "")).strip() else None,
    }


def ensure_runtime_directories(
    system_config: Optional[SystemConfig],
    config_path: str,
) -> Dict[str, Path]:
    paths = resolve_runtime_paths(system_config, config_path)
    for key in ("config_dir", "db_dir", "log_dir", "backup_dir", "alarm_audio_dir"):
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


def detect_visual_runtime_support(config_path: str) -> dict:
    result = {
        "visual_runtime_check_required": False,
        "visual_runtime_supported": True,
        "visual_runtime_error": "",
        "visual_runtime_missing_support_dlls": [],
    }

    runtime_root = _get_deployment_root(config_path)
    bundled_python_runtime = (runtime_root / "python-runtime").resolve()
    if not bundled_python_runtime.exists():
        return result

    result["visual_runtime_check_required"] = True
    missing_support_dlls = [
        name for name in WINDOWS_RUNTIME_SUPPORT_DLLS if not (bundled_python_runtime / name).exists()
    ]
    result["visual_runtime_missing_support_dlls"] = missing_support_dlls
    if missing_support_dlls:
        result["visual_runtime_supported"] = False
        result["visual_runtime_error"] = (
            "Bundled Python runtime is missing Windows support DLLs: "
            + ", ".join(missing_support_dlls)
        )
        return result

    try:
        from . import video_processor as video_processor_module
    except Exception as exc:
        result["visual_runtime_supported"] = False
        result["visual_runtime_error"] = str(exc)
        return result

    import_errors: List[str] = []
    if not getattr(video_processor_module, "YOLO_AVAILABLE", False):
        detail = str(getattr(video_processor_module, "YOLO_IMPORT_ERROR", "") or "").strip()
        import_errors.append(f"ultralytics import failed: {detail or 'unknown error'}")
    if getattr(video_processor_module, "torch", None) is None:
        detail = str(getattr(video_processor_module, "TORCH_IMPORT_ERROR", "") or "").strip()
        import_errors.append(f"torch import failed: {detail or 'unknown error'}")

    if import_errors:
        result["visual_runtime_supported"] = False
        result["visual_runtime_error"] = " | ".join(import_errors)
    return result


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


def _camera_config_from_json(raw_config: str) -> CameraConfig:
    try:
        data = json.loads(raw_config or "{}")
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    filtered = {key: value for key, value in data.items() if key in CAMERA_CONFIG_FIELD_NAMES}
    try:
        return build_camera_config(filtered)
    except (TypeError, ValueError):
        return CameraConfig()


def collect_camera_recognition_requirements(db_file: Path) -> dict:
    result = {
        "camera_recognition_scan_ok": True,
        "camera_recognition_scan_error": "",
        "active_camera_count": 0,
        "fire_smoke_camera_count": 0,
        "fire_smoke_camera_names": [],
        "fire_smoke_detection_requested": False,
        "water_leak_camera_count": 0,
        "water_leak_camera_names": [],
        "water_leak_detection_requested": False,
    }

    if not db_file.exists():
        return result

    try:
        with sqlite3.connect(db_file) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT name, config
                FROM cameras
                WHERE COALESCE(is_enabled, 1) != 0
                """
            ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            return result
        result["camera_recognition_scan_ok"] = False
        result["camera_recognition_scan_error"] = str(exc)
        return result
    except sqlite3.Error as exc:
        result["camera_recognition_scan_ok"] = False
        result["camera_recognition_scan_error"] = str(exc)
        return result

    fire_smoke_camera_names: List[str] = []
    water_leak_camera_names: List[str] = []
    result["active_camera_count"] = len(rows)

    for row in rows:
        camera_name = str(row["name"] or "").strip() or "Unnamed camera"
        detect_types = set(_camera_config_from_json(row["config"]).detect_types)
        if detect_types & FIRE_SMOKE_DETECT_TYPES:
            fire_smoke_camera_names.append(camera_name)
        if "water_leak" in detect_types:
            water_leak_camera_names.append(camera_name)

    result["fire_smoke_camera_count"] = len(fire_smoke_camera_names)
    result["fire_smoke_camera_names"] = fire_smoke_camera_names[:5]
    result["fire_smoke_detection_requested"] = bool(fire_smoke_camera_names)
    result["water_leak_camera_count"] = len(water_leak_camera_names)
    result["water_leak_camera_names"] = water_leak_camera_names[:5]
    result["water_leak_detection_requested"] = bool(water_leak_camera_names)
    return result


def collect_audio_monitoring_requirements(db_file: Path) -> dict:
    result = {
        "audio_source_scan_ok": True,
        "audio_source_scan_error": "",
        "audio_source_count": 0,
        "audio_source_names": [],
        "audio_monitoring_requested": False,
    }

    if not db_file.exists():
        return result

    try:
        with sqlite3.connect(db_file) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT name
                FROM audio_sources
                WHERE COALESCE(is_enabled, 1) != 0
                ORDER BY name
                """
            ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            return result
        result["audio_source_scan_ok"] = False
        result["audio_source_scan_error"] = str(exc)
        return result
    except sqlite3.Error as exc:
        result["audio_source_scan_ok"] = False
        result["audio_source_scan_error"] = str(exc)
        return result

    source_names = [str(row["name"] or "").strip() or "Unnamed audio source" for row in rows]
    result["audio_source_count"] = len(source_names)
    result["audio_source_names"] = source_names[:5]
    result["audio_monitoring_requested"] = bool(source_names)
    return result


def _format_camera_name_sample(names: List[str]) -> str:
    visible_names = [str(name or "").strip() for name in names if str(name or "").strip()]
    if not visible_names:
        return "unknown cameras"
    return ", ".join(visible_names)


def _build_fire_smoke_runtime_issue_message(checks: Dict) -> str:
    camera_names = _format_camera_name_sample(list(checks.get("fire_smoke_camera_names") or []))
    return (
        "Active cameras request fire/smoke detection but no dedicated fire/smoke model is configured. "
        f"Cameras: {camera_names}. "
        "Import and activate a fire/smoke model package with "
        "`python .\\scripts\\register_visual_model_package.py --package-root <model-package> --stage production --activate`, "
        "then rerun `python .\\scripts\\preflight_check.py`. "
        "If this site is not testing fire/smoke, disable fire/smoke detect types on those cameras."
    )


def _build_ffmpeg_runtime_issue_message(checks: Dict) -> str:
    audio_names = _format_camera_name_sample(list(checks.get("audio_source_names") or []))
    configured_path = str(checks.get("ffmpeg_path") or "").strip()
    configured_hint = f" Configured ffmpeg path: {configured_path}." if configured_path else ""
    return (
        "Active audio monitoring sources require ffmpeg, but no usable ffmpeg executable was found. "
        f"Audio sources: {audio_names}.{configured_hint} "
        "Bundle ffmpeg into .\\bin\\ffmpeg.exe or set MONITOR_FFMPEG_PATH / system.ffmpeg_path, "
        "then rerun `python .\\scripts\\preflight_check.py`."
    )


def _build_visual_runtime_issue_message(checks: Dict) -> str:
    missing_support_dlls = list(checks.get("visual_runtime_missing_support_dlls") or [])
    raw_error = str(checks.get("visual_runtime_error") or "").strip()
    if missing_support_dlls:
        return (
            "Visual AI runtime is not self-contained. Bundled Python runtime is missing Microsoft Visual C++ "
            f"support DLLs required by torch/ultralytics: {', '.join(missing_support_dlls)}. "
            "Rebuild the offline package with these DLLs bundled, or install Microsoft Visual C++ Redistributable "
            "on the target machine, then rerun `python .\\scripts\\preflight_check.py`."
        )

    lowered_error = raw_error.lower()
    if any(token in lowered_error for token in ("c10.dll", "msvcp140", "vcruntime140", "winerror 1114")):
        return (
            "Visual AI runtime failed while loading torch/ultralytics native DLLs. "
            "This usually means Microsoft Visual C++ Redistributable is missing or blocked on the target machine. "
            f"Raw error: {raw_error} "
            "Install the VC++ runtime or rebuild the package with the required support DLLs bundled, "
            "then rerun `python .\\scripts\\preflight_check.py`."
        )

    return (
        "Visual AI runtime failed to load. "
        f"Raw error: {raw_error or 'unknown error'}. "
        "Verify torch/ultralytics dependencies and rerun `python .\\scripts\\preflight_check.py`."
    )


def collect_gateway_protocol_plugin_readiness(plugin_dir: str | Path | None = None) -> dict:
    configured_dir = str(plugin_dir if plugin_dir is not None else os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", "") or "").strip()
    result = {
        "gateway_protocol_plugin_configured": bool(configured_dir),
        "gateway_protocol_plugin_dir": configured_dir,
        "gateway_protocol_plugin_exists": False,
        "gateway_protocol_plugin_ok": True,
        "gateway_protocol_plugin_manifest_count": 0,
        "gateway_protocol_plugin_descriptor_count": 0,
        "gateway_protocol_plugin_runtime_loading_enabled": _truthy_env(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "")),
        "gateway_protocol_plugin_errors": [],
    }
    if not configured_dir:
        return result

    root = Path(configured_dir).resolve()
    result["gateway_protocol_plugin_dir"] = str(root)
    result["gateway_protocol_plugin_exists"] = root.exists() and root.is_dir()
    try:
        validation = validate_gateway_protocol_plugin_package(root)
    except Exception as exc:
        result["gateway_protocol_plugin_ok"] = False
        result["gateway_protocol_plugin_errors"] = [{"manifest": "", "error": str(exc)}]
        return result

    result["gateway_protocol_plugin_ok"] = bool(validation.get("ok"))
    result["gateway_protocol_plugin_manifest_count"] = int(validation.get("manifest_count") or 0)
    result["gateway_protocol_plugin_descriptor_count"] = len(list(validation.get("descriptors") or []))
    result["gateway_protocol_plugin_runtime_loading_enabled"] = bool(validation.get("runtime_loading_enabled"))
    result["gateway_protocol_plugin_errors"] = list(validation.get("errors") or [])
    return result


def collect_runtime_backup_readiness(backup_dir: str | Path) -> dict:
    root = Path(str(backup_dir or "")).resolve()
    result = {
        "runtime_backup_root": str(root),
        "runtime_backup_available": False,
        "runtime_backup_latest_dir": "",
        "runtime_backup_manifest_path": "",
        "runtime_backup_manifest_ok": False,
        "runtime_backup_ready": False,
        "runtime_backup_created_at": "",
        "runtime_backup_age_hours": None,
        "runtime_backup_fresh_7d": False,
        "runtime_backup_config_included": False,
        "runtime_backup_database_included": False,
        "runtime_backup_model_included": False,
        "runtime_backup_frontend_included": False,
        "runtime_backup_error": "",
    }
    if not root.exists() or not root.is_dir():
        return result

    candidates = [path for path in root.glob("monitor-backup-*") if path.is_dir()]
    if not candidates:
        return result

    latest = max(candidates, key=lambda path: (path.stat().st_mtime, str(path)))
    manifest_path = latest / "manifest.json"
    result["runtime_backup_available"] = True
    result["runtime_backup_latest_dir"] = str(latest)
    result["runtime_backup_manifest_path"] = str(manifest_path)
    if not manifest_path.exists():
        result["runtime_backup_error"] = "Latest runtime backup manifest is missing."
        return result

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        result["runtime_backup_error"] = str(exc)
        return result

    result["runtime_backup_manifest_ok"] = True
    result["runtime_backup_ready"] = bool(manifest.get("ready"))
    created_at = str(manifest.get("created_at") or "")
    result["runtime_backup_created_at"] = created_at
    if created_at:
        try:
            created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            age_hours = (datetime.now(UTC) - created.astimezone(UTC)).total_seconds() / 3600
            result["runtime_backup_age_hours"] = round(max(0.0, age_hours), 2)
            result["runtime_backup_fresh_7d"] = age_hours <= 24 * 7
        except ValueError:
            result["runtime_backup_error"] = f"Invalid backup created_at: {created_at}"

    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    result["runtime_backup_config_included"] = bool((files.get("config") or {}).get("exists"))
    result["runtime_backup_database_included"] = bool((files.get("database") or {}).get("exists"))
    result["runtime_backup_model_included"] = bool((files.get("model") or {}).get("included") and (files.get("model") or {}).get("exists"))
    result["runtime_backup_frontend_included"] = bool(
        (files.get("frontend_dist") or {}).get("included") and (files.get("frontend_dist") or {}).get("exists")
    )
    return result


def collect_workspace_traceability(project_root: Path) -> Dict[str, object]:
    """Report whether a source checkout can be reproduced before packaging."""

    if not (project_root / ".git").exists():
        return {
            "applicable": False,
            "ready": True,
            "status": "not_applicable",
            "changed_total": 0,
            "untracked_total": 0,
            "staged_total": 0,
            "unstaged_total": 0,
            "error": "",
        }
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain=v1"],
            cwd=str(project_root),
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "applicable": True,
            "ready": False,
            "status": "error",
            "changed_total": 0,
            "untracked_total": 0,
            "staged_total": 0,
            "unstaged_total": 0,
            "error": str(exc),
        }
    if result.returncode != 0:
        return {
            "applicable": True,
            "ready": False,
            "status": "error",
            "changed_total": 0,
            "untracked_total": 0,
            "staged_total": 0,
            "unstaged_total": 0,
            "error": (result.stderr or result.stdout or "git status failed").strip(),
        }

    rows = [line for line in result.stdout.splitlines() if line.strip()]
    return {
        "applicable": True,
        "ready": not rows,
        "status": "clean" if not rows else "dirty",
        "changed_total": len(rows),
        "untracked_total": sum(1 for line in rows if line.startswith("??")),
        "staged_total": sum(1 for line in rows if not line.startswith("??") and line[:1] != " "),
        "unstaged_total": sum(
            1 for line in rows if not line.startswith("??") and len(line) > 1 and line[1:2] != " "
        ),
        "error": "",
    }


def collect_delivery_readiness(
    system_config: Optional[SystemConfig],
    config_path: str,
) -> Dict:
    runtime_config = system_config or SystemConfig()
    database_backend = str(getattr(runtime_config, "database_backend", "sqlite") or "sqlite").strip().lower()
    if database_backend in {"postgres", "psql"}:
        database_backend = "postgresql"
    database_url = str(getattr(runtime_config, "database_url", "") or "").strip()
    database_factory = DatabaseConnectionFactory(
        backend=database_backend,
        db_path=str(getattr(runtime_config, "db_path", "./data/monitor.db") or "./data/monitor.db"),
        database_url=database_url,
    )
    database_readiness = database_factory.readiness()
    postgresql_live_check_requested = database_backend == "postgresql" and _truthy_env(os.environ.get("MONITOR_POSTGRESQL_LIVE_CHECK", ""))
    postgresql_live_check = {"ok": False, "error": ""}
    if postgresql_live_check_requested:
        postgresql_live_check = probe_postgresql_connection(database_factory)
    paths = resolve_runtime_paths(runtime_config, config_path)
    frontend_build_current, frontend_build_issue, frontend_build_details = validate_frontend_build_current(config_path)
    websocket_runtime_supported, websocket_runtime_provider = detect_websocket_runtime_support()
    visual_runtime = detect_visual_runtime_support(config_path)
    disk_space = collect_disk_space(paths["deployment_root"], getattr(runtime_config, "disk_free_warning_gb", 5.0))
    camera_recognition = collect_camera_recognition_requirements(paths["db_file"])
    audio_monitoring = collect_audio_monitoring_requirements(paths["db_file"])
    gateway_protocol_plugins = collect_gateway_protocol_plugin_readiness()
    runtime_backup = collect_runtime_backup_readiness(paths["backup_dir"])
    workspace_traceability = collect_workspace_traceability(paths["deployment_root"])
    fire_smoke_runtime_ready = (
        not camera_recognition["fire_smoke_detection_requested"]
        or bool(paths["fire_smoke_model_file"] and paths["fire_smoke_model_file"].exists())
    )
    ffmpeg_available = is_ffmpeg_available(runtime_config)
    runtime_entrypoint_applicable = (paths["deployment_root"] / "main.py").exists()
    missing_runtime_entrypoint_files = [
        relative_path
        for relative_path in REQUIRED_RUNTIME_ENTRYPOINT_FILES
        if runtime_entrypoint_applicable and not (paths["deployment_root"] / relative_path).exists()
    ]

    checks = {
        "config_path": str(paths["config_file"]),
        "config_exists": paths["config_file"].exists(),
        "database_backend": database_backend,
        "database_backend_supported": database_backend == "sqlite"
        or (database_backend == "postgresql" and database_readiness["database_url_configured"] and bool(database_readiness["postgresql_driver_available"])),
        "database_url_configured": database_readiness["database_url_configured"],
        "postgresql_driver_available": database_readiness["postgresql_driver_available"],
        "postgresql_live_check_requested": postgresql_live_check_requested,
        "postgresql_live_check_ok": bool(postgresql_live_check["ok"]) if postgresql_live_check_requested else None,
        "postgresql_live_check_error": str(postgresql_live_check["error"] or "") if postgresql_live_check_requested else "",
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
        "fire_smoke_model_path": str(paths["fire_smoke_model_file"]) if paths["fire_smoke_model_file"] else "",
        "fire_smoke_model_configured": bool(paths["fire_smoke_model_file"]),
        "fire_smoke_model_exists": bool(paths["fire_smoke_model_file"] and paths["fire_smoke_model_file"].exists()),
        "fire_smoke_runtime_ready": fire_smoke_runtime_ready,
        "ffmpeg_path": str(getattr(runtime_config, "ffmpeg_path", "") or "").strip(),
        "ffmpeg_command": resolve_ffmpeg_command(runtime_config),
        "ffmpeg_available": ffmpeg_available,
        "log_path": str(paths["log_dir"]),
        "log_path_writable": _is_directory_writable(paths["log_dir"]),
        "backup_path": str(paths["backup_dir"]),
        "backup_path_writable": _is_directory_writable(paths["backup_dir"]),
        "auth_enabled": bool(runtime_config.auth_enabled),
        "auth_password_hash_configured": bool(runtime_config.auth_password_hash and runtime_config.auth_password_hash != DEFAULT_PASSWORD_HASH),
        "session_secret_configured": is_secure_session_secret(runtime_config.session_secret),
        "workspace_traceability": workspace_traceability,
        "workspace_traceability_ready": bool(workspace_traceability["ready"]),
        "websocket_runtime_supported": websocket_runtime_supported,
        "websocket_runtime_provider": websocket_runtime_provider,
        "runtime_entrypoint_dependencies_applicable": runtime_entrypoint_applicable,
        "runtime_entrypoint_dependencies_ready": not missing_runtime_entrypoint_files,
        "missing_runtime_entrypoint_files": missing_runtime_entrypoint_files,
    }
    checks.update(disk_space)
    checks.update(frontend_build_details)
    checks.update(visual_runtime)
    checks.update(camera_recognition)
    checks.update(audio_monitoring)
    checks.update(gateway_protocol_plugins)
    checks.update(runtime_backup)

    issues: List[Dict[str, str]] = []
    if not checks["config_exists"]:
        issues.append({"check": "config_exists", "message": "Config file is missing."})
    if not checks["database_backend_supported"]:
        issues.append({"check": "database_backend_supported", "message": "Database backend is not ready. PostgreSQL requires database_url and the psycopg runtime driver."})
    if checks["postgresql_live_check_requested"] and not checks["postgresql_live_check_ok"]:
        issues.append({"check": "postgresql_live_check_ok", "message": f"PostgreSQL live connection check failed: {checks['postgresql_live_check_error']}"})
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
    if checks["visual_runtime_check_required"] and not checks["visual_runtime_supported"]:
        issues.append({"check": "visual_runtime_supported", "message": _build_visual_runtime_issue_message(checks)})
    if checks["fire_smoke_model_configured"] and not checks["fire_smoke_model_exists"]:
        issues.append({"check": "fire_smoke_model_exists", "message": "Configured fire/smoke model file is missing."})
    if not checks["camera_recognition_scan_ok"]:
        issues.append({"check": "camera_recognition_scan_ok", "message": f"Camera recognition config could not be scanned: {checks['camera_recognition_scan_error']}"})
    if not checks["audio_source_scan_ok"]:
        issues.append({"check": "audio_source_scan_ok", "message": f"Audio source config could not be scanned: {checks['audio_source_scan_error']}"})
    if checks["fire_smoke_detection_requested"] and not checks["fire_smoke_runtime_ready"]:
        issues.append({"check": "fire_smoke_runtime_ready", "message": _build_fire_smoke_runtime_issue_message(checks)})
    if checks["audio_monitoring_requested"] and not checks["ffmpeg_available"]:
        issues.append({"check": "ffmpeg_available", "message": _build_ffmpeg_runtime_issue_message(checks)})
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
    if not checks["workspace_traceability_ready"]:
        traceability = checks["workspace_traceability"]
        if traceability["status"] == "dirty":
            message = (
                "Source workspace contains uncommitted or untracked files "
                f"(total={traceability['changed_total']}, untracked={traceability['untracked_total']})."
            )
        else:
            message = f"Source workspace traceability check failed: {traceability['error'] or 'unknown error'}"
        issues.append({"check": "workspace_traceability_ready", "message": message})
    if not checks["websocket_runtime_supported"]:
        issues.append({"check": "websocket_runtime_supported", "message": "WebSocket runtime dependency is missing. Install websockets or wsproto."})
    if not checks["runtime_entrypoint_dependencies_ready"]:
        issues.append(
            {
                "check": "runtime_entrypoint_dependencies_ready",
                "message": "Backend startup files are missing: " + ", ".join(missing_runtime_entrypoint_files),
            }
        )
    if checks["gateway_protocol_plugin_configured"] and not checks["gateway_protocol_plugin_ok"]:
        issue_text = "; ".join(
            str(item.get("error") or "").strip()
            for item in list(checks["gateway_protocol_plugin_errors"] or [])
            if str(item.get("error") or "").strip()
        )
        issues.append({
            "check": "gateway_protocol_plugin_ok",
            "message": issue_text or "Configured gateway protocol plugin package is not valid.",
        })
    return {
        "ready": len(issues) == 0,
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": checks,
        "issues": issues,
    }
