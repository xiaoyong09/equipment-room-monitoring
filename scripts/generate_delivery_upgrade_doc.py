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


DOC_DATE = "2026-06-17"
PACKAGE_STEM = "monitoring-offline-release-20260617-120850Z"
OUTPUT_MD = f"现场发包与升级说明-{DOC_DATE}.md"
OUTPUT_DOCX = f"现场发包与升级说明-{DOC_DATE}.docx"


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


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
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


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _build_markdown(package_root: Path, zip_path: Path, manifest_path: Path) -> str:
    return f"""# 现场发包与升级说明

## 1. 适用范围

本说明用于本次现场安装包发放、升级替换、复测执行和问题回传。

本次对应安装包：

- `{package_root.as_posix()}`
- `{zip_path.as_posix()}`

## 2. 本次升级重点

本次版本重点不是界面调整，而是现场可交付性和复测成功率提升，主要包括：

- 补齐预装安装包，现场可直接解压后初始化运行
- 补齐正式验收文档和现场复测文档
- 修复声音采集链路中“手机/网页预览有声音，但系统采集不到”的常见问题
- 在验收脚本中增加音频专项复测字段，便于现场留证和回传
- 保留现有视觉识别、仪表识别、指示灯/开关识别和火烟识别能力
- 本次包为 `preinstalled-runtime` 形态，`manifest.ready=true`

## 3. 发包内容

安装包内应至少包含以下内容：

- `01-install-offline-runtime.cmd`
- `02-start-monitoring-system.cmd`
- `03-verify-running-system.cmd`
- `runtime/docs/现场安装测试说明书.md`
- `runtime/docs/现场安装测试说明书.docx`
- `runtime/docs/现场复测操作手册.md`
- `runtime/docs/打包前最终检查清单.md`
- `runtime/docs/formal-delivery-acceptance-checklist.md`
- `runtime/docs/site-acceptance-report-format.md`
- `runtime/scripts/run_site_acceptance.ps1`
- `runtime/scripts/site_acceptance.py`
- `runtime/scripts/replay_roi_samples.py`
- `runtime/scripts/field_roi_coverage_summary.py`

## 4. 现场实施人员操作步骤

### 4.1 首次安装

1. 将压缩包解压到本地非系统目录，例如 `D:\\monitoring-release`
2. 双击 `01-install-offline-runtime.cmd`
3. 等待初始化完成，不要中途关闭窗口
4. 初始化完成后，双击 `02-start-monitoring-system.cmd`
5. 双击 `03-verify-running-system.cmd`
6. 确认 `/api/health/ready` 返回 `ready=true`
7. 打开系统首页，确认页面可正常进入

### 4.2 升级替换

如果现场已存在旧版本，建议按以下方式升级：

1. 先停止旧版本系统
2. 备份旧目录中的 `runtime/config`、`runtime/data`、`runtime/logs`
3. 将新版本解压到新目录，不要直接覆盖旧目录全部文件
4. 按需回填原有配置和数据
5. 重新执行 `01-install-offline-runtime.cmd`
6. 再执行 `02-start-monitoring-system.cmd`
7. 再执行 `03-verify-running-system.cmd`

### 4.3 升级后必须确认

- `03-verify-running-system.cmd` 已执行，且 `/api/health/ready` 返回 `ready=true`
- 页面可以正常打开
- 摄像机画面可以正常预览
- 传感器状态可以刷新
- 声音采集任务可以启动
- 仪表、指示灯、开关识别页面可以正常进入
- 历史告警和实时告警没有明显异常

## 5. 本次音频专项说明

### 5.1 已修复的问题

本次已针对以下现场问题做处理：

- 同一摄像机存在多个可用流地址时，系统不再只尝试单一路径
- 会按候选顺序尝试音频来源
- 会回显本次尝试过的流地址
- 会回显最终命中的流来源

### 5.2 现场人员需要重点确认

- 手机或厂商工具能听到声音时，系统侧也要重新执行一次音频采集验证
- 记录本次使用的是主码流、子码流还是独立音频流
- 保留音频预览截图或流地址截图
- 如失败，必须记录“尝试过哪些流地址”

### 5.3 本次验收新增留证字段

验收和复测时，重点补充以下内容：

- `attempted_sources_checked`
- `preview_stream_matches_probe`
- `resolved_stream_source`
- `attempted_streams_screenshot`

## 6. 现场复测建议顺序

建议按以下顺序执行，能最快发现问题：

1. 系统启动
2. 摄像机在线与预览
3. 声音采集验证
4. 传感器刷新
5. 指示灯识别
6. 开关识别
7. 仪表识别
8. 火烟/积水识别
9. 告警联动与记录
10. 验收脚本和复测文档留证

## 7. 现场问题回传要求

如现场仍发现问题，请至少回传以下信息：

- 问题发生时间
- 设备名称或摄像机名称
- 页面截图
- 浏览器或系统提示信息
- 是否能稳定复现
- 如果是音频问题，附上预览流地址和尝试流列表
- 如果是识别问题，附上原始截图和识别结果截图

## 8. 本次建议携带的交付文档

建议现场实施人员同时携带或打印以下文档：

- `现场安装测试说明书.md`
- `现场复测操作手册.md`
- `打包前最终检查清单.md`
- `formal-delivery-acceptance-checklist.md`
- `site-acceptance-report-format.md`

## 9. 风险提示

- 不建议在旧目录上直接整包覆盖，容易混入旧脚本和旧运行文件
- 如果现场网络、RTSP 路径、摄像机编码格式有调整，需要重新核对音频来源
- 如果现场更换模型或识别区域，升级后仍需做一次最小复测
- 如果现场已积累业务数据，升级前必须先备份

## 10. 实施结论口径

`{manifest_path.as_posix()}` 中的 `ready` 已为 `true`，且前端已完成重建。

本次安装包已经具备现场重新发包和复测条件，建议按“新目录解压、初始化、最小复测、专项复测、资料留证”的方式执行，优先保证首次安装成功率和问题可追溯性。
"""


def _build_document(package_root: Path, zip_path: Path, manifest_path: Path) -> Document:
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
    title_run = title.add_run("现场发包与升级说明")
    _set_run_font(title_run, size=18, bold=True, color="163B5C")

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.add_run(f"适用日期：{DOC_DATE}    安装包：{package_root.name}")
    _set_run_font(subtitle_run, size=10.5, color="666666")

    _add_heading(doc, "一、适用范围")
    _add_bullets(
        doc,
        [
            "本说明用于本次现场安装包发放、升级替换、复测执行和问题回传。",
            f"本次对应安装包目录：`{package_root.as_posix()}`。",
            f"本次对应安装包压缩文件：`{zip_path.as_posix()}`。",
        ],
    )

    _add_heading(doc, "二、本次升级重点")
    _add_bullets(
        doc,
        [
            "补齐预装安装包，现场可直接解压后初始化运行。",
            "补齐正式验收文档和现场复测文档。",
            "修复声音采集链路中“手机/网页预览有声音，但系统采集不到”的常见问题。",
            "在验收脚本中增加音频专项复测字段，便于现场留证和回传。",
            "保留现有视觉识别、仪表识别、指示灯/开关识别和火烟识别能力。",
            "本次包为 `preinstalled-runtime` 形态，`manifest.ready=true`。",
        ],
    )

    _add_heading(doc, "三、发包内容")
    _add_table(
        doc,
            ["文件/脚本", "说明"],
        [
            ["01-install-offline-runtime.cmd", "现场初始化入口"],
            ["02-start-monitoring-system.cmd", "系统启动入口"],
            ["03-verify-running-system.cmd", "运行态就绪校验入口"],
            ["runtime/docs/现场安装测试说明书.md", "现场安装测试说明"],
            ["runtime/docs/现场安装测试说明书.docx", "现场安装测试 Word 版"],
            ["runtime/docs/现场复测操作手册.md", "现场复测操作手册"],
            ["runtime/docs/打包前最终检查清单.md", "打包前检查清单"],
            ["runtime/docs/formal-delivery-acceptance-checklist.md", "正式验收清单"],
            ["runtime/docs/site-acceptance-report-format.md", "现场验收记录模板"],
            ["runtime/scripts/run_site_acceptance.ps1", "现场验收执行脚本"],
            ["runtime/scripts/site_acceptance.py", "现场验收主脚本"],
            ["runtime/scripts/replay_roi_samples.py", "ROI 回放脚本"],
            ["runtime/scripts/field_roi_coverage_summary.py", "ROI 覆盖统计脚本"],
        ],
    )

    _add_heading(doc, "四、现场实施人员操作步骤")
    _add_numbers(
        doc,
        [
            "将压缩包解压到本地非系统目录，例如 D:\\monitoring-release。",
            "双击 01-install-offline-runtime.cmd。",
            "等待初始化完成，不要中途关闭窗口。",
            "初始化完成后，双击 02-start-monitoring-system.cmd。",
            "双击 03-verify-running-system.cmd。",
            "确认 /api/health/ready 返回 ready=true。",
            "打开系统首页，确认页面可正常进入。",
        ],
    )

    _add_heading(doc, "五、升级替换")
    _add_numbers(
        doc,
        [
            "先停止旧版本系统。",
            "备份旧目录中的 runtime/config、runtime/data、runtime/logs。",
            "将新版本解压到新目录，不要直接覆盖旧目录全部文件。",
            "按需回填原有配置和数据。",
            "重新执行 01-install-offline-runtime.cmd。",
            "再执行 02-start-monitoring-system.cmd。",
            "再执行 03-verify-running-system.cmd。",
        ],
    )

    _add_heading(doc, "六、升级后必须确认")
    _add_bullets(
        doc,
        [
            "03-verify-running-system.cmd 已执行，且 /api/health/ready 返回 ready=true。",
            "页面可以正常打开。",
            "摄像机画面可以正常预览。",
            "传感器状态可以刷新。",
            "声音采集任务可以启动。",
            "仪表、指示灯、开关识别页面可以正常进入。",
            "历史告警和实时告警没有明显异常。",
        ],
    )

    _add_heading(doc, "七、本次音频专项说明")
    _add_bullets(
        doc,
        [
            "同一摄像机存在多个可用流地址时，系统不再只尝试单一路径。",
            "会按候选顺序尝试音频来源。",
            "会回显本次尝试过的流地址。",
            "会回显最终命中的流来源。",
            "手机或厂商工具能听到声音时，系统侧也要重新执行一次音频采集验证。",
            "失败时必须记录“尝试过哪些流地址”。",
        ],
    )

    _add_heading(doc, "八、现场复测建议顺序")
    _add_numbers(
        doc,
        [
            "系统启动。",
            "摄像机在线与预览。",
            "声音采集验证。",
            "传感器刷新。",
            "指示灯识别。",
            "开关识别。",
            "仪表识别。",
            "火烟/积水识别。",
            "告警联动与记录。",
            "验收脚本和复测文档留证。",
        ],
    )

    _add_heading(doc, "九、实施结论口径")
    _add_paragraph(
        doc,
        "manifest.json 中的 ready 已为 true，且前端已完成重建。本次安装包已经具备现场重新发包和复测条件，建议按“新目录解压、初始化、最小复测、专项复测、资料留证”的方式执行。",
    )

    return doc


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate delivery upgrade documentation.")
    parser.add_argument("--project-root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--package-root", default="")
    args = parser.parse_args()

    project_root = Path(args.project_root).resolve()
    package_root = Path(args.package_root).resolve() if args.package_root else project_root / "deploy" / "output" / PACKAGE_STEM
    zip_path = package_root.with_suffix(".zip")
    manifest_path = package_root / "manifest.json"

    docs_root = project_root / "docs"
    docs_root.mkdir(parents=True, exist_ok=True)

    markdown = _build_markdown(package_root, zip_path, manifest_path)
    md_path = docs_root / OUTPUT_MD
    md_path.write_text(markdown, encoding="utf-8")

    doc = _build_document(package_root, zip_path, manifest_path)
    docx_path = docs_root / OUTPUT_DOCX
    doc.save(docx_path)

    print(
        json.dumps(
            {
                "markdown": str(md_path),
                "docx": str(docx_path),
                "package_root": str(package_root),
                "zip_path": str(zip_path),
                "manifest": str(manifest_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
