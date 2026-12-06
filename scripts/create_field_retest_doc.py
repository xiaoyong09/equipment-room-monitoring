from pathlib import Path
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


OUT = Path("deploy/field-test-release-20261124/设备机房监控系统现场续测记录-20261124.docx")


def shade(cell, fill):
    props = cell._tc.get_or_add_tcPr()
    node = OxmlElement("w:shd")
    node.set(qn("w:fill"), fill)
    props.append(node)


def borders(table):
    tbl = table._tbl
    props = tbl.tblPr
    border = props.first_child_found_in("w:tblBorders")
    if border is None:
        border = OxmlElement("w:tblBorders")
        props.append(border)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = "w:" + edge
        item = border.find(qn(tag))
        if item is None:
            item = OxmlElement(tag)
            border.append(item)
        item.set(qn("w:val"), "single")
        item.set(qn("w:sz"), "4")
        item.set(qn("w:color"), "D9D9D9")


def table(doc, headers, rows):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    borders(t)
    for cell, text in zip(t.rows[0].cells, headers):
        shade(cell, "1F4E78")
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text)
        r.bold = True
        r.font.color.rgb = RGBColor(255, 255, 255)
        r.font.size = Pt(9)
    for index, row in enumerate(rows):
        cells = t.add_row().cells
        for cell, text in zip(cells, row):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if index % 2:
                shade(cell, "F3F6F8")
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(str(text))
            r.font.size = Pt(9)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def add_bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(3)
    p.add_run(text)


doc = Document()
section = doc.sections[0]
section.top_margin = Inches(0.65)
section.bottom_margin = Inches(0.65)
section.left_margin = Inches(0.7)
section.right_margin = Inches(0.7)

styles = doc.styles
styles["Normal"].font.name = "Microsoft YaHei"
styles["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
styles["Normal"].font.size = Pt(10)
for name, size in (("Title", 20), ("Heading 1", 14), ("Heading 2", 11)):
    styles[name].font.name = "Microsoft YaHei"
    styles[name]._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    styles[name].font.size = Pt(size)
    styles[name].font.color.rgb = RGBColor(0, 0, 0)

title = doc.add_paragraph(style="Title")
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.add_run("设备机房监控系统现场续测记录 2026 11 24")
sub = doc.add_paragraph()
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = sub.add_run("适用于新版离线现场测试包")
run.font.size = Pt(10)
run.font.color.rgb = RGBColor(89, 89, 89)

doc.add_heading("一 测试目的", level=1)
doc.add_paragraph("本记录用于现场人员验证本轮缺陷修复和昨天合入的识别优化。请以真实传感器、物理指针表盘、现场摄像头和真实声源为准；回放样本只能用于功能联调，不能替代最终现场验收。")

doc.add_heading("二 本轮修复摘要", level=1)
table(doc, ["编号", "修复内容", "现场关注点"], [
    ("R01", "MAD 中值绝对中位差过滤支持长时间断线后清空窗口，并允许连续 3 个稳定新值建立新基线。", "单点尖峰应拒绝；持续变更不应永久卡在旧值。"),
    ("R02", "Modbus TCP 同一网关支持多个从站 unit_id；映射级 unit_id 优先，旧网关级配置继续兼容。", "温度、湿度等不同从站均应更新，且地址相同也不能串值。"),
    ("R03", "运维巡检持久化传感器和网关在线/离线状态，界面、告警和数据库保持一致。", "断开后状态应转离线；恢复上报后应转在线并关闭对应离线告警。"),
    ("R04", "指定声纹工况缺少独立 profile 时，若已有聚合自编码器则明确使用 aggregate_fallback。", "结果必须显示兜底标记，不得伪装成工况专属基线。"),
    ("R05", "离线 TTS 初始化显式加入 bundled pywin32 路径和 DLL 目录。", "Windows 现场包无网络时执行语音测试并记录播报结果。"),
    ("R06", "保留指示灯 HSV 校准、摄像头恢复自动关警和指针表多点标定等前序修复。", "必须用真实设备复核，不以代码测试替代。"),
])

doc.add_heading("三 现场测试前准备", level=1)
for item in [
    "在测试机上解压现场包到本地目录，使用包内启动脚本启动后端和前端；确认浏览器能打开系统首页。",
    "记录测试机时间、摄像头编号、网关 IP、Modbus TCP 端口、每个从站 unit_id、传感器设备序列号和物理表盘真值。",
    "不要删除或覆盖 data、logs、evidence 目录；每个用例完成后保存截图、导出记录或告警编号。",
    "现场测试时将“通过、失败、阻塞、未测”写在结果列，并填写证据文件名。未执行的项目不得填写通过。",
]:
    add_bullet(doc, item)

doc.add_heading("四 重点续测用例", level=1)
table(doc, ["用例", "操作步骤", "通过判定", "结果和证据"], [
    ("T01 指针表真值", "选取至少 3 个真实指针表，记录 0%、中点、接近满量程和递减过程的真值；完成多点标定后连续抓拍。", "识别值与人工读数误差在现场约定范围内；低清、反光或遮挡时输出低置信度/拒识，不输出确定错误值。", "□通过 □失败 □阻塞\n证据："),
    ("T02 跨零和递减", "让指针从高值递减并测试跨 0 度边界；确认角度方向和量程映射。", "递减方向不反转，跨零不跳到满量程；异常帧可拒识并保留上一有效值。", "□通过 □失败 □阻塞\n证据："),
    ("T03 MAD 尖峰恢复", "连续发送 20.0、20.1、19.9 后注入一个 35.0，再连续发送 35.0 三次；间隔超过 5 分钟后再发送新值。", "单点 35.0 标记 uncertain/mad_outlier；稳定三次后接受新基线；长间隔首个新值可正常接收。", "□通过 □失败 □阻塞\n证据："),
    ("T04 Modbus 多从站", "同一网关配置两个从站，例如 unit_id 1 温度、unit_id 2 湿度；可使用相同寄存器地址；断开其中一个从站再恢复。", "两个传感器均有独立值；不串值；单从站故障能定位；恢复后网关和传感器状态回 online。", "□通过 □失败 □阻塞\n证据："),
    ("T05 水浸和着火", "使用现场允许的安全模拟方式触发积水 ROI、烟雾/火焰检测；分别确认告警、抓拍、确认和恢复。", "产生正确类型和位置的告警；确认后状态可闭环；恢复条件满足后不重复抖动。严禁使用真实危险火源。", "□通过 □失败 □阻塞\n证据："),
    ("T06 指示灯和摄像头", "对运行灯完成现场 HSV 校准；拔断摄像头取流后恢复；观察离线告警生命周期。", "未校准或过暗区域输出 unknown；恢复取流后离线告警自动关闭。", "□通过 □失败 □阻塞\n证据："),
    ("T07 声纹和 TTS", "现场播放正常设备声源及异常声源；指定未建 profile 的工况执行一次监测；点击语音测试。", "无声/削波/低能量标记 unavailable；聚合模型显示 aggregate_fallback；离线包能实际播报并记录结果。", "□通过 □失败 □阻塞\n证据："),
])

doc.add_heading("五 结果记录", level=1)
table(doc, ["类别", "通过", "部分通过", "失败", "阻塞", "未测", "备注"], [
    ("指针表识别", "", "", "", "", "", ""),
    ("传感器和多从站", "", "", "", "", "", ""),
    ("积水和着火", "", "", "", "", "", ""),
    ("指示灯和摄像头", "", "", "", "", "", ""),
    ("声纹和离线 TTS", "", "", "", "", "", ""),
])

doc.add_heading("六 现场结论和问题闭环", level=1)
doc.add_paragraph("现场结论：□可继续试运行  □限期整改后复测  □阻塞待环境或设备到位  □不通过")
doc.add_paragraph("问题编号、复现条件、发生时间、设备编号、日志路径和截图文件名：")
for _ in range(5):
    doc.add_paragraph("________________________________________________________________________________")

doc.add_heading("七 注意事项", level=1)
for item in [
    "屏幕翻拍指针表可能出现摩尔纹、反光和透视变形；此类样本应记录为低置信度或待优化，不得直接作为高准确率结论。",
    "积水、着火、烟雾等测试必须采用现场批准的安全模拟方案；真实火源和可能损害设备的进水操作禁止执行。",
    "如发现状态显示与告警不一致，先导出当前页面和后端日志，再重启服务；不要直接清空数据库。",
]:
    add_bullet(doc, item)

footer = section.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer.add_run("设备机房监控系统现场续测记录 | 2026-11-24").font.size = Pt(8)

OUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(OUT)
print(OUT)
