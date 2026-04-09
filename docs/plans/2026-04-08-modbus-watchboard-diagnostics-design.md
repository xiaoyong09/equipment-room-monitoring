# Modbus Watchboard Diagnostics Design

**Goal**

深化现场运维相关能力，围绕四条主线完善系统：
- 把 `Modbus-TCP` 从基础轮询骨架扩展成支持多数据类型解析、寄存器组合、响应校验和健康统计的更完整客户端。
- 给网关详情补上更完整的轮询事件分页、过滤和结果展示，方便现场排障。
- 给值守大屏增加设备分组轮播与“保存当前规则”为全局系统规则的能力。
- 给诊断历史补充按脱敏级别、时间范围筛选，提升售后检索效率。

**Default Design**

本轮采用“渐进增强、复用现有结构”的实现方式：
- 后端继续复用现有 `gateway_adapter_registry`、`GatewayService`、`SystemConfig` 和 SQLite 表结构，在其上增加能力，而不是引入新的独立子系统。
- 前端继续复用 [Sensors.vue](/C:/Users/Administrator/Desktop/设备机房监控系统/frontend/src/views/Sensors.vue)、[Watchboard.vue](/C:/Users/Administrator/Desktop/设备机房监控系统/frontend/src/views/Watchboard.vue) 和 [Settings.vue](/C:/Users/Administrator/Desktop/设备机房监控系统/frontend/src/views/Settings.vue)，避免新建过多页面造成回归范围扩大。
- 大屏规则明确保存为“全局系统规则”，落到 [config.py](/C:/Users/Administrator/Desktop/设备机房监控系统/backend/models/config.py) 与 `/api/config` 链路中，所有用户共享。

**Recommended Scope**

1. `Modbus-TCP` 深化
   - 在 `register_map` 中新增 `data_type`、`quantity`、`word_order`、`byte_order`、`precision` 等字段。
   - 支持 `uint16`、`int16`、`uint32`、`int32`、`float32` 等常见类型。
   - 支持由多个寄存器组合成一个值，并保持批量读取时的连续地址规划。
   - 补强 MBAP 长度、事务号、功能码、异常码、字节数和 payload 完整性校验。
   - 记录连接健康统计与轮询耗时摘要。

2. 网关轮询事件查询增强
   - 现有 `/api/gateways/{id}/poll-events` 扩展为分页与过滤查询。
   - 支持 `page`、`page_size`、`event_type`、`status`、`time_from`、`time_to`。
   - 详情弹层增加统计卡片、过滤栏、分页器和最近错误摘要。

3. 值守大屏全局规则增强
   - 新增“分组模式”“过滤模式”“默认机房”等全局规则字段。
   - 页面内仍保留快捷切换，但支持“保存当前规则”一键写回系统配置。
   - 轮播逻辑从“单列表分页”升级为“按组轮播 + 组内分页 + 优先模式排序”。

4. 诊断历史筛选
   - 诊断历史查询增加 `redaction`、`date_from`、`date_to`、`page`、`page_size`。
   - 设置页补充筛选区和结果分页。
   - 保持历史下载、删除和清理结果展示不变。

**Trade-offs**

- 本轮不引入第三方 Modbus 客户端库，继续使用 socket + struct 的轻量实现，减少部署依赖变化，但需要我们自己维护更多响应校验逻辑。
- 网关详情继续使用弹层而不是新路由页，开发更快，现场操作链更短，但复杂度会集中在同一页面组件中。
- 大屏规则保存为全局配置而不是按用户配置，满足现场统一值守的需求，但个性化偏好不会被保留。
- 诊断筛选走服务端参数过滤，前端逻辑更轻，但需要后端额外维护筛选和分页语义。

**Data Flow**

- `ModbusTcpGatewayAdapter.poll()` 负责批量读取寄存器、解析多种数据类型、产出标准化 `registers` 和解析摘要。
- `GatewayService.poll_gateway()` 继续负责 ingest、写入轮询事件、更新网关统计字段。
- `/api/gateways/{id}/poll-events` 直接查询 SQLite 中的 `gateway_poll_events`，加上过滤和分页返回。
- `/api/config` 承载新的大屏全局规则字段；[Watchboard.vue](/C:/Users/Administrator/Desktop/设备机房监控系统/frontend/src/views/Watchboard.vue) 页面初始化加载并允许快捷保存。
- `/api/system/diagnostics/history` 扩展参数后，设置页按筛选条件获取分页结果。

**Error Handling**

- Modbus 连接超时、协议异常、响应不完整、字节数不匹配等错误统一结构化为健康统计和轮询事件 payload，而不是仅写字符串 message。
- 网关事件查询参数非法时返回 `400`，避免前端 silently fail。
- 大屏保存全局规则失败时保留当前页面临时规则，不直接回退 UI，避免值守现场误以为切换失效。
- 诊断筛选日期范围非法时后端返回清晰错误信息，前端提示用户修正条件。

**Testing Strategy**

- 后端用 pytest 覆盖：
  - 多数据类型解码。
  - 寄存器组合与字顺序。
  - 响应校验失败分支。
  - 网关轮询事件分页与过滤。
  - 诊断历史筛选。
  - 大屏全局规则通过 `/api/config` 的持久化。
- 前端验证：
  - `npm run lint`
  - `npm run build`
  - 必要时用 Playwright 做大屏规则保存和筛选流转验证。
