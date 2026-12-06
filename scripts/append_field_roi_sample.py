from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PIL import Image, ImageFilter

from scripts.load_digital_meter_template import get_template_config


VALID_ROI_TYPES = {"indicator", "meter", "switch", "water_leak"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Append a deidentified field ROI sample to samples/field-roi manifest.")
    parser.add_argument("--manifest", default=str(PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"))
    parser.add_argument("--image-root", default="", help="Directory for copied field ROI images, default: <manifest>/images")
    parser.add_argument("--source-image", required=True, help="Source deidentified ROI image path")
    parser.add_argument("--baseline-image", default="", help="Optional baseline image path for water_leak samples")
    parser.add_argument("--sample-id", required=True, help="Stable sample id")
    parser.add_argument("--roi-type", required=True, choices=sorted(VALID_ROI_TYPES))
    parser.add_argument("--expected-state", required=True, help="Expected ROI state for replay")
    parser.add_argument("--template-sample-id", default="", help="Existing sample id to copy ROI config from")
    parser.add_argument(
        "--digital-meter-template-id",
        default="",
        help="Reusable digital meter template id from samples/field-roi/digital-meter-templates.json",
    )
    parser.add_argument("--challenge-tags", default="", help="Comma separated challenge tags")
    parser.add_argument("--max-side", type=int, default=640, help="Resize longest side to this limit")
    parser.add_argument(
        "--allow-duplicate-source",
        action="store_true",
        help="Allow importing a source image whose source_sha256 already exists under another sample id.",
    )
    return parser


def _load_manifest(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if int(payload.get("schema_version", 0)) != 1:
        raise ValueError("field ROI manifest schema_version must be 1.")
    if not isinstance(payload.get("samples"), list):
        raise ValueError("field ROI manifest must contain a samples list.")
    return payload


def _write_deidentified_copy(source_image: Path, destination: Path, max_side: int) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source_image) as image:
        converted = image.convert("RGB")
        if max_side > 0:
            converted.thumbnail((max_side, max_side))
        converted = converted.filter(ImageFilter.GaussianBlur(radius=0.35))
        converted.save(destination, format="PNG", optimize=True)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_challenge_tags(value) -> list[str]:
    if isinstance(value, str):
        items = value.split(",")
    else:
        items = list(value or [])
    normalized = []
    for item in items:
        text = str(item or "").strip()
        if text and text not in normalized:
            normalized.append(text)
    return normalized


def _find_template_sample(samples: list[dict], sample_id: str, roi_type: str) -> dict:
    for sample in samples:
        if str(sample.get("id", "")).strip() == sample_id:
            if str(sample.get("roi_type", "")).strip() != roi_type:
                raise ValueError(f"template sample {sample_id} does not match roi_type {roi_type}")
            return sample
    raise ValueError(f"template sample not found: {sample_id}")


def _duplicate_source_sample_ids(manifest: dict, source_sha256: str, sample_id: str) -> list[str]:
    duplicates = []
    for sample in list(manifest.get("samples") or []):
        existing_hash = str(sample.get("source_sha256") or "").strip()
        existing_id = str(sample.get("id") or "").strip()
        if existing_hash and existing_hash == source_sha256 and existing_id != sample_id:
            duplicates.append(existing_id)
    return sorted(duplicates)


def _resolve_roi_template(
    manifest: dict,
    *,
    roi_type: str,
    template_sample_id: str,
    digital_meter_template_id: str,
) -> tuple[dict, str]:
    normalized_template_sample_id = str(template_sample_id or "").strip()
    normalized_digital_meter_template_id = str(digital_meter_template_id or "").strip()

    if normalized_digital_meter_template_id:
        if roi_type != "meter":
            raise ValueError("digital_meter_template_id is only supported for roi_type=meter")
        return get_template_config(normalized_digital_meter_template_id), "digital_meter_template_id"

    if not normalized_template_sample_id:
        raise ValueError("template_sample_id or digital_meter_template_id is required")

    template = _find_template_sample(list(manifest.get("samples") or []), normalized_template_sample_id, roi_type)
    return copy.deepcopy(template.get("roi") or {}), "template_sample_id"


def append_sample(
    manifest_path: Path,
    image_root: Path,
    source_image: Path,
    sample_id: str,
    roi_type: str,
    expected_state: str,
    challenge_tags: list[str],
    template_sample_id: str,
    digital_meter_template_id: str = "",
    baseline_image: Path | None = None,
    max_side: int = 640,
    allow_duplicate_source: bool = False,
) -> dict:
    manifest = _load_manifest(manifest_path)
    sample_id = str(sample_id or "").strip()
    if not sample_id:
        raise ValueError("sample id is required")
    if roi_type not in VALID_ROI_TYPES:
        raise ValueError(f"roi_type must be one of: {', '.join(sorted(VALID_ROI_TYPES))}")
    if not source_image.exists():
        raise FileNotFoundError(f"source image does not exist: {source_image}")
    if roi_type == "water_leak" and baseline_image and not baseline_image.exists():
        raise FileNotFoundError(f"baseline image does not exist: {baseline_image}")
    source_sha256 = _file_sha256(source_image)
    duplicate_source_ids = _duplicate_source_sample_ids(manifest, source_sha256, sample_id)
    if duplicate_source_ids and not allow_duplicate_source:
        raise ValueError(
            "source image already imported as sample(s): "
            + ", ".join(duplicate_source_ids)
            + ". Use --allow-duplicate-source only after manual review."
        )

    roi_template, template_source = _resolve_roi_template(
        manifest,
        roi_type=roi_type,
        template_sample_id=template_sample_id,
        digital_meter_template_id=digital_meter_template_id,
    )
    destination = image_root / f"{sample_id}.png"
    _write_deidentified_copy(source_image, destination, max_side=max_side)
    relative_image = destination.resolve().relative_to(manifest_path.parent.resolve()).as_posix()

    sample = {
        "id": sample_id,
        "roi_type": roi_type,
        "challenge_tags": _parse_challenge_tags(challenge_tags),
        "image": relative_image,
        "roi": roi_template,
        "expected": {"state": str(expected_state or "").strip()},
        "source": "field_roi_deidentified",
        "source_sha256": source_sha256,
        "imported_at": datetime.now(UTC).isoformat(),
        "template_source": template_source,
    }
    if str(template_sample_id or "").strip():
        sample["template_sample_id"] = str(template_sample_id or "").strip()
    if str(digital_meter_template_id or "").strip():
        sample["digital_meter_template_id"] = str(digital_meter_template_id or "").strip()

    if roi_type == "water_leak":
        source_baseline = baseline_image
        if source_baseline is None:
            raise ValueError("baseline image is required for water_leak samples")
        baseline_destination = image_root / f"{sample_id}-baseline.png"
        _write_deidentified_copy(source_baseline, baseline_destination, max_side=max_side)
        sample["baseline_image"] = baseline_destination.resolve().relative_to(manifest_path.parent.resolve()).as_posix()
        sample["baseline_source_sha256"] = _file_sha256(source_baseline)

    samples = [item for item in list(manifest.get("samples") or []) if item.get("id") != sample_id]
    samples.append(sample)
    manifest["samples"] = samples
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return sample


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    image_root = Path(args.image_root).resolve() if args.image_root else manifest_path.parent / "images"
    sample = append_sample(
        manifest_path=manifest_path,
        image_root=image_root,
        source_image=Path(args.source_image).resolve(),
        sample_id=args.sample_id,
        roi_type=args.roi_type,
        expected_state=args.expected_state,
        challenge_tags=_parse_challenge_tags(args.challenge_tags),
        template_sample_id=args.template_sample_id,
        digital_meter_template_id=args.digital_meter_template_id,
        baseline_image=Path(args.baseline_image).resolve() if args.baseline_image else None,
        max_side=args.max_side,
        allow_duplicate_source=bool(args.allow_duplicate_source),
    )
    print(json.dumps(sample, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
