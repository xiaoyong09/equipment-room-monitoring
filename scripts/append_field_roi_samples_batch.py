from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.append_field_roi_sample import append_sample, _parse_challenge_tags
from scripts.field_roi_coverage_summary import build_coverage_gap_hints, build_sample_pool_quality
from scripts.replay_roi_samples import build_coverage_summary, load_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Batch append deidentified field ROI samples to samples/field-roi manifest.")
    parser.add_argument("--manifest", default=str(PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"))
    parser.add_argument("--image-root", default="", help="Directory for copied field ROI images, default: <manifest>/images")
    parser.add_argument("--batch-file", required=True, help="JSON file with an items list")
    parser.add_argument("--max-side", type=int, default=640, help="Resize longest side to this limit")
    parser.add_argument(
        "--allow-duplicate-source",
        action="store_true",
        help="Allow duplicate source_sha256 imports after manual review.",
    )
    return parser


def _load_batch(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        items = payload
    else:
        items = list(payload.get("items") or [])
    if not items:
        raise ValueError("batch file must contain at least one item")
    return [dict(item) for item in items]


def import_batch(
    manifest_path: Path,
    image_root: Path,
    batch_file: Path,
    max_side: int = 640,
    allow_duplicate_source: bool = False,
) -> dict:
    items = _load_batch(batch_file)
    imported = []
    for item in items:
        sample = append_sample(
            manifest_path=manifest_path,
            image_root=image_root,
            source_image=Path(item["source_image"]).resolve(),
            sample_id=item["sample_id"],
            roi_type=item["roi_type"],
            expected_state=item["expected_state"],
            challenge_tags=_parse_challenge_tags(item.get("challenge_tags", [])),
            template_sample_id=item.get("template_sample_id", ""),
            digital_meter_template_id=item.get("digital_meter_template_id", ""),
            baseline_image=Path(item["baseline_image"]).resolve() if item.get("baseline_image") else None,
            max_side=int(item.get("max_side", max_side) or max_side),
            allow_duplicate_source=bool(item.get("allow_duplicate_source", allow_duplicate_source)),
        )
        imported.append(sample)
    manifest = load_manifest(manifest_path)
    imported_sample_ids = [str(item.get("id", "")).strip() for item in imported]
    new_challenge_tags = sorted(
        {
            str(tag).strip()
            for item in imported
            for tag in list(item.get("challenge_tags") or [])
            if str(tag).strip()
        }
    )
    coverage_summary = build_coverage_summary(list(manifest.get("samples") or []))
    coverage_gap_hints = build_coverage_gap_hints(coverage_summary)
    sample_pool_quality = build_sample_pool_quality(list(manifest.get("samples") or []))
    return {
        "imported": len(imported),
        "items": imported,
        "imported_sample_ids": imported_sample_ids,
        "new_challenge_tags": new_challenge_tags,
        "remaining_coverage_gaps": {
            roi_type: list((summary or {}).get("missing_recommended_tags") or [])
            for roi_type, summary in coverage_summary.items()
        },
        "coverage_gap_hints": coverage_gap_hints,
        "sample_pool_quality": sample_pool_quality,
    }


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    image_root = Path(args.image_root).resolve() if args.image_root else manifest_path.parent / "images"
    result = import_batch(
        manifest_path=manifest_path,
        image_root=image_root,
        batch_file=Path(args.batch_file).resolve(),
        max_side=args.max_side,
        allow_duplicate_source=bool(args.allow_duplicate_source),
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
