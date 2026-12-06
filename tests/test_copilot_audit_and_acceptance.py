import json
from pathlib import Path
from types import SimpleNamespace

from backend.copilot.audit_service import list_copilot_snapshots, rollback_copilot_snapshot
from backend.copilot.execution_service import CopilotExecutionService
from backend.copilot.intent_parser import parse_copilot_message
from backend.copilot.llm_adapter import build_llm_system_contract, get_llm_adapter_status, validate_llm_roi_response
from backend.copilot.plan_builder import build_copilot_plan
from backend.models.config import SystemConfig


class FakeCameraService:
    def __init__(self, camera):
        self.camera = camera
        self.saved = 0
        self.synced = []

    def get_all_cameras(self):
        return [self.camera]

    def get_camera(self, camera_id):
        return self.camera if camera_id == self.camera.id else None

    def update_camera(self, camera):
        self.saved += 1
        return True

    def sync_runtime_config(self, camera_id):
        self.synced.append(camera_id)
        return {"synced": True, "camera_id": camera_id}


def make_camera():
    return SimpleNamespace(
        id="cam-1",
        name="配电房摄像机",
        room="配电房",
        location="",
        config=SimpleNamespace(scene_name="", cabinet_name=""),
        rois=[],
        indicators=[],
        meters=[],
        switches=[],
    )


def test_copilot_persist_writes_audit_snapshot_and_rollback_restores_state(tmp_path):
    config = SystemConfig(backup_path=str(tmp_path / "backups"))
    camera = make_camera()
    service = CopilotExecutionService(FakeCameraService(camera), system_config=config)
    message = "帮我监测配电房温度表，超过 35 度报警"
    dry_run = service.execute({"message": message, "camera_id": "cam-1", "dry_run": True})

    persisted = service.execute({
        "message": message,
        "camera_id": "cam-1",
        "dry_run": False,
        "confirm_apply": True,
        "apply_token": dry_run["apply_token"],
        "mode": "append_only",
        "enable_persist": True,
        "operator": "admin",
    })

    assert persisted["persist_result"]["persisted"] is True
    snapshot_id = persisted["rollback_snapshot"]["snapshot_id"]
    assert snapshot_id
    assert camera.meters

    snapshots = list_copilot_snapshots(config, camera_id="cam-1")
    assert snapshots["total"] == 1
    assert snapshots["items"][0]["snapshot_id"] == snapshot_id

    rolled_back = rollback_copilot_snapshot(service.camera_service, config, snapshot_id, operator="admin")
    assert rolled_back["rolled_back"] is True
    assert camera.meters == []
    assert service.camera_service.synced[-1] == "cam-1"


def test_copilot_llm_boundary_is_disabled_by_default_and_validates_schema(monkeypatch):
    monkeypatch.delenv("COPILOT_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("COPILOT_LLM_MODEL", raising=False)

    status = get_llm_adapter_status()
    assert status["enabled"] is False
    assert status["direct_persistence_allowed"] is False
    assert "write_database" in build_llm_system_contract()["forbidden_actions"]

    valid = validate_llm_roi_response({
        "schema_version": "copilot.roi.v1",
        "plan": {"payload": {"meters": [{"id": "m1", "type": "meter"}]}},
    })
    assert valid["ok"] is True

    invalid = validate_llm_roi_response({"schema_version": "bad", "plan": {"payload": {"meters": []}}})
    assert invalid["ok"] is False
    assert invalid["errors"][0]["code"] == "schema_version_mismatch"


def test_copilot_acceptance_instruction_corpus_stays_parseable():
    corpus_path = Path(__file__).parent / "fixtures" / "copilot_acceptance_instructions.jsonl"
    camera_service = FakeCameraService(make_camera())
    rows = [json.loads(line) for line in corpus_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    assert len(rows) >= 30
    for row in rows:
        intent = parse_copilot_message(row["message"], camera_id="cam-1")
        plan = build_copilot_plan(intent, camera_service)
        details = intent.get("details") or {}
        assert intent["roi_type"] == row["roi_type"], row["id"]
        assert plan["status"] == row["status"], row["id"]
        if "condition" in row:
            assert details.get("condition") == row["condition"], row["id"]
        if "threshold" in row:
            assert details.get("threshold") == row["threshold"], row["id"]
        if "state" in row:
            assert details.get("state") == row["state"], row["id"]
        if "duration_seconds" in row:
            assert details.get("duration_seconds") == row["duration_seconds"], row["id"]
