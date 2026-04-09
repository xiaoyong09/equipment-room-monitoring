# 现场验收报告格式说明

`run_site_acceptance.ps1` 会输出两份文件：

- `site-acceptance-report.json`
- `site-acceptance-report.md`

## 状态含义

- `pass`：自动检查通过
- `fail`：自动检查失败，需要修复后重跑
- `warn`：自动检查发现风险，但不一定阻塞上线
- `skip`：本次未执行，例如未提供 `WinSWExePath`
- `manual_pending`：脚本无法自动判断，需现场人工确认

## 报告结构

### 顶层字段

- `base_url`
- `checked_at`
- `auth_enabled`
- `overall_status`
- `summary`
- `checks`
- `manual_items`

### 自动检查项 `checks`

每项包含：

- `id`
- `category`
- `status`
- `summary`
- `detail`

### 人工确认项 `manual_items`

这些项目默认不会自动判定通过，适用于：

- 摄像头实物画面
- 传感器/网关实物联调
- 音频设备是否可听见
- HTTPS 与防火墙策略

## 建议归档方式

建议将以下材料一起保存：

- `site-acceptance-report.json`
- `site-acceptance-report.md`
- 现场照片/截图
- 签字版验收单
- 实际使用的 `config/system.json` 备份
