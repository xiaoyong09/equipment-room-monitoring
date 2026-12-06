from pathlib import Path

from scripts.site_acceptance import _build_manual_items


def test_site_acceptance_audio_manual_evidence_fields_cover_stream_match_checks():
    manual_audio = next(item for item in _build_manual_items() if item["id"] == "manual.audio_monitoring")

    assert manual_audio["evidence_fields"] == [
        "operator",
        "confirmed_at",
        "audio_source_id",
        "linked_camera_id",
        "stream_probe_ok",
        "attempted_sources_checked",
        "preview_stream_matches_probe",
        "resolved_stream_source",
        "attempted_streams_screenshot",
        "baseline_ready",
        "monitoring_started",
        "audible_source_confirmed",
        "note",
    ]


def test_formal_acceptance_checklist_mentions_audio_stream_consistency_review():
    content = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "formal-delivery-acceptance-checklist.md"
    ).read_text(encoding="utf-8")

    assert "主码流" in content
    assert "子码流" in content
    assert "手机" in content
    assert "系统最终命中的取流来源" in content


def test_site_acceptance_report_format_mentions_attempted_stream_evidence():
    content = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "site-acceptance-report-format.md"
    ).read_text(encoding="utf-8")

    assert "attempted_streams" in content
    assert "preview_stream_matches_probe" in content
    assert "attempted_streams_screenshot" in content
