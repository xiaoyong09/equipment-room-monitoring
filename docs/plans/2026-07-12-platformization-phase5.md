# 第 5 阶段平台化推进记录

## 已落地能力

- 协议目录：`/api/gateway-protocols` 已返回 `http-json`、`modbus-tcp`、`mqtt`、`snmp`、`bacnet`。其中 `http-json` 和 `modbus-tcp` 为当前可用协议，`mqtt`、`snmp`、`bacnet` 为平台化选型占位，包含配置模板和轮询能力标识。
- 资产层级：`/api/system/assets` 已从现有摄像头、传感器、网关数据派生 `site -> floor -> room -> device` 视图，支持后续接入真实站点、机房、设备主数据。
- 资产主数据：已新增 `asset_sites`、`asset_rooms`、`asset_records` 表，提供 `/api/system/asset-sites`、`/api/system/asset-rooms`、`/api/system/asset-records` CRUD；`/api/system/assets` 已升级为主数据优先、无主数据时回退派生视图。
- 运维安全：已具备 RBAC、操作审计、结构化日志开关、健康检查、生产发布 readiness、磁盘/备份/模型/ffmpeg/摄像头运行状态检查。
- 模型灰度/回滚：现有视觉模型注册表支持 `pilot`、`production` 阶段，前端设置页可切换试点/正式模型，后端提供激活和回滚接口，并记录审计。
- PostgreSQL 适配第一步：`SystemConfig` 已增加 `database_backend`、`database_url`，设置页可配置；`DatabaseConnectionFactory` 已支持 SQLite 连接与 PostgreSQL 配置门禁；readiness 已暴露 `database_backend`、`database_url_configured`、`database_backend_supported`。
- SQL 方言层：已新增 `backend/services/sql_dialect.py`，覆盖首批迁移表 `cameras`、`sensors`、`gateways` 的 SQLite/PostgreSQL upsert SQL、占位符和分页语法；`/api/system/database/migration-plan` 可查询 PostgreSQL 首批迁移 SQL 计划。

## PostgreSQL 适配方案

当前数据库服务仍以 SQLite 为主，直接切换 PostgreSQL 需要先完成仓储接口收口，避免在业务服务中散落 SQL 方言。

推荐迁移顺序：

1. 已完成：增加数据库配置字段：`database_backend`、`database_url`，默认继续使用 SQLite。
2. 已完成：抽象连接工厂入口，保留 `DatabaseService` 的业务方法签名，SQLite 默认路径不变。
3. 已完成第一批：提取 SQL 方言差异，已覆盖 `cameras`、`sensors`、`gateways` 的 upsert、占位符、分页语法。
4. 下一步：建立双库兼容测试，继续扩展 alarms、work_orders、notification_events、audit_events。
5. 下一步：提供迁移脚本，SQLite 导出 JSONL，再导入 PostgreSQL；迁移完成后运行 readiness 和现场验收脚本。
6. 下一步：生产切换策略，先单站点影子写入或离线迁移验证，再正式切换；保留 SQLite 备份和回滚脚本。

不建议当前立即把 SQLite SQL 全量改为 PostgreSQL SQL。先做接口和测试分层，风险更可控。

## 协议选型建议

- 短期交付：继续以 `http-json` 和 `modbus-tcp` 为主，覆盖被动上报和主动轮询两类现场。
- MQTT：适合多机房、多网关、弱连接环境，优先支持 broker ingest，不急于做主动轮询。
- SNMP：适合 UPS、交换机、PDU、电源设备，适合作为第二批主动轮询协议。
- BACnet：适合空调、楼控、暖通系统，依赖现场厂商点表，应在 SNMP 之后实施。

## 下一步研发建议

1. PostgreSQL 适配第三步：增加 PostgreSQL schema adapter，继续扩展 alarms、work_orders、notification_events、audit_events。
2. 协议插件第一步：把 preview-only 协议适配器拆成独立插件注册文件，支持按部署包选择启用。
3. 模型发布第一步：增加模型发布记录表，记录激活人、阶段、质量门禁摘要、回滚来源。
4. 资产主数据第二步：增加前端资产台账管理页，支持站点、机房、资产记录维护和设备绑定预览。
## 2026-07-13 增量完成记录

- 已完成：前端 `资产台账` 页面和主导航接入，支持站点 / 机房 / 资产 CRUD、资产层级预览和 `/api/system/assets` 汇总展示。
- 已完成：`visual_model_release_records` 发布流水表和 `/api/system/visual-models/releases` 查询接口，激活 / 回滚后自动留痕。
- 已完成：PostgreSQL 迁移计划扩展到告警、工单、通知、审计、资产和模型发布记录等核心表。
- 已完成：协议插件目录支持 JSON manifest 注册，可按部署包注入新协议描述符。
- 已完成：系统设置页新增 PostgreSQL 迁移计划预览入口，可直接查看首批迁移表和 upsert SQL。
- 待继续：把 PostgreSQL schema adapter 和协议插件机制进一步推进到可安装包与可热插拔部署。
