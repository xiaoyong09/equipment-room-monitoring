from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from PIL import Image
from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_DATE = "2026-06-15"
DOC_STEM = f"第二届全国物业AI应用竞赛预赛路演参考稿-{DOC_DATE}"


@dataclass(frozen=True)
class ScreenshotSpec:
    source_name: str
    output_name: str
    crop_box: tuple[int, int, int, int] | None
    caption: str


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCS_ROOT = PROJECT_ROOT / "docs"
ASSETS_ROOT = DOCS_ROOT / "competition-roadshow-assets"
SOURCE_SCREENSHOT_ROOT = PROJECT_ROOT / ".pytest_tmp" / "field-feedback-2026-05-09" / "media"

OUTPUT_MD = DOCS_ROOT / f"{DOC_STEM}.md"
OUTPUT_DOCX = DOCS_ROOT / f"{DOC_STEM}.docx"

SCREENSHOTS = [
    ScreenshotSpec(
        source_name="image2.png",
        output_name="01-camera-list.png",
        crop_box=(0, 0, 772, 205),
        caption="图1 摄像头管理页：支持按机房、风险类型、识别任务统一管理摄像机，并可一键启动/停止分析。"
    ),
    ScreenshotSpec(
        source_name="image4.png",
        output_name="02-water-leak-roi.png",
        crop_box=(0, 70, 2500, 980),
        caption="图2 摄像头详情页：针对积水风险可直接在画面上配置 ROI，并在同页查看相机信息与场景模板。"
    ),
    ScreenshotSpec(
        source_name="image12.png",
        output_name="03-meter-indicator-runtime.png",
        crop_box=(0, 0, 2500, 1180),
        caption="图3 多 ROI 识别页：同一柜体画面中可同时配置仪表、指示灯等多个识别目标，并在 ROI Runtime 中查看实时结果。"
    ),
    ScreenshotSpec(
        source_name="image5.png",
        output_name="04-alarm-detail.png",
        crop_box=None,
        caption="图4 报警详情页：报警信息、现场截图、工单与通知记录集中展示，便于值守人员闭环处置。"
    ),
]


def set_page_style(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.start_type = WD_SECTION_START.NEW_PAGE

    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    style.font.size = Pt(10.5)


def set_run_font(run, *, size: float = 10.5, bold: bool = False, color: str | None = None) -> None:
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_title(doc: Document, title: str, subtitle: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(title)
    set_run_font(run, size=20, bold=True, color="163B5C")

    subtitle_paragraph = doc.add_paragraph()
    subtitle_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_paragraph.paragraph_format.space_after = Pt(10)
    subtitle_run = subtitle_paragraph.add_run(subtitle)
    set_run_font(subtitle_run, size=10.5, color="666666")


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.space_before = Pt(10 if level == 1 else 6)
    paragraph.paragraph_format.space_after = Pt(4)
    for run in paragraph.runs:
        set_run_font(run, size=15 if level == 1 else 12.5, bold=True, color="163B5C")


def add_paragraph(doc: Document, text: str, *, center: bool = False, color: str | None = None, bold: bool = False) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.2
    run = paragraph.add_run(text)
    set_run_font(run, size=10.5, color=color, bold=bold)


def add_bullets(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.paragraph_format.line_spacing = 1.15
        run = paragraph.add_run(item)
        set_run_font(run, size=10.2)


def add_numbers(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.paragraph_format.line_spacing = 1.15
        run = paragraph.add_run(item)
        set_run_font(run, size=10.2)


def set_cell_text(cell, text: object, *, bold: bool = False, fill: str | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.08
    run = paragraph.add_run(str(text))
    set_run_font(run, size=9.4, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        tc_pr = cell._tc.get_or_add_tcPr()
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), fill)
        tc_pr.append(shading)


def add_table(doc: Document, headers: list[str], rows: list[list[object]]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for idx, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[idx], header, bold=True, fill="D9EAF7")
    for row in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            set_cell_text(cells[idx], value)
    doc.add_paragraph("")


def add_callout(doc: Document, text: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    cell = table.rows[0].cells[0]
    set_cell_text(cell, text, fill="EEF6FF")
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if paragraph.runs:
        set_run_font(paragraph.runs[0], size=10.2, color="1D4ED8")
    doc.add_paragraph("")


def add_picture_with_caption(doc: Document, image_path: Path, caption: str, *, width_in_inches: float = 6.2) -> None:
    doc.add_picture(str(image_path), width=Inches(width_in_inches))
    last_paragraph = doc.paragraphs[-1]
    last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    caption_paragraph = doc.add_paragraph()
    caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_paragraph.paragraph_format.space_after = Pt(8)
    run = caption_paragraph.add_run(caption)
    set_run_font(run, size=9.3, color="666666")


def export_clean_screenshots() -> list[tuple[Path, str]]:
    ASSETS_ROOT.mkdir(parents=True, exist_ok=True)
    exported: list[tuple[Path, str]] = []
    for spec in SCREENSHOTS:
        source_path = SOURCE_SCREENSHOT_ROOT / spec.source_name
        target_path = ASSETS_ROOT / spec.output_name
        with Image.open(source_path) as image:
            working = image.copy()
            if spec.crop_box is not None:
                working = working.crop(spec.crop_box)
            working.save(target_path)
        exported.append((target_path, spec.caption))
    return exported


def build_markdown() -> str:
    sections = [
        f"# 第二届全国物业AI应用竞赛预赛路演参考稿",
        "",
        f"版本日期：{DOC_DATE}",
        "",
        "## 一、为什么物业设备房安全管理一定要做 AI",
        "",
        "物业设备房长期处于“设备关键、空间隐蔽、巡检频次有限、责任链条长”的典型矛盾中。配电房、水泵房、消防泵房、空调机房、弱电间一旦出现漏水、烟雾、火情、电气柜状态异常或仪表读数异常，往往会直接影响供水、供电、消防、空调和电梯等核心保障系统。传统做法主要依赖人工巡检、纸质记录、电话上报和经验判断，存在四个突出痛点：",
        "",
        "- 第一，巡检结果依赖人，连续值守难、夜间盲区多、异常发现滞后。",
        "- 第二，设备房内的状态往往不是“有/无”这么简单，而是仪表、指示灯、开关档位、环境变化共同构成的复合风险。",
        "- 第三，很多异常在早期是弱信号，例如轻微渗水、局部烟雾、指示灯闪烁、表计缓慢偏离，人工很容易漏看。",
        "- 第四，发现问题后还要经历上报、分派、确认、处置、复核多个环节，闭环速度慢。",
        "",
        "## 二、市面上 AI 落地物业场景为什么普遍不容易",
        "",
        "从行业实践看，物业公司并不是不愿意用 AI，而是很多方案在“真实运营成本”和“持续可用性”上过不了关：",
        "",
        "- 一类难点是数据难。设备房环境复杂、柜型众多、仪表规格不统一、灯色和开关结构差异大，训练样本采集成本高。",
        "- 一类难点是泛化难。实验室里准确，到了现场会受到反光、污渍、遮挡、角度、光照、镜头脏污、摄像机抖动等影响。",
        "- 一类难点是运维难。设备更换、机房改造、摄像机移位后，模型和阈值往往要跟着调整。",
        "- 一类难点是成本难。若把每路摄像机持续送入云端大模型做多模态识别，推理费用、带宽费用、时延和隐私合规成本都会快速放大，很多物业项目在试点后会因为长期运营费用过高而止步。",
        "",
        "因此，真正适合物业设备房的路线，不应是“全天候重度依赖大模型”，而应是“小模型/规则/ROI 精准识别打底，大模型在复盘、报表、知识辅助等低频高价值环节增效”。本项目采取的正是这条更可落地的路线。",
        "",
        "## 三、本项目的定位与整体思路",
        "",
        "本项目面向物业设备房安全管理，核心目标不是做一个“炫技型 AI 平台”，而是做一个真正能让现场值守人员、工程主管、项目经理都敢用、会用、用得起的系统。整体思路可以概括为四句话：",
        "",
        "1. 用固定摄像机把设备房关键画面持续在线化。",
        "2. 用 ROI 方式把环境、仪表、指示灯、开关状态等关键点位结构化识别。",
        "3. 用报警、工单、值守大屏、消息推送把识别结果转化为可执行动作。",
        "4. 用样本采集、标注、数据集导出、模型注册和试点/正式切换形成持续优化闭环。",
        "",
        "## 四、项目整体功能总览",
        "",
        "- 监控面板：展示待处理报警、报警类型、最近报警、积水验收等总体态势。",
        "- 摄像头管理：按机房、风险类型、识别任务统一管理，支持批量启动/停止分析。",
        "- 摄像头详情：在单页内完成最新画面查看、ROI 配置、运行结果查看、场景模板管理、报警规则设置。",
        "- 环境识别：支持火灾、烟雾、积水等场景识别，适合设备房常见环境风险。",
        "- 仪表识别：支持模拟指针表、数字表等识别逻辑，重点覆盖设备房电流、电压、压力等关键表计。",
        "- 指示灯识别：可判断亮、灭、闪烁等状态，用于运行、故障、报警等指示信号识别。",
        "- 开关状态识别：可识别自动/手动、开/关等档位状态，用于控制柜状态监管。",
        "- 报警闭环：报警详情页集中展示现场截图、处置记录、工单信息与通知记录。",
        "- 微信侧推送：当前项目已支持通过 Webhook 向责任人推送告警，可对接企业微信/微信机器人/消息中台实现微信侧触达；系统中已预留微信 OpenID 与模板消息字段，便于后续切换更原生的微信链路。",
        "- 值守大屏：支持面向值守人员的轮播大屏与优先级显示。",
        "- 声纹监测：支持音频流异常监测、离线样本验证与声纹模型训练。",
        "- 样本标注与模型管理：支持样本入队、标注复核、导出 YOLO 数据集，并支持视觉模型试点/正式切换与回滚。",
        "",
        "## 五、重点模块与截图说明",
        "",
        "### 5.1 摄像头管理：先把“看得见、管得住”做扎实",
        "",
        "该页面用于统一纳管摄像机资源，包括机房归属、风险类型、状态、在线情况和一键分析启停。对于物业场景来说，这一页的价值在于把原本分散的监控点位纳入同一个业务界面，既方便工程主管管理，也方便值守人员快速定位异常点位。",
        "",
        "### 5.2 环境识别：积水、火灾、烟雾等风险可以结构化识别",
        "",
        "环境识别并不是简单“看画面”，而是基于画面中的关键区域配置 ROI。以积水为例，系统允许针对容易积水的地面区域单独设定 ROI 与基线，避免把整幅画面都当作识别对象，从而降低误报率并提高现场可解释性。",
        "",
        "### 5.3 仪表、指示灯、开关状态识别：把设备房最核心的状态做成结构化数据",
        "",
        "这部分是项目最具差异化的能力之一。对于一个控制柜或设备面板，系统不是只做“看见”，而是能把仪表值、指示灯状态、开关档位拆成多个 ROI 进行并行识别。这样做有两个价值：一是更接近现场工程人员的判断逻辑；二是便于制定差异化报警规则，例如某个表计超上限报警、某个指示灯亮起报警、某个开关不在自动档报警。",
        "",
        "### 5.4 报警详情与闭环：让识别结果真正变成处置动作",
        "",
        "很多 AI 项目止步于“识别对了”，但物业现场真正需要的是“发现后有人管、有人接、能追踪”。本项目在报警详情中集中展示报警信息、现场截图、工单信息和通知记录，更贴近真实运维闭环。",
        "",
        "## 六、项目价值总结",
        "",
        "- 对现场值守人员：减少盲巡，提升异常发现速度。",
        "- 对工程主管：把环境、设备、工单和通知串起来，便于统一管理。",
        "- 对项目经营：比起持续调用大模型做全天候视频理解，这套方案的持续运营成本更可控，更适合物业行业大规模复制。",
        "- 对后续竞赛路演：项目不只是“识别功能堆砌”，而是包含识别、报警、推送、闭环和持续优化的完整产品链条。",
        "",
        "## 七、后续研发完善建议",
        "",
        "建议把后续研发分成四个层次推进：",
        "",
        "- 第一层，继续做视觉识别精细化：补更多控制柜模板、更多表型库、更多灯色与开关结构适配。",
        "- 第二层，补齐原生微信/企业微信链路：在现有 Webhook 基础上，完成更直接的微信模板消息、责任人绑定与回执追踪。",
        "- 第三层，增强模型闭环：把样本采集、标注、导出、训练、注册、试点切换进一步打通，形成更完整的 YOLO 迭代闭环。",
        "- 第四层，引入大模型做“低频高价值增强”：例如自动生成巡检日报、报警复盘摘要、整改建议和管理层汇报材料，而不是直接承担全天候视频主识别，从而控制运营成本。",
        "",
        "## 八、建议的路演收口话术",
        "",
        "如果在台上做总结，建议用一句话收口：",
        "",
        "“我们不是把 AI 当成概念搬进物业，而是把物业最难做的设备房安全管理，拆成了能落地、能值守、能闭环、能持续优化的一套系统。”",
        "",
    ]
    return "\n".join(sections) + "\n"


def generate_markdown() -> Path:
    DOCS_ROOT.mkdir(parents=True, exist_ok=True)
    content = build_markdown()
    OUTPUT_MD.write_text(content, encoding="utf-8")
    return OUTPUT_MD


def generate_docx(screenshot_assets: list[tuple[Path, str]]) -> Path:
    doc = Document()
    set_page_style(doc)

    add_title(
        doc,
        "第二届全国物业 AI 应用竞赛预赛路演参考稿",
        "主题：面向物业设备房安全管理的低成本、可闭环 AI 监控系统"
    )
    add_callout(
        doc,
        "建议路演主线：先讲行业痛点与 AI 落地难点，再讲本项目为何选择“固定摄像机 + ROI 精准识别 + 报警闭环 + 模型持续优化”的路线，最后展示截图与后续研发规划。"
    )

    add_heading(doc, "一、物业设备房安全管理的痛点与难点")
    add_bullets(
        doc,
        [
            "设备房承担供电、供水、消防、空调、电梯等关键保障职能，但位置隐蔽、分散、人工巡检频率有限。",
            "真正危险的状态往往不是单一异常，而是环境变化、表计偏离、灯光状态、开关档位等多个弱信号叠加。",
            "夜间、节假日和值守薄弱时段最容易出问题，传统人工方式很难做到持续、稳定、低延迟发现。",
            "异常发现之后，还要经历上报、派单、确认、处置、复核多个环节，闭环效率直接决定损失大小。"
        ]
    )

    add_heading(doc, "二、市面上 AI 技术落地的实际困难")
    add_bullets(
        doc,
        [
            "设备房环境差异大，样本采集成本高，模型很难一次训练后到处通用。",
            "现场容易受到反光、遮挡、视角、污渍、摄像头抖动和设备更新的影响，导致误报和漏报。",
            "如果直接用云端大模型持续理解多路视频，推理费、带宽费、响应时延和隐私合规成本都会显著上升。",
            "很多物业企业不是不认可大模型，而是担心长期运营成本不可控，项目试点后无法规模复制。"
        ]
    )
    add_paragraph(
        doc,
        "本项目的策略不是让大模型全天候盯每一路视频，而是让 ROI 精准识别、小模型与规则引擎承担一线识别，再把大模型更多用于复盘、总结、报表和知识辅助，从而兼顾效果与成本。",
        color="1D4ED8"
    )

    add_heading(doc, "三、本项目的整体定位与核心功能")
    add_table(
        doc,
        ["能力模块", "当前项目已具备的能力", "对现场的直接价值"],
        [
            ["监控总览", "待处理报警、报警类型、最近报警、积水验收态势", "让项目经理和工程主管先看到整体风险面"],
            ["摄像头管理", "统一纳管摄像头并控制分析启停", "把分散点位纳入统一调度界面"],
            ["摄像头详情", "最新快照、ROI 配置、运行结果、场景模板、报警规则", "核心识别工作都在单页完成"],
            ["环境识别", "火灾、烟雾、积水等识别", "对机房环境风险形成持续预警"],
            ["设备识别", "仪表、指示灯、开关状态识别", "把设备运行状态转成结构化数据"],
            ["报警闭环", "报警详情、工单、通知记录、处置动作", "把发现问题变成真正处置"],
            ["消息推送", "支持 Webhook 投递并可对接企业微信/微信链路", "把报警送到对应责任人手机侧"],
            ["值守大屏", "面向值守人员的轮播大屏", "提升现场值守可视化能力"],
            ["样本与模型", "样本采集、标注复核、YOLO 数据集导出、模型试点/正式切换与回滚", "形成持续优化闭环"]
        ]
    )

    add_heading(doc, "四、为什么这套方案更适合物业行业")
    add_numbers(
        doc,
        [
            "它不是只讲识别准确率，而是把识别、报警、推送、闭环和持续优化连接成业务链。",
            "它更符合物业设备房的真实场景：固定机位、关键点位明确、需要长期低成本运行。",
            "它避免把大模型当成高频主识别引擎，从源头上控制长期运营成本。",
            "它允许项目先从单机位、单机房、单场景试点，再逐步扩展到多机房、多项目复制。"
        ]
    )

    add_heading(doc, "五、截图说明：项目关键功能模块")
    add_heading(doc, "5.1 摄像头管理", level=2)
    add_paragraph(
        doc,
        "摄像头管理页承担的是“资产纳管 + 风险纳管 + 分析控制”三项任务。对于物业项目来说，它不只是一个摄像头列表，而是把设备房关键观察点统一编入业务系统。"
    )
    add_picture_with_caption(doc, screenshot_assets[0][0], screenshot_assets[0][1])
    add_bullets(
        doc,
        [
            "支持按机房、风险类型、识别任务查看与管理。",
            "支持批量启动/停止分析，便于试点机房快速上线。",
            "后续可与设备台账、机房台账进一步联动，形成“看得见、管得住、查得到”的基础底座。"
        ]
    )

    add_heading(doc, "5.2 摄像机 AI 识别：环境识别", level=2)
    add_paragraph(
        doc,
        "环境识别的价值，在于把原本依靠人眼判断的漏水、烟雾、火情等风险点变成结构化监测对象。以积水为例，系统并非把整幅画面都拿来识别，而是针对容易积水的区域配置专属 ROI 与基线。"
    )
    add_picture_with_caption(doc, screenshot_assets[1][0], screenshot_assets[1][1])
    add_bullets(
        doc,
        [
            "ROI 思路更贴近设备房场景，能降低背景干扰带来的误报。",
            "积水可结合基线采集、汇总与验收报告形成现场交付闭环。",
            "同类方法也适用于火灾、烟雾等环境风险的重点区域监测。"
        ]
    )

    add_heading(doc, "5.3 摄像机 AI 识别：仪表、指示灯、开关状态", level=2)
    add_paragraph(
        doc,
        "这是本项目最有竞争力的模块之一。它解决的不是“看一张图”，而是“从同一控制柜画面中拆出多个业务状态”。同一画面内，系统可以并行配置多个表计 ROI、多个指示灯 ROI 和多个开关 ROI，并为每个 ROI 单独配置报警规则。"
    )
    add_picture_with_caption(doc, screenshot_assets[2][0], screenshot_assets[2][1])
    add_bullets(
        doc,
        [
            "仪表识别适合电流、电压、压力、频率等设备房常见表计监测。",
            "指示灯识别适合运行、故障、报警、启动等信号识别。",
            "开关状态识别适合自动/手动、开/关等档位监管。",
            "ROI Runtime 实时结果页方便现场工程人员快速核验识别是否正确。"
        ]
    )

    add_heading(doc, "5.4 报警详情与处置闭环", level=2)
    add_paragraph(
        doc,
        "很多 AI 项目止步于“识别出异常”，但物业现场真正需要的是“发现后立即进入责任链条”。本项目在报警详情页中集中展示报警信息、现场截图、工单信息与通知记录，更贴近真实运维闭环。"
    )
    add_picture_with_caption(doc, screenshot_assets[3][0], screenshot_assets[3][1])
    add_bullets(
        doc,
        [
            "支持确认报警、转派、解决、忽略等处置动作。",
            "支持记录报警截图与工单信息，便于追踪处理责任与时效。",
            "当前已支持通过 Webhook 向责任人推送告警，可对接企业微信/微信机器人/消息中台，实现微信侧接警。"
        ]
    )

    add_heading(doc, "六、YOLO 训练与模型优化闭环")
    add_paragraph(
        doc,
        "在竞赛路演中，这里建议重点强调：项目并不是把模型训练完全留在系统外部，而是已经把“视觉训练前链路”和“模型上线管理”纳入系统体系。"
    )
    add_table(
        doc,
        ["环节", "当前项目能力", "路演时建议怎么讲"],
        [
            ["样本采集", "摄像头详情页可采集样本并加入标注队列", "现场问题出现后，可以立即沉淀训练样本"],
            ["标注复核", "系统内置标注工作台", "减少样本在不同工具之间来回流转"],
            ["YOLO 数据集导出", "支持导出 YOLO 风格数据集", "可直接用于后续训练环境迭代模型"],
            ["模型注册", "支持视觉模型试点/正式切换与回滚", "模型不是一次性上线，而是有灰度和回退机制"],
            ["运营侧价值", "训练前链路纳入系统，模型上线过程受控", "更适合物业项目长期运维，不会变成只会训练不会交付"]
        ]
    )
    add_callout(
        doc,
        "建议路演时如实表述：当前系统已经打通“样本采集—标注—YOLO 数据集导出—视觉模型注册—试点/正式切换”链条；正式训练可在配套训练环境中完成，后续可进一步做到更完整的一键化训练集成。"
    )

    add_heading(doc, "七、所有报警如何推送到对应人员")
    add_bullets(
        doc,
        [
            "系统支持按报警类型、机房、来源类型配置责任人和派发规则。",
            "当前交付版本的主链路是 Webhook 定向投递，可对接企业微信机器人、微信通知中台或项目现有消息通道。",
            "系统配置中已预留微信 OpenID、模板消息等字段，后续可以较平滑升级到更原生的微信送达方式。",
            "这意味着不管是环境识别报警、仪表越限报警、指示灯异常报警还是开关状态异常报警，都能进入同一责任人触达链路。"
        ]
    )

    add_heading(doc, "八、路演时建议重点强调的项目价值")
    add_bullets(
        doc,
        [
            "这是一个“能现场用”的系统，而不是停留在实验室的算法演示。",
            "它解决的是物业设备房最难数字化的状态识别问题，尤其是仪表、指示灯、开关这类传统方案难做细的点位。",
            "它没有把大模型当作高成本主识别引擎，而是走更适合行业推广的低成本可持续路线。",
            "它已经具备持续迭代能力，未来不是推倒重来，而是在现有闭环上继续增强。"
        ]
    )

    add_heading(doc, "九、后续继续研发完善的方向")
    add_table(
        doc,
        ["研发方向", "建议内容", "预期收益"],
        [
            ["视觉识别继续深耕", "补更多柜型模板、表型库、灯色与开关结构适配", "提升多项目复制能力"],
            ["微信原生化", "从 Webhook 对接升级到企业微信/微信模板消息/责任人绑定", "提升消息到人效率"],
            ["模型闭环增强", "补一键训练、评估、注册、灰度发布和回滚", "让 YOLO 迭代更工程化"],
            ["报表与复盘智能化", "引入大模型生成日报、周报、报警摘要、整改建议", "在不显著增加识别成本的前提下提升管理价值"],
            ["多项目运营能力", "多项目、多机房、多角色权限与统计看板", "为规模化商业落地打基础"]
        ]
    )

    add_heading(doc, "十、建议的收口话术")
    add_paragraph(
        doc,
        "如果需要在台上做一句话总结，建议这样表达：",
        bold=True
    )
    add_callout(
        doc,
        "我们做的不是一个单点识别工具，而是一套面向物业设备房安全管理、兼顾效果、成本和闭环能力的 AI 系统。"
    )

    OUTPUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT_DOCX)
    return OUTPUT_DOCX


def main() -> int:
    markdown_path = generate_markdown()
    screenshot_assets = export_clean_screenshots()
    docx_path = generate_docx(screenshot_assets)
    result = {
        "markdown": str(markdown_path),
        "docx": str(docx_path),
        "assets": [str(path) for path, _ in screenshot_assets],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
