# Watchboard Status Poster Design

**Goal**

在值守大屏无法拿到实时快照时，用“状态海报”替代空白占位，让平台在非分析态、服务重启后、或分析链路暂时不可用时依然稳定可看。

**Context**

当前快照链路已经从“404 报错”收敛为稳定 payload：
- 有图时返回 `available=true` 和 `image`
- 无图时返回 `available=false`、`reason`、`status`

这解决了接口错误噪声，但值守大屏在无图场景下仍然只是简单显示“暂无可用快照”，信息密度不足，不能支撑持续值守。

**Approaches Considered**

1. 状态海报
   - 直接复用 `/api/operations/overview` 中已有的摄像头运行信息
   - 非分析态或无快照时展示摄像头状态、房间、风险、最后帧时间等
   - 实现最稳，对后端运行态零侵入
2. 最近一次成功快照回退
   - 需要引入快照缓存、过期时间和磁盘/内存策略
   - 视觉体验更像“有画面”，但实现和维护明显更重
3. 空态时主动补拉一帧
   - 需要在大屏浏览态触发采集行为
   - 最接近实时，但会把展示层和采集层耦合起来，增加运行负担

**Recommendation**

采用方案 1“状态海报”。

原因：
- 复用已有运行态数据，风险最低
- 不新增缓存、磁盘写入和后台任务
- 先把“持续值守可看”补稳，再决定是否需要更强的图像回退策略

**Architecture**

- 后端继续保留现有快照接口语义，不新增接口。
- 值守大屏卡片内部抽象为两种渲染态：
  - 实时快照态：显示图片
  - 状态海报态：显示结构化运行信息
- 摄像头详情页这一轮只增强文案说明，不做完整海报，以控制范围。

**Data Flow**

1. `operationsStore.fetchOverview()` 拉取摄像头概览数据。
2. `Watchboard.vue` 基于摄像头 `status` 决定是否发起快照请求：
   - `analyzing`：尝试拉取快照
   - 其他状态：直接进入状态海报
3. 若快照请求返回 `available=false`，也进入状态海报。
4. 海报展示字段来自 `overview.cameras`：
   - `name`
   - `room`
   - `location`
   - `status`
   - `is_offline_risk`
   - `last_frame_at`
   - `last_analyze_at`
   - `frame_read_failures`

**UI Behavior**

- 保持当前卡片尺寸和轮播节奏不变，避免布局抖动。
- 非分析态默认展示状态海报，不再请求快照。
- 分析态但无图时，展示“分析链路已启动但当前无快照”的海报文案。
- 一旦后续刷新拿到图片，自动从海报切回实时快照。

**Poster Content**

- 标题：摄像头名称
- 副信息：房间 / 位置
- 主状态：
  - `analyzing` -> 分析中
  - `online` -> 在线待命
  - `offline` -> 离线
  - `error` -> 异常
- 原因说明：
  - `camera_not_analyzing` -> 当前未处于分析中，暂无实时快照
  - `snapshot_unavailable` -> 分析链路已启动，但当前未取得快照
- 底部信息：
  - 最后帧时间
  - 最后分析时间
  - 读取失败次数（仅在大于 0 时显示）

**Visual Direction**

- 继续沿用值守大屏现有深色风格。
- 状态颜色分层：
  - 正常待命：蓝灰
  - 分析中但无图：琥珀
  - 离线 / 异常：红色
- `is_offline_risk=true` 时追加风险标签，避免和普通无快照空态混淆。

**Error Handling**

- 快照接口 404 仅表示“摄像头不存在”。
- 摄像头存在但无图时，不在大屏打印错误日志。
- 海报态必须完整兜底，即便个别时间字段为空，也要有默认展示文案。

**Testing Strategy**

- 后端：
  - 保留已有快照 API 回归测试
- 前端：
  - 新增值守大屏状态海报计算与渲染测试
  - 覆盖非分析态直接走海报
  - 覆盖分析态但 `available=false` 走海报
  - 覆盖有图时仍显示实时快照
- 验证：
  - `pytest -q`
  - `npm run lint`
  - `npm run build`

**Non-Goals**

- 不新增快照缓存
- 不新增后台抓帧任务
- 不把摄像头详情页改造成完整状态海报页
