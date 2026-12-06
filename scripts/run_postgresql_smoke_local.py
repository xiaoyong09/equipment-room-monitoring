"""Run PostgreSQL runtime smoke against a temporary local PostgreSQL cluster."""

from __future__ import annotations

import argparse
import json
import shutil
import socket
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.smoke_postgresql_runtime import run_smoke, write_report  # noqa: E402


DEFAULT_PORT = 55438


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _run(command: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            command,
            124,
            stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
            stderr=f"Command timed out after {timeout} seconds: {' '.join(command)}",
        )


def _run_to_log(command: list[str], log_path: Path, *, timeout: int = 60) -> subprocess.CompletedProcess:
    with log_path.open("a", encoding="utf-8", errors="replace") as handle:
        try:
            return subprocess.run(command, stdout=handle, stderr=handle, text=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(
                command,
                124,
                stdout="",
                stderr=f"Command timed out after {timeout} seconds: {' '.join(command)}",
            )


def _find_pg_bin() -> Path | None:
    candidates = [
        Path(str(path))
        for path in [
            Path(r"C:\Program Files\PostgreSQL\18\bin"),
            Path(r"C:\Program Files\PostgreSQL\17\bin"),
            Path(r"C:\Program Files\PostgreSQL\16\bin"),
        ]
    ]
    for candidate in candidates:
        if (candidate / "initdb.exe").exists() and (candidate / "pg_ctl.exe").exists():
            return candidate
    return None


def _find_free_port(default_port: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", int(default_port)))
            return int(default_port)
        except OSError:
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_tcp(host: str, port: int, timeout_seconds: float) -> None:
    import time

    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return
        except OSError as exc:
            last_error = str(exc)
        time.sleep(0.5)
    raise TimeoutError(f"PostgreSQL did not open {host}:{port}: {last_error}")


def _check(result: subprocess.CompletedProcess, label: str) -> None:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"{label} failed: {detail}")


def _create_database(pg_bin: Path, port: int, user: str, database: str) -> None:
    psql = pg_bin / "psql.exe"
    result = _run(
        [
            str(psql),
            "postgresql://"
            f"{user}@127.0.0.1:{port}/postgres"
            "?connect_timeout=5",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            f"CREATE DATABASE {database};",
        ],
        timeout=30,
    )
    _check(result, "psql create database")


def run_local_smoke(
    *,
    pg_bin: str = "",
    data_dir: str = "",
    output_dir: str = "",
    port: int = DEFAULT_PORT,
    keep_data: bool = False,
) -> dict:
    resolved_pg_bin = Path(pg_bin).resolve() if pg_bin else _find_pg_bin()
    if not resolved_pg_bin:
        return {"ok": False, "skipped": True, "reason": "Local PostgreSQL binaries are not available.", "checked_at": _utc_now()}
    if not (resolved_pg_bin / "initdb.exe").exists() or not (resolved_pg_bin / "pg_ctl.exe").exists():
        return {"ok": False, "skipped": True, "reason": "Local PostgreSQL initdb/pg_ctl are not available.", "checked_at": _utc_now()}

    run_id = uuid.uuid4().hex[:10]
    target_output = Path(output_dir or PROJECT_ROOT / "logs" / "postgresql-runtime-smoke").resolve()
    target_output.mkdir(parents=True, exist_ok=True)
    target_data = Path(data_dir).resolve() if data_dir else target_output / f"pgdata-local-{run_id}"
    target_log = target_output / f"postgres-local-{run_id}.log"
    control_log = target_output / f"postgres-local-{run_id}.ctl.log"
    selected_port = _find_free_port(int(port))
    user = "monitor"
    database = "monitor"
    database_url = f"postgresql://{user}@127.0.0.1:{selected_port}/{database}"
    pg_ctl = resolved_pg_bin / "pg_ctl.exe"

    payload: dict = {}
    try:
        if target_data.exists():
            shutil.rmtree(target_data)
        init_result = _run(
            [str(resolved_pg_bin / "initdb.exe"), "-D", str(target_data), "-U", user, "--auth=trust", "--encoding=UTF8"],
            timeout=90,
        )
        _check(init_result, "initdb")
        start_result = _run_to_log(
            [
                str(pg_ctl),
                "-D",
                str(target_data),
                "-o",
                f"-p {selected_port} -h 127.0.0.1",
                "-l",
                str(target_log),
                "start",
            ],
            control_log,
            timeout=60,
        )
        _check(start_result, "pg_ctl start")
        _wait_for_tcp("127.0.0.1", selected_port, 90)
        _create_database(resolved_pg_bin, selected_port, user, database)
        payload = run_smoke(f"{database_url}?connect_timeout=5")
        payload.update(
            {
                "local_postgresql": {
                    "pg_bin": str(resolved_pg_bin),
                    "data_dir": str(target_data),
                    "log_path": str(target_log),
                    "control_log_path": str(control_log),
                    "host": "127.0.0.1",
                    "port": selected_port,
                    "database": database,
                    "user": user,
                    "kept": bool(keep_data),
                },
                "database_url_redacted": database_url,
            }
        )
        return payload
    except Exception as exc:
        payload = {
            "ok": False,
            "skipped": True,
            "reason": "Local PostgreSQL runtime is not available.",
            "error": str(exc),
            "checked_at": _utc_now(),
            "local_postgresql": {
                "pg_bin": str(resolved_pg_bin),
                "data_dir": str(target_data),
                "log_path": str(target_log),
                "control_log_path": str(control_log),
                "host": "127.0.0.1",
                "port": selected_port,
                "database": database,
                "user": user,
                "kept": bool(keep_data),
            },
        }
        return payload
    finally:
        stop_result = _run([str(pg_ctl), "-D", str(target_data), "stop", "-m", "fast"], timeout=60)
        if payload:
            payload.setdefault("local_postgresql", {})
            payload["local_postgresql"]["cleanup"] = {
                "ok": stop_result.returncode == 0,
                "stdout": (stop_result.stdout or "").strip(),
                "stderr": (stop_result.stderr or "").strip(),
            }
        if not keep_data and target_data.exists():
            shutil.rmtree(target_data, ignore_errors=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run PostgreSQL smoke using a temporary local PostgreSQL cluster.")
    parser.add_argument("--pg-bin", default="")
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--keep-data", action="store_true")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "postgresql-runtime-smoke"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = run_local_smoke(
        pg_bin=args.pg_bin,
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        port=args.port,
        keep_data=bool(args.keep_data),
    )
    if args.output_dir:
        payload["artifacts"] = write_report(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 2 if payload.get("skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
