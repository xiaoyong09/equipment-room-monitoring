"""Export local commissioning drafts; never contact or control site equipment."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.apply_camera_scene_template import load_template_bundle, build_template_validation


VERSION = "camera-first-pilot-v1"
ROOMS = {"water_pump": "水泵房", "power_distribution": "配电房"}
ROLES = {"overview": "全景", "closeup": "表组与控制柜近景"}


def build_pilot_draft(room_type: str, role: str) -> dict:
    if room_type not in ROOMS or role not in ROLES:
        raise ValueError("Unsupported pilot room type or camera role")
    config = {
        "room_type": room_type,
        # Explicit custom + [] keeps the draft from enabling unvalidated models.
        "risk_profile": "custom",
        "detect_types": [],
        "use_sub_stream": role == "overview",
        "analyze_interval": 5.0,
        "enable_roi_diagnostics": True,
        "scene_name": f"{ROOMS[room_type]}-{ROLES[role]}",
        "cabinet_name": "待现场填写" if role == "closeup" else "",
        "primary_task": "cabinet-status" if role == "closeup" else "room-overview",
        "scene_notes": "未标定草稿：先重画ROI、核对表型/量程/亮灭含义；识别任务与ROI默认关闭。",
    }
    draft = {"config": config, "indicators": [], "meters": [], "switches": [], "water_leak_rois": []}
    if role == "closeup":
        for lamp_id, name, lower, upper in (
            ("running", "运行绿灯（待确认停机语义）", [35, 60, 60], [95, 255, 255]),
            ("fault", "故障红灯（待标定）", [0, 80, 80], [12, 255, 255]),
        ):
            draft["indicators"].append({
                "id": f"pilot-{lamp_id}", "name": name,
                "x": 0, "y": 0, "width": 40, "height": 40, "enabled": False,
                "hsv_lower": lower, "hsv_upper": upper, "normal_state": "",
                "brightness_min": 110, "hsv_calibrated": False,
                "min_roi_width_px": 24, "min_roi_height_px": 24,
                "blink_enabled": False,
            })
        # The 0..1 scale is only a disabled placeholder. No process thresholds
        # are guessed from a room type or copied from another site's equipment.
        meter = {
            "id": "pilot-meter", "name": "压力表（待核对）" if room_type == "water_pump" else "柜体仪表（待选择表型）",
            "x": 0, "y": 0, "width": 160, "height": 160, "enabled": False,
            "meter_type": "analog", "scale_min": 0, "scale_max": 1, "unit": "待核对",
            "center_x": 80, "center_y": 80, "angle_min": -120, "angle_max": 120,
            "needle_hsv_lower": [], "needle_hsv_upper": [],
            "pointer_backend": "line_pointer", "pointer_min_confidence": 0.6,
            "min_roi_width_px": 120, "min_roi_height_px": 120,
        }
        draft["meters"].append(meter)
    elif room_type == "water_pump":
        draft["water_leak_rois"].append({
            "id": "pilot-water", "name": "地面风险区（待重画和采集干燥基线）",
            "x": 0, "y": 0, "width": 320, "height": 160, "enabled": False,
            "diff_threshold": 30, "change_ratio_threshold": 0.3, "alarm_severity": "warning",
        })
    return draft


def export_pilot_drafts(output: Path) -> dict:
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    entries = []
    for room_type in ROOMS:
        for role in ROLES:
            folder = output / room_type / role
            folder.mkdir(parents=True)
            draft = build_pilot_draft(room_type, role)
            (folder / "camera-config.json").write_text(json.dumps({
                "template_version": VERSION, "config": draft["config"],
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            for name in ("indicators", "meters", "switches", "water_leak_rois"):
                (folder / f"{name}.json").write_text(json.dumps(draft[name], ensure_ascii=False, indent=2), encoding="utf-8")
            bundle = load_template_bundle(
                folder / "camera-config.json", folder / "indicators.json", folder / "meters.json",
                folder / "switches.json", folder / "water_leak_rois.json",
            )
            validation = build_template_validation(bundle)
            if not validation["ok"]:
                raise ValueError(f"Invalid pilot draft: {validation['issues']}")
            entries.append({"room_type": room_type, "role": role, "path": str(folder.relative_to(output)),
                            "template_hash": validation["template_hash"], "validation": validation})
    # Audio remains a draft as well: a camera ID must be selected and a real
    # multi-condition normal baseline captured before monitoring is started.
    (output / "audio-source-draft.json").write_text(json.dumps({
        "name": "设备房声音异常监测（待绑定摄像机）", "source_kind": "ipc_audio",
        "stream_url": "", "linked_camera_id": "", "room": "", "location": "",
        "is_enabled": False, "sample_rate": 16000, "channel_count": 1,
        "notes": "优先复用已有摄像机音频；先探流、确认声源、按实际工况建正常基线，再启动监测。",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {"schema_version": VERSION, "monitoring_only": True, "field_accepted": False,
                "status": "commissioning_draft", "templates": entries,
                "apply_warning": "应用模板会替换该摄像机对应ROI列表；先备份并审阅dry-run。坐标、表型、量程和阈值必须现场确认。"}
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prepare offline camera-first pilot commissioning drafts (no API calls).")
    parser.add_argument("--output-dir", required=True, help="New output directory; existing directories are never overwritten")
    args = parser.parse_args(argv)
    manifest = export_pilot_drafts(Path(args.output_dir))
    print(json.dumps({"output_dir": str(Path(args.output_dir).resolve()), "template_count": len(manifest["templates"]),
                      "status": manifest["status"], "field_accepted": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
