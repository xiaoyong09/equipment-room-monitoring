# 发布候选说明（2026-04-09）

## 冻结分支

- 分支：`codex/release-freeze-20260409`
- 提交：`d50e9f0`

## 已完成的自动化验证

- `.\scripts\build_release.ps1`：通过
- 后端回归：`128 passed`
- 前端校验：
  - `npm run lint`：通过
  - `npm run test:unit`：通过
  - `npm run build`：通过
- 离线安装验证：通过
- 恢复烟测：通过
- WinSW 服务化验证：通过
- WebSocket `ping/pong`：通过
- 语音接口 `POST /api/voice/test`：接口返回通过

## 发布物

- 离线发布目录：
  `C:\Users\Administrator\Desktop\设备机房监控系统\deploy\output\monitoring-offline-release-20260409-031829Z`
- 离线发布压缩包：
  `C:\Users\Administrator\Desktop\设备机房监控系统\deploy\output\monitoring-offline-release-20260409-031829Z.zip`
- 发布清单：
  `C:\Users\Administrator\Desktop\设备机房监控系统\deploy\output\monitoring-offline-release-20260409-031829Z\manifest.json`

## 验收结果

- 最新站点验收报告：
  `C:\Users\Administrator\AppData\Local\Temp\monitor-site-acceptance-ascii-3\site-acceptance-report.json`
- 最新站点验收 Markdown：
  `C:\Users\Administrator\AppData\Local\Temp\monitor-site-acceptance-ascii-3\site-acceptance-report.md`
- 总状态：`manual_pending`
- 自动检查结果：`14 pass / 0 fail / 4 manual_pending`

## 视觉识别补充验收

- 视觉识别专项清单：
  `C:\Users\Administrator\Desktop\设备机房监控系统\docs\visual-recognition-acceptance-checklist.md`
- 自动验收报告现在应额外记录：
  - `visual_model_name`
  - `visual_model_path`
  - `visual_model_metrics_path`
  - `latest dataset export path`
- 如果现场已完成一次训练与评估，建议把最新：
  - 模型文件路径
  - metrics JSON 路径
  - annotation export 路径
  一并附在最终交付记录中。

## 现场剩余人工确认项

1. 摄像头实流与 AI 结果
   - 使用现场真实摄像头，确认快照、分析状态、告警触发与恢复符合预期。
2. 传感器/网关实物链路
   - 使用真实传感器或网关上报，确认最后上报时间、阈值告警和离线行为。
3. 扬声器可听性
   - 运行 `POST /api/voice/test` 或站点验收语音测试，确认现场扬声器可实际听见播报。
4. HTTPS / 反向代理 / 防火墙
   - 检查证书、443 端口暴露、访问来源限制和反向代理配置是否符合现场策略。

## 建议的现场执行顺序

1. 解压离线发布压缩包到目标目录。
2. 运行 `scripts\install_offline_release.ps1`，并传入现场账号密码完成 bootstrap。
3. 运行 `scripts\start_backend.ps1`，确认 `api/health/ready` 返回 `ready=true`。
4. 运行 `scripts\run_site_acceptance.ps1` 复核自动项。
5. 按上面的 4 项人工项逐条勾验。

## 当前限制

- 当前仓库未配置 git remote，冻结分支已经在本地创建，但还未推送到远端。
- 工作区仍有一个未跟踪文件：`temp.txt`，未纳入发布候选提交。
