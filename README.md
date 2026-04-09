# 设备机房监控系统

面向单机场景的正式交付版设备机房监控系统，采用 `FastAPI + SQLite + Vue 3` 架构，覆盖摄像头管理、传感器上报、报警处理、WebSocket 实时推送，以及前后端同端口交付。

## 当前交付定位

当前版本已经具备单机正式交付的基础能力：

- 后端统一托管前端构建产物，浏览器直接访问根路径即可打开系统。
- 提供 `/api/health` 与 `/api/health/ready`，用于运行态与交付就绪检查。
- 提供基于 Cookie Session 的登录鉴权，未登录访问受保护 API 会返回 `401`。
- 支持运行态备份、恢复、恢复后启动烟测，以及 WinSW Windows 服务化验证。
- 提供预检、恢复演练、WinSW 验证等交付脚本。

当前版本仍然不包含：

- RBAC、多租户、细粒度权限模型
- 双机热备、高可用、分布式调度
- 集中式日志平台、自动化灾备编排
- 完整离线安装包或自包含 Python Runtime 打包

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

正式交付前必须确认：

- `auth_enabled=true`
- `auth_password_hash` 已配置为现场密码哈希
- `session_secret` 已替换为现场独立随机密钥
- `model_path` 指向真实可用的模型文件
- `frontend/dist/index.html` 已通过构建生成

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
  -RunVoiceTest `
  -RunRestoreSmoke
```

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
