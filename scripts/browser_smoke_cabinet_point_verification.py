"""Exercise cabinet identity and point calibration against an isolated local app.

Uses synthetic images and a temporary database, never a site's cameras or database.
Build frontend first. This checks software flow, not field recognition accuracy.
"""

import argparse
import base64
from datetime import datetime
import json
import logging
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import zipfile

import cv2
import httpx
import numpy as np
from playwright.sync_api import sync_playwright, expect
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import main
from backend.models.camera import CameraIndicator, CameraMeter, CameraStatus
from backend.models.config import SystemConfig
from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.core.meter_detector import DIGITAL_DIGIT_SEGMENTS


def pointer_frame(angle):
    frame = np.full((220, 220, 3), 255, dtype=np.uint8)
    cv2.circle(frame, (110, 110), 85, (40, 40, 40), 3)
    radians = np.deg2rad(angle)
    endpoint = (int(110 + np.cos(radians) * 73), int(110 - np.sin(radians) * 73))
    cv2.line(frame, (110, 110), endpoint, (0, 0, 255), 4)
    return frame


def digital_digits(text):
    """Synthetic seven-segment image, read by the actual local recognizer."""
    frame = np.zeros((78, 20 + 40 * len(text) - 8, 3), dtype=np.uint8)
    for index, digit in enumerate(text):
        x, y = 10 + index * 40, 10
        rectangles = {"a": (6, 0, 26, 6), "b": (26, 5, 32, 27), "c": (26, 31, 32, 53),
                      "d": (6, 52, 26, 58), "e": (0, 31, 6, 53), "f": (0, 5, 6, 27), "g": (6, 26, 26, 32)}
        for segment in DIGITAL_DIGIT_SEGMENTS[digit]:
            x1, y1, x2, y2 = rectangles[segment]
            cv2.rectangle(frame, (x + x1, y + y1), (x + x2, y + y2), (0, 255, 80), -1)
    return frame


def run(output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    errors = []
    with tempfile.TemporaryDirectory(prefix="cabinet-point-smoke-", ignore_cleanup_errors=True) as temp:
        config = SystemConfig(db_path=str(Path(temp) / "monitor.db"),
                              model_path=str(Path(temp) / "missing-model.pt"),
                              log_path=str(Path(temp) / "logs"), backup_path=str(Path(temp) / "backups"),
                              use_gpu=False, enable_voice=False, enable_push=False, auth_enabled=False)
        main.SystemConfig.load = classmethod(lambda cls, filepath: config)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("isolated smoke server failed to start")
                time.sleep(0.1)
            service = main.camera_service
            camera = service.create_camera(name="柜型标定流程测试", ip="192.0.2.10", room="测试水泵房")
            camera.indicators = [CameraIndicator(
                id="run", name="测试运行灯", x=0, y=0, width=80, height=80,
                hsv_lower=[35, 60, 60], hsv_upper=[95, 255, 255],
                hsv_calibrated=False, quality_blur_threshold=0, on_meaning="运行", off_meaning="停止",
            )]
            service.update_camera(camera)
            frame = np.full((80, 80, 3), (0, 255, 0), dtype=np.uint8)

            class SyntheticProcessor:
                config = ProcessorConfig(stream_url=service._get_analysis_stream_url(camera))
                model = object()

                def get_stats(self):
                    return {"last_frame_at": datetime.now().isoformat(), "frames_read": 1, "frames_analyzed": 1}

                def update_config(self, **kwargs):
                    for key, value in kwargs.items():
                        setattr(self.config, key, value)

                def get_latest_roi_results(self):
                    return []

            service._processors[camera.id] = SyntheticProcessor()

            def snapshot(camera_id):
                _, encoded = cv2.imencode(".jpg", frame)
                return base64.b64encode(encoded).decode()

            service.capture_snapshot = snapshot
            base = f"http://127.0.0.1:{port}"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.set_default_timeout(10000)
                page.set_default_navigation_timeout(30000)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"{base}/cameras/{camera.id}")
                page.wait_for_load_state("networkidle")
                page.get_by_label("控制柜厂家", exact=True).fill("测试厂家")
                page.get_by_label("控制柜型号", exact=True).fill("XL-21")
                page.get_by_label("面板布局版本", exact=True).fill("双泵-A")
                page.get_by_label("模板版本", exact=True).fill("1.2")
                page.get_by_label("适用项目", exact=True).fill("隔离测试项目")
                page.get_by_placeholder("模板名称", exact=True).fill("测试双泵柜")
                page.get_by_role("button", name="保存 ROI 模板", exact=True).click()
                page.get_by_role("button", name="保存共享", exact=True).click()
                page.get_by_role("button", name="导出自定义", exact=True).click()
                dialog = page.get_by_role("dialog", name="导出自定义 ROI 模板")
                export = json.loads(dialog.locator("textarea").input_value())
                assert export["templates"][0]["cabinet_identity"]["model"] == "XL-21"
                dialog.get_by_role("button", name="关闭", exact=True).click()
                expect(page.locator(".el-overlay:visible")).to_have_count(0)
                page.locator(".cabinet-identity-panel").screenshot(path=str(output_dir / "cabinet-identity.png"))
                page.locator(".roi-item").filter(has_text="测试运行灯").first.click()
                check = page.locator(".point-check")
                expect(check.get_by_role("button", name="冻结画面并识别")).to_be_enabled()

                def label_sample(state):
                    check.get_by_role("button", name="冻结画面并识别").click()
                    expect(check.locator(".point-check__sample img")).to_be_visible()
                    check.get_by_placeholder("填写现场核对人").fill("流程测试员")
                    check.get_by_text("人工核对后选择", exact=True).click()
                    page.get_by_role("option", name="亮" if state == "on" else "灭", exact=True).click()
                    check.get_by_text("已核对该点位含义、单位量程及报警规则", exact=True).click()
                    expect(check.get_by_role("checkbox")).to_be_checked()
                    check.get_by_role("button", name="保存本次核对").click()
                    expect(check.get_by_text("本次核对未通过", exact=False)).to_be_visible()

                label_sample("on")
                frame[:] = (80, 80, 80)
                label_sample("off")
                check.get_by_role("button", name="用亮灭样本生成标定建议").click()
                expect(check.get_by_text("来源样本回放通过", exact=True)).to_be_visible()
                expect(check.get_by_role("button", name="将标定建议写入 ROI 草稿", exact=True)).to_be_enabled()
                check.screenshot(path=str(output_dir / "indicator-source-replay.png"))
                check.get_by_role("button", name="将标定建议写入 ROI 草稿").click()
                expect(check.get_by_role("button", name="冻结画面并识别")).to_be_disabled()
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                expect(check.get_by_text("需重新核对", exact=True)).to_be_visible()
                check.screenshot(path=str(output_dir / "point-calibration-stale.png"))
                frame[:] = (0, 255, 0)
                frame[:4, :4] = (80, 80, 80)
                check.get_by_role("button", name="冻结画面并识别").click()
                expect(check.get_by_text("识别结果：亮", exact=False)).to_be_visible()
                check.get_by_placeholder("填写现场核对人").fill("流程测试员")
                check.get_by_text("人工核对后选择", exact=True).click()
                page.get_by_role("option", name="亮", exact=True).click()
                check.get_by_text("已核对该点位含义、单位量程及报警规则", exact=True).click()
                expect(check.get_by_role("checkbox")).to_be_checked()
                check.get_by_role("button", name="保存本次核对").click()
                expect(check.get_by_text("部分工况已核对", exact=True)).to_be_visible()
                check.screenshot(path=str(output_dir / "point-verification.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                expect(check).to_have_css("min-width", "0px")
                assert check.bounding_box()["width"] >= 250
                check.screenshot(path=str(output_dir / "point-verification-mobile.png"))
                # Reuse the saved cabinet on the same image, then verify the
                # source version survives saving and a full page reload.
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="应用自定义", exact=True).click()
                page.get_by_role("button", name="应用模板", exact=True).click()
                expect(page.get_by_text("模板来源记录待保存，将随“保存 ROI”一起保存。", exact=True)).to_be_visible()
                # A failed provenance write must leave the local source draft
                # available for retry, rather than reporting a complete save.
                camera_endpoint = f"{base}/api/cameras/{camera.id}"

                def reject_source_write(route):
                    if route.request.method == "PUT":
                        route.fulfill(status=503, content_type="application/json", body='{"detail":"synthetic write failure"}')
                    else:
                        route.continue_()

                page.route(camera_endpoint, reject_source_write)
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                expect(page.get_by_text("ROI 已保存，但模板来源未保存，请重试保存 ROI。synthetic write failure", exact=True)).to_be_visible()
                expect(page.get_by_text("模板来源记录待保存，将随“保存 ROI”一起保存。", exact=True)).to_be_visible()
                page.unroute(camera_endpoint, reject_source_write)
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                expect(page.get_by_text("模板来源记录待保存，将随“保存 ROI”一起保存。", exact=True)).to_have_count(0)
                page.reload()
                page.wait_for_load_state("networkidle")
                cabinet = page.locator(".cabinet-verification-summary")
                expect(cabinet.get_by_text("来源：", exact=False)).to_be_visible()
                cabinet.screenshot(path=str(output_dir / "cabinet-summary.png"))
                with page.expect_download() as downloading:
                    cabinet.get_by_role("button", name="下载核对证据包", exact=True).click()
                archive_path = output_dir / "cabinet-point-verification.zip"
                downloading.value.save_as(archive_path)
                with zipfile.ZipFile(archive_path) as archive:
                    evidence_report = json.loads(archive.read("report.json"))
                    assert evidence_report["template_bindings"][0]["cabinet_identity"]["model"] == "XL-21"
                    assert evidence_report["template_bindings"][0]["cabinet_identity"]["template_version"] == "1.2"
                    assert len(evidence_report["observations"]) == 3
                    assert all(record["stale"] for record in evidence_report["observations"])
                    assert evidence_report["field_accepted"] is False
                cabinet.get_by_role("button", name="打开点位").last.click()
                expect(page.locator(".point-check")).to_be_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                assert cabinet.bounding_box()["width"] >= 250
                cabinet.screenshot(path=str(output_dir / "cabinet-summary-mobile.png"))

                # Exercise the new pointer fitting flow on a separate camera.
                meter_camera = service.create_camera(name="指针表标定流程测试", ip="192.0.2.11", room="隔离测试机房")
                meter_camera.meters = [CameraMeter(
                    id="pressure", name="测试压力表", x=0, y=0, width=220, height=220,
                    meter_type="analog", unit="MPa", scale_min=0, scale_max=10,
                    angle_min=0, angle_max=180, center_x=110, center_y=110, dial_radius=85,
                    pointer_backend="line_pointer", pointer_min_confidence=0.6,
                )]
                service.update_camera(meter_camera)
                service._processors[meter_camera.id] = SyntheticProcessor()
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(f"{base}/cameras/{meter_camera.id}")
                page.wait_for_load_state("networkidle")
                page.locator(".cabinet-verification-summary").get_by_role("button", name="打开点位").click()
                meter_check = page.locator(".point-check")

                def review_meter(actual, tolerance):
                    meter_check.get_by_placeholder("填写现场核对人").fill("仪表测试员")
                    meter_check.get_by_role("spinbutton").nth(0).fill(str(actual))
                    meter_check.get_by_role("spinbutton").nth(1).fill(str(tolerance))
                    meter_check.get_by_role("spinbutton").nth(1).press("Tab")
                    meter_check.get_by_text("已核对该点位含义、单位量程及报警规则", exact=True).click()
                    meter_check.get_by_role("button", name="保存本次核对", exact=True).click()
                    expect(meter_check.get_by_text("本次核对", exact=False).last).to_be_visible()

                for angle, actual in [(40, 2), (100, 4.5), (160, 8)]:
                    frame = pointer_frame(angle)
                    meter_check.get_by_role("button", name="冻结画面并识别", exact=True).click()
                    expect(meter_check.locator(".point-check__sample img")).to_be_visible()
                    review_meter(actual, 0.05)
                    expect(meter_check.get_by_text("本次核对未通过", exact=False)).to_be_visible()
                meter_check.get_by_role("button", name="用仪表样本生成标定建议", exact=True).click()
                expect(meter_check.get_by_text("实测读数", exact=False)).to_be_visible()
                meter_check.screenshot(path=str(output_dir / "meter-calibration-proposal.png"))
                meter_check.get_by_role("button", name="将仪表标定建议写入 ROI 草稿", exact=True).click()
                expect(meter_check.get_by_role("button", name="冻结画面并识别", exact=True)).to_be_disabled()
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                expect(meter_check.get_by_text("需重新核对", exact=True)).to_be_visible()
                frame = pointer_frame(130)
                meter_check.get_by_role("button", name="冻结画面并识别", exact=True).click()
                expect(meter_check.locator(".point-check__sample img")).to_be_visible()
                review_meter(6.25, 0.15)
                expect(meter_check.get_by_text("部分工况已核对", exact=True)).to_be_visible()
                expect(page.locator(".el-message:visible")).to_have_count(0)
                meter_check.screenshot(path=str(output_dir / "meter-independent-check.png"))
                frame = pointer_frame(10)
                meter_check.get_by_role("button", name="冻结画面并识别", exact=True).click()
                expect(meter_check.get_by_text("识别结果：不可判读", exact=False)).to_be_visible()
                expect(meter_check.get_by_text("指针超出现场样本标定区间", exact=False)).to_be_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.locator(".el-message:visible")).to_have_count(0)
                meter_check.screenshot(path=str(output_dir / "meter-outside-range-mobile.png"))
                with page.expect_download() as downloading:
                    page.locator(".cabinet-verification-summary").get_by_role("button", name="下载核对证据包", exact=True).click()
                downloading.value.save_as(output_dir / "meter-point-verification.zip")

                blocked_camera = service.create_camera(name="指示灯回放拦截测试", ip="192.0.2.12", room="隔离测试机房")
                blocked_camera.indicators = [CameraIndicator(
                    id="run", name="待核对绿灯", x=0, y=0, width=80, height=80,
                    hsv_lower=[35, 60, 60], hsv_upper=[95, 255, 255], hsv_calibrated=False,
                    quality_blur_threshold=0, on_meaning="运行", off_meaning="停止",
                )]
                service.update_camera(blocked_camera)
                service._processors[blocked_camera.id] = SyntheticProcessor()
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(f"{base}/cameras/{blocked_camera.id}")
                page.wait_for_load_state("networkidle")
                page.locator(".roi-item").filter(has_text="待核对绿灯").first.click()
                frame = np.full((80, 80, 3), (0, 200, 0), dtype=np.uint8)
                label_sample("on")
                frame[:] = (80, 80, 80)
                label_sample("off")
                check.get_by_role("button", name="用亮灭样本生成标定建议").click()
                expect(check.get_by_text("来源样本回放未通过，不能应用", exact=True)).to_be_visible()
                expect(check.get_by_role("button", name="将标定建议写入 ROI 草稿", exact=True)).to_be_disabled()
                assert service.get_camera(blocked_camera.id).indicators[0].hsv_calibrated is False
                check.screenshot(path=str(output_dir / "indicator-replay-blocked.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                check.screenshot(path=str(output_dir / "indicator-replay-blocked-mobile.png"))
                with page.expect_download() as downloading:
                    page.locator(".cabinet-verification-summary").get_by_role("button", name="下载核对证据包", exact=True).click()
                downloading.value.save_as(output_dir / "indicator-replay-evidence.zip")
                with zipfile.ZipFile(output_dir / "indicator-replay-evidence.zip") as archive:
                    rejected = json.loads(archive.read("report.json"))
                    assert all(item["calibration_draft"]["ready"] is False for item in rejected["observations"])
                    assert "来源样本参数回放：未通过" in archive.read("report.md").decode("utf-8")
                cabinet = page.locator(".cabinet-verification-summary")
                expect(cabinet.get_by_text("待补：不可读提示规则", exact=True)).to_be_visible()
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="不可读规则", exact=True).click()
                unreadable_row = page.locator(".alarm-rule-row").last
                expect(unreadable_row.get_by_placeholder("持续秒数")).to_have_value("30")
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                expect(cabinet.get_by_text("待补：不可读提示规则", exact=True)).to_have_count(0)
                cabinet.screenshot(path=str(output_dir / "unreadable-rule-configured.png"))
                stored = service.get_camera(blocked_camera.id)
                rule = next(rule for rule in stored.indicators[0].alarm_rules if rule["condition"] == "unavailable")
                assert rule["duration_seconds"] == 30 and rule["confirmation_frames"] == 2
                detector = VideoProcessor(ProcessorConfig(camera_id=stored.id, detect_types=[],
                    indicators=[service._build_indicator_runtime_config(stored.indicators[0])]),
                    alert_callback=service._alert_callback)
                detector.motion_detector.detect = lambda image: (False, 0)
                for _ in range(3):
                    assert detector.process_frame(frame).detections == []
                # Advance only the isolated detector's alarm start marker; do
                # not sleep, change system time or touch the running service.
                for key in detector._roi_abnormal_started_at:
                    detector._roi_abnormal_started_at[key] -= 31
                confirmed = detector.process_frame(frame)
                assert confirmed.detections[0]["alarm_category"] == "recognition_unavailable"
                alarms = [alarm for alarm in main.alarm_service.get_active_alarms() if alarm.source_id == stored.id]
                assert len(alarms) == 1
                assert "识别不可用提示" in alarms[0].title
                assert "需人工检查" in alarms[0].description
                (output_dir / "synthetic-unreadable-alarm.json").write_text(
                    json.dumps(alarms[0].to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                page.set_viewport_size({"width": 390, "height": 844})
                cabinet.screenshot(path=str(output_dir / "unreadable-rule-mobile.png"))

                # Reuse an actually fitted synthetic meter through both entry
                # points. Neither target may inherit its observed angle map.
                copied_target = service.create_camera(name="完整复制目标柜", ip="192.0.2.13", room="隔离测试机房")
                template_target = service.create_camera(name="模板复用目标柜", ip="192.0.2.14", room="隔离测试机房")
                copied_detector = VideoProcessor(ProcessorConfig(camera_id=copied_target.id))
                service._processors[copied_target.id] = copied_detector
                source_before = service.get_camera(meter_camera.id).to_dict()
                assert source_before["meters"][0]["angle_calibration_outside_policy"] == "unavailable"
                frame = pointer_frame(130)
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(f"{base}/cameras/{meter_camera.id}")
                page.wait_for_load_state("networkidle")
                page.get_by_role("button", name="复制 ROI/规则", exact=True).click()
                dialog = page.get_by_role("dialog", name="复制报警规则", exact=True)
                dialog.get_by_text("完整 ROI 配置", exact=True).click()
                dialog = page.get_by_role("dialog", name="复制 ROI 配置", exact=True)
                expect(dialog.get_by_text("源机位的现场标定标记", exact=False)).to_be_visible()
                dialog.get_by_text("完整复制目标柜 / 隔离测试机房", exact=True).click()
                dialog.screenshot(path=str(output_dir / "site-reuse-copy-dialog.png"))
                dialog.get_by_role("button", name="复制配置", exact=True).click()
                expect(dialog).to_have_count(0)
                assert service.get_camera(copied_target.id).meters[0].angle_calibration_points == []
                assert copied_detector.config.meters[0]["angle_calibration_points"] == []
                page.get_by_placeholder("模板名称", exact=True).fill("实测仪表复用测试")
                page.get_by_role("button", name="保存 ROI 模板", exact=True).click()
                page.goto(f"{base}/cameras/{template_target.id}")
                page.wait_for_load_state("networkidle")
                page.locator(".el-select").filter(has=page.get_by_role("combobox", name="自定义柜型模板", exact=True)).click()
                page.get_by_role("option", name="实测仪表复用测试", exact=False).click()
                page.get_by_role("button", name="应用自定义", exact=True).click()
                page.get_by_role("button", name="应用模板", exact=True).click()
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                cabinet = page.locator(".cabinet-verification-summary")
                expect(cabinet.get_by_text("已核对 0 个不同实际读数", exact=False)).to_be_visible()
                reused = service.get_camera(template_target.id)
                assert len(reused.meters) == 1 and reused.meters[0].angle_calibration_points == []
                assert reused.meters[0].angle_calibration_origin is None
                assert service.get_camera(meter_camera.id).to_dict() == source_before
                cabinet.screenshot(path=str(output_dir / "site-reuse-pending.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                cabinet.screenshot(path=str(output_dir / "site-reuse-pending-mobile.png"))
                (output_dir / "site-reuse-result.json").write_text(json.dumps({
                    "synthetic_only": True, "source_unchanged": True, "runtime_sync_verified": True,
                    "copied_meter": service.get_camera(copied_target.id).to_dict()["meters"][0],
                    "template_meter": reused.to_dict()["meters"][0],
                    "target_observation_count": len(main.db_service.get_camera_point_observations(template_target.id)),
                }, ensure_ascii=False, indent=2), encoding="utf-8")

                geometry_target = service.create_camera(name="仪表几何缩放测试", ip="192.0.2.15", room="隔离测试机房")
                pixel_points = [{"x": 10, "y": 10}, {"x": 90, "y": 10}, {"x": 90, "y": 90}, {"x": 10, "y": 90}]
                geometry_template = {"id": "geometry-scale", "name": "几何缩放模板", "source_image": {"width": 640, "height": 360},
                    "meters": [{"id": "dial", "name": "几何测试表", "x": 64, "y": 36, "width": 100, "height": 100,
                        "box_ratio": {"x": 0.1, "y": 0.1, "width": 100 / 640, "height": 100 / 360},
                        "center_ratio": {"x": 114 / 640, "y": 86 / 360}, "center_x": 114, "center_y": 86,
                        "dial_radius": 40, "perspective_points": pixel_points,
                        "meter_type": "analog", "scale_min": 0, "scale_max": 10, "unit": "MPa", "pointer_backend": "line_pointer"}]}
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(f"{base}/cameras/{geometry_target.id}")
                page.wait_for_load_state("networkidle")

                def import_geometry_template(template):
                    page.get_by_role("button", name="导入自定义", exact=True).click()
                    transfer = page.get_by_role("dialog", name="导入自定义 ROI 模板", exact=True)
                    transfer.locator("textarea").fill(json.dumps(template, ensure_ascii=False))
                    transfer.get_by_role("button", name="导入", exact=True).click()
                    expect(transfer).to_have_count(0)

                import_geometry_template(geometry_template)
                page.get_by_role("button", name="应用自定义", exact=True).click()
                dialog = page.get_by_role("dialog", name="应用 ROI 模板", exact=True)
                expect(dialog.get_by_role("button", name="应用模板", exact=True)).to_be_enabled()
                dialog.screenshot(path=str(output_dir / "meter-geometry-scale-preview.png"))
                dialog.get_by_role("button", name="应用模板", exact=True).click()
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                cabinet = page.locator(".cabinet-verification-summary")
                expect(cabinet.get_by_text("已核对 0 个不同实际读数", exact=False)).to_be_visible()
                scaled = service.get_camera(geometry_target.id).meters[0]
                assert (scaled.x, scaled.y, scaled.width, scaled.height) == (128, 72, 200, 200)
                assert (scaled.center_x, scaled.center_y, scaled.dial_radius) == (228, 172, 80)
                assert scaled.perspective_points == [{"x": p["x"] / 100, "y": p["y"] / 100} for p in pixel_points]

                unequal = json.loads(json.dumps(geometry_template))
                unequal.update(id="unequal-scale", name="非等比缩放模板", source_image={"width": 640, "height": 480})
                import_geometry_template(unequal)
                page.get_by_role("button", name="应用自定义", exact=True).click()
                dialog = page.get_by_role("dialog", name="应用 ROI 模板", exact=True)
                expect(dialog.get_by_text("横纵缩放比例不同", exact=False)).to_be_visible()
                dialog.screenshot(path=str(output_dir / "meter-geometry-unequal-warning.png"))
                dialog.get_by_role("button", name="取消", exact=True).click()

                invalid = json.loads(json.dumps(geometry_template))
                invalid.update(id="invalid-geometry", name="错误透视测试模板")
                invalid["meters"][0]["perspective_points"] = [pixel_points[i] for i in (0, 2, 1, 3)]
                import_geometry_template(invalid)
                page.get_by_role("button", name="应用自定义", exact=True).click()
                dialog = page.get_by_role("dialog", name="应用 ROI 模板", exact=True)
                expect(dialog.get_by_role("button", name="应用模板", exact=True)).to_be_disabled()
                expect(dialog.get_by_text("仪表透视区域须填写", exact=False)).to_be_visible()
                dialog.screenshot(path=str(output_dir / "meter-geometry-invalid-blocked.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                bounds = dialog.bounding_box()
                assert bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 390
                assert dialog.locator(".template-apply-preview").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                dialog.screenshot(path=str(output_dir / "meter-geometry-invalid-mobile.png"))
                dialog.get_by_role("button", name="取消", exact=True).click()
                assert service.get_camera(geometry_target.id).meters[0].dial_radius == 80
                (output_dir / "meter-geometry-result.json").write_text(json.dumps({
                    "synthetic_only": True, "scaled_meter": service.get_camera(geometry_target.id).to_dict()["meters"][0],
                    "invalid_apply_blocked": True, "unequal_scale_warning": True,
                }, ensure_ascii=False, indent=2), encoding="utf-8")

                digital_camera = service.create_camera(name="多显示区数字仪表测试", ip="192.0.2.16", room="隔离测试机房")
                digital_camera.meters = [CameraMeter(id="multi", name="综合数字仪表", x=0, y=0, width=264, height=78,
                    meter_type="digital", unit="V", scale_min=0, scale_max=2000,
                    digital_polarity="bright", ocr_enabled=False, ocr_command=["configured-reader", "--json"],
                    ocr_timeout_seconds=12, digital_meter_template_id="synthetic-two-field-v1",
                    sub_displays=[{"name": "voltage", "x": 0, "y": 0, "width": 0.5, "height": 1, "is_primary": True},
                                  {"name": "energy", "x": 0.5, "y": 0, "width": 0.5, "height": 1}],
                    alarm_rules=[{"id": "multi-missing", "condition": "unavailable", "enabled": True,
                                  "confirmation_frames": 1, "duration_seconds": 0}])]
                service.update_camera(digital_camera)
                service._processors[digital_camera.id] = SyntheticProcessor()
                frame = np.hstack((digital_digits("220"), digital_digits("999")))
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(f"{base}/cameras/{digital_camera.id}")
                page.wait_for_load_state("networkidle")
                page.locator(".cabinet-verification-summary").get_by_role("button", name="打开点位").click()
                fields_panel = page.locator(".digital-meter-fields")
                expect(fields_panel.get_by_text("数值报警和逐点读数核对只针对主读数", exact=False)).to_be_visible()
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                page.wait_for_load_state("networkidle")
                expect(page.locator(".point-check").get_by_role("button", name="冻结画面并识别", exact=True)).to_be_enabled()
                saved = service.get_camera(digital_camera.id).meters[0]
                assert saved.sub_displays == digital_camera.meters[0].sub_displays
                assert saved.ocr_command == ["configured-reader", "--json"] and saved.ocr_timeout_seconds == 12
                assert saved.digital_meter_template_id == "synthetic-two-field-v1"
                check = page.locator(".point-check")
                check.get_by_role("button", name="冻结画面并识别", exact=True).click()
                expect(check.get_by_text("本次数值核对对象：voltage", exact=False)).to_be_visible()
                expect(check.get_by_text("显示区 energy：999", exact=False)).to_be_visible()
                expect(check.get_by_text("识别结果：220", exact=False)).to_be_visible()
                check.get_by_placeholder("填写现场核对人").fill("数字仪表测试员")
                check.get_by_role("spinbutton").nth(0).fill("220")
                check.get_by_role("spinbutton").nth(1).fill("0.1")
                check.get_by_role("spinbutton").nth(1).press("Tab")
                check.get_by_text("已核对该点位含义、单位量程及报警规则", exact=True).click()
                check.get_by_role("button", name="保存本次核对", exact=True).click()
                expect(check.get_by_text("本次核对通过", exact=False)).to_be_visible()
                check.screenshot(path=str(output_dir / "digital-primary-check.png"))
                frame[:, :132] = 0
                check.get_by_role("button", name="冻结画面并识别", exact=True).click()
                expect(check.get_by_text("识别结果：不可判读", exact=False)).to_be_visible()
                expect(check.get_by_text("显示区 energy：999", exact=False)).to_be_visible()
                check.screenshot(path=str(output_dir / "digital-primary-unreadable.png"))
                detector = VideoProcessor(ProcessorConfig(meters=[service._build_meter_runtime_config(saved)],
                    detect_types=[], meter_confirmation_frames=1))
                missing = detector._evaluate_indicator_meter(frame)[0]
                assert missing["value"] is None and missing["primary_field"] == "voltage"
                assert missing["alarm_category"] == "recognition_unavailable" and missing["confirmed"]
                frame = np.hstack((digital_digits("220"), digital_digits("999")))
                fields_panel.locator(".el-select").click()
                page.get_by_role("option", name="energy", exact=True).click()
                expect(check.get_by_role("button", name="冻结画面并识别", exact=True)).to_be_disabled()
                page.get_by_role("textbox", name="单位", exact=True).last.fill("kWh")
                page.get_by_role("button", name="保存 ROI", exact=True).click()
                expect(check.get_by_text("需重新核对", exact=True)).to_be_visible()
                check.get_by_role("button", name="冻结画面并识别", exact=True).click()
                expect(check.get_by_text("本次数值核对对象：energy", exact=False)).to_be_visible()
                expect(check.get_by_text("识别结果：999", exact=False)).to_be_visible()
                page.reload()
                page.wait_for_load_state("networkidle")
                page.locator(".cabinet-verification-summary").get_by_role("button", name="打开点位").click()
                stored_digital = service.get_camera(digital_camera.id).meters[0]
                assert stored_digital.sub_displays[1]["is_primary"] and stored_digital.unit == "kWh"
                page.set_viewport_size({"width": 390, "height": 844})
                page.locator(".digital-meter-fields").screenshot(path=str(output_dir / "digital-fields-mobile.png"))
                with page.expect_download() as downloading:
                    page.locator(".cabinet-verification-summary").get_by_role("button", name="下载核对证据包", exact=True).click()
                downloading.value.save_as(output_dir / "digital-fields-evidence.zip")
                with zipfile.ZipFile(output_dir / "digital-fields-evidence.zip") as archive:
                    report = json.loads(archive.read("report.json"))
                    assert report["field_accepted"] is False
                    assert any(record["result"].get("primary_field") == "voltage" and record["stale"] for record in report["observations"])
                    assert "本次数值核对对象：energy" in archive.read("report.md").decode("utf-8")
                reference_camera = service.create_camera(name="历史参考隔离测试", ip="192.0.2.17", room="隔离测试机房")
                reference_camera.status = CameraStatus.ANALYZING
                reference_camera.config.detect_types = []
                reference_camera.config.meter_confirmation_frames = 1
                reference_camera.meters = [CameraMeter(id="reference", name="参考隔离数字表", x=0, y=0, width=132, height=78,
                    meter_type="digital", unit="V", scale_min=0, scale_max=500, threshold_max=250,
                    digital_polarity="bright", digital_display_crop_required=False, meter_max_delta=10,
                    meter_hold_last_good_frames=2,
                    alarm_rules=[{"id": "reference-missing", "condition": "unavailable", "enabled": True,
                                  "confirmation_frames": 1, "duration_seconds": 0}])]
                service.update_camera(reference_camera)
                reference_detector = VideoProcessor(ProcessorConfig(camera_id=reference_camera.id, detect_types=[],
                    meters=[service._build_meter_runtime_config(reference_camera.meters[0])], meter_confirmation_frames=1),
                    alert_callback=service._alert_callback)
                reference_detector.motion_detector.detect = lambda image: (False, 0)
                service._processors[reference_camera.id] = reference_detector

                def process_reference_image(image):
                    reference_detector._stats["last_frame_at"] = datetime.now().isoformat()
                    return reference_detector.process_frame(image).roi_results[0]

                frame = digital_digits("220")
                assert process_reference_image(frame)["value"] == 220
                frame = np.zeros_like(frame)
                reference_result = process_reference_image(frame)
                assert reference_result["value"] is None and reference_result["meter_reference_value"] == 220
                initial_unavailable_alarm = next(alarm for alarm in main.alarm_service.get_active_alarms()
                    if alarm.source_id == reference_camera.id and alarm.data["roi"].get("alarm_category") == "recognition_unavailable")
                assert initial_unavailable_alarm.data["roi"]["meter_reference_value"] == 220
                initial_unavailable_snapshot = json.loads(json.dumps(initial_unavailable_alarm.to_dict()))
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(f"{base}/cameras/{reference_camera.id}")
                page.wait_for_load_state("networkidle")
                runtime_row = page.locator('.runtime-item[data-roi-id="reference"]')
                expect(runtime_row.get_by_text("当前值：不可判读", exact=True)).to_be_visible()
                expect(runtime_row.get_by_text("历史参考 220", exact=False)).to_be_visible()
                runtime_row.screenshot(path=str(output_dir / "meter-reference-unavailable.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                runtime_row.screenshot(path=str(output_dir / "meter-reference-mobile.png"))
                process_reference_image(frame)
                expired_reference = process_reference_image(frame)
                assert expired_reference["meter_reference_expired"] and expired_reference["meter_reference_value"] is None
                frame = digital_digits("220")
                assert process_reference_image(frame)["value"] == 220
                frame = digital_digits("440")
                rejected_reference = process_reference_image(frame)
                assert rejected_reference["value"] is None and rejected_reference["meter_rejected_value"] == 440
                process_reference_image(frame)
                assert process_reference_image(frame)["meter_reference_expired"]
                new_high = process_reference_image(frame)
                assert new_high["value"] == 440 and new_high["is_abnormal"] and new_high["confirmed"]
                page.get_by_role("button", name="刷新", exact=True).click()
                expect(runtime_row.get_by_text("当前值：440", exact=True)).to_be_visible()
                runtime_row.screenshot(path=str(output_dir / "meter-reference-new-high.png"))
                alarms = [alarm for alarm in main.alarm_service.get_active_alarms() if alarm.source_id == reference_camera.id]
                assert len(alarms) == 2
                unavailable_alarm = next(alarm for alarm in alarms if alarm.data["roi"].get("alarm_category") == "recognition_unavailable")
                assert unavailable_alarm.data["roi"]["current_value"] is None
                assert unavailable_alarm.data["roi"]["meter_reference_only"]
                assert any(alarm.data["roi"]["current_value"] == 440 for alarm in alarms)
                (output_dir / "meter-reference-result.json").write_text(json.dumps({
                    "synthetic_only": True, "unreadable_with_reference": reference_result,
                    "expired_reference": expired_reference, "rejected_spike": rejected_reference,
                    "new_high_after_history_reset": new_high, "alarms": [alarm.to_dict() for alarm in alarms],
                    "initial_unavailable_alarm": initial_unavailable_snapshot,
                }, ensure_ascii=False, indent=2), encoding="utf-8")

                # Refresh a genuinely processed result once, then stop all ROI
                # API responses and check the page's local expiry clock.
                frame = digital_digits("440")
                process_reference_image(frame)
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="刷新", exact=True).click()
                expect(runtime_row.get_by_text("当前值：440", exact=True)).to_be_visible()
                before_count = len([alarm for alarm in main.alarm_service.get_active_alarms() if alarm.source_id == reference_camera.id])
                roi_endpoint = f"{base}/api/cameras/{reference_camera.id}/roi-results"
                page.route(roi_endpoint, lambda route: route.abort())
                expect(runtime_row.get_by_text("当前值：结果已失效", exact=True)).to_be_visible(timeout=22000)
                expect(runtime_row.get_by_text("旧结果不能代表当前状态", exact=False)).to_be_visible()
                runtime_row.screenshot(path=str(output_dir / "roi-local-expiry.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                runtime_row.screenshot(path=str(output_dir / "roi-local-expiry-mobile.png"))
                backend_stale = service.get_latest_roi_results(reference_camera.id)[0]
                assert backend_stale["roi_freshness"] == "stale" and backend_stale["value"] is None
                assert not backend_stale["confirmed"]
                assert len([alarm for alarm in main.alarm_service.get_active_alarms() if alarm.source_id == reference_camera.id]) == before_count
                page.unroute(roi_endpoint)
                recovered = process_reference_image(frame)
                page.get_by_role("button", name="刷新", exact=True).click()
                expect(runtime_row.get_by_text("当前值：440", exact=True)).to_be_visible()
                runtime_row.screenshot(path=str(output_dir / "roi-fresh-after-resume.png"))
                assert recovered["roi_freshness"] == "fresh" and len(reference_detector._meter_value_histories["reference"]) == 1
                service._processors.pop(reference_camera.id)
                inactive = service.get_latest_roi_results(reference_camera.id)[0]
                assert inactive["roi_freshness"] == "inactive" and inactive["value"] is None
                (output_dir / "roi-freshness-result.json").write_text(json.dumps({
                    "synthetic_only": True, "local_expiry_observed_after_real_wait": True,
                    "server_stale": backend_stale, "fresh_after_resume": recovered,
                    "inactive_cache": inactive, "no_new_alarm_from_expiry": True,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                browser.close()
            with httpx.Client(base_url=base) as client:
                status = client.get(f"/api/cameras/{camera.id}/point-verification/indicator/run").json()
                shared = client.get("/api/cabinet-roi-templates", params={"query": "XL-21 隔离测试项目"}).json()
                assert len(shared["items"]) == 1
                assert status["status"] == "stale" and status["passed_count"] == 0
            if errors:
                raise AssertionError(errors)
            report = {"passed": True, "synthetic_only": True, "page_errors": errors,
                      "verified": ["cabinet identity export and shared search", "frozen image human labels",
                                   "sample parameter fit", "draft dirty guard", "saved configuration invalidation",
                                   "independent new-image verification", "template source persists across reload",
                                   "failed source save retains retry draft", "cabinet summary opens points",
                                   "ZIP evidence download", "meter multi-sample calibration draft",
                                   "meter independent value verification", "outside calibration interval unavailable",
                                   "indicator source replay gates draft application", "indicator replay evidence export",
                                   "unreadable rule gap and 30 second draft", "confirmed unreadable alert persistence",
                                   "full ROI copy resets site mapping and syncs runtime", "template reuse resets fitted mapping",
                                   "source site unchanged after reuse", "reuse target requires fresh point checks",
                                   "template radius and pixel corners scale with saved ROI", "unequal scale geometry warning",
                                   "invalid perspective prevents applying template",
                                   "digital sub-display config survives save reload", "actual seven-segment composite primary recognition",
                                   "primary failure never substitutes auxiliary value", "changing primary invalidates previous point checks",
                                   "digital field metadata exported with evidence",
                                   "historical value is reference only during loss", "expired reference clears old meter history",
                                   "sustained actual change can raise equipment alarm after history reset",
                                   "local clock expires ROI when API updates fail", "server returns stale independently of fresh input stats",
                                   "fresh processing restores current state", "inactive processor cache cannot show current readings",
                                   "desktop and mobile rendering"]}
            (output_dir / "browser-smoke.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(report, ensure_ascii=False))
        finally:
            if main.camera_service:
                main.camera_service._processors.clear()
            server.should_exit = True
            thread.join(timeout=15)
            logging.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    run(parser.parse_args().output_dir.resolve())
