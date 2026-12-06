from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "设备机房监控系统现场测试手册-2026-11-12.docx"
MODEL_SHA256 = "8d6d6b26eca2fe5fd795d67e2c9b02f83232f41a14cf295eec314653d43a7da2"
BLUE = "174A6E"
LIGHT_BLUE = "DDEBF7"
PALE_RED = "FCE4D6"
PALE_GREEN = "E2F0D9"
GRAY = "666666"


def set_run(run, size=10.5, bold=False, color=None):
    run.bold = bold
    run.font.name = "Microsoft YaHei"
    run.font.size = Pt(size)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def shade(cell, fill):
    props = cell._tc.get_or_add_tcPr()
    node = props.find(qn("w:shd"))
    if node is None:
        node = OxmlElement("w:shd")
        props.append(node)
    node.set(qn("w:fill"), fill)


def set_cell(cell, value, *, bold=False, fill=None, size=8.8):
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.05
    set_run(paragraph.add_run(str(value)), size=size, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if fill:
        shade(cell, fill)


def prevent_row_split(row):
    props = row._tr.get_or_add_trPr()
    props.append(OxmlElement("w:cantSplit"))


def repeat_header(row):
    props = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    props.append(node)


def add_table(doc, headers, rows, widths=None, font_size=8.8):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = widths is None
    repeat_header(table.rows[0])
    for index, header in enumerate(headers):
        set_cell(table.rows[0].cells[index], header, bold=True, fill=LIGHT_BLUE, size=font_size)
    for row_values in rows:
        row = table.add_row()
        prevent_row_split(row)
        for index, value in enumerate(row_values):
            set_cell(row.cells[index], value, size=font_size)
    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                row.cells[index].width = Cm(width)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def heading(doc, text, level=1):
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.space_before = Pt(8 if level == 1 else 4)
    paragraph.paragraph_format.space_after = Pt(4)
    for run in paragraph.runs:
        set_run(run, size=15 if level == 1 else 11.5, bold=True, color=BLUE)
    return paragraph


def paragraph(doc, text, *, bold_prefix=None, color=None, center=False):
    item = doc.add_paragraph()
    item.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    item.paragraph_format.space_after = Pt(4)
    item.paragraph_format.line_spacing = 1.15
    if bold_prefix and text.startswith(bold_prefix):
        set_run(item.add_run(bold_prefix), bold=True, color=color)
        set_run(item.add_run(text[len(bold_prefix) :]), color=color)
    else:
        set_run(item.add_run(text), color=color)
    return item


def bullets(doc, items, numbered=False):
    style = "List Number" if numbered else "List Bullet"
    for text in items:
        item = doc.add_paragraph(style=style)
        item.paragraph_format.space_after = Pt(2)
        item.paragraph_format.line_spacing = 1.1
        set_run(item.add_run(text), size=10)


def callout(doc, title, text, fill=PALE_RED):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    shade(cell, fill)
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    set_run(p.add_run(title + "\n"), bold=True, color=BLUE)
    set_run(p.add_run(text), size=10)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def page_break(doc):
    doc.add_page_break()


def add_footer(section):
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(footer.add_run("设备机房监控系统现场测试手册（现场试测版）  |  第 "), size=8.5, color=GRAY)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    footer.add_run()._r.extend([begin, instruction, end])
    set_run(footer.add_run(" 页"), size=8.5, color=GRAY)


def setup_document():
    doc = Document()
    section = doc.sections[0]
    section.start_type = WD_SECTION_START.NEW_PAGE
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.7)
    section.left_margin = Cm(1.9)
    section.right_margin = Cm(1.9)
    section.header_distance = Cm(0.7)
    section.footer_distance = Cm(0.7)
    add_footer(section)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10.5)
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    for style_name in ("Title", "Subtitle", "Heading 1", "Heading 2"):
        style = doc.styles[style_name]
        style.font.name = "Microsoft YaHei"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    return doc


def add_cover(doc):
    for _ in range(4):
        doc.add_paragraph()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(title.add_run("设备机房监控系统\n现场测试手册"), size=25, bold=True, color=BLUE)
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_before = Pt(16)
    set_run(subtitle.add_run("现场试测版  |  2026-11-12"), size=14, bold=True, color="C0504D")
    paragraph(doc, "适用于离线部署、点位接入、识别校准、告警闭环与七天试运行", center=True, color=GRAY)
    doc.add_paragraph()
    add_table(
        doc,
        ["项目", "内容"],
        [
            ["交付定位", "受控现场试测；不作为火焰/烟雾生产准确率合格证明"],
            ["发布日期", "2026-11-12"],
            ["火烟模型", "fire-smoke-hf-v1 / best.pt"],
            ["模型 SHA256", MODEL_SHA256],
            ["试测现场", "________________________________"],
            ["交付/测试人员", "________________________________"],
        ],
        widths=[4.0, 12.5],
        font_size=9.2,
    )
    callout(
        doc,
        "重要边界",
        "当前火焰/烟雾独立小样本评测 precision=0、recall=0、mAP50≈0.0161，未达到现场验收要求。现场测试必须保留候选告警、人工复核和既有消防系统，不得宣传为已具备生产级火烟识别能力。",
    )


def add_overview(doc):
    page_break(doc)
    heading(doc, "1. 使用范围与版本结论")
    paragraph(doc, "本手册用于现场测试人员完成安装、点位接入、识别效果验证、问题反馈和连续运行记录。每项结论必须绑定现场、设备/相机、软件包、模型哈希、配置版本、测试时段和原始证据。")
    heading(doc, "1.1 本版主要改进", 2)
    bullets(
        doc,
        [
            "补齐 ONNX YOLOv8 预处理、推理、坐标恢复、类别映射和类别感知 NMS；无法解析的输出显式报错，不再返回伪阴性。",
            "统一模型候选框后过滤：相机置信度阈值、最小目标面积、排除区和不同模型引擎使用同一规则。",
            "模型推理异常按标签标记 unavailable，并记录最近成功推理时间、失败次数和错误摘要；健康模型不再被另一模型失败连带抑制。",
            "独立评测改为逐图读取清单、校验哈希/标注/重复样本、排除训练集，并按 IoU=0.5 统计 TP/FP/FN、precision、recall、AP50/mAP50。",
            "现场样本导入支持阴性样本、测试集、边界框缩放和去重；打包时避免同名 best.pt/labels.json 相互覆盖。",
            "摄像机详情页增加识别运行状态和最近推理时间，便于区分未识别、模型不可用与真实无目标。",
        ],
    )
    heading(doc, "1.2 已完成的本地验证", 2)
    add_table(
        doc,
        ["验证项", "结果", "适用边界"],
        [
            ["识别相关后端回归", "123 项通过", "代码回归，不替代真实现场"],
            ["前端单元测试", "249 项通过", "功能逻辑；另有 1 条既有 lint warning"],
            ["前端构建", "通过", "构建清单时间 2026-11-12T12:25:27Z"],
            ["ROI 样本回放", "27 通过、0 失败、1 跳过", "含小规模/合成样本，仅作回归基线"],
            ["火烟逐图独立评测", "precision=0、recall=0、mAP50≈0.0161", "5 张小样本；1 fire、1 smoke、3 negative"],
        ],
        widths=[4.0, 5.0, 7.5],
    )
    callout(doc, "判定原则", "脚本存在、模型加载成功、ROI 回放通过或 stage=production 都不等于现场验收合格。未满足独立现场测试门槛的能力必须标为试测/辅助。")


def add_preparation(doc):
    page_break(doc)
    heading(doc, "2. 测试前准备")
    heading(doc, "2.1 人员与安全", 2)
    bullets(
        doc,
        [
            "确定现场负责人、物业值班人员、实施人员、研发支持人和告警接收人；明确电话与升级路径。",
            "测试不得影响消防、供配电、制冷和生产设备的正常保护；禁止擅自断电、短接、屏蔽或改变联锁。",
            "禁止在机房内以明火、烟饼等方式制造危险场景。火烟验证仅使用经现场安全负责人书面批准的方案、既有真实事件材料或受控仿真素材。",
            "试测期间不得在联系人、告警规则、去重和升级策略未验证前自动外推通知；先使用人工确认。",
        ],
    )
    heading(doc, "2.2 计算机与网络", 2)
    add_table(
        doc,
        ["检查项", "要求", "现场结果"],
        [
            ["操作系统", "Windows 10/11 或 Windows Server 64 位；有本地管理员权限", "□通过 □不通过"],
            ["磁盘", "安装盘建议可用空间 ≥30 GB；日志/截图另行预留", "□通过 □不通过"],
            ["时间", "主机、摄像机、网关时间同步，时区 Asia/Shanghai", "□通过 □不通过"],
            ["网络", "主机可访问相机/网关；现场防火墙放行约定端口", "□通过 □不通过"],
            ["浏览器", "最新版 Edge/Chrome；访问 http://127.0.0.1:8000", "□通过 □不通过"],
            ["备份", "记录原配置并备份；现场测试库与历史/生产库隔离", "□通过 □不通过"],
        ],
        widths=[3.0, 9.0, 4.5],
    )
    heading(doc, "2.3 相机与采集质量", 2)
    bullets(
        doc,
        [
            "固定支架、焦距和观察角度；仪表数字、小数点、单位、指针及开关档位应清晰可辨。",
            "昼/夜、红外切换、柜门开关、人员经过、反光、遮挡和清洁后分别保留样本。",
            "避免全景相机同时承担微小表计读数；必要时增加近景相机、漫射补光或遮光罩。",
            "模糊、过暗、过曝、无音轨、模型缺失、数据过期应显示 unknown/unavailable，不得当作正常。",
        ],
    )


def add_installation(doc):
    page_break(doc)
    heading(doc, "3. 离线安装与启动")
    bullets(
        doc,
        [
            "将 ZIP 完整解压到普通本地目录，目录路径尽量简短；不要直接在压缩包内运行。",
            "双击 01-install-offline-runtime.cmd。按提示设置现场管理员密码；输入时屏幕不回显。",
            "确认 runtime\\secrets\\bootstrap-credentials.json 已生成并限制访问。不得把密码写入测试记录、截图或聊天。",
            "双击 02-start-monitoring-system.cmd 启动系统。",
            "双击 03-verify-running-system.cmd，确认 /api/health/ready 返回 ready=true；再访问 http://127.0.0.1:8000。",
        ],
        numbered=True,
    )
    heading(doc, "3.1 安装记录", 2)
    add_table(
        doc,
        ["项目", "记录"],
        [
            ["测试包文件名 / SHA256", ""],
            ["安装目录", ""],
            ["主机名 / IP", ""],
            ["安装时间 / 操作人", ""],
            ["健康检查结果", ""],
            ["浏览器登录结果", ""],
            ["异常及截图路径", ""],
        ],
        widths=[5.0, 11.5],
    )
    heading(doc, "3.2 安全与凭据", 2)
    bullets(
        doc,
        [
            "首次登录后核对账号、角色和最小权限；禁止多人共用管理员账户。",
            "禁止将真实密码、Webhook、摄像机口令、数据库或未脱敏现场图片回传到公共渠道。",
            "交付包不应包含真实 config/system.json 密钥或 data/monitor.db；发现时立即停止分发并上报。",
            "测试完成后按现场制度备份配置与证据，删除临时明文凭据和不必要的原始敏感素材。",
        ],
    )


def add_inventory(doc):
    page_break(doc)
    heading(doc, "4. 点位台账与配置")
    paragraph(doc, "先冻结试测范围，再逐点配置。能够通过传感器、辅助触点或 Modbus 直接读取的关键量，优先使用直接数据；视觉用于存量设备补充与复核。")
    add_table(
        doc,
        ["序号", "区域/设备", "点位类型", "ID/地址", "人工真值/量程", "责任人", "状态"],
        [[str(i), "", "", "", "", "", ""] for i in range(1, 11)],
        widths=[1.0, 2.8, 2.2, 2.6, 3.0, 2.0, 1.8],
        font_size=8.0,
    )
    heading(doc, "4.1 摄像机与 ROI 配置要点", 2)
    bullets(
        doc,
        [
            "核对 RTSP 地址、主/子码流、分辨率、帧率、认证方式和断流恢复。",
            "每个 ROI 只覆盖目标本体，避免文字、邻近指示灯、反光边缘和运动背景；保存原图与 ROI 截图。",
            "指示灯记录颜色范围、亮灭阈值、闪烁周期和业务含义；开关记录各档位并与辅助触点比对。",
            "指针表记录中心/半径、量程、单位、角度和指针颜色；数字表记录显示区域、小数位、单位和拒识规则。",
            "积水 ROI 保存经确认的干燥基线；清洁、反光或地面变化后重新确认。",
        ],
    )


def add_recognition_tests(doc):
    page_break(doc)
    heading(doc, "5. 识别功能测试")
    add_table(
        doc,
        ["编号", "测试项", "操作与人工真值", "预期结果", "结果/证据"],
        [
            ["V-01", "视频流", "启停分析、断网并恢复", "画面正常；断流明确告警；恢复后继续推理", ""],
            ["V-02", "指示灯", "覆盖亮/灭/闪烁及昼夜", "状态准确且低质量时拒识", ""],
            ["V-03", "指针仪表", "至少低/中/高量程及阈值附近", "误差按满量程统计并留图", ""],
            ["V-04", "数字仪表", "覆盖小数点、单位、负号/前导零", "整串读数正确；不可辨时拒识", ""],
            ["V-05", "开关", "逐档切换并核对辅助触点", "档位正确；视觉与设备状态分开展示", ""],
            ["V-06", "积水", "干燥基线、受控湿润样本、反光干扰", "区分湿润与反光，证据可追溯", ""],
            ["V-07", "火焰/烟雾", "使用批准素材或历史片段", "仅形成候选告警并人工复核", ""],
            ["V-08", "低质量/模型异常", "模糊、遮挡、停模型/错误模型", "显示 unavailable/unknown，不得显示正常", ""],
        ],
        widths=[1.3, 2.3, 4.8, 4.5, 3.6],
        font_size=8.0,
    )
    heading(doc, "5.1 每点测试方法", 2)
    bullets(
        doc,
        [
            "状态类每个状态至少覆盖白天/夜间、正常/困难条件，记录混淆矩阵、未知率及各状态召回。",
            "仪表按表型和读数区间记录绝对误差、满量程误差、有效覆盖率；拒识样本仍计入覆盖率分母。",
            "火焰和烟雾分别按独立事件统计召回、误报/相机小时、首次发现时延和人工确认结果。",
            "连续视频按事件统计，不能把相邻帧拆成大量独立样本以虚增数量。",
        ],
    )
    callout(doc, "火烟试测限制", "本版模型在当前 5 张小样本中的两条正样本均未检出。不得因现场偶然检出或少量回放通过就提升为生产模型；必须扩大独立真实事件测试集并重新过门禁。")


def add_other_tests(doc):
    page_break(doc)
    heading(doc, "6. 音频、传感器与告警闭环")
    add_table(
        doc,
        ["编号", "测试项", "操作", "预期结果", "结果/证据"],
        [
            ["A-01", "音轨检测", "探测音频流、静音、无音轨和断流", "正确显示可用/不可用原因", ""],
            ["A-02", "正常基线", "按停机、负载、启停、昼夜采集", "基线与音源/工况绑定，可审计", ""],
            ["A-03", "异常候选", "使用经批准的历史/仿真素材", "候选异常可复核，不宣传故障诊断", ""],
            ["S-01", "网关协议", "核对地址、寄存器、字节序、倍率、单位", "值与现场仪表一致", ""],
            ["S-02", "数据质量", "断网、过期、越界、恢复", "质量状态准确；不以旧值冒充实时值", ""],
            ["W-01", "告警创建", "触发阈值/识别候选", "包含位置、设备、时间、证据", ""],
            ["W-02", "去重恢复", "持续异常、恢复、再次异常", "同一事件合并；恢复关闭；复发新建", ""],
            ["W-03", "复核派单", "确认/误报/不确定，派单并关闭", "人员、时间、证据和原因完整", ""],
            ["W-04", "通知升级", "先测试联系人，再验证超时升级", "发送对象和时延符合规则", ""],
        ],
        widths=[1.3, 2.6, 4.5, 4.5, 3.6],
        font_size=8.0,
    )
    heading(doc, "6.1 禁止把辅助能力写成诊断结论", 2)
    paragraph(doc, "音频异常用于发现与正常基线不一致的声音，不等于已经识别轴承、风机或泵的具体故障类型。视觉开关位置也不等于设备实际带电或运行状态，必须与辅助触点或协议数据交叉验证。")


def add_acceptance(doc):
    page_break(doc)
    heading(doc, "7. 建议验收门槛")
    paragraph(doc, "以下为试点建议目标，正式执行前需由项目、实施和现场负责人冻结统计口径。它们不是本版已经达到的结论。")
    add_table(
        doc,
        ["能力", "建议目标", "统计要求"],
        [
            ["传感器", "有效数据率 ≥99%", "维护/剔除规则预先固定，缺失不得从分母删除"],
            ["指示灯/开关", "状态准确率 ≥98%", "高风险状态单列；报告未知率和各状态召回"],
            ["指针仪表", "满量程误差 ≤2%", "按表型和读数区间统计，阈值附近专项测试"],
            ["数字仪表", "整串读数正确率 ≥98%", "同时报告有效覆盖率，拒识不可伪装正确"],
            ["火焰/烟雾", "独立现场事件召回 ≥95%", "fire/smoke 分列；误报/相机小时、时延另计"],
            ["音频", "正常运行误报 ≤1 次/源/24h", "按适用工况统计；未验证故障类型不得宣传"],
            ["告警运营", "复核覆盖 ≥95%；证据 ≥90%；5分钟重复率 ≤5%", "未复核事件不得直接算真/误告警"],
            ["通知", "关键告警确认后 P95 ≤30s", "异常、确认等待、发送成功分段计时"],
            ["稳定性", "连续 7 天运行并签收", "包含影子验证、恢复演练、负载和物业签字"],
        ],
        widths=[3.0, 4.8, 8.7],
        font_size=8.2,
    )
    heading(doc, "7.1 通过规则", 2)
    bullets(
        doc,
        [
            "出现严重漏报、数据伪正常、模型不可用未告警、证据不可追溯或安全流程违规时，该能力阻断通过。",
            "样本不足、未覆盖困难条件或未完成连续运行时，结论写“待验证”，不得写“通过”。",
            "软件缺陷、现场安装问题、算法问题、设备/协议问题分别归因，不用调高阈值掩盖问题。",
        ],
    )


def add_records(doc):
    page_break(doc)
    heading(doc, "8. 单点测试记录")
    add_table(
        doc,
        ["字段", "记录"],
        [
            ["现场 / 区域 / 设备", ""],
            ["camera_id / sensor_id / audio_source_id", ""],
            ["软件包 / 配置 / 模型 SHA256", ""],
            ["日期、时段、环境、操作人", ""],
            ["测试条件与人工真值", ""],
            ["系统输出、置信度、时延", ""],
            ["原图/视频/音频/日志路径", ""],
            ["结论：通过 / 失败 / 待验证", ""],
            ["问题编号与复测要求", ""],
        ],
        widths=[5.0, 11.5],
    )
    heading(doc, "8.1 批量记录")
    add_table(
        doc,
        ["序号", "点位", "场景/真值", "识别结果", "误差/时延", "结论", "证据/问题号"],
        [[str(i), "", "", "", "", "", ""] for i in range(1, 13)],
        widths=[1.0, 2.6, 3.2, 2.7, 2.2, 1.7, 3.0],
        font_size=7.8,
    )


def add_alarm_records(doc):
    page_break(doc)
    heading(doc, "9. 告警与事件记录")
    add_table(
        doc,
        ["事件ID", "时间/点位", "候选类型", "人工真值", "首次发现时延", "通知/处置", "结论/证据"],
        [["", "", "", "", "", "", ""] for _ in range(12)],
        widths=[2.0, 2.8, 2.2, 2.2, 2.0, 2.5, 2.8],
        font_size=7.7,
    )
    heading(doc, "9.1 火烟专项统计")
    add_table(
        doc,
        ["类别", "真实事件", "检出事件", "漏报", "误报", "相机小时", "召回", "误报/相机小时"],
        [["fire", "", "", "", "", "", "", ""], ["smoke", "", "", "", "", "", "", ""]],
        widths=[2.0, 2.0, 2.0, 1.6, 1.6, 2.0, 2.0, 3.0],
        font_size=7.8,
    )


def add_stability(doc):
    page_break(doc)
    heading(doc, "10. 七天连续运行记录")
    add_table(
        doc,
        ["日期", "运行时段", "在线率/有效数据率", "候选告警/复核", "误报/漏报", "资源/磁盘", "故障与恢复", "签字"],
        [[f"第{i}天", "", "", "", "", "", "", ""] for i in range(1, 8)],
        widths=[1.5, 2.0, 2.7, 2.6, 2.1, 2.0, 2.5, 1.4],
        font_size=7.4,
    )
    heading(doc, "10.1 必做恢复演练", 2)
    bullets(
        doc,
        [
            "摄像机/网关断网与恢复；记录发现时间、状态变化、告警和自动恢复时长。",
            "应用进程重启、主机重启；确认服务、配置、数据和识别任务恢复。",
            "磁盘空间不足预警、日志轮转、备份与恢复；不得在正式库上做破坏性试验。",
            "外部 ROI/网络服务不可用时，确认本地核心能力和明确的降级提示。",
        ],
    )


def add_issue_form(doc):
    page_break(doc)
    heading(doc, "11. 问题反馈与复测")
    add_table(
        doc,
        ["字段", "内容"],
        [
            ["问题编号 / 严重级别", ""],
            ["现场、设备、点位、发生时间", ""],
            ["现象与期望", ""],
            ["复现步骤 / 复现频率", ""],
            ["软件包、配置、模型哈希", ""],
            ["人工真值与系统输出", ""],
            ["截图、原始素材、日志路径", ""],
            ["临时措施 / 风险", ""],
            ["归因：软件/算法/安装/设备/协议/数据", ""],
            ["修复版本 / 复测结论 / 签字", ""],
        ],
        widths=[5.2, 11.3],
    )
    heading(doc, "11.1 隐私与素材处理", 2)
    bullets(
        doc,
        [
            "优先裁剪到设备或 ROI，去除人员面部、工牌、屏幕敏感内容、IP/账号等无关信息。",
            "保留原始素材时按现场制度加密存储和授权访问；对外反馈使用脱敏副本，并保留源/副本哈希。",
            "导入评测集前确认样本来源、授权、人工标注、时间/现场分组及 train/test 隔离。",
        ],
    )


def add_commands(doc):
    page_break(doc)
    heading(doc, "12. 复测命令与证据位置")
    paragraph(doc, "以下命令在解压后的 runtime 目录执行；根据现场路径调整 PowerShell 参数。")
    add_table(
        doc,
        ["用途", "命令 / 位置"],
        [
            ["ROI 样本回放", r"python-runtime\python.exe scripts\replay_roi_samples.py --manifest samples\field-roi\manifest.json --output-dir logs\roi-replay"],
            ["现场验收", r"powershell -ExecutionPolicy Bypass -File scripts\run_site_acceptance.ps1"],
            ["火烟独立评测", r"python-runtime\python.exe scripts\evaluate_visual_model.py --model-path <模型> --evaluation-set samples\vision-eval\manifest.json --split test --output-dir logs\vision-evaluation --no-register"],
            ["导入脱敏评测样本", r"python-runtime\python.exe scripts\append_vision_eval_sample.py --help"],
            ["随包基线证据", r"docs\evidence\evaluation\field-baseline-20261112-metrics.json"],
            ["ROI 基线证据", r"docs\evidence\roi-replay\roi-sample-replay-report.json / .md"],
            ["现场新证据", r"runtime\logs\（按脚本输出目录保存）"],
        ],
        widths=[4.0, 12.5],
        font_size=8.3,
    )
    callout(doc, "命令使用提醒", "随包基线证据只描述本次发布前的本地回归，不得覆盖或替代现场新报告。现场运行结束后应连同配置快照、模型哈希、原始素材索引和签字表一起归档。", fill=LIGHT_BLUE)


def add_signoff(doc):
    page_break(doc)
    heading(doc, "13. 现场结论与签收")
    add_table(
        doc,
        ["能力", "通过", "失败", "待验证", "结论说明/阻断项"],
        [[name, "□", "□", "□", ""] for name in ("部署与安全", "摄像机", "传感器/网关", "指示灯/开关", "仪表", "积水", "火焰/烟雾", "音频", "告警/工单/通知", "七天稳定性")],
        widths=[3.8, 1.4, 1.4, 1.8, 8.1],
        font_size=8.4,
    )
    callout(
        doc,
        "推荐本版结论",
        "允许作为受控现场试测包使用；火焰/烟雾保持辅助候选告警和人工复核，独立真实数据达到门槛前不得转为生产自动告警。任何未完成项按“待验证”记录。",
        fill=PALE_GREEN,
    )
    add_table(
        doc,
        ["角色", "姓名/签字", "日期", "意见"],
        [
            ["现场测试人员", "", "", ""],
            ["实施负责人", "", "", ""],
            ["研发/算法负责人", "", "", ""],
            ["物业/用户负责人", "", "", ""],
        ],
        widths=[4.0, 4.0, 3.0, 5.5],
    )


def build_document():
    doc = setup_document()
    add_cover(doc)
    add_overview(doc)
    add_preparation(doc)
    add_installation(doc)
    add_inventory(doc)
    add_recognition_tests(doc)
    add_other_tests(doc)
    add_acceptance(doc)
    add_records(doc)
    add_alarm_records(doc)
    add_stability(doc)
    add_issue_form(doc)
    add_commands(doc)
    add_signoff(doc)
    doc.core_properties.title = "设备机房监控系统现场测试手册"
    doc.core_properties.subject = "2026-11-12 现场试测版"
    doc.core_properties.author = "设备机房监控系统项目组"
    return doc


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    build_document().save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
