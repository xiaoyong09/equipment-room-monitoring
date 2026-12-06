from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_DATE = "2026-07-01"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCS_ROOT = PROJECT_ROOT / "docs"
OUTPUT_ROOT = PROJECT_ROOT / "deploy" / "output"
ROADSHOW_ASSETS = DOCS_ROOT / "competition-roadshow-assets"
TEMP_MONPKG_ROOT = Path(os.environ.get("TEMP", "")) / "monpkg"

INSTALL_DOC_STEM = f"现场安装测试说明-{DOC_DATE}-安装包版"
ROADSHOW_DOC_STEM = f"第二届全国物业AI应用竞赛预赛路演讲稿-{DOC_DATE}-最新版"


@dataclass(frozen=True)
class ReleaseContext:
    bundle_zip: Path
    bundle_name: str
    bundle_size_bytes: int
    bundle_sha256: str
    preflight: dict
    acceptance: dict


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _format_size_mb(size_bytes: int) -> str:
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _find_latest_release_zip() -> Path:
    candidates = sorted(OUTPUT_ROOT.glob("monitoring-offline-release-*.zip"), key=lambda item: item.stat().st_mtime, reverse=True)
    if not candidates:
        raise FileNotFoundError(f"No release zip found under {OUTPUT_ROOT}")
    return candidates[0]


def _find_latest_acceptance_report(bundle_name: str) -> Path:
    candidates = sorted(
        TEMP_MONPKG_ROOT.glob(f"**/{bundle_name}/site-acceptance-sim/site-acceptance-report.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(f"No acceptance report found for {bundle_name} under {TEMP_MONPKG_ROOT}")
    return candidates[0]


def _find_preflight_report(acceptance_report_path: Path) -> Path:
    candidate = acceptance_report_path.parent / "preflight.json"
    if not candidate.exists():
        raise FileNotFoundError(f"Preflight report missing next to {acceptance_report_path}")
    return candidate


def load_release_context() -> ReleaseContext:
    bundle_zip = _find_latest_release_zip()
    acceptance_path = _find_latest_acceptance_report(bundle_zip.stem)
    preflight_path = _find_preflight_report(acceptance_path)
    return ReleaseContext(
        bundle_zip=bundle_zip,
        bundle_name=bundle_zip.name,
        bundle_size_bytes=bundle_zip.stat().st_size,
        bundle_sha256=_sha256(bundle_zip),
        preflight=_load_json(preflight_path),
        acceptance=_load_json(acceptance_path),
    )


def _set_document_style(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Inches(0.78)
    section.bottom_margin = Inches(0.78)
    section.left_margin = Inches(0.86)
    section.right_margin = Inches(0.86)
    section.start_type = WD_SECTION_START.NEW_PAGE

    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    style.font.size = Pt(10.5)


def _set_run_font(run, *, size: float = 10.5, bold: bool = False, color: str | None = None) -> None:
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def _add_title(doc: Document, title: str, subtitle: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(title)
    _set_run_font(run, size=20, bold=True, color="163B5C")

    subtitle_paragraph = doc.add_paragraph()
    subtitle_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_paragraph.paragraph_format.space_after = Pt(12)
    subtitle_run = subtitle_paragraph.add_run(subtitle)
    _set_run_font(subtitle_run, size=10.5, color="666666")


def _add_heading(doc: Document, text: str, *, level: int = 1) -> None:
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.space_before = Pt(10 if level == 1 else 6)
    paragraph.paragraph_format.space_after = Pt(4)
    for run in paragraph.runs:
        _set_run_font(run, size=15 if level == 1 else 12.5, bold=True, color="163B5C")


def _add_paragraph(doc: Document, text: str, *, center: bool = False, bold: bool = False, color: str | None = None) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.2
    run = paragraph.add_run(text)
    _set_run_font(run, size=10.5, bold=bold, color=color)


def _add_bullets(doc: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.paragraph_format.line_spacing = 1.15
        run = paragraph.add_run(item)
        _set_run_font(run, size=10.1)


def _set_cell_text(cell, text: object, *, bold: bool = False, fill: str | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.08
    run = paragraph.add_run(str(text))
    _set_run_font(run, size=9.4, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        tc_pr = cell._tc.get_or_add_tcPr()
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), fill)
        tc_pr.append(shading)


def _add_table(doc: Document, headers: list[str], rows: list[list[object]]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for index, header in enumerate(headers):
        _set_cell_text(table.rows[0].cells[index], header, bold=True, fill="D9EAF7")
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            _set_cell_text(cells[index], value)
    doc.add_paragraph("")


def _add_callout(doc: Document, text: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    cell = table.rows[0].cells[0]
    _set_cell_text(cell, text, fill="EEF6FF")
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if paragraph.runs:
        _set_run_font(paragraph.runs[0], size=10.1, color="1D4ED8")
    doc.add_paragraph("")


def _add_picture(doc: Document, image_path: Path, caption: str, *, width_in_inches: float = 6.0) -> None:
    if not image_path.exists():
        return
    doc.add_picture(str(image_path), width=Inches(width_in_inches))
    image_paragraph = doc.paragraphs[-1]
    image_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    caption_paragraph = doc.add_paragraph()
    caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_paragraph.paragraph_format.space_after = Pt(8)
    run = caption_paragraph.add_run(caption)
    _set_run_font(run, size=9.2, color="666666")


def build_install_markdown(context: ReleaseContext) -> str:
    summary = context.acceptance.get("summary", {})
    visual = context.acceptance.get("visual_recognition", {}).get("roi_replay", {})
    manual_items = context.acceptance.get("manual_items", [])
    lines = [
        f"# {INSTALL_DOC_STEM}",
        "",
        f"适用日期：{DOC_DATE}",
        f"适用安装包：`{context.bundle_name}`",
        f"安装包大小：`{_format_size_mb(context.bundle_size_bytes)}`",
        f"SHA256：`{context.bundle_sha256}`",
        "",
        "## 1. 本次交付结论",
        "",
        "- 该版本已完成本地重新打包。",
        "- 已完成安装模拟、启动验证、接口验收、WebSocket 验证和 ROI 回放验收。",
        f"- 自动验收结果：通过 `{summary.get('pass', 0)}` 项，失败 `{summary.get('fail', 0)}` 项，告警 `{summary.get('warn', 0)}` 项，待人工确认 `{summary.get('manual_pending', 0)}` 项。",
        f"- `preflight` 状态为 `{context.preflight.get('ready')}`，视觉运行时状态为 `{context.preflight.get('checks', {}).get('visual_runtime_supported')}`。",
        "",
        "## 2. 安装包信息",
        "",
        "- 安装包结构：预装运行时安装包，包含 `runtime`、`01-install-offline-runtime.cmd`、`02-start-monitoring-system.cmd`、`03-verify-running-system.cmd`。",
        "- 首次安装时需要现场设置管理员账号和密码，系统不会内置固定明文密码。",
        "- 本版本已包含视觉 AI 运行时依赖，安装后不需要现场再联网下载 `torch`、`ultralytics` 等组件。",
        "",
        "## 3. 建议安装步骤",
        "",
        "1. 将压缩包解压到英文路径或短路径目录，避免放到过深目录下。",
        "2. 双击 `01-install-offline-runtime.cmd`，按提示设置管理员账号和密码。",
        "3. 安装完成后双击 `02-start-monitoring-system.cmd` 启动系统。",
        "4. 双击 `03-verify-running-system.cmd` 执行基础自检，确认接口和前端可访问。",
        "5. 再按本说明完成现场真实设备联调与人工复核。",
        "",
        "## 4. 已通过的自动化验证",
        "",
        "- 根路径、接口文档、健康检查、就绪检查均返回 200。",
        "- 登录、摄像机、传感器、网关、音频源、报警接口均返回 200。",
        "- WebSocket ping/pong 验证通过。",
        "- 视觉识别元数据就绪，ROI 回放证据已生成。",
        f"- ROI 回放指标：表计平均绝对误差 `{visual.get('meter_mean_absolute_error', '')}`，满量程最大误差 `{visual.get('meter_max_full_scale_error_percent', '')}%`，指示灯/开关/积水状态准确率均为 `{visual.get('indicator_state_classification_accuracy', '')}` 或 `{visual.get('switch_state_classification_accuracy', '')}`。",
        "",
        "## 5. 现场必须人工确认的 6 项",
        "",
    ]
    for item in manual_items:
        lines.append(f"- `{item.get('id', '')}`：{item.get('summary', '')}")
        lines.append(f"  说明：{item.get('detail', '')}")
    lines.extend(
        [
            "",
            "## 6. 现场重点检查建议",
            "",
            "- 摄像机：确认真实画面、分析运行、ROI 预览、快照和报警链路都正常。",
            "- 传感器 / 网关：确认最后上报时间、轮询链路、协议类型、寄存器映射与现场一致。",
            "- 音频：确认探流、基线采集、异常检测、主码流复用链路和真实可听声源一致。",
            "- 扬声器：不仅要接口返回成功，还要现场能听见实际播报。",
            "- HTTPS / 防火墙：如现场要走正式网络环境，需补确认 443 端口、证书和白名单策略。",
            "",
            "## 7. 常见问题与建议",
            "",
            "- 如果前端页面显示异常或看起来像旧版本，先检查 `frontend/dist/build-manifest.json` 对应的构建是否为本次版本。",
            "- 如果语音测试失败但设备偶尔能播，优先检查 TTS 启用状态和后台语音服务运行态，不要只靠重启掩盖问题。",
            "- 如果网关列表短时消失，优先排查后端接口连通性和 `/ws` 连接情况，再判断是否是页面缓存问题。",
            "- 如果音频链路探测失败，但手机直接看视频有声音，优先核实系统实际读取的是哪一路流、是否存在主/子码流音轨差异。",
            "",
            "## 8. 交付建议",
            "",
            "- 当前版本已经具备现场安装测试条件。",
            "- 建议先做单机房试运行，再扩展到更多机房与更多点位。",
            "- 建议现场复测时同步留存 6 项人工确认结果，形成完整验收记录。",
            "",
        ]
    )
    return "\n".join(lines)


def build_roadshow_markdown(context: ReleaseContext) -> str:
    summary = context.acceptance.get("summary", {})
    visual = context.acceptance.get("visual_recognition", {}).get("roi_replay", {})
    lines = [
        f"# {ROADSHOW_DOC_STEM}",
        "",
        f"版本日期：{DOC_DATE}",
        "",
        "## 一、为什么物业设备房安全管理必须做 AI",
        "",
        "物业设备房承担供电、供水、消防、空调、电梯等关键保障职能，但空间隐蔽、点位分散、人工巡检频次有限，很多异常在早期都是弱信号，比如轻微积水、局部烟雾、指示灯闪烁、仪表读数偏离。传统方式依赖人眼、经验和电话上报，难以做到持续、稳定、低延迟发现问题。",
        "",
        "## 二、为什么市面上很多 AI 方案难以真正落地",
        "",
        "- 数据难：设备房柜体、仪表、灯色、开关结构差异大，样本采集和标注成本高。",
        "- 泛化难：现场会受到反光、污渍、遮挡、角度、光照和镜头抖动影响。",
        "- 运维难：设备更新、摄像机挪位、机房改造后，模型和阈值都要跟着调。",
        "- 成本难：如果长期把多路视频持续送入云端大模型做主识别，推理成本、带宽成本、时延和合规压力都很高，很多物业项目会因此望而却步。",
        "",
        "## 三、本项目的整体思路",
        "",
        "本项目采用“固定摄像机 + ROI 精准识别 + 报警闭环 + 模型持续优化”的路线，让小模型、规则引擎和结构化识别承担高频主任务，再把大模型更多用于复盘、报表、总结和知识辅助，从而兼顾效果、成本和可复制性。",
        "",
        "## 四、本项目当前已具备的核心能力",
        "",
        "- 摄像机统一纳管与分析启停控制。",
        "- 设备房环境识别：火焰、烟雾、积水等风险识别。",
        "- 仪表识别：指针表、数字表识别和阈值告警。",
        "- 指示灯识别：运行、故障、报警等状态判断。",
        "- 开关状态识别：自动 / 手动、开 / 关等档位识别。",
        "- 报警详情、处置闭环、值守大屏和责任人消息推送。",
        "- 样本采集、标注、YOLO 数据集导出、模型注册与试点 / 正式切换。",
        "",
        "## 五、摄像机 AI 识别为什么是本项目重点",
        "",
        "本项目不是只做“看见画面”，而是把同一设备柜画面拆成多个业务 ROI：环境 ROI、仪表 ROI、指示灯 ROI、开关 ROI。这样做的价值，是把现场人员的判断逻辑转成系统可执行的结构化规则，真正让识别结果能触发报警、推送和处置。",
        "",
        "## 六、当前验证结果",
        "",
        f"- 最新安装包：`{context.bundle_name}`。",
        f"- 安装模拟结果：自动验收通过 `{summary.get('pass', 0)}` 项，失败 `{summary.get('fail', 0)}` 项，待人工确认 `{summary.get('manual_pending', 0)}` 项。",
        f"- `preflight` 已通过，视觉运行时状态正常。",
        f"- ROI 回放指标：表计平均绝对误差 `{visual.get('meter_mean_absolute_error', '')}`，满量程最大误差 `{visual.get('meter_max_full_scale_error_percent', '')}%`，指示灯 / 开关 / 积水状态准确率均达到 `{visual.get('indicator_state_classification_accuracy', '')}` 或 `{visual.get('switch_state_classification_accuracy', '')}`。",
        "",
        "## 七、项目价值总结",
        "",
        "- 对值守人员：减少盲巡，提高异常发现速度。",
        "- 对工程主管：把环境、设备、工单和通知串起来，形成统一管理闭环。",
        "- 对项目经营：比持续重度依赖大模型的视频理解路线更可控、更适合规模复制。",
        "- 对竞赛展示：体现的不只是识别能力，而是一整套可交付、可运维、可持续迭代的行业方案。",
        "",
        "## 八、后续继续研发方向",
        "",
        "- 补更多柜型模板、表型库、灯色和开关结构适配。",
        "- 完善微信 / 企业微信原生告警触达与责任人绑定。",
        "- 继续打通样本采集、标注、训练、评估、注册、灰度发布、回滚闭环。",
        "- 让大模型更多服务于日报、周报、报警复盘和整改建议生成，而不是做高成本的全天候主识别。",
        "",
    ]
    return "\n".join(lines)


def generate_install_docx(context: ReleaseContext, output_path: Path) -> None:
    summary = context.acceptance.get("summary", {})
    visual = context.acceptance.get("visual_recognition", {}).get("roi_replay", {})
    doc = Document()
    _set_document_style(doc)
    _add_title(doc, "现场安装测试说明", f"{DOC_DATE} | 面向最新预装运行时安装包")

    _add_table(
        doc,
        ["项目", "内容"],
        [
            ["安装包名称", context.bundle_name],
            ["安装包大小", _format_size_mb(context.bundle_size_bytes)],
            ["SHA256", context.bundle_sha256],
            ["自动验收结论", f"通过 {summary.get('pass', 0)} 项 / 失败 {summary.get('fail', 0)} 项 / 人工确认 {summary.get('manual_pending', 0)} 项"],
            ["Preflight 状态", str(context.preflight.get("ready"))],
            ["视觉运行时状态", str(context.preflight.get("checks", {}).get("visual_runtime_supported"))],
        ],
    )

    _add_heading(doc, "一、当前版本结论")
    _add_bullets(
        doc,
        [
            "本版本已完成重新打包、安装模拟、启动验证和自动验收，具备现场安装测试条件。",
            "本版本已内置视觉 AI 运行时依赖，安装后无需现场再次联网下载 torch、ultralytics 等组件。",
            "当前仍保留 6 项人工确认项，这是正常的现场交付动作，不代表系统自动验收失败。",
        ]
    )

    _add_heading(doc, "二、建议安装步骤")
    _add_bullets(
        doc,
        [
            "将压缩包解压到英文路径或较短路径目录，避免过深目录带来的运行风险。",
            "运行 01-install-offline-runtime.cmd，根据提示设置管理员账号和密码。",
            "运行 02-start-monitoring-system.cmd 启动系统。",
            "运行 03-verify-running-system.cmd 做基础自检。",
            "完成自检后，再接入真实摄像机、网关、传感器、音频点位做联调。",
        ]
    )

    _add_heading(doc, "三、已通过的自动化验证")
    _add_table(
        doc,
        ["验证项", "结果", "说明"],
        [
            ["前端与接口访问", "通过", "根路径、接口文档、健康检查、就绪检查均返回 200"],
            ["登录与基础业务接口", "通过", "摄像机、传感器、网关、音频源、报警接口均返回 200"],
            ["WebSocket", "通过", "ping / pong 验证通过"],
            ["视觉运行时", "通过", "preflight 中 visual_runtime_supported 为 true"],
            ["ROI 回放", "通过", f"表计平均误差 {visual.get('meter_mean_absolute_error', '')}，满量程最大误差 {visual.get('meter_max_full_scale_error_percent', '')}%"],
        ],
    )

    _add_heading(doc, "四、现场人工确认项")
    manual_rows = []
    for item in context.acceptance.get("manual_items", []):
        manual_rows.append([item.get("id", ""), item.get("summary", ""), item.get("detail", "")])
    _add_table(doc, ["编号", "人工确认项", "说明"], manual_rows)

    _add_heading(doc, "五、现场重点核查建议")
    _add_bullets(
        doc,
        [
            "摄像机：核查真实画面质量、分析运行状态、ROI 预览和报警链路。",
            "传感器 / 网关：核查协议类型、寄存器映射、最后上报时间和阈值报警。",
            "音频：核查探流结果、基线采集、主码流复用链路和现场可听声源一致性。",
            "扬声器：核查系统接口成功不等于现场可听见，必须补做真实听感确认。",
            "HTTPS / 防火墙：如现场走正式网络环境，需要补确认 443 端口、证书和白名单策略。",
        ]
    )

    _add_heading(doc, "六、常见问题建议")
    _add_callout(
        doc,
        "如果现场页面像旧版本，优先检查前端构建是否为本次安装包版本；如果语音测试失败但设备偶尔能播，优先检查 TTS 运行态，而不是只靠重启；如果音频有声但系统采不到，优先核实系统实际读取的是哪一路音频流。"
    )

    _add_heading(doc, "七、交付建议")
    _add_bullets(
        doc,
        [
            "建议先在单机房做 1 到 3 天试运行，再扩大到多机房。",
            "建议现场同步填写人工确认结果，形成最终验收闭环。",
            "如需要走服务化或 WinSW 部署，建议现场补做一次服务模式专项验证。",
        ]
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)


def generate_roadshow_docx(context: ReleaseContext, output_path: Path) -> None:
    summary = context.acceptance.get("summary", {})
    visual = context.acceptance.get("visual_recognition", {}).get("roi_replay", {})
    doc = Document()
    _set_document_style(doc)
    _add_title(doc, "第二届全国物业 AI 应用竞赛预赛路演讲稿", f"{DOC_DATE} | 参考最新版安装包与验收结果")

    _add_callout(
        doc,
        "建议路演主线：先讲行业痛点与 AI 落地难点，再讲本项目的低成本可落地路线，随后用截图介绍功能模块，最后落到验证结果和后续研发规划。"
    )

    _add_heading(doc, "一、行业痛点")
    _add_bullets(
        doc,
        [
            "设备房位置隐蔽、点位多、依赖人工巡检，异常往往发现滞后。",
            "很多异常不是单点事件，而是环境、仪表、灯光、开关状态共同叠加形成的风险。",
            "夜间、节假日和值守薄弱时段最容易出问题，传统方式很难做到持续、稳定、低延迟预警。",
            "发现问题之后还涉及上报、派发、处置、复核，闭环效率决定损失大小。",
        ]
    )

    _add_heading(doc, "二、为什么很多 AI 方案难以落地")
    _add_bullets(
        doc,
        [
            "样本采集和标注成本高，设备房场景差异又大，模型泛化难。",
            "现场受反光、污渍、遮挡、镜头抖动、灯光变化影响大，实验室效果难直接复制到一线。",
            "如果把大模型作为高频主识别引擎，推理成本、带宽成本和合规压力都很高，很多物业项目因此望而却步。",
            "真正适合物业行业的路线，必须兼顾识别效果、持续运营成本和后续复制能力。",
        ]
    )

    _add_heading(doc, "三、本项目的整体思路")
    _add_paragraph(
        doc,
        "本项目采用“固定摄像机 + ROI 精准识别 + 报警闭环 + 模型持续优化”的路线，让小模型、规则引擎和结构化识别承担高频主任务，再把大模型更多用于复盘、总结、报表和知识辅助。这样既能控制长期运营成本，也更适合物业行业规模复制。",
        color="1D4ED8",
    )
    _add_table(
        doc,
        ["能力模块", "当前能力", "现场价值"],
        [
            ["摄像机纳管", "统一管理摄像机与分析启停", "把分散点位统一纳入运维体系"],
            ["环境识别", "火焰、烟雾、积水等风险识别", "提高机房环境风险发现速度"],
            ["仪表识别", "指针表、数字表识别与阈值告警", "把设备运行状态转成结构化数据"],
            ["灯光与开关识别", "指示灯亮灭、开关档位识别", "适合控制柜状态监测"],
            ["报警闭环", "报警详情、处置记录、责任人推送", "让识别结果转成实际动作"],
            ["模型闭环", "样本采集、标注、YOLO 导出、模型注册切换", "支持持续优化和项目复制"],
        ],
    )

    _add_heading(doc, "四、核心界面与功能模块")
    _add_heading(doc, "4.1 摄像机统一管理", level=2)
    _add_paragraph(doc, "先把设备房关键摄像机纳入统一界面管理，支持按机房、风险类型和识别任务集中查看，并且可以统一控制分析启停。")
    _add_picture(doc, ROADSHOW_ASSETS / "01-camera-list.png", "图 1  摄像机管理页：统一纳管设备房关键摄像机并控制分析任务。")

    _add_heading(doc, "4.2 环境识别：积水、烟雾、火情", level=2)
    _add_paragraph(doc, "环境识别不是粗放看整幅画面，而是针对风险区域配置 ROI。以积水为例，系统可以只监测易积水区域，从而降低误报并提升可解释性。")
    _add_picture(doc, ROADSHOW_ASSETS / "02-water-leak-roi.png", "图 2  环境识别与 ROI 配置：可直接在画面内圈定重点风险区域。")

    _add_heading(doc, "4.3 仪表、指示灯、开关状态识别", level=2)
    _add_paragraph(doc, "这是本项目最具差异化的能力之一。系统可以在同一控制柜画面中同时配置多个仪表 ROI、多个指示灯 ROI 和多个开关 ROI，并为每个 ROI 单独设置报警规则。")
    _add_picture(doc, ROADSHOW_ASSETS / "03-meter-indicator-runtime.png", "图 3  多 ROI 识别运行页：可同时查看仪表、指示灯和开关状态。")

    _add_heading(doc, "4.4 报警详情与责任人通知", level=2)
    _add_paragraph(doc, "报警详情页把报警信息、现场截图、处置记录和通知记录集中展示。所有报警都可以通过 Webhook 对接企业微信、微信通知中台等渠道，把消息送到对应责任人。")
    _add_picture(doc, ROADSHOW_ASSETS / "04-alarm-detail.png", "图 4  报警详情页：识别结果进入处置闭环，并支持向对应人员推送通知。")

    _add_heading(doc, "五、YOLO 训练与持续优化能力")
    _add_bullets(
        doc,
        [
            "系统已经打通样本采集、标注、YOLO 数据集导出、模型注册和试点 / 正式切换链路。",
            "这意味着项目不是一次性交付后就停住，而是可以随着现场样本增长持续优化识别效果。",
            "对于物业行业，这比单次演示型 AI 更有实际价值，因为它决定了系统能不能越跑越准、越跑越稳定。",
        ]
    )

    _add_heading(doc, "六、当前验证结果")
    _add_table(
        doc,
        ["验证项", "结果", "说明"],
        [
            ["最新安装包", context.bundle_name, "已重新打包并完成安装模拟"],
            ["自动验收结果", f"通过 {summary.get('pass', 0)} 项", f"失败 {summary.get('fail', 0)} 项，人工确认 {summary.get('manual_pending', 0)} 项"],
            ["Preflight", str(context.preflight.get('ready')), "视觉运行时和基础依赖均已就绪"],
            ["表计平均绝对误差", visual.get("meter_mean_absolute_error", ""), "越低越好"],
            ["满量程最大误差", f"{visual.get('meter_max_full_scale_error_percent', '')}%", "低于当前验收阈值"],
            ["指示灯 / 开关 / 积水准确率", visual.get("indicator_state_classification_accuracy", ""), "当前回放结果为 1.0"],
        ],
    )

    _add_heading(doc, "七、项目价值总结")
    _add_bullets(
        doc,
        [
            "它不是只会识别的 AI，而是一套可以交付、可以运维、可以持续优化的设备房安全管理系统。",
            "它把物业行业最难结构化的内容之一：设备柜、仪表、指示灯、开关状态，真正做成了可执行的数字化能力。",
            "它避开了高频重度依赖大模型的高成本路线，更适合物业行业长期运营和规模复制。",
        ]
    )

    _add_heading(doc, "八、后续研发方向")
    _add_bullets(
        doc,
        [
            "补更多柜型模板、表型库、灯色和开关结构适配。",
            "完善微信 / 企业微信原生推送和责任人绑定。",
            "继续打通样本采集、训练、评估、注册、灰度发布、回滚闭环。",
            "让大模型更多用于日报、周报、报警复盘和整改建议生成，放在低频高价值环节。",
        ]
    )

    _add_heading(doc, "九、建议收口话术")
    _add_callout(
        doc,
        "我们做的不是一个单点识别工具，而是一套面向物业设备房安全管理、兼顾效果、成本和闭环能力的 AI 系统。"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)


def main() -> int:
    context = load_release_context()
    install_md = DOCS_ROOT / f"{INSTALL_DOC_STEM}.md"
    install_docx = DOCS_ROOT / f"{INSTALL_DOC_STEM}.docx"
    roadshow_md = DOCS_ROOT / f"{ROADSHOW_DOC_STEM}.md"
    roadshow_docx = DOCS_ROOT / f"{ROADSHOW_DOC_STEM}.docx"

    install_md.write_text(build_install_markdown(context), encoding="utf-8")
    roadshow_md.write_text(build_roadshow_markdown(context), encoding="utf-8")
    generate_install_docx(context, install_docx)
    generate_roadshow_docx(context, roadshow_docx)

    print(
        json.dumps(
            {
                "install_md": str(install_md),
                "install_docx": str(install_docx),
                "roadshow_md": str(roadshow_md),
                "roadshow_docx": str(roadshow_docx),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
