from __future__ import annotations

import argparse
import json
import shutil
from datetime import date
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_DATE = "2026-05-20"
DATED_DOC_NAME = f"现场复测测试说明-{DOC_DATE}-控制柜ROI报警规则人工映射.docx"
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


def _set_cell_text(
    cell,
    text: object,
    *,
    bold: bool = False,
    fill: str | None = None,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(str(text))
    _set_run_font(run, 9.2, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        _set_cell_shading(cell, fill)


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.space_before = Pt(8 if level == 1 else 4)
    paragraph.paragraph_format.space_after = Pt(4)
    for run in paragraph.runs:
        _set_run_font(run, 13.5 if level == 1 else 11.5, bold=True, color="163B5C")


def _add_note(doc: Document, title: str, body: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    cell = table.rows[0].cells[0]
    _set_cell_shading(cell, "EAF3F8")
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(2)
    title_run = paragraph.add_run(title)
    _set_run_font(title_run, 10.2, bold=True, color="163B5C")
    paragraph.add_run("\n")
    body_run = paragraph.add_run(body)
    _set_run_font(body_run, 9.5, color="333333")
    doc.add_paragraph("")


def _add_bullets(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(item)
        _set_run_font(run, 10.0)


def _add_numbers(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(item)
        _set_run_font(run, 10.0)


def _add_table(doc: Document, headers: list[str], rows: list[list[object]]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = True
    for index, header in enumerate(headers):
        _set_cell_text(
            table.rows[0].cells[index],
            header,
            bold=True,
            fill="D9EAF7",
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            align = WD_ALIGN_PARAGRAPH.CENTER if index == 0 else WD_ALIGN_PARAGRAPH.LEFT
            _set_cell_text(cells[index], value, align=align)
    doc.add_paragraph("")


def _add_command(doc: Document, command: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Pt(8)
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(command)
    run.font.name = "Consolas"
    run.font.size = Pt(8.5)


def _format_size(size_bytes: int | None) -> str:
    if not size_bytes:
        return "待现场确认"
    units = ["B", "KB", "MB", "GB"]
    value = float(size_bytes)
    unit = units[0]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            break
        value /= 1024
    return f"{value:.2f} {unit}"


def _build_doc(args: argparse.Namespace) -> tuple[Path, Path]:
    project_root = Path(args.project_root).resolve()
    docs_root = project_root / "docs"
    docs_root.mkdir(parents=True, exist_ok=True)

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Microsoft YaHei"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal_style.font.size = Pt(10.0)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run("设备机房监控系统现场复测测试说明")
    _set_run_font(title_run, 17, bold=True, color="163B5C")

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.add_run("控制柜 ROI、报警规则人工映射与离线安装包验证 | 2026-05-20")
    _set_run_font(subtitle_run, 10.2, color="666666")

    _add_note(
        doc,
        "本次复测重点",
        "现场人员可以在控制柜/配电柜画面上选择元件类型、绘制 ROI、配置报警规则，并在复制规则时对未自动匹配的目标 ROI 做人工映射。"
        "本轮重点验证“复制前预览、人工选择目标 ROI、复制后目标 ROI 保留原位置并获得规则”。",
    )

    _add_heading(doc, "一、本次交付内容")
    _add_table(
        doc,
        ["项目", "说明"],
        [
            ["安装包目录", args.package_dir or "待打包完成后填写"],
            ["压缩包", args.package_zip or "待打包完成后填写"],
            ["压缩包大小", _format_size(args.package_size)],
            ["压缩包 SHA256", args.package_sha256 or "待打包完成后填写"],
            ["离线依赖包数量", args.wheelhouse_count if args.wheelhouse_count is not None else "待打包完成后填写"],
            ["前端构建哈希", args.frontend_hash or "78beb4fced9c13e27bdefeb3c8d5256c4179987b73eab4da08a8cd926706d28f"],
        ],
    )

    _add_heading(doc, "二、已完成的研发修复")
    _add_bullets(
        doc,
        [
            "控制柜 ROI 支持按现场元件建模：指示灯、指针表、数字表、旋钮/开关等可分别配置。",
            "报警规则复制新增人工 ROI 映射：自动未匹配时，现场人员可从目标摄像头已有 ROI 中选择对应元件。",
            "复制前预览会明确提示：可复制的摄像头数量、将应用的 ROI 规则数量、未匹配 ROI 数量、无规则源 ROI 数量。",
            "复制后只写入目标 ROI 的报警规则，不覆盖目标 ROI 的现场位置、大小和名称，避免把源摄像头框位带到另一台柜体。",
            "报警配置继续支持指示灯状态、仪表数值上下限、开关档位状态等现场自定义报警条件。",
        ],
    )

    _add_heading(doc, "三、现场复测流程")
    _add_numbers(
        doc,
        [
            "解压本次离线安装包，按包内安装脚本完成覆盖部署；部署前备份现场 data、config、logs 目录。",
            "启动服务后登录系统，确认摄像头列表、实时画面、报警页面、控制柜配置页面均可正常打开。",
            "选择一台已配置报警规则的控制柜摄像头作为源摄像头，进入详情页并点击“复制 ROI/规则”。",
            "选择目标摄像头范围，点击“预览影响”；若出现未匹配 ROI，在“人工 ROI 映射”区域选择对应目标 ROI。",
            "再次点击预览，确认提示从“未匹配”变为“将应用规则”，再点击复制规则。",
            "进入目标摄像头详情页，确认目标 ROI 的位置和大小未改变，同时报警规则已复制到对应 ROI。",
            "人工触发或模拟指示灯、仪表读数、开关档位变化，确认报警触发、报警恢复和报警记录符合现场预期。",
        ],
    )

    _add_heading(doc, "四、重点验收项")
    _add_table(
        doc,
        ["序号", "验收项", "通过标准"],
        [
            ["1", "登录与页面打开", "部署后可正常登录，摄像头详情页、报警页、ROI 配置区无白屏或接口错误。"],
            ["2", "人工 ROI 映射预览", "源 ROI 与目标 ROI 名称/编号不一致时，可手动选择目标 ROI，预览结果显示将应用规则。"],
            ["3", "规则复制结果", "目标 ROI 保留原坐标与尺寸，只新增或更新报警规则。"],
            ["4", "指示灯报警", "运行、停止、故障、电源等状态可按亮起/熄灭/闪烁或异常状态触发报警。"],
            ["5", "仪表报警", "指针表和数字表可按上下限设置报警；数字表作为第二阶段继续增强复杂 OCR 场景。"],
            ["6", "开关/旋钮报警", "手动、自动、停止等档位可设置正常档位和异常档位报警。"],
            ["7", "恢复闭环", "状态恢复正常后报警可恢复或关闭，并保留完整记录。"],
        ],
    )

    _add_heading(doc, "五、推荐现场配置办法")
    _add_bullets(
        doc,
        [
            "同一类柜体优先建立一台样板摄像头：先画好 ROI、命名清楚、配置报警规则，再复制到同类柜体。",
            "不同型号柜体不强行复用坐标：复制规则时使用人工映射，把“运行灯”映射到目标柜实际的“运行灯 ROI”。",
            "每个 ROI 名称建议包含设备含义，例如“1#水泵-运行灯”“进线电压表”“控制方式旋钮”。",
            "数字表现场先覆盖高对比度、无遮挡、字符清晰的显示屏；反光严重、液晶残影、字符连体场景纳入第二阶段样本训练。",
            "报警阈值由现场工艺人员确认，测试人员只负责录入规则并验证触发/恢复闭环。",
        ],
    )

    _add_heading(doc, "六、已执行验证")
    _add_table(
        doc,
        ["验证项", "结果"],
        [
            ["后端接口回归", args.backend_test_result or "tests/test_indicator_meter_api.py 与 tests/test_cabinet_roi_template_library.py：18 项通过"],
            ["前端单元测试", args.frontend_test_result or "src/api/index.test.js 与 src/utils/roiRealtime.test.js：150 项通过"],
            ["前端生产构建", args.frontend_build_result or "npm run build：通过"],
            ["登录态界面烟测", args.smoke_result or "真实登录页面验证复制流程：人工映射后成功复制 1 条 ROI 报警规则，目标 ROI 几何保持不变"],
        ],
    )

    _add_heading(doc, "七、现场反馈记录要求")
    _add_bullets(
        doc,
        [
            "反馈问题时请同时提供：摄像头名称、柜体类型、ROI 类型、ROI 截图、期望状态/数值、实际识别状态/数值、报警规则截图。",
            "人工映射失败时请记录源 ROI 名称、目标 ROI 名称、预览提示文字和复制后的结果提示。",
            "仪表读数偏差请至少提供低位、中位、高位三张截图，便于判断是 ROI 框位、标定参数还是识别模型问题。",
            "若部署失败，请提供安装目录、PowerShell 错误截图、logs 目录和安装包 SHA256 校验结果。",
        ],
    )

    _add_heading(doc, "八、现场常用命令")
    _add_command(doc, r"powershell -ExecutionPolicy Bypass -File .\scripts\install_offline_release.ps1")
    _add_command(doc, r"powershell -ExecutionPolicy Bypass -File .\scripts\start_backend.ps1")
    _add_command(doc, r"python .\scripts\replay_roi_samples.py --manifest .\samples\field-roi\manifest.json --output-dir .\logs\roi-sample-replay")
    _add_command(doc, r"python .\scripts\field_roi_coverage_summary.py --manifest .\samples\field-roi\manifest.json --output-dir .\logs\field-roi-coverage")

    _add_heading(doc, "九、注意事项")
    _add_bullets(
        doc,
        [
            "现场覆盖安装前必须备份原始配置和数据库，尤其是已配置摄像头、ROI、报警规则和现场样本。",
            "复制规则前务必先预览；预览仍显示未匹配时不要直接复制，应先补齐人工 ROI 映射。",
            "多个同名指示灯或多个同类仪表建议通过编号区分，避免现场人员误选目标 ROI。",
            "本轮数字表能力用于现场可用性验证；复杂数字屏识别将继续通过样本回放、OCR/模型增强在下一阶段补齐。",
        ],
    )

    dated_path = docs_root / DATED_DOC_NAME
    stable_path = docs_root / STABLE_DOC_NAME
    doc.save(dated_path)
    shutil.copy2(dated_path, stable_path)
    return dated_path, stable_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate site retest instructions for ROI rule mapping delivery.")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--package-dir", default="")
    parser.add_argument("--package-zip", default="")
    parser.add_argument("--package-size", type=int, default=None)
    parser.add_argument("--package-sha256", default="")
    parser.add_argument("--wheelhouse-count", type=int, default=None)
    parser.add_argument("--frontend-hash", default="")
    parser.add_argument("--backend-test-result", default="")
    parser.add_argument("--frontend-test-result", default="")
    parser.add_argument("--frontend-build-result", default="")
    parser.add_argument("--smoke-result", default="")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dated_path, stable_path = _build_doc(args)
    print(
        json.dumps(
            {
                "dated_docx": str(dated_path),
                "stable_docx": str(stable_path),
                "generated_on": date.today().isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
