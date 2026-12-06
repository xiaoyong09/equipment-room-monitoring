# Release Regression Nightly Gate

## 目标

第 1-5 阶段闭合后，后续研发以 `scripts/run_release_regression.py` 作为统一回归入口，避免 PostgreSQL、外部 ROI、协议插件、现场闭合清单和 production readiness 分散执行。

## 默认命令

```powershell
python .\scripts\run_release_regression.py
```

默认执行：

- 后端关键回归测试集；
- 前端 `npm run lint`；
- 前端 `npm run build`；
- `scripts/field_resource_closure_manifest.py`；
- `scripts/verify_production_release.py --evidence-pack-dir logs\production-release-evidence`。

通过条件：

- regression report `ready=true`；
- production readiness `ready=true`；
- `issues=[]`、`warnings=[]`；
- phase delivery `pass=5`、`external_required=0`；
- PostgreSQL runtime smoke `ok=true`；
- field resource closure `ready=true`；
- field enhanced acceptance `ready=true`。

## 输出

- `logs/release-regression/release-regression-<timestamp>.json`
- `logs/release-regression/release-regression-<timestamp>.md`
- `logs/release-regression/release-regression-latest.json`
- `logs/release-regression/release-regression-latest.md`

## 最新执行

- `logs/release-regression/release-regression-20260713-044610Z.json`
- `logs/release-regression/release-regression-20260713-044610Z.md`
- 结果：`ready=true`，pass `5`，fail `0`，skipped `0`
- 同步刷新：`logs/production-release-readiness/production-release-readiness-20260713-044610Z.json`

## 快速复验

如果只需要确认已归档证据仍满足发布门禁，可跳过耗时命令：

```powershell
python .\scripts\run_release_regression.py `
  --skip-pytest `
  --skip-frontend-lint `
  --skip-frontend-build
```

该模式仍会刷新现场资源闭合清单和 production readiness。

## 研发建议

- 每日 nightly 使用默认命令，失败即阻断合并。
- 发布前使用默认命令并归档 `release-regression-latest.json` 与 production release evidence pack。
- 现场快速复测可使用快速复验命令，但不能替代发布前完整回归。
