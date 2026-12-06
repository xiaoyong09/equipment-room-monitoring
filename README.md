# 设备机房监控系统

面向单机场景的正式交付版设备机房监控系统，采用 `FastAPI + SQLite + Vue 3` 架构，覆盖摄像头管理、传感器上报、报警处理、WebSocket 实时推送，以及前后端同端口交付。

## 当前交付定位

本系统是只读监控系统：读取摄像头、音频流、传感器、网关和设备状态，生成看板、候选告警、通知、工单和证据；不向泵、断路器、消防主机、电梯、发电机或其他现场设备下发启停、复位、切换和联动控制命令。运行配置中的 `monitoring_only` 始终为 `true`，健康接口会报告 `control_enabled=false`。

视觉采用摄像机优先的低成本组合：按机房风险模板启用必要任务，复用 RTSP 子码流；火烟/入侵使用轻量目标检测，指示灯、仪表、开关和积水使用 ROI、几何和时序算法。系统同时保留声音异常监测，支持复用摄像机音频、正常基线、异常评分、联动摄像机取证和 `sound_anomaly` 告警；`enable_voice` 只控制 TTS 播报，不控制声音异常监测。

当 `audio_monitoring_autostart=true` 时，服务重启会自动恢复已启用且基线就绪的声音点位；没有正常基线或音频流不可用的点位会被跳过并在日志/运行态中说明原因。

声音点位新增正常 WAV 留存回听、实录时长和 SHA-256；可按机房实际设备配置本点必采工况，分别建立停机、稳定运行、进水和混合声等基线。断流、失效和工况切换不会沿用旧分数作当前正常。当前工况需人工选择，启停/阀门自动事件识别仍待研发，间隔采样也可能漏掉短事件。详见 [设备房正常声库与异响监测实施方案](docs/设备房正常声库与异响监测实施方案-2026-12-04.md)。

摄像机优先试点可用 `scripts/prepare_camera_first_pilot.py --output-dir <新目录>` 生成水泵房/配电房的全景与近景草稿；识别任务和 ROI 默认关闭，须按实际柜型、量程和灯态标定。已有柜体模板可共享和导入导出；跨摄像机应用时重新标定，不继承源现场基线。视觉盲测可通过 `evaluate_visual_model.py --quality-policy docs/camera-first-pilot-quality-policy.json` 检查机房、类别和采集批次覆盖。详见 [摄像机优先试点配置与评测指南](docs/摄像机优先试点配置与评测指南.md)。

摄像机详情页支持柜型检索与来源版本追溯、整柜待办清单、逐点冻结画面、亮灭参数标定和仪表读数核对，并可下载包含截图、完整记录和哈希清单的证据 ZIP。指针表可用人工读数与识别角度生成多点标定建议，支持反向及跨 0° 刻度；建议只在实测区间内插值，区间外不可判读。修改并保存参数后，须重新采集独立画面核对。详见 [柜型模板库与逐点标定操作指南](docs/柜型模板库与逐点标定操作指南-2026-12-04.md)。

指示灯建议在写入草稿前增加实际识别器的来源样本回放，未通过时禁用应用；另外展示模拟曝光与压缩变化下的不一致提示。红色跨色域首尾使用环形范围处理。来源回放和合成检查均不等于独立现场验收，结果与截图一起纳入证据包。

整柜清单提示尚未配置不可读规则的启用点位。可在点位中添加“不可读规则”，新草稿默认持续 30 秒、确认 2 帧，保存后生效；运行时还须满足摄像机和点位的更高确认要求。识别不可用单独提示人工检查，不作为设备故障或多源故障关联证据。摄像机断流仍由健康监测处理。

跨机位完整复制 ROI 会清除源现场的标定标记、仪表实测映射、积水干湿基线和设备关联，并同步目标机位的运行配置、清除旧预览与识别缓存。完整复制保留原始像素坐标；不同分辨率建议使用柜型模板缩放，再在目标机位逐点标定。普通表盘刻度参数仍可复用，现场核对记录不复制。

柜型模板应用现同步换算仪表表盘半径及以像素填写的透视角点；横纵缩放比例不同时提示重新核对指针/档位角度。交叉、重合、逆序、非有限或越界透视角点会被拦截，运行时遇到旧无效配置返回不可判读。模板应用弹窗支持窄屏换行和滚动。

数字综合仪表的多显示区、模板编号、文字模式及 OCR 调用参数在页面保存、刷新和模板复用时保留。可选择数值主读数；主区失读不改用其他区，辅助区信息随冻结样本及证据包保留。多区范围、名称和主读数配置会校验，切换主读数后须核对单位量程阈值并重新采样。分别报警的数值应建立独立仪表点位。

仪表失读、跳变或 MAD 异常被拒绝时，当前值显示不可判读，上一可信值仅保留为历史参考，不参与数值报警或正常状态判断。历史参考保留帧数填 0 可关闭；超限清除旧读数历史，后续新值重新建立窗口，避免长时间固定在旧值。持续不可读仍需显式规则；告警保留参考值、参考帧数及拒绝候选等信息。

ROI 结果增加独立的采样时间和有效期：超过 15 秒未获得可用的新结果，页面/API 返回“结果已失效”，不把缓存当作当前读数。页面在接口或推送中断后也会本地计时失效；未知时间、无运行实例的缓存均不作为当前状态。长间隔恢复后重新累计时序确认，模板校准清单不再把不可判读或失效结果列为通过。

当前版本已经具备单机正式交付的基础能力：

- 后端统一托管前端构建产物，浏览器直接访问根路径即可打开系统。
- 提供 `/api/health` 与 `/api/health/ready`，用于运行态与交付就绪检查。
- 提供基于 Cookie Session 的登录鉴权，未登录访问受保护 API 会返回 `401`。
- 支持运行态备份、恢复、恢复后启动烟测，以及 WinSW Windows 服务化验证。
- 提供预检、恢复演练、WinSW 验证等交付脚本。
- 正式纳入 `AI Copilot 工作流`，支持自然语言生成 ROI 识别任务、dry-run、diff 预览、人工确认和快照回滚。
- 提供 `大模型与推理资源` 页面，覆盖大模型 provider/model/API Key/本地模型地址配置、文案生成、算力监控和本地视觉模型 / 外部 ROI 服务 / LLM 服务推理策略。

当前版本仍然不包含：

- 多租户、跨组织细粒度权限模型
- 双机热备、高可用、分布式调度
- 集中式日志平台、自动化灾备编排
- 真实 LLM 在线调用的生产验收；当前 LLM 解析为可选能力，默认仍保留规则解析、dry-run、diff 和人工确认

## 目录结构

```text
.
|-- main.py
|-- backend/
|-- frontend/
|-- config/system.json
|-- deploy/nginx/monitoring.conf
|-- docs/
|-- scripts/
|-- tests/
|-- requirements.txt
`-- requirements-onnx.txt
```

## 环境要求

- Windows + PowerShell
- Python 3.12.x
- Node.js 18+
- npm 10+

Windows 电脑可从 GitHub 的 Releases 下载预装包，解压后依次运行 `01-install-offline-runtime.cmd`、`02-start-monitoring-system.cmd` 和 `03-verify-running-system.cmd`。预装包包含 Python 依赖、前端、FFmpeg 和 YOLO 权重。安装时创建本站管理员，启动后配置本站摄像机和声音点位。

源码仓库附带通用 YOLO、火烟模型、模型清单和脱敏测试样本。首次从源码运行时，将 `config/system.example.json` 复制为 `config/system.json`，再按下方步骤安装依赖、构建前端并初始化本地账户。声音监测还需在 `PATH` 中提供 FFmpeg 或填写 `ffmpeg_path`。现场回放需要另行提供对应样本目录，路径见 [ROI 样本说明](samples/field-roi/README.md)。

## 依赖安装

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

如需 ONNX Runtime：

```powershell
python -m pip install -r requirements-onnx.txt
```

前端依赖：

```powershell
cd frontend
npm install
```

## 核心配置

默认配置文件：

```text
config/system.json
```

关键交付配置项：

- `db_path`
- `model_path`
- `log_path`
- `backup_path`
- `auth_enabled`
- `auth_username`
- `auth_password_hash`
- `session_secret`
- `alarm_delivery_require_confirmation`
- `alarm_delivery_confirmation_alarm_types`
- `llm_enabled`
- `llm_provider`
- `llm_model`
- `llm_local_model_url`
- `llm_parse_enabled`
- `inference_policy`

正式交付前必须确认：

- `auth_enabled=true`
- `auth_password_hash` 已配置为现场密码哈希
- `session_secret` 已替换为现场独立随机密钥
- `model_path` 指向真实可用的模型文件
- `frontend/dist/index.html` 已通过构建生成

## 受控试点告警策略

- 默认对 `fire`、`smoke` 启用 `alarm_delivery_require_confirmation=true`：单源识别只生成候选告警、快照和看板记录，不触发语音或 Webhook。
- 只有同机房多源关联确认，或人工复核标记为“确认有效”后，才允许外发一次通知。
- 试点期保持 `enable_push=false`，完成联系人、派发规则、7 天影子运行和告警复核指标验收后再启用外发。
- 使用 `./.venv/Scripts/python.exe` 或先激活 `.venv` 执行后端命令；不要依赖未激活的系统 `python`。

生成新密码哈希：

```powershell
python .\scripts\generate_auth_password_hash.py "<new-password>"
```

现场首次初始化推荐直接执行：

```powershell
python .\scripts\bootstrap_runtime_security.py `
  --username admin `
  --password "<strong-password>" `
  --trusted-host 127.0.0.1 `
  --trusted-host localhost
```

## 启动方式

直接启动：

```powershell
python .\main.py
```

正式交付启动脚本：

```powershell
.\scripts\start_backend.ps1
```

默认访问地址：

- UI: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- Docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- Health: [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health)
- Ready: [http://127.0.0.1:8000/api/health/ready](http://127.0.0.1:8000/api/health/ready)
- WebSocket: `ws://127.0.0.1:8000/ws`

可通过环境变量覆盖部署路径：

```powershell
$env:MONITOR_CONFIG_PATH="C:\deploy\monitor\config\system.json"
$env:MONITOR_FRONTEND_DIST="C:\deploy\monitor\frontend\dist"
```

## 前端构建

```powershell
cd frontend
npm run lint
npm run build
```

构建完成后，后端会直接托管 `frontend/dist`。

## 正式交付验证

一键交付验证：

```powershell
.\scripts\build_release.ps1
```

生成离线交付包：

```powershell
.\scripts\build_offline_release.ps1
```

生成校验并附带离线交付包：

```powershell
.\scripts\build_release.ps1 -IncludeOfflineBundle
```

现场自动验收：

```powershell
.\scripts\run_site_acceptance.ps1 `
  -BaseUrl http://127.0.0.1:8000 `
  -AuthPassword <现场管理员密码> `
  -RunFieldE2E `
  -RunVoiceTest `
  -RunRestoreSmoke
```

该脚本默认会在生成验收报告前自动刷新一次 `ROI` 离线回放证据，并把结果写回 `site-acceptance-report.json/.md`。如果当前机器不需要执行这一步，可显式加：

```powershell
.\scripts\run_site_acceptance.ps1 -SkipRoiReplay
```

固定机位 ROI 离线回放证据：

```powershell
python .\scripts\replay_roi_samples.py
```

执行后会在 `logs\roi-sample-replay\` 下生成 JSON 和 Markdown 报告，可作为现场未排到完整联调前的离线识别基线。当前报告会汇总：

- 指示灯状态准确率
- 仪表平均绝对误差与满量程误差百分比
- 开关状态准确率与混淆矩阵
- 积水 / 干燥状态准确率
- 反光、遮挡、低照度、偏角和不同柜型覆盖标签

`-RunFieldE2E` 会补跑一条完整验收链路：登录、创建验收相机、下发 ROI 模板、启动 ROI 预览、触发传感器报警、读取报警详情并导出诊断报告。现场人工确认项也会结构化写入报告，包含语音发声、摄像头画面、网关/传感器连通和 HTTPS/防火墙确认字段。

## AI Copilot 与大模型资源

- `AI Copilot 工作流`：`/ai-tools/copilot-workflows`，用于把自然语言需求转成 ROI 识别任务工作流。
- `大模型与推理资源`：`/ai-tools/model-center`，用于配置 LLM、生成交付文案、查看 CPU/GPU/内存/队列/模型加载状态，并管理推理资源策略。
- 默认解析仍采用规则引擎，保证离线可用；启用 LLM 后作为可选解析来源，结果仍必须经过 dry-run、diff 预览和人工确认。
- 文案生成场景包括报警通知文案、验收报告摘要、整改建议和现场复测说明；当前输出默认要求人工复核。
- 推理资源策略分为本地视觉模型、外部 ROI 服务和 LLM 服务，支持配置启用状态、用途和回退链路。

单独执行关键验证：

```powershell
pytest -q
python .\scripts\preflight_check.py
cd frontend
npm run lint
npm run build
```

## 备份与恢复

创建运行态备份：

```powershell
python .\scripts\backup_runtime_state.py
python .\scripts\backup_runtime_state.py --include-model
python .\scripts\backup_runtime_state.py --include-model --include-frontend
```

恢复备份：

```powershell
python .\scripts\restore_runtime_state.py .\backups\monitor-backup-YYYYMMDD-HHMMSSZ C:\restore\monitor-runtime
```

恢复预检演练：

```powershell
.\scripts\drill_runtime_recovery.ps1
```

恢复后真实启动烟测：

```powershell
.\scripts\smoke_restored_runtime.ps1 -AuthPassword <bootstrap-password>
```

## 离线安装

离线交付包生成后，现场可在解压目录内执行：

```powershell
.\scripts\install_offline_release.ps1 -TargetRoot C:\deploy\monitor
```

安装完成后，再执行 `bootstrap_runtime_security.py` 初始化现场账号、密码哈希和会话密钥。

## Windows 服务化

安装 WinSW 服务：

```powershell
.\scripts\install_windows_service.ps1 -WinSWExePath C:\tools\WinSW-x64.exe
```

卸载 WinSW 服务：

```powershell
.\scripts\uninstall_windows_service.ps1
```

一键 WinSW 实装验证：

```powershell
.\scripts\validate_winsw_install.ps1 -WinSWExePath C:\tools\WinSW-x64.exe -AuthPassword <bootstrap-password>
```

## 运维说明

- `scripts\start_backend.ps1` 默认会先执行预检再启动。
- 运行日志写入 `log_path\application.log`，采用滚动保留。
- 运行态备份写入 `backup_path\monitor-backup-<timestamp>`。
- 恢复后的 `system.json` 支持标准 UTF-8 与 UTF-8 BOM。

## 已知限制

- 当前仍是单机 SQLite 架构，不适合多节点共享写入。
- 前端 `element-plus` 与 `echarts` vendor chunk 仍偏大，但不阻塞正式交付。
- Sass 仍有 legacy JS API 提示，暂不影响生产构建。
- 当前恢复包是运行态资产包，不是完整离线安装包；现场仍需已有 Python 运行环境和项目代码。

## 参考文档

- [formal-delivery-acceptance-checklist.md](C:/Users/Administrator/Desktop/设备机房监控系统/docs/formal-delivery-acceptance-checklist.md)
- [runtime-recovery-sop.md](C:/Users/Administrator/Desktop/设备机房监控系统/docs/runtime-recovery-sop.md)
- [monitoring.conf](C:/Users/Administrator/Desktop/设备机房监控系统/deploy/nginx/monitoring.conf)
