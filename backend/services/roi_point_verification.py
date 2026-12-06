"""Camera-bound, read-only sample checks using the same ROI recognition engine.

These records verify individual frozen images, not alarm timing or site acceptance.
"""

import base64
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import math
import uuid

import cv2

from backend.core.indicator_calibration import decode_indicator_samples, suggest_indicator_calibration
from backend.core.indicator_calibration_replay import replay_indicator_calibration
from backend.core.meter_sample_calibration import suggest_meter_sample_calibration
from backend.core.video_processor import ProcessorConfig, VideoProcessor


PIPELINE_VERSION = "roi-frozen-sample-v1"


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _finite(value, label):
    if value is None or isinstance(value, bool) or str(value).strip() == "":
        raise ValueError(f"{label}必须填写有限数值")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label}必须填写有限数值") from None
    if not math.isfinite(number):
        raise ValueError(f"{label}必须填写有限数值")
    return number


class RoiPointVerificationService:
    def __init__(self, db, cameras):
        self.db = db
        self.cameras = cameras

    def _point(self, camera_id, kind, roi_id):
        if kind not in ("indicator", "meter"):
            raise ValueError("当前逐点样本核对支持指示灯和仪表")
        camera = self.cameras.get_camera(camera_id)
        if not camera:
            raise LookupError("摄像机不存在")
        points = camera.indicators if kind == "indicator" else camera.meters
        point = next((item for item in points if str(item.id) == str(roi_id)), None)
        if point is None:
            raise LookupError("请先保存该点位的 ROI 配置")
        return camera, point, self._signature(camera, kind, point)

    @staticmethod
    def _signature(camera, kind, point):
        # Any saved camera edit invalidates previous checks conservatively. Stream
        # credentials are hashed, never returned in evidence or in the API response.
        config = asdict(camera.config)
        # New provenance metadata must not invalidate pre-existing signatures just
        # because a software upgrade introduced an empty optional field. Saving
        # changed bindings still changes the camera revision as usual.
        config.pop("cabinet_template_bindings", None)
        point_config = asdict(point)
        if kind == "meter":
            if point_config.get("angle_calibration_origin") is None:
                point_config.pop("angle_calibration_origin", None)
            if point_config.get("angle_calibration_outside_policy") == "clamp":
                point_config.pop("angle_calibration_outside_policy", None)
        signature = _digest({
            "pipeline": PIPELINE_VERSION, "camera_id": camera.id,
            "created_at": camera.created_at.isoformat(), "revision": camera.updated_at.isoformat(),
            "source": [camera.ip, camera.rtsp_url, camera.rtsp_main, camera.rtsp_sub],
            "config": config, "roi_kind": kind, "roi": point_config,
            **({"digital_reading_contract": "fixed-primary-v1"}
               if kind == "meter" and (point.sub_displays or point.field_text_only) else {}),
        })
        return signature

    def status(self, camera_id, kind, roi_id):
        _, point, signature = self._point(camera_id, kind, roi_id)
        records = self.db.get_roi_point_observations(camera_id, kind, roi_id)
        return self._status(camera_id, kind, point, signature, records)

    @staticmethod
    def _status(camera_id, kind, point, signature, records):
        current = [item for item in records if item["configuration_signature"] == signature]
        reviewed = [item for item in current if item.get("review")]
        passed = [item for item in reviewed if item["review"]["passed"]]
        failed = len(reviewed) - len(passed)
        coverage = []
        if kind == "indicator":
            states = {item["review"]["actual_state"] for item in passed}
            coverage = [f"{'亮' if state == 'on' else '灭'} 已核对" for state in ("on", "off") if state in states]
            complete = states >= {"on", "off"} and not point.blink_enabled
            requirement = "分别核对自然运行中的亮、灭画面；启用闪烁检测时还需连续视频专项验证。"
        else:
            values = {item["review"]["actual_value"] for item in passed}
            complete = len(values) >= 3
            coverage = [f"已核对 {len(values)} 个不同实际读数"]
            requirement = "至少核对 3 个不同实际读数；量程覆盖、阈值越界和报警时效另行验收。"
            if point.sub_displays:
                requirement += " 多显示区仅核对配置的数值主读数，其他区不计入本点位精度通过。"
            if point.field_text_only:
                complete = False
                requirement = "该点位为文字辅助显示，不参与数值精度核对；请为数值区域建立仪表点位。"
        state = ("failed" if failed else "checked" if complete else "partial" if reviewed
                 else "pending" if current or not records else "stale")
        return {
            "camera_id": camera_id, "roi_kind": kind, "roi_id": point.id, "roi_name": point.name,
            "configuration_signature": signature, "status": state,
            "reviewed_count": len(reviewed), "passed_count": len(passed), "failed_count": failed,
            "coverage": coverage, "requirement": requirement,
            "scope": "冻结画面的读数/静态亮灭核对，不代表项目验收通过。",
            "items": [{**{key: value for key, value in item.items() if key != "image"},
                       "stale": item["configuration_signature"] != signature} for item in records],
        }

    @staticmethod
    def _template_sources(camera, kind, roi_id):
        return [item for item in camera.config.cabinet_template_bindings
                if any(ref["roi_kind"] == kind and ref["roi_id"] == roi_id for ref in item["point_refs"])]

    def camera_summary(self, camera_id, *, include_evidence=False):
        camera = self.cameras.get_camera(camera_id)
        if not camera:
            raise LookupError("摄像机不存在")
        records = self.db.get_camera_point_observations(camera_id)
        by_point = {}
        for record in records:
            by_point.setdefault((record["roi_kind"], record["roi_id"]), []).append(record)
        rows = []
        for kind, points in (("indicator", camera.indicators), ("meter", camera.meters)):
            for point in points:
                status = self._status(camera.id, kind, point, self._signature(camera, kind, point),
                                      by_point.get((kind, point.id), []))
                rows.append({
                    **{key: value for key, value in status.items() if key != "items"},
                    "enabled": point.enabled, "unit": getattr(point, "unit", ""),
                    "algorithm": (getattr(point, "ocr_backend", "") if getattr(point, "meter_type", "") == "digital"
                                  else getattr(point, "pointer_backend", "") if kind == "meter" else "HSV + 亮灭双阈值"),
                    "template_sources": self._template_sources(camera, kind, point.id),
                    "history_count": len(status["items"]),
                    "stale_count": sum(item["stale"] for item in status["items"]),
                    "unreadable_rule_configured": any(rule.get("enabled", True) is not False
                        and str(rule.get("condition") or rule.get("type") or "").strip().lower() == "unavailable"
                        for rule in point.alarm_rules if isinstance(rule, dict)),
                })
        enabled = [row for row in rows if row["enabled"]]
        counts = {state: sum(row["status"] == state for row in enabled)
                  for state in ("checked", "pending", "partial", "stale", "failed")}
        counts.update(total=len(rows), enabled=len(enabled), disabled=len(rows) - len(enabled),
                      outstanding=sum(row["status"] != "checked" for row in enabled),
                      observations=len(records), unreadable_rule_missing=sum(not row["unreadable_rule_configured"] for row in enabled))
        active_keys = {(row["roi_kind"], row["roi_id"]) for row in rows}
        unsupported = {"switches": len(camera.switches),
                       "water_leak_rois": sum(item.type == "water_leak" for item in camera.rois)}
        complete = bool(enabled) and counts["outstanding"] == 0
        summary = {
            "schema_version": "cabinet-point-verification-summary.v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "camera": {"id": camera.id, "name": camera.name, "room": camera.room, "location": camera.location,
                       "cabinet_name": camera.config.cabinet_name, "room_type": camera.config.room_type,
                       "configuration_revision": camera.updated_at.isoformat()},
            "template_bindings": camera.config.cabinet_template_bindings,
            "status": "no_enabled_points" if not enabled else "samples_checked" if complete else "needs_attention",
            "sample_checks_complete": complete, "field_accepted": False, "control_enabled": False,
            "scope": "仅汇总已保存的指示灯/仪表静态样本核对；不代表设备安全、项目验收或可以取消巡查。",
            "other_tasks": {**unsupported, "audio": "声音异常、闪烁与连续视频报警需单独验证"},
            "counts": counts, "items": rows,
            "removed_point_observation_count": sum((item["roi_kind"], item["roi_id"]) not in active_keys for item in records),
        }
        current = self.cameras.get_camera(camera_id)
        if not current or current.updated_at != camera.updated_at:
            raise ValueError("汇总期间配置发生变化，请刷新后重试")
        if include_evidence:
            current_signatures = {(row["roi_kind"], row["roi_id"]): row["configuration_signature"] for row in rows}
            summary["observations"] = [{**record,
                "stale": record["configuration_signature"] != current_signatures.get((record["roi_kind"], record["roi_id"])),
                "point_removed": (record["roi_kind"], record["roi_id"]) not in active_keys,
            } for record in records]
        return summary

    def capture(self, camera_id, kind, roi_id, expected_signature):
        camera, point, signature = self._point(camera_id, kind, roi_id)
        if not expected_signature or expected_signature != signature:
            raise ValueError("配置已变化，请刷新点位核对状态后重新采样")
        live = self.cameras._processors.get(camera_id)
        frame_at = (live.get_stats() if live else {}).get("last_frame_at")
        try:
            parsed = datetime.fromisoformat(str(frame_at))
            now = datetime.now(parsed.tzinfo)
            age = (now - parsed).total_seconds()
        except (TypeError, ValueError):
            age = math.inf
        if not 0 <= age <= 15:
            raise ValueError("没有 15 秒内的实时画面，请先启动摄像机分析并检查视频连接")
        snapshot = self.cameras.capture_snapshot(camera_id)
        frame = self.cameras._decode_snapshot_frame(snapshot or "")
        if frame is None:
            raise ValueError("无法获取可核对的摄像机画面")
        # Use a separate processor with no alert callback, model load or equipment
        # commands. It cannot change the running detector or enable a disabled ROI.
        runtime = (self.cameras._build_indicator_runtime_config(point) if kind == "indicator"
                   else self.cameras._build_meter_runtime_config(point))
        runtime["enabled"] = True
        options = {
            key: value for key, value in asdict(camera.config).items()
            if key in ProcessorConfig.__dataclass_fields__
        }
        options.update(camera_id=camera_id, indicators=[runtime] if kind == "indicator" else [],
                       meters=[runtime] if kind == "meter" else [], detect_types=[])
        detector = VideoProcessor(ProcessorConfig(**options))
        results = detector._evaluate_indicator_meter(frame)
        result = next((item for item in results if str(item.get("roi_id")) == str(roi_id)), None)
        crop = detector._crop_roi(frame, runtime)
        if result is None or crop is None:
            raise ValueError("ROI 超出画面，请调整并保存后重试")
        if max(crop.shape[:2]) > 640:
            scale = 640 / max(crop.shape[:2])
            crop = cv2.resize(crop, None, fx=scale, fy=scale)
        ok, encoded = cv2.imencode(".jpg", crop)
        if not ok:
            raise ValueError("核对画面编码失败")
        # Catch configuration edits made while recognition was in flight.
        if self._point(camera_id, kind, roi_id)[2] != signature:
            raise ValueError("采样期间配置已变化，请重新采样")
        record = {
            "id": uuid.uuid4().hex, "camera_id": camera_id, "roi_kind": kind, "roi_id": roi_id,
            "configuration_signature": signature, "pipeline_version": PIPELINE_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(), "frame_at": str(frame_at),
            "point_configuration": asdict(point),
            "template_sources": self._template_sources(camera, kind, roi_id),
            "camera_context": {"name": camera.name, "room": camera.room,
                               "cabinet_name": camera.config.cabinet_name,
                               "template_category": camera.config.cabinet_template_category},
            "image": base64.b64encode(encoded).decode("ascii"),
            "image_sha256": hashlib.sha256(encoded.tobytes()).hexdigest(),
            "source_image_sha256": hashlib.sha256(base64.b64decode(snapshot)).hexdigest(),
            "result": result, "review": None,
        }
        return self.db.save_roi_point_observation(record)

    def evidence(self, camera_id, kind, roi_id, observation_id):
        self._point(camera_id, kind, roi_id)
        item = next((item for item in self.db.get_roi_point_observations(camera_id, kind, roi_id)
                     if item["id"] == observation_id), None)
        if not item:
            raise LookupError("核对样本不存在")
        return item

    def calibration_draft(self, camera_id, kind, roi_id):
        camera, point, signature = self._point(camera_id, kind, roi_id)
        records = [item for item in self.db.get_roi_point_observations(camera_id, kind, roi_id)
                   if item["configuration_signature"] == signature and item.get("review")]
        if kind == "meter":
            if point.meter_type != "analog":
                raise ValueError("当前样本角度标定仅支持指针表，数字表请核对显示窗、小数点和 OCR 配置")
            fit = suggest_meter_sample_calibration(records, scale_min=point.scale_min, scale_max=point.scale_max,
                                                  minimum_confidence=max(0.6, point.pointer_min_confidence or 0.6))
            proposal_id = "meter-samples:" + _digest([signature, sorted(fit["source_observation_ids"])])[:24]
            provenance = {**fit, "id": proposal_id, "configuration_signature": signature,
                          "calibration_kind": "meter_pointer_samples",
                          "created_at": datetime.now(timezone.utc).isoformat()}
            if self._point(camera_id, kind, roi_id)[2] != signature:
                raise ValueError("生成建议期间配置已变化，请刷新后重新生成")
            for record in records:
                if record["id"] in fit["source_observation_ids"]:
                    record["calibration_draft"] = provenance
                    self.db.save_roi_point_observation(record)
            return {**provenance, "message": "仅生成角度—读数参数建议；写入草稿并保存后，须重新采集独立画面核对。超出实测区间会显示不可判读。"}
        # Human labels are useful for parameter fitting even when the initial
        # recognizer is uncalibrated or wrong. They are not acceptance evidence.
        samples = []
        for item in records:
            try:
                image_bytes = base64.b64decode(item["image"], validate=True)
            except (TypeError, ValueError) as exc:
                raise ValueError("来源样本图片损坏，请重新采集") from exc
            if hashlib.sha256(image_bytes).hexdigest() != item["image_sha256"]:
                raise ValueError("来源样本图片哈希不一致，请重新采集")
            decoded = decode_indicator_samples([
                {"image_base64": item["image"], "cropped": True, "expected_state": item["review"]["actual_state"]}
            ])
            if not decoded:
                raise ValueError("来源样本图片无法解码，请重新采集")
            samples.append({**decoded[0], "observation_id": item["id"],
                            "capture_quality_ok": item["result"].get("quality_ok") is True})
        result = suggest_indicator_calibration(samples, active_region_shape=point.active_region_shape,
                                              active_region_ratio=point.active_region_ratio)
        if not result["ready"]:
            raise ValueError("需要颜色一致、亮度可区分的已标注亮、灭样本；请检查标签、反光和取景后重新采样")
        proposal_id = "point-samples:" + _digest(["indicator-fit-v2", signature, sorted(item["id"] for item in records)])[:24]
        proposal = {
            **result["proposal"], "calibration_version": proposal_id,
            "calibrated_at": datetime.now(timezone.utc).isoformat(),
            "calibrated_by": ", ".join(sorted({item["review"]["operator"] for item in records})),
            "calibration_proposal_id": proposal_id, "calibration_replay_report_path": "",
        }
        replay = replay_indicator_calibration(samples, self.cameras._build_indicator_runtime_config(point), proposal,
                                              processor_options=asdict(camera.config))
        if self._point(camera_id, kind, roi_id)[2] != signature:
            raise ValueError("回放期间配置已变化，请刷新后重新生成建议")
        provenance = {"id": proposal_id, "source_observation_ids": [item["id"] for item in records],
                      "configuration_signature": signature, "proposal": proposal,
                      "ready": replay["source_replay_passed"], "calibration_kind": "indicator_hsv_samples",
                      "algorithm_version": "indicator-fit-v2",
                      "created_at": datetime.now(timezone.utc).isoformat(), "replay": replay,
                      "brightness_separation": result["brightness_separation"]}
        for record in records:
            record["calibration_draft"] = provenance
            self.db.save_roi_point_observation(record)
        message = ("来源样本回放通过；写入草稿并保存后，必须重新采集独立画面核对。" if provenance["ready"]
                   else "建议未通过实际识别器的来源样本回放，不能应用；请检查亮灭标签、图像质量、取景和曝光后补充样本。")
        return {**provenance, "message": message}

    def review(self, camera_id, kind, roi_id, observation_id, payload, operator=""):
        _, point, signature = self._point(camera_id, kind, roi_id)
        if kind == "meter" and point.field_text_only:
            raise ValueError("文字辅助显示不参与数值精度核对，请为数值区域建立仪表点位")
        record = self.evidence(camera_id, kind, roi_id, observation_id)
        if record["configuration_signature"] != signature:
            raise ValueError("该样本对应的配置已失效，请按当前配置重新采样")
        if record.get("review"):
            raise ValueError("该样本已核对；请新建样本，保留原始核对记录")
        fitting_sources = self.db.get_roi_point_observations(camera_id, kind, roi_id)
        if any(item.get("calibration_draft") and item["source_image_sha256"] == record["source_image_sha256"]
               for item in fitting_sources):
            raise ValueError("该画面已用于参数拟合，请采集新的独立画面核对")
        operator = str(operator or payload.get("operator") or "").strip()
        if not operator or len(operator) > 100:
            raise ValueError("请填写核对人（不超过 100 字）")
        if payload.get("semantics_confirmed") is not True:
            raise ValueError("请确认点位含义、单位量程及报警规则与现场一致")
        result = record["result"]
        valid = (result.get("quality_ok") is True and result.get("state") not in ("unknown", "unavailable", "unstable")
                 and not result.get("meter_reference_only")
                 and result.get("meter_value_status") not in {"held_last_good", "rejected_spike", "rejected_mad_outlier"})
        review = {"operator": operator, "reviewed_at": datetime.now(timezone.utc).isoformat(),
                  "semantics_confirmed": True, "notes": str(payload.get("notes") or "")[:2000]}
        if kind == "indicator":
            actual = str(payload.get("actual_state") or "")
            if actual not in ("on", "off"):
                raise ValueError("单张画面只支持亮(on)/灭(off)核对，闪烁需连续视频")
            review.update(actual_state=actual, passed=bool(valid and result.get("state") == actual))
        else:
            actual = _finite(payload.get("actual_value"), "实际读数")
            tolerance = _finite(payload.get("tolerance"), "允许绝对误差")
            span = float(point.scale_max) - float(point.scale_min)
            if span <= 0 or not float(point.scale_min) <= actual <= float(point.scale_max):
                raise ValueError("实际读数必须处于有效量程内")
            if not 0 <= tolerance < span:
                raise ValueError("允许绝对误差必须非负且小于量程跨度")
            value = result.get("value")
            error = abs(float(value) - actual) if value is not None and math.isfinite(float(value)) else None
            review.update(actual_value=actual, tolerance=tolerance, absolute_error=error,
                          passed=bool(valid and error is not None and error <= tolerance))
        # A duplicate frozen frame cannot manufacture coverage or hide a failed check.
        duplicate = any(item["id"] != observation_id and item.get("review")
                        and item["configuration_signature"] == signature
                        and item["source_image_sha256"] == record["source_image_sha256"]
                        for item in self.db.get_roi_point_observations(camera_id, kind, roi_id))
        if duplicate:
            raise ValueError("该画面已核对，请采集新的实际工况画面")
        record["review"] = review
        self.db.save_roi_point_observation(record)
        return self.status(camera_id, kind, roi_id)
