"""Run an independent persisted background-task worker."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path
import signal
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import main  # noqa: E402
from backend.core.deployment import ensure_runtime_directories  # noqa: E402
from backend.core.logging_config import configure_application_logging  # noqa: E402
from backend.services.background_worker import BackgroundWorker  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the persisted background task worker.")
    parser.add_argument("--config", default="", help="Runtime config path; defaults to MONITOR_CONFIG_PATH.")
    parser.add_argument("--node-id", default="", help="Worker node id; defaults to COMPUTERNAME/HOSTNAME.")
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--profile", default="", help="Only execute one task profile.")
    parser.add_argument("--once", action="store_true", help="Process one polling cycle and exit.")
    return parser.parse_args(argv)


def _node_id(value: str) -> str:
    return str(value or os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "local").strip() or "local"


def build_worker(args: argparse.Namespace) -> BackgroundWorker:
    config_path = str(args.config or main.get_config_path())
    config = main.load_runtime_config(config_path)
    ensure_runtime_directories(config, config_path)
    configure_application_logging(
        log_dir=config.log_path,
        level=config.log_level,
        max_mb=config.log_max_mb,
        backup_count=config.log_backup_count,
        structured=config.structured_logging_enabled,
    )
    main.config = config
    main.db_service = DatabaseService.from_config(config)
    node_id = _node_id(args.node_id)
    return BackgroundWorker(
        db=main.db_service,
        execute_profile=main._run_ops_health_refresh_profile,
        node_id=node_id,
        poll_seconds=args.poll_seconds,
        batch_size=args.batch_size,
        profile=args.profile,
        on_success=main._record_ops_health_refresh_job_success,
        on_failure=main._record_ops_health_refresh_job_failure,
        on_cancelled=main._record_ops_health_refresh_job_cancelled,
        version="background-worker.v1",
    )


async def _run(args: argparse.Namespace) -> None:
    worker = build_worker(args)
    worker.register(metadata={"profile": args.profile or "all", "batch_size": args.batch_size})
    try:
        if args.once:
            print(await worker.run_once())
            return
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, worker.stop)
            except (NotImplementedError, RuntimeError):
                pass
        await worker.run_forever()
    finally:
        worker.stop()


def main_entry(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        asyncio.run(_run(args))
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception:
        logging.getLogger(__name__).exception("Background worker failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main_entry())
