const fs = require("fs");
const path = require("path");
const vm = require("vm");
const PptxGenJS = require("pptxgenjs");

const ROOT = path.resolve(__dirname, "..");
const SOURCE = path.join(ROOT, "scripts", "generate_camera_ai_property_training_docx.js");
const OUT = path.join(
  ROOT,
  "docs",
  "training-materials",
  "普通摄像机赋能物业AI监管培训课件-完善版-2026-09.pptx",
);

const EQUIPMENT_ASSETS = path.join(ROOT, "docs", "competition-roadshow-assets");
const COMMUNITY_ROOT = "H:\\物业小区AI监控平台";
const COMMUNITY_AUDIT = path.join(
  COMMUNITY_ROOT,
  "apps",
  "web",
  "output",
  "platform-page-audit-after",
);

const C = {
  navy: "17344D",
  navy2: "0F2638",
  teal: "16877E",
  cyan: "287FA5",
  green: "3B8966",
  orange: "D89032",
  red: "C94F4B",
  ink: "17232E",
  muted: "607383",
  border: "D8E1E8",
  paleBlue: "E8F2F7",
  paleTeal: "E5F3F0",
  paleOrange: "F8EFE2",
  paleRed: "F8E9E8",
  white: "FFFFFF",
  light: "F4F7FA",
  gray: "EEF2F5",
};

const FONT = "Microsoft YaHei";
const W = 13.333;
const H = 7.5;

function loadTrainingSlides() {
  let source = fs.readFileSync(SOURCE, "utf8");
  source = source.replace(
    /main\(\)\.catch\([\s\S]*$/,
    "globalThis.__trainingSlides = slides;",
  );
  const sandbox = {
    require,
    __dirname: path.dirname(SOURCE),
    console,
    process,
  };
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: SOURCE });
  return sandbox.__trainingSlides;
}

function sectionOf(n) {
  if (n <= 8) return { code: "01", name: "普通摄像机 AI 化原理", color: C.teal };
  if (n <= 15) return { code: "02", name: "设备机房差异化应用", color: C.cyan };
  if (n <= 19) return { code: "03", name: "小区公共区域应用", color: C.green };
  if (n <= 22) return { code: "04", name: "闭环、优势与实施", color: C.orange };
  return { code: "05", name: "演练与答疑", color: C.red };
}

function noLine() {
  return { color: C.white, transparency: 100 };
}

function addText(slide, text, options) {
  slide.addText(text, {
    fontFace: FONT,
    color: C.ink,
    margin: 0,
    breakLine: false,
    fit: "shrink",
    ...options,
  });
}

function addRect(slide, x, y, w, h, fill, line = C.border, radius = false) {
  slide.addShape(radius ? pptx.ShapeType.roundRect : pptx.ShapeType.rect, {
    x, y, w, h,
    rectRadius: radius ? 0.06 : undefined,
    fill: { color: fill },
    line: line ? { color: line, width: 0.8 } : noLine(),
  });
}

function addHeader(slide, item) {
  const section = sectionOf(item.n);
  slide.background = { color: C.white };
  addRect(slide, 0, 0, W, 0.18, section.color, null);
  addText(slide, `${section.code}  ${section.name}`, {
    x: 0.55, y: 0.28, w: 4.5, h: 0.26,
    fontSize: 10.5, bold: true, color: section.color,
  });
  addText(slide, item.title, {
    x: 0.55, y: 0.6, w: 12.15, h: 0.46,
    fontSize: item.title.length > 24 ? 24 : 28,
    bold: true, color: C.navy,
  });
  addText(slide, item.objective, {
    x: 0.55, y: 1.15, w: 12.1, h: 0.28,
    fontSize: 11.5, italic: true, color: C.muted,
  });
  addText(slide, "设备机房监控系统 × 物业小区AI监控平台", {
    x: 0.55, y: 7.18, w: 5.8, h: 0.16,
    fontSize: 8.5, color: C.muted,
  });
  addText(slide, `${String(item.n).padStart(2, "0")} / 23`, {
    x: 11.7, y: 7.16, w: 1.05, h: 0.18,
    fontSize: 8.5, color: C.muted, align: "right",
  });
}

function addNotes(slide, item) {
  const notes = [
    `建议用时：${item.time}分钟`,
    `本页目标：${item.objective}`,
    "",
    "讲师讲解建议：",
    ...item.notes.map((x) => `- ${x}`),
  ];
  if (item.caution) notes.push("", `边界提醒：${item.caution}`);
  if (item.interaction) notes.push("", `互动建议：${item.interaction}`);
  slide.addNotes(notes.join("\n"));
}

function pngDimensions(filePath) {
  const data = fs.readFileSync(filePath);
  if (data.toString("ascii", 1, 4) !== "PNG") {
    throw new Error(`Only PNG images are expected: ${filePath}`);
  }
  return { width: data.readUInt32BE(16), height: data.readUInt32BE(20) };
}

function containBox(filePath, box) {
  const dim = pngDimensions(filePath);
  const imageRatio = dim.width / dim.height;
  const boxRatio = box.w / box.h;
  if (imageRatio > boxRatio) {
    const h = box.w / imageRatio;
    return { x: box.x, y: box.y + (box.h - h) / 2, w: box.w, h };
  }
  const w = box.h * imageRatio;
  return { x: box.x + (box.w - w) / 2, y: box.y, w, h: box.h };
}

function addContainedImage(slide, filePath, box, altText) {
  addRect(slide, box.x, box.y, box.w, box.h, C.light, C.border, true);
  const fit = containBox(filePath, {
    x: box.x + 0.08,
    y: box.y + 0.08,
    w: box.w - 0.16,
    h: box.h - 0.16,
  });
  slide.addImage({ path: filePath, ...fit, altText });
}

function addSourceTag(slide, text, box, kind = "project") {
  const palette = {
    project: [C.navy, C.white],
    demo: [C.orange, C.white],
    illustration: [C.teal, C.white],
  }[kind];
  addRect(slide, box.x, box.y, box.w, box.h, palette[0], null, true);
  addText(slide, text, {
    x: box.x + 0.1, y: box.y + 0.06, w: box.w - 0.2, h: box.h - 0.12,
    fontSize: 8.5, bold: true, color: palette[1], align: "center", valign: "mid",
  });
}

function addLabeledImage(slide, filePath, box, label, kind = "project", altText = label) {
  addContainedImage(slide, filePath, box, altText);
  const labelW = Math.min(box.w - 0.24, Math.max(1.35, label.length * 0.12 + 0.55));
  addSourceTag(slide, label, {
    x: box.x + 0.14, y: box.y + 0.14, w: labelW, h: 0.34,
  }, kind);
}

function addMiniCard(slide, box, title, body, color = C.teal, fill = C.white) {
  const compact = box.h < 0.8;
  addRect(slide, box.x, box.y, box.w, box.h, fill, C.border, true);
  addRect(slide, box.x, box.y, 0.08, box.h, color, null);
  addText(slide, title, {
    x: box.x + 0.2, y: box.y + (compact ? 0.08 : 0.14), w: box.w - 0.35, h: compact ? 0.18 : 0.24,
    fontSize: compact ? 10.5 : 12.5, bold: true, color,
  });
  addText(slide, body, {
    x: box.x + 0.2, y: box.y + (compact ? 0.32 : 0.46), w: box.w - 0.35, h: box.h - (compact ? 0.39 : 0.58),
    fontSize: compact ? 8.5 : 10.5, color: C.ink, valign: "top",
  });
}

function addFlowChevron(slide, x, y, w = 0.32, h = 0.36, color = C.border) {
  slide.addShape(pptx.ShapeType.chevron, {
    x, y, w, h,
    fill: { color }, line: noLine(),
  });
}

function addCameraFrame(slide, box, title, subtitle, color = C.teal) {
  addRect(slide, box.x, box.y, box.w, box.h, C.navy2, "355A72", true);
  addRect(slide, box.x + 0.13, box.y + 0.13, box.w - 0.26, 0.36, "18364C", null, true);
  slide.addShape(pptx.ShapeType.ellipse, {
    x: box.x + 0.26, y: box.y + 0.24, w: 0.09, h: 0.09,
    fill: { color: C.red }, line: noLine(),
  });
  addText(slide, title, {
    x: box.x + 0.45, y: box.y + 0.21, w: box.w - 0.65, h: 0.15,
    fontSize: 9, bold: true, color: C.white,
  });
  addText(slide, subtitle, {
    x: box.x + 0.2, y: box.y + box.h - 0.36, w: box.w - 0.4, h: 0.18,
    fontSize: 8.5, bold: true, color, align: "center",
  });
}

function addRoi(slide, box, label, color = C.orange) {
  slide.addShape(pptx.ShapeType.rect, {
    x: box.x, y: box.y, w: box.w, h: box.h,
    fill: { color: C.white, transparency: 100 },
    line: { color, width: 1.8, dashType: "dash" },
  });
  addRect(slide, box.x, box.y - 0.22, Math.min(box.w, 1.15), 0.22, color, null, true);
  addText(slide, label, {
    x: box.x + 0.05, y: box.y - 0.18, w: Math.min(box.w, 1.15) - 0.1, h: 0.12,
    fontSize: 7.5, bold: true, color: C.white, align: "center",
  });
}

function addBulletList(slide, points, box, options = {}) {
  const max = options.max || points.length;
  const runs = points.slice(0, max).map((point, index, array) => ({
    text: point,
    options: {
      bullet: { indent: 14 },
      hanging: 3,
      breakLine: index < array.length - 1,
      paraSpaceAfterPt: options.paraSpaceAfterPt || 11,
    },
  }));
  slide.addText(runs, {
    x: box.x, y: box.y, w: box.w, h: box.h,
    fontFace: FONT,
    fontSize: options.fontSize || 15,
    color: options.color || C.ink,
    margin: options.margin === undefined ? 0.08 : options.margin,
    breakLine: false,
    valign: "top",
    fit: "shrink",
    bold: false,
  });
}

function addTakeaway(slide, text, box, kind = "info") {
  const palette = {
    info: [C.paleBlue, C.cyan],
    action: [C.paleTeal, C.teal],
    warning: [C.paleOrange, C.orange],
    risk: [C.paleRed, C.red],
  }[kind];
  addRect(slide, box.x, box.y, box.w, box.h, palette[0], null, true);
  addRect(slide, box.x, box.y, 0.09, box.h, palette[1], null);
  addText(slide, text, {
    x: box.x + 0.22, y: box.y + 0.08, w: box.w - 0.34, h: box.h - 0.16,
    fontSize: 11.5, bold: true, color: C.ink, valign: "mid",
  });
}

function makeTableRows(table, accent) {
  const header = table.headers.map((value) => ({
    text: String(value),
    options: {
      fill: { color: C.navy },
      color: C.white,
      bold: true,
      align: "center",
      valign: "mid",
    },
  }));
  const rows = table.rows.map((row, rowIndex) => row.map((value, colIndex) => ({
    text: String(value),
    options: {
      fill: { color: rowIndex % 2 === 0 ? C.white : C.light },
      color: colIndex === 0 ? C.navy : C.ink,
      bold: colIndex === 0,
      align: "left",
      valign: "mid",
      border: { pt: 0.5, color: C.border },
    },
  })));
  if (rows.length > 0) {
    rows.forEach((row) => {
      row[0].options.border = {
        left: { pt: 2.2, color: accent },
        top: { pt: 0.5, color: C.border },
        bottom: { pt: 0.5, color: C.border },
        right: { pt: 0.5, color: C.border },
      };
    });
  }
  return [header, ...rows];
}

function addStyledTable(slide, table, box, accent, options = {}) {
  const total = table.widths ? table.widths.reduce((a, b) => a + b, 0) : table.headers.length;
  const colW = table.widths
    ? table.widths.map((value) => box.w * value / total)
    : table.headers.map(() => box.w / table.headers.length);
  const fontSize = options.fontSize || (
    table.rows.length >= 9 ? 8.5 :
      table.rows.length >= 6 ? 9.5 :
        table.headers.length >= 4 ? 10.5 : 11.5
  );
  slide.addTable(makeTableRows(table, accent), {
    x: box.x, y: box.y, w: box.w, h: box.h,
    colW,
    fontFace: FONT,
    fontSize,
    color: C.ink,
    margin: options.margin || 0.06,
    border: { pt: 0.5, color: C.border },
    valign: "mid",
    autoFit: false,
    breakLine: false,
  });
}

function renderImageSplit(slide, item) {
  addHeader(slide, item);
  const section = sectionOf(item.n);
  addRect(slide, 0.55, 1.62, 4.15, 4.92, C.light, null, true);
  addText(slide, "本页关键点", {
    x: 0.83, y: 1.9, w: 3.5, h: 0.25,
    fontSize: 13, bold: true, color: section.color,
  });
  addBulletList(slide, item.points, { x: 0.78, y: 2.25, w: 3.58, h: 3.78 }, {
    fontSize: item.points.length >= 5 ? 13.2 : 14.5,
    paraSpaceAfterPt: item.points.length >= 5 ? 8 : 12,
  });
  addLabeledImage(
    slide,
    item.image.path,
    { x: 4.95, y: 1.62, w: 7.83, h: 4.92 },
    "应用场景示意图",
    "illustration",
    item.image.caption,
  );
  if (item.caution) {
    addTakeaway(slide, item.caution, { x: 0.78, y: 6.14, w: 11.73, h: 0.62 }, "warning");
  } else {
    addTakeaway(slide, item.notes[0], { x: 0.78, y: 6.14, w: 11.73, h: 0.62 }, "action");
  }
  addNotes(slide, item);
}

function renderImageFocus(slide, item, chips = 4) {
  addHeader(slide, item);
  const imageLabel = item.n === 16
    ? "测试/演示界面 · 不代表现场识别效果"
    : "项目现场与ROI素材组合图";
  addLabeledImage(
    slide,
    item.image.path,
    { x: 0.72, y: 1.55, w: 11.9, h: 4.66 },
    imageLabel,
    item.n === 16 ? "demo" : "project",
    item.image.caption,
  );
  const visible = item.points.slice(0, chips);
  const gap = 0.14;
  const cardW = (11.9 - gap * (visible.length - 1)) / visible.length;
  visible.forEach((point, index) => {
    addRect(slide, 0.72 + index * (cardW + gap), 6.35, cardW, 0.52, index % 2 ? C.paleBlue : C.paleTeal, null, true);
    addText(slide, point, {
      x: 0.84 + index * (cardW + gap), y: 6.45, w: cardW - 0.24, h: 0.3,
      fontSize: 10.5, bold: true, color: index % 2 ? C.cyan : C.teal, align: "center",
    });
  });
  addNotes(slide, item);
}

function renderTwoImages(slide, item) {
  addHeader(slide, item);
  const section = sectionOf(item.n);
  addRect(slide, 0.55, 1.6, 4.05, 4.95, C.light, null, true);
  addText(slide, "多源互证原则", {
    x: 0.83, y: 1.9, w: 3.45, h: 0.28,
    fontSize: 13, bold: true, color: section.color,
  });
  addBulletList(slide, item.points, { x: 0.78, y: 2.28, w: 3.55, h: 3.75 }, {
    fontSize: 13.5,
  });
  addContainedImage(slide, item.twoImages[0].path, { x: 4.87, y: 1.6, w: 3.82, h: 3.05 }, item.twoImages[0].caption);
  addContainedImage(slide, item.twoImages[1].path, { x: 8.95, y: 1.6, w: 3.82, h: 3.05 }, item.twoImages[1].caption);
  addTakeaway(slide, "视觉负责“看见”，IoT负责连续量值，声纹负责旋转设备异常偏离；三者共同补齐证据链。", {
    x: 4.87, y: 4.92, w: 7.9, h: 1.02,
  }, "action");
  addNotes(slide, item);
}

function renderTableSlide(slide, item) {
  addHeader(slide, item);
  const section = sectionOf(item.n);
  const topPoints = item.points.slice(0, Math.min(3, item.points.length));
  const gap = 0.18;
  const cardW = (12.23 - gap * (topPoints.length - 1)) / topPoints.length;
  topPoints.forEach((point, index) => {
    addRect(slide, 0.55 + index * (cardW + gap), 1.56, cardW, 0.88, index % 2 ? C.paleBlue : C.paleTeal, null, true);
    addText(slide, `${String(index + 1).padStart(2, "0")}`, {
      x: 0.72 + index * (cardW + gap), y: 1.73, w: 0.38, h: 0.22,
      fontSize: 12, bold: true, color: section.color,
    });
    addText(slide, point, {
      x: 1.15 + index * (cardW + gap), y: 1.69, w: cardW - 0.75, h: 0.34,
      fontSize: 11.5, bold: true, color: C.ink, valign: "mid",
    });
  });
  const tableY = 2.72;
  const tableH = item.table.rows.length <= 2 ? 2.25
    : item.table.rows.length === 3 ? 2.9
      : item.table.rows.length === 4 ? 3.45
        : 3.92;
  addStyledTable(slide, item.table, { x: 0.55, y: tableY, w: 12.23, h: tableH }, section.color);
  const calloutY = Math.min(6.57, tableY + tableH + 0.22);
  if (item.caution) {
    addTakeaway(slide, item.caution, { x: 0.55, y: calloutY, w: 12.23, h: 0.48 }, "warning");
  } else if (item.notes[0]) {
    addTakeaway(slide, item.notes[0], { x: 0.55, y: calloutY, w: 12.23, h: 0.48 }, "info");
  }
  addNotes(slide, item);
}

function renderAgenda(slide, item) {
  addHeader(slide, item);
  const chapters = [
    ["01", "原理", "17分钟", C.teal],
    ["02", "设备机房", "20分钟", C.cyan],
    ["03", "小区场景", "10分钟", C.green],
    ["04", "落地实施", "8分钟", C.orange],
    ["05", "演练答疑", "5分钟", C.red],
  ];
  chapters.forEach(([num, label, duration, color], index) => {
    const x = 0.58 + index * 2.52;
    addRect(slide, x, 1.72, 2.22, 1.28, index % 2 ? C.light : C.white, C.border, true);
    addText(slide, num, { x: x + 0.18, y: 1.92, w: 0.46, h: 0.26, fontSize: 17, bold: true, color });
    addText(slide, label, { x: x + 0.72, y: 1.9, w: 1.28, h: 0.28, fontSize: 14, bold: true, color: C.navy });
    addText(slide, duration, { x: x + 0.72, y: 2.3, w: 1.25, h: 0.23, fontSize: 11, color: C.muted });
    if (index < chapters.length - 1) {
      slide.addShape(pptx.ShapeType.chevron, {
        x: x + 2.27, y: 2.15, w: 0.18, h: 0.32,
        fill: { color: C.border }, line: noLine(),
      });
    }
  });
  addText(slide, "学完要能完成五件事", {
    x: 0.65, y: 3.45, w: 3.2, h: 0.32,
    fontSize: 18, bold: true, color: C.navy,
  });
  const labels = ["判断摄像机能否利旧", "按场景选择 AI 任务", "区分状态与动态事件", "检查规则与告警证据", "提出可验收试点方案"];
  labels.forEach((label, index) => {
    const x = 0.65 + (index % 3) * 4.08;
    const y = 3.98 + Math.floor(index / 3) * 1.15;
    addRect(slide, x, y, 3.75, 0.82, index < 3 ? C.paleTeal : C.paleBlue, null, true);
    slide.addShape(pptx.ShapeType.ellipse, {
      x: x + 0.18, y: y + 0.19, w: 0.42, h: 0.42,
      fill: { color: index < 3 ? C.teal : C.cyan }, line: noLine(),
    });
    addText(slide, String(index + 1), {
      x: x + 0.18, y: y + 0.29, w: 0.42, h: 0.16,
      fontSize: 10.5, bold: true, color: C.white, align: "center",
    });
    addText(slide, label, { x: x + 0.78, y: y + 0.25, w: 2.68, h: 0.3, fontSize: 13, bold: true });
  });
  addTakeaway(slide, "培训重点不是学习模型代码，而是把物业风险翻译成点位、对象、规则、证据和处置责任。", {
    x: 0.65, y: 6.25, w: 12.05, h: 0.58,
  }, "action");
  addNotes(slide, item);
}

function renderCameraChecklist(slide, item) {
  addHeader(slide, item);
  const checks = [
    ["01", "接入", "RTSP / ONVIF 可稳定取流"],
    ["02", "画面", "清晰、无遮挡、昼夜可见"],
    ["03", "机位", "视角固定，维护后可复核"],
    ["04", "码流", "副码流识别，主码流取证"],
    ["05", "网络", "并发、带宽、断流重连"],
    ["06", "安全", "独立账号、最小权限、分区"],
  ];
  checks.forEach(([num, title, body], index) => {
    const x = 0.65 + (index % 3) * 4.12;
    const y = 1.68 + Math.floor(index / 3) * 1.44;
    addRect(slide, x, y, 3.78, 1.14, index % 2 ? C.white : C.light, C.border, true);
    addText(slide, num, { x: x + 0.2, y: y + 0.18, w: 0.5, h: 0.24, fontSize: 16, bold: true, color: C.teal });
    addText(slide, title, { x: x + 0.82, y: y + 0.17, w: 0.8, h: 0.25, fontSize: 14, bold: true, color: C.navy });
    addText(slide, body, { x: x + 0.82, y: y + 0.53, w: 2.65, h: 0.3, fontSize: 11.5, color: C.muted });
  });
  const failures = item.table.rows;
  addText(slide, "现场结论只分三类", { x: 0.65, y: 4.8, w: 3.2, h: 0.28, fontSize: 17, bold: true, color: C.navy });
  failures.forEach((row, index) => {
    const x = 0.65 + index * 4.12;
    const palette = [[C.paleTeal, C.green], [C.paleOrange, C.orange], [C.paleRed, C.red]][index];
    addRect(slide, x, 5.25, 3.78, 1.05, palette[0], null, true);
    addText(slide, row[0], { x: x + 0.2, y: 5.45, w: 1.12, h: 0.22, fontSize: 12.5, bold: true, color: palette[1] });
    addText(slide, row[2], { x: x + 1.35, y: 5.39, w: 2.15, h: 0.36, fontSize: 10.5, color: C.ink });
  });
  addTakeaway(slide, "摄像机利旧不是“能出画面”就算合格，而是目标在各种工况下都能被稳定观察。", {
    x: 0.65, y: 6.5, w: 12.05, h: 0.46,
  }, "warning");
  addNotes(slide, item);
}

function renderRoadmap(slide, item) {
  addHeader(slide, item);
  const labels = ["风险清单", "摄像机利旧", "规则设计", "影子运行", "小范围验收", "复制扩面"];
  const descriptions = [
    "先选高频、高损失问题",
    "逐路检查取流与画面",
    "ROI + 阈值 + 持续时间",
    "记录候选，不正式外发",
    "按真实事件验证闭环",
    "通过后再增加点位",
  ];
  labels.forEach((label, index) => {
    const x = 0.72 + index * 2.06;
    const color = index < 2 ? C.teal : index < 4 ? C.cyan : index === 4 ? C.orange : C.green;
    slide.addShape(pptx.ShapeType.ellipse, {
      x, y: 2.0, w: 0.74, h: 0.74,
      fill: { color }, line: noLine(),
    });
    addText(slide, String(index + 1), { x, y: 2.22, w: 0.74, h: 0.2, fontSize: 13, bold: true, color: C.white, align: "center" });
    addText(slide, label, { x: x - 0.44, y: 2.95, w: 1.62, h: 0.27, fontSize: 13, bold: true, color: C.navy, align: "center" });
    addText(slide, descriptions[index], { x: x - 0.55, y: 3.4, w: 1.84, h: 0.65, fontSize: 10.5, color: C.muted, align: "center", valign: "top" });
    if (index < labels.length - 1) {
      slide.addShape(pptx.ShapeType.chevron, {
        x: x + 1.0, y: 2.18, w: 0.62, h: 0.36,
        fill: { color: C.border }, line: noLine(),
      });
    }
  });
  addRect(slide, 0.72, 4.55, 12.0, 1.15, C.navy, null, true);
  addText(slide, "首批试点建议", { x: 1.0, y: 4.82, w: 1.55, h: 0.28, fontSize: 15, bold: true, color: C.white });
  addText(slide, "3类风险 · 每类2–3个典型点位 · 先跑通一个完整闭环，再按同类场景复制", {
    x: 2.65, y: 4.78, w: 9.45, h: 0.36, fontSize: 15, bold: true, color: "D8F1EC", align: "center",
  });
  addTakeaway(slide, item.notes[0], { x: 0.72, y: 6.02, w: 12.0, h: 0.62 }, "action");
  addNotes(slide, item);
}

function renderPowerRoom(slide, item) {
  addHeader(slide, item);
  const runtimeImage = path.join(EQUIPMENT_ASSETS, "03-meter-indicator-runtime.png");
  addLabeledImage(
    slide,
    runtimeImage,
    { x: 0.55, y: 1.55, w: 7.05, h: 4.78 },
    "项目ROI运行截图 · 控制柜测试画面",
    "project",
    "项目控制柜仪表与指示灯ROI运行截图",
  );
  addText(slide, "普通摄像机重点看四类可见信号", {
    x: 7.9, y: 1.6, w: 4.85, h: 0.28,
    fontSize: 15.5, bold: true, color: C.navy,
  });
  const cards = [
    ["参数", "电流/电压表读数偏离\n连续帧确认后再生成候选", C.cyan, C.paleBlue],
    ["灯态", "故障灯或跳闸灯持续亮\n关联保护记录提高优先级", C.red, C.paleRed],
    ["档位", "手/自动档位不符合计划\n先核对操作票与检修时段", C.orange, C.paleOrange],
    ["环境", "门区、烟火、进水区域\n与烟感/漏水信号相互验证", C.green, C.paleTeal],
  ];
  cards.forEach(([title, body, color, fill], index) => {
    const x = 7.9 + (index % 2) * 2.47;
    const y = 2.05 + Math.floor(index / 2) * 1.38;
    addMiniCard(slide, { x, y, w: 2.27, h: 1.16 }, title, body, color, fill);
  });
  addRect(slide, 7.9, 4.92, 4.85, 1.18, C.navy, null, true);
  addText(slide, "告警只负责把异常送到持证人员面前", {
    x: 8.15, y: 5.12, w: 4.35, h: 0.24,
    fontSize: 13.5, bold: true, color: C.white, align: "center",
  });
  addText(slide, "温升、局放、绝缘与保护动作仍以专业系统和规范检测为准", {
    x: 8.15, y: 5.51, w: 4.35, h: 0.25,
    fontSize: 10.5, color: "C9D8E3", align: "center",
  });
  addTakeaway(slide, item.caution, { x: 0.55, y: 6.48, w: 12.2, h: 0.45 }, "warning");
  addNotes(slide, item);
}

function renderPumpRooms(slide, item) {
  addHeader(slide, item);
  const roomVisual = path.join(ROOT, "docs", "training-materials", "assets", "generated", "04-机房视觉AI观察图.png");
  addLabeledImage(
    slide,
    roomVisual,
    { x: 0.55, y: 1.55, w: 7.0, h: 4.7 },
    "项目现场与ROI素材组合图",
    "project",
    "泵房控制柜、仪表灯态与积水ROI组合图",
  );
  addText(slide, "相似设备，告警责任不同", {
    x: 7.84, y: 1.6, w: 4.9, h: 0.3,
    fontSize: 16, bold: true, color: C.navy,
  });
  addMiniCard(
    slide,
    { x: 7.84, y: 2.02, w: 4.9, h: 1.18 },
    "生活水泵房",
    "压力不上升 / 频繁启停 / 跑冒滴漏 / 高液位\n目标：保障供水连续与防止倒灌",
    C.cyan,
    C.paleBlue,
  );
  addMiniCard(
    slide,
    { x: 7.84, y: 3.36, w: 4.9, h: 1.18 },
    "消防泵房",
    "自动状态 / 故障灯 / 压力 / 积水\n目标：保障法定状态和应急可用性",
    C.red,
    C.paleRed,
  );
  addRect(slide, 7.84, 4.72, 4.9, 1.3, C.light, C.border, true);
  addText(slide, "组合规则示例", {
    x: 8.04, y: 4.9, w: 1.25, h: 0.22,
    fontSize: 11.5, bold: true, color: C.teal,
  });
  addText(slide, "运行灯亮", { x: 8.04, y: 5.35, w: 1.05, h: 0.22, fontSize: 10.5, bold: true, color: C.navy, align: "center" });
  addFlowChevron(slide, 9.15, 5.29, 0.3, 0.34, C.cyan);
  addText(slide, "压力不上升", { x: 9.52, y: 5.35, w: 1.2, h: 0.22, fontSize: 10.5, bold: true, color: C.navy, align: "center" });
  addFlowChevron(slide, 10.8, 5.29, 0.3, 0.34, C.orange);
  addText(slide, "人工核对阀位/电流/泵声", { x: 11.16, y: 5.28, w: 1.35, h: 0.38, fontSize: 9.5, bold: true, color: C.red, align: "center" });
  addTakeaway(slide, "消防泵试机、检修和联动测试必须进入维护工况；AI不能替代消防控制系统信号。", {
    x: 0.55, y: 6.45, w: 12.2, h: 0.48,
  }, "warning");
  addNotes(slide, item);
}

function renderHvacRoom(slide, item) {
  addHeader(slide, item);
  addRect(slide, 0.55, 1.55, 5.0, 4.92, C.light, C.border, true);
  addSourceTag(slide, "应用场景示意图", { x: 0.72, y: 1.72, w: 1.55, h: 0.34 }, "illustration");
  addText(slide, "暖通判断必须先知道工况", {
    x: 0.8, y: 2.18, w: 4.45, h: 0.32,
    fontSize: 17, bold: true, color: C.navy, align: "center",
  });
  addRect(slide, 1.78, 2.83, 2.55, 0.82, C.navy, null, true);
  addText(slide, "季节模式 + 运行计划\n设备组合 + 变频负荷", {
    x: 1.98, y: 3.0, w: 2.15, h: 0.42,
    fontSize: 13, bold: true, color: C.white, align: "center", valign: "mid",
  });
  const signals = [
    ["视觉", "灯态 / 仪表 / 阀位 / 冷凝水", 0.78, 4.02, C.cyan, C.paleBlue],
    ["IoT", "温差 / 压差 / 流量 / 频率", 3.0, 4.02, C.teal, C.paleTeal],
    ["声纹", "泵 / 风机 / 压缩机声音偏离", 0.78, 5.13, C.orange, C.paleOrange],
    ["结果", "异常候选 + 工况解释 + 证据", 3.0, 5.13, C.green, C.paleTeal],
  ];
  signals.forEach(([title, body, x, y, color, fill]) => {
    addMiniCard(slide, { x, y, w: 1.95, h: 0.85 }, title, body, color, fill);
  });
  const sensorImage = path.join(ROOT, "sensors-full-audit.png");
  addLabeledImage(
    slide,
    sensorImage,
    { x: 5.82, y: 1.55, w: 6.93, h: 3.92 },
    "项目系统截图 · 传感器测试数据",
    "project",
    "设备机房监控系统传感器点位与状态界面",
  );
  const rules = [
    ["停机/维护", "不把无流量、无声音判为故障"],
    ["制冷季", "温差、阀位、泵频率联合判断"],
    ["变负荷", "允许基线随频率和组合变化"],
  ];
  rules.forEach(([title, body], index) => {
    const x = 5.82 + index * 2.37;
    addMiniCard(slide, { x, y: 5.68, w: 2.15, h: 0.72 }, title, body, [C.muted, C.cyan, C.green][index], C.white);
  });
  addTakeaway(slide, "先识别运行工况，再判断参数与声音是否偏离；直接远程启停不属于本项目的AI职责。", {
    x: 0.55, y: 6.55, w: 12.2, h: 0.4,
  }, "action");
  addNotes(slide, item);
}

function renderOtherRooms(slide, item) {
  addHeader(slide, item);
  addSourceTag(slide, "应用场景示意图", { x: 11.0, y: 1.11, w: 1.75, h: 0.28 }, "illustration");
  const rooms = [
    {
      title: "电梯机房", color: C.cyan, fill: C.paleBlue,
      see: "柜灯态、烟火、进水、门区",
      supplement: "控制系统事件 + 异常声提醒",
      primary: "专业检验与持证维保",
      icon: "elevator",
    },
    {
      title: "发电机房", color: C.orange, fill: C.paleOrange,
      see: "控制屏、模式、泄漏、烟火",
      supplement: "待机/试机/带载工况 + 电池油位",
      primary: "控制器与试机记录",
      icon: "generator",
    },
    {
      title: "弱电机房", color: C.green, fill: C.paleTeal,
      see: "灯态、门区、烟雾、积水、堆物",
      supplement: "UPS + 空调 + 网管告警",
      primary: "环境监控与专业网管",
      icon: "rack",
    },
  ];
  rooms.forEach((room, index) => {
    const x = 0.55 + index * 4.16;
    addRect(slide, x, 1.62, 3.82, 4.92, room.fill, C.border, true);
    addText(slide, room.title, { x: x + 0.25, y: 1.86, w: 3.32, h: 0.3, fontSize: 17, bold: true, color: room.color, align: "center" });
    if (room.icon === "elevator") {
      addRect(slide, x + 1.13, 2.38, 1.55, 1.48, C.navy, null, true);
      addRect(slide, x + 1.29, 2.58, 0.59, 1.03, "D9E7EF", null);
      addRect(slide, x + 1.93, 2.58, 0.59, 1.03, "D9E7EF", null);
      addRect(slide, x + 2.78, 2.55, 0.16, 0.56, room.color, null, true);
    } else if (room.icon === "generator") {
      addRect(slide, x + 0.87, 2.55, 2.08, 1.12, C.navy, null, true);
      slide.addShape(pptx.ShapeType.ellipse, { x: x + 1.05, y: 2.75, w: 0.7, h: 0.7, fill: { color: "D9E7EF" }, line: noLine() });
      addRect(slide, x + 1.97, 2.76, 0.72, 0.48, room.color, null, true);
      addText(slide, "AUTO", { x: x + 1.99, y: 2.91, w: 0.68, h: 0.12, fontSize: 7, bold: true, color: C.white, align: "center" });
    } else {
      addRect(slide, x + 1.1, 2.36, 1.62, 1.62, C.navy, null, true);
      [0, 1, 2, 3].forEach((row) => {
        addRect(slide, x + 1.28, 2.59 + row * 0.3, 1.26, 0.17, row === 1 ? "294A61" : "D9E7EF", null, true);
        slide.addShape(pptx.ShapeType.ellipse, { x: x + 2.36, y: 2.635 + row * 0.3, w: 0.07, h: 0.07, fill: { color: row === 2 ? C.red : C.green }, line: noLine() });
      });
    }
    const rows = [
      ["摄像机看", room.see],
      ["补充证据", room.supplement],
      ["主证据", room.primary],
    ];
    rows.forEach(([label, body], rowIndex) => {
      const y = 4.25 + rowIndex * 0.67;
      addText(slide, label, { x: x + 0.23, y, w: 0.83, h: 0.19, fontSize: 9.5, bold: true, color: room.color });
      addText(slide, body, { x: x + 1.08, y: y - 0.02, w: 2.48, h: 0.36, fontSize: 10.2, color: C.ink, valign: "top" });
    });
  });
  addTakeaway(slide, "原则：专业系统提供确定状态，普通摄像机补充现场可见证据；两类证据在同一告警中关联。", {
    x: 0.55, y: 6.67, w: 12.2, h: 0.32,
  }, "info");
  addNotes(slide, item);
}

function renderMultiSourceEvidence(slide, item) {
  addHeader(slide, item);
  const sources = [
    {
      path: path.join(EQUIPMENT_ASSETS, "03-meter-indicator-runtime.png"),
      label: "项目ROI运行截图", kind: "project", title: "视觉：看见状态",
      body: "仪表、灯态、档位、积水与人员进入", color: C.cyan,
    },
    {
      path: item.twoImages[0].path,
      label: "项目系统截图 · 测试数据", kind: "project", title: "IoT：提供连续真值",
      body: "温湿度、压力、液位、流量、门磁与干接点", color: C.teal,
    },
    {
      path: item.twoImages[1].path,
      label: "项目系统截图 · 测试数据", kind: "project", title: "声纹：发现声音偏离",
      body: "水泵、风机、电机按工况建立正常基线", color: C.orange,
    },
  ];
  sources.forEach((source, index) => {
    const x = 0.55 + index * 4.16;
    addRect(slide, x, 1.55, 3.82, 4.62, C.white, C.border, true);
    addLabeledImage(slide, source.path, { x: x + 0.12, y: 1.67, w: 3.58, h: 2.65 }, source.label, source.kind, source.title);
    addText(slide, source.title, { x: x + 0.22, y: 4.55, w: 3.38, h: 0.28, fontSize: 14.5, bold: true, color: source.color, align: "center" });
    addText(slide, source.body, { x: x + 0.3, y: 5.02, w: 3.22, h: 0.5, fontSize: 10.5, color: C.ink, align: "center", valign: "mid" });
  });
  addTakeaway(slide, "组合证据只有在能够提高优先级、减少误报或指导处置时才值得接入；声纹只提示偏离，不直接诊断故障。", {
    x: 0.55, y: 6.38, w: 12.2, h: 0.56,
  }, "action");
  addNotes(slide, item);
}

function drawPerson(slide, x, y, color = "D9E7EF") {
  slide.addShape(pptx.ShapeType.ellipse, { x, y, w: 0.25, h: 0.25, fill: { color }, line: noLine() });
  addRect(slide, x + 0.055, y + 0.24, 0.14, 0.48, color, null, true);
  slide.addShape(pptx.ShapeType.line, { x: x - 0.04, y: y + 0.37, w: 0.32, h: 0, line: { color, width: 2 } });
  slide.addShape(pptx.ShapeType.line, { x: x - 0.03, y: y + 0.69, w: 0.13, h: 0.28, line: { color, width: 2 } });
  slide.addShape(pptx.ShapeType.line, { x: x + 0.13, y: y + 0.69, w: 0.13, h: 0.28, line: { color, width: 2 } });
}

function renderElevatorScene(slide, item) {
  addHeader(slide, item);
  const frames = [
    ["01 进入", "目标进入轿厢ROI", C.cyan],
    ["02 持续", "挡门/滞留超过时限", C.orange],
    ["03 复核", "短视频 + 电梯事件", C.red],
  ];
  frames.forEach(([title, subtitle, color], index) => {
    const x = 0.55 + index * 2.32;
    addCameraFrame(slide, { x, y: 1.6, w: 2.12, h: 3.75 }, title, subtitle, color);
    addRect(slide, x + 0.36, 2.43, 1.4, 1.85, "294A61", "5D7890", true);
    addRect(slide, x + 0.46, 2.55, 0.57, 1.48, "D9E7EF", null);
    addRect(slide, x + 1.08, 2.55, 0.57, 1.48, "D9E7EF", null);
    if (index === 0) {
      drawPerson(slide, x + 0.92, 3.05, C.navy);
      addRect(slide, x + 1.28, 3.56, 0.38, 0.3, C.orange, null, true);
      addRoi(slide, { x: x + 0.78, y: 2.88, w: 0.95, h: 1.1 }, "目标ROI", C.cyan);
    } else if (index === 1) {
      drawPerson(slide, x + 0.42, 3.0, C.navy);
      addRoi(slide, { x: x + 0.34, y: 2.76, w: 0.62, h: 1.3 }, "门区ROI", C.orange);
      slide.addShape(pptx.ShapeType.ellipse, { x: x + 1.34, y: 3.34, w: 0.42, h: 0.42, fill: { color: C.orange }, line: noLine() });
      addText(slide, "T", { x: x + 1.34, y: 3.47, w: 0.42, h: 0.12, fontSize: 9, bold: true, color: C.white, align: "center" });
    } else {
      drawPerson(slide, x + 0.92, 3.0, C.navy);
      addRoi(slide, { x: x + 0.68, y: 2.78, w: 0.82, h: 1.3 }, "持续证据", C.red);
      addText(slide, "前3秒 · 触发 · 后3秒", { x: x + 0.43, y: 4.55, w: 1.3, h: 0.18, fontSize: 8.5, bold: true, color: "C9D8E3", align: "center" });
    }
  });
  addText(slide, "单帧目标", { x: 0.75, y: 5.63, w: 1.1, h: 0.22, fontSize: 11.5, bold: true, color: C.muted, align: "center" });
  addFlowChevron(slide, 1.95, 5.57, 0.34, 0.34, C.border);
  addText(slide, "区域 + 持续时间", { x: 2.4, y: 5.63, w: 1.48, h: 0.22, fontSize: 11.5, bold: true, color: C.cyan, align: "center" });
  addFlowChevron(slide, 3.98, 5.57, 0.34, 0.34, C.border);
  addText(slide, "电梯事件互证", { x: 4.43, y: 5.63, w: 1.32, h: 0.22, fontSize: 11.5, bold: true, color: C.orange, align: "center" });
  addFlowChevron(slide, 5.85, 5.57, 0.34, 0.34, C.border);
  addText(slide, "人工确认", { x: 6.25, y: 5.63, w: 0.95, h: 0.22, fontSize: 11.5, bold: true, color: C.red, align: "center" });
  const roiImage = path.join(COMMUNITY_AUDIT, "05-roi-config.png");
  addLabeledImage(slide, roiImage, { x: 7.68, y: 1.6, w: 5.07, h: 3.08 }, "测试/演示界面 · 区域配置", "demo", "小区AI平台区域配置演示界面");
  addMiniCard(slide, { x: 7.68, y: 4.92, w: 5.07, h: 1.15 }, "高风险事件保底", "困人、门安全不得被低置信度或二次模型自动压制；必须快速人工复核。", C.red, C.paleRed);
  addTakeaway(slide, "电梯场景的关键不是“识别到人”，而是用连续时序证据证明事件正在发生。", {
    x: 0.55, y: 6.46, w: 12.2, h: 0.46,
  }, "warning");
  addNotes(slide, item);
}

function renderCorridorScene(slide, item) {
  addHeader(slide, item);
  addSourceTag(slide, "应用场景示意图", { x: 11.0, y: 1.11, w: 1.75, h: 0.28 }, "illustration");
  const scenes = [
    ["消防通道堵塞", "保护区域被持续占用", C.red, "boxes"],
    ["楼道电动车", "目标进入禁停区域", C.orange, "bike"],
    ["单元门长开", "门状态超过规则时限", C.cyan, "door"],
  ];
  scenes.forEach(([title, subtitle, color, type], index) => {
    const x = 0.55 + index * 4.16;
    addCameraFrame(slide, { x, y: 1.58, w: 3.82, h: 3.25 }, title, subtitle, color);
    slide.addShape(pptx.ShapeType.line, { x: x + 0.5, y: 3.96, w: 2.82, h: 0, line: { color: "607383", width: 2 } });
    slide.addShape(pptx.ShapeType.line, { x: x + 0.5, y: 2.41, w: 0.75, h: 1.55, line: { color: "607383", width: 1.2 } });
    slide.addShape(pptx.ShapeType.line, { x: x + 2.57, y: 2.41, w: 0.75, h: 1.55, line: { color: "607383", width: 1.2 } });
    if (type === "boxes") {
      addRect(slide, x + 1.35, 3.1, 0.68, 0.58, C.orange, null, true);
      addRect(slide, x + 2.05, 3.3, 0.55, 0.38, "B8792A", null, true);
      addRoi(slide, { x: x + 1.05, y: 2.85, w: 1.85, h: 1.0 }, "消防通道ROI", color);
    } else if (type === "bike") {
      slide.addShape(pptx.ShapeType.ellipse, { x: x + 1.12, y: 3.36, w: 0.52, h: 0.52, fill: { color: C.white, transparency: 100 }, line: { color: "D9E7EF", width: 2 } });
      slide.addShape(pptx.ShapeType.ellipse, { x: x + 2.15, y: 3.36, w: 0.52, h: 0.52, fill: { color: C.white, transparency: 100 }, line: { color: "D9E7EF", width: 2 } });
      slide.addShape(pptx.ShapeType.line, { x: x + 1.38, y: 3.62, w: 1.03, h: 0, line: { color: "D9E7EF", width: 2 } });
      slide.addShape(pptx.ShapeType.line, { x: x + 1.62, y: 3.62, w: 0.32, h: -0.55, line: { color: "D9E7EF", width: 2 } });
      addRoi(slide, { x: x + 0.9, y: 2.75, w: 2.0, h: 1.2 }, "禁停ROI", color);
    } else {
      addRect(slide, x + 1.15, 2.54, 1.5, 1.42, "D9E7EF", null, true);
      addRect(slide, x + 1.24, 2.63, 0.7, 1.18, C.navy, null);
      slide.addShape(pptx.ShapeType.line, { x: x + 1.94, y: 2.63, w: 0.63, h: 1.18, line: { color: C.cyan, width: 3 } });
      addRoi(slide, { x: x + 1.0, y: 2.36, w: 1.8, h: 1.65 }, "门区ROI", color);
    }
  });
  const filters = [
    ["区域", "只监测不应占用的位置"],
    ["持续时间", "过滤行人、保洁和短时搬运"],
    ["计划/门磁", "批准作业和正常通行互证"],
    ["证据", "原图 + 前后帧 + 规则原因"],
  ];
  filters.forEach(([title, body], index) => {
    const x = 0.55 + index * 3.08;
    addMiniCard(slide, { x, y: 5.17, w: 2.85, h: 0.9 }, title, body, [C.cyan, C.orange, C.teal, C.green][index], index % 2 ? C.white : C.light);
  });
  addTakeaway(slide, "通道管理不是“看到物体就报警”，而是判断物体是否在不应占用的位置持续存在。", {
    x: 0.55, y: 6.38, w: 12.2, h: 0.55,
  }, "action");
  addNotes(slide, item);
}

function renderPublicAreaScene(slide, item) {
  addHeader(slide, item);
  const videoAnalysis = path.join(COMMUNITY_AUDIT, "02-video-analysis.png");
  addLabeledImage(slide, videoAnalysis, { x: 0.55, y: 1.55, w: 6.82, h: 4.72 }, "测试/演示界面 · 视频分析工作台", "demo", "物业小区AI视频分析工作台演示界面");
  addText(slide, "摄像机从“录像”变成“事件巡查”", {
    x: 7.68, y: 1.62, w: 5.05, h: 0.3,
    fontSize: 16, bold: true, color: C.navy,
  });
  addMiniCard(slide, { x: 7.68, y: 2.08, w: 5.05, h: 1.12 }, "地库与车道", "禁停ROI + 持续停留；车道占用关联消防与主通行路径。", C.cyan, C.paleBlue);
  addMiniCard(slide, { x: 7.68, y: 3.36, w: 5.05, h: 1.12 }, "出入口与夜间区域", "限定区域 + 限定时段 + 持续轨迹；结果必须人工复核。", C.orange, C.paleOrange);
  addMiniCard(slide, { x: 7.68, y: 4.64, w: 5.05, h: 1.12 }, "公共区域与垃圾点", "大件物品持续存在可形成环境工单；跌倒、烟火等需专项样本验收。", C.green, C.paleTeal);
  addTakeaway(slide, "当前可讲“已有配置/待现场验收”和“扩展预留”，不能把演示数据表述为生产准确率。", {
    x: 0.55, y: 6.44, w: 12.2, h: 0.48,
  }, "warning");
  addNotes(slide, item);
}

function renderClosedLoopEvidence(slide, item) {
  addHeader(slide, item);
  const alarmImage = path.join(EQUIPMENT_ASSETS, "04-alarm-detail.png");
  addLabeledImage(slide, alarmImage, { x: 0.55, y: 1.55, w: 5.35, h: 3.25 }, "项目系统截图 · 告警详情", "project", "设备机房监控系统告警详情截图");
  addMiniCard(slide, { x: 0.55, y: 5.03, w: 2.55, h: 1.13 }, "证据包", "位置、原图、前后帧、数值与规则原因", C.cyan, C.paleBlue);
  addMiniCard(slide, { x: 3.35, y: 5.03, w: 2.55, h: 1.13 }, "处置记录", "接警、派单、到场、措施、恢复与关闭", C.green, C.paleTeal);
  addText(slide, "每条告警必须带着证据进入闭环", {
    x: 6.2, y: 1.62, w: 6.52, h: 0.3,
    fontSize: 16, bold: true, color: C.navy,
  });
  const steps = [
    ["1", "发现", "ROI / IoT / 声纹"],
    ["2", "确认", "连续帧 / 持续时间"],
    ["3", "告警", "位置 / 原图 / 原因"],
    ["4", "处置", "接警 / 派单 / 升级"],
    ["5", "复核", "现场结论 / 恢复证据"],
    ["6", "优化", "误报漏报 / 样本回流"],
  ];
  steps.forEach(([num, title, body], index) => {
    const x = 6.2 + (index % 2) * 3.25;
    const y = 2.08 + Math.floor(index / 2) * 1.15;
    const color = [C.cyan, C.teal, C.orange, C.red, C.green, C.navy][index];
    addRect(slide, x, y, 3.0, 0.92, index % 2 ? C.white : C.light, C.border, true);
    slide.addShape(pptx.ShapeType.ellipse, { x: x + 0.18, y: y + 0.2, w: 0.48, h: 0.48, fill: { color }, line: noLine() });
    addText(slide, num, { x: x + 0.18, y: y + 0.34, w: 0.48, h: 0.14, fontSize: 9.5, bold: true, color: C.white, align: "center" });
    addText(slide, title, { x: x + 0.82, y: y + 0.14, w: 0.78, h: 0.22, fontSize: 12, bold: true, color });
    addText(slide, body, { x: x + 0.82, y: y + 0.48, w: 1.92, h: 0.21, fontSize: 9.5, color: C.ink });
  });
  addTakeaway(slide, "确认接警不等于问题解决：关闭前必须记录现场现象、处置动作和恢复证据。", {
    x: 0.55, y: 6.48, w: 12.2, h: 0.45,
  }, "action");
  addNotes(slide, item);
}

function renderProjectAdvantages(slide, item) {
  addHeader(slide, item);
  const topology = path.join(ROOT, "docs", "training-materials", "assets", "generated", "07-普通摄像机低成本部署拓扑.png");
  addContainedImage(slide, topology, { x: 0.55, y: 1.55, w: 7.05, h: 3.82 }, "普通摄像机低成本部署拓扑（应用场景示意图）");
  const cameraImage = path.join(ROOT, "cameras-verified.png");
  addLabeledImage(slide, cameraImage, { x: 7.84, y: 1.55, w: 4.91, h: 3.82 }, "项目系统截图 · 摄像机管理", "project", "设备机房监控系统摄像机管理界面");
  const advantages = [
    ["低投入", "前端利旧，盲区少量补采", C.teal],
    ["低算力", "副码流、ROI、抽帧与任务分级", C.cyan],
    ["低带宽", "边缘处理，主码流保留录像", C.green],
    ["可解释", "区域、状态、持续时间与规则原因", C.orange],
    ["可迭代", "人工复核、影子、灰度与回滚", C.red],
    ["可复制", "同类模板复制后现场校准", C.navy],
  ];
  advantages.forEach(([title, body, color], index) => {
    const x = 0.55 + (index % 3) * 4.16;
    const y = 5.58 + Math.floor(index / 3) * 0.69;
    addMiniCard(slide, { x, y, w: 3.82, h: 0.55 }, title, body, color, index < 3 ? C.light : C.white);
  });
  addNotes(slide, item);
}

function renderRolloutWithEvidence(slide, item) {
  addHeader(slide, item);
  const steps = [
    ["1", "台账", "摄像机/NVR/场景/责任人"],
    ["2", "利旧检查", "取流、画质、昼夜、容量"],
    ["3", "配置", "ROI、规则、SOP"],
    ["4", "离线回放", "正负样本与困难样本"],
    ["5", "影子运行", "只记录，不正式外发"],
    ["6", "验收扩面", "分批开放，失败可回滚"],
  ];
  addRect(slide, 0.55, 1.55, 6.3, 4.92, C.light, C.border, true);
  addText(slide, "六步落地路径", { x: 0.82, y: 1.82, w: 2.2, h: 0.3, fontSize: 16, bold: true, color: C.navy });
  steps.forEach(([num, title, body], index) => {
    const x = 0.82 + (index % 2) * 2.9;
    const y = 2.35 + Math.floor(index / 2) * 1.18;
    const color = [C.teal, C.teal, C.cyan, C.cyan, C.orange, C.green][index];
    addRect(slide, x, y, 2.62, 0.93, C.white, C.border, true);
    slide.addShape(pptx.ShapeType.ellipse, { x: x + 0.16, y: y + 0.2, w: 0.46, h: 0.46, fill: { color }, line: noLine() });
    addText(slide, num, { x: x + 0.16, y: y + 0.33, w: 0.46, h: 0.14, fontSize: 9, bold: true, color: C.white, align: "center" });
    addText(slide, title, { x: x + 0.76, y: y + 0.14, w: 1.55, h: 0.22, fontSize: 11.5, bold: true, color });
    addText(slide, body, { x: x + 0.76, y: y + 0.48, w: 1.62, h: 0.24, fontSize: 9.2, color: C.ink });
  });
  const roiImage = path.join(COMMUNITY_AUDIT, "05-roi-config.png");
  addLabeledImage(slide, roiImage, { x: 7.12, y: 1.55, w: 5.63, h: 3.28 }, "测试/演示界面 · ROI配置", "demo", "小区AI平台ROI区域配置演示界面");
  const gates = [
    ["识别质量", "误报/摄像头日、关键漏报、昼夜样本"],
    ["可靠性", "在线率、重连、队列、时延、磁盘"],
    ["闭环", "证据、通知、接警、工单、关闭"],
    ["可维护", "重校准、维护模式、审计、回滚"],
  ];
  gates.forEach(([title, body], index) => {
    const x = 7.12 + (index % 2) * 2.91;
    const y = 5.06 + Math.floor(index / 2) * 0.78;
    addMiniCard(slide, { x, y, w: 2.7, h: 0.62 }, title, body, index < 2 ? C.orange : C.green, C.white);
  });
  addTakeaway(slide, "先跑通一个真实点位的完整闭环，再按同类场景复制；演示界面不能替代现场验收。", {
    x: 0.55, y: 6.65, w: 12.2, h: 0.34,
  }, "warning");
  addNotes(slide, item);
}

function renderExercise(slide, item) {
  slide.background = { color: C.navy2 };
  addText(slide, "05  情景演练与答疑", { x: 0.62, y: 0.34, w: 4.5, h: 0.24, fontSize: 10.5, bold: true, color: "7FD3C7" });
  addText(slide, item.title, { x: 0.62, y: 0.74, w: 12.0, h: 0.52, fontSize: 30, bold: true, color: C.white });
  addText(slide, "场景：地下生活水泵房已有普通摄像机、压力表和漏水传感器。", {
    x: 0.62, y: 1.48, w: 12.0, h: 0.35, fontSize: 15, color: "C9D8E3",
  });
  const tasks = ["确定关键 ROI", "补充必要信号", "写出组合规则", "定义告警证据", "画出处置闭环"];
  tasks.forEach((task, index) => {
    const x = 0.66 + index * 2.48;
    addRect(slide, x, 2.05, 2.15, 0.92, index === 4 ? C.paleOrange : "203F58", index === 4 ? C.orange : "355A72", true);
    addText(slide, String(index + 1), { x: x + 0.16, y: 2.27, w: 0.34, h: 0.19, fontSize: 12, bold: true, color: index === 4 ? C.orange : "7FD3C7" });
    addText(slide, task, { x: x + 0.57, y: 2.24, w: 1.36, h: 0.24, fontSize: 12.5, bold: true, color: index === 4 ? C.navy : C.white, align: "center" });
  });
  const answers = item.table.rows;
  const exerciseTable = { headers: item.table.headers, rows: answers, widths: item.table.widths };
  addStyledTable(slide, exerciseTable, { x: 0.66, y: 3.36, w: 12.05, h: 2.55 }, C.teal, { fontSize: 10.5 });
  addText(slide, "课程结论", { x: 0.68, y: 6.28, w: 1.2, h: 0.24, fontSize: 12, bold: true, color: "7FD3C7" });
  addText(slide, "先定义风险再选择AI；看得见的先用摄像机；单帧识别不是结论；真正价值在异常闭环与持续优化。", {
    x: 1.9, y: 6.24, w: 10.75, h: 0.34, fontSize: 14, bold: true, color: C.white,
  });
  addText(slide, "23 / 23", { x: 11.75, y: 7.14, w: 0.9, h: 0.18, fontSize: 8.5, color: "9FB2C0", align: "right" });
  addNotes(slide, item);
}

function renderTrainingSlide(item) {
  const slide = pptx.addSlide();
  if (item.n === 2) return renderAgenda(slide, item);
  if (item.n === 7) return renderCameraChecklist(slide, item);
  if (item.n === 10) return renderPowerRoom(slide, item);
  if (item.n === 11) return renderPumpRooms(slide, item);
  if (item.n === 12) return renderHvacRoom(slide, item);
  if (item.n === 13) return renderOtherRooms(slide, item);
  if (item.n === 15) return renderMultiSourceEvidence(slide, item);
  if (item.n === 17) return renderElevatorScene(slide, item);
  if (item.n === 18) return renderCorridorScene(slide, item);
  if (item.n === 19) return renderPublicAreaScene(slide, item);
  if (item.n === 20) return renderClosedLoopEvidence(slide, item);
  if (item.n === 21) return renderProjectAdvantages(slide, item);
  if (item.n === 22) return renderRolloutWithEvidence(slide, item);
  if (item.n === 23) return renderExercise(slide, item);
  if (item.image && [14, 16].includes(item.n)) return renderImageFocus(slide, item, 4);
  if (item.image) return renderImageSplit(slide, item);
  if (item.table) return renderTableSlide(slide, item);
  addHeader(slide, item);
  addBulletList(slide, item.points, { x: 0.75, y: 1.7, w: 11.8, h: 4.8 }, { fontSize: 16 });
  addNotes(slide, item);
}

function addCover() {
  const slide = pptx.addSlide();
  slide.background = { color: C.navy2 };
  addText(slide, "物业工程技术人员专题培训", {
    x: 0.72, y: 0.6, w: 4.5, h: 0.28,
    fontSize: 13, bold: true, color: "7FD3C7",
  });
  addText(slide, "普通摄像机赋能\n物业 AI 监管", {
    x: 0.72, y: 1.22, w: 5.4, h: 1.5,
    fontSize: 32, bold: true, color: C.white,
    breakLine: true, valign: "mid",
  });
  addText(slide, "从设备机房无人值守到小区公共区域智能巡查", {
    x: 0.72, y: 3.05, w: 5.45, h: 0.62,
    fontSize: 18, bold: true, color: "B8D9E4",
  });
  addText(slide, "普通摄像机 / NVR 利旧  ·  ROI  ·  轻量 AI  ·  IoT 与声纹补盲  ·  工单闭环", {
    x: 0.72, y: 4.08, w: 5.62, h: 0.58,
    fontSize: 11.5, color: "C9D8E3",
  });
  const coverImage = path.join(ROOT, "docs", "training-materials", "assets", "generated", "02-双项目场景地图.png");
  addContainedImage(slide, coverImage, { x: 6.65, y: 0.62, w: 6.0, h: 4.65 }, "设备机房与小区公共区域AI监管场景地图");
  const pillars = [
    ["低成本", "优先复用存量摄像机和网络"],
    ["可落地", "按真实点位、规则和责任验收"],
    ["可持续", "告警复核、样本回流、逐步扩面"],
  ];
  pillars.forEach(([title, body], index) => {
    const x = 0.72 + index * 4.08;
    addRect(slide, x, 5.72, 3.75, 1.05, index === 1 ? "1E4557" : "1C3B50", "355A72", true);
    addText(slide, title, { x: x + 0.22, y: 5.93, w: 0.95, h: 0.24, fontSize: 14, bold: true, color: index === 1 ? "F3C37C" : "7FD3C7" });
    addText(slide, body, { x: x + 1.16, y: 5.87, w: 2.32, h: 0.37, fontSize: 10.5, color: C.white, align: "center" });
  });
  addText(slide, "60分钟培训课件  |  2026年9月", { x: 9.45, y: 7.12, w: 3.2, h: 0.18, fontSize: 8.5, color: "9FB2C0", align: "right" });
  slide.addNotes([
    "培训开场：先说明本课程不以更换智能摄像机为前提，而是讨论如何利用已有普通摄像机形成主动发现能力。",
    "安全边界：无人值守指无人长期盯屏，不替代法定巡检、持证维保、消防值班和人工应急决策。",
  ].join("\n"));
}

function addAppendixHeader(slide, title, subtitle, index) {
  slide.background = { color: C.white };
  addRect(slide, 0, 0, W, 0.2, C.navy, null);
  addText(slide, "备用附录", { x: 0.58, y: 0.34, w: 1.2, h: 0.22, fontSize: 10, bold: true, color: C.teal });
  addText(slide, title, { x: 0.58, y: 0.66, w: 11.5, h: 0.46, fontSize: 27, bold: true, color: C.navy });
  addText(slide, subtitle, { x: 0.58, y: 1.18, w: 11.8, h: 0.26, fontSize: 11, color: C.muted, italic: true });
  addText(slide, `附录 ${index}`, { x: 11.55, y: 7.16, w: 1.15, h: 0.17, fontSize: 8.5, color: C.muted, align: "right" });
}

function addAppendixTable(title, subtitle, table, index, options = {}) {
  const slide = pptx.addSlide();
  addAppendixHeader(slide, title, subtitle, index);
  addStyledTable(slide, table, { x: 0.58, y: 1.62, w: 12.18, h: options.h || 5.25 }, options.accent || C.teal, {
    fontSize: options.fontSize,
    margin: options.margin || 0.045,
  });
  if (options.callout) addTakeaway(slide, options.callout, {
    x: 0.58, y: options.calloutY || 6.65, w: 12.18, h: options.calloutH || 0.4,
  }, options.kind || "warning");
  if (options.principles) {
    const gap = 0.2;
    const cardW = (12.18 - gap * (options.principles.length - 1)) / options.principles.length;
    options.principles.forEach(([titleText, bodyText], cardIndex) => {
      const x = 0.58 + cardIndex * (cardW + gap);
      const palette = [
        [C.paleTeal, C.teal],
        [C.paleBlue, C.cyan],
        [C.paleOrange, C.orange],
      ][cardIndex % 3];
      addRect(slide, x, options.principlesY || 5.18, cardW, 1.05, palette[0], null, true);
      addText(slide, titleText, {
        x: x + 0.2, y: (options.principlesY || 5.18) + 0.2, w: 1.05, h: 0.25,
        fontSize: 13, bold: true, color: palette[1],
      });
      addText(slide, bodyText, {
        x: x + 1.28, y: (options.principlesY || 5.18) + 0.18, w: cardW - 1.48, h: 0.52,
        fontSize: 10.5, color: C.ink, align: "center", valign: "mid",
      });
    });
  }
  slide.addNotes("备用页：根据提问或项目讨论需要调用，不计入60分钟正式课程时长。");
}

function addAppendices() {
  addAppendixTable(
    "附录 A  两个项目的场景与能力状态矩阵",
    "状态定义：已具备、试点/待现场验收、可扩展必须明确区分。",
    {
      headers: ["业务域", "场景", "普通摄像机任务", "状态", "关键边界"],
      rows: [
        ["设备机房", "控制柜", "指针表、数字表、指示灯、开关档位", "已具备", "现场逐柜校准"],
        ["设备机房", "环境", "积水、烟火、人员进入", "已具备/需验收", "火烟与积水保留人工确认"],
        ["设备机房", "泵/风机/电机", "摄像机联动声纹异常", "已具备链路", "偏离不等于故障诊断"],
        ["设备机房", "传感器", "温湿度、压力、液位、漏水关联", "已具备链路", "以真实设备接口为准"],
        ["小区", "电梯轿厢", "大件、挡门、脏污、困人、电动车、拥挤", "试点/待验收", "困人和门安全不得自动压制"],
        ["小区", "消防通道", "堵塞、堆物、垃圾、电动车、烟火", "试点/待验收", "必须有持续时间证据"],
        ["小区", "单元门", "门口堆物、长时间开启", "试点/待验收", "建议与门磁/门禁互证"],
        ["小区", "出入口", "违停、车道占用、倾倒、夜间入侵", "试点/待验收", "限定区域与时段"],
        ["小区", "公共区域", "跌倒、烟火、异常聚集", "可扩展", "需专项模型和高风险验收"],
        ["小区", "停车场/垃圾站", "积水、火烟、跌倒、卫生事件", "可扩展", "部分模型仍为预留"],
      ],
      widths: [1.1, 1.45, 3.0, 1.6, 2.85],
    },
    "A", { fontSize: 8.8, h: 5.25, accent: C.cyan },
  );

  addAppendixTable(
    "附录 B  摄像机利旧现场检查表",
    "把“能看见”转化为可复核、可签字的现场结论。",
    {
      headers: ["检查项", "现场填写", "合格判断"],
      rows: [
        ["摄像机/通道编号", "", "与台账、NVR通道一致"],
        ["位置与场景类型", "", "明确归属机房、楼栋和业务场景"],
        ["品牌、型号、分辨率", "", "满足目标识别清晰度"],
        ["RTSP/ONVIF接入", "", "连续拉流，断流可重连"],
        ["主码流/副码流", "", "副码流识别，主码流回看取证"],
        ["白天与夜间画质", "", "无严重过曝、模糊、逆光和噪点"],
        ["目标尺寸与角度", "", "仪表、灯、门区或事件区域足够清晰"],
        ["机位稳定性", "", "无频繁移动、震动或云台漂移"],
        ["遮挡与环境变化", "", "柜门、施工和保洁不长期遮挡"],
        ["NVR并发与网络", "", "拉流不影响录像和网络"],
        ["账号与网络安全", "", "独立账号、最小权限、网络分区"],
        ["结论", "直接利旧 / 调整后利旧 / 改用其他采集", "责任人与完成日期明确"],
      ],
      widths: [2.25, 3.3, 4.45],
    },
    "B", { fontSize: 9.2, h: 5.38, accent: C.teal },
  );

  addAppendixTable(
    "附录 C  AI点位勘察与规则设计表",
    "每个点位都要回答：看什么、补什么、怎样判、谁处置。",
    {
      headers: ["字段", "填写内容"],
      rows: [
        ["项目/楼栋/机房/区域", ""],
        ["摄像机编号与NVR通道", ""],
        ["要解决的风险", ""],
        ["摄像机能看见的对象", ""],
        ["需要的ROI", ""],
        ["需要补充的IoT/设备接口", ""],
        ["是否需要声纹及工况", ""],
        ["候选事件规则", "目标/状态 + 区域 + 阈值 + 连续帧 + 持续时间"],
        ["告警等级与去重周期", ""],
        ["告警证据", "原图/前后帧/短视频/数值趋势/声音片段"],
        ["责任人、SOP和升级路径", ""],
        ["维护时段和例外条件", ""],
        ["样本与验收计划", ""],
      ],
      widths: [2.8, 7.2],
    },
    "C", { fontSize: 9.5, h: 5.42, accent: C.green },
  );

  addAppendixTable(
    "附录 D  试点验收与扩面检查",
    "准确率只是其中一项，时序、可靠性和处置闭环同样必须验收。",
    {
      headers: ["维度", "检查内容", "记录/证据"],
      rows: [
        ["样本", "正样本、负样本、困难负样本；昼夜、正常、异常工况", "样本清单、人工标签、来源说明"],
        ["准确性", "各事件分别统计Precision、Recall和关键漏报", "正式验收报告"],
        ["误报", "按摄像头日统计，不只算单图准确率", "最终事件台账和复核结论"],
        ["时序", "挡门、堵塞、困人、积水等事件发现时延", "事件开始/结束与检测时间"],
        ["可靠性", "断流、重连、队列、推理时延、磁盘、数据库和通知重试", "运行指标和健康报告"],
        ["闭环", "打开、接警、转派、处理、关闭、证据回放", "工单与审计记录"],
        ["发布", "离线验证、影子运行、灰度、回滚", "发布计划和证据引用"],
        ["扩面", "真实NVR、网络、边缘主机、GPU和模型容量", "分阶段压测和长稳报告"],
      ],
      widths: [1.45, 4.25, 4.3],
    },
    "D", {
      fontSize: 9.3,
      h: 4.75,
      accent: C.orange,
      callout: "建议门槛：普通事件初验 Precision≥0.90、Recall≥0.85；稳定期 Precision≥0.93、Recall≥0.90。高风险事件应更严格。",
    },
  );

  const faq = [
    ["普通摄像机真的不用换吗？", "多数场景可以利旧，但必须通过取流、画质、角度、夜间和稳定性检查。目标过小、严重逆光或机位常变时，仍需调整或更换。"],
    ["为什么不只用一个通用大模型？", "物业点位多且长期运行。固定ROI、小模型和规则更节省算力、容易解释；大模型适合低频复核、配置草案和报告生成。"],
    ["识别一次成功是否可以上线？", "不可以。正式上线需要真实正负样本、困难场景、昼夜验证、摄像头日、发现时延、可靠性和闭环验收。"],
    ["误报很多怎么办？", "先检查画质、ROI、持续时间、维护工况、阈值、去重和困难样本，不能只提高置信度，否则可能增加漏报。"],
    ["有了AI还需要巡检吗？", "需要。AI提高观察频率和异常发现效率，但不能覆盖触摸、气味、紧固、润滑、绝缘、专业检测和法定职责。"],
    ["声纹能直接判断轴承故障吗？", "本项目先用于发现声音偏离正常，具体故障仍需工程人员结合振动、温度、负荷和现场检查诊断。"],
    ["摄像机移动后是否还能用？", "必须重新检查画面、ROI、基线和阈值。系统还应监控画面偏移和不可用状态。"],
    ["为什么要影子运行？", "影子阶段只记录候选、不正式外发，用于发现误报、漏报、容量和流程问题，避免未验证模型直接干扰现场。"],
  ];
  [faq.slice(0, 4), faq.slice(4)].forEach((part, pageIndex) => {
    const slide = pptx.addSlide();
    addAppendixHeader(slide, `附录 E  讲师常见问答（${pageIndex + 1}/2）`, "用于现场提问、答疑和能力边界澄清。", `E${pageIndex + 1}`);
    part.forEach(([question, answer], index) => {
      const x = 0.65 + (index % 2) * 6.12;
      const y = 1.62 + Math.floor(index / 2) * 2.45;
      addRect(slide, x, y, 5.75, 2.12, index % 2 ? C.paleBlue : C.paleTeal, null, true);
      addText(slide, `Q${pageIndex * 4 + index + 1}`, { x: x + 0.22, y: y + 0.2, w: 0.48, h: 0.23, fontSize: 13, bold: true, color: index % 2 ? C.cyan : C.teal });
      addText(slide, question, { x: x + 0.78, y: y + 0.18, w: 4.62, h: 0.34, fontSize: 14, bold: true, color: C.navy });
      addText(slide, answer, { x: x + 0.28, y: y + 0.74, w: 5.18, h: 1.05, fontSize: 11.5, color: C.ink, valign: "top" });
    });
    slide.addNotes("备用页：根据现场提问选用，不计入60分钟正式课程时长。");
  });

  addAppendixTable(
    "附录 F  图片来源与使用边界",
    "系统截图证明功能结构，示意图解释方法；二者都不能替代现场验收。",
    {
      headers: ["类型", "用途", "使用边界"],
      rows: [
        ["现场实拍", "展示真实控制柜、仪表、指示灯和安装条件", "证明对象和环境，不能单独证明识别准确率"],
        ["项目ROI截图", "展示仪表、灯态、积水等识别方式", "测试画面和数据需注明来源"],
        ["系统界面", "展示监控、传感器、声纹、告警和大屏", "演示数据不作为生产效果证明"],
        ["应用场景示意图", "解释架构、能力边界、判断逻辑和部署", "明确标注为示意图"],
      ],
      widths: [1.8, 3.1, 5.1],
    },
    "F", {
      fontSize: 11,
      h: 3.25,
      accent: C.red,
      callout: "所有现场阈值、处置动作和安全要求，最终以设备说明书、现行法规、项目制度及持证人员判断为准。",
      kind: "risk",
      calloutY: 5.02,
      calloutH: 0.5,
      principlesY: 5.68,
      principles: [
        ["系统截图", "说明平台结构和业务链路，不代表实际识别效果"],
        ["示意图", "解释架构、规则与部署方法，并明确标注来源"],
        ["正式验收", "只采信真实点位、样本、时序和处置闭环数据"],
      ],
    },
  );
}

const pptx = new PptxGenJS();
pptx.layout = "LAYOUT_WIDE";
pptx.author = "设备机房监控系统项目组";
pptx.company = "设备机房监控系统项目组";
pptx.subject = "设备机房无人值守与物业小区公共区域智能巡查";
pptx.title = "普通摄像机赋能物业AI监管";
pptx.lang = "zh-CN";
pptx.theme = {
  headFontFace: FONT,
  bodyFontFace: FONT,
  lang: "zh-CN",
};
pptx.defineLayout({ name: "CUSTOM_WIDE", width: W, height: H });
pptx.layout = "CUSTOM_WIDE";

async function main() {
  const slides = loadTrainingSlides();
  if (!Array.isArray(slides) || slides.length !== 23) {
    throw new Error(`Expected 23 training slides, received ${slides && slides.length}`);
  }
  if (slides.reduce((total, item) => total + item.time, 0) !== 60) {
    throw new Error("Training slide durations must total 60 minutes.");
  }
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  addCover();
  slides.forEach(renderTrainingSlide);
  addAppendices();
  await pptx.writeFile({ fileName: OUT, compression: true });
  console.log(OUT);
  console.log(`SLIDES=${pptx._slides.length}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
