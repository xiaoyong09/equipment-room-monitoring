import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.backup import create_runtime_backup
from backend.models.config import SystemConfig


def get_config_path() -> str:
    return os.environ.get("MONITOR_CONFIG_PATH", "./config/system.json")


def load_config(config_path: str) -> SystemConfig:
    return SystemConfig.load(config_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a runtime backup for delivery deployment.")
    parser.add_argument(
        "--output",
        default=None,
        help="Optional backup root directory. Defaults to backup_path from config.",
    )
    parser.add_argument(
        "--include-model",
        action="store_true",
        help="Also copy the configured model file into the backup package.",
    )
    parser.add_argument(
        "--include-frontend",
        action="store_true",
        help="Also copy the built frontend dist directory into the backup package.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config_path = get_config_path()
    result = create_runtime_backup(
        system_config=load_config(config_path),
        config_path=config_path,
        backup_root=Path(args.output).resolve() if args.output else None,
        include_model=args.include_model,
        include_frontend=args.include_frontend,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
