# 运维巡检异步任务增强记录

日期：2026-07-13

## 已完成

- 新增运维总览刷新任务接口：
  - `POST /api/system/ops-health/summary/refresh-jobs`
  - `GET /api/system/ops-health/summary/refresh-jobs`
  - `GET /api/system/ops-health/summary/refresh-jobs/{job_id}`
- 保留同步轻量刷新接口：
  - `POST /api/system/ops-health/summary/refresh`
  - 同步接口仍只允许 `summary`、`light`，避免 HTTP 请求内执行完整发布回归。
- 异步任务支持：
  - `summary`
  - `light`
  - `full-regression`
- `full-regression` 会后台执行 `scripts/run_release_regression.py`，完成后刷新运维总览证据。
- 任务状态包含：
  - `queued`
  - `running`
  - `succeeded`
  - `failed`
- 任务记录已持久化到运行数据库：
  - 新增表 `ops_health_refresh_jobs`
  - 服务启动时会把遗留的 `queued/running` 任务标记为失败，避免重启后任务状态长期悬挂
  - `full-regression` 同一时间只允许一个任务处于 `queued/running`
- 新增通用后台任务运行器：
  - `backend/services/background_jobs.py`
  - 抽象任务创建、互斥、执行、成功/失败状态转换、持久化回调、内存裁剪
  - 运维巡检 API 已切换为使用该 runner
  - 新增 `tests/test_background_job_runner.py`
- 新增任务取消能力：
  - `POST /api/system/ops-health/summary/refresh-jobs/{job_id}/cancel`
  - `queued` 任务可直接转为 `cancelled`
  - `running` 任务转为 `cancelling`，底层同步工作完成后落为 `cancelled`
  - 前端系统健康页可对 `queued/running` 巡检任务发起取消
  - 取消请求写入操作审计
- 运维页面新增：
  - “完整回归巡检”按钮
  - 任务状态展示
  - 最近任务历史展示
  - 后台轮询
  - 失败错误展示
  - 运维阻断组件明细展开
- RBAC 规则验证：
  - operator 可读取运维总览
  - operator 不能触发同步/异步刷新
  - admin 可触发刷新任务

## 验证结果

- 后端目标测试：`30 passed`
- 前端单元测试：`244 passed`
- 前端 lint：通过
- 前端 build：通过
- 完整发布回归：`ready=true`，`pass=5`，`fail=0`，Python 回归 `103 passed`
- 最新运维总览：`ready=true`，`pass=6`，`fail=0`，`missing=0`，`warn=0`
- PostgreSQL runtime smoke：`ok=true`，覆盖 `9` 张运行时表，包含 `ops_health_refresh_jobs`
- SQLite 到 PostgreSQL 迁移 manifest：包含 `ops_health_refresh_jobs`，缺失表为空

最新证据：

- `logs/release-regression/release-regression-latest.json`
- `logs/ops-health-summary/ops-health-summary-latest.json`
- `logs/production-release-readiness/production-release-readiness-20260713-081702Z.json`
- `logs/postgresql-runtime-smoke/postgresql-runtime-smoke-report.json`
- `data/migration-postgresql/manifest.json`

## 当前限制

- 刷新任务历史已持久化，状态机已抽象为通用 runner，但后台执行仍是单进程内 `asyncio` 任务；多进程部署时需要外置队列或数据库租约。
- 同一时间限制了一个 `full-regression`，但暂未实现真正的任务排队。
- 任务只保存 stdout/stderr 尾部信息，适合页面状态展示，不替代完整日志归档。
- 取消接口已实现状态层能力；当前避免强杀子进程，后续需要可控进程句柄才能做到真正中断运行中的外部命令。

## 下一步建议

1. 增加任务日志归档下载，保留完整 stdout/stderr 和证据路径。
2. 为外部命令任务增加可控进程句柄，实现运行中任务的真实中断。
3. 将诊断包、外部 ROI 回放、PostgreSQL drill 逐步迁移到通用后台任务 runner。
4. 增加数据库租约或外部队列，支持多进程部署下的任务互斥。
5. 增加夜间自动巡检调度，把完整回归从人工点击升级为定时质量门禁。
