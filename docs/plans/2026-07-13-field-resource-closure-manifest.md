# Field Resource Closure Manifest

## 本轮新增

新增 `scripts/field_resource_closure_manifest.py`，用于汇总第 1-5 阶段中仍依赖现场外部资源的闭合状态。

该脚本只读取本地配置、环境变量和最新证据报告，不主动连接 PostgreSQL、网关或外部 ROI 服务，因此适合在交付包、现场执行前和发布复核时反复运行。

## 覆盖资源

- PostgreSQL runtime CRUD smoke evidence；
- 网关协议插件校验证据；
- 外部 ROI 服务批量对比证据；
- 现场增强验收 drill 证据。

## 输出

默认输出目录：

`logs/field-resource-closure/`

输出文件：

- `field-resource-closure-manifest.json`
- `field-resource-closure-manifest.md`

每个资源项包含：

- `status`：`pass`、`warn`、`fail`、`external_required`；
- `evidence_path`：当前已发现的证据文件；
- `detail`：缺口或失败原因；
- `next_command`：下一步现场应执行的命令。
- `alternative_command`：可选替代命令；例如 PostgreSQL 没有现成测试库但 Docker 可用时，可执行 `run_postgresql_smoke_docker.py`。

## 推荐执行

```powershell
python .\scripts\field_resource_closure_manifest.py `
  --config .\config\system.json `
  --output-dir .\logs\field-resource-closure
```

## 发布包集成

脚本已加入离线发布包复制清单，预装运行时交付包和普通离线交付包都会包含：

`scripts/field_resource_closure_manifest.py`

`scripts/verify_production_release.py` 已自动发现最新的 `field-resource-closure-manifest.json`，并写入：

- readiness `checks` 和 `summary`；
- Markdown 发布检查报告；
- `production-release-evidence-pack-*.zip`；
- `phase_delivery` 阶段交付矩阵。

如果闭合清单包含 `fail`，正式发布会被阻断；如果仍有 `external_required`，正式发布检查会保留 warning，提示必须到现场资源齐备后复测归档。

## 验证记录

- `python -m pytest tests/test_field_resource_closure_manifest.py tests/test_release_bundle.py tests/test_production_release_readiness.py tests/test_field_enhanced_acceptance.py -q`
- 结果：`28 passed`
