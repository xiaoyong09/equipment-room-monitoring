import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.deployment import collect_delivery_readiness
from backend.models.config import SystemConfig


def get_config_path() -> str:
    return os.environ.get("MONITOR_CONFIG_PATH", "./config/system.json")


def load_config(config_path: str) -> SystemConfig:
    if Path(config_path).exists():
        return SystemConfig.load(config_path)
    return SystemConfig()


def main() -> int:
    config_path = get_config_path()
    readiness = collect_delivery_readiness(load_config(config_path), config_path)
    print(json.dumps(readiness, ensure_ascii=False, indent=2))
    return 0 if readiness["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
