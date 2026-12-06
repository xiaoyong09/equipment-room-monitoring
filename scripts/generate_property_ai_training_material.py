from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageDraw, ImageFont, ImageOps
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "docs" / "training-materials"
ASSET_DIR = OUTPUT_DIR / "assets"
OUTPUT_PATH = OUTPUT_DIR / "物业工程AI应用培训演示素材与讲师手册-2026-09.docx"

FONT_REGULAR = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_BOLD = Path(r"C:\Windows\Fonts\msyhbd.ttc")

NAVY = "17324D"
BLUE = "2E74B5"
TEAL = "087F8C"
GOLD = "A86F12"
RED = "B42318"
GREEN = "277A4A"
INK = "1F2933"
MUTED = "667085"
LIGHT_BLUE = "E8EEF5"
LIGHT_TEAL = "E8F4F3"
LIGHT_GOLD = "FFF4D8"
LIGHT_RED = "FDECEC"
LIGHT_GRAY = "F2F4F7"
WHITE = "FFFFFF"
GRID = "CDD5DF"

# compact_reference_guide preset, with a named Chinese typography override.
PAGE_WIDTH_DXA = 12240
PAGE_HEIGHT_DXA = 15840
MARGIN_DXA = 1440
CONTENT_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
CELL_MARGIN_TOP_BOTTOM = 80
CELL_MARGIN_START_END = 120


def rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(hex_color)


def set_run_font(
    run,
    *,
    size: float = 10.5,
    bold: bool = False,
    color: str = INK,
    italic: bool = False,
    font_name: str = "Microsoft YaHei",
) -> None:
    run.bold = bold
    run.italic = italic
    run.font.name = font_name
    run.font.size = Pt(size)
    run.font.color.rgb = rgb(color)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:eastAsia"), font_name)
    rfonts.set(qn("w:cs"), font_name)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:shd"))
    if existing is not None:
        tc_pr.remove(existing)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_margins(cell, top: int = 80, start: int = 120, bottom: int = 80, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        tag = "w:" + edge
        node = tc_mar.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_dxa: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths_dxa: Sequence[int], *, indent_dxa: int = TABLE_INDENT_DXA) -> None:
    if sum(widths_dxa) != CONTENT_WIDTH_DXA:
        raise ValueError(f"Column widths must total {CONTENT_WIDTH_DXA}, got {sum(widths_dxa)}")
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr

    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
    tbl_w.set(qn("w:type"), "dxa")

    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent_dxa))
    tbl_ind.set(qn("w:type"), "dxa")

    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)

    for row in table.rows:
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
        for idx, cell in enumerate(row.cells):
            set_cell_width(cell, widths_dxa[idx])
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_table_borders(table, color: str = GRID, size: int = 6) -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = "w:" + edge
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(size))
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def mark_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = rgb(INK)
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Microsoft YaHei")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Microsoft YaHei")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25

    style_specs = {
        "Title": (30, NAVY, 0, 8, 1.0),
        "Subtitle": (14, MUTED, 0, 18, 1.15),
        "Heading 1": (16, BLUE, 18, 10, 1.1),
        "Heading 2": (13, BLUE, 14, 7, 1.1),
        "Heading 3": (12, NAVY, 10, 5, 1.1),
        "Caption": (9, MUTED, 4, 8, 1.05),
    }
    for style_name, (size, color, before, after, spacing) in style_specs.items():
        style = doc.styles[style_name]
        style.font.name = "Microsoft YaHei"
        style.font.size = Pt(size)
        style.font.color.rgb = rgb(color)
        style._element.rPr.rFonts.set(qn("w:ascii"), "Microsoft YaHei")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Microsoft YaHei")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.line_spacing = spacing

    for style_name in ("Heading 1", "Heading 2", "Heading 3"):
        doc.styles[style_name].font.bold = True

    for style_name in ("List Bullet", "List Number"):
        style = doc.styles[style_name]
        style.font.name = "Microsoft YaHei"
        style.font.size = Pt(10.25)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.paragraph_format.left_indent = Inches(0.375)
        style.paragraph_format.first_line_indent = Inches(-0.188)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.25

    configure_header_footer(section)


def configure_header_footer(section) -> None:
    header = section.header
    p = header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run("物业工程 AI 应用培训 | 演示素材与讲师手册")
    set_run_font(run, size=8.5, bold=True, color=MUTED)

    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(0)
    run = p.add_run("内部培训资料  |  ")
    set_run_font(run, size=8.5, color=MUTED)
    field_begin = OxmlElement("w:fldChar")
    field_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    field_sep = OxmlElement("w:fldChar")
    field_sep.set(qn("w:fldCharType"), "separate")
    text_run = OxmlElement("w:t")
    text_run.text = "1"
    field_end = OxmlElement("w:fldChar")
    field_end.set(qn("w:fldCharType"), "end")
    run._r.append(field_begin)
    run._r.append(instr)
    run._r.append(field_sep)
    run._r.append(text_run)
    run._r.append(field_end)


def add_page_break(doc: Document) -> None:
    # Attach the break to the preceding paragraph so a full page cannot push a
    # standalone break paragraph onto the next page and create a blank page.
    if doc.paragraphs:
        doc.paragraphs[-1].add_run().add_break(WD_BREAK.PAGE)
    else:
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def add_kicker(doc: Document, text: str, *, color: str = TEAL, after: float = 4) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, size=10, bold=True, color=color)


def add_title(doc: Document, text: str, *, subtitle: str | None = None) -> None:
    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, size=30, bold=True, color=NAVY)
    if subtitle:
        sp = doc.add_paragraph(style="Subtitle")
        sr = sp.add_run(subtitle)
        set_run_font(sr, size=14, color=MUTED)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_heading(text, level=level)
    p.paragraph_format.keep_with_next = True
    for run in p.runs:
        set_run_font(run, size={1: 16, 2: 13, 3: 12}.get(level, 11), bold=True, color=BLUE if level < 3 else NAVY)


def add_label(doc: Document, text: str, *, color: str = TEAL) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, size=10.5, bold=True, color=color)


def add_para(
    doc: Document,
    text: str,
    *,
    bold: bool = False,
    color: str = INK,
    size: float = 10.5,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
    after: float = 6,
    italic: bool = False,
) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.25
    run = p.add_run(text)
    set_run_font(run, size=size, bold=bold, color=color, italic=italic)


def add_bullets(doc: Document, items: Iterable[str], *, compact: bool = False) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.left_indent = Inches(0.375)
        p.paragraph_format.first_line_indent = Inches(-0.188)
        p.paragraph_format.space_after = Pt(2.5 if compact else 4)
        p.paragraph_format.line_spacing = 1.18 if compact else 1.25
        run = p.add_run(item)
        set_run_font(run, size=10 if compact else 10.25)


def add_numbers(doc: Document, items: Iterable[str]) -> None:
    numbering = doc.part.numbering_part.element
    style_num_id = doc.styles["List Number"]._element.pPr.numPr.numId.val
    abstract_num_id = numbering.num_having_numId(style_num_id).abstractNumId.val
    num = numbering.add_num(abstract_num_id)
    num.add_lvlOverride(ilvl=0).add_startOverride(1)
    num_id = num.numId
    for item in items:
        p = doc.add_paragraph(style="List Number")
        num_pr = p._p.get_or_add_pPr().get_or_add_numPr()
        num_pr.get_or_add_ilvl().val = 0
        num_pr.get_or_add_numId().val = num_id
        p.paragraph_format.left_indent = Inches(0.375)
        p.paragraph_format.first_line_indent = Inches(-0.188)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.25
        run = p.add_run(item)
        set_run_font(run, size=10.25)


def add_callout(doc: Document, label: str, text: str, *, kind: str = "info") -> None:
    palette = {
        "info": (LIGHT_BLUE, BLUE),
        "action": (LIGHT_TEAL, TEAL),
        "warning": (LIGHT_GOLD, GOLD),
        "risk": (LIGHT_RED, RED),
        "success": ("EAF6EE", GREEN),
    }
    fill, accent = palette[kind]
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [CONTENT_WIDTH_DXA])
    set_table_borders(table, color=fill, size=2)
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.2
    r1 = p.add_run(label + "  ")
    set_run_font(r1, size=10.2, bold=True, color=accent)
    r2 = p.add_run(text)
    set_run_font(r2, size=10.2, color=INK)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)


def set_cell_text(cell, text: object, *, bold: bool = False, color: str = INK, fill: str | None = None, center: bool = False) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.12
    run = p.add_run(str(text))
    set_run_font(run, size=8.8, bold=bold, color=color)
    if fill:
        set_cell_shading(cell, fill)


def add_table(
    doc: Document,
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
    widths_dxa: Sequence[int],
    *,
    header_fill: str = LIGHT_BLUE,
    compact: bool = False,
) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    set_table_geometry(table, widths_dxa)
    set_table_borders(table)
    mark_repeat_table_header(table.rows[0])
    for idx, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[idx], header, bold=True, color=NAVY, fill=header_fill, center=True)
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        fill = WHITE if row_index % 2 == 0 else "FAFBFC"
        for idx, value in enumerate(values):
            set_cell_text(cells[idx], value, fill=fill, center=(idx == 0 and compact))
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)


def set_picture_alt(inline_shape, title: str, description: str) -> None:
    doc_pr = inline_shape._inline.docPr
    doc_pr.set("name", title)
    doc_pr.set("title", title)
    doc_pr.set("descr", description)


def prepare_embedded_image(path: Path) -> Path:
    """Create a compact, deterministic copy suitable for Word embedding."""
    if path.parent == ASSET_DIR and path.name.startswith(("ai_", "room_")):
        return path
    digest = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:10]
    is_photo = path.suffix.lower() in {".jpg", ".jpeg"}
    target = ASSET_DIR / f"embed-{path.stem}-{digest}{'.jpg' if is_photo else '.png'}"
    if target.exists() and target.stat().st_mtime >= path.stat().st_mtime:
        return target
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).copy()
        image.thumbnail((1800, 1500), Image.Resampling.LANCZOS)
        if is_photo:
            image.convert("RGB").save(target, format="JPEG", quality=88, optimize=True, progressive=True)
        else:
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGB")
            image.save(target, format="PNG", optimize=True, compress_level=9)
    return target


def add_picture(doc: Document, path: Path, caption: str, *, width: float = 6.25, alt: str | None = None) -> None:
    if not path.exists():
        raise FileNotFoundError(path)
    embedded_path = prepare_embedded_image(path)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(3)
    shape = p.add_run().add_picture(str(embedded_path), width=Inches(width))
    set_picture_alt(shape, caption[:60], alt or caption)
    cp = doc.add_paragraph(style="Caption")
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.paragraph_format.keep_with_next = False
    run = cp.add_run(caption)
    set_run_font(run, size=9, color=MUTED)


def add_slide_header(doc: Document, number: int, title: str, minutes: int, purpose: str) -> None:
    add_kicker(doc, f"建议 PPT 第 {number:02d} 页  |  建议用时 {minutes} 分钟", color=TEAL)
    p = doc.add_heading(title, level=1)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(6)
    for run in p.runs:
        set_run_font(run, size=18, bold=True, color=NAVY)
    add_callout(doc, "本页目的", purpose, kind="info")


def add_slide_sections(
    doc: Document,
    *,
    screen_points: Sequence[str],
    speaker_notes: Sequence[str],
    interaction: str | None = None,
    caution: str | None = None,
) -> None:
    add_label(doc, "页面要点（建议投屏文字）")
    add_bullets(doc, screen_points, compact=True)
    add_label(doc, "讲师讲稿（可直接使用）", color=BLUE)
    for note in speaker_notes:
        add_para(doc, note, size=10.25, after=5)
    if interaction:
        add_callout(doc, "互动 / 演示", interaction, kind="action")
    if caution:
        add_callout(doc, "讲师提醒", caution, kind="warning")


def rounded_box(draw: ImageDraw.ImageDraw, xy, fill: str, outline: str, radius: int = 22, width: int = 3) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill="#" + fill, outline="#" + outline, width=width)


def fit_text(draw: ImageDraw.ImageDraw, text: str, box_width: int, font_path: Path, start_size: int, min_size: int = 24) -> ImageFont.FreeTypeFont:
    for size in range(start_size, min_size - 1, -1):
        font = ImageFont.truetype(str(font_path), size)
        if draw.textbbox((0, 0), text, font=font)[2] <= box_width:
            return font
    return ImageFont.truetype(str(font_path), min_size)


def generate_ai_loop_diagram() -> Path:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    output = ASSET_DIR / "ai_property_closed_loop.png"
    image = Image.new("RGB", (1700, 820), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = ImageFont.truetype(str(FONT_BOLD), 54)
    subtitle_font = ImageFont.truetype(str(FONT_REGULAR), 28)
    box_title_font = ImageFont.truetype(str(FONT_BOLD), 34)
    box_text_font = ImageFont.truetype(str(FONT_REGULAR), 25)
    arrow_font = ImageFont.truetype(str(FONT_BOLD), 44)
    draw.text((70, 45), "物业工程 AI 的完整闭环", font=title_font, fill="#" + NAVY)
    draw.text((70, 118), "价值不在单次识别，而在异常从发现到复盘的全过程可追踪。", font=subtitle_font, fill="#" + MUTED)

    boxes = [
        ("感知", "摄像头 / 传感器\n音频 / 网关", BLUE, LIGHT_BLUE),
        ("识别", "ROI / OCR\n状态与异常检测", TEAL, LIGHT_TEAL),
        ("判断", "阈值 / 组合规则\n时序与置信度", GOLD, LIGHT_GOLD),
        ("处置", "告警 / 派单\n确认与现场处理", RED, LIGHT_RED),
        ("改进", "复核 / 样本回灌\n阈值与模型优化", GREEN, "EAF6EE"),
    ]
    start_x, y, box_w, box_h, gap = 65, 255, 280, 235, 55
    for idx, (head, body, accent, fill) in enumerate(boxes):
        x = start_x + idx * (box_w + gap)
        rounded_box(draw, (x, y, x + box_w, y + box_h), fill, accent)
        draw.text((x + 28, y + 30), head, font=box_title_font, fill="#" + accent)
        draw.multiline_text((x + 28, y + 96), body, font=box_text_font, fill="#" + INK, spacing=14)
        if idx < len(boxes) - 1:
            draw.text((x + box_w + 8, y + 90), "→", font=arrow_font, fill="#98A2B3")

    rounded_box(draw, (70, 575, 1630, 735), LIGHT_GRAY, GRID, radius=18, width=2)
    draw.text((105, 608), "工程原则", font=box_title_font, fill="#" + NAVY)
    rule_text = "AI 负责持续观察、筛选和提示；工程人员负责安全确认、专业判断与受控处置。"
    rule_font = fit_text(draw, rule_text, 1250, FONT_BOLD, 34)
    draw.text((315, 612), rule_text, font=rule_font, fill="#" + RED)
    image.save(output, quality=95)
    return output


def generate_room_strategy_diagram() -> Path:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    output = ASSET_DIR / "room_strategy_map.png"
    image = Image.new("RGB", (1700, 980), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = ImageFont.truetype(str(FONT_BOLD), 50)
    head_font = ImageFont.truetype(str(FONT_BOLD), 28)
    text_font = ImageFont.truetype(str(FONT_REGULAR), 22)
    draw.text((65, 42), "不同机房，不同风险，不同 AI 组合", font=title_font, fill="#" + NAVY)
    draw.text((65, 112), "先按失效后果与现场信号选能力，再谈模型与平台。", font=text_font, fill="#" + MUTED)
    rooms = [
        ("配电房", "电参量、指示灯、开关档位、温升、烟火", BLUE, LIGHT_BLUE),
        ("水泵房", "压力、液位、启停/故障、积水、异响", TEAL, LIGHT_TEAL),
        ("消防泵房", "自动状态、管网压力、故障灯、联动信号", RED, LIGHT_RED),
        ("暖通机房", "温湿度、压差、冷凝水、振动/噪声、能耗", GOLD, LIGHT_GOLD),
        ("电梯机房", "控制柜状态、温度、异响、进水、烟雾", "6B5AA6", "F0EDFA"),
        ("弱电机房", "温湿度、UPS、空调、烟雾、漏水、门禁", GREEN, "EAF6EE"),
        ("发电机房", "油压/水温、电池、模式、烟气、声学变化", "4A6572", "EEF2F4"),
    ]
    cols, rows = 2, 4
    box_w, box_h = 760, 155
    start_x, start_y, gap_x, gap_y = 65, 205, 55, 42
    for idx, (room, signals, accent, fill) in enumerate(rooms):
        col, row = idx % cols, idx // cols
        x = start_x + col * (box_w + gap_x)
        y = start_y + row * (box_h + gap_y)
        rounded_box(draw, (x, y, x + box_w, y + box_h), fill, accent, radius=20, width=3)
        draw.text((x + 26, y + 24), room, font=head_font, fill="#" + accent)
        draw.text((x + 26, y + 82), signals, font=text_font, fill="#" + INK)
    image.save(output, quality=95)
    return output


def build_document() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    loop_diagram = generate_ai_loop_diagram()
    room_diagram = generate_room_strategy_diagram()

    doc = Document()
    configure_document(doc)

    # Cover: workshop_agenda pattern adapted for a Chinese technical training pack.
    add_kicker(doc, "物业工程技术人员专题培训", color=GOLD, after=12)
    add_title(doc, "AI 在物业工程管理中的应用", subtitle="面向各类设备机房的场景化解决方案、系统演示与落地方法")
    add_callout(doc, "培训定位", "不是算法课，而是帮助工程人员建立“选场景、看结果、做处置、会验收”的实操判断框架。", kind="action")
    add_table(
        doc,
        ["对象", "建议时长", "适用形式"],
        [["物业工程主管、运行值班、维修技工、项目工程负责人", "约 60 分钟", "集中培训 / 班前会 / 系统上线宣贯"]],
        [4200, 1800, 3360],
        header_fill=LIGHT_GOLD,
    )
    add_para(doc, "版本：2026 年 9 月 | 基于当前设备机房监控系统功能与现场样本整理", color=MUTED, size=9.5, after=18)
    add_picture(doc, room_diagram, "培训主线：不同机房采用不同的 AI 感知与告警组合。", width=6.2)
    add_para(doc, "使用说明：本文档既是 PPT 制作素材，也是逐页讲师手册。每页均标注建议用时；系统截图中的点位、时间和数据为测试/演示信息，以现场正式版本和项目制度为准。", italic=True, color=MUTED, size=9.5)

    add_page_break(doc)
    add_heading(doc, "一、60 分钟课程设计", level=1)
    add_callout(doc, "课程目标", "让学员在课后能说清 AI 能解决什么、不能解决什么；能按机房特点提出点位方案；能看懂告警证据并完成闭环。", kind="info")
    add_table(
        doc,
        ["模块", "时间", "核心内容", "建议页码"],
        [
            ["开场与认知", "6 分钟", "为什么需要 AI；AI 能力地图", "1-3"],
            ["系统与技术路径", "7 分钟", "闭环架构；系统界面；ROI 方法", "4-6"],
            ["各类机房场景", "21 分钟", "7 类机房逐一讲解", "7-13"],
            ["多模态与闭环", "7 分钟", "声学监测；告警处置", "14-15"],
            ["大模型与边界", "6 分钟", "Copilot/生成式 AI；人机边界", "16-17"],
            ["落地与练习", "13 分钟", "试点验收；情景演练与总结", "18-19"],
        ],
        [1900, 1200, 4460, 1800],
    )
    add_heading(doc, "课前准备", level=2)
    add_bullets(doc, [
        "准备一个熟悉的真实机房作为贯穿案例，最好有摄像头、控制柜和至少一类传感器。",
        "确认演示账号、系统网络和截图脱敏；现场演示失败时可直接使用本文档内截图继续授课。",
        "让学员提前带一份本项目机房清单或巡检表，最后 7 分钟用于现场映射。",
        "明确安全口径：AI 告警不是操作票，不替代持证作业、消防确认、电梯维保或高压操作规程。",
    ])
    add_heading(doc, "建议的授课节奏", level=2)
    add_numbers(doc, [
        "先讲业务问题，再讲 AI 名词。每一种能力都要回答“发现什么、证据是什么、谁来处理”。",
        "机房场景页用“风险 -> 信号 -> AI -> 告警 -> 人工动作”五步讲法，避免只罗列功能。",
        "强调连续稳定性而非单张识别：现场至少观察多个时段、不同照明和维护状态。",
        "结尾让学员完成一个点位设计小练习，检验其是否真正理解。",
    ])

    add_page_break(doc)
    add_heading(doc, "二、PPT 逐页素材与讲师讲稿", level=1)
    add_para(doc, "以下 19 页内容合计约 60 分钟。页面要点适合直接放入 PPT；讲师讲稿可按现场熟悉程度删减。", color=MUTED)

    # Slide 1
    add_slide_header(doc, 1, "AI 不是替代工程人员，而是延长工程人员的眼睛、耳朵和记忆", 1, "建立培训基调，消除“AI 会不会替代人”和“装个算法就能无人值守”的误解。")
    add_slide_sections(
        doc,
        screen_points=[
            "持续看：摄像头、仪表、指示灯、积水、烟火",
            "持续听：泵、风机、电梯曳引机、发电机的声音变化",
            "持续记：趋势、截图、告警、处置和复核",
            "人负责：安全确认、专业诊断、受控操作与责任闭环",
        ],
        speaker_notes=[
            "物业工程管理的难点不是完全看不见，而是无法做到每个机房、每个关键点位、每一分钟都有人盯守。AI 最现实的角色，是先把大量正常画面和正常声音过滤掉，把值得人关注的异常推到前面。",
            "今天不讲“万能 AI”，而讲可落地的组合：摄像头和传感器负责采集，ROI/小模型/规则负责高频识别，工程人员完成确认和处置，大模型则用于配置辅助、复盘和文档生成。",
        ],
        interaction="开场举手：大家所在项目中，夜间最担心但最难连续盯住的是哪一类机房？",
    )

    # Slide 2
    add_page_break(doc)
    add_slide_header(doc, 2, "本次培训结束后，你应该能做到四件事", 2, "把学习目标转成工程人员可执行的能力。")
    add_slide_sections(
        doc,
        screen_points=[
            "能判断：某个问题适合视觉、传感器、声学还是多源融合",
            "能设计：为不同机房选关键点位、ROI 与告警规则",
            "能处置：看懂证据，完成确认、派单、处理和复核",
            "能验收：用漏报、误报、时延、在线率和闭环率评价效果",
        ],
        speaker_notes=[
            "技术人员不需要先学会训练模型，但必须学会提对需求。例如“监控水泵房”太宽泛；“监控 1 号泵出口压力表、故障灯、手自动旋钮和集水坑积水，并在两个信号同时异常时升级告警”才是可实施需求。",
            "评价 AI 也不能只看一次演示是否识别正确。工程现场要看长期在线、光照变化、遮挡、抖动、网络中断和设备维护后的恢复能力。",
        ],
    )

    # Slide 3
    add_page_break(doc)
    add_slide_header(doc, 3, "为什么机房管理需要 AI：四个长期矛盾", 3, "从物业工程真实工作矛盾切入，说明 AI 的价值边界。")
    add_slide_sections(
        doc,
        screen_points=[
            "点位多、人员少：人工巡检有间隔，异常可能发生在两次巡检之间",
            "信号弱、后果重：轻微渗水、慢性偏压、闪烁故障灯常被忽略",
            "系统多、信息散：视频、BA、消防、门禁、工单之间缺少统一证据链",
            "发现不等于闭环：还要确认、派单、处理、复核、留痕",
        ],
        speaker_notes=[
            "AI 最适合处理的是“高频、重复、可观察、规则相对清晰”的任务，例如定时读取表计、识别灯态、判断地面是否出现积水。",
            "AI 不擅长独立承担复杂因果诊断。例如压力下降可能来自泄漏、阀门操作、泵故障、传感器漂移或工况切换，需要工程人员结合系统图和现场情况判断。",
        ],
        caution="不要以减少巡检人员为唯一目标。更可靠的目标是缩短异常发现时间、提高证据完整性、减少重复抄表和漏项。",
    )

    # Slide 4
    add_page_break(doc)
    add_slide_header(doc, 4, "当前 AI 在物业工程中的能力地图", 3, "帮助学员区分视觉、时序、声学和生成式 AI，各自放在正确位置。")
    add_table(
        doc,
        ["能力", "适合解决", "典型物业场景", "主要限制"],
        [
            ["计算机视觉", "目标/状态/画面变化", "仪表、灯态、开关、积水、烟火", "怕遮挡、反光、角度和画面漂移"],
            ["时序与规则", "阈值、趋势、组合条件", "温湿度、压力、能耗、离线", "依赖稳定采集和正确阈值"],
            ["声学 AI", "声音相似度与异常变化", "泵、风机、轴承、曳引机", "受环境噪声和工况切换影响"],
            ["生成式 AI", "自然语言、总结、知识辅助", "配置草案、日报、复盘、问答", "可能出错，必须复核并限制权限"],
        ],
        [1700, 2200, 3200, 2260],
    )
    add_slide_sections(
        doc,
        screen_points=["高频识别优先使用本地小模型、ROI 与规则", "高价值低频任务可使用大模型辅助", "多源一致比单一模型“置信度很高”更可靠"],
        speaker_notes=[
            "物业机房不是要选一个最先进的模型包打天下，而是要把不同技术放到合适的任务上。每天成千上万次的表计读取更适合稳定、低成本、可离线的 ROI 算法；复杂报告和复盘摘要才适合大模型。",
            "当视频显示积水、漏水传感器也触发、现场值班员又确认时，证据强度远高于单一画面判断。工程上要追求证据组合，而不是迷信单个置信度数字。",
        ],
    )

    # Slide 5
    add_page_break(doc)
    add_slide_header(doc, 5, "从看见异常到闭环处置：系统必须连成一条链", 4, "解释完整系统价值，避免把 AI 误解为孤立识别插件。")
    add_picture(doc, loop_diagram, "图 1  物业工程 AI 闭环：感知、识别、判断、处置、改进。", width=6.25)
    add_slide_sections(
        doc,
        screen_points=["每条告警至少回答：哪里、什么异常、何时、证据、优先级、责任人", "每次处置至少留下：确认、动作、结果、复核、恢复时间", "误报和漏报都要回到点位、阈值、样本或模型调整"],
        speaker_notes=[
            "识别只是闭环中的第二步。没有位置、截图、阈值、责任人和处理记录，识别正确也难以形成管理价值。",
            "系统要保留原始证据和处理轨迹，便于交接班、事故复盘、供应商质保和管理分析。对于火烟、消防和电梯等高风险场景，证据链比“自动化程度”更重要。",
        ],
    )

    # Slide 6
    add_page_break(doc)
    add_slide_header(doc, 6, "本系统如何承载：资源、识别、告警、值守、健康", 3, "用真实系统界面建立整体认知。")
    add_picture(doc, PROJECT_ROOT / "dashboard-after-ai.png", "图 2  系统监控面板：汇总摄像头、传感器、待处理告警和系统健康。测试数据仅作界面示例。", width=6.25)
    add_picture(doc, PROJECT_ROOT / "cameras-verified.png", "图 3  摄像头管理：按机房、风险模板和识别任务组织点位，并支持启动分析和 ROI 测试。", width=6.25)
    add_slide_sections(
        doc,
        screen_points=["资产与点位统一归属到站点/机房", "摄像头、传感器、网关、音频源统一查看在线状态", "识别结果进入告警与值守大屏", "系统健康页检查模型、存储、任务和备份"],
        speaker_notes=["讲系统时不要按菜单逐项念功能，而要沿一条异常路径演示：先找到机房和摄像头，再看 ROI 结果，然后进入告警详情，最后完成处置。"],
        interaction="演示建议：任选一台摄像头，现场展示“列表 -> 详情 -> ROI 测试 -> 告警详情”的路径。",
    )

    # Slide 7
    add_page_break(doc)
    add_slide_header(doc, 7, "配电房：先盯运行状态，再谈智能诊断", 3, "针对高后果电气场景，强调视觉读表、状态识别和多源确认。")
    add_table(
        doc,
        ["典型风险", "可观测信号", "AI 组合", "人员动作"],
        [
            ["电压/电流异常", "指针表、数字表、智能电表", "视觉读表 + 网关数据 + 趋势规则", "核对工况和上级电源，按制度排查"],
            ["柜体故障状态", "故障灯、跳闸灯、运行灯", "灯态识别 + 连续帧确认", "核对保护信息，禁止仅凭图像复位"],
            ["手/自动或分合位异常", "选择开关、断路器位置指示", "开关档位识别 + 作业计划比对", "确认是否检修或误操作"],
            ["烟火/积水", "画面、烟感、漏水传感器", "视觉 + 传感器关联", "按消防/电气应急预案处置"],
        ],
        [1900, 2400, 2860, 2200],
        compact=True,
    )
    add_picture(doc, PROJECT_ROOT / "samples" / "field-roi" / "site-field5-20260601" / "images" / "76a8ff0c625744baaea025c9ab83229e.jpg", "图 4  现场配电柜样本：同一画面可拆分多个仪表、指示灯和转换开关 ROI。", width=2.75)
    add_slide_sections(
        doc,
        screen_points=["重点点位：进线/母联/重要负荷柜、电容补偿、ATS、环境温湿度", "AI 只提示异常，不执行高压分合闸", "摄像头不能替代红外测温与专业电气试验"],
        speaker_notes=[
            "配电房最有价值的不是让 AI 猜故障原因，而是持续发现“读数超界、状态不一致、异常烟火或积水”这些可核验事实。",
            "例如计划应为自动运行，但画面识别为手动；或电流长期偏离同类回路。系统应先提示并附证据，由值班员结合操作票、保护记录和负荷变化判断。",
        ],
        caution="热缺陷识别需要合适的热成像设备或温度传感器，普通可见光摄像头不能可靠判断接头温升。",
    )

    # Slide 8
    add_page_break(doc)
    add_slide_header(doc, 8, "生活水泵房：把“压力、状态、积水、声音”关联起来", 3, "说明泵房多源融合的典型价值。")
    add_picture(doc, PROJECT_ROOT / "samples" / "field-roi" / "site-field5-20260601" / "images" / "9e94ffd6f593d0b127fdf7888a19a93f.jpg", "图 5  现场水泵控制设备样本：电压、泵电流、手/自动、启停与故障灯均可成为识别点位。", width=4.55)
    add_slide_sections(
        doc,
        screen_points=[
            "典型风险：低压/超压、缺水、泵不启动、频繁启停、跑冒滴漏、异常振动或空转",
            "推荐组合：压力/液位传感器 + 表计 ROI + 灯态/档位 + 地面积水 ROI + 声学基线",
            "关联判断示例：有启动指令 + 运行灯亮 + 压力不上升 -> 优先检查泵、阀门或空转",
        ],
        speaker_notes=[
            "泵房的单一信号很容易误判。压力低可能是高峰用水，也可能是泵未启动、阀门关闭或管网泄漏。将运行灯、压力趋势、泵声音和积水画面放在一起，才能缩小排查范围。",
            "积水识别必须画在真正可能积水的地面区域，并采集干燥基线。反光地坪、阴影、拖布和检修积水都要进入挑战样本。",
        ],
        interaction="让学员说出：本项目水泵房哪一个压力表、哪一个故障灯、哪一块地面最值得先做试点？",
    )

    # Slide 9
    add_page_break(doc)
    add_slide_header(doc, 9, "消防泵房与消防控制设备：宁可审慎确认，也不能草率自动化", 3, "强调消防场景的高风险属性、确认机制和人工责任。")
    add_slide_sections(
        doc,
        screen_points=[
            "重点状态：自动/手动、主备泵、故障、联动、管网压力、水池液位、电源",
            "AI 价值：持续核对“应处状态”和“实际状态”，提前发现配置漂移或离线",
            "告警策略：多源确认、快速通知、保留截图，不以 AI 直接控制消防设备",
            "任何测试、复位、停泵、切换都必须按消防管理制度和授权执行",
        ],
        speaker_notes=[
            "消防系统的重点不只是有没有火，而是关键设备是否长期处于可用状态。例如本应自动的选择开关被留在手动，平时可能不显眼，但在事件发生时后果严重。",
            "火烟视觉识别适合作为传统消防探测的补充证据，不应替代法定消防设施。测试阶段可先只生成候选告警和截图，经过多源或人工确认后再外发，降低误报造成的干扰。",
        ],
        caution="培训中不要演示真实消防设备的远程启停。以历史截图、测试点位或经批准的演练环境为准。",
    )

    # Slide 10
    add_page_break(doc)
    add_slide_header(doc, 10, "暖通机房：从“是否运行”走向“运行是否合理”", 3, "将 AI 与暖通工况、能效和早期异常结合。")
    add_slide_sections(
        doc,
        screen_points=[
            "典型对象：冷水机组、冷冻/冷却泵、风机、冷却塔、板换、集分水器、空调箱",
            "关键数据：供回水温度、压差、流量、阀位、启停、频率、能耗、冷凝水",
            "AI 应用：趋势异常、启停不一致、仪表读取、漏水、异响、能耗偏离基线",
            "判断必须带工况：室外温度、负荷、时段、季节和检修状态",
        ],
        speaker_notes=[
            "暖通机房的异常往往不是“超过固定上限”这么简单。同一供回水温差在不同负荷和季节下意义不同，因此需要把时序数据和运行计划结合。",
            "AI 可以先发现“与过去相似工况相比明显偏离”，但原因可能是换热器污堵、阀门、传感器漂移或控制策略变化。工程师要根据水系统和控制逻辑进一步诊断。",
        ],
        interaction="现场提问：你们项目中哪项数据每天都在抄，但很少形成趋势分析？",
    )

    # Slide 11
    add_page_break(doc)
    add_slide_header(doc, 11, "电梯机房：声学和状态监测只能做早期提示，不能替代专业维保", 3, "明确电梯场景的适用技术与责任边界。")
    add_slide_sections(
        doc,
        screen_points=[
            "可监测：机房温度、控制柜告警灯、门禁、进水/烟雾、曳引机与风机声音变化",
            "适合：异常趋势提示、离线提醒、维护前后对比、事件证据留存",
            "不适合：仅凭声音判定具体部件故障，或替代法定检验和持证维保",
            "采样要区分：待机、启动、匀速、制动、风机开启等不同工况",
        ],
        speaker_notes=[
            "声学模型学习的是“这个点位在某种工况下正常声音的范围”。如果把不同运行阶段混在一起训练，正常启动冲击声也可能被报成异常。",
            "出现声学异常时，系统应提供时间、音频片段、对应电梯和工况，由维保人员结合故障码、运行记录和现场检查判断，不能直接下结论说轴承或制动器损坏。",
        ],
        caution="涉及乘客安全的停梯、盘车、检修等操作，必须执行电梯安全管理制度，AI 不构成操作授权。",
    )

    # Slide 12
    add_page_break(doc)
    add_slide_header(doc, 12, "弱电/网络机房：最重要的是环境、供电和在线连续性", 3, "覆盖弱电、安防、数据通信和小型机柜场景。")
    add_slide_sections(
        doc,
        screen_points=[
            "环境风险：高温高湿、空调停机、漏水、烟雾、杂物遮挡通风",
            "供电风险：UPS 告警、电池异常、旁路/逆变状态、输入输出电参量",
            "网络风险：设备离线、链路抖动、摄像头/网关大面积同时失联",
            "推荐组合：温湿度 + 漏水绳/点式漏水 + UPS 接口/表计 ROI + 在线监测",
        ],
        speaker_notes=[
            "弱电机房的风险通常不是单台服务器性能，而是基础环境和供电连续性。可优先接入空调运行状态、温湿度、UPS 告警、漏水和门禁。",
            "当同一网关下多个点位同时离线，应优先判断网络或网关故障，而不是逐台设备派单。系统要具备告警关联和抑制能力，避免告警风暴。",
        ],
        caution="摄像头要避开屏幕中的敏感账号、网络拓扑和密码信息；录像、截图和云端调用必须满足项目的数据安全要求。",
    )

    # Slide 13
    add_page_break(doc)
    add_slide_header(doc, 13, "发电机房及排水泵房：按“待机、试机、带载”区分工况", 3, "补充备用动力与排水保障场景，强调工况标签。")
    add_table(
        doc,
        ["机房", "重点风险", "推荐 AI 点位", "关键处置逻辑"],
        [
            ["柴油发电机房", "启动失败、油压/水温异常、电池不足、模式错误、泄漏/烟气", "控制屏数字表、手自动、故障灯、地面、声音", "先判断是否试机/带载，再按机组规程确认"],
            ["污水/集水坑泵房", "高液位、泵不启、堵塞、倒灌、积水、异味/异响", "液位、运行灯、压力/电流、积水 ROI、声学", "高液位与泵未运行组合应升级优先级"],
        ],
        [1650, 2820, 2880, 2010],
    )
    add_slide_sections(
        doc,
        screen_points=["同一声音在待机、空载试机和带载时完全不同", "维护、试机、排水高峰应进入系统计划，避免误报", "备用设备长期不运行，更需要定期自检与状态核对"],
        speaker_notes=[
            "备用设备的关键风险是“平时看起来正常，真正需要时启动失败”。因此除了异常监控，还要把周期试机结果、蓄电池状态、模式开关和最近一次成功运行时间纳入管理。",
            "排水场景可用组合规则提升可靠性，例如高液位持续 + 泵运行灯不亮 + 集水坑画面水位上升，比单个液位点告警更有处置意义。",
        ],
    )

    # Slide 14
    add_page_break(doc)
    add_slide_header(doc, 14, "声学 AI：先学正常，再识别偏离", 3, "解释声音异常检测的正确实施方法。")
    add_picture(doc, PROJECT_ROOT / "audio-sources-full-audit.png", "图 6  声纹/音频点位管理：流检测、采集正常声音、开始监测、离线验证和模型训练。测试点位仅作界面示例。", width=5.2)
    add_slide_sections(
        doc,
        screen_points=["建点位 -> 检测音频流 -> 采集正常基线 -> 离线验证 -> 监测", "按设备与工况分别建基线，不把所有声音混在一起", "异常分数只说明“与正常不同”，不直接等于具体故障"],
        speaker_notes=[
            "声学 AI 很适合补充视觉看不到的旋转设备状态，但实施门槛在采样。麦克风位置、环境噪声、门的开闭、其他设备启停都会改变声音。",
            "现场应先定义正常工况并采集多段基线，再用已知异常或扰动做离线验证。系统识别出偏离后，通知人员去看，而不是自动判定轴承、叶轮或皮带的具体故障。",
        ],
    )

    # Slide 15
    add_page_break(doc)
    add_slide_header(doc, 15, "告警闭环：工程人员真正要会用的是证据和流程", 4, "用系统告警详情说明确认、转派、解决与复核。")
    add_picture(doc, PROJECT_ROOT / "docs" / "competition-roadshow-assets" / "04-alarm-detail.png", "图 7  告警详情示例：集中查看告警信息、现场截图、工单和通知记录。", width=6.25)
    add_picture(doc, PROJECT_ROOT / "alarms-verified.png", "图 8  报警记录：支持详情、确认接警、转派、解决和忽略，并显示优先级与超时状态。测试数据仅作界面示例。", width=6.25)
    add_slide_sections(
        doc,
        screen_points=[
            "第一看：告警类型、机房、点位、时间、持续时长和优先级",
            "第二看：截图/数值/声音片段是否与现场工况一致",
            "第三做：确认接警、现场核实、转派或升级",
            "第四记：原因、动作、恢复值、复核人和是否误报",
        ],
        speaker_notes=[
            "“确认接警”只表示有人接手，不等于故障已经消失；“解决”应在现场处置完成并确认状态恢复后执行。",
            "忽略告警也要有原因，例如计划检修、测试告警、已知重复或点位临时停用。长期靠忽略消除噪声，说明阈值、去重或点位配置需要整改。",
        ],
        interaction="演示一条告警：请学员用 30 秒说出“哪里、什么、证据、先做什么、何时升级”。",
    )

    # Slide 16
    add_page_break(doc)
    add_slide_header(doc, 16, "生成式 AI / Copilot：适合做配置助手和复盘助手", 3, "说明大模型的实用位置及受控执行方式。")
    add_slide_sections(
        doc,
        screen_points=[
            "自然语言生成 ROI/阈值配置草案，例如“温度超过 35℃持续 2 分钟报警”",
            "生成告警通知、日报摘要、复测说明和整改建议初稿",
            "先 dry-run 和差异预览，再由人确认写入；保留快照和回滚",
            "大模型不直接修改摄像头地址、密码、设备控制和历史记录",
        ],
        speaker_notes=[
            "生成式 AI 的优势是把工程人员的自然语言转成结构化草案，减少重复录入和文书工作。但它可能理解错对象、单位、阈值或持续时间，所以必须先预览差异。",
            "本系统的思路是默认 dry-run：先告诉操作者将新增、跳过、替换或冲突什么；真正写入要明确确认，并能保留变更前快照。这个原则也适用于其他物业 AI 平台。",
        ],
        caution="任何由大模型生成的阈值、故障原因、处置建议和对外通知都必须由具备相应职责的人员复核。",
    )

    # Slide 17
    add_page_break(doc)
    add_slide_header(doc, 17, "人机边界：哪些事情绝不能只听 AI 的", 3, "形成统一安全底线。")
    add_table(
        doc,
        ["AI 可以", "AI 不应独立完成", "正确做法"],
        [
            ["持续观察并筛选异常", "认定事故原因", "提供证据，交由专业人员诊断"],
            ["生成阈值或配置草案", "未经确认改写生产配置", "差异预览、权限控制、回滚"],
            ["推送告警和建议步骤", "直接执行高风险启停/分合闸", "按操作票、授权和联锁执行"],
            ["总结工单与趋势", "替代法定巡检、检测和维保", "AI 作为补充，不改变法定职责"],
            ["给出置信度或异常分数", "把分数当作事实结论", "结合原始画面、数据和现场确认"],
        ],
        [2800, 3000, 3560],
        header_fill=LIGHT_RED,
    )
    add_slide_sections(
        doc,
        screen_points=["高后果动作必须人工确认", "低置信度不是“没事”，高置信度也不是“已证实”", "模型失效、网络中断和摄像头偏移都要被监控"],
        speaker_notes=["真正可靠的 AI 系统必须能表达“不确定”和“不可用”。画面断流、ROI 被遮挡、摄像头移动、数据长期不更新时，应先报系统健康异常，而不是继续输出看似精确的结果。"],
    )

    # Slide 18
    add_page_break(doc)
    add_slide_header(doc, 18, "如何落地：从一个机房、一个风险、一个闭环开始", 3, "提供可执行的试点和验收路径。")
    add_numbers(doc, [
        "选场景：优先选择后果明确、画面稳定、已有责任人、容易取得正常/异常样本的点位。",
        "做基线：记录机房、设备、工况、人工真值、摄像头位置、光照与网络条件。",
        "配规则：确定阈值、持续时间、去重周期、优先级、通知对象和升级路径。",
        "影子运行：先只记录不外发，连续观察误报、漏报、时延和离线情况。",
        "正式启用：验收通过后逐步开放通知；高风险类型保留人工确认。",
        "持续复盘：设备改造、镜头移动、季节变化和模型升级后重新验证。",
    ])
    add_picture(doc, PROJECT_ROOT / "health-verified.png", "图 9  系统健康：检查模型文件、火烟识别、前端构建、WebSocket、认证、磁盘、备份和后台任务。测试状态仅作界面示例。", width=3.8)
    add_slide_sections(
        doc,
        screen_points=["试点不以“识别成功一次”为验收", "必须同时验收识别、通知、处置和系统健康", "先小范围影子运行，再逐步扩大"],
        speaker_notes=["模型正常不等于链路正常；摄像头、磁盘或后台任务任一失效，都无法形成有效告警，工程验收必须覆盖全链路。"],
    )

    # Slide 19
    add_page_break(doc)
    add_slide_header(doc, 19, "情景演练：为一个水泵房设计最小可行 AI 方案", 7, "用现场练习检验学员能否完成场景拆解，并以四句话收束课程。")
    add_callout(doc, "场景", "地下生活水泵房夜间少人巡查，偶发管接头渗漏；2 号泵曾出现运行灯亮但压力不上升；现场已有摄像头、压力表和漏水传感器。", kind="action")
    add_table(
        doc,
        ["讨论项", "参考答案"],
        [
            ["监测点位", "出口压力表、1/2 号泵运行/故障灯、手自动旋钮、易积水地面、漏水传感器、泵声学点位"],
            ["组合规则", "运行灯亮 + 压力持续不上升；积水画面 + 漏水传感器；高液位 + 泵未运行"],
            ["证据", "异常前后截图、压力趋势、灯态、声音片段、持续时间、设备与位置"],
            ["处置", "确认接警 -> 现场核实 -> 按规程检查阀门/泵/管路 -> 排水防滑 -> 复核恢复 -> 记录原因"],
            ["验收", "不同光照与工况下的准确性、检测时延、重复告警、断流/离线、闭环记录完整性"],
        ],
        [2200, 7160],
    )
    add_label(doc, "课程收束：请记住四句话", color=GOLD)
    add_bullets(doc, [
        "先定义机房风险，再选 AI；不要先买模型再找场景。",
        "高频识别用 ROI、规则和小模型打底，大模型用于低频高价值辅助。",
        "单一识别不是结论，多源证据和人工确认决定处置。",
        "真正的价值是更早发现、更快响应、更完整留痕和持续改进。",
    ])
    add_callout(doc, "留给学员", "课后请从本项目任选一个机房，提交 1 张点位照片 + 3 个拟监测信号 + 1 条组合告警规则。", kind="success")

    # Appendices
    add_page_break(doc)
    add_heading(doc, "三、各类机房 AI 应用速查表", level=1)
    add_para(doc, "本表用于项目勘察和点位初选。实际点位、阈值和处置动作必须依据设备资料、项目制度、现行法规及现场验证确定。", color=MUTED)
    room_rows = [
        ["高低压配电房", "电气故障、温升、烟火、进水、状态误置", "表计、灯、开关、温湿度、烟感、积水", "视觉 + 传感器 + 规则", "误报导致告警疲劳；普通相机不能测温"],
        ["生活/消防泵房", "低压、高液位、泵故障、空转、泄漏", "压力/液位、启停灯、手自动、积水、声音", "传感器 + ROI + 声学", "检修排水和地面反光需标记工况"],
        ["暖通机房", "温差/压差异常、冷凝水、能效下降、异响", "温压流、电流频率、阀位、积水、声音", "时序 + 规则 + 视觉/声学", "必须引入季节、负荷和运行计划"],
        ["电梯机房", "温度、进水、烟雾、控制柜告警、异响", "温湿度、门禁、灯态、漏水、声音", "传感器 + 视觉 + 声学", "不替代检验和持证维保"],
        ["弱电/网络机房", "高温、UPS/空调异常、漏水、烟雾、离线", "温湿度、UPS、空调、漏水、在线率", "接口数据 + 规则 + 视觉", "注意隐私、账号和拓扑信息"],
        ["发电机房", "启动失败、油水温/电池异常、模式错误、泄漏", "控制屏、灯态、开关、地面、声音", "视觉 + 传感器 + 声学", "待机/试机/带载基线必须分开"],
        ["污水/排水泵房", "高液位、堵塞、泵不启、倒灌、积水", "液位、运行灯、电流、画面、声音", "传感器 + ROI + 规则", "污渍、泡沫、昆虫和照明变化可能干扰"],
    ]
    add_table(doc, ["机房", "主要风险", "优先信号", "推荐组合", "注意事项"], room_rows, [1500, 2200, 2380, 1500, 1780], compact=True)

    add_heading(doc, "四、ROI 与现场画面配置速查", level=1)
    add_picture(doc, PROJECT_ROOT / "docs" / "competition-roadshow-assets" / "02-water-leak-roi.png", "图 10  积水 ROI 示例：只框选真实易积水区域，并建立干燥基线。", width=5.4)
    add_picture(doc, PROJECT_ROOT / "docs" / "competition-roadshow-assets" / "03-meter-indicator-runtime.png", "图 11  仪表与指示灯 ROI 示例：同一控制柜可拆分多个独立目标并查看运行结果。", width=5.4)
    add_picture(doc, PROJECT_ROOT / "samples" / "field-roi" / "site-field5-20260601" / "images" / "3da56800b0b85488537170d4a2b3948e.jpg", "图 12  现场混合仪表样本：指针表、数字温湿度和指示灯应分别配置，不能用一个大框代替。", width=4.9)
    add_table(
        doc,
        ["对象", "正确框选", "常见错误", "复测重点"],
        [
            ["数字表", "只框显示窗，保留少量边界", "把单位、标签、反光边框一起框入", "位数、小数、量程、夜间曝光"],
            ["指针表", "框完整表盘和中心点", "只框针尖或混入旁边仪表", "中心、角度、量程、指针颜色"],
            ["指示灯", "框灯珠主体和少量灯罩", "混入文字、邻灯和强反光", "亮/灭/闪烁、不同照明"],
            ["选择开关", "框旋钮/拨杆与可判方向", "只框标签或过小局部", "自动/手动/开/关、遮挡"],
            ["积水区域", "框真实易积水地面并采干燥基线", "整幅画面或包含大面积反光", "拖布、阴影、检修水、低照度"],
        ],
        [1500, 2850, 2850, 2160],
    )
    add_callout(doc, "现场规则", "配置后至少连续观察多个时段；设备更换、摄像头移位、照明改造、柜门状态变化后必须重新验证。", kind="warning")

    add_page_break(doc)
    add_heading(doc, "五、告警处置口袋卡", level=1)
    add_callout(doc, "记忆口诀", "先保人身安全，再核对位置与证据；先确认是否真实，再判断影响范围；先按制度处置，再在系统中闭环。", kind="risk")
    add_numbers(doc, [
        "接警：确认机房、设备、点位、告警类型、等级和发生时间。",
        "看证据：查看原图/截图、数值趋势、灯态、声音片段、在线状态和关联告警。",
        "判紧急性：涉及火烟、高压、消防、电梯困人、严重进水等情况时立即按应急预案升级。",
        "现场确认：携带合适工具和防护用品，遵守两人作业、挂牌上锁、操作票等项目要求。",
        "处置：记录到场时间、现场现象、采取措施、影响范围和需要协同的单位。",
        "复核：确认异常消除、数值恢复、告警不再重复，并由适当人员复核。",
        "反馈：若为误报，标记原因并回传样本；若为漏报，保存原始证据并启动整改。",
    ])
    add_table(
        doc,
        ["情况", "不应做", "应当做"],
        [
            ["AI 显示火烟", "远程看一眼就直接判定误报", "核对多源信号并按消防流程快速现场确认"],
            ["表计读数异常", "立即修改阈值让告警消失", "对比原图、现场表计和其他测点，先确认真值"],
            ["某点频繁报警", "长期点击忽略", "检查 ROI、光照、阈值、去重、工况和样本"],
            ["多个点同时离线", "逐个派单", "先检查共同网关、交换机、供电和服务健康"],
        ],
        [1900, 3280, 4180],
        header_fill=LIGHT_GOLD,
    )

    add_page_break(doc)
    add_heading(doc, "六、试点验收指标与记录模板", level=1)
    add_para(doc, "建议将验收拆成“识别质量、系统可靠性、流程闭环、现场可维护性”四组，不以单次演示结果代替持续验证。")
    add_table(
        doc,
        ["维度", "指标", "建议记录方式", "判断要点"],
        [
            ["识别质量", "漏报率、误报率、状态准确率、表计误差", "人工真值逐条对照；保留困难样本", "按机房、点位、工况分开统计"],
            ["响应", "检测时延、通知时延、接警时长、闭环时长", "系统时间戳与工单记录", "高优先级场景单独评价"],
            ["可靠性", "摄像头/网关在线率、任务成功率、磁盘与备份", "系统健康日报、离线记录", "避免模型正常但链路失效"],
            ["告警质量", "重复告警、告警风暴、可解释证据、优先级", "抽查告警详情和关联规则", "每条告警应能指导下一步动作"],
            ["可维护性", "ROI 重校准、模型回滚、权限与审计、人员掌握度", "演练与操作抽测", "人员变化后仍能持续运行"],
        ],
        [1600, 2500, 2800, 2460],
    )
    add_heading(doc, "现场验收记录（可直接打印填写）", level=2)
    add_table(
        doc,
        ["项目", "记录"],
        [
            ["站点 / 机房 / 设备", ""],
            ["监测风险与目标", ""],
            ["数据源 / 摄像头 / ROI", ""],
            ["阈值、持续时间、去重与优先级", ""],
            ["正常样本与异常/挑战样本", ""],
            ["识别、通知、处置和恢复结果", ""],
            ["遗留问题、责任人、完成时间", ""],
        ],
        [2600, 6760],
    )

    add_page_break(doc)
    add_heading(doc, "七、讲师常见问答", level=1)
    qa = [
        ("Q1：AI 准确率达到多少才能上线？", "没有统一数字。要按风险、点位和工况设门槛。高风险场景更关注漏报并要求多源/人工确认；低风险节能场景可以先做趋势提示。必须同时评估误报、时延、在线率和闭环。"),
        ("Q2：有了 AI 还要人工巡检吗？", "要。AI 可提高巡检频次并筛选异常，但不能覆盖触摸、嗅觉、紧固、润滑、绝缘、法定检测和复杂诊断，也不能替代项目制度规定的巡检。"),
        ("Q3：摄像头已经有了，为什么还要传感器？", "视频擅长看状态和环境，传感器擅长持续测量。两者互相校验，可降低遮挡、反光、断流或单点故障造成的不确定性。"),
        ("Q4：为什么不把所有视频交给大模型分析？", "全天候大模型视频理解通常带来更高的算力、带宽、时延、隐私和运营成本。固定点位的高频任务更适合本地 ROI、小模型和规则，大模型用于复杂低频任务。"),
        ("Q5：误报很多怎么办？", "先分原因：画面/网络、ROI、阈值、工况标签、重复规则、样本覆盖或模型。不要简单提高阈值；提高阈值可能把漏报一起增加。"),
        ("Q6：设备检修或镜头移动后要做什么？", "暂停或标记维护工况，恢复后重新检查画面、ROI、基线、阈值和告警链路，并留存复测记录。"),
    ]
    for question, answer in qa:
        add_label(doc, question, color=NAVY)
        add_para(doc, answer, size=10.25)

    add_page_break(doc)
    add_heading(doc, "八、术语表", level=1)
    add_table(
        doc,
        ["术语", "工程化解释"],
        [
            ["ROI", "画面中的重点识别区域。将一个控制柜拆成表计、指示灯、开关等独立区域。"],
            ["OCR", "把数字显示窗中的字符转成可计算的读数。"],
            ["置信度", "模型对当前判断的把握程度，不等于事实概率，也不能替代现场确认。"],
            ["基线", "设备在已知正常工况下的图像、声音或数值范围，用于发现偏离。"],
            ["多源融合", "把视频、传感器、音频、网关和人工确认组合判断。"],
            ["影子运行", "系统识别并记录，但暂不触发正式外发或高影响动作，用于验证。"],
            ["dry-run", "只预览将发生的配置变化，不真正写入生产系统。"],
            ["回滚", "配置或模型变更出现问题时，恢复到上一稳定版本。"],
            ["告警去重", "同一异常持续期间不重复创建大量相同告警。"],
            ["告警闭环", "从发现、确认、派单、处理到复核和记录完成的全过程。"],
        ],
        [1900, 7460],
    )

    add_heading(doc, "九、材料来源与使用边界", level=1)
    add_bullets(doc, [
        "系统功能与界面依据本工作区当前项目代码、部署调试手册、现场复测说明、路演材料和验收文档整理。",
        "图片来源为本项目现有系统截图与现场样本；测试账号、点位、时间和数据不代表正式项目运行状态。",
        "涉及消防、电气、电梯、特种设备和应急处置时，以现行法律法规、设备说明书、项目管理制度和持证人员判断为准。",
        "建议每次系统升级、模型切换或现场改造后更新本培训材料中的截图、菜单路径和验收口径。",
    ])
    add_callout(doc, "最终结论", "AI 的合格标准不是“看起来聪明”，而是长期稳定、证据可查、责任清楚、异常能闭环、失效可发现、变更可回退。", kind="success")

    doc.core_properties.title = "AI 在物业工程管理中的应用：培训演示素材与讲师手册"
    doc.core_properties.subject = "面向物业工程技术人员的 60 分钟培训材料"
    doc.core_properties.author = "设备机房监控系统项目组"
    doc.core_properties.keywords = "物业工程, AI, 设备机房, 培训, ROI, 告警闭环"
    doc.core_properties.comments = "基于当前系统功能与现场样本整理；现场阈值和处置以项目制度为准。"

    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


if __name__ == "__main__":
    path = build_document()
    print(path)
