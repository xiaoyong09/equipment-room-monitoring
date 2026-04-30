# 试点交付候选版本说明

## 版本定位

本版本面向首台固定机位柜体摄像机试点，目标是形成一条可配置、可验证、可回滚、可归档的现场交付链路。重点不是继续横向堆叠识别类型，而是把已有的火灾、烟雾、积水、入侵、指示灯、仪表、开关和水浸验收流程整理成可重复执行的工程化版本。

## 主要变化

### 1. 现场试点模板与导入闭环

- 新增 A01 试点模板：场景配置、指示灯、仪表、蓝色指针仪表示例、开关。
- 新增模板导入、恢复、往返演练和浏览器冒烟脚本。
- `apply_camera_scene_template.py` 支持 `--validate-only`，可在不访问后端 API 的情况下检查本地模板完整性。
- `run_pilot_scene_delivery.py` 将模板校验、dry-run、正式下发、浏览器冒烟和 ROI 预览状态检查串成总流程，并把结果统一归档。
- 模板导入输出增加 `template_version`、`template_hash` 和模板校验摘要，现场可确认导入版本。
- 浏览器冒烟脚本支持 `--output-report`，可生成 JSON 与 Markdown 复核报告。
- 新增 `samples/field-roi/` 脱敏 ROI 样本规范和 `replay_roi_samples.py`，覆盖指示灯 on/off/blink、仪表低/中/高、开关 auto/manual、积水 dry/wet。
- ROI 样本回放报告包含仪表绝对误差、满量程误差百分比和失败原因，适合现场 smoke 级复核。
- 模板导入与相机详情页保存前增加 ROI 配置校验：HSV 数组范围、ROI 宽高、开关 states 数量、code 去重和 angle 范围，错误信息采用中文/英文双语提示。
- 模板正式下发前会保留备份，支持使用备份快速恢复。

### 2. 结构化 ROI 识别能力

- 仪表识别从兼容 stub 入口升级为公开 `detect_meter_value` API。
- 仪表 ROI 支持 `needle_hsv_lower` / `needle_hsv_upper` 指针颜色校准，红色指针可保持空数组走默认红色双区间。
- 新增开关 ROI 检测核心和持久化能力。
- 相机详情页支持指示灯、仪表、开关、积水 ROI 的配置、试跑和保存。

### 3. 水浸/积水现场验收

- 新增水浸验收报告保存、列表、刷新、归档和清理流程。
- 前端新增水浸调试行、验收报告、路由状态和整改队列工具函数。
- 现场验收脚本和文档补充水浸基线、报告 freshness、整改跳转等流程。

### 4. 交付与运行安全

- 发布脚本串联后端测试、前端 lint、前端单测、npm audit、Vite 构建和预检。
- 离线包、预装包、安装脚本、启动脚本和运行态安全检查进一步加固。
- 预检覆盖前端构建新鲜度、WebSocket 运行时、认证配置、模型文件、日志/备份目录等关键交付项。

### 5. 前端与依赖工程化

- 前端升级到 Vite 8、ESLint 10 flat config。
- `npm audit --audit-level=moderate` 已纳入发布构建。
- 前端单元测试覆盖 ROI 实时、值守大屏、报警详情、派发配置、水浸验收、路由状态等工具逻辑。

## 未跟踪文件处理口径

本轮清点后，以下未跟踪文件归入版本库：

- 新增后端能力：`backend/core/switch_detector.py`、`backend/core/water_leak_acceptance.py`
- 新增前端工具与测试：`frontend/eslint.config.js`、`frontend/src/utils/*` 新增测试工具
- 新增现场脚本：`scripts/apply_camera_scene_template.py`、`scripts/browser_smoke_camera_scene_template.py`、`scripts/drill_camera_scene_template_roundtrip.py`、`scripts/restore_camera_scene_template_backup.py`、`scripts/build_preinstalled_release.py`
- 新增测试：模板导入、浏览器冒烟、发布脚本、风险配置、开关检测、水浸验收等测试文件
- 新增现场文档和试点模板：`docs/pilot-a01-*.json`、`docs/pilot-camera-acceptance-runbook.md`、现场安装/测试/SOP/方案文档、计划文档
- 新增 `pytest.ini`

以下产物保持忽略，不进入版本库：

- `.playwright-mcp/`
- `output/`
- `tmp/`
- 本地运行日志、临时浏览器冒烟配置和临时数据库

## 验证记录

最近一次完整发布验证命令：

```powershell
.\scripts\build_release.ps1
```

验证结果：

- 后端全量测试：`237 passed`
- 前端单元测试：`55 passed`
- 前端 lint：通过
- 前端生产构建：通过
- `npm audit --audit-level=moderate`：`0 vulnerabilities`
- 交付预检：`ready: true`，`issues: []`

补充验证命令：

```powershell
python .\scripts\apply_camera_scene_template.py --camera-id smoke --validate-only
python .\scripts\apply_camera_scene_template.py --camera-id smoke --meters-path .\docs\pilot-a01-meters-blue-pointer.example.json --validate-only
python .\scripts\browser_smoke_camera_scene_template.py --help
python .\scripts\run_pilot_scene_delivery.py --help
python .\scripts\replay_roi_samples.py --manifest .\samples\field-roi\manifest.json --output-dir .\logs\roi-sample-replay
pytest tests\test_apply_camera_scene_template.py tests\test_browser_smoke_script.py tests\test_pilot_scene_delivery_script.py tests\test_replay_roi_samples.py tests\test_pilot_scene_templates.py tests\test_release_bundle.py tests\test_preinstalled_release_script.py -q
```

补充验证结果：

- 默认 A01 模板校验：`ok: true`，`issues: []`
- 蓝色指针仪表模板校验：`ok: true`，`issues: []`
- 浏览器冒烟脚本命令行入口：正常显示参数
- 相关脚本/模板/发布测试：`28 passed`

## 后续建议

1. 在安装了 Python Playwright 的测试机上运行完整浏览器冒烟脚本。
2. 用真实摄像头或录制画面建立 ROI 回放样本集。
3. 继续加强 ROI 配置校验，包括 HSV 范围、开关 states、ROI 尺寸等现场易错项。
4. 在干净 Windows 机器上做离线包/预装包完整安装演练。
