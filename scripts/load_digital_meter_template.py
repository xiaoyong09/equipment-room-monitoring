from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


DEFAULT_TEMPLATE_PATH = PROJECT_ROOT / "samples" / "field-roi" / "digital-meter-templates.json"


def load_template_library(path: str | Path = DEFAULT_TEMPLATE_PATH) -> dict:
    template_path = Path(path).resolve()
    payload = json.loads(template_path.read_text(encoding="utf-8"))
    if int(payload.get("schema_version", 0)) != 1:
        raise ValueError("digital meter template schema_version must be 1.")
    if not isinstance(payload.get("templates"), list):
        raise ValueError("digital meter template library must contain a templates list.")
    payload["_template_path"] = str(template_path)
    return payload


def get_template_config(template_id: str, path: str | Path = DEFAULT_TEMPLATE_PATH) -> dict:
    payload = load_template_library(path)
    normalized_id = str(template_id or "").strip()
    for template in payload["templates"]:
        if str(template.get("id") or "").strip() == normalized_id:
            return copy.deepcopy(dict(template.get("roi") or {}))
    raise ValueError(f"digital meter template not found: {normalized_id}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Load a reusable digital meter template config.")
    parser.add_argument("--template-path", default=str(DEFAULT_TEMPLATE_PATH))
    parser.add_argument("--template-id", required=True)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    config = get_template_config(args.template_id, args.template_path)
    print(json.dumps(config, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
