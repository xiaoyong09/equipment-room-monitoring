# Phase 1-5 Delivery Status Evidence

## 本轮新增

- `scripts/verify_production_release.py` 新增阶段 1-5 交付状态矩阵 `phase_delivery`。
- 正式发布 readiness JSON 现在包含：
  - `phase_delivery.summary`
  - `phase_delivery.phases`
  - 每个阶段的 `pass` / `warn` / `fail` / `external_required` 状态。
- 正式发布 Markdown 报告新增 `Phase Delivery` 小节，现场人员无需打开 JSON 也能看到阶段状态。
- 正式发布证据包新增：
  - `phase-delivery-status.json`
  - `phase-delivery-status.md`
  - `gateway-protocol-validation.json`

## 阶段映射

| 阶段 | 自动核验证据 |
| --- | --- |
| 第 1 阶段：能力盘点和基线冻结 | preflight、模型评估文件、ROI 回放报告、现场样本覆盖报告 |
| 第 2 阶段：ROI 与识别稳定性专项 | ROI 回放报告、现场样本覆盖报告、外部 ROI 批量对比报告、本地/外部质量门 |
| 第 3 阶段：告警闭环和实施提效 | 告警闭环统计、误报复盘统计、处置证据统计 |
| 第 4 阶段：运维安全增强 | 认证/RBAC、日志目录、备份目录、备份 manifest、ffmpeg 运行依赖 |
| 第 5 阶段：规模化与平台化 | 数据库后端门禁、PostgreSQL smoke、迁移 manifest、协议插件校验、模型回滚候选 |

## 当前边界

- `external_required` 不代表代码未完成，表示需要现场外部资源才能最终验收。
- 典型 external-required 项：
  - 真实 PostgreSQL URL 和可写测试库；
  - 真实 MQTT/SNMP/BACnet 网关、点表、网络和凭证；
  - 真实外部 ROI 服务环境和现场样本批次。
- 新安装或空数据库环境下，告警误报复盘数和处置证据数可能为 `warn`，需要现场运行数据补齐。

## 验证记录

- `python -m pytest tests/test_production_release_readiness.py tests/test_delivery_scripts.py tests/test_release_bundle.py -q`
- 结果：`45 passed`

## 下一步建议

1. 用真实 PostgreSQL 环境执行 `scripts/smoke_postgresql_runtime.py --output-dir logs/postgresql-runtime-smoke`。
2. 用现场协议插件目录设置 `MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR`，执行发布 readiness 并归档证据包。
3. 运行外部 ROI 批量对比报告，确认本地/外部 quality gate 通过。
4. 在一个真实站点运行 7-14 天，补齐告警误报复盘和处置证据统计。
