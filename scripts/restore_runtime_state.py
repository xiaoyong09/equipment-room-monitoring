import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.backup import restore_runtime_backup


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Restore a runtime backup package into a target directory.")
    parser.add_argument(
        "backup_dir",
        help="Backup directory containing manifest.json.",
    )
    parser.add_argument(
        "restore_root",
        help="Target root directory where config/data/model will be restored.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwrite when target files already exist.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = restore_runtime_backup(
        backup_dir=Path(args.backup_dir).resolve(),
        restore_root=Path(args.restore_root).resolve(),
        overwrite=args.overwrite,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
