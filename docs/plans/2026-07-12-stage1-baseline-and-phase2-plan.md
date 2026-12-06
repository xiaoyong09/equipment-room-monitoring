# 第 1 阶段能力基线与第 2 阶段研发计划

## 阶段结论

第 1 阶段目标已经完成：当前项目能力、模型与样本基线、告警闭环、交付检查和自动化验证已经形成可追踪记录。项目当前适合定位为单机试点交付版，具备较完整的现场配置、告警处置、诊断、备份恢复和验收脚本体系。

本阶段还修复了影响基线冻结的工程问题：

- 前端 lint 阻断错误已修复，保留 5 个非阻断 warning。
- 测试运行时增加短 ASCII 临时目录，避免 Windows + 中文项目路径导致发布包测试路径过长。
- 测试运行时增加 OpenCV Unicode 路径读写兜底，避免中文路径下 `cv2.imread` / `cv2.imwrite` 失败。
- 修复 `append_field_roi_sample.py` 子进程运行时的项目根导入顺序。
- 同步 snapshot 与 ROI 覆盖统计测试预期到当前产品语义。
- 执行 `npm audit fix` 清理可非破坏升级的依赖风险。

## 当前能力矩阵

| 能力域 | 当前状态 | 成熟度 | 主要证据 | 后续重点 |
| --- | --- | --- | --- | --- |
| 基础平台 | FastAPI、SQLite、Vue 3、统一前端托管、Cookie Session、WebSocket | 可交付 | `main.py`、`frontend/src/router/index.js` | API 路由拆分、长期可维护性 |
| 摄像头管理 | CRUD、批量导入、启动/停止分析、截图、RTSP/海康流适配 | 可交付 | `backend/services/camera_service.py` | 多品牌流诊断、弱网恢复 |
| 视觉识别 | 火、烟、入侵、积水、指示灯、仪表、开关 ROI | 试点可用 | `backend/core/video_processor.py`、ROI 回放 | 真实现场准确率、误报/漏报闭环 |
| 仪表识别 | 指针表、数字表、OCR backend、指针 HSV、稳定窗口 | 试点增强中 | `backend/core/meter_detector.py`、`backend/core/digital_ocr.py` | 复杂 LCD/LED、角度偏差、显示窗校准 |
| 积水验收 | baseline 采集、批量汇总、验收报告、整改队列 | 可交付 | `backend/core/water_leak_acceptance.py`、Dashboard/Cameras | 现场报告新鲜度和整改闭环 |
| 传感器/网关 | HTTP JSON、Modbus TCP、轮询、寄存器映射、历史数据 | 可交付 | `backend/core/gateway_adapter.py` | MQTT、SNMP、BACnet、模板库 |
| 声纹/音频 | 音频源、ffmpeg 检测、基线、autoencoder、报警音频证据 | 试点可用 | `backend/services/audio_service.py` | 现场音频硬件兼容性、误报数据集 |
| 告警处置 | 去重、冷却、确认、转派、解决、工单、通知、截图/音频 | 可交付 | `backend/services/alarm_service.py`、`Alarms.vue` | SLA、升级策略、误报复盘 |
| 标注与模型 | 标注项目、样本队列、导出、模型注册、激活/回滚 | 试点可用 | `backend/core/annotation_export.py`、模型 registry | 模型评估门禁、样本治理 |
| AI Copilot | dry-run、diff、安全写入设计、快照回滚、工作流 | 受控试点 | `backend/copilot/*` | 配置辅助先行，真实写入继续门控 |
| 外部 ROI 服务 | HTTP 只读预览、单 ROI/批量预览、独立服务边界 | 受控试点 | `backend/services/roi_recognition_client.py` | 合同测试、算法对比、灰度切换 |
| 交付与运维 | preflight、offline bundle、WinSW、备份恢复、诊断包、现场验收 | 较成熟 | `backend/core/deployment.py`、`scripts/*` | 可观测指标、RBAC、审计 |

## 基线验证记录

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| 后端全量测试 | `622 passed in 701.36s` | 使用 Codex 内置 Python 3.12.13 |
| 前端 lint | 通过 | 0 error，5 warning，warning 均为未使用变量 |
| 前端单元测试 | `216 passed` | `npm run test:unit` |
| 前端生产构建 | 通过 | Vite 8.1.4，已刷新 `frontend/dist/build-manifest.json` |
| 交付预检 | `ready: true`，`issues: []` | 模型、前端构建、auth、ffmpeg、WebSocket、磁盘均通过 |
| ROI 样本回放 | `ok: true`，`passed: 27` | 报告在 `logs/stage1-roi-sample-replay-20260712/` |
| npm audit | 剩余 1 个 moderate | `echarts <6.1.0`，需破坏性升级，暂不强制 |

## 模型与样本基线

- 当前激活视觉模型：`fire-smoke-hf-v1`，阶段为 `pilot`。
- 当前运行配置中火烟模型、视觉模型文件均存在，预检通过。
- 运行库中活跃摄像头数量为 9，均配置了火烟和积水识别任务。
- 音频源数量为 2，`ffmpeg` 可用。
- ROI 样本回放覆盖指示灯、仪表、开关、积水；回放通过，但应继续扩大真实现场样本规模。
- 模型 registry 中部分候选模型评估样本较少，指标仍偏试点性质，不宜作为最终生产精度结论。

## 告警与交付基线

- 告警已具备创建、去重、冷却、确认、转派、解决、关闭、忽略、备注模板、通知记录和工单关联。
- 视觉/音频告警已支持截图、音频片段等证据挂载。
- preflight 已覆盖模型、前端构建新鲜度、auth、session secret、ffmpeg、WebSocket、磁盘、日志、备份目录。
- 现场验收脚本覆盖核心 API、登录、摄像头/传感器/网关/音频源/告警，以及可选现场 E2E 和 ROI replay 证据。

## 当前风险

1. `echarts` 安全公告仍剩 1 个 moderate，修复需要升级到 6.1.0，属于破坏性升级，应单独开前端兼容性验证任务。
2. 模型指标和样本覆盖仍偏试点，缺少足够的真实现场长周期误报/漏报统计。
3. 当前仍是单机 SQLite 架构，适合试点和小规模交付，不适合多站点并发写入。
4. 权限模型仍以登录认证为主，RBAC、操作审计、设备 token 尚未产品化。
5. 部分文档和旧数据存在编码显示不一致，需要后续统一 UTF-8 资产治理。

## 第 2 阶段目标

第 2 阶段建议聚焦 ROI 与识别稳定性专项，目标不是继续横向堆功能，而是把“现场识别稳定、可复测、可量化”做成硬基线。

### 研发目标

1. 建立现场样本池 v1，覆盖至少 4 类 ROI：指示灯、仪表、开关、积水。
2. 建立识别评测门禁：准确率、误报、漏报、不可用原因、平均误差、质量问题标签。
3. 增强现场配置效率：ROI 校准向导、模板推荐、批量复制冲突预览、问题整改队列。
4. 完成外部 ROI 服务与本地 ROI 引擎的并行对比报告。
5. 将第 2 阶段验收脚本纳入 `build_release.ps1` 或独立阶段脚本。

### 建议里程碑

| 周期 | 工作项 | 交付物 |
| --- | --- | --- |
| 第 1 周 | 现场样本池治理 | 样本目录规范、manifest 扩展、覆盖缺口报告、导入脚本复核 |
| 第 2 周 | ROI 回放评测增强 | 分类指标、失败原因、Markdown/JSON 报告、阈值门禁 |
| 第 3 周 | 配置与校准提效 | 指针/数字表/开关/积水校准向导改进，模板冲突预览 |
| 第 4 周 | 外部 ROI 对比 | 本地引擎 vs 外部服务批量对比报告，灰度切换建议 |

### 第 2 阶段优先任务

1. 给 `replay_roi_samples.py` 增加分 ROI 类型的准确率、误差、失败原因和最低门槛判断。
2. 给真实现场样本导入增加去标识化检查、重复样本检测和覆盖缺口提示。
3. 把 CameraDetail 中的 ROI 配置流程拆出“现场校准模式”，减少实施人员直接编辑复杂 JSON。
4. 建立模型注册的最低评估门槛：样本量、标签覆盖、mAP/precision/recall、现场回放指标。
5. 对 `echarts` 6.1.0 做兼容性分支验证，确认是否能在第 2 阶段末升级。

### 当前推进记录

1. 已完成 `replay_roi_samples.py` 的分类指标增强，新增全局与按 ROI 类型的有效样本通过率、失败原因聚合、跳过原因聚合。
2. 已完成质量门能力，支持 `--min-pass-rate` 和 `--min-pass-rate-by-type` 显式阈值，报告中写入 `gate` 结构。
3. 已补充测试覆盖，验证门禁通过、门禁失败和 CLI 输出。
4. 已完成真实回放复核，当前样本集在 `min-pass-rate=1.0` 条件下通过，且 `preflight` 仍为 `ready: true`。
5. 已完成真实现场样本池治理增强：导入时默认阻断重复 `source_sha256`，覆盖摘要报告输出 `coverage_gap_hints` 和 `sample_pool_quality`，并检查导入样本的去标识化元数据。
6. 已完成样本池治理复核：当前 manifest 总样本 `27`，覆盖缺口 `0`，样本池问题 `0`。
7. 已完成“现场校准模式”前端入口：CameraDetail 增加类型化校准向导草稿，可将关键配置一键写回当前 ROI 草稿。
8. 已完成模型注册门槛 v1：视觉模型 registry 会基于评测样本量、标签覆盖、现场 ROI 回放报告、样本覆盖治理报告生成 registration_gate，并在设置页展示门槛状态。
9. 下一步建议把该门槛接入 release / build 阶段检查，形成“未达标只能试点、达标后才能正式激活”的发布约束。

## 第 2 阶段验收建议

- 后端全量测试通过。
- 前端 lint/test/build 通过。
- preflight `ready=true`。
- ROI 回放报告按类型输出准确率和覆盖缺口。
- 至少一批真实现场样本进入样本池并可复测。
- 外部 ROI 服务批量对比报告生成，且不影响本地生产识别链路。
- 第 2 阶段报告明确列出可上线项、需人工复核项、暂缓项。

## 2026-07-12 追加进展

- 已实现 `scripts/verify_production_release.py`，可汇总 preflight、视觉模型门槛、回滚候选和证据路径。
- 已将正式发布检查接入 `scripts/build_release.ps1`，默认执行，`production` 不达标会阻断正式发布。
- 已把该检查脚本纳入离线/预装发布包复制清单，并补齐回归测试。
- 已在系统健康页新增“正式发布检查”只读展示，前端会并行加载运行健康和正式发布门禁结果。
- 已新增 `/api/system/production-release/readiness` 查询接口，接口返回 200，由 `ready`、`issues` 和 `warnings` 表达发布状态。
