import json
from pathlib import Path

from scripts.generate_p1_recognition_readiness import (
    CAPABILITY_DEFINITIONS,
    collect_p1_recognition_readiness,
    render_markdown_report,
    write_reports,
)


def _write_sentinel_project(root: Path) -> None:
    for definition in CAPABILITY_DEFINITIONS.values():
        for relative_path, tokens in definition["sentinels"].items():
            path = root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            existing = path.read_text(encoding="utf-8") if path.exists() else ""
            path.write_text(existing + "\n".join(tokens) + "\n", encoding="utf-8")


def _audit(items: list[dict]) -> dict:
    return {
        "schema_version": "field-configuration-audit.v1",
        "ready": all(item.get("status") != "external_required" for item in items),
        "items": items,
    }


def _release(ready: bool = True) -> dict:
    return {
        "schema_version": "production-release-readiness.v1",
        "summary": {
            "production_activation_ready": ready,
            "active_model": "candidate-v1",
            "active_stage": "pilot" if not ready else "production",
        },
        "checks": {
            "production_activation_ready": ready,
            "production_activation_block_text": "" if ready else "field evidence missing",
        },
        "issues": [] if ready else [{"check": "production_activation_ready", "message": "field evidence missing"}],
    }


def test_p1_recognition_readiness_passes_when_code_config_and_release_are_ready(tmp_path):
    _write_sentinel_project(tmp_path)
    audit_path = tmp_path / "field-audit.json"
    release_path = tmp_path / "release.json"
    audit_path.write_text(
        json.dumps(
            _audit(
                [
                    {"id": "indicator:cam:run", "asset_type": "indicator", "status": "pass"},
                    {"id": "meter:cam:pressure", "asset_type": "meter", "status": "pass"},
                    {"id": "switch:cam:auto", "asset_type": "switch", "status": "pass"},
                    {"id": "audio:pump", "asset_type": "audio", "status": "pass"},
                    {"id": "camera:cam:fire-smoke", "asset_type": "camera", "status": "pass"},
                ]
            )
        ),
        encoding="utf-8",
    )
    release_path.write_text(json.dumps(_release(True)), encoding="utf-8")

    result = collect_p1_recognition_readiness(
        project_root=tmp_path,
        configuration_audit_path=audit_path,
        production_readiness_path=release_path,
    )

    assert result["ready"] is True
    assert result["summary"]["software_ready"] is True
    assert result["summary"]["field_ready"] is True
    assert result["summary"]["release_ready"] is True
    assert {item["status"] for item in result["capabilities"]} == {"pass"}
    assert "Production activation ready: True" in render_markdown_report(result)


def test_p1_recognition_readiness_fails_closed_for_field_and_release_gaps(tmp_path):
    _write_sentinel_project(tmp_path)
    audit_path = tmp_path / "field-audit.json"
    release_path = tmp_path / "release.json"
    audit_path.write_text(
        json.dumps(
            _audit(
                [
                    {
                        "id": "indicator:cam:run",
                        "asset_type": "indicator",
                        "status": "external_required",
                        "missing": ["hsv_calibrated"],
                    },
                    {"id": "camera:cam:fire-smoke", "asset_type": "camera", "status": "pass"},
                ]
            )
        ),
        encoding="utf-8",
    )
    release_path.write_text(json.dumps(_release(False)), encoding="utf-8")

    result = collect_p1_recognition_readiness(
        project_root=tmp_path,
        configuration_audit_path=audit_path,
        production_readiness_path=release_path,
    )

    by_id = {item["id"]: item for item in result["capabilities"]}
    assert result["ready"] is False
    assert result["external_required"] is True
    assert result["summary"]["software_ready"] is True
    assert by_id["indicator_calibration_approval"]["status"] == "external_required"
    assert "field:indicator:cam:run:hsv_calibrated" in by_id["indicator_calibration_approval"]["missing"]
    assert by_id["fire_smoke_tracking_negative_retraining"]["status"] == "external_required"
    assert "production_activation_ready" in by_id["fire_smoke_tracking_negative_retraining"]["missing"]


def test_p1_recognition_readiness_reports_missing_software_sentinel(tmp_path):
    audit_path = tmp_path / "field-audit.json"
    release_path = tmp_path / "release.json"
    audit_path.write_text(json.dumps(_audit([])), encoding="utf-8")
    release_path.write_text(json.dumps(_release(True)), encoding="utf-8")

    result = collect_p1_recognition_readiness(
        project_root=tmp_path,
        configuration_audit_path=audit_path,
        production_readiness_path=release_path,
    )

    assert result["ready"] is False
    assert result["summary"]["fail"] == len(CAPABILITY_DEFINITIONS)
    assert all(item["software_ready"] is False for item in result["capabilities"])


def test_p1_recognition_readiness_writes_json_and_markdown(tmp_path):
    payload = {
        "ready": False,
        "external_required": True,
        "generated_at": "2026-07-25T00:00:00+00:00",
        "summary": {"pass": 0, "external_required": 1, "fail": 0},
        "capabilities": [],
        "release_gate": {},
    }

    artifacts = write_reports(payload, tmp_path)

    assert Path(artifacts["json_report_path"]).exists()
    assert Path(artifacts["markdown_report_path"]).exists()
