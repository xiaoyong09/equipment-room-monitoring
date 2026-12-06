from types import SimpleNamespace

from backend.copilot.workflow_service import (
    create_copilot_workflow,
    list_copilot_workflows,
    load_copilot_workflow,
    record_copilot_workflow_action,
)
from backend.copilot.water_leak_acceptance_report import build_copilot_water_leak_acceptance_report
from backend.models.config import SystemConfig


class FakeCameraService:
    def __init__(self, camera):
        self.cameras = camera if isinstance(camera, list) else [camera]

    def get_all_cameras(self):
        return list(self.cameras)

    def get_camera(self, camera_id):
        for camera in self.cameras:
            if camera_id == camera.id:
                return camera
        return None


def make_camera():
    return SimpleNamespace(
        id="cam-water",
        name="水泵房摄像机",
        room="水泵房",
        location="",
        config=SimpleNamespace(scene_name="", cabinet_name=""),
        rois=[],
        indicators=[],
        meters=[],
        switches=[],
    )


def make_scene_camera(camera_id, name, room, scene_name):
    return SimpleNamespace(
        id=camera_id,
        name=name,
        room=room,
        location="",
        config=SimpleNamespace(scene_name=scene_name, cabinet_name=""),
        rois=[],
        indicators=[],
        meters=[],
        switches=[],
    )


def test_create_water_leak_workflow_uses_baseline_diff_and_skips_training(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    service = FakeCameraService(make_camera())

    workflow = create_copilot_workflow(
        config,
        service,
        message="帮我生成水泵房漏水识别算法",
        camera_id="cam-water",
        operator="admin",
    )

    assert workflow["version"] == "copilot.workflow.v1"
    assert workflow["status"] == "ready"
    assert workflow["intent"]["roi_type"] == "water_leak"
    assert workflow["algorithm_plan"]["algorithm_type"] == "fixed_roi_baseline_diff"
    assert workflow["algorithm_plan"]["requires_model_training"] is False
    assert workflow["dataset_plan"]["baseline_required"] is True
    assert any(stage["key"] == "train_model" and stage["status"] == "skipped" for stage in workflow["stages"])
    assert workflow["next_actions"][0]["key"] == "import_roi_draft"

    listed = list_copilot_workflows(config, camera_id="cam-water")
    assert listed["total"] == 1
    loaded = load_copilot_workflow(config, workflow["workflow_id"])
    assert loaded["workflow_id"] == workflow["workflow_id"]
    assert loaded["next_actions"][0]["status"] == "pending"


def test_record_workflow_action_updates_status_stage_and_index(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    service = FakeCameraService(make_camera())
    workflow = create_copilot_workflow(
        config,
        service,
        message="\u5e2e\u6211\u751f\u6210\u6c34\u6cf5\u623f\u6f0f\u6c34\u8bc6\u522b\u7b97\u6cd5",
        camera_id="cam-water",
    )

    updated = record_copilot_workflow_action(
        config,
        workflow["workflow_id"],
        "import_roi_draft",
        operator="admin",
        result={"draft_count": 1},
    )

    assert updated["status"] == "in_progress"
    assert updated["next_actions"][0]["status"] == "done"
    assert updated["action_state"]["import_roi_draft"]["result"]["draft_count"] == 1
    assert any(stage["key"] == "deploy_model" and stage["status"] == "in_progress" for stage in updated["stages"])

    listed = list_copilot_workflows(config, camera_id="cam-water")
    assert listed["items"][0]["last_action_key"] == "import_roi_draft"
    assert listed["items"][0]["last_action_status"] == "done"
    assert list_copilot_workflows(config, status="in_progress")["total"] == 1
    assert list_copilot_workflows(config, roi_type="water_leak")["total"] == 1
    assert list_copilot_workflows(config, status="accepted")["total"] == 0

    accepted = record_copilot_workflow_action(
        config,
        workflow["workflow_id"],
        "write_acceptance_report",
        operator="admin",
        result={"report_id": "wla-001"},
    )
    assert accepted["status"] == "accepted"
    accepted_list = list_copilot_workflows(config, status="accepted")
    assert accepted_list["total"] == 1
    assert accepted_list["items"][0]["report_id"] == "wla-001"
    assert load_copilot_workflow(config, workflow["workflow_id"])["report_id"] == "wla-001"


def test_create_workflow_auto_matches_camera_by_scene_when_camera_id_missing(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    service = FakeCameraService(make_scene_camera("cam-pump", "水泵房摄像机", "水泵房", "水泵房"))

    workflow = create_copilot_workflow(
        config,
        service,
        message="帮我生成水泵房漏水识别算法",
        camera_id="",
    )

    assert workflow["camera_id"] == "cam-pump"
    assert workflow["intent"]["camera_id"] == "cam-pump"
    assert workflow["target_camera"]["id"] == "cam-pump"
    assert workflow["target_camera"]["name"] == "水泵房摄像机"
    assert workflow["status"] == "ready"

    listed = list_copilot_workflows(config, camera_id="cam-pump")
    assert listed["items"][0]["target_camera_name"] == "水泵房摄像机"


def test_create_workflow_exposes_ambiguous_camera_match_candidates(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    service = FakeCameraService([
        make_scene_camera("cam-pump-a", "水泵房南侧摄像机", "水泵房", "水泵房"),
        make_scene_camera("cam-pump-b", "水泵房北侧摄像机", "设备间", "水泵房"),
        make_scene_camera("cam-other", "冷却塔摄像机", "冷却塔", "冷却塔"),
    ])

    workflow = create_copilot_workflow(
        config,
        service,
        message="帮我生成水泵房漏水识别算法",
        camera_id="",
    )

    camera_match = workflow["camera_match"]
    assert camera_match["selected_by"] == "scene"
    assert camera_match["candidate_count"] == 2
    assert camera_match["ambiguous"] is True
    assert camera_match["selected_camera"]["id"] == "cam-pump-a"
    assert len(camera_match["candidates"]) == 2
    assert "候选摄像机" in camera_match["selection_reason"]
    assert any("场景" in warning for warning in workflow["copilot_plan"]["warnings"])


def test_build_copilot_water_leak_acceptance_report_keeps_manual_checks_pending(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    service = FakeCameraService(make_camera())
    workflow = create_copilot_workflow(
        config,
        service,
        message="\u5e2e\u6211\u751f\u6210\u6c34\u6cf5\u623f\u6f0f\u6c34\u8bc6\u522b\u7b97\u6cd5",
        camera_id="cam-water",
    )
    report = build_copilot_water_leak_acceptance_report(
        commissioning_summary={
            "requested": 1,
            "processed": 1,
            "failed": 0,
            "items": [
                {
                    "camera_id": "cam-water",
                    "camera_name": "pump camera",
                    "room": "pump room",
                    "location": "",
                    "status": "success",
                    "rois": [
                        {
                            "roi_id": "roi-1",
                            "roi_name": "floor",
                            "enabled": True,
                            "baseline_status": "captured",
                            "baseline_captured_at": "2026-07-12T01:00:00Z",
                        }
                    ],
                }
            ],
        },
        workflow=workflow,
        operator="admin",
    )

    assert report["report_type"] == "water_leak_acceptance"
    assert report["summary"]["captured_roi_count"] == 1
    assert report["checklist"][0]["status"] == "pass"
    assert any(item["id"] == "wet_alarm" and item["status"] == "pending" for item in report["checklist"])
    assert report["overall_status"] == "manual_pending"


def test_unknown_workflow_requires_input(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    service = FakeCameraService(make_camera())

    workflow = create_copilot_workflow(
        config,
        service,
        message="帮我优化水泵房体验",
        camera_id="cam-water",
    )

    assert workflow["status"] == "needs_input"
    assert workflow["stages"][0]["status"] == "needs_input"
    assert workflow["next_actions"][0]["key"] == "complete_inputs"
