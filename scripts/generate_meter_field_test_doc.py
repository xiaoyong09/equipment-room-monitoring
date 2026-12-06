from __future__ import annotations

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_DATE = "2026-06-01"
DATED_DOC_NAME = f"现场复测测试说明-{DOC_DATE}-指针表数字表专项.docx"
STABLE_DOCX_NAME = "现场安装测试说明书.docx"
STABLE_MD_NAME = "现场安装测试说明书.md"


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


def _format_size(size_bytes: int | None) -> str:
    if not size_bytes:
        return "-"
    units = ["B", "KB", "MB", "GB"]
    value = float(size_bytes)
    unit = units[0]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            break
        value /= 1024
    return f"{value:.2f} {unit}"


def _sha256(path: Path) -> str:
    if not path.exists():
        return "-"
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _latest_package(output_root: Path) -> Path | None:
    candidates = sorted(output_root.glob("monitoring-offline-release-*.zip"), key=lambda item: item.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def _build_markdown(package_zip: Path | None) -> str:
    package_name = package_zip.name if package_zip else "monitoring-offline-release-<timestamp>.zip"
    return f"""# 现场安装测试说明书

适用日期：{DOC_DATE}

适用安装包：`{package_name}`

安装包大小和 SHA256：以最终交付信息或发布清单为准。

## 1. 本次交付重点

- 本次现场测试重点验证四类能力：`数字表`、`指针表`、`开关位置`、`指示灯亮灭`。
- 指针表推荐后端为 `line_pointer`，默认仍兼容旧后端 `legacy_farthest_point`。
- 数字表默认推荐 `ocr_backend=auto_profile`，系统会在已验证的 LCD/LED 后端之间自动尝试，并保留实际命中的 `ocr_backend` 作为诊断结果。
- 现场配置应优先收敛到少数稳定参数：`ROI`、`meter_type`、`digit_count`、`digital_decimal_places`、`value_range`。不要一开始就手工挑具体 OCR 后端。
- 只有温控器红色字符窗、状态字形、单位字形这类专用显示器件，才需要继续走专用模板或专用后端。
- 本次修复了指针表中心点坐标口径问题：如果 `center_x/center_y` 填成整张图坐标，系统会自动换算到 ROI 内；如果误填到 ROI 左上角附近，系统会自动回退到 ROI 中心。
- 本次新增了指针表中心点贴边拦截：如果中心点过于靠近 ROI 边缘，系统会直接提示重新填写，避免把整图坐标、左上角坐标或挡板边缘误当成圆心。
- 本次增强指针表支持 `angle_calibration_points` 多点标定，适合压力表这类非线性或现场角度不好估算的表盘。
- 数字表 OCR 只负责读屏幕原始字符，最终数值仍会继续应用 `digital_decimal_places`、`digital_scale`、`digital_offset`。
- 本次新增了数字表配置冲突拦截：`digital_min_digits` 不能大于 `digital_max_digits`，也不能同时“必须有小数点”和“禁止小数点”。
- 当前现场 5 张样本回放基线已验证通过：`10/10 passed`，其中数字表自动命中 `seven_segment_field`、`dark_lcd_wide_digit_v1`，专用温控器命中 `red_led_controller_window_v1`。

## 2. 指针表测试要求

1. 在相机详情页进入对应 ROI。
2. `meter_type` 选择 `analog`。
3. 推荐将 `pointer_backend` 切换为 `line_pointer`。
4. 校准 `center_x`、`center_y`、`angle_min`、`angle_max`，并检查指针 HSV 是否匹配现场颜色。
   - 若中心点按整张画面坐标填写，后端会自动换算到 ROI 内坐标。
   - 若中心点误填为 ROI 左上角附近，后端会自动使用 ROI 中心作为保护值。
   - 若中心点仍过于靠近 ROI 边缘，系统会直接提示“中心点过于靠近 ROI 边缘”，此时应重新填写真实圆心，不要强行保存。
5. 连续观察实时结果不少于 30 秒，确认数值稳定，没有明显跳变。
6. 记录实时提示中的 `Pointer line_pointer 角度 (置信度)` 信息。
7. 如表盘线性角度不容易配置，可在配置中使用 `angle_calibration_points` 进行三点或多点标定，例如 0、1.2、2.5 MPa 三个刻度点。

通过标准：

- 指针低位、中位、高位三种位置均可正确识别。
- 没有因为玻璃反光、边框或同色噪点导致瞬间跳到满量程或零点。
- 报警阈值触发和恢复正常。

## 3. 数字表测试要求

1. 在相机详情页进入对应 ROI。
2. `meter_type` 选择 `digital`。
3. ROI 只框住数字显示区域，不要带太多边框、标签或反光区域。
4. 优先填写约束参数：
   - `ocr_backend=auto_profile`
   - `digit_count` 或最少/最多位数
   - `digital_decimal_places`
   - 合理值范围，例如上下限或工程值范围
   - 如需限制小数点，二选一配置即可：只设“必须有小数点”或只设“禁止小数点”，不要同时开启
5. 根据现场表意设置：
   - 无小数点但表示 `123.4` 时，设置 `digital_decimal_places=1`
   - 自带小数点时，`digital_decimal_places=0`
   - 需要工程换算时，再设置 `digital_scale` 和 `digital_offset`
   - OCR 识别到的只是原始显示字符，例如读到 `8` 后，仍会继续按倍率和小数位换算
6. 先用 `digital_polarity=auto`；若不稳定，再分别试 `bright` / `dark`。
7. 仅当 `auto_profile` 连续 30 秒仍不稳定，再进入定向修复：
   - 干净七段码优先试 `seven_segment_field`
   - 黑底宽字 LCD 优先试 `dark_lcd_wide_digit_v1`
   - 红色温控器字符窗使用 `red_led_controller_window_v1`
8. 如需保守启用 OCR 阈值，可设置：
   - `ocr_enabled=true`
   - `ocr_min_confidence` 推荐从 `0.75` 开始
9. 若页面直接提示以下配置错误，应先修正参数再看识别结果：
   - `最小位数不能大于最大位数`
   - `不能同时要求和禁止小数点`
   - `数字表额外小数位仅为显示补零，原始画面未识别到更多小数位`

通过标准：

- 与现场人工读数误差在验收允许范围内。
- 轻微光照变化下读数不抖动。
- `auto_profile` 应能给出实际命中的 `ocr_backend`，便于后续固化配置。
- 复杂场景下若 OCR 未达阈值，系统应回退到原识别，不应直接输出错误值。
- 实时提示可看懂当前状态：`未采用: 低于阈值` 表示 OCR 候选未被采信；`仪表值已多帧稳定` 表示系统使用多帧中位数抑制跳变；`仪表暂用上一可信值` 表示短暂不可读时正在保护性保持。

## 4. 本轮验证结论

- 现场样本回放基线 `10/10 passed`。
- 已覆盖的关键样本包括：`396` 电压 LCD、`2057.32` 电表 LCD、`450` 指针电压表、`24.3` 温控器红色数码管，以及现场指示灯/切换开关样本。
- 本轮修复的重点是“先拦截错误配置，再输出可解释诊断”，不是单纯放宽算法阈值。

## 5. 常见失败原因与修复建议

- 指针表中心点贴边或填成挡板角点：重新填写真实圆心，必要时缩小 ROI 到纯表盘区域。
- 指针表 ROI 带入强反光、边框或同色标签：优先重框 ROI，再微调 `needle_hsv_lower/upper`。
- 数字表最小/最大位数互相冲突：按真实显示位数重填，宁可收紧到固定 3 位、4 位，也不要留反向区间。
- 数字表小数点规则冲突：同一个 ROI 不要同时配“必须有小数点”和“禁止小数点”。
- 数字表 ROI 带入单位、标签、反光或非数字亮斑：先收紧到纯数字显示窗，再看 `raw_text` 是否稳定。
- 末位抖动但页面提示“额外小数位仅为显示补零”：说明原始画面没稳定识别到更多小数位，应回到 ROI 或显示窗裁剪处理，不要继续堆倍率配置。

## 6. 现场建议反馈内容

- 相机名称
- ROI 名称和类型
- 现场期望值
- 系统实际值
- 实时提示截图
- 是否启用了 `line_pointer` 或 OCR 增强
- 如果失败，请至少提供一张原始画面截图和一张 ROI 详情截图

## 7. 离线回放命令

现场 5 张样本专项回放：

```powershell
python .\\runtime\\scripts\\replay_roi_samples.py --manifest .\\runtime\\samples\\field-roi\\site-field5-20260601\\manifest.json --output-dir .\\runtime\\logs\\roi-sample-replay-site-field5
```

全量样本回放：

```powershell
python .\\runtime\\scripts\\replay_roi_samples.py --manifest .\\runtime\\samples\\field-roi\\manifest.json --output-dir .\\runtime\\logs\\roi-sample-replay
```

```powershell
python .\\runtime\\scripts\\field_roi_coverage_summary.py --manifest .\\runtime\\samples\\field-roi\\manifest.json --output-dir .\\runtime\\logs\\field-roi-coverage
```
"""


def build_document(project_root: Path, package_zip: Path | None) -> tuple[Path, Path, Path]:
    docs_root = project_root / "docs"
    docs_root.mkdir(parents=True, exist_ok=True)

    package_name = package_zip.name if package_zip else "monitoring-offline-release-<timestamp>.zip"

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
    title_run = title.add_run("设备机房监控系统现场安装与仪表专项测试说明")
    _set_run_font(title_run, size=18, bold=True, color="163B5C")

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.add_run(f"指针表 / 数字表专项版 | {DOC_DATE}")
    _set_run_font(subtitle_run, size=10.5, color="666666")

    _add_heading(doc, "一、适用范围")
    _add_bullets(
        doc,
        [
            "本说明用于随安装包发给现场测试人员，指导安装、启动、仪表 ROI 配置和专项复测。",
            "本次重点验证数字表、指针表、开关位置、指示灯亮灭识别，其他功能按原现场安装测试说明执行。",
            "本次安装包已经纳入指针表增强、数字表 auto_profile 自动 OCR 路径和现场 ROI 回放基线。",
            "本次修复会自动处理现场常见的指针表中心点坐标口径差异，降低因全图坐标/ROI 坐标混用导致的读数偏差。",
            "本次新增指针表中心点贴边拦截；若中心点过于靠近 ROI 边缘，系统会直接提示重新填写，避免把边角或挡板误当圆心。",
            "指针表新增 `angle_calibration_points` 多点标定能力，可用 0、1.2、2.5 MPa 等现场刻度点建立角度到读数的映射。",
            "数字表默认推荐 `ocr_backend=auto_profile`，现场主要配置 ROI、位数、小数位和值域约束；系统再自动选择最匹配的后端。",
            "数字表新增配置冲突拦截：最小位数不能大于最大位数，也不能同时要求和禁止小数点。",
            "数字表 OCR 只读取屏幕原始字符，最终数值仍沿用 `digital_decimal_places`、`digital_scale`、`digital_offset` 进行换算。",
            "仪表结果新增多帧稳定和短暂不可读保护，实时提示会显示多帧稳定或暂用上一可信值。",
            "当前现场 5 张样本专项回放基线为 `10/10 passed`，可作为发包前的最低验证标准。",
        ],
    )

    _add_heading(doc, "二、安装包信息")
    _add_table(
        doc,
        ["项目", "内容"],
        [
            ["安装包文件", package_name],
            ["文件大小", "以最终交付信息或发布清单为准"],
            ["SHA256", "以最终交付信息或发布清单为准"],
            ["固定说明书", STABLE_DOCX_NAME],
            ["专项复测说明", DATED_DOC_NAME],
        ],
    )

    _add_heading(doc, "三、本次识别增强说明")
    _add_table(
        doc,
        ["对象", "本次增强", "默认行为"],
        [
            ["指针表", "新增插件后端 `line_pointer`，更抗同色噪点和边缘误识别；自动兼容全图中心点坐标并保护性回退 ROI 中心；支持多点角度标定", "默认仍可使用 `legacy_farthest_point`"],
            ["数字表", "新增 `auto_profile` 自动路径，可在多个已验证 LCD/LED 后端间自动尝试，并把实际命中的 `ocr_backend` 回写到诊断结果；OCR 原始值会继续应用小数位、倍率和偏移", "默认推荐 `ocr_backend=auto_profile`，不再建议现场先手工挑后端"],
            ["运行稳定", "同一 ROI 连续多帧使用中位数抑制跳变；短暂不可读时最多保留上一可信值 3 帧", "实时提示会显示稳定或暂用状态"],
        ],
    )

    _add_heading(doc, "四、现场安装与启动")
    _add_numbers(
        doc,
        [
            "解压本次安装包到普通目录，例如 D:\\monitoring-release\\。",
            "双击 `01-install-offline-runtime.cmd` 完成初始化。",
            "初始化完成后，双击 `02-start-monitoring-system.cmd` 启动系统。",
            "双击 `03-verify-running-system.cmd`，确认 `/api/health/ready` 返回 `ready=true`。",
            "浏览器访问 `http://127.0.0.1:8000/`，确认系统可登录。",
        ],
    )
    _add_bullets(
        doc,
        [
            "只有在 `03-verify-running-system.cmd` 确认通过后，才允许继续做仪表、指示灯、开关、音频和传感器专项测试。",
            "如果页面能打开但 `ready=false`，优先排查旧前端、旧脚本或旧运行目录，不要直接判定为识别算法故障。",
            "如未通过，请保留 `01-install-offline-runtime.cmd`、`02-start-monitoring-system.cmd`、`03-verify-running-system.cmd` 的完整控制台输出。",
        ],
    )

    _add_heading(doc, "五、指针表专项测试步骤")
    _add_numbers(
        doc,
        [
            "进入相机详情页，找到需要测试的仪表 ROI。",
            "确认 `meter_type=analog`。",
            "推荐把 `Pointer Backend` 切换为 `line_pointer`。",
            "检查并修正 `center_x`、`center_y`、`angle_min`、`angle_max`。",
            "若 `center_x/center_y` 是整张画面坐标，系统会自动换算到 ROI 内；若误填到 ROI 左上角附近，会自动回退到 ROI 中心。",
            "若页面提示中心点过于靠近 ROI 边缘，应重新填写真实圆心，不要继续沿用边角坐标。",
            "校准 `needle_hsv_lower/upper`，确保只识别真实指针颜色。",
            "观察实时结果至少 30 秒，并记录 `Pointer ... 角度 (置信度)` 提示。",
            "分别验证低位、中位、高位三种状态，确认读数与现场表盘一致。",
            "如线性角度不准，可记录 3 个以上现场刻度点，使用 `angle_calibration_points` 做多点标定。",
        ],
    )
    _add_bullets(
        doc,
        [
            "如果出现突然跳满量程或跳零点，优先检查 ROI 内是否有同色标签、反光或边框。",
            "如果一直识别不到，优先检查指针 HSV、中心点和角度范围。",
            "实时诊断中若看到 `center_coordinate_source=global`、`roi` 或 `auto_roi_center`，分别表示全图坐标换算、ROI 内坐标或自动回退 ROI 中心。",
            "实时诊断中若看到 `angle_mapping=calibration_points`，表示当前读数来自多点标定映射。",
            "如果现场画面较稳，推荐优先保留 `line_pointer` 作为正式配置。",
        ],
    )

    _add_heading(doc, "六、数字表专项测试步骤")
    _add_numbers(
        doc,
        [
            "进入相机详情页，找到需要测试的仪表 ROI。",
            "确认 `meter_type=digital`。",
            "ROI 只框住数字显示区域，不要把标签、边框和强反光区域带进去。",
            "根据现场读数语义设置 `digital_decimal_places`、`digital_scale`、`digital_offset`。",
            "先使用 `digital_polarity=auto`；如果不稳定，再手动试 `bright` 或 `dark`。",
            "优先使用 `ocr_backend=auto_profile`，并填写位数、小数位和值域约束。",
            "如需限制小数点，二选一配置即可；不要同时开启必须有小数点和禁止小数点。",
            "观察实时结果和 `OCR xxxx (0.xx)` 提示，并记录实际命中的 `ocr_backend`。",
            "如果 `auto_profile` 连续 30 秒仍不稳定，再按显示器类型定向切换到 `seven_segment_field`、`dark_lcd_wide_digit_v1` 或 `red_led_controller_window_v1`。",
            "如果提示 `未采用: 低于阈值 0.75`，说明 OCR 候选只作为参考，当前值仍由原链路和倍率/偏移计算。",
            "如果页面直接提示位数冲突、小数点规则冲突或额外小数位仅为显示补零，应先修正配置或收紧显示窗，再继续观察识别。",
        ],
    )
    _add_bullets(
        doc,
        [
            "如果画面自带小数点，一般 `digital_decimal_places` 设为 0。",
            "如果没有小数点但真实值有小数位，再通过 `digital_decimal_places` 补位。",
            "如果 OCR 提示读到原始值 `8`，但现场期望是 `0.8`，不要改 OCR；应保留或设置 `digital_scale=0.1` 或对应小数位规则。",
            "温控器、控制器这类红色字符窗设备不建议强行套普通数字表后端，优先使用模板或专用后端。",
            "若 OCR 候选置信度不足，系统应回退到原链路；这是正常保护，不是故障。",
            "若提示 `仪表值已多帧稳定`，说明系统已使用连续多帧中位数抑制跳变；若提示 `仪表暂用上一可信值`，说明当前帧短暂不可读但仍在保护性保持。",
        ],
    )

    _add_heading(doc, "七、本轮验证结论")
    _add_bullets(
        doc,
        [
            "现场样本回放基线 `10/10 passed`。",
            "已覆盖的关键样本包括：396 电压 LCD、2057.32 电表 LCD、450 指针电压表、24.3 温控器红色数码管，以及现场指示灯和切换开关样本。",
            "本轮修复重点是先拦截错误配置，再输出可解释诊断，避免把配置问题误判成算法问题。",
        ],
    )

    _add_heading(doc, "八、常见失败原因与修复建议")
    _add_bullets(
        doc,
        [
            "指针表中心点贴边或填成挡板角点：重新填写真实圆心，必要时缩小 ROI 到纯表盘区域。",
            "指针表 ROI 带入强反光、边框或同色标签：优先重框 ROI，再微调 `needle_hsv_lower/upper`。",
            "数字表最小/最大位数互相冲突：按真实显示位数重填，宁可收紧到固定 3 位、4 位，也不要留反向区间。",
            "数字表小数点规则冲突：同一个 ROI 不要同时配必须有小数点和禁止小数点。",
            "数字表 ROI 带入单位、标签、反光或非数字亮斑：先收紧到纯数字显示窗，再看 `raw_text` 是否稳定。",
            "末位抖动但提示额外小数位仅为显示补零：说明原始画面没稳定识别到更多小数位，应回到 ROI 或显示窗裁剪处理。",
        ],
    )

    _add_heading(doc, "九、通过标准")
    _add_table(
        doc,
        ["项目", "通过标准"],
        [
            ["指针表识别", "低位、中位、高位三种位置均可稳定识别，没有明显跳变"],
            ["数字表识别", "与人工读数误差在现场允许范围内，轻微光照变化下仍稳定"],
            ["运行提示", "OCR 采用/未采用、多帧稳定、暂用上一可信值等状态能在实时提示中看到"],
            ["报警联动", "上下限报警可触发并恢复，记录在报警列表中"],
            ["现场反馈", "每个失败项都有截图、相机名、ROI 名称、期望值和实际值"],
        ],
    )

    _add_heading(doc, "十、建议回传的最小证据")
    _add_bullets(
        doc,
        [
            "相机名称、ROI 名称、ROI 类型。",
            "一张原始画面截图和一张 ROI 设置页截图。",
            "一张实时结果截图，包含读数和提示信息。",
            "人工期望值、系统实际值，以及是否启用了 `line_pointer` 或 OCR 增强。",
        ],
    )

    _add_heading(doc, "十一、启动后必查项")
    _add_bullets(
        doc,
        [
            "`03-verify-running-system.cmd` 输出中必须看到 `/api/health/ready` 对应的 `ready=true`。",
            "如 `ready=false`，优先检查前端是否已重建到最新版本、服务是否已重启到最新脚本。",
            "如页面能打开但 `ready=false`，不要继续做现场专项测试，应先处理运行环境问题。",
        ],
    )

    _add_heading(doc, "十二、可选离线回放命令")
    _add_paragraph(doc, "现场 5 张样本专项回放：")
    _add_code(doc, r"python .\runtime\scripts\replay_roi_samples.py --manifest .\runtime\samples\field-roi\site-field5-20260601\manifest.json --output-dir .\runtime\logs\roi-sample-replay-site-field5")
    _add_paragraph(doc, "全量样本回放：")
    _add_code(doc, r"python .\runtime\scripts\replay_roi_samples.py --manifest .\runtime\samples\field-roi\manifest.json --output-dir .\runtime\logs\roi-sample-replay")
    _add_code(doc, r"python .\runtime\scripts\field_roi_coverage_summary.py --manifest .\runtime\samples\field-roi\manifest.json --output-dir .\runtime\logs\field-roi-coverage")

    dated_docx = docs_root / DATED_DOC_NAME
    stable_docx = docs_root / STABLE_DOCX_NAME
    stable_md = docs_root / STABLE_MD_NAME
    doc.save(dated_docx)
    shutil.copy2(dated_docx, stable_docx)
    stable_md.write_text(_build_markdown(package_zip), encoding="utf-8")
    return dated_docx, stable_docx, stable_md


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate field test documentation for analog and digital meters.")
    parser.add_argument("--project-root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--package-zip", default="")
    args = parser.parse_args()

    project_root = Path(args.project_root).resolve()
    package_zip = Path(args.package_zip).resolve() if args.package_zip else _latest_package(project_root / "deploy" / "output")
    if package_zip and not package_zip.exists():
        package_zip = None

    dated_docx, stable_docx, stable_md = build_document(project_root, package_zip)
    print(
        json.dumps(
            {
                "dated_docx": str(dated_docx),
                "stable_docx": str(stable_docx),
                "stable_md": str(stable_md),
                "package_zip": str(package_zip) if package_zip else "",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
