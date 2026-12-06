"""File-backed Copilot workflow planning for end-to-end AI tasks."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .diff_builder import build_diff_preview
from .intent_parser import parse_copilot_message
from .llm_adapter import choose_parser_mode
from .plan_builder import build_copilot_plan


WORKFLOW_VERSION = "copilot.workflow.v1"

ACTION_STATUS_VALUES = {
    "pending",
    "in_progress",
    "done",
    "failed",
    "skipped",
    "manual_pending",
}

ACTION_STAGE_STATUS = {
    "import_roi_draft": ("deploy_model", "in_progress"),
    "calibrate_roi_box": ("deploy_model", "in_progress"),
    "run_roi_preview": ("deploy_model", "in_progress"),
    "capture_dry_baseline": ("generate_dataset", "done"),
    "save_roi_config": ("deploy_model", "done"),
    "write_acceptance_report": ("acceptance", "done"),
    "complete_inputs": ("understand_requirement", "done"),
}


def _now_text() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _workflow_root(system_config: Any) -> Path:
    backup_path = _text(getattr(system_config, "backup_path", "")) or "./backups"
    root = Path(backup_path).resolve() / "copilot-workflows"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _workflow_path(root: Path, workflow_id: str) -> Path:
    return root / f"{workflow_id}.json"


def _index_path(root: Path) -> Path:
    return root / "index.json"


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_index(root: Path) -> List[Dict[str, Any]]:
    path = _index_path(root)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return [dict(item) for item in payload.get("items", []) if isinstance(item, dict)]


def _save_index(root: Path, items: List[Dict[str, Any]]) -> None:
    _write_json(_index_path(root), {"version": WORKFLOW_VERSION, "items": items[-200:]})


def _workflow_summary_item(workflow: Dict[str, Any]) -> Dict[str, Any]:
    intent = workflow.get("intent") if isinstance(workflow.get("intent"), dict) else {}
    algorithm_plan = workflow.get("algorithm_plan") if isinstance(workflow.get("algorithm_plan"), dict) else {}
    camera_match = workflow.get("camera_match") if isinstance(workflow.get("camera_match"), dict) else {}
    last_action = workflow.get("last_action") if isinstance(workflow.get("last_action"), dict) else {}
    target_camera = workflow.get("target_camera") if isinstance(workflow.get("target_camera"), dict) else {}
    report_id = ""
    if _text(last_action.get("key")) == "write_acceptance_report":
        result = last_action.get("result") if isinstance(last_action.get("result"), dict) else {}
        report_id = _text(result.get("report_id"))
    return {
        "workflow_id": _text(workflow.get("workflow_id")),
        "created_at": _text(workflow.get("created_at")),
        "updated_at": _text(workflow.get("updated_at")),
        "status": _text(workflow.get("status")),
        "camera_id": _text(workflow.get("camera_id")),
        "message": _text(workflow.get("message")),
        "roi_type": _text(intent.get("roi_type")),
        "algorithm_type": _text(algorithm_plan.get("algorithm_type")),
        "operator": _text(workflow.get("operator")),
        "target_camera_id": _text(target_camera.get("id")),
        "target_camera_name": _text(target_camera.get("name")),
        "target_camera_room": _text(target_camera.get("room")),
        "camera_match_reason": _text(camera_match.get("selection_reason")),
        "camera_match_selected_by": _text(camera_match.get("selected_by")),
        "camera_match_candidate_count": int(camera_match.get("candidate_count") or 0),
        "last_action_key": _text(last_action.get("key")),
        "last_action_status": _text(last_action.get("status")),
        "report_id": report_id,
    }


def _refresh_index_item(root: Path, workflow: Dict[str, Any]) -> None:
    workflow_id = _text(workflow.get("workflow_id"))
    if not workflow_id:
        return
    summary = _workflow_summary_item(workflow)
    items = [item for item in _load_index(root) if _text(item.get("workflow_id")) != workflow_id]
    items.append(summary)
    _save_index(root, items)


def _stage(key: str, title: str, status: str, detail: str, *, artifacts: List[str] | None = None) -> Dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "status": status,
        "detail": detail,
        "artifacts": list(artifacts or []),
    }


def _water_leak_algorithm_plan(intent: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "algorithm_type": "fixed_roi_baseline_diff",
        "algorithm_label": "固定 ROI + 干燥基线差分",
        "requires_model_training": False,
        "reason": "设备房漏水/积水适合先用固定区域、干燥基线和变化比例阈值闭环，样本不足时不应直接训练新模型。",
        "roi_payload": plan.get("payload", {}).get("water_leak_rois", []),
        "quality_gates": [
            "目标摄像机存在且画面稳定",
            "ROI 已人工拖拽到地面风险区域",
            "已采集干燥基线",
            "ROI 预览能返回 water_leak 运行时结果",
            "干燥/积水样例回放或现场检查通过",
        ],
        "recommended_thresholds": {
            "diff_threshold": 20,
            "change_ratio_threshold": 0.12,
        },
    }


def _generic_algorithm_plan(intent: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    roi_type = _text(intent.get("roi_type")) or "unknown"
    return {
        "algorithm_type": "roi_rule_template" if roi_type != "unknown" else "needs_triage",
        "algorithm_label": "ROI 规则模板" if roi_type != "unknown" else "待人工确认",
        "requires_model_training": False,
        "reason": "当前工作流引擎优先闭环 ROI 配置类任务；模型训练任务需要后续 Job 编排接入。",
        "roi_payload": plan.get("payload", {}),
        "quality_gates": [
            "目标摄像机存在",
            "ROI 已人工校准",
            "ROI 预览返回运行时结果",
            "报警规则经人工复核",
        ],
    }


def _build_stages(intent: Dict[str, Any], plan: Dict[str, Any], algorithm_plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    stages = [
        _stage(
            "understand_requirement",
            "理解需求",
            "done" if intent.get("intent") != "unknown" else "needs_input",
            f"识别到 ROI 类型：{intent.get('roi_type') or 'unknown'}。",
            artifacts=["intent"],
        ),
        _stage(
            "plan_algorithm",
            "规划算法",
            "done" if plan.get("status") == "ready" else "needs_input",
            algorithm_plan["reason"],
            artifacts=["algorithm_plan", "copilot_plan"],
        ),
        _stage(
            "generate_dataset",
            "生成数据集/采样任务",
            "manual_pending",
            "先生成现场采样清单：正常画面、异常画面、低照度、反光和遮挡样本；固定 ROI 漏水场景还需要干燥基线。",
            artifacts=["dataset_plan"],
        ),
        _stage(
            "train_model",
            "训练模型",
            "skipped" if not algorithm_plan.get("requires_model_training") else "pending",
            "该任务当前推荐传统 ROI 算法，不需要训练新模型。" if not algorithm_plan.get("requires_model_training") else "等待训练任务编排接入。",
        ),
        _stage(
            "deploy_model",
            "部署配置",
            "manual_pending",
            "导入 Copilot ROI 草稿，人工拖框校准，运行 ROI 预览，通过后保存配置。",
            artifacts=["diff_preview"],
        ),
        _stage(
            "start_recognition",
            "开始识别",
            "manual_pending",
            "保存 ROI 后启动摄像机分析，并确认运行时 ROI 结果持续刷新。",
        ),
        _stage(
            "acceptance",
            "验收闭环",
            "manual_pending",
            "生成积水验收报告或现场复测记录，记录自动结果和人工确认结论。",
        ),
    ]
    return stages


def _dataset_plan(intent: Dict[str, Any], algorithm_plan: Dict[str, Any]) -> Dict[str, Any]:
    if intent.get("roi_type") == "water_leak":
        return {
            "sample_groups": [
                {"name": "dry_baseline", "minimum": 3, "description": "干燥地面基线，至少覆盖稳定光照和低照度。"},
                {"name": "wet_positive", "minimum": 3, "description": "积水/漏水正样本，覆盖小面积和明显积水。"},
                {"name": "hard_negative", "minimum": 3, "description": "阴影、反光、人员经过、设备振动等易误报样本。"},
            ],
            "labeling_required": False,
            "baseline_required": True,
        }
    return {
        "sample_groups": [
            {"name": "normal", "minimum": 3, "description": "正常状态样本。"},
            {"name": "abnormal", "minimum": 3, "description": "异常状态样本。"},
        ],
        "labeling_required": False,
        "baseline_required": False,
    }


def _ensure_action_defaults(workflow: Dict[str, Any]) -> None:
    actions = workflow.get("next_actions")
    if not isinstance(actions, list):
        workflow["next_actions"] = []
        actions = workflow["next_actions"]
    for action in actions:
        if not isinstance(action, dict):
            continue
        action.setdefault("status", "pending")
    workflow.setdefault("action_log", [])
    workflow.setdefault("action_state", {})


def _enrich_workflow(workflow: Dict[str, Any]) -> Dict[str, Any]:
    _ensure_action_defaults(workflow)
    report_id = ""
    last_action = workflow.get("last_action") if isinstance(workflow.get("last_action"), dict) else {}
    if _text(last_action.get("key")) == "write_acceptance_report":
        result = last_action.get("result") if isinstance(last_action.get("result"), dict) else {}
        report_id = _text(result.get("report_id"))
    if not report_id:
        report_action = workflow.get("action_state", {}).get("write_acceptance_report")
        if isinstance(report_action, dict):
            result = report_action.get("result") if isinstance(report_action.get("result"), dict) else {}
            report_id = _text(result.get("report_id"))
    workflow["report_id"] = report_id
    return workflow


def create_copilot_workflow(
    system_config: Any,
    camera_service: Any,
    *,
    message: str,
    camera_id: str = "",
    operator: str = "",
) -> Dict[str, Any]:
    intent = parse_copilot_message(message, camera_id=camera_id)
    intent["parser"] = choose_parser_mode(system_config)
    plan = build_copilot_plan(intent, camera_service)
    diff_preview = build_diff_preview(plan, camera_service)
    target_camera = plan.get("target_camera") if isinstance(plan.get("target_camera"), dict) else {}
    resolved_camera_id = _text(target_camera.get("id")) or _text(camera_id)
    if resolved_camera_id:
        intent = dict(intent)
        intent["camera_id"] = resolved_camera_id
    algorithm_plan = (
        _water_leak_algorithm_plan(intent, plan)
        if intent.get("roi_type") == "water_leak"
        else _generic_algorithm_plan(intent, plan)
    )
    workflow_id = f"wf-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
    created_at = _now_text()
    status = "ready" if plan.get("status") == "ready" else "needs_input"
    workflow = {
        "version": WORKFLOW_VERSION,
        "workflow_id": workflow_id,
        "created_at": created_at,
        "updated_at": created_at,
        "status": status,
        "operator": _text(operator),
        "message": _text(message),
        "camera_id": resolved_camera_id,
        "target_camera": dict(target_camera),
        "camera_match": dict(plan.get("camera_match") or {}),
        "intent": intent,
        "copilot_plan": plan,
        "diff_preview": diff_preview,
        "algorithm_plan": algorithm_plan,
        "dataset_plan": _dataset_plan(intent, algorithm_plan),
        "stages": _build_stages(intent, plan, algorithm_plan),
        "next_actions": _next_actions(intent, plan, algorithm_plan),
    }
    _enrich_workflow(workflow)

    root = _workflow_root(system_config)
    _write_json(_workflow_path(root, workflow_id), workflow)
    index_items = _load_index(root)
    index_items.append(_workflow_summary_item(workflow))
    _save_index(root, index_items)
    return workflow


def _next_actions(intent: Dict[str, Any], plan: Dict[str, Any], algorithm_plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    if plan.get("status") != "ready":
        return [{"key": "complete_inputs", "label": "补充需求信息", "blocking": True}]
    actions = [
        {"key": "import_roi_draft", "label": "导入 ROI 草稿", "blocking": False},
        {"key": "calibrate_roi_box", "label": "人工拖拽校准 ROI 位置", "blocking": True},
        {"key": "run_roi_preview", "label": "启动 ROI 预览并确认运行时结果", "blocking": True},
    ]
    if intent.get("roi_type") == "water_leak":
        actions.append({"key": "capture_dry_baseline", "label": "采集干燥基线", "blocking": True})
    actions.append({"key": "save_roi_config", "label": "保存 ROI 配置", "blocking": True})
    actions.append({"key": "write_acceptance_report", "label": "生成现场验收记录", "blocking": False})
    return actions


def _update_stage_status(workflow: Dict[str, Any], action_key: str, status: str) -> None:
    stage_key, done_status = ACTION_STAGE_STATUS.get(action_key, ("", ""))
    if not stage_key:
        return
    target_status = "failed" if status == "failed" else done_status
    for stage in workflow.get("stages", []):
        if isinstance(stage, dict) and stage.get("key") == stage_key:
            stage["status"] = target_status
            return


def _derive_workflow_status(workflow: Dict[str, Any], action_key: str, status: str) -> str:
    if status == "failed":
        return "action_failed"
    actions = {
        _text(action.get("key")): _text(action.get("status"))
        for action in workflow.get("next_actions", [])
        if isinstance(action, dict)
    }
    if actions.get("write_acceptance_report") == "done":
        return "accepted"
    if actions.get("save_roi_config") == "done":
        return "deployed"
    if action_key:
        return "in_progress"
    return _text(workflow.get("status")) or "ready"


def record_copilot_workflow_action(
    system_config: Any,
    workflow_id: str,
    action_key: str,
    *,
    status: str = "done",
    operator: str = "",
    note: str = "",
    result: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    root = _workflow_root(system_config)
    path = _workflow_path(root, _text(workflow_id))
    if not path.exists():
        raise FileNotFoundError(_text(workflow_id))

    workflow = json.loads(path.read_text(encoding="utf-8"))
    _enrich_workflow(workflow)

    normalized_key = _text(action_key)
    normalized_status = _text(status) or "done"
    if normalized_status not in ACTION_STATUS_VALUES:
        raise ValueError({"code": "invalid_workflow_action_status", "message": "Invalid workflow action status."})

    action_keys = {
        _text(action.get("key"))
        for action in workflow.get("next_actions", [])
        if isinstance(action, dict)
    }
    if normalized_key not in action_keys:
        raise ValueError({"code": "unknown_workflow_action", "message": "Unknown workflow action."})

    occurred_at = _now_text()
    event = {
        "key": normalized_key,
        "status": normalized_status,
        "operator": _text(operator),
        "note": _text(note),
        "occurred_at": occurred_at,
        "result": dict(result or {}),
    }
    workflow["action_log"].append(event)
    workflow["action_state"][normalized_key] = event
    workflow["last_action"] = event
    workflow["updated_at"] = occurred_at

    for action in workflow.get("next_actions", []):
        if isinstance(action, dict) and _text(action.get("key")) == normalized_key:
            action["status"] = normalized_status
            action["updated_at"] = occurred_at
            action["operator"] = _text(operator)
            if note:
                action["note"] = _text(note)
            if result:
                action["result"] = dict(result)
            break

    workflow["status"] = _derive_workflow_status(workflow, normalized_key, normalized_status)
    _update_stage_status(workflow, normalized_key, normalized_status)
    _enrich_workflow(workflow)
    _write_json(path, workflow)
    _refresh_index_item(root, workflow)
    return workflow


def list_copilot_workflows(system_config: Any, camera_id: str = "", status: str = "", roi_type: str = "") -> Dict[str, Any]:
    root = _workflow_root(system_config)
    items = _load_index(root)
    target_camera_id = _text(camera_id)
    target_status = _text(status)
    target_roi_type = _text(roi_type)
    if target_camera_id:
        items = [item for item in items if _text(item.get("camera_id")) == target_camera_id]
    if target_status:
        items = [item for item in items if _text(item.get("status")) == target_status]
    if target_roi_type:
        items = [item for item in items if _text(item.get("roi_type")) == target_roi_type]
    return {"version": WORKFLOW_VERSION, "items": list(reversed(items)), "total": len(items)}


def load_copilot_workflow(system_config: Any, workflow_id: str) -> Dict[str, Any]:
    root = _workflow_root(system_config)
    path = _workflow_path(root, _text(workflow_id))
    if not path.exists():
        raise FileNotFoundError(_text(workflow_id))
    workflow = json.loads(path.read_text(encoding="utf-8"))
    return _enrich_workflow(workflow)
