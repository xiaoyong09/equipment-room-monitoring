from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_DATE = "2026-05-09"
DATED_DOC_NAME = f"现场复测测试说明-{DOC_DATE}-控制柜ROI数字表回放验证.docx"
STABLE_DOC_NAME = "现场安装测试说明书.docx"


def _set_run_font(run, size: float = 10.5, bold: bool = False, color: str | None = None) -> None:
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def _set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    tc_pr.append(shading)


def _set_cell_text(cell, text: object, bold: bool = False, fill: str | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(str(text))
    _set_run_font(run, 9.5, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        _set_cell_shading(cell, fill)


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_heading(text, level=level)
    for run in paragraph.runs:
        _set_run_font(run, 14 if level == 1 else 12, bold=True, color="163B5C")


def _add_bullets(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(3)
        run = paragraph.add_run(item)
        _set_run_font(run)


def _add_numbers(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(3)
        run = paragraph.add_run(item)
        _set_run_font(run)


def _add_table(doc: Document, headers: list[str], rows: list[list[object]]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = True
    for index, header in enumerate(headers):
        _set_cell_text(table.rows[0].cells[index], header, bold=True, fill="D9EAF7")
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            _set_cell_text(cells[index], value)
    doc.add_paragraph("")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _add_command(doc: Document, command: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Pt(10)
    run = paragraph.add_run(command)
    run.font.name = "Consolas"
    run.font.size = Pt(9)


def build_document(project_root: Path) -> Path:
    docs_root = project_root / "docs"
    report = _load_json(project_root / "logs" / "roi-sample-replay" / "roi-sample-replay-report.json")
    coverage = _load_json(project_root / "logs" / "field-roi-coverage" / "field-roi-coverage-summary.json")
    summary = report.get("summary", {})
    meter_report = report.get("meter_error_report", {})
    coverage_summary = coverage.get("coverage_summary", {})
    meter_coverage = coverage_summary.get("meter", {})

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Microsoft YaHei"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal_style.font.size = Pt(10.5)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run("设备机房监控系统现场复测测试说明")
    _set_run_font(title_run, 18, bold=True, color="163B5C")

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.add_run("控制柜 ROI、数字表识别与报警规则验证版 | 2026-05-09")
    _set_run_font(subtitle_run, 10.5, color="666666")

    _add_heading(doc, "一、本次交付范围")
    _add_bullets(
        doc,
        [
            "控制柜固定机位 ROI 主流程：现场人员可按元件类型画框、保存，并通过实时预览校准。",
            "仪表识别支持模拟指针表与七段数码管数字表；数字表支持小数位、比例、偏移和亮/暗极性配置。",
            "报警规则配置覆盖指示灯状态、仪表数值阈值、开关档位，以及确认延时/恢复条件。",
            "现场 ROI 样本回放集已补入数字表样本，可用于离线烟测和回归验证。",
        ],
    )

    _add_heading(doc, "二、验证基线")
    _add_table(
        doc,
        ["项目", "结果"],
        [
            ["ROI 回放总样本", summary.get("total", 0)],
            ["ROI 回放失败数", summary.get("failed", 0)],
            ["仪表样本数", meter_report.get("count", 0)],
            ["仪表最大绝对误差", meter_report.get("max_absolute_error")],
            ["仪表最大满量程误差", f"{meter_report.get('max_full_scale_error_percent')}%"],
            ["meter 覆盖标签", ", ".join(meter_coverage.get("present_tags") or [])],
            ["覆盖缺口类型数", coverage.get("summary", {}).get("roi_types_with_missing_tags", 0)],
        ],
    )

    _add_heading(doc, "三、现场复测步骤")
    _add_numbers(
        doc,
        [
            "安装或覆盖部署本次安装包，启动后确认摄像头列表、实时画面、报警页面能正常打开。",
            "进入摄像头详情页，选择控制柜画面，按元件类型新增 ROI：指示灯、模拟指针表、数字表、旋钮/开关。",
            "数字表 ROI 选择“Digital Display/数字表”，框选完整显示区域；若画面显示 1234 代表 123.4，则小数位填 1；若画面自带小数点，则小数位填 0。",
            "保存 ROI 后观察实时预览值，连续观察不少于 30 秒；轻微光照变化时，值应保持在现场允许误差内。",
            "进入报警规则配置，分别设置指示灯状态报警、仪表上下限报警、开关非正常档位报警，并触发一次报警与恢复。",
            "如现场允许，执行样本回放命令生成报告，确认失败项为 0，且 meter 的 present_tags 包含 digital_display。",
        ],
    )

    _add_heading(doc, "四、推荐报警规则")
    _add_table(
        doc,
        ["对象", "建议规则", "现场确认点"],
        [
            ["运行/停止/故障/电源指示灯", "按亮起/熄灭/闪烁状态设置；故障灯亮起或闪烁时触发报警。", "状态变化后页面与报警记录一致。"],
            ["模拟指针表", "设置 threshold_min/threshold_max；超上下限持续确认后报警。", "指针低、中、高三个位置均能判定。"],
            ["数字表", "先确认读数，再设置上下限；必要时用 scale/offset 换算真实工程值。", "读数误差不超过现场验收阈值。"],
            ["手动/自动/停止开关", "配置每个档位角度；normal_state 建议设为 auto。", "非正常档位能报警，恢复 auto 后自动恢复。"],
        ],
    )

    _add_heading(doc, "五、离线回放命令")
    _add_command(
        doc,
        r"python .\scripts\replay_roi_samples.py --manifest .\samples\field-roi\manifest.json --output-dir .\logs\roi-sample-replay",
    )
    _add_command(
        doc,
        r"python .\scripts\field_roi_coverage_summary.py --manifest .\samples\field-roi\manifest.json --output-dir .\logs\field-roi-coverage",
    )

    _add_heading(doc, "六、通过标准")
    _add_bullets(
        doc,
        [
            "ROI 回放报告 ok=true，failed=0。",
            "coverage_summary.meter.sample_count 不少于 8，present_tags 包含 analog_pointer 和 digital_display。",
            "现场新增 ROI 后无需手写 JSON 参数，能通过画框、选类型、填少量参数完成配置。",
            "报警规则能按指示灯、仪表数值和开关状态触发，并在恢复后关闭。",
        ],
    )

    _add_heading(doc, "七、当前边界与反馈要求")
    _add_bullets(
        doc,
        [
            "数字表当前优先覆盖七段数码管/高对比数字屏；复杂液晶屏、反光严重或字体连体场景仍建议作为第二阶段 OCR/模型能力补齐。",
            "现场反馈请至少包含：摄像头名称、ROI 类型、截图、期望值/状态、实际识别值/状态、报警规则截图。",
            "若读数异常，优先检查 ROI 是否只框住显示区域、极性是否正确、小数位/比例/偏移是否符合现场表计含义。",
        ],
    )

    docs_root.mkdir(parents=True, exist_ok=True)
    dated_path = docs_root / DATED_DOC_NAME
    stable_path = docs_root / STABLE_DOC_NAME
    doc.save(dated_path)
    shutil.copy2(dated_path, stable_path)
    return dated_path


def main() -> int:
    project_root = Path.cwd()
    dated_path = build_document(project_root)
    stable_path = project_root / "docs" / STABLE_DOC_NAME
    print(json.dumps({"dated_docx": str(dated_path), "stable_docx": str(stable_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
