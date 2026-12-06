import importlib.util
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "compare_external_roi_service.py"
REPLAY_SCRIPT_PATH = PROJECT_ROOT / "scripts" / "replay_external_roi_service_samples.py"


def test_compare_external_roi_service_script_forces_local_compare(monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("compare_external_roi_service", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)

    captured = {}

    def fake_run_replay(args):
        captured["include_local"] = getattr(args, "include_local", False)
        captured["output_dir"] = getattr(args, "output_dir", "")
        return {"summary": {"total": 1, "passed": 1, "failed": 0, "service_errors": 0}, "ok": True}

    def fake_write_report(report, output_dir):
        captured["report"] = report
        captured["write_output_dir"] = output_dir
        return {"json": "report.json", "markdown": "report.md"}

    monkeypatch.setattr(module, "run_replay", fake_run_replay)
    monkeypatch.setattr(module, "write_report", fake_write_report)

    assert module.main(["--output-dir", "C:/tmp/compare", "--per-sample"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert captured["include_local"] is True
    assert captured["write_output_dir"] == "C:/tmp/compare"
    assert payload["ok"] is True
    assert payload["output"]["json"] == "report.json"


def test_external_roi_replay_report_exposes_local_compare_quality_gate(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("replay_external_roi_service_samples", REPLAY_SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "gate-check",
                "samples": [
                    {
                        "id": "sample-a",
                        "roi_type": "indicator",
                        "image": "sample-a.png",
                        "roi": {"id": "sample-a"},
                        "expected": {"state": "on"},
                    },
                    {
                        "id": "sample-b",
                        "roi_type": "indicator",
                        "image": "sample-b.png",
                        "roi": {"id": "sample-b"},
                        "expected": {"state": "off"},
                    },
                    {
                        "id": "sample-c",
                        "roi_type": "indicator",
                        "image": "sample-c.png",
                        "roi": {"id": "sample-c"},
                        "expected": {"state": "blink"},
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    manifest = module.load_manifest(manifest_path)
    response = {
        "ok": True,
        "result": {
            "items": [
                {"roi_id": "sample-a", "state": "on"},
                {"roi_id": "sample-b", "state": "off"},
                {"roi_id": "sample-c", "state": "blink"},
            ],
            "errors": [],
        },
    }

    monkeypatch.setattr(
        module,
        "_local_result_by_id",
        lambda manifest_path, samples, enabled: {
            "sample-a": {"status": "passed", "passed": True},
            "sample-b": {"status": "failed", "passed": False},
            "sample-c": {"status": "not_run", "reason": "unsupported"},
        },
    )

    report = module.build_replay_report(manifest, {"ok": True}, response, include_local=True)

    assert report["summary"]["local_compare_total"] == 2
    assert report["summary"]["local_compare_passed"] == 1
    assert report["summary"]["local_compare_failed"] == 1
    assert report["summary"]["local_compare_unavailable"] == 1
    assert report["summary"]["local_compare_agreement"] == 1
    assert report["summary"]["local_compare_disagreement"] == 1
    assert report["summary"]["local_compare_coverage_rate"] == 0.6667
    assert report["summary"]["local_compare_agreement_rate"] == 0.5
    assert report["summary"]["local_compare_quality_gate"]["enabled"] is True
    assert report["summary"]["local_compare_quality_gate"]["ready"] is False
    assert report["summary"]["local_compare_quality_gate"]["unavailable"] == 1
    assert report["summary"]["local_compare_quality_gate"]["disagreement"] == 1
    assert "Local compare gate" in module.render_markdown_report(report)
