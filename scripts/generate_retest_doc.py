from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


DOC_DATE = "2026-05-09"
PACKAGE_NAME = "monitoring-offline-release-20260509-114202Z"
OUTPUT_NAME = f"现场复测测试说明-{DOC_DATE}.docx"


def set_run_font(run, size: int | float = 10.5, bold: bool = False, color: str | None = None) -> None:
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    tc_pr.append(shading)


def set_cell_text(cell, text: str, bold: bool = False, fill: str | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(text)
    set_run_font(run, 9.5, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        set_cell_shading(cell, fill)


def add_title(doc: Document, title: str, subtitle: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(title)
    set_run_font(run, 18, bold=True)

    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(subtitle)
    set_run_font(run, 10.5, color="666666")


def add_heading(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10)
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(text)
    set_run_font(run, 13, bold=True)


def add_paragraph(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(4)
    if bold_prefix and text.startswith(bold_prefix):
        prefix = paragraph.add_run(bold_prefix)
        set_run_font(prefix, 10.5, bold=True)
        rest = paragraph.add_run(text[len(bold_prefix) :])
        set_run_font(rest, 10.5)
    else:
        run = paragraph.add_run(text)
        set_run_font(run, 10.5)


def add_numbered_items(doc: Document, items: list[str]) -> None:
    for item in items:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(3)
        run = paragraph.add_run(item)
        set_run_font(run, 10.5)


def add_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = True
    for index, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[index], header, bold=True, fill="D9EAF7")
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            set_cell_text(cells[index], value)


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def format_size(path: Path) -> str:
    if not path.exists():
        return "未生成"
    return f"{path.stat().st_size / 1024 / 1024:.1f} MB"


def main() -> None:
    project_root = Path.cwd()
    docs_root = project_root / "docs"
    package_dir = project_root / "deploy" / "output" / PACKAGE_NAME
    package_zip = package_dir.with_suffix(".zip")
    output_path = docs_root / OUTPUT_NAME
    docs_root.mkdir(parents=True, exist_ok=True)

    release_manifest = load_json(package_dir / "manifest.json")
    frontend_manifest = load_json(package_dir / "frontend" / "dist" / "build-manifest.json")
    wheel_count = len(list((package_dir / "wheelhouse").glob("*.whl"))) if (package_dir / "wheelhouse").exists() else 0
    package_hash = sha256_file(package_zip) if package_zip.exists() else "未生成"
    created_at = release_manifest.get("created_at", "2026-05-09T11:42:02Z")

    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Microsoft YaHei"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal_style.font.size = Pt(10.5)

    section = doc.sections[0]
    section.top_margin = Pt(56)
    section.bottom_margin = Pt(56)
    section.left_margin = Pt(56)
    section.right_margin = Pt(56)

    add_title(doc, "设备机房监控系统现场复测测试说明", f"版本日期：{DOC_DATE}    适用安装包：{PACKAGE_NAME}")

    add_heading(doc, "一、交付物")
    add_table(
        doc,
        ["项目", "内容"],
        [
            ["离线安装包目录", str(package_dir)],
            ["离线安装包压缩文件", str(package_zip)],
            ["压缩包大小", format_size(package_zip)],
            ["压缩包 SHA256", package_hash],
            ["包生成时间", created_at],
            ["前端构建指纹", frontend_manifest.get("source_hash", "未读取到")],
            ["离线依赖包数量", f"{wheel_count} 个 wheel 文件"],
        ],
    )

    add_heading(doc, "二、本轮问题原因与修复方案")
    add_table(
        doc,
        ["现场反馈/风险", "原因分析", "整改修复", "现场复测要点"],
        [
            [
                "开关 ROI 使用 [自动/手动] 等简写后保存失败",
                "前端对开关选项只覆盖了部分格式，未统一处理方括号、全角斜杠和英文 auto/manual。",
                "统一规范化开关 ROI 选项，支持 [自动/手动]、自动／手动、auto/manual，并保留保存后回显。",
                "新增或编辑开关 ROI，输入简写后保存，刷新页面确认配置仍存在且识别状态正常。",
            ],
            [
                "仪表 ROI Runtime 页面空白",
                "指针/表盘检测返回 None 时未输出运行时诊断，前端缺少可展示状态。",
                "后端在仪表不可读时输出 state=unavailable 的 runtime 诊断行，不触发误告警。",
                "遮挡或低光样本下查看仪表 Runtime，应显示不可用/诊断信息，而不是空白。",
            ],
            [
                "离线安装重复执行或火烟模型未就绪时体验不清楚",
                "安装预检把火烟模型 readiness 与硬阻断混在一起，重复运行时缺少清晰幂等路径。",
                "安装阶段允许仅 fire_smoke_runtime_ready 作为可整改警告通过；硬阻断仍失败，并保留明确整改提示。",
                "重复运行 01-install-offline-runtime.cmd；若只剩火烟模型警告，安装可完成，严格预检仍提示导入模型或关闭 fire/smoke 检测类型。",
            ],
            [
                "新摄像头首次启动偶发失败",
                "RTSP 首次探测过于敏感，现场网络或摄像头刚上线时可能短暂不可达。",
                "启动分析前增加 3 次流探测重试，间隔 1 秒；失败信息包含尝试次数，日志中 RTSP 密码脱敏。",
                "新摄像头上线后立即启动分析，观察失败提示中是否显示 Start attempts: 3，且不暴露密码。",
            ],
            [
                "摄像头调试状态不够直观",
                "commissioning 离线风险未映射成独立状态文案。",
                "摄像头列表对 commissioning 状态显示为“调试中”，并使用 warning 标签。",
                "把摄像头置为调试/未正式上线状态，列表应显示“调试中”。",
            ],
            [
                "Camera Detail 页面 ROI 调参期间卡顿",
                "编辑/绘制时仍以 500ms 轮询截图，和 runtime/stat 轮询叠加造成页面压力。",
                "绘制、编辑、选中 ROI 时暂停截图轮询；常规截图轮询 2 秒，runtime 3 秒，预览 runtime 1.5 秒。",
                "进入 ROI 编辑和预览，拖动/保存过程页面不应明显卡顿；退出编辑后截图恢复刷新。",
            ],
            [
                "网关心跳在线但温湿度采集未确认",
                "原状态只表达心跳/网关连接，未区分传感器数据采集是否就绪。",
                "新增 dataReady/severity 诊断，传感器页面显示“采集就绪/采集未就绪”；被动网关提示需要入站上报或轮询协议/寄存器表。",
                "让网关仅心跳在线但无传感器上报，页面应显示采集未就绪，并给出原因提示。",
            ],
        ],
    )

    add_heading(doc, "三、现场安装步骤")
    add_numbered_items(
        doc,
        [
            f"将 {package_zip.name} 解压到现场测试机的普通目录，例如 D:\\monitoring-test\\{PACKAGE_NAME}。",
            "进入解压后的目录，先双击 01-install-offline-runtime.cmd，等待控制台输出 ready=true 或安装完成提示。",
            "如果控制台停在管理员密码输入提示处，请输入现场约定管理员密码；输入时不回显属于正常现象。",
            "安装完成后双击 02-start-monitoring-system.cmd 启动系统。",
            "浏览器访问 http://127.0.0.1:8000/，使用现场管理员账号登录。",
            "如启动前严格预检提示 fire/smoke 模型未就绪，请按提示导入火烟模型，或临时关闭摄像头 fire/smoke 检测类型后再启动。",
        ],
    )

    add_heading(doc, "四、现场复测清单")
    add_table(
        doc,
        ["序号", "复测项", "通过标准"],
        [
            ["1", "开关 ROI 简写保存", "输入 [自动/手动]、自动／手动、auto/manual 均可保存，刷新后不丢失。"],
            ["2", "仪表运行时不可读诊断", "无法读数时显示不可读/诊断信息，不出现空白页面或误告警。"],
            ["3", "离线安装幂等性", "重复运行安装脚本不会破坏 runtime；仅火烟 readiness 警告不阻断安装。"],
            ["4", "摄像头首启重试", "新摄像头短暂不可达时自动重试；最终失败提示包含尝试次数且密码脱敏。"],
            ["5", "摄像头“调试中”状态", "commissioning 摄像头在列表中显示“调试中” warning 标签。"],
            ["6", "Camera Detail ROI 调参流畅性", "绘制/编辑/预览期间页面可操作，无明显截图轮询造成的卡顿。"],
            ["7", "网关采集就绪提示", "心跳在线但无传感器数据时显示“采集未就绪”，并提示需要上报或配置轮询。"],
            ["8", "水浸 ROI 回归", "既有水浸 ROI 样本和现场点位仍可正常识别、生成记录和告警。"],
        ],
    )

    add_heading(doc, "五、现场反馈记录要求")
    add_numbered_items(
        doc,
        [
            "每个失败项请记录：摄像头/网关编号、操作步骤、失败时间、页面截图、控制台日志或诊断包。",
            "摄像头问题优先导出对应点位的 runtime 诊断和最近一帧截图，便于判断是模型、光照、ROI 还是网络问题。",
            "网关问题请同时记录心跳状态、最近传感器上报时间、协议类型、寄存器表或上报接口配置。",
            "安装问题请保留 01-install-offline-runtime.cmd 和 02-start-monitoring-system.cmd 控制台完整输出。",
        ],
    )

    add_heading(doc, "六、研发侧已完成验证")
    add_table(
        doc,
        ["验证命令", "结果"],
        [
            ["python -m pytest tests\\test_camera_service.py -k \"retry_count or retries_stream_probe\" -q", "2 passed"],
            ["npm run test:unit -- src/utils/roiRealtime.test.js src/utils/cameraRiskProfiles.test.js src/utils/gatewayDiagnostics.test.js", "114 passed"],
            ["python -m pytest tests\\test_camera_service.py tests\\test_operations_service.py -q", "27 passed"],
            ["npm run lint", "通过"],
            ["npm run test:unit -- src/utils/roiRealtime.test.js src/utils/cameraRiskProfiles.test.js src/utils/gatewayDiagnostics.test.js src/utils/watchboardStatusPoster.test.js", "114 passed"],
            ["npm run build", "通过，生成前端构建指纹 faecad030c67a465d2e3fbf3dfaff46a2546b153750e70c07f81ae3a7d29a8e8"],
            ["python -m pytest tests\\test_camera_service.py tests\\test_operations_service.py tests\\test_indicator_meter_alarm.py tests\\test_indicator_meter_api.py tests\\test_delivery_scripts.py tests\\test_preinstalled_release_script.py tests\\test_delivery_readiness.py -q", "89 passed"],
            ["powershell -NoProfile -ExecutionPolicy Bypass -File scripts\\build_offline_release.ps1 -OutputRoot deploy\\output", "通过，已生成本说明对应离线安装包"],
        ],
    )

    add_heading(doc, "七、建议")
    add_paragraph(doc, "建议现场先按“离线安装幂等性、摄像头首启、ROI 调参、网关采集就绪”四个路径做快速冒烟，再补全水浸/开关/仪表 ROI 回归。")
    add_paragraph(doc, "如果复测通过，可将本包作为 5-9 现场验证基线；如果仍有失败，请优先回传诊断包和本说明第五部分要求的最小证据。")

    doc.add_section(WD_SECTION.CONTINUOUS)
    add_paragraph(doc, f"文档生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    doc.save(output_path)
    print(output_path)


if __name__ == "__main__":
    main()
