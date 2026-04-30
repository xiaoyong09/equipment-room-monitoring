# 现场验收报告格式说明

`run_site_acceptance.ps1` 会输出两份文件：

- `site-acceptance-report.json`
- `site-acceptance-report.md`

## 状态含义

- `pass`：自动检查通过
- `fail`：自动检查失败，需要修复后重跑
- `warn`：自动检查发现风险，但不一定阻塞上线
- `skip`：本次未执行，例如未提供可选参数
- `manual_pending`：脚本无法自动判断，需要现场人工确认

## 报告结构

### 顶层字段

- `base_url`
- `checked_at`
- `auth_enabled`
- `overall_status`
- `summary`
- `checks`
- `manual_items`
- `visual_recognition`
- `acceptance_targets`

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
- 传感器 / 网关实物联调
- 音频设备是否可听见
- HTTPS 与防火墙策略

## 识别任务专项指标

报告中不要再只写单一“总识别率”。建议按任务拆开记录：

### 火灾/烟雾/积水

- `precision`
- `recall`
- `false_alarm_rate_per_8h`
- `first_alarm_latency_seconds`

### 指示灯状态

- `state_classification_accuracy`
- `continuous_stability_runs`
- 报警文案是否与现场语义一致

### 仪表读数

- `mean_absolute_error`
- `full_scale_error_percent`
- 单位与量程是否和场景模板一致

### 开关档位

- `state_classification_accuracy`
- `confusion_matrix`
- 是否能够明确表达“当前状态”和“正常状态”

## 建议归档方式

建议将以下材料一起保存：

- `site-acceptance-report.json`
- `site-acceptance-report.md`
- 现场照片 / 截图
- 签字版验收单
- 实际使用的 `config/system.json` 备份
