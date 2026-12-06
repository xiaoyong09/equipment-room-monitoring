from __future__ import annotations

import argparse
import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_DATE = "2026-06-01"
DOC_NAME = f"现场仪表配置测试详细说明-{DOC_DATE}.docx"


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
    _set_run_font(run, size=9.0, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        _set_cell_shading(cell, fill)


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.space_before = Pt(9 if level == 1 else 5)
    paragraph.paragraph_format.space_after = Pt(4)
    for run in paragraph.runs:
        _set_run_font(run, size=14 if level == 1 else 11.5, bold=True, color="163B5C")


def _add_paragraph(doc: Document, text: str, *, center: bool = False, bold: bool = False, color: str | None = None) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.08
    run = paragraph.add_run(text)
    _set_run_font(run, size=10.5, bold=bold, color=color)


def _add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(2)
        run = paragraph.add_run(item)
        _set_run_font(run, size=10.0)


def _add_numbers(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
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


def _add_code(doc: Document, command: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Pt(10)
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(command)
    run.font.name = "Consolas"
    run.font.size = Pt(9)


def build_document(project_root: Path) -> Path:
    docs_root = project_root / "docs"
    docs_root.mkdir(parents=True, exist_ok=True)

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)
    section.start_type = WD_SECTION.NEW_PAGE

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Microsoft YaHei"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal_style.font.size = Pt(10.5)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run("现场仪表配置测试详细说明")
    _set_run_font(title_run, size=18, bold=True, color="163B5C")

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.add_run(f"数字表 / 指针表 / 开关 / 指示灯配置测试版 | {DOC_DATE}")
    _set_run_font(subtitle_run, size=10.5, color="666666")

    _add_heading(doc, "一、给现场人员的结论")
    _add_bullets(
        doc,
        [
            "本次仪表配置方式和旧版相比变化较大：数字表不再建议一开始手工选择某个 OCR 后端，而是默认使用 `auto_profile` 自动识别路径。",
            "现场人员的主要工作从“调算法参数”变为“框准 ROI、填准表类型、位数、小数位和值域”。这些约束填对，比反复换 OCR 后端更重要。",
            "指针表推荐优先使用 `line_pointer`，并重点校准中心点、角度范围、量程和指针颜色；必要时使用多点刻度标定。",
            "温控器、控制器红色字符窗、状态字形、单位字形属于专用显示器件，不要强行当普通数字表处理，应优先使用专用模板或专用后端。",
            "每个 ROI 配置完成后都要连续观察至少 30 秒；只看一帧结果不能作为通过依据。",
        ],
    )

    _add_heading(doc, "二、与以前方案的关键差异")
    _add_table(
        doc,
        ["项目", "以前常见做法", "本次推荐做法", "现场影响"],
        [
            [
                "数字表 OCR 后端",
                "现场人员手工试 `opencv_digit`、七段码、红色 LED 等后端。",
                "默认 `ocr_backend=auto_profile`，系统自动尝试已验证后端，并在诊断中显示实际命中的后端。",
                "现场配置复杂度降低，但必须填写位数、小数位和值域，否则自动选择缺少约束。",
            ],
            [
                "数字表配置重点",
                "偏重调二值化、极性、某个 OCR 后端。",
                "优先框准 ROI，设置 `meter_type=digital`、位数、小数位、合理值范围。",
                "先把读数语义配置正确，再看是否需要定向后端。",
            ],
            [
                "小数点处理",
                "容易把 OCR 原始字符和工程值混在一起调整。",
                "OCR 只读屏幕字符，最终仍由 `digital_decimal_places`、`digital_scale`、`digital_offset` 换算。",
                "读到 `8` 但现场值应为 `0.8` 时，不要改 OCR，应改小数位或倍率。",
            ],
            [
                "指针表中心点",
                "全图坐标和 ROI 内坐标混用后容易大幅偏差。",
                "后端可自动识别全图坐标并换算；明显错误时保护性回退 ROI 中心。",
                "仍建议现场尽量按 ROI 内视觉中心校准，不能完全依赖自动保护。",
            ],
            [
                "指针表后端",
                "多使用旧的最远点方式，容易受边框、反光、同色噪点影响。",
                "推荐使用 `line_pointer`，结合 HSV 和角度范围过滤。",
                "稳定性更好，但 ROI、颜色和中心点仍要配置准确。",
            ],
            [
                "模板数量",
                "每种仪表都倾向做一个模板，现场选择负担较重。",
                "普通数字表使用通用 `auto_profile` 模板；特殊控制器才使用专用模板。",
                "减少模板数量，避免现场人员在大量模板中误选。",
            ],
        ],
    )

    _add_heading(doc, "三、现场推荐配置顺序")
    _add_numbers(
        doc,
        [
            "先确认相机画面稳定：仪表区域无遮挡、不过曝、不严重反光，画面不要频繁抖动。",
            "为每个目标单独画 ROI：数字表只框数字显示窗，指针表框完整表盘，开关框住旋钮或拨杆，指示灯框住灯珠主体。",
            "选择 ROI 类型：数字表和指针表都属于仪表 ROI，但 `meter_type` 必须分别设置为 `digital` 或 `analog`。",
            "先完成基础参数：名称、量程、上下限、单位、报警阈值，避免后续识别正确但报警逻辑错误。",
            "数字表按本说明第五节配置；指针表按第六节配置；开关和指示灯按第七节配置。",
            "每个 ROI 连续观察 30 秒，确认实时值、诊断提示和报警状态。",
            "记录最终配置和截图；失败项必须回传原图、ROI 截图、人工读数、系统读数和诊断提示。",
        ],
    )

    _add_heading(doc, "四、ROI 框选规则")
    _add_table(
        doc,
        ["对象", "正确框法", "不要这样框", "原因"],
        [
            ["数字表", "只框住数字显示窗，尽量贴近数字边界，保留少量上下左右空白。", "把单位、标签、边框、反光玻璃大面积框进去。", "杂物会干扰分割和自动后端选择。"],
            ["红色温控器字符窗", "按模板要求分别框状态区、数值区、单位区，或使用专用整体模板。", "把整块控制器面板当一个普通数字表。", "状态字形、单位字形和数值字符不是同一种识别任务。"],
            ["指针表", "框完整表盘，包含中心点、刻度、指针有效运动区域。", "只框指针尖端，或把大量周边管线/标签框进去。", "中心点和角度映射需要完整表盘信息。"],
            ["开关", "框住旋钮/拨杆主体和可判断角度的位置标记。", "只框文字标签或只框很小一块旋钮边缘。", "系统需要角度或位置特征判断 auto/manual 等状态。"],
            ["指示灯", "框住灯珠主体，可包含少量灯罩边缘。", "把旁边文字、其他灯、强反光一起框进去。", "亮灭判断依赖 ROI 内亮度和颜色稳定性。"],
        ],
    )

    _add_heading(doc, "五、数字表配置测试说明")
    _add_heading(doc, "5.1 推荐默认配置", level=2)
    _add_table(
        doc,
        ["配置项", "推荐值/填写方式", "说明"],
        [
            ["meter_type", "digital", "必须选择数字表。"],
            ["ocr_backend", "auto_profile", "普通 LCD/LED 数字表默认使用；不要一开始手工选具体后端。"],
            ["digital_polarity", "auto", "先自动判断亮字/暗字；不稳定时再试 bright 或 dark。"],
            ["digit_count 或位数范围", "按现场显示位数填写", "例如 3 位、4 位、5 位；不确定时填最小/最大位数。"],
            ["digital_decimal_places", "按表意填写", "屏幕无小数点但实际有小数时使用；屏幕自带小数点通常填 0。"],
            ["digital_scale / digital_offset", "默认 1 / 0，有工程换算再改", "不要用 OCR 后端去解决倍率问题。"],
            ["value_range", "填写合理上下限", "例如电压 0-500V、压力 0-2.5MPa，用于过滤明显错误值。"],
            ["ocr_min_confidence", "0.75 起步", "阈值太低容易采纳错数；阈值太高可能拒识。"],
        ],
    )

    _add_heading(doc, "5.2 数字表测试步骤", level=2)
    _add_numbers(
        doc,
        [
            "进入相机详情页，打开对应数字表 ROI。",
            "确认 ROI 只包含数字显示窗，不包含多余文字、单位、边框和强反光区域。",
            "设置 `meter_type=digital`、`ocr_backend=auto_profile`、`digital_polarity=auto`。",
            "填写位数、小数位和值域。先不要改具体 OCR 后端。",
            "观察实时结果 30 秒，记录显示值、raw_text、实际命中的 `ocr_backend` 和置信度。",
            "与人工读数对照。如果稳定且误差在允许范围内，保留当前配置。",
            "如果不稳定，先检查 ROI 和小数位，再检查极性，最后才按显示类型定向切换后端。",
        ],
    )

    _add_heading(doc, "5.3 数字表避坑清单", level=2)
    _add_bullets(
        doc,
        [
            "不要把 `auto_profile` 当成万能修复。ROI 框错、位数错、小数位错、值域缺失时，自动后端也可能选错。",
            "不要把单位字符、标签文字、红色状态字一起框进普通数字表 ROI。",
            "不要因为读数差 10 倍或 100 倍就换 OCR 后端。先检查 `digital_decimal_places`、`digital_scale`。",
            "不要把屏幕上的小数点和系统补小数位重复计算。屏幕自带小数点时，通常 `digital_decimal_places=0`。",
            "不要在 1-2 帧正确后就判定通过。必须连续观察至少 30 秒。",
            "不要把温控器红色字符窗强行用普通 `auto_profile` 修。温控器优先使用 `red_led_controller_window_v1` 或对应模板。",
            "如果诊断提示 `未采用: 低于阈值`，这是保护机制，不是故障；需要结合当前值来源判断。",
        ],
    )

    _add_heading(doc, "六、指针表配置测试说明")
    _add_heading(doc, "6.1 推荐默认配置", level=2)
    _add_table(
        doc,
        ["配置项", "推荐值/填写方式", "说明"],
        [
            ["meter_type", "analog", "必须选择指针表。"],
            ["pointer_backend", "line_pointer", "新推荐后端，优先使用。"],
            ["center_x / center_y", "表盘中心点", "尽量按 ROI 内表盘中心配置；系统可兼容全图坐标，但现场仍要尽量准确。"],
            ["angle_min / angle_max", "最小/最大刻度角度", "对应量程最小值和最大值。"],
            ["value_min / value_max", "表盘量程", "例如 0-2.5MPa、0-500V。"],
            ["needle_hsv_lower / upper", "匹配真实指针颜色", "用于排除边框、文字、反光和同色噪点。"],
            ["angle_calibration_points", "可选，3 点以上更稳", "适合非线性表盘或角度难估的现场表盘。"],
        ],
    )

    _add_heading(doc, "6.2 指针表测试步骤", level=2)
    _add_numbers(
        doc,
        [
            "ROI 框完整表盘，不要只框指针局部。",
            "设置 `meter_type=analog`，推荐 `pointer_backend=line_pointer`。",
            "校准中心点。如果诊断提示中心点来自自动回退，说明原配置可能不可靠，建议现场重新点中心。",
            "配置角度范围和量程，确认最小刻度、最大刻度和读数方向一致。",
            "调整指针 HSV，使识别结果只跟随真实指针，不跟随边框、文字或反光。",
            "观察低位、中位、高位至少三种状态。如果条件允许，人工改变压力/电流/电压后验证。",
            "如果线性映射误差较大，记录 3 个以上刻度点，改用 `angle_calibration_points`。",
        ],
    )

    _add_heading(doc, "6.3 指针表避坑清单", level=2)
    _add_bullets(
        doc,
        [
            "不要把全图坐标和 ROI 坐标混着填。系统有保护，但不能替代正确配置。",
            "不要只靠中心点自动回退通过测试；回退只是防止大错，正式配置应校准真实中心。",
            "不要把金属边框、玻璃反光、蓝色/红色标签当作指针颜色。",
            "不要只测当前一个指针位置。至少验证低、中、高三个位置，否则量程映射可能隐藏错误。",
            "角度方向反了时，不要改报警阈值绕过去，应修正角度范围或刻度点。",
            "非线性表盘不要强行用两个角度点硬拟合，优先使用多点标定。",
        ],
    )

    _add_heading(doc, "七、开关与指示灯配置测试说明")
    _add_table(
        doc,
        ["对象", "配置重点", "测试办法", "常见问题"],
        [
            ["开关位置", "ROI 框住旋钮/拨杆主体；状态标签要与现场定义一致。", "分别验证 auto、manual 或 on、off 等状态，观察 30 秒。", "只框文字标签会导致无法判断真实位置；旋钮角度边界状态要人工确认。"],
            ["指示灯亮灭", "ROI 框住单个灯珠；避免把旁边灯和文字框进去。", "分别测试亮、灭、闪烁；确认颜色和亮度变化稳定。", "强反光可能被误判为亮；多个灯太近时必须拆成多个 ROI。"],
            ["报警联动", "每个 ROI 设置正确报警规则和恢复条件。", "人工触发一次报警，再恢复一次，检查报警列表。", "识别值正确但报警规则配置错，也会导致现场验收失败。"],
        ],
    )

    _add_heading(doc, "八、失败时的排查顺序")
    _add_numbers(
        doc,
        [
            "先看 ROI：是否框错、过大、过小、包含无关文字/单位/反光。",
            "再看类型：`meter_type` 是否选错，数字表和指针表不要混用。",
            "再看语义：位数、小数位、倍率、量程和值域是否符合现场表意。",
            "再看诊断：OCR 是否被采用、实际命中的 `ocr_backend` 是什么、置信度是多少。",
            "再看稳定性：连续 30 秒是否跳变，是否出现暂用上一可信值。",
            "最后才换后端或模板。换后端前必须保留失败截图和配置。",
        ],
    )

    _add_heading(doc, "九、现场通过标准")
    _add_table(
        doc,
        ["类别", "通过标准"],
        [
            ["数字表", "连续 30 秒读数稳定；与人工读数误差在现场允许范围内；实际命中后端可在诊断中看到。"],
            ["指针表", "低、中、高三个位置均正确；无明显跳零、跳满量程；报警阈值触发和恢复正常。"],
            ["开关", "每个现场状态均可正确识别，边界位置有人工确认。"],
            ["指示灯", "亮、灭、闪烁状态可区分；无明显反光误判。"],
            ["记录", "每个 ROI 有截图、人工值、系统值、配置和诊断提示。"],
        ],
    )

    _add_heading(doc, "十、现场必须回传的材料")
    _add_bullets(
        doc,
        [
            "安装包文件名和版本号。",
            "相机名称、ROI 名称、ROI 类型和现场设备名称。",
            "原始画面截图一张，ROI 设置页截图一张，实时识别结果截图一张。",
            "人工读数、系统读数、单位、允许误差。",
            "数字表需回传 `ocr_backend`、raw_text、置信度和是否采用 OCR。",
            "指针表需回传中心点、角度范围、量程、指针颜色配置和诊断提示。",
            "失败项不要只描述“识别不准”，必须提供截图和当时配置。",
        ],
    )

    _add_heading(doc, "十一、推荐现场记录表")
    _add_table(
        doc,
        ["相机/ROI", "类型", "人工值/状态", "系统值/状态", "关键配置", "诊断提示", "结论"],
        [
            ["", "数字表/指针表/开关/指示灯", "", "", "ROI、位数、小数位、后端或中心点", "ocr_backend、置信度、稳定提示", "通过/需复核"],
            ["", "数字表/指针表/开关/指示灯", "", "", "ROI、位数、小数位、后端或中心点", "ocr_backend、置信度、稳定提示", "通过/需复核"],
            ["", "数字表/指针表/开关/指示灯", "", "", "ROI、位数、小数位、后端或中心点", "ocr_backend、置信度、稳定提示", "通过/需复核"],
            ["", "数字表/指针表/开关/指示灯", "", "", "ROI、位数、小数位、后端或中心点", "ocr_backend、置信度、稳定提示", "通过/需复核"],
        ],
    )

    _add_heading(doc, "十二、离线回放命令")
    _add_paragraph(doc, "现场 5 张样本专项回放，用于确认本次包的最低识别基线：")
    _add_code(doc, r"python .\runtime\scripts\replay_roi_samples.py --manifest .\runtime\samples\field-roi\site-field5-20260601\manifest.json --output-dir .\runtime\logs\roi-sample-replay-site-field5")
    _add_paragraph(doc, "全量样本回放，用于检查基础 ROI 类型覆盖：")
    _add_code(doc, r"python .\runtime\scripts\replay_roi_samples.py --manifest .\runtime\samples\field-roi\manifest.json --output-dir .\runtime\logs\roi-sample-replay")

    output_path = docs_root / DOC_NAME
    doc.save(output_path)
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate detailed field meter configuration test guide.")
    parser.add_argument("--project-root", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args()

    output_path = build_document(Path(args.project_root).resolve())
    print(json.dumps({"docx": str(output_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
