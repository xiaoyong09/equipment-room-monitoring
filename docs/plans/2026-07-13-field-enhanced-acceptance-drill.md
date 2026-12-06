# Field Enhanced Acceptance Drill

## 本轮新增

新增 `scripts/field_enhanced_acceptance.py`，用于统一执行需要现场外部资源的增强验收项，并把结果接入生产发布 readiness 与证据包。

脚本聚合以下检查：

- PostgreSQL runtime CRUD smoke；
- 网关协议插件包校验；
- 外部 ROI 服务批量对比；
- 正式发布 readiness 和生产发布证据包生成。

## 输出

默认输出目录：

`logs/field-enhanced-acceptance/`

输出文件：

- `field-enhanced-acceptance-report.json`
- `field-enhanced-acceptance-report.md`

每个步骤会输出以下状态之一：

- `pass`：已通过；
- `fail`：执行失败或结果不达标；
- `external_required`：缺少现场外部资源，当前环境不能最终验收。

## 生产发布集成

`scripts/verify_production_release.py` 已自动发现最新的 `field-enhanced-acceptance-report.json`，并写入：

- readiness `checks` 和 `summary`；
- Markdown 发布检查报告；
- `production-release-evidence-pack-*.zip`；
- `phase_delivery` 阶段交付矩阵。

缺少现场增强验收报告时，生产发布检查给出 warning；如果报告存在且包含 `fail` 步骤，则作为正式发布阻断问题。

## 推荐执行

```powershell
python .\scripts\field_enhanced_acceptance.py `
  --postgresql-url $env:MONITOR_POSTGRESQL_DATABASE_URL `
  --gateway-plugin-dir $env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR `
  --external-roi-service-url $env:ROI_RECOGNITION_SERVICE_URL
```

如果当前只做本地打包演练，可不传外部参数。脚本会将 PostgreSQL、协议插件和外部 ROI 标记为 `external_required`，同时仍生成正式发布证据包。

## 阶段价值

| 阶段 | 对应能力 |
| --- | --- |
| 第 1 阶段 | 现场验收脚本和发布检查清单进入统一证据链 |
| 第 2 阶段 | 外部 ROI 服务批量对比和本地/外部结果对照 |
| 第 3 阶段 | 正式发布 readiness 中的告警闭环统计证据 |
| 第 4 阶段 | 发布证据包中的日志、备份、ffmpeg、审计相关门禁 |
| 第 5 阶段 | PostgreSQL、协议插件、模型回滚和平台化证据归档 |

## 验证记录

- `python -m pytest tests/test_field_enhanced_acceptance.py tests/test_production_release_readiness.py tests/test_release_bundle.py tests/test_delivery_scripts.py -q`
- 结果：`47 passed`

## 后续建议

1. 在真实 PostgreSQL 测试库上运行 drill，归档 `postgresql-runtime-smoke-report.json`。
2. 用现场 MQTT/SNMP/BACnet 插件目录运行 drill，归档协议插件校验结果。
3. 将外部 ROI 服务部署到现场网络后运行批量对比，确认 local compare quality gate。
4. 将 drill 输出作为正式交付附件，和生产发布证据包一起归档。
