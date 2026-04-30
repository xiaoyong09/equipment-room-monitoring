"""Distribution-time helpers for rotating runtime security settings."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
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


def _resolve_configured_source_path(project_root: Path, raw_path: str) -> Path | None:
    value = str(raw_path or "").strip()
    if not value:
        return None

    candidate = Path(value)
    if candidate.is_absolute():
        return candidate.resolve()
    return (project_root / candidate).resolve()


def _copy_bundled_asset(source: Path, destination_dir: Path) -> Path:
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    shutil.copy2(source, destination)
    return destination


def _rewrite_distribution_asset_paths(
    project_root: Path,
    runtime_config: SystemConfig,
    distribution_config: SystemConfig,
    app_root: Path,
    copied: dict,
) -> None:
    assets_root = app_root / "assets" / "models"

    model_source = _resolve_configured_source_path(project_root, runtime_config.model_path)
    copied["model"] = False
    if model_source and model_source.exists():
        target_model = _copy_bundled_asset(model_source, assets_root)
        distribution_config.model_path = f"./assets/models/{target_model.name}"
        copied["model"] = True

    visual_model_source = _resolve_configured_source_path(project_root, runtime_config.visual_model_path)
    if visual_model_source and visual_model_source.exists():
        if model_source and visual_model_source == model_source and copied["model"]:
            distribution_config.visual_model_path = distribution_config.model_path
        else:
            visual_target = _copy_bundled_asset(visual_model_source, assets_root)
            distribution_config.visual_model_path = f"./assets/models/{visual_target.name}"

    visual_metrics_source = _resolve_configured_source_path(project_root, runtime_config.visual_model_metrics_path)
    if visual_metrics_source and visual_metrics_source.exists():
        metrics_target = _copy_bundled_asset(visual_metrics_source, assets_root)
        distribution_config.visual_model_metrics_path = f"./assets/models/{metrics_target.name}"


def _copy_release_scaffold(project_root: Path, frontend_dist: Path, app_root: Path) -> dict:
    return {
        "main": _copy_path(project_root / "main.py", app_root / "main.py"),
        "backend": _copy_path(project_root / "backend", app_root / "backend"),
        "frontend_dist": _copy_path(frontend_dist, app_root / "frontend" / "dist"),
        "requirements": _copy_path(project_root / "requirements.txt", app_root / "requirements.txt"),
        "requirements_onnx": _copy_path(project_root / "requirements-onnx.txt", app_root / "requirements-onnx.txt"),
        "docs_checklist": _copy_path(project_root / "docs" / "现场验收最短清单.md", app_root / "docs" / "现场验收最短清单.md"),
        "preflight": _copy_path(project_root / "scripts" / "preflight_check.py", app_root / "scripts" / "preflight_check.py"),
        "start_backend": _copy_path(project_root / "scripts" / "start_backend.ps1", app_root / "scripts" / "start_backend.ps1"),
    }


def _resolve_python_runtime_source(python_runtime_root: str | Path | None = None) -> Path | None:
    runtime_root = Path(python_runtime_root).resolve() if python_runtime_root else Path(sys.base_prefix).resolve()
    candidate = runtime_root / "python.exe"
    if candidate.exists():
        return runtime_root
    return None


def _ignore_python_runtime_dirs(_directory: str, entries: list[str]) -> set[str]:
    ignored = {"__pycache__", "site-packages"}
    directory_parts = {part.lower() for part in Path(_directory).parts}
    if "lib" in directory_parts:
        ignored.update({"test", "tests", "idlelib", "tkinter", "turtledemo"})
    return {entry for entry in entries if entry in ignored}


def _copy_python_runtime(source_root: Path, destination_root: Path) -> bool:
    python_exe = source_root / "python.exe"
    if not python_exe.exists():
        return False

    destination_root.mkdir(parents=True, exist_ok=True)

    for name in (
        "python.exe",
        "pythonw.exe",
        "python3.dll",
        "python312.dll",
        "python312._pth",
        "pyvenv.cfg",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
    ):
        source_file = source_root / name
        if source_file.exists():
            shutil.copy2(source_file, destination_root / name)

    for directory_name in ("DLLs", "Lib", "libs"):
        source_dir = source_root / directory_name
        if not source_dir.exists():
            continue
        destination_dir = destination_root / directory_name
        if destination_dir.exists():
            shutil.rmtree(destination_dir)
        if directory_name == "Lib":
            shutil.copytree(source_dir, destination_dir, ignore=_ignore_python_runtime_dirs)
        else:
            shutil.copytree(source_dir, destination_dir, ignore=shutil.ignore_patterns("__pycache__"))
    return True


def _copy_wheelhouse(source_root: Path | None, destination_root: Path) -> bool:
    if source_root is None:
        return False
    return _copy_path(source_root, destination_root)


def _preinstall_runtime_dependencies(runtime_root: Path) -> bool:
    python_exe = runtime_root / "python-runtime" / "python.exe"
    wheelhouse_root = runtime_root / "wheelhouse"
    requirements_path = runtime_root / "requirements.txt"
    if not python_exe.exists() or not wheelhouse_root.exists() or not requirements_path.exists():
        return False

    env = os.environ.copy()
    env["PYTHONNOUSERSITE"] = "1"
    subprocess.run(
        [str(python_exe), "-m", "ensurepip", "--upgrade"],
        cwd=str(runtime_root),
        check=True,
        env=env,
    )
    subprocess.run(
        [
            str(python_exe),
            "-m",
            "pip",
            "install",
            "--no-index",
            "--find-links",
            str(wheelhouse_root),
            "-r",
            str(requirements_path),
        ],
        cwd=str(runtime_root),
        check=True,
        env=env,
    )
    return True


def _write_default_install_script(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "param(",
                "    [string]$TargetRoot = '',",
                "    [string]$PythonExe = ''",
                ")",
                "",
                "$ErrorActionPreference = 'Stop'",
                "",
                "function Get-NormalizedFullPath {",
                "    param([string]$Path)",
                "    return [System.IO.Path]::GetFullPath($Path).TrimEnd(",
                "        [System.IO.Path]::DirectorySeparatorChar,",
                "        [System.IO.Path]::AltDirectorySeparatorChar",
                "    )",
                "}",
                "",
                "function Test-SameOrChildPath {",
                "    param([string]$Candidate, [string]$Parent)",
                "    $candidateFullPath = Get-NormalizedFullPath $Candidate",
                "    $parentFullPath = Get-NormalizedFullPath $Parent",
                "    if ($candidateFullPath.Equals($parentFullPath, [System.StringComparison]::OrdinalIgnoreCase)) {",
                "        return $true",
                "    }",
                "    return $candidateFullPath.StartsWith(",
                "        $parentFullPath + [System.IO.Path]::DirectorySeparatorChar,",
                "        [System.StringComparison]::OrdinalIgnoreCase",
                "    )",
                "}",
                "",
                "function Test-SourceCheckoutRoot {",
                "    param([string]$Path)",
                "    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {",
                "        return $false",
                "    }",
                "    if (Test-Path -LiteralPath (Join-Path $Path '.git')) {",
                "        return $true",
                "    }",
                "    $markers = @('main.py', 'backend', 'frontend', 'scripts', 'tests')",
                "    foreach ($marker in $markers) {",
                "        if (-not (Test-Path -LiteralPath (Join-Path $Path $marker))) {",
                "            return $false",
                "        }",
                "    }",
                "    return $true",
                "}",
                "",
                "function Assert-SafeTargetRoot {",
                "    param([string]$TargetRoot, [string]$BundleRoot)",
                "    $resolvedTargetRoot = Get-NormalizedFullPath $TargetRoot",
                "    $resolvedBundleRoot = Get-NormalizedFullPath $BundleRoot",
                "    $pathParts = $resolvedTargetRoot -split '[\\\\/]'",
                "    if ($pathParts -contains '.git') {",
                "        throw \"Unsafe target root points inside Git metadata: $resolvedTargetRoot\"",
                "    }",
                "    if (Test-SameOrChildPath -Candidate $resolvedBundleRoot -Parent $resolvedTargetRoot) {",
                "        throw \"Unsafe target root must not be the bundle root or a parent of the bundle root: $resolvedTargetRoot\"",
                "    }",
                "    if (Test-SourceCheckoutRoot $resolvedTargetRoot) {",
                "        throw \"Unsafe target root looks like a source checkout: $resolvedTargetRoot\"",
                "    }",
                "    return $resolvedTargetRoot",
                "}",
                "",
                "$bundleRoot = Resolve-Path (Join-Path $PSScriptRoot '..')",
                "if ([string]::IsNullOrWhiteSpace($TargetRoot)) {",
                "    $TargetRoot = Join-Path $bundleRoot 'runtime'",
                "}",
                "if ([string]::IsNullOrWhiteSpace($PythonExe)) {",
                "    $PythonExe = (Get-Command python).Source",
                "}",
                "$TargetRoot = Assert-SafeTargetRoot -TargetRoot $TargetRoot -BundleRoot $bundleRoot",
                "New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null",
                "Get-ChildItem -LiteralPath $bundleRoot | Where-Object {",
                "    -not ((Get-NormalizedFullPath $_.FullName).Equals($TargetRoot, [System.StringComparison]::OrdinalIgnoreCase))",
                "} | ForEach-Object {",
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


def _write_bundle_install_launcher(path: Path) -> None:
    path.write_text(
        "\r\n".join(
            [
                "@echo off",
                "setlocal",
                'cd /d "%~dp0"',
                'powershell -NoProfile -ExecutionPolicy Bypass -File ".\\scripts\\install_offline_release.ps1"',
                "set \"EXIT_CODE=%ERRORLEVEL%\"",
                'if not "%EXIT_CODE%"=="0" (',
                "  echo Installation failed. Exit code: %EXIT_CODE%",
                "  pause",
                "  exit /b %EXIT_CODE%",
                ")",
                "echo Installation completed.",
                "echo Next step: run 02-start-monitoring-system.cmd",
                "pause",
                "exit /b 0",
            ]
        ),
        encoding="ascii",
    )


def _write_preinstalled_bundle_install_launcher(path: Path) -> None:
    path.write_text(
        "\r\n".join(
            [
                "@echo off",
                "setlocal",
                'cd /d "%~dp0"',
                'powershell -NoProfile -ExecutionPolicy Bypass -File ".\\runtime\\scripts\\install_offline_release.ps1" -InPlace -SkipDependencyInstall',
                "set \"EXIT_CODE=%ERRORLEVEL%\"",
                'if not "%EXIT_CODE%"=="0" (',
                "  echo Runtime initialization failed. Exit code: %EXIT_CODE%",
                "  pause",
                "  exit /b %EXIT_CODE%",
                ")",
                "echo Runtime initialization completed.",
                "echo Next step: run 02-start-monitoring-system.cmd",
                "pause",
                "exit /b 0",
            ]
        ),
        encoding="ascii",
    )


def _write_bundle_start_launcher(path: Path) -> None:
    path.write_text(
        "\r\n".join(
            [
                "@echo off",
                "setlocal",
                'cd /d "%~dp0"',
                'if exist ".\\runtime\\scripts\\start_backend.ps1" (',
                '  powershell -NoProfile -ExecutionPolicy Bypass -File ".\\runtime\\scripts\\start_backend.ps1"',
                "  exit /b %ERRORLEVEL%",
                ")",
                "echo Runtime folder was not found.",
                "echo Please run 01-install-offline-runtime.cmd first.",
                "pause",
                "exit /b 1",
            ]
        ),
        encoding="ascii",
    )


def _write_bundle_start_readme(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "Offline package quick start",
                "",
                "1. Extract this zip to a normal folder.",
                "2. Double-click 01-install-offline-runtime.cmd to create the local runtime.",
                "   - If the console stops at \"Admin password:\", it is waiting for your input.",
                "   - The password will not be echoed while you type.",
                "   - runtime\\secrets\\bootstrap-credentials.json is created only after initialization completes.",
                "3. Wait for ready=true, then double-click 02-start-monitoring-system.cmd.",
                "",
                "If the runtime folder is missing, the start script will remind you to install first.",
            ]
        ),
        encoding="ascii",
    )


def _write_preinstalled_bundle_readme(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "Preinstalled package quick start",
                "",
                "1. Extract this zip to a normal folder.",
                "2. Double-click 01-install-offline-runtime.cmd to initialize local credentials and run the preflight check.",
                "   - If the console stops at \"Admin password:\", it is waiting for your input.",
                "   - The password will not be echoed while you type.",
                "   - runtime\\secrets\\bootstrap-credentials.json is created only after initialization completes.",
                "3. Wait for ready=true, then double-click 02-start-monitoring-system.cmd.",
                "",
                "This package already includes the Python runtime and application dependencies.",
            ]
        ),
        encoding="ascii",
    )


def _copy_release_scaffold_with_field_assets(project_root: Path, frontend_dist: Path, app_root: Path) -> dict:
    copied = {
        "main": _copy_path(project_root / "main.py", app_root / "main.py"),
        "backend": _copy_path(project_root / "backend", app_root / "backend"),
        "frontend_dist": _copy_path(frontend_dist, app_root / "frontend" / "dist"),
        "requirements": _copy_path(project_root / "requirements.txt", app_root / "requirements.txt"),
        "requirements_onnx": _copy_path(project_root / "requirements-onnx.txt", app_root / "requirements-onnx.txt"),
    }

    for name in (
        "preflight_check.py",
        "start_backend.ps1",
        "site_acceptance.py",
        "run_site_acceptance.ps1",
        "apply_camera_scene_template.py",
        "browser_smoke_camera_scene_template.py",
        "run_pilot_scene_delivery.py",
        "replay_roi_samples.py",
        "restore_camera_scene_template_backup.py",
        "drill_camera_scene_template_roundtrip.py",
    ):
        copied[f"script_{name}"] = _copy_path(project_root / "scripts" / name, app_root / "scripts" / name)

    for name in (
        "现场验收最短清单.md",
        "pilot-camera-acceptance-runbook.md",
        "pilot-a01-camera-config-patch.json",
        "pilot-a01-indicators.json",
        "pilot-a01-meters.json",
        "pilot-a01-meters-blue-pointer.example.json",
        "pilot-a01-switches.json",
        "现场安装测试说明书.md",
        "现场安装测试说明书.docx",
    ):
        copied[f"doc_{name}"] = _copy_path(project_root / "docs" / name, app_root / "docs" / name)

    copied["samples_field_roi"] = _copy_path(project_root / "samples" / "field-roi", app_root / "samples" / "field-roi")

    return copied


def build_offline_release_bundle(
    project_root: str | Path,
    output_root: str | Path,
    config_path: str | Path | None = None,
    frontend_dist: str | Path | None = None,
    python_runtime_root: str | Path | None = None,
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

    copied = _copy_release_scaffold_with_field_assets(project_root, frontend_dist, bundle_root)
    _rewrite_distribution_asset_paths(project_root, runtime_config, distribution_config, bundle_root, copied)

    distribution_config_path = bundle_root / "config" / "system.json"
    distribution_config_path.parent.mkdir(parents=True, exist_ok=True)
    distribution_config_path.write_text(distribution_config.to_json(), encoding="utf-8")

    python_runtime_source = _resolve_python_runtime_source(python_runtime_root)
    copied["python_runtime"] = False
    if python_runtime_source:
        copied["python_runtime"] = _copy_python_runtime(
            python_runtime_source,
            bundle_root / "python-runtime",
        )

    wheelhouse_dir = bundle_root / "wheelhouse"
    wheelhouse_dir.mkdir(parents=True, exist_ok=True)

    install_script = bundle_root / "scripts" / "install_offline_release.ps1"
    if not _copy_path(project_root / "scripts" / "install_offline_release.ps1", install_script):
        _write_default_install_script(install_script)

    bootstrap_script = bundle_root / "scripts" / "bootstrap_runtime_security.py"
    if not _copy_path(project_root / "scripts" / "bootstrap_runtime_security.py", bootstrap_script):
        _write_default_bootstrap_script(bootstrap_script)

    _write_bundle_install_launcher(bundle_root / "01-install-offline-runtime.cmd")
    _write_bundle_start_launcher(bundle_root / "02-start-monitoring-system.cmd")
    _write_bundle_start_readme(bundle_root / "README-START.txt")

    manifest = {
        "ready": all(copied.values()),
        "created_at": datetime.now(UTC).isoformat(),
        "paths": {
            "bundle_root": bundle_root.as_posix(),
            "wheelhouse": wheelhouse_dir.as_posix(),
            "frontend_dist": (bundle_root / "frontend" / "dist").as_posix(),
            "config": distribution_config_path.as_posix(),
            "python_runtime": (bundle_root / "python-runtime").as_posix(),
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


def build_preinstalled_release_bundle(
    project_root: str | Path,
    output_root: str | Path,
    config_path: str | Path | None = None,
    frontend_dist: str | Path | None = None,
    python_runtime_root: str | Path | None = None,
    wheelhouse_root: str | Path | None = None,
    skip_dependency_install: bool = False,
) -> dict:
    project_root = Path(project_root).resolve()
    output_root = Path(output_root).resolve()
    config_path = Path(config_path or (project_root / "config" / "system.json")).resolve()
    frontend_dist = Path(frontend_dist or (project_root / "frontend" / "dist")).resolve()
    wheelhouse_root = Path(wheelhouse_root).resolve() if wheelhouse_root else None

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    bundle_root = output_root / f"monitoring-offline-release-{timestamp}"
    runtime_root = bundle_root / "runtime"
    runtime_root.mkdir(parents=True, exist_ok=False)

    runtime_config = SystemConfig.load(str(config_path))
    distribution_config = create_distribution_config_template(runtime_config)

    copied = _copy_release_scaffold_with_field_assets(project_root, frontend_dist, runtime_root)
    _rewrite_distribution_asset_paths(project_root, runtime_config, distribution_config, runtime_root, copied)

    distribution_config_path = runtime_root / "config" / "system.json"
    distribution_config_path.parent.mkdir(parents=True, exist_ok=True)
    distribution_config_path.write_text(distribution_config.to_json(), encoding="utf-8")

    python_runtime_source = _resolve_python_runtime_source(python_runtime_root)
    copied["python_runtime"] = False
    if python_runtime_source:
        copied["python_runtime"] = _copy_python_runtime(
            python_runtime_source,
            runtime_root / "python-runtime",
        )

    copied["wheelhouse"] = True
    dependency_install_complete = skip_dependency_install
    if not skip_dependency_install:
        copied["wheelhouse"] = _copy_wheelhouse(wheelhouse_root, runtime_root / "wheelhouse")
        dependency_install_complete = False
        if copied["python_runtime"] and copied["wheelhouse"]:
            dependency_install_complete = _preinstall_runtime_dependencies(runtime_root)
            shutil.rmtree(runtime_root / "wheelhouse", ignore_errors=True)
    copied["preinstalled_runtime_dependencies"] = dependency_install_complete

    install_script = runtime_root / "scripts" / "install_offline_release.ps1"
    if not _copy_path(project_root / "scripts" / "install_offline_release.ps1", install_script):
        _write_default_install_script(install_script)

    bootstrap_script = runtime_root / "scripts" / "bootstrap_runtime_security.py"
    if not _copy_path(project_root / "scripts" / "bootstrap_runtime_security.py", bootstrap_script):
        _write_default_bootstrap_script(bootstrap_script)

    _write_preinstalled_bundle_install_launcher(bundle_root / "01-install-offline-runtime.cmd")
    _write_bundle_start_launcher(bundle_root / "02-start-monitoring-system.cmd")
    _write_preinstalled_bundle_readme(bundle_root / "README-START.txt")

    manifest = {
        "ready": all(copied.values()),
        "layout": "preinstalled-runtime",
        "created_at": datetime.now(UTC).isoformat(),
        "paths": {
            "bundle_root": bundle_root.as_posix(),
            "runtime_root": runtime_root.as_posix(),
            "config": distribution_config_path.as_posix(),
            "python_runtime": (runtime_root / "python-runtime").as_posix(),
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
