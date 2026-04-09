"""Distribution-time helpers for rotating runtime security settings."""

from __future__ import annotations

import json
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

from ..models.config import SystemConfig
from .security import DEFAULT_PASSWORD_HASH, DEFAULT_SESSION_SECRET, hash_password


def _normalize_values(values: Iterable[str] | None) -> list[str]:
    normalized = []
    for value in values or []:
        text = str(value).strip()
        if text:
            normalized.append(text)
    return normalized


def create_distribution_config_template(config: SystemConfig) -> SystemConfig:
    data = config.to_dict()
    data["auth_password_hash"] = DEFAULT_PASSWORD_HASH
    data["session_secret"] = DEFAULT_SESSION_SECRET
    data["cors_allowed_origins"] = []
    data["trusted_hosts"] = []
    data["push_webhook"] = ""
    return SystemConfig.from_dict(data)


def bootstrap_runtime_security(
    config_path: str | Path,
    credentials_output_path: str | Path,
    username: str,
    password: str,
    cors_allowed_origins: Iterable[str] | None = None,
    trusted_hosts: Iterable[str] | None = None,
) -> dict:
    config_file = Path(config_path)
    runtime_config = SystemConfig.load(str(config_file))
    runtime_config.auth_enabled = True
    runtime_config.auth_username = username
    runtime_config.auth_password_hash = hash_password(password)
    runtime_config.session_secret = secrets.token_urlsafe(48)
    runtime_config.cors_allowed_origins = _normalize_values(cors_allowed_origins)
    runtime_config.trusted_hosts = _normalize_values(trusted_hosts)
    runtime_config.save(str(config_file))

    credentials_file = Path(credentials_output_path)
    credentials_file.parent.mkdir(parents=True, exist_ok=True)
    credentials_file.write_text(
        json.dumps(
            {
                "username": username,
                "password": password,
                "session_secret": runtime_config.session_secret,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return runtime_config.to_dict()


def _copy_path(source: Path, destination: Path) -> bool:
    if not source.exists():
        return False

    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(source, destination)
    else:
        shutil.copy2(source, destination)
    return True


def _resolve_model_source(project_root: Path, runtime_config: SystemConfig) -> Path:
    model_source = Path(runtime_config.model_path)
    if model_source.is_absolute():
        return model_source
    return (project_root / model_source).resolve()


def _write_default_install_script(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "$ErrorActionPreference = 'Stop'",
                "",
                "param(",
                "    [string]$TargetRoot = '',",
                "    [string]$PythonExe = ''",
                ")",
                "",
                "$bundleRoot = Resolve-Path (Join-Path $PSScriptRoot '..')",
                "if ([string]::IsNullOrWhiteSpace($TargetRoot)) {",
                "    $TargetRoot = Join-Path $bundleRoot 'runtime'",
                "}",
                "if ([string]::IsNullOrWhiteSpace($PythonExe)) {",
                "    $PythonExe = (Get-Command python).Source",
                "}",
                "New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null",
                "Get-ChildItem -LiteralPath $bundleRoot | ForEach-Object {",
                "    Copy-Item -LiteralPath $_.FullName -Destination $TargetRoot -Recurse -Force",
                "}",
                "Set-Location $TargetRoot",
                "& $PythonExe -m venv .venv",
                "& .\\.venv\\Scripts\\python.exe -m pip install --upgrade pip",
                "& .\\.venv\\Scripts\\python.exe -m pip install --no-index --find-links .\\wheelhouse -r .\\requirements.txt",
                "& .\\.venv\\Scripts\\python.exe .\\scripts\\preflight_check.py",
            ]
        ),
        encoding="utf-8",
    )


def _write_default_bootstrap_script(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "from __future__ import annotations",
                "",
                "import argparse",
                "import json",
                "import sys",
                "from pathlib import Path",
                "",
                "PROJECT_ROOT = Path(__file__).resolve().parents[1]",
                "if str(PROJECT_ROOT) not in sys.path:",
                "    sys.path.insert(0, str(PROJECT_ROOT))",
                "",
                "from backend.core.distribution import bootstrap_runtime_security",
                "",
                "def main() -> int:",
                "    parser = argparse.ArgumentParser()",
                "    parser.add_argument('--config-path', default=str(PROJECT_ROOT / 'config' / 'system.json'))",
                "    parser.add_argument('--credentials-output', default=str(PROJECT_ROOT / 'secrets' / 'bootstrap-credentials.json'))",
                "    parser.add_argument('--username', required=True)",
                "    parser.add_argument('--password', required=True)",
                "    parser.add_argument('--cors-origin', action='append', default=[])",
                "    parser.add_argument('--trusted-host', action='append', default=[])",
                "    args = parser.parse_args()",
                "    result = bootstrap_runtime_security(",
                "        config_path=args.config_path,",
                "        credentials_output_path=args.credentials_output,",
                "        username=args.username,",
                "        password=args.password,",
                "        cors_allowed_origins=args.cors_origin,",
                "        trusted_hosts=args.trusted_host,",
                "    )",
                "    print(json.dumps(result, ensure_ascii=False, indent=2))",
                "    return 0",
                "",
                "if __name__ == '__main__':",
                "    raise SystemExit(main())",
            ]
        ),
        encoding="utf-8",
    )


def build_offline_release_bundle(
    project_root: str | Path,
    output_root: str | Path,
    config_path: str | Path | None = None,
    frontend_dist: str | Path | None = None,
) -> dict:
    project_root = Path(project_root).resolve()
    output_root = Path(output_root).resolve()
    config_path = Path(config_path or (project_root / "config" / "system.json")).resolve()
    frontend_dist = Path(frontend_dist or (project_root / "frontend" / "dist")).resolve()

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    bundle_root = output_root / f"monitoring-offline-release-{timestamp}"
    bundle_root.mkdir(parents=True, exist_ok=False)

    runtime_config = SystemConfig.load(str(config_path))
    distribution_config = create_distribution_config_template(runtime_config)

    copied = {
        "main": _copy_path(project_root / "main.py", bundle_root / "main.py"),
        "backend": _copy_path(project_root / "backend", bundle_root / "backend"),
        "frontend_dist": _copy_path(frontend_dist, bundle_root / "frontend" / "dist"),
        "requirements": _copy_path(project_root / "requirements.txt", bundle_root / "requirements.txt"),
        "requirements_onnx": _copy_path(project_root / "requirements-onnx.txt", bundle_root / "requirements-onnx.txt"),
        "docs_checklist": _copy_path(project_root / "docs" / "现场验收最短清单.md", bundle_root / "docs" / "现场验收最短清单.md"),
        "preflight": _copy_path(project_root / "scripts" / "preflight_check.py", bundle_root / "scripts" / "preflight_check.py"),
        "start_backend": _copy_path(project_root / "scripts" / "start_backend.ps1", bundle_root / "scripts" / "start_backend.ps1"),
    }

    distribution_config_path = bundle_root / "config" / "system.json"
    distribution_config_path.parent.mkdir(parents=True, exist_ok=True)
    distribution_config_path.write_text(distribution_config.to_json(), encoding="utf-8")

    model_source = _resolve_model_source(project_root, runtime_config)
    copied["model"] = False
    if model_source.exists():
        target_model = bundle_root / "assets" / "models" / model_source.name
        target_model.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(model_source, target_model)
        copied["model"] = True

    wheelhouse_dir = bundle_root / "wheelhouse"
    wheelhouse_dir.mkdir(parents=True, exist_ok=True)

    install_script = bundle_root / "scripts" / "install_offline_release.ps1"
    if not _copy_path(project_root / "scripts" / "install_offline_release.ps1", install_script):
        _write_default_install_script(install_script)

    bootstrap_script = bundle_root / "scripts" / "bootstrap_runtime_security.py"
    if not _copy_path(project_root / "scripts" / "bootstrap_runtime_security.py", bootstrap_script):
        _write_default_bootstrap_script(bootstrap_script)

    manifest = {
        "ready": all(copied.values()),
        "created_at": datetime.now(UTC).isoformat(),
        "paths": {
            "bundle_root": bundle_root.as_posix(),
            "wheelhouse": wheelhouse_dir.as_posix(),
            "frontend_dist": (bundle_root / "frontend" / "dist").as_posix(),
            "config": distribution_config_path.as_posix(),
        },
        "copied": copied,
    }
    manifest_path = bundle_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return {
        "ready": manifest["ready"],
        "bundle_root": str(bundle_root),
        "manifest_path": str(manifest_path),
    }
