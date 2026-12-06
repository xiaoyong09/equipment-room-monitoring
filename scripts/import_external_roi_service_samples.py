"""Create an external ROI service replay manifest from image files and ROI specs."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "samples" / "external-roi-service" / "field-import"
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pgm", ".ppm"}


def _load_specs(path: Path) -> List[Dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    specs = payload.get("samples") if isinstance(payload, dict) else payload
    if not isinstance(specs, list):
        raise ValueError("ROI spec must be a list or an object with samples.")
    return [dict(item) for item in specs if isinstance(item, dict)]


def _find_images(source_dir: Path) -> List[Path]:
    return sorted(
        path for path in source_dir.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def _copy_image(source: Path, output_dir: Path) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / source.name
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)
    return target.name


def _sample_from_spec(spec: Dict[str, Any], image_name: str, index: int) -> Dict[str, Any]:
    roi_type = str(spec.get("roi_type") or spec.get("type") or "").strip()
    if roi_type not in {"meter", "indicator", "switch"}:
        raise ValueError(f"Unsupported roi_type in spec #{index + 1}: {roi_type}")
    roi = dict(spec.get("roi") or spec)
    roi.setdefault("id", spec.get("id") or f"{roi_type}-{index + 1}")
    return {
        "id": str(spec.get("id") or roi.get("id")),
        "roi_type": roi_type,
        "image": str(spec.get("image") or image_name),
        "roi": roi,
        "expected": dict(spec.get("expected") or {}),
        "challenge_tags": list(spec.get("challenge_tags") or ["field_import"]),
    }


def build_manifest(source_dir: Path, spec_path: Path, output_dir: Path, sample_set: str) -> Dict[str, Any]:
    specs = _load_specs(spec_path)
    images = _find_images(source_dir)
    if not images:
        raise ValueError(f"No supported images found in {source_dir}")
    if len(specs) == 1 and len(images) > 1:
        specs = [{**specs[0], "id": f"{specs[0].get('id', 'roi')}-{index + 1}"} for index, _ in enumerate(images)]
    if len(specs) != len(images):
        raise ValueError(f"Image/spec count mismatch: {len(images)} images, {len(specs)} specs")

    samples = []
    for index, (image_path, spec) in enumerate(zip(images, specs)):
        image_name = _copy_image(image_path, output_dir)
        samples.append(_sample_from_spec(spec, image_name, index))

    return {
        "schema_version": 1,
        "sample_set": sample_set,
        "description": "Imported field images for external ROI service replay.",
        "samples": samples,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build an external ROI service replay manifest from images.")
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--roi-spec", required=True)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--sample-set", default="external-roi-service-field-import")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        output_dir = Path(args.output_dir).resolve()
        manifest = build_manifest(Path(args.source_dir).resolve(), Path(args.roi_spec).resolve(), output_dir, args.sample_set)
        manifest_path = output_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": True, "manifest": str(manifest_path), "sample_count": len(manifest["samples"])}, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
