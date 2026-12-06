"""Run PostgreSQL runtime smoke against a temporary Docker PostgreSQL."""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.smoke_postgresql_runtime import run_smoke, write_report  # noqa: E402


DEFAULT_IMAGE = "postgres:16-alpine"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 55432


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _run_docker(args: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess:
    command = ["docker", *args]
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            command,
            124,
            stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
            stderr=f"Docker command timed out after {timeout} seconds: {' '.join(command)}",
        )


def _docker_info() -> tuple[bool, str]:
    result = _run_docker(["info", "--format", "{{json .ServerVersion}}"], timeout=15)
    if result.returncode != 0:
        return False, (result.stderr or result.stdout or "docker info failed").strip()
    return True, (result.stdout or "").strip().strip('"')


def _load_image_tar(image_tar: str | Path) -> dict:
    tar_path = Path(image_tar).expanduser().resolve()
    if not tar_path.exists() or not tar_path.is_file():
        raise FileNotFoundError(f"Docker image tar does not exist: {tar_path}")
    result = _run_docker(["load", "-i", str(tar_path)], timeout=300)
    output = (result.stdout or result.stderr or "").strip()
    if result.returncode != 0:
        raise RuntimeError(output or "docker load failed")
    loaded_image = ""
    for line in output.splitlines():
        marker = "Loaded image:"
        if marker in line:
            loaded_image = line.split(marker, 1)[1].strip()
    return {
        "tar_path": str(tar_path),
        "stdout": (result.stdout or "").strip(),
        "stderr": (result.stderr or "").strip(),
        "loaded_image": loaded_image,
    }


def _wait_for_tcp(host: str, port: int, timeout_seconds: float) -> None:
    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return
        except OSError as exc:
            last_error = str(exc)
        time.sleep(0.5)
    raise TimeoutError(f"PostgreSQL container did not open {host}:{port}: {last_error}")


def _wait_for_postgresql(container_name: str, user: str, database: str, timeout_seconds: float) -> None:
    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        result = _run_docker(["exec", container_name, "pg_isready", "-U", user, "-d", database], timeout=10)
        if result.returncode == 0:
            return
        last_error = (result.stderr or result.stdout or "pg_isready failed").strip()
        time.sleep(1.0)
    raise TimeoutError(f"PostgreSQL container was not ready: {last_error}")


def _run_smoke_with_retries(database_url: str, timeout_seconds: float) -> dict:
    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            return run_smoke(database_url)
        except Exception as exc:
            last_error = str(exc)
            time.sleep(2.0)
    raise TimeoutError(f"PostgreSQL runtime smoke did not pass before timeout: {last_error}")


def _start_container(
    *,
    image: str,
    container_name: str,
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    run_timeout: int = 60,
) -> dict:
    result = _run_docker(
        [
            "run",
            "-d",
            "--pull",
            "never",
            "--name",
            container_name,
            "-e",
            f"POSTGRES_USER={user}",
            "-e",
            f"POSTGRES_PASSWORD={password}",
            "-e",
            f"POSTGRES_DB={database}",
            "-p",
            f"{host}:{port}:5432",
            image,
        ],
        timeout=run_timeout,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "docker run failed").strip())
    return {
        "container_id": result.stdout.strip(),
        "container_name": container_name,
        "image": image,
        "host": host,
        "port": port,
        "database": database,
        "user": user,
    }


def _remove_container(container_name: str) -> dict:
    try:
        result = _run_docker(["rm", "-f", container_name], timeout=30)
        return {
            "ok": result.returncode == 0,
            "stdout": (result.stdout or "").strip(),
            "stderr": (result.stderr or "").strip(),
        }
    except Exception as exc:
        return {
            "ok": False,
            "stdout": "",
            "stderr": str(exc),
        }


def _container_logs(container_name: str) -> str:
    result = _run_docker(["logs", "--tail", "80", container_name], timeout=15)
    return ((result.stdout or "") + (result.stderr or "")).strip()


def _redact_database_url(database_url: str, password: str) -> str:
    return database_url.replace(password, "***")


def _is_docker_environment_unavailable(error: str) -> bool:
    lowered = str(error or "").lower()
    markers = (
        "failed to resolve reference",
        "failed to do request",
        "no https proxy",
        "connectex",
        "connection attempt failed",
        "pull access denied",
        "repository does not exist",
        "manifest unknown",
        "no such image",
        "unable to find image",
        "image-pull-policy",
        "network is unreachable",
        "docker command timed out",
    )
    return any(marker in lowered for marker in markers)


def run_docker_smoke(
    *,
    image: str = DEFAULT_IMAGE,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    container_name: str = "",
    timeout_seconds: float = 30.0,
    keep_container: bool = False,
    image_tar: str = "",
    docker_run_timeout: int = 60,
) -> dict:
    docker_ok, docker_detail = _docker_info()
    if not docker_ok:
        return {
            "ok": False,
            "skipped": True,
            "reason": "Docker daemon is not available.",
            "detail": docker_detail,
            "checked_at": _utc_now(),
        }

    run_id = uuid.uuid4().hex[:10]
    container = container_name or f"monitor-pg-smoke-{run_id}"
    user = "monitor"
    password = f"monitor_{run_id}"
    database = "monitor"
    database_url = f"postgresql://{user}:{password}@{host}:{int(port)}/{database}"
    cleanup = {}
    container_payload = {}
    image_load_payload = {}
    payload: dict = {}
    try:
        if image_tar:
            image_load_payload = _load_image_tar(image_tar)
            image = str(image_load_payload.get("loaded_image") or image)
        container_payload = _start_container(
            image=image,
            container_name=container,
            host=host,
            port=int(port),
            user=user,
            password=password,
            database=database,
            run_timeout=int(docker_run_timeout),
        )
        _wait_for_tcp(host, int(port), timeout_seconds)
        payload = _run_smoke_with_retries(database_url, timeout_seconds)
        payload.update(
            {
                "docker": {
                    **container_payload,
                    "server_version": docker_detail,
                    "kept": bool(keep_container),
                    "image_load": image_load_payload,
                },
                "database_url_redacted": _redact_database_url(database_url, password),
            }
        )
        return payload
    except Exception as exc:
        error = str(exc)
        environment_unavailable = _is_docker_environment_unavailable(error)
        return {
            "ok": False,
            "skipped": environment_unavailable,
            "reason": "Docker PostgreSQL image is not available." if environment_unavailable else "",
            "error": error,
            "checked_at": _utc_now(),
            "docker": {
                **container_payload,
                "server_version": docker_detail,
                "kept": bool(keep_container),
                "image_load": image_load_payload,
                "logs_tail": _container_logs(container) if container_payload else "",
            },
            "database_url_redacted": _redact_database_url(database_url, password),
        }
    finally:
        if not keep_container:
            cleanup = _remove_container(container)
        if cleanup:
            payload.setdefault("docker", {})
            payload["docker"]["cleanup"] = cleanup


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run PostgreSQL smoke using a temporary Docker PostgreSQL container.")
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--container-name", default="")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--keep-container", action="store_true")
    parser.add_argument("--image-tar", default="", help="Optional postgres image archive produced by docker save.")
    parser.add_argument("--docker-run-timeout", type=int, default=60)
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "postgresql-runtime-smoke"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = run_docker_smoke(
        image=args.image,
        host=args.host,
        port=args.port,
        container_name=args.container_name,
        timeout_seconds=args.timeout,
        keep_container=bool(args.keep_container),
        image_tar=args.image_tar,
        docker_run_timeout=args.docker_run_timeout,
    )
    if args.output_dir:
        payload["artifacts"] = write_report(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 2 if payload.get("skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
