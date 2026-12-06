"""Portable evidence archive for a camera's static point checks."""

import base64
import csv
import hashlib
import html
import io
import json
import zipfile


STATUS_LABELS = {"checked": "样本核对通过", "pending": "待核对", "partial": "部分工况已核对",
                 "stale": "需重新核对", "failed": "存在未通过样本"}


def _cell(value):
    return html.escape(str(value if value is not None else "")).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")


def _csv_cell(value):
    text = str(value if value is not None else "")
    # Camera/point names and notes are user text, not spreadsheet formulas.
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text


def build_roi_verification_archive(summary):
    """No writes and no external URLs; all paths are generated, never user IDs."""
    files = {}
    observations = []
    for index, record in enumerate(summary.get("observations", []), 1):
        item = {key: value for key, value in record.items() if key != "image"}
        encoded = record.get("image") or ""
        try:
            image = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("证据图片编码损坏，不能导出完整证据包") from exc
        if not image or hashlib.sha256(image).hexdigest() != record.get("image_sha256"):
            raise ValueError("证据图片哈希校验失败，不能导出完整证据包")
        path = f"images/sample-{index:06d}.jpg"
        files[path] = image
        item["image_path"] = path
        observations.append(item)
    report = {**{key: value for key, value in summary.items() if key != "observations"}, "observations": observations}
    files["report.json"] = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    table = io.StringIO(newline="")
    writer = csv.writer(table)
    writer.writerow(["点位类型", "点位ID", "点位名称", "已启用", "当前状态", "单位", "算法", "有效核对数",
                     "通过数", "未通过数", "历史失效数", "工况覆盖", "来源模板及版本", "不可读提示已配置"])
    lines = ["# 柜内点位样本核对报告", "", f"生成时间：{summary['generated_at']}", "",
             f"摄像机：{_cell(summary['camera']['name'])}；设备房：{_cell(summary['camera']['room'])}", "",
             summary["scope"], "", "禁用点位不计入启用点位的核对进度；没有启用点位时不判定通过。",
             "声音异常、闪烁、量程覆盖、连续视频报警时效及通知投递须单独验证。", "",
             "| 点位 | 类型 | 启用 | 当前状态 | 有效核对/未通过 |", "| --- | --- | --- | --- | --- |"]
    for row in report["items"]:
        label = STATUS_LABELS.get(row["status"], row["status"])
        kind = "指示灯" if row["roi_kind"] == "indicator" else "仪表"
        sources = "; ".join(f"{item['template_name']} v{item['cabinet_identity']['template_version']}"
                            for item in row.get("template_sources", []))
        writer.writerow([_csv_cell(value) for value in (
            kind, row["roi_id"], row["roi_name"], "是" if row["enabled"] else "否", label, row["unit"], row["algorithm"],
            row["reviewed_count"], row["passed_count"], row["failed_count"], row["stale_count"], "；".join(row["coverage"]), sources,
            "是" if row.get("unreadable_rule_configured") else "否",
        )])
        lines.append(f"| {_cell(row['roi_name'])} | {kind} | {'是' if row['enabled'] else '否'} | {label} | "
                     f"{row['reviewed_count']} / {row['failed_count']} |")
    lines.extend(["", "## 来源模板", "", "以下为应用时保存的资料快照，共享库后续改版不会改写该来源记录。", ""])
    for binding in report.get("template_bindings", []):
        identity = binding["cabinet_identity"]
        lines.extend([f"- {_cell(binding['template_name'])}（{_cell(binding['template_id'])}） · "
                      f"{_cell(identity['manufacturer'])} / {_cell(identity['model'])} / {_cell(identity['layout_version'])} "
                      f"· v{_cell(identity['template_version'])} · 应用时间 {_cell(binding['applied_at'])}"])
    lines.extend(["", "## 核对记录", "", "历史失败、失效及已删除点位的证据均保留在 report.json 中。", ""])
    for item in observations:
        review = item.get("review") or {}
        result = item.get("result") or {}
        label = "已删除点位" if item["point_removed"] else "配置已失效" if item["stale"] else "当前配置"
        outcome = "待核对" if not review else "通过" if review.get("passed") else "未通过"
        lines.extend([f"### 样本 {_cell(item['id'])}", "",
                      f"点位：{_cell((item.get('point_configuration') or {}).get('name'))} "
                      f"({_cell(item['roi_kind'])} / {_cell(item['roi_id'])})", "",
                      f"{label} · {outcome} · {_cell(item.get('frame_at'))}", "",
                      f"识别：{_cell(result.get('value'))} / {_cell(result.get('state'))}；"
                      f"人工：{_cell(review.get('actual_value', review.get('actual_state')))}；"
                      f"核对人：{_cell(review.get('operator'))}", "",
                      f"容差：{review.get('tolerance', '')}；绝对误差：{review.get('absolute_error', '')}", "",
                      f"备注：{_cell(review.get('notes'))}", "",
                      f"![点位画面]({item['image_path']})", ""])
        draft = item.get("calibration_draft") or {}
        if result.get("meter_reference_only"):
            lines.extend([f"当前不可判读；历史参考：{_cell(result.get('meter_reference_value'))}；仅供参考，不作为当前读数。", ""])
        if result.get("primary_field"):
            lines.extend([f"本次数值核对对象：{_cell(result['primary_field'])}；其他显示区仅为辅助信息。", ""])
            for name, field in (result.get("fields") or {}).items():
                field = field or {}
                lines.extend([f"- {_cell(name)}：{_cell(field.get('raw_text') or field.get('value'))}"])
            lines.append("")
        replay = draft.get("replay")
        if replay:
            lines.extend([f"来源样本参数回放：{'通过' if replay['source_replay_passed'] else '未通过'}；"
                          f"原参数 {replay['before_passed']}/{replay['sample_total']}；"
                          f"建议参数 {replay['after_passed']}/{replay['sample_total']}。", "",
                          f"合成扰动不一致：{replay['robustness_failures']}/{replay['robustness_total']}。", "",
                          _cell(replay["scope"]), ""])
    files["summary.csv"] = ("\ufeff" + table.getvalue()).encode("utf-8")
    files["report.md"] = "\n".join(lines).encode("utf-8")
    manifest = {"schema_version": "roi-point-evidence-archive.v1", "generated_at": report["generated_at"],
                "field_accepted": False, "control_enabled": False,
                "files": [{"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                          for path, data in sorted(files.items())]}
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, data in files.items():
            archive.writestr(path, data)
    return output.getvalue()
