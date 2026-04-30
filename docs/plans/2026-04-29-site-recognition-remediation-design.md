# Site Recognition Remediation Design

**Goal**

把固定摄像机现场识别从“通用视觉演示”升级为“可配置、可解释、可验收、可长期维护”的现场应用能力，优先闭环火灾/烟雾/积水、指示灯、1类模拟仪表和1到2类关键开关状态。

**Current State**

- 通用视觉模型当前仍以 `fire / smoke / water_leak / intrusion` 为主，适合做火烟水和入侵筛查，但不适合直接承诺复杂柜体状态识别。
- ROI 专用识别已经覆盖指示灯和仪表，但仍停留在“亮灭判断”和“角度映射原型”阶段，缺少现场语义和完整标定。
- 前端 ROI 保存链路目前主要保存几何框，无法完整持久化语义、标定和开关状态配置。
- 报警输出仍以通用异常为主，缺少“哪个柜、哪个器件、当前什么状态、是否偏离正常值”的业务语义。
- 标注训练链路适合继续服务火烟水类模型，但不应成为固定机位开关识别的 MVP 依赖。

**Default Design**

本轮整改采用“固定机位场景模板 + 混合识别链路 + 语义化报警”的方案：

1. 通用模型继续负责 `fire / smoke / water_leak / intrusion`
2. 指示灯、仪表、开关统一纳入固定 ROI 专用识别
3. 文字标注只在建模阶段承担“语义锚点”和“位置锚点”，不把每帧 OCR 作为主判定链路
4. 报警统一输出结构化 ROI 语义，支撑现场验收和后续追责

**Recommended Scope**

本轮建议只做“现场可验收的最小可行闭环”，避免一开始追求跨柜型通用化：

1. 保持火烟水模型链路不拆不重构，只补现场样本和 ROI 收敛策略
2. 扩展摄像机 JSON 配置，补齐场景语义和开关 ROI 能力
3. 新增 `switch_detector`，先支持旋钮/拨杆/手柄式开关的固定机位识别
4. 改造相机详情页，使现场工程师能配置指示灯、仪表、开关的语义与标定
5. 升级 ROI 报警负载和文案，直接输出“柜体业务状态”

**Architecture**

整改后的现场识别分四层：

1. 场景模板层
   每台摄像机维护一份可持久化场景模板，描述主任务、柜体名称、关键 ROI 和正常状态。
2. 识别策略层
   火烟水继续走模型；指示灯、仪表、开关分别走最适合固定机位的 ROI 算法。
3. 语义映射层
   将原始亮灭、读数和开关角度映射成业务语义，例如“运行灯灭”“主断路器分闸”“电流表 86A 超限”。
4. 报警与验收层
   用统一的 ROI 结果结构和报警 JSON 支撑前端显示、告警闭环和验收指标统计。

**Why This Design**

- 它最大化利用了固定机位优势，不再把所有问题都变成通用目标检测。
- 它贴合现有代码结构，复用 `camera -> camera_service -> video_processor -> roi_results -> alarm` 这条主链路。
- 它把最难的跨柜型泛化问题后移，先拿到能部署、能解释、能验收的第一版。

**Phased Work Plan**

### Phase 0: Baseline Freeze and Pilot Scope

目标：冻结基线，选定首批试点柜型和开关类型。

- 固化当前火烟水、指示灯、仪表的测试基线
- 选定 1 个柜型、1 类模拟仪表、1 到 2 类关键开关
- 整理现场命名规则：摄像机名称、柜体名称、器件名称、报警文案词汇
- 收集一批白天/夜间/反光/遮挡样本作为后续验收基准

交付物：

- 试点柜型名单
- ROI 样本截图清单
- 当前基线问题列表

### Phase 1: Scene Template and Config Closure

目标：把“能识别”先变成“能配置、能保存、能回显”。

- 扩展数据模型，补齐指示灯语义字段、仪表标定字段和开关 ROI 结构
- 改造数据库 JSON 持久化和旧数据兼容
- 改造相机详情页，补全场景模板编辑能力
- 让 ROI 预览链路接受并返回完整配置

交付物：

- 相机场景模板数据结构
- 前端完整配置页
- 可回显的场景配置样板

### Phase 2: Switch Recognition MVP and Semantic Alarming

目标：让系统真正理解“当前状态是什么”。

- 新增固定 ROI 开关识别模块
- 将指示灯、仪表、开关统一纳入 ROI 结果结构
- 扩展报警负载和描述文案
- 在前端列表/详情页展示更清晰的 ROI 语义

交付物：

- `switch_detector`
- 统一 ROI 结果模型
- 语义化报警输出

### Phase 3: Site Hardening and Acceptance

目标：把第一版能力变成可验收版本。

- 现场校准参数复核
- 误报/漏报回灌
- 形成按任务拆分的验收记录
- 输出一版标准化配置模板和现场调试 SOP

交付物：

- 现场验收记录
- 样板配置
- 调试和回归清单

**Minimum Viable Remediation Checklist**

| Area | MVP Change | Recommended File Surface | Acceptance Signal |
| --- | --- | --- | --- |
| 数据模型 | 扩展 `CameraConfig` 场景字段；为 `CameraIndicator` 增加语义字段；为 `CameraMeter` 增加标定字段；新增 `CameraSwitch` 和 `camera.switches` | `backend/models/camera.py` | 相机详情接口可完整 round-trip 新字段 |
| 持久化 | 继续使用相机表 JSON 列；新增 `switches` JSON 列；兼容旧库自动补列 | `backend/services/database.py` | 旧库升级后不丢现有相机配置 |
| 前端配置 | 相机详情页新增场景模板表单和 `switch` ROI 页签；保存时不再只发几何框 | `frontend/src/views/CameraDetail.vue`, `frontend/src/utils/api.js` | 新建 ROI 后可保存、刷新、回显、试跑 |
| 后端识别 | 新增 `switch_detector.py`；`video_processor` 统一处理 `indicators/meters/switches` | `backend/core/switch_detector.py`, `backend/core/video_processor.py` | 试跑结果能返回 `roi_type = switch` 的标准结果 |
| 服务编排 | 相机启动分析、ROI 预览、复制配置时传播 `switches` 和场景字段 | `backend/services/camera_service.py`, `main.py` | 实时分析和草稿试跑使用同一套配置 |
| 报警字段 | 扩展 `alarm.data["roi"]`，增加 `state/state_label/normal_state/display_value/unit/scene_name/cabinet_name/quality_status` | `backend/services/camera_service.py`, `backend/models/alarm.py` | 报警详情能直接表达现场语义 |
| 验收口径 | 任务拆分指标：火烟水、指示灯、仪表、开关分别验收 | `docs/visual-recognition-acceptance-checklist.md`, `docs/site-acceptance-report-format.md` | 不再使用单一“总识别率” |

**Proposed MVP Data Model**

### CameraConfig

最小新增字段建议：

- `scene_name`: 当前镜头场景名
- `cabinet_name`: 柜体或设备名称
- `primary_task`: 主识别任务，例如 `fire-water`, `cabinet-status`
- `scene_notes`: 现场说明

### CameraIndicator

最小新增字段建议：

- `on_meaning`
- `off_meaning`
- `blink_meaning`
- `normal_state`
- `alarm_severity`

### CameraMeter

最小新增字段建议：

- `unit`
- `center_x`
- `center_y`
- `angle_min`
- `angle_max`
- `normal_min`
- `normal_max`
- `warning_min`
- `warning_max`
- `display_precision`

### CameraSwitch

建议新增数据结构：

- `id`, `name`, `x`, `y`, `width`, `height`, `enabled`
- `switch_type`: `selector`, `breaker`, `toggle`
- `detect_mode`: `angle`, `endpoint`, `template`
- `center_x`, `center_y`
- `angle_min`, `angle_max`
- `states`: 每个状态的代码、显示名称、锚点信息、文字提示
- `normal_state`
- `alarm_severity`
- `label_hint`: 现场文字，例如 `自动/手动`

**Frontend Config Changes**

相机详情页 MVP 需要补齐四组配置：

1. 场景信息
   - 场景名称
   - 柜体名称
   - 主任务
   - 备注
2. 指示灯 ROI
   - 颜色阈值
   - 亮度阈值
   - 亮灭语义
   - 正常状态
3. 仪表 ROI
   - 单位
   - 中心点
   - 角度范围
   - 正常/预警范围
4. 开关 ROI
   - 开关类型
   - 检测方式
   - 中心点或端点
   - 状态锚点
   - 正常状态

**Backend Recognition Changes**

MVP 后端新增和调整点如下：

- 新增 `backend/core/switch_detector.py`
  - 输入 ROI 图像和开关配置
  - 输出 `state`, `state_label`, `confidence`, `geometry`
- 在 `video_processor` 中新增开关 ROI 处理支路
  - 统一生成 `roi_results`
  - 统一复用质量诊断、确认帧、实时回调
- 在 `camera_service` 中统一打包 ROI 报警
  - 让前端和告警都读同一套语义数据

**Alarm Field Changes**

MVP 不建议新增数据库列，继续复用 `alarms.data` JSON。推荐扩展 `alarm.data["roi"]`：

```json
{
  "camera_id": "cam-a01",
  "scene_name": "A01进线柜",
  "cabinet_name": "1号低压进线柜",
  "roi_id": "switch-1",
  "roi_name": "转换开关",
  "roi_type": "switch",
  "state": "manual",
  "state_label": "手动",
  "normal_state": "auto",
  "display_value": "手动",
  "unit": "",
  "severity": "warning",
  "quality_status": "normal"
}
```

报警描述目标：

- 不再停留在 `indicator abnormal`
- 尽量直接写成“1号低压进线柜 转换开关 = 手动，偏离正常状态 自动”

**What We Are Explicitly Not Doing in MVP**

- 不在本轮把开关识别改造成跨柜型通用目标检测模型
- 不把固定机位开关状态识别改造成全帧 OCR 方案
- 不把标注导出链路扩展为开关训练集生产工具
- 不在数据库里新建大量归一化 ROI 表，优先沿用现有 JSON 持久化路径

**Acceptance Targets**

- 火灾/烟雾/积水：按 `precision / recall / 误报率 / 报警延迟` 验收
- 指示灯：按 `状态准确率 / 连续稳定性` 验收
- 仪表：按 `平均绝对误差 / 满量程误差` 验收
- 开关：按 `档位分类准确率 / 状态混淆矩阵` 验收

**Recommended Next Step**

先按本设计落地 MVP：场景模板、完整配置、开关识别、语义化报警。等第一版在统一柜型上跑稳以后，再决定是否值得继续扩展到更多柜型和更多开关类型。
