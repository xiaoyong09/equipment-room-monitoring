# 发布 PR 摘要（2026-04-09）

## 标题建议

`chore: freeze release hardening candidate`

## 可直接粘贴的 PR 描述

### Summary

- 修复前端发布阻塞，恢复 `build_release.ps1` 全链路通过，并补充前端最小单测门禁。
- 增强交付就绪校验，新增前端源码指纹与构建产物一致性检查，避免旧 `dist` 掩盖源码回归。
- 完善离线安装、bootstrap、恢复烟测、WinSW 验证和站点验收脚本，修复中文路径与 UTF-8/JSON 解析问题。
- 清理文档中的临时凭据泄露，轮换本机运行态凭据，并补充最小 GitHub Actions 发布门禁。

### Verification

- `.\scripts\build_release.ps1`
- 结果：
  - 后端回归：`128 passed`
  - 前端：`npm run lint` / `npm run test:unit` / `npm run build` 全部通过
- 站点验收：
  - 自动项：`14 pass / 0 fail`
  - 总状态：`manual_pending`
  - 报告：`C:\Users\Administrator\AppData\Local\Temp\monitor-site-acceptance-ascii-3\site-acceptance-report.json`

### Remaining Manual Checks

- 真实摄像头实流与 AI 结果
- 真实传感器/网关上报链路
- 扬声器是否实际可听
- HTTPS / 反向代理 / 防火墙现场策略

## 发布物

- 冻结分支：`codex/release-freeze-20260409`
- 冻结分支最新提交：`744d3c8`
- 离线发布压缩包：
  `C:\Users\Administrator\Desktop\设备机房监控系统\deploy\output\monitoring-offline-release-20260409-031829Z.zip`
- git bundle：
  `C:\Users\Administrator\Desktop\设备机房监控系统\deploy\output\release-freeze-20260409.bundle`

## 无远端时的导入方式

如果后续要在另一台已经配置远端的机器继续推送，可以执行：

```powershell
git clone release-freeze-20260409.bundle monitoring-release
cd monitoring-release
git branch -a
git switch codex/release-freeze-20260409
```

如果目标仓库已存在，也可以执行：

```powershell
git fetch C:\path\to\release-freeze-20260409.bundle codex/release-freeze-20260409:codex/release-freeze-20260409
git switch codex/release-freeze-20260409
```
