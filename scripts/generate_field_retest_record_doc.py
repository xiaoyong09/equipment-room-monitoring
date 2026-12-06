from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


OUTPUT_NAME = "现场复测记录模板.docx"


def _set_run_font(run, *, size: float = 10.5, bold: bool = False, color: str | None = None) -> None:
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


def _set_cell_text(cell, text: object, *, bold: bool = False, fill: str | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(str(text))
    _set_run_font(run, size=9.5, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        _set_cell_shading(cell, fill)


def _add_heading(doc: Document, text: str, *, level: int = 1) -> None:
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.space_before = Pt(8 if level == 1 else 4)
    paragraph.paragraph_format.space_after = Pt(4)
    for run in paragraph.runs:
        _set_run_font(run, size=14 if level == 1 else 11.5, bold=True, color="163B5C")


def _add_paragraph(doc: Document, text: str, *, center: bool = False, color: str | None = None) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(text)
    _set_run_font(run, size=10.5, color=color)


def _add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(item)
        _set_run_font(run, size=10.0)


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


def _build_document() -> Document:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)
    section.start_type = WD_SECTION.NEW_PAGE

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Microsoft YaHei"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal_style.font.size = Pt(10.5)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run("设备机房监控系统现场复测记录模板")
    _set_run_font(title_run, size=18, bold=True, color="163B5C")

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.add_run("适用于摄像机、网关传感器、声纹和播报联调复测")
    _set_run_font(subtitle_run, size=10.5, color="666666")

    _add_heading(doc, "一、基本信息")
    _add_table(
        doc,
        ["字段", "内容"],
        [
            ["项目名称", ""],
            ["现场名称", ""],
            ["复测日期", ""],
            ["复测人员", ""],
            ["值守人员", ""],
            ["系统版本 / 安装包", ""],
            ["设备柜体 / 机房区域", ""],
            ["备注", ""],
        ],
    )

    _add_heading(doc, "二、自动化验收结果")
    _add_table(
        doc,
        ["项目", "结果", "报告路径", "备注"],
        [
            ["run_site_acceptance.ps1", "通过 / 失败 / 警告", "", ""],
            ["run_browser_smoke.ps1", "通过 / 失败 / 警告", "", ""],
            ["ROI 回放报告", "已刷新 / 未刷新", "", ""],
        ],
    )

    _add_heading(doc, "三、摄像机复测")
    _add_table(
        doc,
        ["检查项", "结果", "证据 / 现象", "修复建议"],
        [
            ["摄像机详情页可打开", "通过 / 失败", "", ""],
            ["快照可抓取", "通过 / 失败", "", ""],
            ["分析可启动", "通过 / 失败", "", ""],
            ["ROI 预览可运行", "通过 / 失败", "", ""],
            ["启动失败时有明确原因提示", "通过 / 失败", "", ""],
            ["关键仪表 / 指示灯 / 开关识别稳定", "通过 / 失败", "", ""],
        ],
    )
    _add_bullets(
        doc,
        [
            "建议补充记录 camera_id、现场截图路径，以及是否存在 rtsp_url 缺失、ROI 未保存、启动即掉线等问题。",
        ],
    )

    _add_heading(doc, "四、网关 / 传感器复测")
    _add_table(
        doc,
        ["检查项", "结果", "证据 / 现象", "修复建议"],
        [
            ["网关在线 / 最近活跃正常", "通过 / 失败", "", ""],
            ["协议类型确认无误", "通过 / 失败", "", ""],
            ["register_map 已配置", "通过 / 失败", "", ""],
            ["采集诊断显示数据就绪", "通过 / 失败", "", ""],
            ["主动轮询或入站模拟成功", "通过 / 失败", "", ""],
            ["传感器值已更新", "通过 / 失败", "", ""],
            ["阈值报警可触发", "通过 / 失败", "", ""],
        ],
    )
    _add_bullets(
        doc,
        [
            "建议补充记录 gateway_id、sensor_id、最后轮询时间 / 最后活跃时间，以及失败时的轮询消息或入站报文摘要。",
        ],
    )

    _add_heading(doc, "五、声纹 / 音频复测")
    _add_table(
        doc,
        ["检查项", "结果", "证据 / 现象", "修复建议"],
        [
            ["音频点位列表可打开", "通过 / 失败", "", ""],
            ["可执行“音频流检测”", "通过 / 失败", "", ""],
            ["探流结果可识别有效音轨", "通过 / 失败", "", ""],
            ["可采集正常声音并生成基线", "通过 / 失败", "", ""],
            ["基线状态达到 ready", "通过 / 失败", "", ""],
            ["可启动监测", "通过 / 失败", "", ""],
            ["无独立 stream_url 时可复用联动摄像头主码流", "通过 / 失败", "", ""],
            ["现场声源与系统点位一致", "通过 / 失败", "", ""],
        ],
    )
    _add_bullets(
        doc,
        [
            "建议补充记录 audio_source_id、linked_camera_id、探流诊断摘要，以及是否为静音、无音轨、超时或主码流不可达。",
        ],
    )

    _add_heading(doc, "六、扬声器 / 播报复测")
    _add_table(
        doc,
        ["检查项", "结果", "证据 / 现象", "修复建议"],
        [
            ["POST /api/voice/test 调用成功", "通过 / 失败", "", ""],
            ["现场扬声器可实际听见播报", "通过 / 失败", "", ""],
            ["播报不影响主流程", "通过 / 失败", "", ""],
        ],
    )

    _add_heading(doc, "七、问题汇总")
    _add_table(
        doc,
        ["编号", "问题现象", "影响范围", "临时处置", "建议修复"],
        [
            ["1", "", "", "", ""],
            ["2", "", "", "", ""],
            ["3", "", "", "", ""],
        ],
    )

    _add_heading(doc, "八、结论")
    _add_bullets(
        doc,
        [
            "本轮现场复测结论：通过 / 有条件通过 / 不通过",
            "是否具备继续现场试运行条件：是 / 否",
            "是否需要再次回传日志、截图、诊断包：是 / 否",
            "下轮优先处理项：",
        ],
    )

    return doc


def build_document(project_root: Path) -> Path:
    docs_root = project_root / "docs"
    docs_root.mkdir(parents=True, exist_ok=True)
    output_path = docs_root / OUTPUT_NAME
    _build_document().save(output_path)
    return output_path


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    output_path = build_document(project_root)
    print(json.dumps({"output_docx": str(output_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
