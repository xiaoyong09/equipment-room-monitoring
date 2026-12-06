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

### 视觉识别证据 `visual_recognition`

除模型名称、路径、指标文件外，报告现在还应包含 `ROI 回放` 证据摘要，用于在没有真实现场连测时先保留一份可复核的离线识别基线。推荐包含：

- `roi_replay.report_path`
- `roi_replay.checked_at`
- `roi_replay.meter_mean_absolute_error`
- `roi_replay.meter_max_full_scale_error_percent`
- `roi_replay.indicator_state_classification_accuracy`
- `roi_replay.switch_state_classification_accuracy`
- `roi_replay.water_leak_state_classification_accuracy`
- `roi_replay.switch_confusion_matrix`
- `roi_replay.coverage_gaps`

### 自动检查项 `checks`

每项包含：

- `id`
- `category`
- `status`
- `summary`
- `detail`

当前建议重点关注两类视觉检查：

- `visual.roi_replay_refresh`
  表示 `run_site_acceptance.ps1` 在本次验收前是否成功刷新了离线 ROI 回放证据。
- `visual.roi_replay`
  表示最终验收报告里是否找到了可引用的 ROI 回放报告摘要。

### 人工确认项 `manual_items`

这些项目默认不会自动判定通过，适用于：

- 摄像头实物画面
- 传感器 / 网关实物联调
- 音频设备是否可听见
- HTTPS 与防火墙策略

其中 `manual.audio_monitoring` 建议至少补齐以下现场证据字段：

- `attempted_sources_checked`
- `preview_stream_matches_probe`
- `resolved_stream_source`
- `attempted_streams_screenshot`

如果现场出现“手机/网页预览有声，但系统采不到声音”的情况，验收记录里应写明 `attempted_streams` 诊断结果，并说明手机/网页预览所用流是否与系统最终命中的取流来源一致。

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

### ROI 回放

如果现场暂时还不能安排真实联调，建议至少归档一份最近的 `ROI 回放` 报告，作为固定机位识别链路的离线证据。重点关注：

- 指示灯状态准确率
- 仪表平均绝对误差与满量程误差百分比
- 开关状态准确率与混淆矩阵
- 积水 / 干燥状态准确率
- 报警文案是否能表达“当前状态”和“正常状态”
- `coverage_gaps` 中是否还缺少 `glare / occlusion / low_light / shadow_change` 等挑战样本

## 建议归档方式

建议将以下材料一起保存：

- `site-acceptance-report.json`
- `site-acceptance-report.md`
- `logs/roi-sample-replay/roi-sample-replay-report.json`
- `logs/roi-sample-replay/roi-sample-replay-report.md`
- 现场照片 / 截图
- 签字版验收单
- 实际使用的 `config/system.json` 备份
