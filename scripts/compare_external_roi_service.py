from __future__ import annotations

import argparse
import json
import sys

from scripts.replay_external_roi_service_samples import parse_args as parse_replay_args
from scripts.replay_external_roi_service_samples import run_replay, write_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run and report an external ROI service comparison replay.")
    parser.add_argument("--manifest", default="")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--service-url", default="")
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--start-service", action="store_true")
    parser.add_argument("--visionos-service-dir", default="")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--per-sample", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    replay_args = parse_replay_args([])
    if args.manifest:
        replay_args.manifest = args.manifest
    if args.output_dir:
        replay_args.output_dir = args.output_dir
    if args.service_url:
        replay_args.service_url = args.service_url
    replay_args.timeout = args.timeout
    replay_args.start_service = bool(args.start_service)
    if args.visionos_service_dir:
        replay_args.visionos_service_dir = args.visionos_service_dir
    replay_args.port = int(args.port or 0)
    replay_args.per_sample = bool(args.per_sample)
    replay_args.include_local = True
    try:
        report = run_replay(replay_args)
        output = write_report(report, replay_args.output_dir)
        print(json.dumps({**report["summary"], "ok": report["ok"], "output": output}, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
