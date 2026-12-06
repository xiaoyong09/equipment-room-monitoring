from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "training-materials" / "assets" / "generated"
FONT_REGULAR = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_BOLD = Path(r"C:\Windows\Fonts\msyhbd.ttc")

W, H = 1600, 900
BG = "#F4F7FA"
WHITE = "#FFFFFF"
INK = "#17232E"
NAVY = "#17344D"
TEAL = "#16877E"
CYAN = "#287FA5"
GREEN = "#3B8966"
ORANGE = "#D89032"
RED = "#C94F4B"
MUTED = "#607383"
BORDER = "#D8E1E8"
PALE_BLUE = "#E8F2F7"
PALE_TEAL = "#E5F3F0"
PALE_ORANGE = "#F8EFE2"
PALE_RED = "#F8E9E8"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size=size)


def new_canvas(title: str, subtitle: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, W, 16), fill=TEAL)
    draw.text((70, 46), title, font=font(42, True), fill=NAVY)
    draw.text((72, 108), subtitle, font=font(21), fill=MUTED)
    return image, draw


def footer(draw: ImageDraw.ImageDraw, source: str = "基于两个项目现有功能梳理") -> None:
    draw.line((70, 850, 1530, 850), fill=BORDER, width=2)
    draw.text((70, 861), f"应用场景示意图  |  {source}", font=font(16), fill=MUTED)


def round_box(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    fill: str = WHITE,
    outline: str = BORDER,
    radius: int = 18,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def pill(draw: ImageDraw.ImageDraw, xy: tuple[int, int, int, int], text: str, color: str) -> None:
    draw.rounded_rectangle(xy, radius=18, fill=color)
    box = draw.textbbox((0, 0), text, font=font(18, True))
    tw = box[2] - box[0]
    th = box[3] - box[1]
    x1, y1, x2, y2 = xy
    draw.text(((x1 + x2 - tw) / 2, (y1 + y2 - th) / 2 - 2), text, font=font(18, True), fill=WHITE)


def wrapped(draw: ImageDraw.ImageDraw, text: str, xy: tuple[int, int], max_width: int, size: int = 22,
            fill: str = INK, bold: bool = False, spacing: int = 8) -> int:
    f = font(size, bold)
    lines: list[str] = []
    current = ""
    for paragraph in text.split("\n"):
        for char in paragraph:
            trial = current + char
            if current and draw.textlength(trial, font=f) > max_width:
                lines.append(current)
                current = char
            else:
                current = trial
        lines.append(current)
        current = ""
    if lines and lines[-1] == "":
        lines.pop()
    draw.multiline_text(xy, "\n".join(lines), font=f, fill=fill, spacing=spacing)
    return len(lines) * (size + spacing)


def arrow(draw: ImageDraw.ImageDraw, start: tuple[int, int], end: tuple[int, int], color: str = TEAL,
          width: int = 5) -> None:
    draw.line((start, end), fill=color, width=width)
    ex, ey = end
    sx, sy = start
    if abs(ex - sx) >= abs(ey - sy):
        sign = 1 if ex > sx else -1
        points = [(ex, ey), (ex - sign * 18, ey - 10), (ex - sign * 18, ey + 10)]
    else:
        sign = 1 if ey > sy else -1
        points = [(ex, ey), (ex - 10, ey - sign * 18), (ex + 10, ey - sign * 18)]
    draw.polygon(points, fill=color)


def card_title(draw: ImageDraw.ImageDraw, x: int, y: int, number: str, title: str, color: str) -> None:
    draw.ellipse((x, y, x + 48, y + 48), fill=color)
    nb = draw.textbbox((0, 0), number, font=font(22, True))
    draw.text((x + 24 - (nb[2] - nb[0]) / 2, y + 20 - (nb[3] - nb[1]) / 2), number,
              font=font(22, True), fill=WHITE)
    draw.text((x + 62, y + 5), title, font=font(25, True), fill=NAVY)


def cover_crop(path: Path, size: tuple[int, int], crop: tuple[int, int, int, int] | None = None) -> Image.Image:
    img = Image.open(path).convert("RGB")
    if crop:
        img = img.crop(crop)
    target_w, target_h = size
    scale = max(target_w / img.width, target_h / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)
    left = max(0, (img.width - target_w) // 2)
    top = max(0, (img.height - target_h) // 2)
    return img.crop((left, top, left + target_w, top + target_h))


def save(image: Image.Image, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image.save(OUT / name, optimize=True)


def unified_architecture() -> None:
    image, draw = new_canvas(
        "普通摄像机如何变成物业AI感知终端",
        "不更换前端摄像机，在后端增加抽帧、ROI、场景模型和业务规则",
    )
    stages = [
        ("1", "既有摄像机/NVR", "RTSP副码流\n固定机位优先", CYAN),
        ("2", "边缘采集", "画质检查\n按需抽帧", TEAL),
        ("3", "AI识别", "目标检测\nROI结构化", GREEN),
        ("4", "业务规则", "连续多帧\n持续时间/去重", ORANGE),
        ("5", "处置闭环", "告警证据\n通知/工单/复核", RED),
    ]
    x_positions = [70, 375, 680, 985, 1290]
    for i, ((num, title, detail, color), x) in enumerate(zip(stages, x_positions)):
        round_box(draw, (x, 220, x + 235, 430), WHITE, BORDER)
        draw.ellipse((x + 82, 244, x + 152, 314), fill=color)
        nb = draw.textbbox((0, 0), num, font=font(30, True))
        draw.text((x + 117 - (nb[2] - nb[0]) / 2, 278 - (nb[3] - nb[1]) / 2), num,
                  font=font(30, True), fill=WHITE)
        tb = draw.textbbox((0, 0), title, font=font(24, True))
        draw.text((x + 117 - (tb[2] - tb[0]) / 2, 330), title, font=font(24, True), fill=NAVY)
        db = draw.multiline_textbbox((0, 0), detail, font=font(19), spacing=7, align="center")
        draw.multiline_text((x + 117 - (db[2] - db[0]) / 2, 372), detail, font=font(19), fill=MUTED,
                            spacing=7, align="center")
        if i < len(stages) - 1:
            arrow(draw, (x + 245, 325), (x_positions[i + 1] - 12, 325), NAVY, 4)

    round_box(draw, (110, 500, 770, 760), PALE_TEAL, "#B9DAD5")
    pill(draw, (140, 530, 305, 570), "设备机房", TEAL)
    draw.text((140, 598), "看设备状态", font=font(28, True), fill=NAVY)
    wrapped(draw, "仪表读数  ·  指示灯  ·  开关档位\n积水/火烟  ·  人员进入", (140, 650), 570, 23, INK)

    round_box(draw, (830, 500, 1490, 760), PALE_BLUE, "#BCD6E4")
    pill(draw, (860, 530, 1065, 570), "小区公共区域", CYAN)
    draw.text((860, 598), "看人员、车辆和物品事件", font=font(28, True), fill=NAVY)
    wrapped(draw, "电梯挡门/大件  ·  通道堵塞\n违停/占道  ·  垃圾  ·  夜间入侵", (860, 650), 570, 23, INK)
    footer(draw)
    save(image, "01-普通摄像机AI统一架构.png")


def two_project_map() -> None:
    image, draw = new_canvas(
        "一套视频底座，覆盖物业两大业务域",
        "设备设施监管关注“状态是否正常”，公共区域监管关注“事件是否发生并持续”",
    )
    round_box(draw, (650, 265, 950, 600), NAVY, NAVY)
    draw.text((738, 310), "普通", font=font(33, True), fill=WHITE)
    draw.text((705, 360), "摄像机/NVR", font=font(33, True), fill=WHITE)
    draw.line((720, 444, 880, 444), fill="#6FA2BE", width=3)
    draw.text((713, 480), "统一接入", font=font(23), fill="#D8EBF5")
    draw.text((713, 522), "统一告警", font=font(23), fill="#D8EBF5")

    left_items = [
        ("配电房", "表计、灯态、档位", TEAL),
        ("水泵/消防泵房", "压力、运行、积水", GREEN),
        ("空调/电梯机房", "控制柜、火烟、人员", CYAN),
        ("发电机/弱电房", "状态、环境、异响联动", ORANGE),
    ]
    right_items = [
        ("电梯轿厢", "大件、挡门、困人、电动车", CYAN),
        ("楼道/消防通道", "堵塞、堆物、垃圾、烟火", RED),
        ("地库/出入口", "违停、占道、倾倒、入侵", ORANGE),
        ("公共区域", "跌倒、聚集、环境事件", GREEN),
    ]
    draw.text((70, 200), "设备机房监控系统", font=font(30, True), fill=TEAL)
    draw.text((1115, 200), "物业小区AI监控平台", font=font(30, True), fill=CYAN)
    for i, (title, detail, color) in enumerate(left_items):
        y = 265 + i * 128
        round_box(draw, (70, y, 545, y + 100), WHITE, BORDER)
        draw.rectangle((70, y, 82, y + 100), fill=color)
        draw.text((105, y + 17), title, font=font(23, True), fill=NAVY)
        draw.text((105, y + 57), detail, font=font(18), fill=MUTED)
        arrow(draw, (555, y + 50), (635, 410 + (i - 1.5) * 18), color, 3)
    for i, (title, detail, color) in enumerate(right_items):
        y = 265 + i * 128
        round_box(draw, (1055, y, 1530, y + 100), WHITE, BORDER)
        draw.rectangle((1518, y, 1530, y + 100), fill=color)
        draw.text((1085, y + 17), title, font=font(23, True), fill=NAVY)
        draw.text((1085, y + 57), detail, font=font(18), fill=MUTED)
        arrow(draw, (1045, y + 50), (965, 410 + (i - 1.5) * 18), color, 3)
    footer(draw)
    save(image, "02-双项目场景地图.png")


def capability_boundary() -> None:
    image, draw = new_canvas(
        "普通摄像机的能力边界",
        "能看见的交给视觉AI，无法可靠看见的用IoT或声纹补充，安全责任仍由人承担",
    )
    columns = [
        (70, "摄像机可以直接完成", "看得见", GREEN, PALE_TEAL,
         ["仪表读数与指示灯状态", "开关档位和控制面板", "积水、烟火、杂物堆放", "人员、车辆和物品事件", "画面遮挡、模糊和断流"]),
        (565, "需要补充采集", "看不准/看不到", ORANGE, PALE_ORANGE,
         ["精确温湿度和液位", "隐藏管路压力与流量", "设备内部故障干接点", "振动、轴承与机械异响", "电气温升和局部放电"]),
        (1060, "不能替代", "管理与安全底线", RED, PALE_RED,
         ["法定巡检和持证维保", "消防主机及法定信号", "授权停送电和设备操作", "专业故障诊断与应急决策", "事故责任和人工复核"]),
    ]
    for x, title, tag, color, pale, items in columns:
        round_box(draw, (x, 205, x + 470, 785), WHITE, BORDER)
        draw.rounded_rectangle((x, 205, x + 470, 305), radius=18, fill=pale)
        draw.text((x + 28, 232), title, font=font(27, True), fill=NAVY)
        pill(draw, (x + 285, 235, x + 442, 275), tag, color)
        for i, item in enumerate(items):
            y = 345 + i * 83
            draw.ellipse((x + 32, y + 3, x + 54, y + 25), fill=color)
            draw.text((x + 72, y), item, font=font(22), fill=INK)
    footer(draw)
    save(image, "03-普通摄像机能力边界.png")


def machine_room_observation() -> None:
    image, draw = new_canvas(
        "机房视觉AI：把工程人员的观察点变成结构化数据",
        "现场实拍负责证明对象真实存在，ROI截图负责解释系统如何读取和判断",
    )
    img_dir = ROOT / "docs" / "training-materials" / "assets"
    panel = cover_crop(img_dir / "embed-9e94ffd6f593d0b127fdf7888a19a93f-d1982d870b.jpg", (690, 505))
    meters = cover_crop(img_dir / "embed-76a8ff0c625744baaea025c9ab83229e-9127042bd0.jpg", (360, 240), (0, 0, 844, 900))
    water = cover_crop(ROOT / "docs" / "competition-roadshow-assets" / "02-water-leak-roi.png", (360, 240),
                       (35, 145, 1640, 735))
    image.paste(panel, (70, 220))
    image.paste(meters, (805, 220))
    image.paste(water, (1170, 220))
    draw.rectangle((70, 220, 760, 725), outline=WHITE, width=4)
    draw.rectangle((805, 220, 1165, 460), outline=WHITE, width=4)
    draw.rectangle((1170, 220, 1530, 460), outline=WHITE, width=4)
    pill(draw, (90, 240, 215, 280), "现场实拍", TEAL)
    pill(draw, (825, 240, 950, 280), "仪表灯态", CYAN)
    pill(draw, (1190, 240, 1328, 280), "积水ROI", ORANGE)

    round_box(draw, (805, 500, 1530, 725), WHITE, BORDER)
    callouts = [
        ("①", "读数", "指针表、数字表转为数值", CYAN),
        ("②", "状态", "运行灯、故障灯转为状态", TEAL),
        ("③", "档位", "自动/手动/停止形成规则", ORANGE),
        ("④", "环境", "地面ROI持续变化确认积水", RED),
    ]
    for i, (num, title, detail, color) in enumerate(callouts):
        col, row = i % 2, i // 2
        x = 835 + col * 345
        y = 525 + row * 92
        draw.ellipse((x, y, x + 42, y + 42), fill=color)
        draw.text((x + 8, y + 5), num, font=font(19, True), fill=WHITE)
        draw.text((x + 56, y), title, font=font(21, True), fill=NAVY)
        draw.text((x + 56, y + 34), detail, font=font(17), fill=MUTED)
    round_box(draw, (70, 746, 1530, 824), NAVY, NAVY)
    draw.text((98, 766), "关键方法：固定机位 + 小范围ROI + 连续帧确认 + 每个点位独立报警规则",
              font=font(26, True), fill=WHITE)
    footer(draw, "现场照片与项目ROI截图重新编排")
    save(image, "04-机房视觉AI观察图.png")


def room_strategy_matrix() -> None:
    image, draw = new_canvas(
        "不同设备机房，摄像机的观察重点不同",
        "先按机房风险选择任务，再决定是否增加IoT和声纹，避免所有摄像机全任务运行",
    )
    x = [70, 330, 780, 1160, 1530]
    headers = ["机房", "摄像机重点", "补充采集", "推荐判断逻辑"]
    for i in range(4):
        draw.rectangle((x[i], 205, x[i + 1], 270), fill=NAVY if i == 0 else "#244B66")
        tb = draw.textbbox((0, 0), headers[i], font=font(21, True))
        draw.text(((x[i] + x[i + 1] - (tb[2] - tb[0])) / 2, 223), headers[i], font=font(21, True), fill=WHITE)
    rows = [
        ("配电房", "表计、故障灯、开关档位、火烟", "温升、局放、干接点", "异常状态连续确认；火烟优先"),
        ("水泵/消防泵房", "压力表、运行/故障灯、自动状态、积水", "液位、流量、启停反馈", "积水ROI持续；状态组合校验"),
        ("空调机房", "控制柜、冷凝水、火烟、人员进入", "温湿度、能耗、压差", "环境与设备状态联合判断"),
        ("电梯机房/发电机房", "控制面板、火烟、非授权进入", "振动、异响、油位", "视觉告警联动声音与设备信号"),
        ("弱电机房", "机柜灯态、烟雾、门区、堆物", "UPS、网络设备告警", "门区与设备告警关联复核"),
    ]
    colors = [TEAL, GREEN, CYAN, ORANGE, RED]
    for r, row in enumerate(rows):
        y1, y2 = 270 + r * 106, 376 + r * 106
        fill = WHITE if r % 2 == 0 else "#EDF2F5"
        for i in range(4):
            draw.rectangle((x[i], y1, x[i + 1], y2), fill=fill, outline=BORDER, width=1)
        draw.rectangle((70, y1, 82, y2), fill=colors[r])
        wrapped(draw, row[0], (98, y1 + 31), 210, 21, NAVY, True, 4)
        wrapped(draw, row[1], (354, y1 + 20), 400, 19, INK, False, 5)
        wrapped(draw, row[2], (804, y1 + 20), 330, 19, INK, False, 5)
        wrapped(draw, row[3], (1184, y1 + 20), 320, 19, INK, False, 5)
    footer(draw)
    save(image, "05-分机房低成本监管策略.png")


def community_timeline() -> None:
    image, draw = new_canvas(
        "小区动态事件：单帧识别不等于正式告警",
        "通过区域、连续多帧和持续时间，把正常经过与真正异常区分开",
    )
    stages = [
        ("0秒", "目标进入ROI", "检测到人、车或物品", CYAN),
        ("连续多帧", "状态保持", "过滤瞬时经过和画面噪声", TEAL),
        ("超过时限", "规则成立", "挡门、堵塞、滞留或占道", ORANGE),
        ("形成事件", "证据闭环", "前后帧、短视频、位置与时间", RED),
    ]
    for i, (time, title, detail, color) in enumerate(stages):
        x = 70 + i * 380
        round_box(draw, (x, 225, x + 330, 455), WHITE, BORDER)
        pill(draw, (x + 25, 250, x + 145, 290), time, color)
        draw.text((x + 25, 320), title, font=font(27, True), fill=NAVY)
        wrapped(draw, detail, (x + 25, 370), 280, 19, MUTED)
        if i < 3:
            arrow(draw, (x + 337, 340), (x + 373, 340), color, 4)

    scenarios = [
        ("电梯", "挡门、困人、大件、电动车持续出现", TEAL),
        ("消防通道", "杂物持续占用，而不是行人经过", RED),
        ("地库车道", "车辆进入禁停区并持续停留", ORANGE),
        ("单元门", "门扇持续开启或门口长期堆物", CYAN),
    ]
    for i, (name, detail, color) in enumerate(scenarios):
        x = 70 + i * 380
        round_box(draw, (x, 520, x + 330, 725), PALE_BLUE if i % 2 == 0 else WHITE, BORDER)
        draw.rectangle((x, 520, x + 330, 532), fill=color)
        draw.text((x + 25, 560), name, font=font(25, True), fill=NAVY)
        wrapped(draw, detail, (x + 25, 614), 280, 20, INK)
    round_box(draw, (260, 760, 1340, 825), NAVY, NAVY)
    draw.text((316, 778), "推荐规则 = 目标类别 × 指定区域 × 连续帧 × 持续时间 × 告警去重",
              font=font(24, True), fill=WHITE)
    footer(draw)
    save(image, "06-小区动态事件时序判断.png")


def low_cost_topology() -> None:
    image, draw = new_canvas(
        "低成本落地：利旧前端，新增边缘智能",
        "识别使用副码流和按需抽帧，主码流保留给人工回看与取证",
    )
    blocks = [
        (70, 245, 330, 505, "既有前端", ["普通IP摄像机", "模拟摄像机经DVR", "原有NVR录像"], CYAN),
        (430, 245, 690, 505, "边缘接入", ["RTSP/ONVIF", "画质与断流检测", "分组和限流"], TEAL),
        (790, 245, 1050, 505, "AI分析", ["副码流抽帧", "ROI裁剪", "轻量模型+规则"], GREEN),
        (1150, 245, 1410, 505, "业务平台", ["告警和证据", "通知与工单", "复核和统计"], ORANGE),
    ]
    for i, (x1, y1, x2, y2, title, items, color) in enumerate(blocks):
        round_box(draw, (x1, y1, x2, y2), WHITE, BORDER)
        draw.rounded_rectangle((x1, y1, x2, y1 + 78), radius=18, fill=color)
        draw.rectangle((x1, y1 + 58, x2, y1 + 78), fill=color)
        tb = draw.textbbox((0, 0), title, font=font(27, True))
        draw.text(((x1 + x2 - (tb[2] - tb[0])) / 2, y1 + 22), title, font=font(27, True), fill=WHITE)
        for j, item in enumerate(items):
            draw.ellipse((x1 + 30, y1 + 108 + j * 58, x1 + 48, y1 + 126 + j * 58), fill=color)
            draw.text((x1 + 65, y1 + 100 + j * 58), item, font=font(19), fill=INK)
        if i < len(blocks) - 1:
            arrow(draw, (x2 + 12, 375), (blocks[i + 1][0] - 12, 375), NAVY, 5)

    savings = [
        ("摄像机利旧", "不要求前端自带AI"),
        ("副码流识别", "降低网络与解码压力"),
        ("ROI分析", "只看业务关键区域"),
        ("分级采样", "高风险优先，低风险降频"),
        ("本地处理", "降低云费用与隐私风险"),
    ]
    for i, (title, detail) in enumerate(savings):
        x = 70 + i * 300
        round_box(draw, (x, 590, x + 270, 735), PALE_TEAL if i % 2 == 0 else PALE_BLUE, BORDER)
        draw.text((x + 22, 617), title, font=font(23, True), fill=NAVY)
        wrapped(draw, detail, (x + 22, 667), 226, 18, MUTED)
    footer(draw)
    save(image, "07-普通摄像机低成本部署拓扑.png")


def closed_loop() -> None:
    image, draw = new_canvas(
        "AI价值不止是识别，而是把问题闭环",
        "视觉为主证据，IoT和声纹按需补充；每次人工复核都反哺规则和样本",
    )
    nodes = [
        ("发现", "摄像机ROI\nIoT/声纹补充", CYAN),
        ("确认", "连续帧\n持续时间/多源关联", TEAL),
        ("告警", "等级/去重\n截图与短视频", ORANGE),
        ("处置", "通知责任人\n转派工单", RED),
        ("复核", "有效/误报\n完成与关闭", GREEN),
        ("优化", "困难样本\n阈值/模型更新", NAVY),
    ]
    cx, cy, radius = 800, 500, 240
    positions = [
        (cx, cy - radius),
        (cx + 245, cy - 120),
        (cx + 245, cy + 120),
        (cx, cy + radius),
        (cx - 245, cy + 120),
        (cx - 245, cy - 120),
    ]
    for i, ((title, detail, color), (x, y)) in enumerate(zip(nodes, positions)):
        round_box(draw, (x - 150, y - 78, x + 150, y + 78), WHITE, color, 22, 4)
        pill(draw, (x - 128, y - 55, x - 50, y - 18), f"{i + 1}", color)
        draw.text((x - 32, y - 55), title, font=font(25, True), fill=NAVY)
        db = draw.multiline_textbbox((0, 0), detail, font=font(18), spacing=5, align="center")
        draw.multiline_text((x - (db[2] - db[0]) / 2, y - 3), detail, font=font(18), fill=MUTED,
                            spacing=5, align="center")
        nx, ny = positions[(i + 1) % len(positions)]
        sx = int(x + (nx - x) * 0.38)
        sy = int(y + (ny - y) * 0.38)
        ex = int(x + (nx - x) * 0.62)
        ey = int(y + (ny - y) * 0.62)
        arrow(draw, (sx, sy), (ex, ey), color, 4)
    draw.ellipse((680, 360, 920, 600), fill=NAVY)
    draw.text((735, 405), "物业AI", font=font(31, True), fill=WHITE)
    draw.text((712, 458), "事件闭环", font=font(38, True), fill=WHITE)
    draw.text((725, 525), "可追溯  可复盘", font=font(18), fill="#CFE2ED")
    footer(draw)
    save(image, "08-物业AI告警处置闭环.png")


def main() -> None:
    generators: Iterable[callable] = (
        unified_architecture,
        two_project_map,
        capability_boundary,
        machine_room_observation,
        room_strategy_matrix,
        community_timeline,
        low_cost_topology,
        closed_loop,
    )
    for generator in generators:
        generator()
    print(f"Generated 8 illustrations in {OUT}")


if __name__ == "__main__":
    main()
