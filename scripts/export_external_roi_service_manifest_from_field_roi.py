"""Export an external ROI service replay manifest from a field ROI manifest.

This script is intentionally read-only for business state. It copies sample
images into a replay-only directory and builds a manifest that can be sent to
the independent VisionOS ROI recognition service over HTTP.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_MANIFEST = PROJECT_ROOT / "samples" / "field-roi" / "site-field5-20260601" / "manifest.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "samples" / "external-roi-service" / "field-roi-export"
SUPPORTED_ROI_TYPES = {"meter", "indicator", "switch"}


def _load_manifest(path: Path) -> Dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if int(payload.get("schema_version", 0)) != 1:
        raise ValueError("field ROI manifest schema_version must be 1.")
    if not isinstance(payload.get("samples"), list):
        raise ValueError("field ROI manifest must contain samples.")
    return payload


def _resolve_asset(manifest_path: Path, raw_path: str) -> Path:
    candidate = Path(str(raw_path or "").strip())
    if candidate.is_absolute():
        return candidate
    return (manifest_path.parent / candidate).resolve()


def _safe_image_name(path: Path, index: int) -> str:
    digest = hashlib.sha1(str(path.resolve()).encode("utf-8", errors="ignore")).hexdigest()[:10]
    suffix = path.suffix.lower() or ".png"
    stem = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in path.stem)[:48]
    return f"{index:03d}-{stem}-{digest}{suffix}"


def _copy_asset(path: Path, output_dir: Path, cache: Dict[Path, str]) -> str:
    resolved = path.resolve()
    if resolved in cache:
        return cache[resolved]
    image_dir = output_dir / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    image_name = _safe_image_name(resolved, len(cache) + 1)
    target = image_dir / image_name
    shutil.copy2(resolved, target)
    relative = f"images/{image_name}"
    cache[resolved] = relative
    return relative


def _copy_cropped_asset(path: Path, output_dir: Path, sample_id: str, roi: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("OpenCV is required when --crop-roi-images is used.") from exc

    frame = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None or getattr(frame, "size", 0) == 0:
        raise ValueError(f"image cannot be read for ROI crop: {path}")
    height, width = frame.shape[:2]
    left = max(0, int(float(roi.get("x", 0) or 0)))
    top = max(0, int(float(roi.get("y", 0) or 0)))
    right = min(width, left + max(0, int(float(roi.get("width", width) or width))))
    bottom = min(height, top + max(0, int(float(roi.get("height", height) or height))))
    if right <= left or bottom <= top:
        raise ValueError(f"invalid ROI crop bounds for sample {sample_id}: {roi}")

    image_dir = output_dir / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in sample_id)[:64]
    digest = hashlib.sha1(f"{path.resolve()}:{left}:{top}:{right}:{bottom}".encode("utf-8", errors="ignore")).hexdigest()[:10]
    image_name = f"{safe_id}-{digest}.png"
    target = image_dir / image_name
    cropped = frame[top:bottom, left:right]
    ok, encoded = cv2.imencode(".png", cropped)
    if not ok:
        raise ValueError(f"failed to write cropped ROI image: {target}")
    target.write_bytes(encoded.tobytes())

    adjusted_roi = dict(roi)
    adjusted_roi["x"] = 0
    adjusted_roi["y"] = 0
    adjusted_roi["width"] = int(right - left)
    adjusted_roi["height"] = int(bottom - top)
    if adjusted_roi.get("center_x") is not None:
        adjusted_roi["center_x"] = float(adjusted_roi["center_x"]) - left
    if adjusted_roi.get("center_y") is not None:
        adjusted_roi["center_y"] = float(adjusted_roi["center_y"]) - top
    return f"images/{image_name}", adjusted_roi


def _needs_full_frame_digital_context(roi: Dict[str, Any]) -> bool:
    if str(roi.get("meter_type") or "").strip().lower() != "digital":
        return False
    if int(float(roi.get("x", 0) or 0)) != 0 or int(float(roi.get("y", 0) or 0)) != 0:
        return False
    return bool(
        isinstance(roi.get("sub_displays"), list)
        or any(
            key in roi
            for key in (
                "digital_display_crop_x",
                "digital_display_crop_y",
                "digital_display_crop_width",
                "digital_display_crop_height",
            )
        )
    )


def _image_dimensions(path: Path) -> Tuple[int, int]:
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("OpenCV is required to read image dimensions for full-frame digital ROI export.") from exc
    frame = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None or getattr(frame, "size", 0) == 0:
        raise ValueError(f"image cannot be read for full-frame digital ROI export: {path}")
    height, width = frame.shape[:2]
    return int(width), int(height)


def _skip(reason: str, sample: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sample_id": sample.get("id"),
        "roi_type": sample.get("roi_type"),
        "reason": reason,
    }


def _export_sample(
    manifest_path: Path,
    sample: Dict[str, Any],
    output_dir: Path,
    image_cache: Dict[Path, str],
    *,
    crop_roi_images: bool = False,
) -> Tuple[Dict[str, Any] | None, Dict[str, Any] | None]:
    roi_type = str(sample.get("roi_type") or "").strip()
    if roi_type not in SUPPORTED_ROI_TYPES:
        return None, _skip("unsupported_roi_type", sample)
    if sample.get("frames"):
        return None, _skip("multi_frame_sample_not_supported_by_external_batch", sample)
    if not sample.get("image"):
        return None, _skip("missing_image_field", sample)

    image_path = _resolve_asset(manifest_path, str(sample.get("image")))
    if not image_path.exists():
        reason = "optional_asset_missing" if sample.get("optional_asset") else "image_file_missing"
        skipped = _skip(reason, sample)
        skipped["image"] = str(image_path)
        return None, skipped

    roi = dict(sample.get("roi") or {})
    source_roi_id = str(roi.get("id") or "").strip()
    sample_id = str(sample.get("id") or source_roi_id or f"{roi_type}-{len(image_cache) + 1}").strip()
    if not sample_id:
        return None, _skip("missing_sample_id", sample)
    roi["id"] = sample_id
    full_frame_digital_context = crop_roi_images and _needs_full_frame_digital_context(roi)
    should_crop_image = crop_roi_images and not full_frame_digital_context
    if should_crop_image:
        image_name, roi = _copy_cropped_asset(image_path, output_dir, sample_id, roi)
    else:
        image_name = _copy_asset(image_path, output_dir, image_cache)
        if full_frame_digital_context:
            image_width, image_height = _image_dimensions(image_path)
            roi["x"] = 0
            roi["y"] = 0
            roi["width"] = image_width
            roi["height"] = image_height

    exported = {
        "id": sample_id,
        "roi_type": roi_type,
        "image": image_name,
        "roi": roi,
        "expected": dict(sample.get("expected") or {}),
        "challenge_tags": list(sample.get("challenge_tags") or []),
        "source": {
            "manifest": str(manifest_path),
            "sample_id": sample.get("id"),
            "roi_id": source_roi_id,
            "image": str(sample.get("image") or ""),
            "roi_images_cropped": should_crop_image,
            "full_frame_digital_context": full_frame_digital_context,
        },
    }
    return exported, None


def build_external_manifest(
    source_manifest: Path,
    output_dir: Path,
    sample_set: str,
    *,
    crop_roi_images: bool = False,
) -> Dict[str, Any]:
    source_manifest = source_manifest.resolve()
    output_dir = output_dir.resolve()
    payload = _load_manifest(source_manifest)
    image_cache: Dict[Path, str] = {}
    exported_samples: List[Dict[str, Any]] = []
    skipped_samples: List[Dict[str, Any]] = []

    for sample in payload["samples"]:
        if not isinstance(sample, dict):
            skipped_samples.append({"sample_id": None, "roi_type": None, "reason": "invalid_sample_shape"})
            continue
        exported, skipped = _export_sample(
            source_manifest,
            sample,
            output_dir,
            image_cache,
            crop_roi_images=crop_roi_images,
        )
        if exported:
            exported_samples.append(exported)
        if skipped:
            skipped_samples.append(skipped)

    if not exported_samples:
        raise ValueError("No meter, indicator, or switch samples with existing single images were exported.")

    return {
        "schema_version": 1,
        "sample_set": sample_set,
        "description": "Exported from an equipment-room field ROI manifest for external ROI service replay.",
        "source_manifest": str(source_manifest),
        "exported_at": datetime.now(UTC).isoformat(),
        "samples": exported_samples,
        "conversion": {
            "source_sample_set": payload.get("sample_set", ""),
            "source_total": len(payload["samples"]),
            "exported": len(exported_samples),
            "skipped": len(skipped_samples),
            "skipped_samples": skipped_samples,
            "isolation": {
                "writes_business_data": False,
                "copies_images_to_replay_samples": True,
                "crops_roi_images": crop_roi_images,
                "uses_http_only_at_replay_time": True,
                "imports_visionos_modules": False,
            },
        },
    }


def render_markdown_report(manifest: Dict[str, Any]) -> str:
    conversion = manifest.get("conversion") or {}
    lines = [
        "# External ROI Field Manifest Export",
        "",
        f"- Source manifest: `{manifest.get('source_manifest', '')}`",
        f"- Sample set: `{manifest.get('sample_set', '')}`",
        f"- Source total: `{conversion.get('source_total', 0)}`",
        f"- Exported: `{conversion.get('exported', 0)}`",
        f"- Skipped: `{conversion.get('skipped', 0)}`",
        "",
        "## Exported Samples",
        "",
        "| Sample | Type | Image | Truth | Tags |",
        "| --- | --- | --- | --- | --- |",
    ]
    for sample in manifest.get("samples") or []:
        lines.append(
            "| {sample_id} | {roi_type} | `{image}` | `{truth}` | `{tags}` |".format(
                sample_id=sample.get("id", ""),
                roi_type=sample.get("roi_type", ""),
                image=sample.get("image", ""),
                truth=json.dumps(sample.get("expected") or {}, ensure_ascii=False),
                tags=", ".join(sample.get("challenge_tags") or []),
            )
        )

    lines.extend(["", "## Skipped Samples", "", "| Sample | Type | Reason |", "| --- | --- | --- |"])
    for skipped in conversion.get("skipped_samples") or []:
        lines.append(
            f"| {skipped.get('sample_id', '')} | {skipped.get('roi_type', '')} | `{skipped.get('reason', '')}` |"
        )

    lines.extend([
        "",
        "## Isolation",
        "",
        "- Business writes: `false`",
        "- VisionOS imports: `false`",
        "- Runtime integration: replay-only HTTP contract",
        "",
    ])
    return "\n".join(lines)


def write_outputs(manifest: Dict[str, Any], output_dir: Path) -> Dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    report_json_path = output_dir / "conversion-report.json"
    report_markdown_path = output_dir / "conversion-report.md"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    report_json_path.write_text(json.dumps(manifest["conversion"], ensure_ascii=False, indent=2), encoding="utf-8")
    report_markdown_path.write_text(render_markdown_report(manifest), encoding="utf-8")
    return {
        "manifest": str(manifest_path),
        "report_json": str(report_json_path),
        "report_markdown": str(report_markdown_path),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export a field ROI manifest for external ROI service replay.")
    parser.add_argument("--source-manifest", default=str(DEFAULT_SOURCE_MANIFEST))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--sample-set", default="external-roi-service-field-roi-export")
    parser.add_argument(
        "--crop-roi-images",
        action="store_true",
        help="Write one cropped image per ROI and reset ROI bounds to the cropped image.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        output_dir = Path(args.output_dir).resolve()
        manifest = build_external_manifest(
            Path(args.source_manifest),
            output_dir,
            str(args.sample_set),
            crop_roi_images=bool(args.crop_roi_images),
        )
        output = write_outputs(manifest, output_dir)
        print(json.dumps({**manifest["conversion"], "ok": True, "output": output}, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
