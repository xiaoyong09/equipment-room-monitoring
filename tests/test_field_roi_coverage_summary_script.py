import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "field_roi_coverage_summary.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("field_roi_coverage_summary", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_field_roi_coverage_summary_reports_current_manifest_status():
    module = _load_script_module()

    report = module.build_coverage_report(MANIFEST_PATH)

    assert report["manifest_path"].endswith("samples\\field-roi\\manifest.json")
    assert report["summary"]["total_samples"] >= 22
    assert report["summary"]["roi_types_with_missing_tags"] == 0
    assert report["summary"]["coverage_gap_count"] == 0
    assert report["summary"]["sample_pool_issue_count"] == 0
    assert report["coverage_summary"]["switch"]["missing_recommended_tags"] == []
    assert report["coverage_summary"]["meter"]["missing_recommended_tags"] == []
    assert "digital_display" in report["coverage_summary"]["meter"]["present_tags"]
    assert report["coverage_gap_hints"] == []
    assert report["sample_pool_quality"]["summary"]["duplicate_source_group_count"] == 0


def test_field_roi_coverage_summary_reports_duplicate_and_deidentification_issues(tmp_path):
    module = _load_script_module()
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "tmp-field-roi",
                "samples": [
                    {
                        "id": "switch-field-001",
                        "roi_type": "switch",
                        "challenge_tags": ["fixed_camera", "field_deidentified"],
                        "image": "images/switch-field-001.png",
                        "roi": {},
                        "expected": {"state": "auto"},
                        "source": "field_roi_deidentified",
                        "source_sha256": "abc123",
                        "imported_at": "2026-07-12T00:00:00+00:00",
                    },
                    {
                        "id": "switch-field-002",
                        "roi_type": "switch",
                        "challenge_tags": ["fixed_camera"],
                        "image": "../raw/site-a/switch-field-002.png",
                        "roi": {},
                        "expected": {"state": "auto"},
                        "source": "field_roi_deidentified",
                        "source_sha256": "abc123",
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report = module.build_coverage_report(manifest_path)

    assert report["sample_pool_quality"]["summary"]["duplicate_source_group_count"] == 1
    assert report["sample_pool_quality"]["duplicate_source_groups"][0]["sample_ids"] == [
        "switch-field-001",
        "switch-field-002",
    ]
    issue_codes = {item["code"] for item in report["sample_pool_quality"]["deidentification_issues"]}
    assert {
        "missing_field_deidentified_tag",
        "missing_imported_at",
        "unscoped_image",
    }.issubset(issue_codes)
    assert any(item["roi_type"] == "switch" for item in report["coverage_gap_hints"])


def test_field_roi_coverage_summary_cli_writes_json_and_markdown(tmp_path):
    output_dir = tmp_path / "coverage"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/field_roi_coverage_summary.py",
            "--manifest",
            str(MANIFEST_PATH),
            "--output-dir",
            str(output_dir),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    body = json.loads(result.stdout)
    assert body["summary"]["roi_types_with_missing_tags"] == 0
    assert body["summary"]["sample_pool_issue_count"] == 0
    assert "digital_display" in body["coverage_summary"]["meter"]["present_tags"]
    assert (output_dir / "field-roi-coverage-summary.json").exists()
    assert (output_dir / "field-roi-coverage-summary.md").exists()
    markdown = (output_dir / "field-roi-coverage-summary.md").read_text(encoding="utf-8")
    assert "ROI 样本覆盖摘要" in markdown
    assert "missing_recommended_tags" in markdown
    assert "Coverage Gap Hints" in markdown
    assert "Sample Pool Quality" in markdown
