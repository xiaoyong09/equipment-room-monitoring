# 固定摄像机试点验收操作清单

这份清单面向首台试点柜体摄像机，默认场景是“固定机位、固定柜型、需要长期运行”的现场应用。目标不是做通用演示，而是做出一条可配置、可解释、可验收的落地路径。

## 1. 本轮试点目标

- 完成 1 台柜体摄像机的场景模板建模
- 完成 2 个指示灯、1 个仪表、1 个开关的 ROI 配置
- 跑通 ROI 草稿试跑、正式分析、语义化报警
- 形成可归档的截图、日志、报告和人工记录

## 2. 现场准备

### 2.1 运行前检查

先确认以下命令都能正常通过：

```powershell
python .\scripts\preflight_check.py
```

```powershell
.\scripts\run_site_acceptance.ps1 `
  -BaseUrl http://127.0.0.1:8000 `
  -AuthPassword <现场管理员密码>
```

### 2.2 现场文字标注要求

文字标注可以作为固定机位建模阶段的“语义锚点”，建议执行，但不要把它当作逐帧 OCR 主链路。

- 在开关附近贴清晰的“自动/手动”“合/分”“远方/就地”等标签
- 标签采用白底黑字或黄底黑字，避免反光膜
- 标签贴在 ROI 附近，不遮挡开关、灯或表盘
- UI 中的 `name`、`label_hint`、`on_meaning`、`off_meaning` 要和现场标签保持一致

## 3. 首台试点模板

建议先按这 4 份模板起步，再按现场快照微调坐标和阈值：

- [pilot-a01-camera-config-patch.json](/C:/Users/Administrator/Desktop/设备机房监控系统/docs/pilot-a01-camera-config-patch.json)
- [pilot-a01-indicators.json](/C:/Users/Administrator/Desktop/设备机房监控系统/docs/pilot-a01-indicators.json)
- [pilot-a01-meters.json](/C:/Users/Administrator/Desktop/设备机房监控系统/docs/pilot-a01-meters.json)
- [pilot-a01-meters-blue-pointer.example.json](/C:/Users/Administrator/Desktop/设备机房监控系统/docs/pilot-a01-meters-blue-pointer.example.json)
- [pilot-a01-switches.json](/C:/Users/Administrator/Desktop/设备机房监控系统/docs/pilot-a01-switches.json)

推荐命名规则：

- 摄像机名称：`CAM-A01-进线柜正面`
- 场景名称：`A01进线柜`
- 柜体名称：`1号低压进线柜`
- ROI 名称：直接用现场设备名，不用 `ROI 1` 这类泛名

如果首台试点相机已经在系统中创建完成，可以先用导入脚本把模板一次性下发，再在 UI 中微调：

推荐优先使用总脚本，它会把模板 `--validate-only`、dry-run、正式下发、ROI 预览状态检查和浏览器冒烟串成一条链路，并把现场导入结果、浏览器复核结果、ROI 预览结果统一归档到 `.\logs\pilot-scene-delivery\`。输出中会包含 `template_version`、`template_hash` 和模板校验摘要，便于现场确认导入的是哪一版：

```powershell
python .\scripts\run_pilot_scene_delivery.py `
  --base-url http://127.0.0.1:8000 `
  --username admin `
  --password <现场管理员密码> `
  --camera-id <camera_id>
```

如果测试机暂未安装 Python Playwright，可以先跳过浏览器冒烟，完成模板导入与 ROI 预览状态归档：

```powershell
python .\scripts\run_pilot_scene_delivery.py `
  --base-url http://127.0.0.1:8000 `
  --username admin `
  --password <现场管理员密码> `
  --camera-id <camera_id> `
  --skip-browser-smoke
```

下面的分步命令主要用于排障或复核。

先做本地模板完整性检查，确认 JSON、ROI 数量和关键字段没有缺漏：

```powershell
python .\scripts\apply_camera_scene_template.py `
  --camera-id <camera_id> `
  --validate-only
```

如果现场表计是蓝色指针，可以把 `--meters-path` 指向蓝色指针样例，再执行校验和导入：

```powershell
python .\scripts\apply_camera_scene_template.py `
  --camera-id <camera_id> `
  --meters-path .\docs\pilot-a01-meters-blue-pointer.example.json `
  --validate-only
```

模板校验通过后，再对目标系统做 dry-run：

```powershell
python .\scripts\apply_camera_scene_template.py `
  --base-url http://127.0.0.1:8000 `
  --camera-id <camera_id> `
  --password <现场管理员密码> `
  --dry-run
```

确认输出的 `scene`、`counts` 和目标相机无误后，去掉 `--dry-run` 正式下发。
正式下发时，脚本会先自动把当前相机完整配置备份到 `.\backups\camera-scene-templates\`。如果现场已经有单独归档目录，也可以追加 `--backup-dir <path>`；如果确实不需要留底，再显式加 `--skip-backup`。

如果模板下发后需要快速撤回，可以直接用备份文件恢复：

```powershell
python .\scripts\restore_camera_scene_template_backup.py `
  --base-url http://127.0.0.1:8000 `
  --backup-path <backup_json_path> `
  --password <现场管理员密码> `
  --dry-run
```

确认输出中的 `camera_id`、`counts` 和备份路径无误后，去掉 `--dry-run` 正式回写。

如果要先做一轮完整 API 闭环演练，而不是手工分别敲导入和恢复命令，可以直接执行：

```powershell
python .\scripts\drill_camera_scene_template_roundtrip.py `
  --base-url http://127.0.0.1:8000 `
  --camera-id <camera_id> `
  --password <现场管理员密码>
```

脚本会自动完成“干跑导入 -> 正式导入 -> 干跑恢复 -> 正式恢复”，并把本次结果写到 `.\logs\camera-scene-roundtrip\` 下的 `json` 和 `md` 报告。

模板正式导入后，再跑一次浏览器冒烟，确认登录、相机详情页、仪表 ROI 和 HSV 三联输入都能正常显示：

```powershell
python .\scripts\browser_smoke_camera_scene_template.py `
  --base-url http://127.0.0.1:8000 `
  --username admin `
  --password <现场管理员密码> `
  --camera-id <camera_id> `
  --output-report .\logs\pilot-scene-delivery\browser-smoke-manual
```

如果要在测试环境从零演练“创建测试相机 -> 下发模板 -> 打开详情页”，可以使用：

```powershell
python .\scripts\browser_smoke_camera_scene_template.py `
  --base-url http://127.0.0.1:8000 `
  --username admin `
  --password <现场管理员密码> `
  --create-camera `
  --apply-template `
  --output-report .\logs\pilot-scene-delivery\browser-smoke-created
```

现场样本复核可使用脱敏 ROI 样本集先做 smoke 级回放，不依赖 AI 大模型：

```powershell
python .\scripts\replay_roi_samples.py `
  --manifest .\samples\field-roi\manifest.json `
  --output-dir .\logs\roi-sample-replay
```

样本规范见 `.\samples\field-roi\README.md`。当前样本覆盖指示灯 `on/off/blink`、仪表 `low/normal/high`、开关 `auto/manual`、积水 `dry/wet`；报告会输出每个样本的识别结果，并单独给出仪表绝对误差、满量程误差百分比、状态准确率、混淆矩阵，以及 `coverage_gaps` 提示还缺哪些挑战样本（例如反光、遮挡、低照度）。

如果现场已经拿到新的脱敏 ROI 截图，不需要手工改 `manifest.json`，可以直接复用现有样本的 ROI 配置模板导入：

```powershell
python .\scripts\append_field_roi_sample.py `
  --source-image C:\field\redacted\switch_auto_001.png `
  --sample-id switch-field-001 `
  --roi-type switch `
  --expected-state auto `
  --template-sample-id switch-selector-auto `
  --challenge-tags fixed_camera,label_nearby,field_deidentified
```

如果导入的是积水样本，再额外补 `--baseline-image <dry_baseline_png>`，把干燥基线一并纳入回放集。

如果一次拿到多张同类脱敏 ROI 图，建议直接整理成批次文件，然后执行：

```powershell
python .\scripts\append_field_roi_samples_batch.py `
  --batch-file .\samples\field-roi\field-roi-batch.example.json
```

批次文件中的每一项沿用单样本导入字段：`source_image`、`sample_id`、`roi_type`、`expected_state`、`template_sample_id`、`challenge_tags`，以及 `water_leak` 场景下的 `baseline_image`。

批量导入完成后，脚本会额外输出：

- `imported_sample_ids`
- `new_challenge_tags`
- `remaining_coverage_gaps`

建议现场把这段输出一起留档，这样能快速判断“这批新样本补到了哪些 challenge tags、还剩哪些缺口”。

### 3.1 失败时如何回滚

1. 找到总脚本输出里的 `steps.apply.backup.path`，或到本次归档目录的 `backups` 子目录取最新 `*-before-scene-template-*.json`。
2. 先干跑恢复：

```powershell
python .\scripts\restore_camera_scene_template_backup.py `
  --base-url http://127.0.0.1:8000 `
  --backup-path <backup_json_path> `
  --password <现场管理员密码> `
  --dry-run
```

3. 确认 `camera_id` 无误后去掉 `--dry-run` 正式恢复；保留本次归档目录，不要覆盖，后续按其中的 `template-validation.json`、`template-dry-run.json`、`template-apply.json`、`roi-preview-status.json` 和浏览器报告定位问题。

## 4. 建模步骤

### 4.1 场景模板

在相机详情页填写：

- `scene_name`
- `cabinet_name`
- `primary_task`
- `scene_notes`

如果这路摄像机主要看柜体状态，`primary_task` 建议设为 `cabinet-status`。

### 4.2 指示灯 ROI

先配置“运行灯”和“故障灯”两类最关键目标：

- 运行灯正常态通常为 `on`
- 故障灯正常态通常为 `off`
- 如果故障灯会闪烁，补充 `blink_meaning`

### 4.3 仪表 ROI

先只做 1 个最关键表计：

- 标定中心点
- 标定最小角度与最大角度
- 确认量程、单位、正常范围、预警范围
- 红色指针可让 `needle_hsv_lower` / `needle_hsv_upper` 保持空数组，系统会使用默认红色双区间
- 非红色指针需要在相机详情页的仪表 ROI 中填写指针 HSV；蓝色指针可先试 `needle_hsv_lower: [100, 80, 80]`、`needle_hsv_upper: [130, 255, 255]`
- 保存前先用 ROI 实时结果确认 `value` 能随指针位置变化

### 4.4 开关 ROI

先只做 1 个最关键档位开关：

- `switch_type` 推荐先用 `selector`
- `detect_mode` 推荐先用 `angle`
- `states` 里至少配置 `code`、`label`、`angle`
- `normal_state` 必须明确写出
- `label_hint` 要和现场贴标一致

## 5. 草稿试跑

配置完成后先不要直接进入正式分析，先做 ROI 草稿试跑。

建议：

- 试跑时长：90 秒
- 每次只改一类 ROI 参数
- 先看 ROI 实时结果，再决定是否保存

试跑重点：

- 指示灯是否输出正确的 `state`
- 仪表是否输出正确的 `value` 和 `display_value`
- 开关是否输出正确的 `state_label`
- 质量状态是否长期为 `normal`

## 6. 正式验收步骤

### 6.1 指示灯

每个灯至少记录 3 组状态切换：

- 正常状态
- 异常状态
- 恢复状态

记录：

- 当前状态
- 报警文案
- 是否与现场语义一致

### 6.2 仪表

至少记录 5 个读数点：

- 低位
- 正常低位
- 正常中位
- 正常高位
- 超限位

记录：

- 现场参考值
- 系统读数
- 绝对误差
- 是否触发预警或告警

### 6.3 开关

至少记录每个档位 5 次切换：

- 自动
- 手动

记录：

- 当前档位
- 正常档位
- 系统 `state_label`
- 是否误判

## 7. 取证要求

每台试点摄像机至少保留以下材料：

- 相机详情页场景模板截图
- ROI 叠框截图
- ROI 实时结果截图
- 草稿试跑结果截图
- 正式报警详情截图
- `site-acceptance-report.json`
- `site-acceptance-report.md`
- 人工记录表

## 8. 通过标准

本轮试点不要再用单一“总识别率”描述。

### 8.1 指示灯

- `state_classification_accuracy`
- `continuous_stability_runs`

### 8.2 仪表

- `mean_absolute_error`
- `full_scale_error_percent`

### 8.3 开关

- `state_classification_accuracy`
- `confusion_matrix`

## 9. 不通过时的回灌顺序

如果现场结果不稳定，按这个顺序回查：

1. 镜头角度、焦距、快照清晰度
2. 现场贴标是否清晰、是否反光
3. ROI 是否画偏
4. 指示灯 HSV 和亮度阈值
5. 仪表中心点、角度范围和指针 HSV
6. 开关 `states` 锚点角度
7. 是否误开了不需要的 `detect_types`

## 10. 试点完成后再扩展

只有在首台试点稳定后，才建议复制到下一台柜体。复制顺序建议是：

1. 同柜型、同机位
2. 同柜型、近似机位
3. 不同柜型

不要一开始就做跨柜型通用化承诺。
