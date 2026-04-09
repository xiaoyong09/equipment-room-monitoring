from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.distribution import bootstrap_runtime_security


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Bootstrap runtime credentials and secrets for a site deployment.")
    parser.add_argument(
        "--config-path",
        default=str(PROJECT_ROOT / "config" / "system.json"),
        help="Path to the runtime system.json file.",
    )
    parser.add_argument(
        "--credentials-output",
        default=str(PROJECT_ROOT / "secrets" / "bootstrap-credentials.json"),
        help="Where to write the generated deployment credentials summary.",
    )
    parser.add_argument("--username", required=True, help="Initial administrator username.")
    parser.add_argument("--password", required=True, help="Initial administrator password.")
    parser.add_argument(
        "--cors-origin",
        action="append",
        default=[],
        help="Allowed CORS origin. Repeat for multiple values.",
    )
    parser.add_argument(
        "--trusted-host",
        action="append",
        default=[],
        help="Trusted host header value. Repeat for multiple values.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    result = bootstrap_runtime_security(
        config_path=args.config_path,
        credentials_output_path=args.credentials_output,
        username=args.username,
        password=args.password,
        cors_allowed_origins=args.cors_origin,
        trusted_hosts=args.trusted_host,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
