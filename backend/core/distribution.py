"""Distribution-time helpers for rotating runtime security settings."""

from __future__ import annotations

import json
import hashlib
import os
import secrets
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

from ..models.config import SystemConfig
from ..models.model_registry import load_visual_model_registry, save_visual_model_registry
from .security import DEFAULT_PASSWORD_HASH, DEFAULT_SESSION_SECRET, hash_password

WINDOWS_RUNTIME_SUPPORT_DLLS = (
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "msvcp140_atomic_wait.dll",
    "concrt140.dll",
)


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


def _resolve_ffmpeg_source_path(project_root: Path, runtime_config: SystemConfig) -> Path | None:
    candidates = [
        str(os.environ.get("MONITOR_FFMPEG_PATH", "") or "").strip(),
        str(getattr(runtime_config, "ffmpeg_path", "") or "").strip(),
        "./bin/ffmpeg.exe",
        "./bin/ffmpeg",
        "./runtime/bin/ffmpeg.exe",
        "./runtime/bin/ffmpeg",
    ]

    for raw_candidate in candidates:
        source = _resolve_configured_source_path(project_root, raw_candidate)
        if source and source.exists():
            return source

    discovered = shutil.which("ffmpeg")
    if discovered:
        source = Path(discovered).resolve()
        if source.exists():
            return source
    return None


def _copy_bundled_asset(source: Path, destination_dir: Path) -> Path:
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    if destination.exists():
        # Different training runs commonly all use weights/best.pt (and
        # labels.json). Never overwrite the active model with a later entry.
        suffix = hashlib.sha256(str(source.resolve()).encode("utf-8")).hexdigest()[:12]
        destination = destination_dir / f"{source.stem}-{suffix}{source.suffix}"
    shutil.copy2(source, destination)
    return destination


def _bundle_asset_path(
    project_root: Path,
    raw_path: str,
    destination_dir: Path,
    bundled_asset_paths: dict[Path, str],
) -> str:
    source = _resolve_configured_source_path(project_root, raw_path)
    if not source or not source.exists():
        return ""
    bundled_path = bundled_asset_paths.get(source)
    if bundled_path:
        return bundled_path
    target = _copy_bundled_asset(source, destination_dir)
    bundled_path = f"./assets/models/{target.name}"
    bundled_asset_paths[source] = bundled_path
    return bundled_path


def _rewrite_registry_entry_paths(
    project_root: Path,
    entry: dict,
    destination_dir: Path,
    bundled_asset_paths: dict[Path, str],
) -> dict:
    rewritten = dict(entry or {})
    for key in ("model_path", "labels_path", "metrics_path", "evaluation_report_path"):
        rewritten[key] = _bundle_asset_path(
            project_root,
            str(rewritten.get(key) or ""),
            destination_dir,
            bundled_asset_paths,
        )
    # These source-side references are not part of the field package.
    rewritten["training_output_dir"] = ""
    rewritten["source_dataset_path"] = ""
    return rewritten


def _copy_visual_model_registry(
    project_root: Path,
    app_root: Path,
    destination_dir: Path,
    bundled_asset_paths: dict[Path, str],
    copied: dict,
) -> None:
    registry_root = project_root / "assets" / "models" / "registry"
    index_path = registry_root / "index.json"
    if not index_path.exists():
        copied["visual_model_registry"] = True
        return

    registry = load_visual_model_registry(registry_root)
    rewritten_models = {}
    for model_name, entry in dict(registry.get("models") or {}).items():
        rewritten_models[model_name] = _rewrite_registry_entry_paths(
            project_root,
            dict(entry or {}),
            destination_dir,
            bundled_asset_paths,
        )
    registry["models"] = rewritten_models

    rewritten_history = []
    for item in list(registry.get("activation_history") or []):
        rewritten = dict(item or {})
        rewritten["model_path"] = _bundle_asset_path(
            project_root,
            str(rewritten.get("model_path") or ""),
            destination_dir,
            bundled_asset_paths,
        )
        rewritten_history.append(rewritten)
    registry["activation_history"] = rewritten_history
    registry.pop("active_entry", None)

    save_visual_model_registry(app_root / "assets" / "models" / "registry", registry)
    copied["visual_model_registry"] = True


def _rewrite_distribution_asset_paths(
    project_root: Path,
    runtime_config: SystemConfig,
    distribution_config: SystemConfig,
    app_root: Path,
    copied: dict,
) -> None:
    assets_root = app_root / "assets" / "models"
    bundled_model_paths: dict[Path, str] = {}

    model_source = _resolve_configured_source_path(project_root, runtime_config.model_path)
    copied["model"] = False
    if model_source and model_source.exists():
        distribution_config.model_path = _bundle_asset_path(project_root, runtime_config.model_path, assets_root, bundled_model_paths)
        copied["model"] = True

    fire_smoke_model_source = _resolve_configured_source_path(project_root, runtime_config.fire_smoke_model_path)
    copied["fire_smoke_model"] = fire_smoke_model_source is None
    if fire_smoke_model_source and fire_smoke_model_source.exists():
        distribution_config.fire_smoke_model_path = _bundle_asset_path(
            project_root,
            runtime_config.fire_smoke_model_path,
            assets_root,
            bundled_model_paths,
        )
        copied["fire_smoke_model"] = True

    ffmpeg_source = _resolve_ffmpeg_source_path(project_root, runtime_config)
    copied["ffmpeg"] = ffmpeg_source is None
    if ffmpeg_source and ffmpeg_source.exists():
        bundled_ffmpeg_dir = app_root / "bin"
        bundled_ffmpeg_dir.mkdir(parents=True, exist_ok=True)
        bundled_ffmpeg_path = bundled_ffmpeg_dir / ffmpeg_source.name
        shutil.copy2(ffmpeg_source, bundled_ffmpeg_path)
        distribution_config.ffmpeg_path = f"./bin/{bundled_ffmpeg_path.name}"
        copied["ffmpeg"] = True

    visual_model_source = _resolve_configured_source_path(project_root, runtime_config.visual_model_path)
    if visual_model_source and visual_model_source.exists():
        distribution_config.visual_model_path = _bundle_asset_path(
            project_root,
            runtime_config.visual_model_path,
            assets_root,
            bundled_model_paths,
        )

    visual_metrics_source = _resolve_configured_source_path(project_root, runtime_config.visual_model_metrics_path)
    if visual_metrics_source and visual_metrics_source.exists():
        distribution_config.visual_model_metrics_path = _bundle_asset_path(
            project_root,
            runtime_config.visual_model_metrics_path,
            assets_root,
            bundled_model_paths,
        )

    _copy_visual_model_registry(project_root, app_root, assets_root, bundled_model_paths, copied)


def _copy_release_scaffold(project_root: Path, frontend_dist: Path, app_root: Path) -> dict:
    return {
        "main": _copy_path(project_root / "main.py", app_root / "main.py"),
        "backend": _copy_path(project_root / "backend", app_root / "backend"),
        "frontend_dist": _copy_path(frontend_dist, app_root / "frontend" / "dist"),
        "requirements": _copy_path(project_root / "requirements.txt", app_root / "requirements.txt"),
        "requirements_onnx": _copy_path(project_root / "requirements-onnx.txt", app_root / "requirements-onnx.txt"),
        "docs_checklist": _copy_path(project_root / "docs" / "现场验收最短清单.md", app_root / "docs" / "现场验收最短清单.md"),
        "preflight": _copy_path(project_root / "scripts" / "preflight_check.py", app_root / "scripts" / "preflight_check.py"),
        "production_release_check": _copy_path(project_root / "scripts" / "verify_production_release.py", app_root / "scripts" / "verify_production_release.py"),
        "release_regression": _copy_path(project_root / "scripts" / "run_release_regression.py", app_root / "scripts" / "run_release_regression.py"),
        "ops_health_summary": _copy_path(project_root / "scripts" / "summarize_ops_health.py", app_root / "scripts" / "summarize_ops_health.py"),
        "field_enhanced_acceptance": _copy_path(project_root / "scripts" / "field_enhanced_acceptance.py", app_root / "scripts" / "field_enhanced_acceptance.py"),
        "field_validation_tasks": _copy_path(project_root / "scripts" / "generate_field_validation_tasks.py", app_root / "scripts" / "generate_field_validation_tasks.py"),
        "field_resource_closure_manifest": _copy_path(project_root / "scripts" / "field_resource_closure_manifest.py", app_root / "scripts" / "field_resource_closure_manifest.py"),
        "postgresql_runtime_smoke": _copy_path(project_root / "scripts" / "smoke_postgresql_runtime.py", app_root / "scripts" / "smoke_postgresql_runtime.py"),
        "postgresql_docker_smoke": _copy_path(project_root / "scripts" / "run_postgresql_smoke_docker.py", app_root / "scripts" / "run_postgresql_smoke_docker.py"),
        "postgresql_local_smoke": _copy_path(project_root / "scripts" / "run_postgresql_smoke_local.py", app_root / "scripts" / "run_postgresql_smoke_local.py"),
        "postgresql_migration": _copy_path(project_root / "scripts" / "migrate_sqlite_to_postgresql.py", app_root / "scripts" / "migrate_sqlite_to_postgresql.py"),
        "postgresql_cutover_drill": _copy_path(project_root / "scripts" / "drill_postgresql_cutover.py", app_root / "scripts" / "drill_postgresql_cutover.py"),
        "gateway_protocol_validation": _copy_path(project_root / "scripts" / "validate_gateway_protocol_package.py", app_root / "scripts" / "validate_gateway_protocol_package.py"),
        "start_backend": _copy_path(project_root / "scripts" / "start_backend.ps1", app_root / "scripts" / "start_backend.ps1"),
        "verify_runtime_ready": _copy_path(project_root / "scripts" / "verify_runtime_ready.ps1", app_root / "scripts" / "verify_runtime_ready.ps1"),
    }


def _resolve_python_runtime_source(python_runtime_root: str | Path | None = None) -> Path | None:
    runtime_root = Path(python_runtime_root).resolve() if python_runtime_root else Path(sys.base_prefix).resolve()
    candidate = runtime_root / "python.exe"
    if candidate.exists():
        return runtime_root
    return None


def _is_complete_windows_python_runtime(runtime_root: Path) -> bool:
    required = (
        runtime_root / "python.exe",
        runtime_root / "python312.dll",
        runtime_root / "DLLs",
        runtime_root / "Lib",
        runtime_root / "libs",
    )
    return all(path.exists() for path in required)


def _has_bundled_site_packages(runtime_root: Path) -> bool:
    site_packages_root = runtime_root / "Lib" / "site-packages"
    return site_packages_root.exists() and any(site_packages_root.iterdir())


def _ignore_python_runtime_dirs(_directory: str, entries: list[str], *, include_site_packages: bool = False) -> set[str]:
    ignored = {"__pycache__"}
    if not include_site_packages:
        ignored.add("site-packages")
    directory_parts = {part.lower() for part in Path(_directory).parts}
    if "lib" in directory_parts:
        ignored.update({"test", "tests", "idlelib", "tkinter", "turtledemo"})
    return {entry for entry in entries if entry in ignored}


def _prune_portable_unsafe_site_packages(site_packages_root: Path) -> None:
    if not site_packages_root.exists():
        return

    removable_patterns = (
        "*.pth",
        "__editable__*.py",
        "__editable__*.pth",
    )
    removable_names = {
        "__editable___grm_analytics_backend_0_1_0_finder.py",
    }

    for pattern in removable_patterns:
        for candidate in site_packages_root.glob(pattern):
            if candidate.is_file():
                candidate.unlink(missing_ok=True)

    for name in removable_names:
        candidate = site_packages_root / name
        if candidate.exists() and candidate.is_file():
            candidate.unlink(missing_ok=True)


def _copy_windows_runtime_support_dlls(source_root: Path, destination_root: Path) -> None:
    search_roots = [source_root]
    system32_root = Path(os.environ.get("SystemRoot", r"C:\Windows")).resolve() / "System32"
    if system32_root.exists():
        search_roots.append(system32_root)

    for name in WINDOWS_RUNTIME_SUPPORT_DLLS:
        for root in search_roots:
            source_file = root / name
            if source_file.exists():
                shutil.copy2(source_file, destination_root / name)
                break


def _copy_python_runtime(source_root: Path, destination_root: Path, *, include_site_packages: bool = False) -> bool:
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
            shutil.copytree(
                source_dir,
                destination_dir,
                ignore=lambda directory, entries: _ignore_python_runtime_dirs(
                    directory,
                    entries,
                    include_site_packages=include_site_packages,
                ),
            )
        else:
            shutil.copytree(source_dir, destination_dir, ignore=shutil.ignore_patterns("__pycache__"))
    if include_site_packages:
        _prune_portable_unsafe_site_packages(destination_root / "Lib" / "site-packages")
    _copy_windows_runtime_support_dlls(source_root, destination_root)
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
                "    [string]$PythonExe = '',",
                "    [switch]$AllowReadinessWarnings",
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


def _write_default_verify_runtime_ready_script(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "param(",
                "    [string]$BaseUrl = 'http://127.0.0.1:8000',",
                "    [int]$TimeoutSeconds = 120,",
                "    [int]$IntervalSeconds = 2",
                ")",
                "",
                "$ErrorActionPreference = 'Stop'",
                "[Console]::InputEncoding = [System.Text.Encoding]::UTF8",
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
                "$OutputEncoding = [Console]::OutputEncoding",
                "$env:PYTHONIOENCODING = 'utf-8'",
                "",
                "if ($IntervalSeconds -lt 1) {",
                "    throw 'IntervalSeconds must be at least 1.'",
                "}",
                "",
                "$readyUrl = ($BaseUrl.TrimEnd('/')) + '/api/health/ready'",
                "$deadline = (Get-Date).AddSeconds($TimeoutSeconds)",
                "$lastResponse = $null",
                "$lastError = ''",
                "",
                "while ((Get-Date) -lt $deadline) {",
                "    try {",
                "        $lastResponse = Invoke-RestMethod -Uri $readyUrl -TimeoutSec 5",
                "        if ($lastResponse.ready) {",
                "            $lastResponse | ConvertTo-Json -Depth 6",
                "            exit 0",
                "        }",
                "    }",
                "    catch {",
                "        $lastError = $_.Exception.Message",
                "    }",
                "",
                "    Start-Sleep -Seconds $IntervalSeconds",
                "}",
                "",
                "if ($null -ne $lastResponse) {",
                "    $lastResponse | ConvertTo-Json -Depth 6",
                "    throw \"Runtime did not become ready within $TimeoutSeconds seconds: $readyUrl\"",
                "}",
                "",
                "if (-not [string]::IsNullOrWhiteSpace($lastError)) {",
                "    throw \"Runtime did not become ready within $TimeoutSeconds seconds: $readyUrl`nLast error: $lastError\"",
                "}",
                "",
                "throw \"Runtime did not become ready within $TimeoutSeconds seconds: $readyUrl\"",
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
                'powershell -NoProfile -ExecutionPolicy Bypass -File ".\\scripts\\install_offline_release.ps1" -AllowReadinessWarnings',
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
                'powershell -NoProfile -ExecutionPolicy Bypass -File ".\\runtime\\scripts\\install_offline_release.ps1" -InPlace -SkipDependencyInstall -AllowReadinessWarnings',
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


def _write_preinstalled_bundle_fallback_install_launcher(path: Path) -> None:
    path.write_text(
        "\r\n".join(
            [
                "@echo off",
                "setlocal",
                'cd /d "%~dp0"',
                'powershell -NoProfile -ExecutionPolicy Bypass -File ".\\runtime\\scripts\\install_offline_release.ps1" -AllowReadinessWarnings',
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
                '  set "EXIT_CODE=%ERRORLEVEL%"',
                '  if not "%EXIT_CODE%"=="0" (',
                "    echo Backend startup failed. Exit code: %EXIT_CODE%",
                "    echo Review the error above before closing this window.",
                "    pause",
                "  )",
                "  exit /b %EXIT_CODE%",
                ")",
                "echo Runtime folder was not found.",
                "echo Please run 01-install-offline-runtime.cmd first.",
                "pause",
                "exit /b 1",
            ]
        ),
        encoding="ascii",
    )


def _write_bundle_verify_launcher(path: Path) -> None:
    path.write_text(
        "\r\n".join(
            [
                "@echo off",
                "setlocal",
                'cd /d "%~dp0"',
                'if exist ".\\runtime\\scripts\\verify_runtime_ready.ps1" (',
                '  powershell -NoProfile -ExecutionPolicy Bypass -File ".\\runtime\\scripts\\verify_runtime_ready.ps1"',
                "  exit /b %ERRORLEVEL%",
                ")",
                "echo Runtime verification script was not found.",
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
                "离线安装包快速开始",
                "",
                "1. 先把压缩包解压到普通目录。",
                "2. 双击 01-install-offline-runtime.cmd 创建本地运行环境。",
                "   - 如果控制台停在“管理员密码”输入提示处，说明脚本正在等待输入。",
                "   - 输入密码时屏幕不会回显字符。",
                "   - runtime\\secrets\\bootstrap-credentials.json 会在初始化完成后生成。",
                "3. 双击 02-start-monitoring-system.cmd 启动系统。",
                "4. 双击 03-verify-running-system.cmd，确认 /api/health/ready 返回 ready=true。",
                "",
                "如果缺少 runtime 目录，启动脚本会提示先执行安装。",
            ]
        ),
        encoding="utf-8",
    )


def _write_preinstalled_bundle_readme(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "预装运行时安装包快速开始",
                "",
                "1. 先把压缩包解压到普通目录。",
                "2. 双击 01-install-offline-runtime.cmd 初始化本地凭据并执行预检。",
                "   - 如果控制台停在“管理员密码”输入提示处，说明脚本正在等待输入。",
                "   - 输入密码时屏幕不会回显字符。",
                "   - runtime\\secrets\\bootstrap-credentials.json 会在初始化完成后生成。",
                "3. 双击 02-start-monitoring-system.cmd 启动系统。",
                "4. 双击 03-verify-running-system.cmd，确认 /api/health/ready 返回 ready=true。",
                "",
                "该安装包已经内置 Python 运行时和应用依赖。",
            ]
        ),
        encoding="utf-8",
    )


def _find_latest_retest_doc(docs_root: Path) -> Path | None:
    candidates = sorted(
        docs_root.glob("现场复测测试说明-*.docx"),
        key=lambda path: (path.stat().st_mtime, path.name),
        reverse=True,
    )
    if not candidates:
        return None
    return candidates[0]


def _copy_optional_docs(project_root: Path, app_root: Path, copied: dict) -> None:
    docs_root = project_root / "docs"
    optional_names = (
        "2026-06-01-现场复测补充说明-ROI预览与音频点位.md",
        "火烟数据源实验结论-2026-06-02.md",
        "现场仪表配置测试详细说明-2026-06-01.docx",
        "海康声纹采集链路现场排障单-2026-06-02.docx",
        "audio-troubleshooting-2026-06-02.docx",
        "现场复测记录模板.md",
        "现场复测记录模板.docx",
        "设备机房监控系统现场测试手册-2026-11-12.docx",
        "camera-first-pilot-quality-policy.json",
        "摄像机优先试点配置与评测指南.md",
        "柜型模板库与逐点标定操作指南-2026-12-04.md",
    )
    for name in optional_names:
        source = docs_root / name
        if source.exists():
            copied[f"doc_{name}"] = _copy_path(source, app_root / "docs" / name)

    for extra_name in ("现场复测操作手册.md", "打包前最终检查清单.md"):
        source = docs_root / extra_name
        if source.exists():
            copied[f"doc_{extra_name}"] = _copy_path(source, app_root / "docs" / extra_name)

    for pattern in ("现场发包与升级说明-*.md", "现场发包与升级说明-*.docx"):
        matches = sorted(
            docs_root.glob(pattern),
            key=lambda path: (path.stat().st_mtime, path.name),
            reverse=True,
        )
        if matches:
            latest = matches[0]
            copied[f"doc_{latest.name}"] = _copy_path(latest, app_root / "docs" / latest.name)


def _copy_field_release_evidence(project_root: Path, app_root: Path, copied: dict) -> None:
    evidence_root = project_root / "logs" / "field-release-20261112"
    for relative_path in (
        Path("evaluation") / "field-baseline-20261112-metrics.json",
        Path("roi-replay") / "roi-sample-replay-report.json",
        Path("roi-replay") / "roi-sample-replay-report.md",
    ):
        source = evidence_root / relative_path
        if source.exists():
            destination = app_root / "docs" / "evidence" / relative_path
            copied[f"evidence_{relative_path.as_posix()}"] = _copy_path(source, destination)


def _copy_release_scaffold_with_field_assets(project_root: Path, frontend_dist: Path, app_root: Path) -> dict:
    copied = {
        "main": _copy_path(project_root / "main.py", app_root / "main.py"),
        "backend": _copy_path(project_root / "backend", app_root / "backend"),
        "frontend_dist": _copy_path(frontend_dist, app_root / "frontend" / "dist"),
        "requirements": _copy_path(project_root / "requirements.txt", app_root / "requirements.txt"),
        "requirements_onnx": _copy_path(project_root / "requirements-onnx.txt", app_root / "requirements-onnx.txt"),
    }

    for name in (
        "generate_audio_offline_samples.py",
        "generate_operations_acceptance_report.py",
        "generate_field_closure_pack.py",
        "preflight_check.py",
        "verify_production_release.py",
        "run_release_regression.py",
        "summarize_ops_health.py",
        "field_enhanced_acceptance.py",
        "generate_field_validation_tasks.py",
        "field_resource_closure_manifest.py",
        "start_backend.ps1",
        "site_acceptance.py",
        "run_site_acceptance.ps1",
        "apply_camera_scene_template.py",
        "load_digital_meter_template.py",
        "browser_smoke_core_pages.py",
        "browser_smoke_camera_scene_template.py",
        "run_pilot_scene_delivery.py",
        "replay_external_roi_service_samples.py",
        "replay_roi_samples.py",
        "compare_external_roi_service.py",
        "field_roi_coverage_summary.py",
        "digital_meter_ocr.py",
        "verify_runtime_ready.ps1",
        "register_visual_model_package.py",
        "smoke_postgresql_runtime.py",
        "run_postgresql_smoke_docker.py",
        "run_postgresql_smoke_local.py",
        "validate_gateway_protocol_package.py",
        "migrate_sqlite_to_postgresql.py",
        "drill_postgresql_cutover.py",
        "restore_camera_scene_template_backup.py",
        "drill_camera_scene_template_roundtrip.py",
    ):
        copied[f"script_{name}"] = _copy_path(project_root / "scripts" / name, app_root / "scripts" / name)

    for name in ("evaluate_visual_model.py", "append_vision_eval_sample.py", "prepare_camera_first_pilot.py",
                 "browser_smoke_cabinet_point_verification.py"):
        source = project_root / "scripts" / name
        if source.exists():
            copied[f"script_{name}"] = _copy_path(source, app_root / "scripts" / name)

    for name in (
        "现场验收最短清单.md",
        "pilot-camera-acceptance-runbook.md",
        "pilot-a01-camera-config-patch.json",
        "pilot-a01-indicators.json",
        "pilot-a01-meters.json",
        "pilot-a01-meters-blue-pointer.example.json",
        "pilot-a01-switches.json",
        "formal-delivery-acceptance-checklist.md",
        "site-acceptance-report-format.md",
        "火灾烟雾积水视觉识别测试SOP.md",
        "现场安装测试说明书.md",
        "现场安装测试说明书.docx",
        "现场复测记录模板.md",
        "现场复测记录模板.docx",
    ):
        copied[f"doc_{name}"] = _copy_path(project_root / "docs" / name, app_root / "docs" / name)

    _copy_optional_docs(project_root, app_root, copied)

    latest_retest_doc = _find_latest_retest_doc(project_root / "docs")
    if latest_retest_doc is not None:
        copied[f"doc_{latest_retest_doc.name}"] = _copy_path(
            latest_retest_doc,
            app_root / "docs" / latest_retest_doc.name,
        )

    copied["samples_field_roi"] = _copy_path(project_root / "samples" / "field-roi", app_root / "samples" / "field-roi")
    vision_eval_root = project_root / "samples" / "vision-eval"
    if vision_eval_root.exists():
        copied["samples_vision_eval"] = _copy_path(vision_eval_root, app_root / "samples" / "vision-eval")
    _copy_field_release_evidence(project_root, app_root, copied)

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

    from .deployment import validate_frontend_build_current

    frontend_ready, frontend_issue, frontend_details = validate_frontend_build_current(
        str(config_path),
        dist_path=frontend_dist,
        source_path=project_root / "frontend" / "src",
    )
    if not frontend_ready:
        detail_text = json.dumps(frontend_details, ensure_ascii=False)
        raise ValueError(f"{frontend_issue} Details: {detail_text}")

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
    if python_runtime_root and python_runtime_source is None:
        raise ValueError(
            "python_runtime_root does not point to a Windows Python runtime root containing python.exe"
        )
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

    verify_script = bundle_root / "scripts" / "verify_runtime_ready.ps1"
    if not _copy_path(project_root / "scripts" / "verify_runtime_ready.ps1", verify_script):
        _write_default_verify_runtime_ready_script(verify_script)
    copied["script_verify_runtime_ready.ps1"] = True

    _write_bundle_install_launcher(bundle_root / "01-install-offline-runtime.cmd")
    _write_bundle_start_launcher(bundle_root / "02-start-monitoring-system.cmd")
    _write_bundle_verify_launcher(bundle_root / "03-verify-running-system.cmd")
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

    if skip_dependency_install and not python_runtime_root:
        raise ValueError(
            "skip_dependency_install requires python_runtime_root pointing to a preinstalled runtime bundle"
        )

    from .deployment import validate_frontend_build_current

    frontend_ready, frontend_issue, frontend_details = validate_frontend_build_current(
        str(config_path),
        dist_path=frontend_dist,
        source_path=project_root / "frontend" / "src",
    )
    if not frontend_ready:
        detail_text = json.dumps(frontend_details, ensure_ascii=False)
        raise ValueError(f"{frontend_issue} Details: {detail_text}")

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
    if python_runtime_root and python_runtime_source is None:
        raise ValueError(
            "python_runtime_root does not point to a Windows Python runtime root containing python.exe"
        )
    copied["python_runtime"] = False
    if python_runtime_source:
        if not _is_complete_windows_python_runtime(python_runtime_source):
            raise ValueError(
                "python_runtime_root is not a complete Windows Python runtime root; "
                "expected python.exe, python312.dll, DLLs, Lib, and libs at the root"
            )
        if skip_dependency_install and not _has_bundled_site_packages(python_runtime_source):
            raise ValueError(
                "python_runtime_root must include Lib/site-packages when skip_dependency_install is enabled"
            )
        copied["python_runtime"] = _copy_python_runtime(
            python_runtime_source,
            runtime_root / "python-runtime",
            include_site_packages=skip_dependency_install,
        )

        if not str(distribution_config.ffmpeg_path or "").strip():
            bundled_runtime_ffmpeg = python_runtime_source.parent / "bin" / "ffmpeg.exe"
            if bundled_runtime_ffmpeg.exists():
                packaged_ffmpeg = runtime_root / "bin" / "ffmpeg.exe"
                packaged_ffmpeg.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bundled_runtime_ffmpeg, packaged_ffmpeg)
                distribution_config.ffmpeg_path = "./bin/ffmpeg.exe"
                copied["ffmpeg"] = True
                distribution_config_path.write_text(distribution_config.to_json(), encoding="utf-8")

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

    verify_script = runtime_root / "scripts" / "verify_runtime_ready.ps1"
    if not _copy_path(project_root / "scripts" / "verify_runtime_ready.ps1", verify_script):
        _write_default_verify_runtime_ready_script(verify_script)
    copied["script_verify_runtime_ready.ps1"] = True

    if copied["python_runtime"] and dependency_install_complete:
        _write_preinstalled_bundle_install_launcher(bundle_root / "01-install-offline-runtime.cmd")
    else:
        _write_preinstalled_bundle_fallback_install_launcher(bundle_root / "01-install-offline-runtime.cmd")
    _write_bundle_start_launcher(bundle_root / "02-start-monitoring-system.cmd")
    _write_bundle_verify_launcher(bundle_root / "03-verify-running-system.cmd")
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
