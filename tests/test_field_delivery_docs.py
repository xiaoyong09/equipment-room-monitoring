from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_field_retest_runbook_covers_audio_camera_and_gateway_steps():
    content = (PROJECT_ROOT / "docs" / "现场复测操作手册.md").read_text(encoding="utf-8")

    assert "音频流检测" in content
    assert "attempted_streams" in content
    assert "主码流" in content
    assert "子码流" in content
    assert "ROI 预览" in content
    assert "网关" in content
    assert "run_site_acceptance.ps1" in content


def test_prepackage_checklist_covers_bundle_docs_and_field_evidence():
    content = (PROJECT_ROOT / "docs" / "打包前最终检查清单.md").read_text(encoding="utf-8")

    assert "现场安装测试说明书" in content
    assert "现场复测记录模板" in content
    assert "现场复测操作手册" in content
    assert "attempted_streams" in content
    assert "系统最终命中的取流来源" in content
    assert "site-acceptance-report.md" in content
