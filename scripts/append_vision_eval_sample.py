from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


VALID_LABELS = {"fire", "smoke", "water", "intrusion"}
VALID_SPLITS = {"smoke", "validation"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Append a deidentified field screenshot to samples/vision-eval manifest.")
    parser.add_argument("--manifest", default=str(PROJECT_ROOT / "samples" / "vision-eval" / "manifest.json"), help="Evaluation manifest path")
    parser.add_argument("--image-root", default="", help="Directory for copied deidentified images, default: <manifest>/images/field")
    parser.add_argument("--source-image", required=True, help="Source screenshot path")
    parser.add_argument("--sample-id", required=True, help="Stable sample id")
    parser.add_argument("--label", required=True, choices=sorted(VALID_LABELS), help="Primary label")
    parser.add_argument("--split", default="validation", choices=sorted(VALID_SPLITS), help="Evaluation split")
    parser.add_argument("--bbox", default="", help="Optional bbox as x,y,width,height")
    parser.add_argument("--max-side", type=int, default=640, help="Resize longest side to this limit")
    return parser


def _load_manifest(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "schema_version": "1.0",
        "name": "generic-vision-smoke-eval",
        "labels": sorted(VALID_LABELS),
        "samples": [],
    }


def _parse_bbox(value: str) -> list[int]:
    if not value.strip():
        return []
    parts = [int(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("--bbox must be x,y,width,height")
    if parts[2] <= 0 or parts[3] <= 0:
        raise ValueError("--bbox width and height must be positive")
    return parts


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_deidentified_copy(source_image: Path, destination: Path, max_side: int) -> None:
    from PIL import Image, ImageFilter

    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source_image) as image:
        converted = image.convert("RGB")
        if max_side > 0:
            converted.thumbnail((max_side, max_side))
        # Light blur plus PNG re-encode strips source metadata and reduces site-specific detail.
        converted = converted.filter(ImageFilter.GaussianBlur(radius=0.35))
        converted.save(destination, format="PNG", optimize=True)


def append_sample(
    manifest_path: Path,
    image_root: Path,
    source_image: Path,
    sample_id: str,
    label: str,
    split: str,
    bbox: list[int],
    max_side: int,
) -> dict:
    manifest = _load_manifest(manifest_path)
    sample_id = str(sample_id or "").strip()
    if not sample_id:
        raise ValueError("sample id is required")
    if label not in VALID_LABELS:
        raise ValueError(f"label must be one of: {', '.join(sorted(VALID_LABELS))}")
    if split not in VALID_SPLITS:
        raise ValueError(f"split must be one of: {', '.join(sorted(VALID_SPLITS))}")
    if not source_image.exists():
        raise FileNotFoundError(f"source image does not exist: {source_image}")

    destination = image_root / f"{sample_id}.png"
    _write_deidentified_copy(source_image, destination, max_side=max_side)
    relative_image = destination.resolve().relative_to(manifest_path.parent.resolve()).as_posix()

    samples = [item for item in list(manifest.get("samples") or []) if item.get("id") != sample_id]
    sample = {
        "id": sample_id,
        "label": label,
        "split": split,
        "image": relative_image,
        "annotations": [{"label": label, "bbox": bbox}] if bbox else [],
        "source": "field_deidentified",
        "source_sha256": _file_sha256(source_image),
        "imported_at": datetime.now(UTC).isoformat(),
    }
    samples.append(sample)
    manifest["samples"] = samples
    labels = list(manifest.get("labels") or [])
    if label not in labels:
        labels.append(label)
    manifest["labels"] = labels
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return sample


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    manifest_path = Path(args.manifest).resolve()
    image_root = Path(args.image_root).resolve() if args.image_root else manifest_path.parent / "images" / "field"
    sample = append_sample(
        manifest_path=manifest_path,
        image_root=image_root,
        source_image=Path(args.source_image).resolve(),
        sample_id=args.sample_id,
        label=args.label,
        split=args.split,
        bbox=_parse_bbox(args.bbox),
        max_side=args.max_side,
    )
    print(json.dumps(sample, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
