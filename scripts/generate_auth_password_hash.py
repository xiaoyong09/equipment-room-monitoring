import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.security import hash_password


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a password hash for formal delivery authentication.")
    parser.add_argument("password", help="Plain-text password to hash.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    print(hash_password(args.password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
