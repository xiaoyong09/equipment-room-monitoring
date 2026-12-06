import base64
import csv
from datetime import datetime, timedelta
import hashlib
import io
import json
from types import SimpleNamespace
import zipfile

import cv2
import numpy as np
import pytest

import main
from backend.models.camera import CameraIndicator, CameraMeter
from backend.services.database import DatabaseService


@pytest.fixture
def point_camera(client, monkeypatch):
    service = main.camera_service
    camera = service.create_camera(name="test cabinet", ip="127.0.0.1")
    camera.indicators = [CameraIndicator(
        id="run", name="运行灯", x=0, y=0, width=80, height=80, enabled=False,
        hsv_lower=[35, 60, 60], hsv_upper=[95, 255, 255], brightness_min=40,
        hsv_calibrated=True, quality_blur_threshold=0,
    )]
    camera.meters = [CameraMeter(id="pressure", name="压力", x=0, y=0, width=80, height=80,
                                 meter_type="analog", scale_min=0, scale_max=10)]
    service.update_camera(camera)
    state = SimpleNamespace(frame=np.full((80, 80, 3), (0, 255, 0), dtype=np.uint8),
                            frame_at=datetime.now().isoformat())
    live = SimpleNamespace(get_stats=lambda: {"last_frame_at": state.frame_at})
    service._processors[camera.id] = live

    def snapshot(_camera_id):
        _, encoded = cv2.imencode(".jpg", state.frame)
        return base64.b64encode(encoded).decode()

    monkeypatch.setattr(service, "capture_snapshot", snapshot)
    yield camera.id, state
    service._processors.pop(camera.id, None)


def _url(camera_id, kind="indicator", roi="run"):
    return f"/api/cameras/{camera_id}/point-verification/{kind}/{roi}"


def _capture(client, url):
    signature = client.get(url).json()["configuration_signature"]
    response = client.post(url + "/capture", json={"configuration_signature": signature})
    assert response.status_code == 200, response.text
    return response.json()


def _review(client, url, sample, **kwargs):
    return client.post(url + f"/review/{sample['id']}", json={
        "operator": "现场工程师", "semantics_confirmed": True, **kwargs,
    })


def test_real_frozen_recognition_and_indicator_coverage_persists(client, point_camera):
    camera_id, state = point_camera
    url = _url(camera_id)
    sample = _capture(client, url)
    assert sample["result"]["state"] == "on"
    assert sample["image"] and sample["image_sha256"]
    assert sample["review"] is None
    assert client.get(url).json()["status"] == "pending"
    reviewed = _review(client, url, sample, actual_state="on")
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "partial"
    assert "image" not in reviewed.json()["items"][0]

    state.frame[:] = (80, 80, 80)
    off = _capture(client, url)
    assert off["result"]["state"] == "off"
    assert _review(client, url, off, actual_state="off").json()["status"] == "checked"
    # The checks do not turn on a disabled monitoring point.
    assert main.camera_service.get_camera(camera_id).indicators[0].enabled is False
    restored_db = DatabaseService(main.db_service.db_path)
    assert len(restored_db.get_roi_point_observations(camera_id, "indicator", "run")) == 2
    assert client.get(url + f"/evidence/{sample['id']}").json()["image"] == sample["image"]


def test_config_edits_invalidate_evidence_and_camera_copy_cannot_inherit_it(client, point_camera):
    camera_id, _ = point_camera
    url = _url(camera_id)
    sample = _capture(client, url)
    other = main.camera_service.create_camera(name="other site", ip="127.0.0.2")
    main.camera_service.copy_roi_profile(camera_id, [other.id])
    assert client.get(_url(other.id)).json()["items"] == []
    assert client.get(_url(other.id) + f"/evidence/{sample['id']}").status_code == 404
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].on_meaning = "现场含义变更"
    main.db_service.save_camera(camera)
    status = client.get(url).json()
    assert status["status"] == "stale"
    assert status["items"][0]["stale"] is True
    assert _review(client, url, sample, actual_state="on").status_code == 400
    assert client.post(url + "/capture", json={"configuration_signature": sample["configuration_signature"]}).status_code == 400


def test_duplicate_frame_and_rewriting_a_review_are_rejected(client, point_camera):
    camera_id, _ = point_camera
    url = _url(camera_id)
    first = _capture(client, url)
    assert _review(client, url, first, actual_state="on").status_code == 200
    assert _review(client, url, first, actual_state="off").status_code == 400
    repeated = _capture(client, url)
    assert _review(client, url, repeated, actual_state="off").status_code == 400


def test_stale_video_and_missing_human_confirmation_are_rejected(client, point_camera):
    camera_id, state = point_camera
    url = _url(camera_id)
    sample = _capture(client, url)
    for payload in ({"actual_state": "on"}, {"actual_state": "on", "operator": "tester"},
                    {"actual_state": "blink", "operator": "tester", "semantics_confirmed": True}):
        assert client.post(url + f"/review/{sample['id']}", json=payload).status_code == 400
    state.frame_at = (datetime.now() - timedelta(minutes=1)).isoformat()
    signature = client.get(url).json()["configuration_signature"]
    assert client.post(url + "/capture", json={"configuration_signature": signature}).status_code == 400


def test_unreadable_result_cannot_pass(client, point_camera):
    camera_id, _ = point_camera
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].min_roi_width_px = 100
    main.db_service.save_camera(camera)
    url = _url(camera_id)
    sample = _capture(client, url)
    assert sample["result"]["state"] == "unavailable"
    response = _review(client, url, sample, actual_state="on")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "failed"


def test_meter_error_coverage_and_failed_samples(client, point_camera, monkeypatch):
    camera_id, state = point_camera
    url = _url(camera_id, "meter", "pressure")
    recognized = {"value": 2.0}
    # Isolate the evidence lifecycle from OCR accuracy; the indicator test above
    # runs the actual recognizer. No synthetic value is a field accuracy claim.
    monkeypatch.setattr("backend.services.roi_point_verification.VideoProcessor._evaluate_indicator_meter",
                        lambda self, frame: [{"roi_id": "pressure", "roi_type": "meter", "state": "normal",
                                               "quality_ok": True, "value": recognized["value"]}])
    first = _capture(client, url)
    for invalid in ({"actual_value": None, "tolerance": 0.1}, {"actual_value": 2, "tolerance": None},
                    {"actual_value": 2, "tolerance": 10}, {"actual_value": 11, "tolerance": 0.1}):
        assert _review(client, url, first, **invalid).status_code == 400
    assert _review(client, url, first, actual_value=2.05, tolerance=0.1).json()["status"] == "partial"
    for value in (4.0, 6.0):
        recognized["value"] = value
        state.frame[:] = (int(value * 10), 100, 150)
        sample = _capture(client, url)
        response = _review(client, url, sample, actual_value=value, tolerance=0.1)
        assert response.status_code == 200, response.text
    assert response.json()["status"] == "checked"
    state.frame[:] = (100, 80, 80)
    sample = _capture(client, url)
    response = _review(client, url, sample, actual_value=7.0, tolerance=0.1)
    assert response.json()["status"] == "failed"
    assert response.json()["items"][0]["review"]["absolute_error"] == 1.0


def test_indicator_parameter_fit_is_a_draft_and_requires_new_verification(client, point_camera, monkeypatch):
    camera_id, state = point_camera
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].hsv_calibrated = False
    main.db_service.save_camera(camera)
    url = _url(camera_id)
    assert client.post(url + "/calibration-draft").status_code == 400
    on = _capture(client, url)
    assert on["result"]["state"] == "unknown"
    assert _review(client, url, on, actual_state="on").json()["status"] == "failed"
    state.frame[:] = (80, 80, 80)
    off = _capture(client, url)
    assert _review(client, url, off, actual_state="off").status_code == 200
    response = client.post(url + "/calibration-draft")
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert proposal["ready"] is True
    assert proposal["replay"]["source_replay_passed"] is True
    assert proposal["replay"]["after_passed"] == 2
    assert set(proposal["source_observation_ids"]) == {on["id"], off["id"]}
    assert proposal["proposal"]["hsv_calibrated"] is True
    assert proposal["proposal"]["brightness_on_threshold"] > proposal["proposal"]["brightness_off_threshold"]
    # Proposing does not mutate the live configuration.
    assert main.db_service.get_camera(camera_id).indicators[0].hsv_calibrated is False
    assert client.get(url + f"/evidence/{on['id']}").json()["calibration_draft"]["id"] == proposal["id"]
    camera = main.db_service.get_camera(camera_id)
    payload = camera.to_dict()["indicators"]
    payload[0].update(proposal["proposal"])
    monkeypatch.setattr(main.camera_service, "sync_runtime_config", lambda camera_id: {"applied": False})
    saved = client.post(f"/api/cameras/{camera_id}/indicators", json=payload)
    assert saved.status_code == 200, saved.text
    stored = main.db_service.get_camera(camera_id).indicators[0]
    assert stored.hsv_calibrated is True
    assert stored.calibration_proposal_id == proposal["id"]
    assert stored.quality_blur_threshold == 0
    assert client.get(url).json()["status"] == "stale"
    # The training samples cannot be counted as new independent verification.
    assert _review(client, url, on, actual_state="on").status_code == 400
    # Re-capturing an identical fitting image under the new parameters also
    # cannot masquerade as independent verification.
    repeated_training_frame = _capture(client, url)
    assert _review(client, url, repeated_training_frame, actual_state="off").status_code == 400


def test_authenticated_reviewer_identity_cannot_be_spoofed(client, point_camera, test_config):
    from backend.core.security import SESSION_COOKIE_NAME, create_session_token

    camera_id, _ = point_camera
    url = _url(camera_id)
    sample = _capture(client, url)
    test_config.auth_enabled = True
    client.cookies.set(SESSION_COOKIE_NAME, create_session_token(test_config.auth_username, test_config.session_secret, 30))
    reviewed = _review(client, url, sample, actual_state="on", operator="spoofed name")
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["items"][0]["review"]["operator"] == test_config.auth_username


def test_summary_excludes_disabled_points_and_never_accepts_an_empty_cabinet(client, point_camera):
    camera_id, _ = point_camera
    url = f"/api/cameras/{camera_id}/point-verification-summary"
    summary = client.get(url).json()
    assert summary["counts"]["total"] == 2
    assert summary["counts"]["enabled"] == 1
    assert summary["counts"]["disabled"] == 1
    assert summary["counts"]["outstanding"] == 1
    assert summary["sample_checks_complete"] is False
    assert summary["field_accepted"] is False
    assert summary["control_enabled"] is False
    camera = main.db_service.get_camera(camera_id)
    camera.meters[0].enabled = False
    main.db_service.save_camera(camera)
    empty = client.get(url).json()
    assert empty["status"] == "no_enabled_points"
    assert empty["sample_checks_complete"] is False
    assert empty["counts"]["outstanding"] == 0
    assert client.get("/api/cameras/missing/point-verification-summary").status_code == 404


def test_summary_progress_updates_and_config_change_moves_it_back_to_stale(client, point_camera):
    camera_id, state = point_camera
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].enabled = True
    camera.meters[0].enabled = False
    main.db_service.save_camera(camera)
    point_url = _url(camera_id)
    url = f"/api/cameras/{camera_id}/point-verification-summary"
    on = _capture(client, point_url)
    _review(client, point_url, on, actual_state="on")
    assert client.get(url).json()["counts"]["partial"] == 1
    state.frame[:] = (80, 80, 80)
    off = _capture(client, point_url)
    _review(client, point_url, off, actual_state="off")
    summary = client.get(url).json()
    assert summary["status"] == "samples_checked"
    assert summary["sample_checks_complete"] is True
    assert summary["counts"]["checked"] == 1
    assert summary["field_accepted"] is False
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].brightness_min += 10
    main.db_service.save_camera(camera)
    changed = client.get(url).json()
    assert changed["counts"]["stale"] == 1
    assert changed["items"][0]["stale_count"] == 2
    assert changed["sample_checks_complete"] is False


def test_template_binding_roundtrip_and_observation_preserves_original_source(client, point_camera, monkeypatch):
    camera_id, _ = point_camera
    monkeypatch.setattr(main.camera_service, "sync_runtime_config", lambda camera_id: {"applied": False})
    bindings = [{"template_id": "pump-a", "template_name": "双泵柜",
                 "cabinet_identity": {"manufacturer": "厂家甲", "model": "XL-21", "layout_version": "A", "template_version": "1.2"},
                 "point_refs": [{"roi_kind": "indicator", "roi_id": "run"}],
                 "applied_at": "2026-12-04T10:00:00+08:00", "password": "must-not-survive"}]
    response = client.put(f"/api/cameras/{camera_id}", json={"config": {"cabinet_template_bindings": bindings}})
    assert response.status_code == 200, response.text
    fetched = client.get(f"/api/cameras/{camera_id}").json()["config"]["cabinet_template_bindings"]
    assert fetched[0]["cabinet_identity"]["model"] == "XL-21"
    assert "password" not in fetched[0]
    sample = _capture(client, _url(camera_id))
    assert sample["template_sources"][0]["cabinet_identity"]["template_version"] == "1.2"
    summary = client.get(f"/api/cameras/{camera_id}/point-verification-summary").json()
    assert summary["items"][0]["template_sources"] == fetched
    assert summary["items"][1]["template_sources"] == []
    bindings[0]["cabinet_identity"]["template_version"] = "1.3"
    client.put(f"/api/cameras/{camera_id}", json={"config": {"cabinet_template_bindings": bindings}})
    original = client.get(_url(camera_id) + f"/evidence/{sample['id']}").json()
    assert original["template_sources"][0]["cabinet_identity"]["template_version"] == "1.2"
    exported = client.get(f"/api/cameras/{camera_id}/point-verification-report")
    assert exported.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        assert "v1.3" in archive.read("report.md").decode()
        assert "双泵柜" in archive.read("report.md").decode()
        report = json.loads(archive.read("report.json"))
        assert report["observations"][0]["template_sources"][0]["cabinet_identity"]["template_version"] == "1.2"


def test_report_is_self_contained_hashed_and_keeps_removed_point_evidence(client, point_camera):
    camera_id, state = point_camera
    state.frame[:] = (80, 80, 80)
    point_url = _url(camera_id)
    sample = _capture(client, point_url)
    reviewed = _review(client, point_url, sample, actual_state="on", notes="<script>alert(1)</script> | 备注")
    assert reviewed.json()["status"] == "failed"
    camera = main.db_service.get_camera(camera_id)
    camera.password = "private-camera-password"
    camera.rtsp_url = "rtsp://user:private-rtsp-password@127.0.0.1/live"
    camera.indicators = []
    camera.meters[0].name = "=SUM(1,2)"
    main.db_service.save_camera(camera)
    before = main.db_service.get_camera(camera_id).to_dict()
    response = client.get(f"/api/cameras/{camera_id}/point-verification-report")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        paths = archive.namelist()
        assert set(paths) == {"report.json", "report.md", "summary.csv", "manifest.json", "images/sample-000001.jpg"}
        report = json.loads(archive.read("report.json"))
        assert report["field_accepted"] is False
        assert report["removed_point_observation_count"] == 1
        record = report["observations"][0]
        assert record["stale"] and record["point_removed"]
        assert record["review"]["passed"] is False
        assert "image" not in record
        assert hashlib.sha256(archive.read(record["image_path"])).hexdigest() == sample["image_sha256"]
        manifest = json.loads(archive.read("manifest.json"))
        for item in manifest["files"]:
            content = archive.read(item["path"])
            assert item["size"] == len(content)
            assert item["sha256"] == hashlib.sha256(content).hexdigest()
        text = archive.read("report.md").decode()
        assert "识别：0" in text and "运行灯" in text
        assert "<script>" not in text and "&lt;script&gt;" in text
        rows = list(csv.reader(io.StringIO(archive.read("summary.csv").decode("utf-8-sig"))))
        assert rows[1][2] == "'=SUM(1,2)"
        exported = b"".join(archive.read(path) for path in paths if not path.endswith(".jpg"))
        assert b"private-camera-password" not in exported and b"private-rtsp-password" not in exported
    assert main.db_service.get_camera(camera_id).to_dict() == before


def test_report_handles_no_evidence_and_rejects_corrupt_images(client, point_camera):
    camera_id, _ = point_camera
    url = f"/api/cameras/{camera_id}/point-verification-report"
    response = client.get(url)
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert json.loads(archive.read("report.json"))["observations"] == []
    sample = _capture(client, _url(camera_id))
    sample["image"] = base64.b64encode(b"corrupt").decode()
    main.db_service.save_roi_point_observation(sample)
    corrupt = client.get(url)
    assert corrupt.status_code == 400
    assert "哈希" in corrupt.json()["detail"]


def test_summary_and_export_obey_login_protection(client, point_camera, test_config):
    camera_id, _ = point_camera
    test_config.auth_enabled = True
    for suffix in ("point-verification-summary", "point-verification-report"):
        assert client.get(f"/api/cameras/{camera_id}/{suffix}").status_code == 401


def test_new_empty_provenance_field_keeps_previous_signature_contract(client, point_camera):
    from dataclasses import asdict
    from backend.services.roi_point_verification import PIPELINE_VERSION

    camera_id, _ = point_camera
    camera = main.db_service.get_camera(camera_id)
    legacy_config = asdict(camera.config)
    legacy_config.pop("cabinet_template_bindings")
    legacy_payload = {"pipeline": PIPELINE_VERSION, "camera_id": camera.id,
                      "created_at": camera.created_at.isoformat(), "revision": camera.updated_at.isoformat(),
                      "source": [camera.ip, camera.rtsp_url, camera.rtsp_main, camera.rtsp_sub],
                      "config": legacy_config, "roi_kind": "indicator", "roi": asdict(camera.indicators[0])}
    expected = hashlib.sha256(json.dumps(legacy_payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    assert client.get(_url(camera_id)).json()["configuration_signature"] == expected


def test_full_roi_copy_clears_target_layout_provenance(client, point_camera):
    camera_id, _ = point_camera
    other = main.camera_service.create_camera(name="other site", ip="127.0.0.2")
    other.config.cabinet_template_bindings = [{"template_id": "previous", "template_name": "old cabinet",
                                             "cabinet_identity": {"template_version": "1.0"},
                                             "point_refs": [{"roi_kind": "indicator", "roi_id": "run"}]}]
    main.db_service.save_camera(other)
    assert main.camera_service.copy_roi_profile(camera_id, [other.id]) == 1
    assert main.db_service.get_camera(other.id).config.cabinet_template_bindings == []


def _pointer_frame(angle):
    frame = np.full((220, 220, 3), 255, dtype=np.uint8)
    cv2.circle(frame, (110, 110), 85, (40, 40, 40), 3)
    radians = np.deg2rad(angle)
    end = (int(110 + np.cos(radians) * 73), int(110 - np.sin(radians) * 73))
    cv2.line(frame, (110, 110), end, (0, 0, 255), 4)
    return frame


def test_real_pointer_samples_fit_save_and_independent_verification(client, point_camera, monkeypatch):
    camera_id, state = point_camera
    camera = main.db_service.get_camera(camera_id)
    camera.meters = [CameraMeter(id="pressure", name="压力表", x=0, y=0, width=220, height=220,
                                 meter_type="analog", unit="MPa", scale_min=0, scale_max=10,
                                 angle_min=0, angle_max=180, center_x=110, center_y=110, dial_radius=85,
                                 pointer_backend="line_pointer", pointer_min_confidence=0.6)]
    main.db_service.save_camera(camera)
    url = _url(camera_id, "meter", "pressure")
    ids = []
    for angle, actual in [(40, 2), (100, 4.5), (160, 8)]:
        state.frame = _pointer_frame(angle)
        sample = _capture(client, url)
        ids.append(sample["id"])
        assert sample["result"]["pointer_confidence"] >= 0.6
        assert _review(client, url, sample, actual_value=actual, tolerance=0.05).status_code == 200
    proposed = client.post(url + "/calibration-draft")
    assert proposed.status_code == 200, proposed.text
    fit = proposed.json()
    assert set(fit["source_observation_ids"]) == set(ids)
    assert fit["scale_coverage_ratio"] == 0.6
    assert main.db_service.get_camera(camera_id).meters[0].angle_calibration_points == []
    payload = main.db_service.get_camera(camera_id).to_dict()["meters"]
    payload[0].update(fit["proposal"])
    monkeypatch.setattr(main.camera_service, "sync_runtime_config", lambda camera_id: {"applied": False})
    saved = client.post(f"/api/cameras/{camera_id}/meters", json=payload)
    assert saved.status_code == 200, saved.text
    restored = client.get(f"/api/cameras/{camera_id}").json()["meters"][0]
    assert restored["angle_calibration_outside_policy"] == "unavailable"
    assert restored["angle_calibration_points"] == fit["proposal"]["angle_calibration_points"]
    assert restored["angle_calibration_origin"] == fit["proposal"]["angle_calibration_origin"]
    assert client.get(url).json()["status"] == "stale"
    state.frame = _pointer_frame(130)
    independent = _capture(client, url)
    assert independent["result"]["value"] == pytest.approx(6.25, abs=0.15)
    reviewed = _review(client, url, independent, actual_value=6.25, tolerance=0.15)
    assert reviewed.status_code == 200
    assert reviewed.json()["passed_count"] == 1
    assert reviewed.json()["status"] == "partial"
    state.frame = _pointer_frame(10)
    outside = _capture(client, url)
    assert outside["result"]["state"] == "unavailable"
    assert outside["result"]["value"] is None
    assert outside["result"]["pointer_rejected_reason"] == "outside_calibration_range"
    assert outside["result"]["pointer_angle"] is not None
    assert _review(client, url, outside, actual_value=1, tolerance=0.15).json()["status"] == "failed"
    evidence = client.get(url + f"/evidence/{ids[0]}").json()
    assert evidence["calibration_draft"]["id"] == fit["id"]
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/cameras/{camera_id}/point-verification-report").content)) as archive:
        report = json.loads(archive.read("report.json"))
        assert any(item.get("calibration_draft", {}).get("calibration_kind") == "meter_pointer_samples"
                   for item in report["observations"])
    preview = client.post(f"/api/cameras/{camera_id}/roi-preview", json={"meters": payload})
    assert preview.status_code == 200, preview.text
    assert preview.json()["meters"][0]["angle_calibration_outside_policy"] == "unavailable"


def test_meter_sample_fit_rejects_digital_or_missing_needle_evidence(client, point_camera):
    camera_id, _ = point_camera
    url = _url(camera_id, "meter", "pressure")
    assert client.post(url + "/calibration-draft").status_code == 400
    camera = main.db_service.get_camera(camera_id)
    camera.meters[0].meter_type = "digital"
    main.db_service.save_camera(camera)
    response = client.post(url + "/calibration-draft")
    assert response.status_code == 400 and "数字表" in response.json()["detail"]


def test_invalid_bounded_meter_config_rejected_without_overwriting_camera(client, point_camera):
    camera_id, _ = point_camera
    before = main.db_service.get_camera(camera_id).to_dict()["meters"]
    invalid = [{**before[0], "angle_calibration_outside_policy": "unavailable", "angle_calibration_points": []}]
    response = client.post(f"/api/cameras/{camera_id}/meters", json=invalid)
    assert response.status_code == 400
    assert main.db_service.get_camera(camera_id).to_dict()["meters"] == before


def test_default_meter_sample_fields_preserve_previous_configuration_signature(client, point_camera):
    from dataclasses import asdict
    from backend.services.roi_point_verification import PIPELINE_VERSION

    camera_id, _ = point_camera
    camera = main.db_service.get_camera(camera_id)
    config = asdict(camera.config)
    config.pop("cabinet_template_bindings")
    point = asdict(camera.meters[0])
    point.pop("angle_calibration_origin")
    point.pop("angle_calibration_outside_policy")
    payload = {"pipeline": PIPELINE_VERSION, "camera_id": camera.id,
               "created_at": camera.created_at.isoformat(), "revision": camera.updated_at.isoformat(),
               "source": [camera.ip, camera.rtsp_url, camera.rtsp_main, camera.rtsp_sub],
               "config": config, "roi_kind": "meter", "roi": point}
    previous_signature = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    assert client.get(_url(camera_id, "meter", "pressure")).json()["configuration_signature"] == previous_signature


def _label_indicator_pair(client, camera_id, state, on_value):
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].hsv_calibrated = False
    main.db_service.save_camera(camera)
    url = _url(camera_id)
    state.frame = np.full((80, 80, 3), (0, on_value, 0), dtype=np.uint8)
    on = _capture(client, url)
    assert _review(client, url, on, actual_state="on").status_code == 200
    state.frame[:] = (80, 80, 80)
    off = _capture(client, url)
    assert _review(client, url, off, actual_state="off").status_code == 200
    return url, on, off


def test_source_replay_failure_is_persisted_without_changing_live_configuration(client, point_camera):
    camera_id, state = point_camera
    url, on, _ = _label_indicator_pair(client, camera_id, state, 200)
    before = main.db_service.get_camera(camera_id).to_dict()
    live = main.camera_service._processors[camera_id]
    live._indicator_hysteresis_states = {"run": "off"}
    result = client.post(url + "/calibration-draft")
    assert result.status_code == 200, result.text
    rejected = result.json()
    assert rejected["ready"] is False
    assert rejected["replay"]["source_replay_passed"] is False
    assert rejected["replay"]["after_passed"] < rejected["replay"]["sample_total"]
    assert "不能应用" in rejected["message"]
    assert main.db_service.get_camera(camera_id).to_dict() == before
    assert live._indicator_hysteresis_states == {"run": "off"}
    stored = client.get(url + f"/evidence/{on['id']}").json()
    assert stored["calibration_draft"]["ready"] is False
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/cameras/{camera_id}/point-verification-report").content)) as archive:
        text = archive.read("report.md").decode()
        assert "来源样本参数回放：未通过" in text
        assert "不是独立盲测" in text


def test_exposure_warning_does_not_claim_source_replay_is_field_acceptance(client, point_camera):
    camera_id, state = point_camera
    url, _, _ = _label_indicator_pair(client, camera_id, state, 230)
    response = client.post(url + "/calibration-draft")
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert proposal["ready"] is True
    assert proposal["replay"]["source_replay_passed"] is True
    assert proposal["replay"]["robustness_passed"] is False
    assert proposal["replay"]["robustness_failures"] > 0
    assert proposal["replay"]["warnings"]


def test_corrupt_fitting_source_image_is_rejected(client, point_camera):
    camera_id, state = point_camera
    url, on, _ = _label_indicator_pair(client, camera_id, state, 255)
    source = client.get(url + f"/evidence/{on['id']}").json()
    source["image"] = base64.b64encode(b"tampered image").decode()
    main.db_service.save_roi_point_observation(source)
    response = client.post(url + "/calibration-draft")
    assert response.status_code == 400
    assert "哈希" in response.json()["detail"]


def test_wrapped_red_proposal_roundtrips_and_rejects_an_independent_green_lamp(client, point_camera, monkeypatch):
    camera_id, state = point_camera
    camera = main.db_service.get_camera(camera_id)
    camera.indicators[0].hsv_calibrated = False
    main.db_service.save_camera(camera)
    url = _url(camera_id)
    for hue in (1, 179):
        state.frame = cv2.cvtColor(np.full((80, 80, 3), (hue, 240, 255), dtype=np.uint8), cv2.COLOR_HSV2BGR)
        sample = _capture(client, url)
        assert _review(client, url, sample, actual_state="on").status_code == 200
    state.frame[:] = (80, 80, 80)
    sample = _capture(client, url)
    _review(client, url, sample, actual_state="off")
    fitted = client.post(url + "/calibration-draft")
    assert fitted.status_code == 200, fitted.text
    proposal = fitted.json()
    assert proposal["ready"] is True
    assert proposal["proposal"]["hsv_lower"][0] > proposal["proposal"]["hsv_upper"][0]
    payload = main.db_service.get_camera(camera_id).to_dict()["indicators"]
    payload[0].update(proposal["proposal"])
    monkeypatch.setattr(main.camera_service, "sync_runtime_config", lambda camera_id: {"applied": False})
    assert client.post(f"/api/cameras/{camera_id}/indicators", json=payload).status_code == 200
    for hue, expected in ((178, "on"), (60, "off")):
        state.frame = cv2.cvtColor(np.full((80, 80, 3), (hue, 240, 245), dtype=np.uint8), cv2.COLOR_HSV2BGR)
        independent = _capture(client, url)
        assert independent["result"]["state"] == expected


def test_indicator_replay_preserves_original_capture_quality_failure(client, point_camera):
    camera_id, state = point_camera
    url, on, _ = _label_indicator_pair(client, camera_id, state, 255)
    source = client.get(url + f"/evidence/{on['id']}").json()
    source["result"]["quality_ok"] = False
    main.db_service.save_roi_point_observation(source)
    response = client.post(url + "/calibration-draft")
    assert response.status_code == 200
    proposal = response.json()
    assert proposal["ready"] is False
    assert any(row["capture_quality_ok"] is False for row in proposal["replay"]["rows"])


def test_summary_tracks_unreadable_rule_gap_without_changing_sample_acceptance(client, point_camera, monkeypatch):
    camera_id, _ = point_camera
    url = f"/api/cameras/{camera_id}/point-verification-summary"
    summary = client.get(url).json()
    assert summary["counts"]["unreadable_rule_missing"] == 1  # Disabled lamp is not counted.
    assert summary["items"][1]["unreadable_rule_configured"] is False
    payload = main.db_service.get_camera(camera_id).to_dict()["meters"]
    payload[0]["alarm_rules"] = [{"id": "pressure-unreadable", "enabled": True, "condition": "unavailable",
                                   "severity": "warning", "confirmation_frames": 2, "duration_seconds": 30}]
    monkeypatch.setattr(main.camera_service, "sync_runtime_config", lambda camera_id: {"applied": False})
    assert client.post(f"/api/cameras/{camera_id}/meters", json=payload).status_code == 200
    configured = client.get(url).json()
    assert configured["counts"]["unreadable_rule_missing"] == 0
    assert configured["items"][1]["unreadable_rule_configured"] is True
    assert configured["sample_checks_complete"] is False
    assert configured["field_accepted"] is False
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/cameras/{camera_id}/point-verification-report").content)) as archive:
        assert "不可读提示已配置" in archive.read("summary.csv").decode("utf-8-sig")
