from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.replay_roi_samples import build_coverage_summary, load_manifest


FIELD_DEIDENTIFIED_SOURCE = "field_roi_deidentified"


def _sample_id(sample: dict) -> str:
    return str(sample.get("id") or "").strip()


def _challenge_tags(sample: dict) -> list[str]:
    return [str(tag).strip() for tag in list(sample.get("challenge_tags") or []) if str(tag).strip()]


def _path_is_unscoped(raw_path: str) -> bool:
    text = str(raw_path or "").strip()
    if not text:
        return False
    path = Path(text)
    return path.is_absolute() or any(part == ".." for part in path.parts)


def build_sample_pool_quality(samples: list[dict]) -> dict:
    source_hashes: dict[str, list[str]] = {}
    deidentification_issues: list[dict] = []
    imported_count = 0

    for sample in samples:
        sample_id = _sample_id(sample)
        source_hash = str(sample.get("source_sha256") or "").strip()
        if source_hash:
            source_hashes.setdefault(source_hash, []).append(sample_id)

        if str(sample.get("source") or "").strip() != FIELD_DEIDENTIFIED_SOURCE:
            continue

        imported_count += 1
        tags = _challenge_tags(sample)
        if "field_deidentified" not in tags:
            deidentification_issues.append(
                {
                    "sample_id": sample_id,
                    "code": "missing_field_deidentified_tag",
                    "message": "Imported field sample should include challenge tag field_deidentified.",
                }
            )
        if not source_hash:
            deidentification_issues.append(
                {
                    "sample_id": sample_id,
                    "code": "missing_source_sha256",
                    "message": "Imported field sample should retain source_sha256 for duplicate detection.",
                }
            )
        if not str(sample.get("imported_at") or "").strip():
            deidentification_issues.append(
                {
                    "sample_id": sample_id,
                    "code": "missing_imported_at",
                    "message": "Imported field sample should retain imported_at for traceability.",
                }
            )
        for field in ("image", "baseline_image"):
            if _path_is_unscoped(str(sample.get(field) or "")):
                deidentification_issues.append(
                    {
                        "sample_id": sample_id,
                        "code": f"unscoped_{field}",
                        "message": f"Imported field sample {field} should be a scoped relative path.",
                    }
                )

    duplicate_source_groups = [
        {
            "source_sha256": source_hash,
            "sample_ids": sorted(set(sample_ids)),
            "count": len(set(sample_ids)),
        }
        for source_hash, sample_ids in sorted(source_hashes.items())
        if len(set(sample_ids)) > 1
    ]

    return {
        "summary": {
            "imported_deidentified_samples": imported_count,
            "duplicate_source_group_count": len(duplicate_source_groups),
            "deidentification_issue_count": len(deidentification_issues),
        },
        "duplicate_source_groups": duplicate_source_groups,
        "deidentification_issues": deidentification_issues,
    }


def build_coverage_gap_hints(coverage_summary: dict) -> list[dict]:
    hints = []
    for roi_type, item in (coverage_summary or {}).items():
        for tag in list((item or {}).get("missing_recommended_tags") or []):
            hints.append(
                {
                    "roi_type": roi_type,
                    "missing_tag": tag,
                    "suggested_challenge_tags": ["fixed_camera", tag, "field_deidentified"],
                }
            )
    return hints


def build_coverage_report(manifest_path: str | Path) -> dict:
    manifest = load_manifest(manifest_path)
    samples = list(manifest.get("samples") or [])
    coverage_summary = build_coverage_summary(list(manifest.get("samples") or []))
    roi_types_with_missing_tags = sum(
        1 for item in coverage_summary.values() if list(item.get("missing_recommended_tags") or [])
    )
    coverage_gap_hints = build_coverage_gap_hints(coverage_summary)
    sample_pool_quality = build_sample_pool_quality(samples)
    return {
        "manifest_path": str(Path(manifest["_manifest_path"]).resolve()),
        "sample_set": manifest.get("sample_set", ""),
        "summary": {
            "total_samples": len(samples),
            "roi_type_count": len(coverage_summary),
            "roi_types_with_missing_tags": roi_types_with_missing_tags,
            "coverage_gap_count": len(coverage_gap_hints),
            "sample_pool_issue_count": (
                sample_pool_quality["summary"]["duplicate_source_group_count"]
                + sample_pool_quality["summary"]["deidentification_issue_count"]
            ),
        },
        "coverage_summary": coverage_summary,
        "coverage_gap_hints": coverage_gap_hints,
        "sample_pool_quality": sample_pool_quality,
    }


def render_markdown_report(report: dict) -> str:
    lines = [
        "# ROI 样本覆盖摘要",
        "",
        f"- manifest_path: `{report.get('manifest_path', '')}`",
        f"- sample_set: `{report.get('sample_set', '')}`",
        f"- total_samples: `{report.get('summary', {}).get('total_samples', 0)}`",
        f"- roi_types_with_missing_tags: `{report.get('summary', {}).get('roi_types_with_missing_tags', 0)}`",
        f"- coverage_gap_count: `{report.get('summary', {}).get('coverage_gap_count', 0)}`",
        f"- sample_pool_issue_count: `{report.get('summary', {}).get('sample_pool_issue_count', 0)}`",
        "",
        "## Coverage",
        "",
    ]
    for roi_type, item in (report.get("coverage_summary") or {}).items():
        lines.append(f"- `{roi_type}` sample_count=`{item.get('sample_count', 0)}` tagged_sample_count=`{item.get('tagged_sample_count', 0)}`")
        lines.append(f"  present_tags: `{', '.join(item.get('present_tags') or [])}`")
        lines.append(f"  missing_recommended_tags: `{', '.join(item.get('missing_recommended_tags') or [])}`")
    lines.extend(["", "## Coverage Gap Hints", ""])
    hints = list(report.get("coverage_gap_hints") or [])
    if hints:
        for hint in hints:
            lines.append(
                f"- `{hint.get('roi_type')}` missing `{hint.get('missing_tag')}` -> "
                f"`{', '.join(hint.get('suggested_challenge_tags') or [])}`"
            )
    else:
        lines.append("- No recommended tag gaps.")
    lines.extend(["", "## Sample Pool Quality", ""])
    quality = report.get("sample_pool_quality") or {}
    quality_summary = quality.get("summary") or {}
    lines.append(f"- imported_deidentified_samples: `{quality_summary.get('imported_deidentified_samples', 0)}`")
    lines.append(f"- duplicate_source_group_count: `{quality_summary.get('duplicate_source_group_count', 0)}`")
    lines.append(f"- deidentification_issue_count: `{quality_summary.get('deidentification_issue_count', 0)}`")
    for group in quality.get("duplicate_source_groups") or []:
        lines.append(f"- duplicate source `{group.get('source_sha256')}`: `{', '.join(group.get('sample_ids') or [])}`")
    for issue in quality.get("deidentification_issues") or []:
        lines.append(f"- `{issue.get('sample_id')}` {issue.get('code')}: {issue.get('message')}")
    lines.append("")
    return "\n".join(lines)


def write_report(report: dict, output_dir: str | Path) -> dict:
    target_dir = Path(output_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "field-roi-coverage-summary.json"
    markdown_path = target_dir / "field-roi-coverage-summary.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
    return {
        "json_path": str(json_path),
        "markdown_path": str(markdown_path),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Summarize field ROI sample coverage without running full replay.")
    parser.add_argument("--manifest", default=str(PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"))
    parser.add_argument("--output-dir", default="")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    report = build_coverage_report(args.manifest)
    output = {}
    if args.output_dir:
        output = write_report(report, args.output_dir)
    print(json.dumps({**report, **output}, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
