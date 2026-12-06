const fs = require("fs");
const path = require("path");
const {
  AlignmentType,
  BorderStyle,
  Document,
  Footer,
  Header,
  HeadingLevel,
  ImageRun,
  LevelFormat,
  PageBreak,
  PageNumber,
  Packer,
  Paragraph,
  ShadingType,
  Table,
  TableCell,
  TableRow,
  TextRun,
  VerticalAlign,
  WidthType,
} = require("docx");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "docs", "training-materials", "普通摄像机赋能物业AI监管培训PPT素材与讲师手册-2026-09.docx");
const GEN = path.join(ROOT, "docs", "training-materials", "assets", "generated");
const COMMUNITY = "H:\\物业小区AI监控平台";

const C = {
  navy: "17344D",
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
};

const PAGE_WIDTH = 11906;
const PAGE_HEIGHT = 16838;
const MARGIN = 900;
const CONTENT_WIDTH = PAGE_WIDTH - MARGIN * 2;
const thin = { style: BorderStyle.SINGLE, size: 1, color: C.border };
const borders = { top: thin, bottom: thin, left: thin, right: thin, insideHorizontal: thin, insideVertical: thin };
const noBorder = { style: BorderStyle.NONE, size: 0, color: C.white };
const noBorders = { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder, insideHorizontal: noBorder, insideVertical: noBorder };

function tr(text, opts = {}) {
  return new TextRun({
    text,
    font: "Microsoft YaHei",
    size: opts.size || 21,
    bold: !!opts.bold,
    color: opts.color || C.ink,
    italics: !!opts.italics,
  });
}

function p(text = "", opts = {}) {
  return new Paragraph({
    children: [tr(text, opts)],
    alignment: opts.alignment || AlignmentType.LEFT,
    spacing: { before: opts.before || 0, after: opts.after === undefined ? 100 : opts.after, line: opts.line || 320 },
    keepNext: !!opts.keepNext,
  });
}

function heading(text, level = 1) {
  return new Paragraph({
    heading: level === 1 ? HeadingLevel.HEADING_1 : level === 2 ? HeadingLevel.HEADING_2 : HeadingLevel.HEADING_3,
    children: [tr(text, { bold: true, color: level === 1 ? C.navy : level === 2 ? C.teal : C.cyan })],
    spacing: { before: level === 1 ? 260 : 180, after: level === 1 ? 150 : 100 },
    keepNext: true,
  });
}

function bullet(text, level = 0) {
  return new Paragraph({
    numbering: { reference: "bullet-list", level },
    children: [tr(text, { size: 20 })],
    spacing: { after: 65, line: 300 },
  });
}

function pageBreak() {
  return new Paragraph({ children: [new PageBreak()] });
}

function cell(children, width, fill = C.white, options = {}) {
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    shading: { fill, type: ShadingType.CLEAR },
    borders: options.noBorders ? noBorders : borders,
    margins: { top: options.compact ? 70 : 105, bottom: options.compact ? 70 : 105, left: 130, right: 130 },
    verticalAlign: VerticalAlign.CENTER,
    children: Array.isArray(children) ? children : [p(String(children), { size: options.size || 18, after: 0, line: 280 })],
  });
}

function dataTable(headers, rows, widths, options = {}) {
  const headerFill = options.headerFill || C.navy;
  const tableRows = [
    new TableRow({
      tableHeader: true,
      children: headers.map((h, i) => cell([
        p(h, { size: options.headerSize || 18, bold: true, color: C.white, alignment: AlignmentType.CENTER, after: 0 }),
      ], widths[i], headerFill, { compact: true })),
    }),
  ];
  rows.forEach((row, rIdx) => {
    tableRows.push(new TableRow({
      children: row.map((value, i) => cell([
        p(String(value), { size: options.size || 17, bold: !!(options.boldFirst && i === 0), color: i === 0 && options.boldFirst ? C.navy : C.ink, after: 0, line: options.line || 270 }),
      ], widths[i], rIdx % 2 ? "F7FAFC" : C.white, { compact: true })),
    }));
  });
  return new Table({
    width: { size: CONTENT_WIDTH, type: WidthType.DXA },
    columnWidths: widths,
    rows: tableRows,
  });
}

function callout(title, body, kind = "info") {
  const palette = {
    info: [C.paleBlue, C.cyan],
    action: [C.paleTeal, C.teal],
    warning: [C.paleOrange, C.orange],
    risk: [C.paleRed, C.red],
    success: ["E8F3EC", C.green],
  }[kind];
  return new Table({
    width: { size: CONTENT_WIDTH, type: WidthType.DXA },
    columnWidths: [1850, CONTENT_WIDTH - 1850],
    rows: [new TableRow({ children: [
      cell([p(title, { size: 18, bold: true, color: C.white, alignment: AlignmentType.CENTER, after: 0 })], 1850, palette[1], { compact: true }),
      cell([p(body, { size: 18, color: C.ink, after: 0, line: 285 })], CONTENT_WIDTH - 1850, palette[0], { compact: true }),
    ] })],
  });
}

function imageBlock(filePath, caption, width = 650, height = 366) {
  if (!fs.existsSync(filePath)) throw new Error(`Missing image: ${filePath}`);
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 100, after: 70 },
      children: [new ImageRun({
        type: path.extname(filePath).slice(1).toLowerCase() === "jpg" ? "jpg" : "png",
        data: fs.readFileSync(filePath),
        transformation: { width, height },
        altText: { title: caption, description: caption, name: path.basename(filePath) },
      })],
    }),
    p(caption, { size: 16, color: C.muted, alignment: AlignmentType.CENTER, italics: true, after: 120, line: 240 }),
  ];
}

function twoImages(left, right) {
  const col = Math.floor(CONTENT_WIDTH / 2);
  const makeImageCell = (item) => cell([
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 55 }, children: [new ImageRun({
      type: "png",
      data: fs.readFileSync(item.path),
      transformation: { width: item.width, height: item.height },
      altText: { title: item.caption, description: item.caption, name: path.basename(item.path) },
    })] }),
    p(item.caption, { size: 15, color: C.muted, alignment: AlignmentType.CENTER, italics: true, after: 0, line: 230 }),
  ], col, C.white, { noBorders: true, compact: true });
  return new Table({ width: { size: CONTENT_WIDTH, type: WidthType.DXA }, columnWidths: [col, CONTENT_WIDTH - col], rows: [new TableRow({ children: [makeImageCell(left), makeImageCell(right)] })] });
}

function slideHeader(number, title, time, objective, status = "培训内容") {
  const left = 7700;
  return [
    new Table({
      width: { size: CONTENT_WIDTH, type: WidthType.DXA },
      columnWidths: [left, CONTENT_WIDTH - left],
      rows: [new TableRow({ children: [
        cell([p(`建议PPT ${String(number).padStart(2, "0")}  ${title}`, { size: 25, bold: true, color: C.white, after: 0 })], left, C.navy, { compact: true }),
        cell([
          p(`${time}分钟`, { size: 18, bold: true, color: C.white, alignment: AlignmentType.CENTER, after: 0 }),
          p(status, { size: 14, color: "E4EEF4", alignment: AlignmentType.CENTER, after: 0 }),
        ], CONTENT_WIDTH - left, C.teal, { compact: true }),
      ] })],
    }),
    p(`本页目标：${objective}`, { size: 17, color: C.muted, italics: true, before: 70, after: 110 }),
  ];
}

function addSlide(children, slide) {
  children.push(pageBreak(), ...slideHeader(slide.n, slide.title, slide.time, slide.objective, slide.status || "培训内容"));
  if (slide.image) children.push(...imageBlock(slide.image.path, slide.image.caption, slide.image.width || 650, slide.image.height || 366));
  if (slide.twoImages) children.push(twoImages(slide.twoImages[0], slide.twoImages[1]));
  children.push(heading("PPT页面文案", 3));
  slide.points.forEach((item) => children.push(bullet(item)));
  if (slide.table) {
    children.push(p("", { after: 40 }));
    children.push(dataTable(slide.table.headers, slide.table.rows, slide.table.widths, { boldFirst: true, size: slide.table.size || 16 }));
  }
  children.push(heading("讲师讲解建议", 3));
  slide.notes.forEach((item) => children.push(p(item, { size: 19, line: 310 })));
  if (slide.caution) children.push(callout("边界提醒", slide.caution, "warning"));
  if (slide.interaction) children.push(callout("互动建议", slide.interaction, "action"));
}

const img = (name) => path.join(GEN, name);
const projectImg = (name) => path.join(ROOT, name);
const communityImg = (name) => path.join(COMMUNITY, name);

const slides = [
  {
    n: 1, title: "从录像回看到主动发现", time: 2,
    objective: "用一句话建立整场培训的统一主张。",
    image: { path: img("01-普通摄像机AI统一架构.png"), caption: "图1  普通摄像机通过后端AI和业务规则形成主动发现与处置闭环。" },
    points: [
      "不要求前端摄像机自带AI，优先复用已有IP摄像机、DVR和NVR。",
      "设备机房看固定设备状态，小区公共区域看人员、车辆和物品事件。",
      "最终目标不是多一个监控页面，而是异常主动找人、证据能够追溯。",
    ],
    notes: [
      "传统监控解决的是“发生问题后能不能回看”，本项目进一步解决“问题发生时能不能自动发现并进入处置流程”。",
      "本培训以设备机房监控系统和物业小区AI监控平台为案例，重点讲普通摄像机如何低成本获得新的业务价值。",
    ],
    caution: "AI无人值守指无人长期盯屏，不代表取消法定巡检、持证维保、消防值班和人工应急决策。",
  },
  {
    n: 2, title: "本次培训学完要会什么", time: 2,
    objective: "明确物业工程人员应掌握的五项实用能力。",
    points: [
      "判断现有摄像机能否利旧，而不是先讨论更换设备。",
      "按配电房、水泵房、电梯、通道、地库等场景选择AI任务。",
      "理解固定状态识别和动态事件识别为什么采用不同规则。",
      "会检查ROI、持续时间、告警证据和误报原因。",
      "能提出一个小范围试点方案，并知道怎样验收和逐步扩面。",
    ],
    table: {
      headers: ["模块", "建议时间", "核心问题"],
      rows: [
        ["统一原理", "13分钟", "普通摄像机怎样变成AI感知终端"],
        ["设备机房", "20分钟", "不同机房怎样看状态、读仪表、管风险"],
        ["小区公共区域", "10分钟", "怎样识别人、车、物品及持续事件"],
        ["落地与验收", "10分钟", "怎样控制成本、误报和实施风险"],
        ["演练与答疑", "5分钟", "怎样把方法用于本项目真实点位"],
      ], widths: [2400, 1800, CONTENT_WIDTH - 4200], size: 17,
    },
    notes: ["培训不要求学员掌握模型训练代码，而是要求能够把设备风险翻译成摄像机点位、识别对象、判断规则和处置动作。"],
  },
  {
    n: 3, title: "为什么优先利旧普通摄像机", time: 3,
    objective: "从物业存量条件和全生命周期成本解释项目路线。",
    points: [
      "小区和设备机房通常已经具备摄像机、NVR、网络和录像存储。",
      "AI可以在边缘服务器或中心服务器运行，前端摄像机只需稳定提供视频流。",
      "使用副码流、按需抽帧和ROI可以显著减少带宽、解码和推理压力。",
      "后端算法和规则可更新，避免每增加一个识别任务就更换一批摄像机。",
    ],
    table: {
      headers: ["改造方式", "优点", "主要问题", "适用建议"],
      rows: [
        ["全部更换AI摄像机", "前端独立运行", "投资高、型号和算法绑定", "只在确需前端实时响应的点位使用"],
        ["普通摄像机+边缘AI", "利旧、算法统一、扩展灵活", "需要做好容量和网络设计", "本项目主路线"],
        ["持续上传云端大模型", "复杂理解能力强", "费用、带宽、时延和隐私压力", "低频复核或报告生成"],
      ], widths: [2100, 2200, 3100, CONTENT_WIDTH - 7400], size: 16,
    },
    notes: [
      "“低成本”不是只看采购价格，而要看五年内的更换、带宽、算力、授权、维护和现场调试成本。",
      "固定场景通常不需要模型一直看整幅画面。只对关键区域低频抽帧，再用规则确认，往往更符合物业运营。",
    ],
  },
  {
    n: 4, title: "普通摄像机能做什么，不能做什么", time: 3,
    objective: "建立视觉AI、IoT、声纹和人工职责的清晰边界。",
    image: { path: img("03-普通摄像机能力边界.png"), caption: "图2  普通摄像机能力边界：看得见、需要补采集、不能替代。" },
    points: [
      "可直接识别：表计、灯态、档位、积水、烟火、堵塞、垃圾、人员和车辆事件。",
      "需要补充：精确温湿度、隐藏压力流量、干接点、振动和机械异响。",
      "不得替代：消防主机法定信号、专业检测、持证操作和事故责任判断。",
    ],
    notes: ["工程人员应先问“摄像机是否能稳定看见”，再决定是否用视觉。看不见或无法量化的量，不应为了追求全视觉而勉强识别。"],
  },
  {
    n: 5, title: "统一技术链路：从视频流到工单", time: 3,
    objective: "让学员理解普通摄像机AI化的完整系统组成。",
    image: { path: img("01-普通摄像机AI统一架构.png"), caption: "图3  两个项目共用的五段式技术链路。" },
    points: [
      "视频源：普通IP摄像机或NVR提供RTSP副码流。",
      "边缘采集：在线探测、画质检查、抽帧、分组、过载保护。",
      "AI识别：目标检测、OCR、指针表读取、灯态和ROI变化分析。",
      "业务规则：阈值、连续帧、持续时间、多源关联、去重和优先级。",
      "处置闭环：截图或短视频、消息通知、工单、人工复核和样本回流。",
    ],
    notes: [
      "AI模型只是链路中的一段。摄像机断流、画面模糊、规则配置错误、通知失败或无人接单，都会让整个项目失效。",
      "因此项目验收必须覆盖从摄像机到人员处置的全链路，而不是只测试模型能否识别一张图片。",
    ],
  },
  {
    n: 6, title: "两个项目怎样形成完整物业AI体系", time: 4,
    objective: "明确两个项目的互补关系和当前能力状态。",
    image: { path: img("02-双项目场景地图.png"), caption: "图4  设备机房与小区公共区域共用摄像机接入、AI分析和告警闭环。" },
    points: [
      "设备机房监控系统：擅长读取固定设备、仪表、指示灯、开关和地面状态。",
      "物业小区AI监控平台：擅长管理多路视频，对电梯、通道、单元门、地库和出入口事件进行治理。",
      "两者可共用摄像机台账、边缘节点、告警中心、工单体系、人工复核和模型管理。",
    ],
    table: {
      headers: ["状态", "可用于培训的表达", "不得使用的表达"],
      rows: [
        ["已具备", "系统已有界面、接口、规则或闭环能力", "所有现场都已稳定投产"],
        ["试点/待现场验收", "已有任务配置和技术链路，需真实样本验证", "准确率已经全面达标"],
        ["可扩展", "已有技术路线或接口预留", "当前系统已经正式支持"],
      ], widths: [1900, 4600, CONTENT_WIDTH - 6500], size: 16,
    },
    notes: [
      "小区平台已经具备摄像机/NVR接入、边缘采集、告警、工单、复核、样本和发布治理底座。当前真实模型仍需按场景完成现场样本、影子运行和正式验收。",
      "培训中主动区分状态，能够避免把演示能力包装成生产结论，增强工程人员对项目的信任。",
    ],
  },
  {
    n: 7, title: "摄像机利旧前先做六项检查", time: 2,
    objective: "给出现场可以直接执行的摄像机适配检查方法。",
    points: [
      "接入：能否通过摄像机或NVR稳定取得RTSP/ONVIF视频。",
      "画面：目标是否清晰，是否存在模糊、遮挡、逆光、过曝、夜间不可见。",
      "机位：是否固定，设备柜门、保洁、施工和人员是否会频繁改变视角。",
      "码流：识别优先用副码流，人工回看和取证保留主码流。",
      "网络：评估NVR并发拉流、交换机带宽、跨网访问和断流重连。",
      "安全：账号独立、密码脱敏、最小权限、网络分区和操作审计。",
    ],
    table: {
      headers: ["检查结果", "处理方法"],
      rows: [
        ["可直接利旧", "画面稳定、对象清晰、流可持续拉取，进入ROI和样本阶段"],
        ["调整后利旧", "调整焦距、补光、曝光、角度、码流参数或NVR并发策略"],
        ["不适合视觉", "对象隐藏、画面经常变化或无法量化，改用IoT/设备接口"],
      ], widths: [2600, CONTENT_WIDTH - 2600], size: 17,
    },
    notes: ["不要把“摄像机在线”理解为“AI可用”。AI需要的是目标在关键时段持续清晰可见；一张白天截图清楚，不代表夜间、柜门开启或照明关闭时仍可识别。"],
    interaction: "展示一张本项目摄像机画面，请学员判断：能否利旧、需要调整什么、哪些目标应该单独建立ROI。",
  },
  {
    n: 8, title: "两种判断方法：设备状态与动态事件", time: 2,
    objective: "解释两个项目为什么不能共用一套简单的单帧规则。",
    image: { path: img("06-小区动态事件时序判断.png"), caption: "图5  小区事件需要区域、连续帧、持续时间和告警去重共同判断。" },
    points: [
      "设备机房：关注固定位置的数值、灯态、档位和环境是否偏离正常。",
      "小区公共区域：关注人员、车辆或物品是否进入指定区域并持续形成事件。",
      "烟火、困人、挡门、堵塞、积水等高风险事件要保留前后帧或短视频证据。",
    ],
    table: {
      headers: ["类型", "典型输入", "主要规则", "常见误报"],
      rows: [
        ["固定状态", "仪表、灯、开关、地面ROI", "阈值、状态组合、连续帧", "反光、遮挡、镜头移动"],
        ["动态事件", "人、车、物品、门区", "指定区域、持续时间、轨迹、去重", "短时经过、装卸、保洁施工"],
      ], widths: [1700, 2700, 3100, CONTENT_WIDTH - 7500], size: 16,
    },
    notes: ["例如有人从消防通道走过是正常行为，只有杂物或车辆持续占用保护区域才构成事件。单帧识别只能生成候选，业务规则决定是否形成正式告警。"],
  },
  {
    n: 9, title: "设备机房总策略：按风险配置最小组合", time: 2,
    objective: "先建立分机房差异化配置框架。",
    image: { path: img("05-分机房低成本监管策略.png"), caption: "图6  不同设备机房的摄像机重点、补充采集和判断逻辑。" },
    points: [
      "配电房优先关注火烟、灯态、档位和表计。",
      "水泵与消防泵房优先关注积水、压力、运行反馈和自动状态。",
      "空调机房关注冷凝水、温湿度、设备运行与季节负荷。",
      "电梯机房、发电机房和弱电机房分别补充声音、振动或设备接口。",
    ],
    notes: ["一台摄像机全任务运行并不代表更安全。任务越多，算力和误报越高。应根据机房风险只启用必要任务，再用传感器或设备信号补齐视觉盲区。"],
  },
  {
    n: 10, title: "配电房：看状态、看参数、看环境", time: 2,
    objective: "给出配电房的低成本视觉监管方案和安全边界。",
    points: [
      "摄像机：电流/电压表、故障或跳闸灯、运行灯、开关档位、门区、烟火和进水区域。",
      "补充采集：温湿度、烟感、漏水、智能电表；温升和局放使用专业设备。",
      "核心价值：发现状态误置、参数偏离、异常指示和环境风险。",
    ],
    table: {
      headers: ["场景", "建议规则", "收到告警后的动作"],
      rows: [
        ["故障灯亮", "连续多帧亮起，并关联电流或保护信息", "核对负荷和保护记录，按制度现场确认"],
        ["开关不在自动档", "不在批准检修时段且持续超过设定时间", "核对作业票和交接记录，严禁AI直接操作"],
        ["火烟候选", "视觉连续确认；有烟感时提高优先级", "立即按消防和电气预案升级"],
        ["地面积水", "积水ROI扩大或漏水信号触发", "先评估带电风险，禁止盲目进入"],
      ], widths: [2100, 4000, CONTENT_WIDTH - 6100], size: 15,
    },
    notes: ["普通摄像机可以读取柜门外可见状态，但不能替代红外测温、绝缘检测和电气保护装置。培训中必须把“辅助发现”和“电气安全操作”分开。"],
    caution: "AI不直接执行分合闸、复位或旁路操作；涉及高压设备必须由持证人员按操作票执行。",
  },
  {
    n: 11, title: "生活水泵房与消防泵房：视觉和压力信号互证", time: 4,
    objective: "说明相似设备如何因业务责任不同而采用不同告警策略。",
    points: [
      "共同观察：压力表、运行/故障灯、手自动档位、易积水区域和阀门可见状态。",
      "生活水泵房：重点关注压力不上升、频繁启停、跑冒滴漏和水箱液位。",
      "消防泵房：重点确认控制柜长期处于规定自动状态，监管故障灯、压力和积水。",
      "消防泵试机、检修和联动测试必须标注维护工况，避免形成无效告警。",
    ],
    table: {
      headers: ["组合证据", "可能问题", "处置重点"],
      rows: [
        ["运行灯亮+压力不上升", "泵空转、阀门异常、管路泄漏或仪表异常", "核对泵声、电流、阀位和现场压力"],
        ["积水画面+漏水信号", "泄漏或排水异常", "确认水源、排水、防滑和电气风险"],
        ["高液位+泵未运行", "浮球、控制回路、电源或泵故障", "按排水预案升级，防止倒灌"],
        ["消防泵不在自动档", "检修未恢复或状态误置", "立即核对值班记录和批准作业"],
      ], widths: [3000, 3300, CONTENT_WIDTH - 6300], size: 15,
    },
    notes: [
      "消防泵房和生活水泵房设备相似，但告警责任不同。消防泵房更强调法定状态和应急保障，不能把AI识别结果替代消防控制系统信号。",
      "声纹可用于发现水泵声音偏离，但要按停止、启动、稳定运行和变频工况分别建立正常基线。",
    ],
  },
  {
    n: 12, title: "空调机房：必须把季节、负荷和运行计划带入判断", time: 2,
    objective: "避免把暖通系统正常变工况误判为异常。",
    points: [
      "摄像机观察控制柜灯态、仪表、阀门执行器可见位置、冷凝水和人员进入。",
      "IoT或系统接口采集供回水温度、压差、流量、电流、频率和启停反馈。",
      "声纹关注冷冻泵、冷却泵、风机和压缩机的运行声音偏离。",
      "规则必须知道季节模式、运行计划、设备组合和变频负荷。",
    ],
    table: {
      headers: ["错误做法", "推荐做法"],
      rows: [
        ["所有时段使用同一阈值", "区分制冷季、过渡季、停机和维护工况"],
        ["只看温度超限", "结合阀位、泵运行、频率、温差和持续时间"],
        ["声音稍有变化立即告警", "按设备与工况建立基线，先影子运行"],
        ["发现异常直接远程启停", "提供证据和建议，由授权人员执行"],
      ], widths: [4000, CONTENT_WIDTH - 4000], size: 16,
    },
    notes: ["暖通设备本身就是变工况系统。AI若不知道季节和负荷，会把正常变化识别成故障。工程逻辑和运行计划往往比单纯提高模型复杂度更重要。"],
  },
  {
    n: 13, title: "电梯机房、发电机房与弱电机房", time: 2,
    objective: "覆盖其他关键机房并明确专业系统的优先级。",
    points: [
      "电梯机房：看控制柜灯态、烟火、进水和非授权进入，声音只作为异常提醒。",
      "发电机房：看控制屏、自动/手动、运行灯、油液泄漏迹象和烟火，区分待机、试机、带载。",
      "弱电机房：看机柜灯态、门区、烟雾、漏水和堆物，同时接入UPS、空调和网管告警。",
    ],
    table: {
      headers: ["机房", "视觉适合", "应优先依赖"],
      rows: [
        ["电梯机房", "可见告警、环境和门区", "电梯控制系统、专业检验和持证维保"],
        ["发电机房", "控制屏、模式、泄漏、烟火", "控制器、电池、油位及试机记录"],
        ["弱电机房", "灯态、门区、烟雾、积水", "UPS、精密空调、网管和环境监控"],
      ], widths: [2100, 3600, CONTENT_WIDTH - 5700], size: 16,
    },
    notes: ["这些机房都适合普通摄像机提供辅助证据，但不应让视觉系统覆盖专业控制系统已经能够准确提供的数据。最佳方案是把两类证据关联在同一告警中。"],
  },
  {
    n: 14, title: "ROI：同一画面拆成多个业务点位", time: 2,
    objective: "具体展示普通摄像机读取设备状态的实现方式。",
    image: { path: img("04-机房视觉AI观察图.png"), caption: "图7  现场实拍、仪表灯态与积水ROI组合示例。" },
    points: [
      "一个仪表、一个指示灯、一个开关分别建立ROI，不用整柜大框代替。",
      "仪表配置量程、单位、正常范围；灯配置颜色和正常状态；开关配置允许档位。",
      "积水只框真实风险地面，并采集干燥、反光、拖地和低照度样本。",
      "摄像机移动、设备更换、柜门状态或照明变化后重新校准。",
    ],
    notes: [
      "ROI把工程人员的观察习惯结构化：先定位对象，再读取状态，再用设备规则判断是否异常。",
      "固定机位是低成本方案的重要前提。机位稳定后，小范围ROI通常比整幅画面通用识别更容易控制误报和算力。",
    ],
    caution: "表计AI读数出现异常时，应同时查看原始画面和现场真值，不能只看系统生成的数字。",
  },
  {
    n: 15, title: "视觉为主，IoT和声纹补足盲区", time: 2,
    objective: "展示本项目多源采集能力及正确定位。",
    twoImages: [
      { path: projectImg("sensors-full-audit.png"), caption: "图8  传感器点位和在线状态管理界面（测试数据）。", width: 305, height: 203 },
      { path: projectImg("audio-sources-full-audit.png"), caption: "图9  声纹点位、基线和监测界面（测试数据）。", width: 305, height: 203 },
    ],
    points: [
      "IoT适合连续真值：温湿度、压力、液位、流量、电流、门磁和干接点。",
      "声纹适合旋转设备：水泵、风机、电机、轴承等运行声音偏离。",
      "视觉告警可以联动数值趋势和声音片段，形成更完整的现场证据。",
      "声纹首先回答“是否偏离正常”，不直接给出具体机械故障结论。",
    ],
    notes: ["多源不是采集越多越好。只有当第二种证据能够改变告警优先级、减少误报或指导处置时，才值得接入。"],
  },
  {
    n: 16, title: "小区AI监控平台：把多路视频变成巡查任务", time: 2,
    objective: "介绍第二个项目的规模化视频接入与业务平台价值。",
    image: { path: communityImg("public-monitor-wall-2026-06-07-v2.png"), caption: "图10  物业小区AI实时监控大屏演示界面；彩条和占位画面不代表真实现场识别结果。" },
    points: [
      "按小区、楼栋、场景和摄像机组织视频资源。",
      "对高风险视频保留最低识别频率，低风险视频在过载时降频。",
      "告警中心统一汇总事件、证据、状态和工单。",
      "模型工坊支持样本、复核、训练、评估、灰度发布和回滚治理。",
    ],
    notes: [
      "小区平台当前重点包括海康摄像机/NVR利旧接入、边缘代理、容量验证和识别闭环。项目按分阶段容量验证推进，不应把目标规模直接表述为已经现场满载投产。",
      "正式扩面前要在真实NVR、网络、边缘主机和模型条件下完成长稳和容量测试。",
    ],
  },
  {
    n: 17, title: "电梯轿厢：重点不是识别到人，而是判断事件", time: 3,
    objective: "讲解电梯摄像机可复用的典型任务和时序证据。",
    points: [
      "大件或电动车入梯：识别目标进入轿厢区域，并保留关键帧。",
      "持续挡门：目标持续位于门区，过滤正常上下客和短暂停留。",
      "疑似困人：人员异常长时间滞留，需要持续证据并快速人工复核。",
      "地面脏污：垃圾、污渍或液体痕迹进入保洁处置流程。",
      "人员拥挤：可作为运营提示，不能仅凭单帧人数做安全结论。",
    ],
    table: {
      headers: ["事件", "关键ROI/时间", "误报控制", "建议处置"],
      rows: [
        ["挡门", "轿门区域+持续时间", "过滤正常进出和短暂停留", "通知中控并查看短视频"],
        ["困人", "轿厢人员+异常滞留", "关联门状态或电梯事件", "按困人流程立即人工确认"],
        ["大件/电动车", "轿厢主体区域", "区分轮椅、婴儿车和合规搬运", "按项目管理规则劝阻或记录"],
        ["地面脏污", "轿厢地面ROI", "过滤反光、影子和地板纹理", "生成保洁工单并复核"],
      ], widths: [1700, 2600, 3100, CONTENT_WIDTH - 7400], size: 15,
    },
    notes: ["电梯高风险事件必须以时序证据为基础。当前相关识别任务属于试点和现场验收范畴，不能仅凭合同样例或演示数据宣称已经达到生产准确率。"],
    caution: "困人、门安全等事件不得被二次模型或低置信度机制自动压制；任何自动判断都不能替代电梯控制系统和应急流程。",
  },
  {
    n: 18, title: "楼道、消防通道与单元门", time: 3,
    objective: "说明通道类场景怎样通过ROI和持续时间降低误报。",
    points: [
      "消防通道堵塞：纸箱、推车、施工材料等持续占用保护区域。",
      "楼道堆物和垃圾：按位置、体积和持续时间进入巡查或保洁流程。",
      "电动车停放：识别电动车进入楼道或通道区域，关联项目管理规则。",
      "烟火：高风险候选保留，不允许因二次复核模型而被自动消除。",
      "单元门长开：门扇持续开启，结合门磁或门禁记录提高可信度。",
    ],
    table: {
      headers: ["容易误判的正常情况", "系统应怎样过滤"],
      rows: [
        ["行人、保洁车或搬运物短时经过", "设置持续时间并跟踪目标是否离开ROI"],
        ["经批准的装修材料临时转运", "接入作业计划或维护时段，保留记录"],
        ["夜间补光切换、影子或镜头污渍", "先通过画质巡检和困难负样本验证"],
        ["门正常开启供人员通行", "门区状态持续超过规则时限才生成候选"],
      ], widths: [4700, CONTENT_WIDTH - 4700], size: 16,
    },
    notes: ["通道管理不是“看到物体就报警”，而是判断物体是否在不应占用的位置持续存在。把业务规则讲清楚，比只介绍模型名称更容易让物业人员接受。"],
  },
  {
    n: 19, title: "地库、出入口与公共区域", time: 2,
    objective: "扩展普通摄像机在车辆、倾倒和夜间安全场景中的应用。",
    points: [
      "车辆违停：车辆进入禁停区域并持续停留。",
      "车道占用：车辆或物品影响消防、出入口或主通道通行。",
      "大件垃圾倾倒：物品在指定区域出现并持续存在，形成环境工单。",
      "夜间异常进入：限定区域、限定时段、持续轨迹与人工复核。",
      "人员跌倒、聚集、停车场烟火等作为扩展场景，需单独样本和验收。",
    ],
    table: {
      headers: ["当前状态", "场景"],
      rows: [
        ["已有配置/待现场验收", "出入口违停、车道占用、大件垃圾倾倒、夜间入侵"],
        ["扩展或预留", "公共区域跌倒/烟火、停车场综合安全、垃圾站卫生"],
      ], widths: [3000, CONTENT_WIDTH - 3000], size: 17,
    },
    notes: ["小区平台运行时已经配置部分出入口事件，但公共区域、停车场和垃圾站的部分模型组仍属于预留或待真实模型接入能力。培训应以“可扩展”表达，不作为现阶段交付承诺。"],
  },
  {
    n: 20, title: "从识别结果到物业处置闭环", time: 3,
    objective: "把两个项目的业务价值落实到接警、派单和复核。",
    image: { path: img("08-物业AI告警处置闭环.png"), caption: "图11  发现、确认、告警、处置、复核和优化六步闭环。" },
    points: [
      "发现：视频ROI为主，IoT和声纹按需补充。",
      "确认：连续帧、持续时间、多源关联和系统健康检查。",
      "告警：保存位置、设备、时间、原图、短视频、数值和规则原因。",
      "处置：确认接警、转派、到场、升级、恢复和关闭。",
      "复核：有效、误报或漏报结论进入样本和阈值优化。",
    ],
    notes: [
      "“确认接警”只表示有人接手，不等于问题解决。关闭告警前必须记录现场现象、采取措施和恢复证据。",
      "若同类告警长期被忽略，说明规则、ROI、工况或责任流程需要整改，而不是继续扩大AI点位。",
    ],
    interaction: "请学员用30秒回答一条告警必须说清的五件事：哪里、什么、证据、谁处理、何时升级。",
  },
  {
    n: 21, title: "项目优势：利旧、可控、可扩展", time: 3,
    objective: "集中说明项目特点、优势和落地性。",
    image: { path: img("07-普通摄像机低成本部署拓扑.png"), caption: "图12  利旧摄像机和NVR，在后端新增边缘AI与业务闭环。" },
    points: [
      "低投入：前端设备利旧，只在关键盲区增加少量IoT或声纹。",
      "低算力：副码流、ROI、按需抽帧、静态预过滤和任务分级。",
      "低带宽：本地或边缘处理，主码流不长期送入AI。",
      "可解释：告警能说明哪个区域、什么状态、持续多久、命中什么规则。",
      "可迭代：人工复核形成困难样本，模型和阈值支持影子、灰度和回滚。",
      "可复制：按机房和公共区域模板快速复制，再按现场校准。",
    ],
    notes: ["项目优势不是承诺零误报，而是把误报控制、容量保护、系统健康、人工复核和变更回滚设计进系统，使AI具备长期运营条件。"],
  },
  {
    n: 22, title: "落地方法：从少量典型点位开始", time: 2,
    objective: "给出项目实施、影子运行和验收的可执行步骤。",
    points: [
      "第一步：建立摄像机、NVR、场景、楼栋、机房和责任人台账。",
      "第二步：完成RTSP探测、画质检查、昼夜检查和容量基线。",
      "第三步：选择少量高价值场景，配置ROI、规则和处置SOP。",
      "第四步：采集正常、异常和困难负样本，先做离线回放。",
      "第五步：影子运行只记录不外发，持续复核误报、漏报和时延。",
      "第六步：现场验收后分批开放告警，失败时回滚。",
    ],
    table: {
      headers: ["验收维度", "必须关注"],
      rows: [
        ["识别质量", "Precision、Recall、误报/摄像头日、关键漏报、昼夜与困难样本"],
        ["系统可靠性", "在线率、断流重连、队列年龄、推理时延、磁盘和数据库"],
        ["业务闭环", "证据回放、通知重试、接警、工单、关闭和复核"],
        ["现场可维护性", "ROI重校准、维护模式、权限审计、配置回滚和人员掌握度"],
      ], widths: [2600, CONTENT_WIDTH - 2600], size: 16,
    },
    notes: [
      "项目资料中的正式验收基线强调真实现场样本、摄像头日、昼夜条件和完整事件台账。合同样例、模拟数据和一次成功抓帧只能证明集成链路，不能证明生产准确率。",
      "扩大路数前必须在真实NVR、网络、GPU和模型条件下分阶段压测，过载时优先保留高风险场景，允许丢弃过期帧，不允许无界排队。",
    ],
  },
  {
    n: 23, title: "情景演练与课程收束", time: 5,
    objective: "检验学员能否把风险、点位、规则和处置串成方案。",
    points: [
      "场景：地下生活水泵房已有普通摄像机、压力表和漏水传感器。",
      "问题：曾发生2号泵运行灯亮但压力不上升，夜间人员巡查间隔较长。",
      "任务：设计摄像机ROI、补充采集、组合规则、告警证据和处置步骤。",
    ],
    table: {
      headers: ["讨论项", "参考答案"],
      rows: [
        ["摄像机ROI", "出口压力表、运行/故障灯、手自动旋钮、易积水地面"],
        ["补充信号", "漏水、泵运行反馈、电流；条件允许增加泵声音基线"],
        ["组合规则", "运行灯亮+压力持续不上升；积水画面+漏水信号"],
        ["告警证据", "前后截图、压力趋势、灯态、声音片段、位置和持续时间"],
        ["处置闭环", "接警→现场核实→按规程检查泵阀管路→复核恢复→记录原因"],
      ], widths: [2100, CONTENT_WIDTH - 2100], size: 16,
    },
    notes: [
      "课程最后收束四句话：先定义风险再选AI；看得见的先用摄像机；单帧识别不是结论；真正价值在异常闭环和持续优化。",
      "课后建议每位学员从本项目选择一个真实点位，提交一张画面、三个监测信号、一条组合告警规则和一个处置责任人。",
    ],
  },
];

function buildDocument() {
  const children = [];

  // Cover
  children.push(
    p("物业工程技术人员专题培训", { size: 19, bold: true, color: C.teal, before: 240, after: 150 }),
    p("普通摄像机赋能物业AI监管", { size: 42, bold: true, color: C.navy, after: 90, line: 500 }),
    p("从设备机房无人值守到小区公共区域智能巡查", { size: 25, bold: true, color: C.cyan, after: 160 }),
    callout("核心主张", "复用普通摄像机和原有NVR，在后端增加边缘采集、ROI、轻量AI和业务规则，让监控从“事后回看”升级为“主动发现、证据留存和工单闭环”。", "action"),
    ...imageBlock(img("02-双项目场景地图.png"), "设备机房监控系统 × 物业小区AI监控平台", 640, 360),
    dataTable(
      ["培训对象", "建议时长", "建议PPT", "文档用途"],
      [["物业工程技术人员、工程主管和值班人员", "约60分钟", "23页", "PPT素材+逐页讲师手册+实施附录"]],
      [2800, 1500, 1200, CONTENT_WIDTH - 5500],
      { size: 16, headerSize: 16 }
    ),
    p("版本：2026年9月。系统截图中的点位、时间和数据为测试或演示信息；正式能力以现场配置和验收结果为准。", { size: 15, color: C.muted, italics: true, before: 120, alignment: AlignmentType.CENTER }),
  );

  children.push(pageBreak(), heading("使用说明", 1));
  children.push(p("本文档不是软件说明书，而是一份可直接拆分为培训PPT的素材与讲师手册。每一节对应一页建议PPT，包含页面文案、讲解重点、插图、互动方法和能力边界。", { size: 20 }));
  children.push(callout("建议讲法", "始终沿着“物业风险→摄像机看什么→AI如何判断→告警带什么证据→人员怎样处置”展开，不按系统菜单逐项介绍。", "success"));
  children.push(heading("图片标识规则", 2));
  [
    "“现场实拍”：来自项目现场或既有设备照片，可证明实际对象和安装条件。",
    "“系统界面”：来自两个项目当前软件；测试数据不能作为正式项目指标。",
    "“应用场景示意图”：依据项目功能自动绘制，用于解释架构、规则和实施方法。",
    "“演示界面”：包含彩条、占位流或模拟数据，只用于说明平台结构。",
  ].forEach((x) => children.push(bullet(x)));
  children.push(heading("课程时间总览", 2));
  children.push(dataTable(
    ["章节", "建议页码", "时间"],
    [
      ["普通摄像机AI化原理", "1-8", "17分钟"],
      ["设备机房差异化应用", "9-15", "20分钟"],
      ["小区公共区域应用", "16-19", "10分钟"],
      ["闭环、优势与实施", "20-22", "8分钟"],
      ["演练与答疑", "23", "5分钟"],
    ], [4600, 2400, CONTENT_WIDTH - 7000], { boldFirst: true, size: 17 }
  ));

  slides.forEach((slide) => addSlide(children, slide));

  // Appendices
  children.push(pageBreak(), heading("附录A  两个项目的场景与能力状态矩阵", 1));
  children.push(p("状态定义：已具备=系统已有相应业务能力；试点/待验收=已有任务或链路但仍需真实现场验证；扩展=技术路线或接口预留。", { size: 18, color: C.muted }));
  children.push(dataTable(
    ["业务域", "场景", "普通摄像机任务", "状态", "关键边界"],
    [
      ["设备机房", "控制柜", "指针表、数字表、指示灯、开关档位", "已具备", "现场逐柜校准"],
      ["设备机房", "环境", "积水、烟火、人员进入", "已具备/需现场验收", "火烟与积水保留人工确认"],
      ["设备机房", "泵/风机/电机", "摄像机联动声纹异常", "已具备链路", "异常偏离不等于故障诊断"],
      ["设备机房", "传感器", "温湿度、压力、液位、漏水等关联", "已具备链路", "以真实设备接口为准"],
      ["小区", "电梯轿厢", "大件、挡门、脏污、困人、电动车、拥挤", "试点/待验收", "困人和门安全不得自动压制"],
      ["小区", "消防通道", "堵塞、堆物、垃圾、电动车、烟火", "试点/待验收", "必须有持续时间证据"],
      ["小区", "单元门", "门口堆物、长时间开启", "试点/待验收", "建议与门磁/门禁互证"],
      ["小区", "出入口", "违停、车道占用、倾倒、夜间入侵", "试点/待验收", "限定区域与时段"],
      ["小区", "公共区域", "跌倒、烟火、异常聚集", "扩展", "需专项模型和高风险验收"],
      ["小区", "停车场/垃圾站", "积水、火烟、人员跌倒、卫生事件", "扩展", "当前部分模型组为预留"],
    ], [1300, 1900, 3350, 1700, CONTENT_WIDTH - 8250], { boldFirst: true, size: 13, headerSize: 15 }
  ));

  children.push(pageBreak(), heading("附录B  摄像机利旧现场检查表", 1));
  children.push(dataTable(
    ["检查项", "现场填写", "合格判断"],
    [
      ["摄像机/通道编号", "", "与台账、NVR通道一致"],
      ["位置与场景类型", "", "能够明确归属机房、楼栋和业务场景"],
      ["品牌、型号、分辨率", "", "满足目标识别清晰度"],
      ["RTSP/ONVIF接入", "", "连续拉流、断流可重连"],
      ["主码流/副码流", "", "识别用副码流，主码流供回看"],
      ["白天与夜间画质", "", "无严重过曝、模糊、逆光和噪点"],
      ["目标尺寸与角度", "", "仪表、灯、门区或事件区域足够清晰"],
      ["机位稳定性", "", "无频繁移动、震动或云台漂移"],
      ["遮挡与环境变化", "", "柜门、保洁、施工和绿化不长期遮挡"],
      ["NVR并发与网络", "", "拉流不会明显影响录像和网络"],
      ["账号与网络安全", "", "独立账号、脱敏、最小权限、网络分区"],
      ["结论", "□直接利旧  □调整后利旧  □改用其他采集", "责任人与完成日期明确"],
    ], [2700, 3900, CONTENT_WIDTH - 6600], { boldFirst: true, size: 15 }
  ));

  children.push(pageBreak(), heading("附录C  AI点位勘察与规则设计表", 1));
  children.push(dataTable(
    ["字段", "填写内容"],
    [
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
    ], [3200, CONTENT_WIDTH - 3200], { boldFirst: true, size: 16 }
  ));

  children.push(pageBreak(), heading("附录D  试点验收与扩面检查", 1));
  children.push(dataTable(
    ["维度", "检查内容", "记录/证据"],
    [
      ["样本", "正样本、负样本、困难负样本；昼夜、正常、设备异常等条件", "样本清单、人工标签、来源说明"],
      ["准确性", "每个事件分别统计Precision、Recall和关键漏报", "正式验收报告"],
      ["误报", "按摄像头日统计，而不是只计算图片准确率", "最终事件台账和复核结论"],
      ["时序", "挡门、堵塞、困人、积水等事件的发现时延", "事件开始/结束与检测时间"],
      ["可靠性", "断流、重连、队列、推理时延、磁盘、数据库和通知重试", "运行指标和健康报告"],
      ["闭环", "打开、接警、转派、处理、关闭、证据回放", "工单与审计记录"],
      ["发布", "离线验证、影子运行、灰度、回滚", "发布计划和证据引用"],
      ["扩面", "真实NVR、网络、边缘主机、GPU和模型容量", "分阶段压测和长稳报告"],
    ], [1700, 4650, CONTENT_WIDTH - 6350], { boldFirst: true, size: 15 }
  ));
  children.push(callout("项目资料中的建议门槛", "普通事件初验建议Precision≥0.90、Recall≥0.85，稳定期建议Precision≥0.93、Recall≥0.90；困人、跌倒、烟火等高风险事件要求更严格。实际合同和项目制度可以采用更高标准。", "warning"));
  children.push(p("说明：这些门槛必须使用真实现场标签、预测、事件台账和有效摄像头日计算；模拟样例和一次抓帧成功不能计入正式验收证据。", { size: 17, color: C.muted, italics: true, before: 100 }));

  children.push(pageBreak(), heading("附录E  讲师常见问答", 1));
  const qa = [
    ["普通摄像机真的不用换吗？", "多数场景可以利旧，但必须通过拉流、画质、角度、夜间和稳定性检查。目标太小、严重逆光或机位经常变化时，可能需要调整或更换。"],
    ["为什么不能只用一个通用大模型？", "物业点位数量多且长期运行。固定ROI、小模型和规则更节省算力、容易解释；大模型适合低频复核、配置草案和报告生成。"],
    ["识别一次成功是否可以上线？", "不可以。正式上线需要真实正负样本、困难场景、昼夜验证、摄像头日、时延、系统可靠性和闭环验收。"],
    ["误报很多怎么办？", "先检查画质、ROI、持续时间、维护工况、阈值、去重和困难样本，不能只提高置信度，否则可能增加漏报。"],
    ["有了AI还需要巡检吗？", "需要。AI提高观察频率和异常发现效率，但不能覆盖触摸、气味、紧固、润滑、绝缘、专业检测和法定职责。"],
    ["声纹能直接判断轴承故障吗？", "本项目首先用于发现声音偏离正常，具体故障仍需工程人员结合振动、温度、负荷和现场检查诊断。"],
    ["摄像机移动后是否还能用？", "必须重新检查画面、ROI、基线和阈值。系统应监控画面偏移和不可用状态。"],
    ["为什么要影子运行？", "影子阶段只记录候选、不正式外发，用于发现误报、漏报、容量和流程问题，避免未验证模型直接干扰现场。"],
  ];
  qa.forEach(([q, a]) => {
    children.push(p(q, { size: 19, bold: true, color: C.navy, before: 100, after: 40, keepNext: true }));
    children.push(p(a, { size: 18, after: 90, line: 300 }));
  });

  children.push(pageBreak(), heading("附录F  图片来源与使用边界", 1));
  children.push(p("本资料共使用8张自动生成的项目专属信息图和若干现有系统截图。信息图全部保存在培训素材目录，可在后续PPT中直接插入。", { size: 19 }));
  children.push(dataTable(
    ["类型", "用途", "使用边界"],
    [
      ["现场实拍", "展示真实控制柜、仪表、指示灯和安装条件", "可以证明对象和环境，不能单独证明识别准确率"],
      ["项目ROI截图", "展示仪表、灯态、积水等识别方式", "测试画面和数据需注明来源"],
      ["系统界面", "展示监控、传感器、声纹、告警和大屏", "演示数据不作为生产效果证明"],
      ["应用场景示意图", "解释架构、能力边界、判断逻辑和部署", "明确标注为示意图"],
    ], [2100, 3500, CONTENT_WIDTH - 5600], { boldFirst: true, size: 16 }
  ));
  children.push(heading("材料依据", 2));
  [
    "设备机房监控系统：摄像机管理、ROI识别、传感器、声纹、报警、工单、系统健康和项目路演材料。",
    "物业小区AI监控平台：摄像机/NVR利旧接入、边缘代理、容量治理、场景模型合同、告警工单、人工复核、模型发布和现场验收材料。",
    "所有现场阈值、处置动作和安全要求最终以设备说明书、现行法规、项目制度及持证人员判断为准。",
  ].forEach((x) => children.push(bullet(x)));
  children.push(callout("最终结论", "普通摄像机的真正价值，不是让画面显得更智能，而是让物业风险更早被发现、证据更完整、处置更及时、责任更清楚，并且能够以可控成本持续运行。", "success"));

  const doc = new Document({
    creator: "设备机房监控系统项目组",
    title: "普通摄像机赋能物业AI监管培训PPT素材与讲师手册",
    subject: "设备机房无人值守与小区公共区域智能巡查",
    description: "面向物业工程技术人员的60分钟培训素材",
    styles: {
      default: { document: { run: { font: "Microsoft YaHei", size: 21, color: C.ink }, paragraph: { spacing: { line: 320 } } } },
      paragraphStyles: [
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: "Microsoft YaHei", size: 32, bold: true, color: C.navy },
          paragraph: { spacing: { before: 260, after: 150 }, outlineLevel: 0 } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: "Microsoft YaHei", size: 27, bold: true, color: C.teal },
          paragraph: { spacing: { before: 200, after: 120 }, outlineLevel: 1 } },
        { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { font: "Microsoft YaHei", size: 23, bold: true, color: C.cyan },
          paragraph: { spacing: { before: 150, after: 90 }, outlineLevel: 2 } },
      ],
    },
    numbering: {
      config: [{
        reference: "bullet-list",
        levels: [
          { level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
            style: { paragraph: { indent: { left: 430, hanging: 230 } } } },
          { level: 1, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT,
            style: { paragraph: { indent: { left: 800, hanging: 220 } } } },
        ],
      }],
    },
    sections: [{
      properties: {
        page: {
          size: { width: PAGE_WIDTH, height: PAGE_HEIGHT },
          margin: { top: MARGIN, right: MARGIN, bottom: 850, left: MARGIN, header: 360, footer: 360 },
        },
      },
      headers: { default: new Header({ children: [new Paragraph({
        border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: C.teal, space: 3 } },
        children: [tr("普通摄像机AI物业应用  |  PPT素材与讲师手册", { size: 14, bold: true, color: C.muted })],
        spacing: { after: 40 },
      })] }) },
      footers: { default: new Footer({ children: [new Paragraph({
        alignment: AlignmentType.RIGHT,
        children: [tr("2026年9月  |  第 ", { size: 13, color: C.muted }), new TextRun({ children: [PageNumber.CURRENT], font: "Microsoft YaHei", size: 13, color: C.muted }), tr(" 页", { size: 13, color: C.muted })],
      })] }) },
      children,
    }],
  });
  return doc;
}

async function main() {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  const buffer = await Packer.toBuffer(buildDocument());
  fs.writeFileSync(OUT, buffer);
  console.log(OUT);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
