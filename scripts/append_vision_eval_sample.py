from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


VALID_LABELS = {"fire", "smoke", "water", "intrusion", "normal"}
VALID_SPLITS = {"smoke", "validation", "test"}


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
    parser.add_argument("--room-type", default="", help="Canonical room type, e.g. water_pump")
    parser.add_argument("--camera-id", default="", help="Site-unique camera identifier (no credentials)")
    parser.add_argument("--group-id", default="", help="Continuous recording or capture-session group; use one split per group")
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


def _write_deidentified_copy(source_image: Path, destination: Path, max_side: int) -> tuple:
    from PIL import Image, ImageFilter

    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source_image) as image:
        converted = image.convert("RGB")
        original_size = converted.size
        if max_side > 0:
            converted.thumbnail((max_side, max_side))
        # Light blur plus PNG re-encode strips source metadata and reduces site-specific detail.
        converted = converted.filter(ImageFilter.GaussianBlur(radius=0.35))
        converted.save(destination, format="PNG", optimize=True)
        return original_size, converted.size


def append_sample(
    manifest_path: Path,
    image_root: Path,
    source_image: Path,
    sample_id: str,
    label: str,
    split: str,
    bbox: list[int],
    max_side: int,
    *,
    room_type: str = "",
    camera_id: str = "",
    group_id: str = "",
) -> dict:
    manifest = _load_manifest(manifest_path)
    sample_id = str(sample_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", sample_id):
        raise ValueError("sample id must use 1-81 letters, digits, dots, underscores or hyphens")
    if label not in VALID_LABELS:
        raise ValueError(f"label must be one of: {', '.join(sorted(VALID_LABELS))}")
    if split not in VALID_SPLITS:
        raise ValueError(f"split must be one of: {', '.join(sorted(VALID_SPLITS))}")
    if not source_image.exists():
        raise FileNotFoundError(f"source image does not exist: {source_image}")
    if label != "normal" and not bbox:
        raise ValueError("Positive samples require --bbox; use --label normal for explicit negatives")
    if label == "normal" and bbox:
        raise ValueError("Normal negative samples must not contain a bounding box")
    from PIL import Image
    with Image.open(source_image) as source:
        width, height = source.size
    if bbox and (len(bbox) != 4 or min(bbox[:2]) < 0 or min(bbox[2:]) <= 0 or bbox[0] + bbox[2] > width or bbox[1] + bbox[3] > height):
        raise ValueError("Source bounding box is outside image")
    if not image_root.resolve().is_relative_to(manifest_path.parent.resolve()):
        raise ValueError("Image root must be inside the manifest directory")
    source_hash = _file_sha256(source_image)
    group_id = str(group_id or "").strip()
    if group_id and any(item.get("id") != sample_id and item.get("group_id") == group_id and item.get("split") != split
                        for item in manifest.get("samples", [])):
        raise ValueError("Capture group crosses dataset splits")
    if any(item.get("source_sha256") == source_hash and item.get("id") != sample_id for item in manifest.get("samples", [])):
        raise ValueError("Duplicate source image already exists in the evaluation manifest")

    destination = image_root / f"{sample_id}.png"
    original_size, saved_size = _write_deidentified_copy(source_image, destination, max_side=max_side)
    if bbox:
        sx, sy = saved_size[0] / original_size[0], saved_size[1] / original_size[1]
        bbox = [round(bbox[0] * sx, 4), round(bbox[1] * sy, 4), round(bbox[2] * sx, 4), round(bbox[3] * sy, 4)]
    relative_image = destination.resolve().relative_to(manifest_path.parent.resolve()).as_posix()

    samples = [item for item in list(manifest.get("samples") or []) if item.get("id") != sample_id]
    sample = {
        "id": sample_id,
        "label": label,
        "split": split,
        "image": relative_image,
        "annotations": [{"label": label, "bbox": bbox}] if bbox else [],
        "source": "field_deidentified",
        "source_sha256": source_hash,
        "image_sha256": _file_sha256(destination),
        "image_size": list(saved_size),
        "bbox_coordinate_system": "saved_image_xywh",
        "is_negative": label == "normal",
        "imported_at": datetime.now(UTC).isoformat(),
    }
    if room_type or camera_id or group_id:
        from backend.models.camera import normalize_room_type

        sample.update({"room_type": normalize_room_type(room_type),
                       "camera_id": str(camera_id or "").strip(), "group_id": group_id})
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
        room_type=args.room_type,
        camera_id=args.camera_id,
        group_id=args.group_id,
    )
    print(json.dumps(sample, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
