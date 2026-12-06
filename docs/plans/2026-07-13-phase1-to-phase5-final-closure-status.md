# Phase 1-5 Final Closure Status

## 当前结论

截至本轮推进，Phase 1-5 已形成可复测交付证据，production readiness 为 `ready=true`，`issues=[]`，phase delivery 为 `pass=5`、`external_required=0`。

| 阶段 | 状态 | 说明 |
| --- | --- | --- |
| Phase 1 baseline | `pass` | 功能矩阵、模型评估基线、ROI 回放、现场样本清单、告警流程清单和交付检查清单已归档 |
| Phase 2 ROI stability | `pass` | 外部 ROI 服务 20 个现场样本回放通过，本地/外部 local compare quality gate 达到 1.0/1.0 |
| Phase 3 alarm closure | `pass` | SLA/升级、通知重试、处置证据、误报标记、复盘统计和交付演练证据已归档 |
| Phase 4 ops/security | `pass` | RBAC、审计、结构化日志、运行指标、备份、ffmpeg、磁盘和摄像头流质量预检已归档 |
| Phase 5 platformization | `pass` | SQLite/PostgreSQL 迁移清单、协议插件校验、模型回滚、真实 PostgreSQL runtime CRUD smoke 均已归档 |

## 本轮新增闭合能力

- `scripts/run_postgresql_smoke_docker.py` 支持 `--image-tar <postgres-image.tar>`，可在离线现场先 `docker load -i` 再启动临时 PostgreSQL 容器。
- Docker 容器启动后会等待 TCP 端口可达，并重试产品真实 CRUD smoke，避免数据库尚未初始化时误判。
- Docker 子命令超时会写入结构化 `skipped=true` 报告，不再以 traceback 中断证据生成。
- 清理容器超时只记录在 cleanup 证据中，不覆盖主检查结果。
- 现场闭合清单已补充两条 PostgreSQL 替代路径：本地镜像 `--image postgres:18` 和离线镜像包 `--image-tar <postgres-image.tar>`。
- 新增 `scripts/run_postgresql_smoke_local.py`，可使用本地 PostgreSQL 18 binaries 创建临时集群并完成真实 CRUD smoke，规避 Docker Desktop 不稳定问题。
- `scripts/field_enhanced_acceptance.py` 支持复用已归档且通过的 PostgreSQL runtime smoke 与外部 ROI replay 证据，用于最终现场闭合汇总。

## Phase 5 闭合条件

`logs/postgresql-runtime-smoke/postgresql-runtime-smoke-report.json` 已满足 `"ok": true`，并覆盖 `asset_sites`、`asset_rooms`、`asset_records`、`visual_model_release_records`、`alarms`、`work_orders`、`notification_events`、`audit_events`。

本轮闭合采用本地 PostgreSQL 18 binaries 创建临时集群完成真实 runtime CRUD smoke；Docker Desktop 仍可作为现场替代路径，但不再是当前闭合的唯一依赖。

## 最新证据

- `logs/production-release-readiness/production-release-readiness-20260713-035918Z.json`
- `logs/production-release-readiness/production-release-readiness-20260713-035918Z.md`
- `logs/production-release-evidence/production-release-evidence-pack-20260713-035918Z.zip`
- `logs/field-resource-closure/field-resource-closure-manifest.json`
- `logs/postgresql-runtime-smoke/postgresql-runtime-smoke-report.json`

最新状态：production readiness `ready=true`、`issues=[]`、`warnings=[]`，phase delivery 为 `pass=5`、`external_required=0`；现场资源闭合清单为 `pass=4`、`external_required=0`。

## 后续回归入口

第 1-5 阶段闭合后，统一使用：

```powershell
python .\scripts\run_release_regression.py
```

该脚本会执行后端关键回归、前端 lint/build、现场资源闭合清单和 production readiness，并输出 `logs/release-regression/release-regression-latest.json`。

## 现场闭合命令

优先使用真实 PostgreSQL 数据库：

```powershell
$env:MONITOR_POSTGRESQL_DATABASE_URL = "postgresql://<user>:<password>@<host>:5432/<db>"
python .\scripts\smoke_postgresql_runtime.py `
  --database-url $env:MONITOR_POSTGRESQL_DATABASE_URL `
  --output-dir .\logs\postgresql-runtime-smoke
```

如果现场只能使用 Docker 且已有本地镜像：

```powershell
python .\scripts\run_postgresql_smoke_docker.py --image postgres:18 --output-dir .\logs\postgresql-runtime-smoke
```

如果现场离线交付镜像包：

```powershell
python .\scripts\run_postgresql_smoke_docker.py --image-tar .\postgres-18.tar --output-dir .\logs\postgresql-runtime-smoke
```

通过后重新执行：

```powershell
python .\scripts\field_resource_closure_manifest.py
python .\scripts\verify_production_release.py --evidence-pack-dir .\logs\production-release-evidence
```
