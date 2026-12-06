# Copilot Execute 落库保护方案设计

## 背景

设备机房监控系统已经新增 Copilot dry-run 能力：

- `POST /api/copilot/parse`：自然语言解析并生成 ROI 配置预案。
- `POST /api/copilot/execute`：当前阶段只允许 `dry_run=true`。

阶段 3 的目标是开放受控落库能力，把 Copilot 生成的配置写入现有摄像机 ROI 配置：

- `meters`
- `indicators`
- `switches`
- `alarm_rules`

本设计是阶段 3 前置工作，只定义写入保护方案，不直接开放真实写入。

## 目标

1. 让 Copilot 可以把自然语言生成的 ROI 配置安全写入系统。
2. 写入必须复用现有摄像机、ROI、报警规则和 runtime sync 链路。
3. 默认不覆盖已有 ROI 和规则。
4. 每次写入前必须有 dry-run 预览。
5. 每次真实写入必须有明确的幂等键、变更摘要和回滚快照。
6. 写入失败不能破坏原有摄像机配置。

## 非目标

阶段 3 不做以下事项：

- 不训练新模型。
- 不自动精准框选 ROI。
- 不接入外部大模型依赖作为强制条件。
- 不新增独立设备资产表。
- 不替代现有 `CameraDetail.vue` 手动 ROI 配置能力。
- 不把 VisionOS Enterprise 的 Node 原型代码复制进本项目。

## 写入边界

Copilot execute 只能写入单个摄像机的以下字段：

```text
camera.rois
camera.indicators
camera.meters
camera.switches
```

禁止写入：

```text
cameras.id
cameras.rtsp_url
cameras.username
cameras.password
sensors/*
alarms/*
work_orders/*
config/system.json
data/*
logs/*
```

真实写入完成后只允许调用现有：

```text
camera_service.update_camera(camera)
camera_service.sync_runtime_config(camera.id)
```

## API 行为设计

### POST /api/copilot/execute

请求示例：

```json
{
  "message": "帮我监测配电房温度表，超过 35 度报警",
  "camera_id": "cam-001",
  "dry_run": false,
  "confirm_apply": true,
  "apply_token": "from-previous-dry-run",
  "mode": "append_only",
  "replace_existing": false
}
```

字段说明：

| 字段 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `message` | 是 | 无 | 用户自然语言指令 |
| `camera_id` | 建议 | 空 | 目标摄像机，不传时只能生成候选计划 |
| `dry_run` | 否 | `true` | 是否只预览 |
| `confirm_apply` | 写入时必填 | `false` | 真实写入确认开关 |
| `apply_token` | 写入时必填 | 无 | dry-run 返回的执行令牌 |
| `mode` | 否 | `append_only` | 写入模式 |
| `replace_existing` | 否 | `false` | 是否允许覆盖已有规则 |

### 写入模式

第一版只建议支持：

```text
append_only
```

含义：

- 新 ROI ID 不存在时，追加新 ROI 配置。
- ROI ID 已存在时，不覆盖 ROI 几何和识别参数。
- 如果同名或同 ID 规则已存在，默认跳过。
- 如需覆盖，必须显式 `replace_existing=true`，并在 dry-run 中列出覆盖项。

暂缓支持：

```text
replace_roi
merge_rules
delete_then_create
```

原因是这些模式更容易误伤现场已有配置。

## Dry-run 到 Execute 的双阶段确认

### 第一步：dry-run

dry-run 返回：

```json
{
  "schema_version": "copilot.roi.v1",
  "dry_run": true,
  "will_write": false,
  "apply_token": "sha256...",
  "plan": {
    "status": "ready",
    "target_camera": {},
    "payload": {},
    "operations": [],
    "warnings": [],
    "missing_inputs": []
  },
  "diff_preview": {
    "append": [],
    "skip": [],
    "replace": [],
    "conflicts": []
  }
}
```

### 第二步：execute

真实写入必须满足：

1. `dry_run=false`
2. `confirm_apply=true`
3. `camera_id` 明确存在
4. `apply_token` 与同一 message、camera_id、payload 匹配
5. `plan.status == "ready"`
6. 没有阻断级 conflicts

不满足时返回 400，不写入。

## Apply Token 设计

`apply_token` 用于防止用户修改了自然语言、摄像机或计划后误执行旧计划。

推荐生成规则：

```text
sha256(schema_version + message + camera_id + normalized_plan_payload)
```

注意：

- token 不需要持久化。
- execute 时重新 parse/build plan，再计算 token。
- token 不一致则拒绝写入。

## Diff Preview 设计

execute 前必须生成变更预览：

```json
{
  "append": [
    {
      "collection": "meters",
      "id": "copilot-meter-xxx",
      "name": "温度表",
      "reason": "new_roi"
    }
  ],
  "skip": [
    {
      "collection": "indicators",
      "id": "fault-light",
      "reason": "active_rule_exists"
    }
  ],
  "replace": [],
  "conflicts": []
}
```

阻断级冲突：

- 摄像机不存在。
- ROI 坐标非法。
- ROI 类型无法识别。
- 指令缺少必要阈值或目标状态。
- `replace_existing=false` 但存在同 ID 不同类型 ROI。
- `apply_token` 不匹配。

非阻断警告：

- 未指定摄像机，系统选择候选摄像机。
- ROI 坐标使用默认占位值。
- 指示灯 HSV 使用默认值，需要现场校准。
- 数字表 OCR 使用默认 backend，需要现场验证。

## 回滚快照

真实写入前必须在内存中保存原始配置快照：

```json
{
  "camera_id": "cam-001",
  "before": {
    "rois": [],
    "indicators": [],
    "meters": [],
    "switches": []
  },
  "after": {
    "rois": [],
    "indicators": [],
    "meters": [],
    "switches": []
  }
}
```

写入流程：

1. 读取摄像机。
2. 构建 `before` 快照。
3. 在内存副本上应用变更。
4. 校验内存副本。
5. 调用 `camera_service.update_camera(camera)`。
6. 调用 `camera_service.sync_runtime_config(camera.id)`。
7. 返回 `applied_changes` 和 `rollback_snapshot` 摘要。

如果第 5 或第 6 步失败：

- 捕获异常。
- 尝试用 `before` 快照恢复。
- 返回 500 和 `rollback_attempted=true`。

## 数据合并策略

### CameraROI

每个 `meter / indicator / switch` 写入时都要同步维护 `camera.rois`。

规则：

- 新增仪表时追加 `CameraROI(type="meter")`。
- 新增指示灯时追加 `CameraROI(type="indicator")`。
- 新增开关时追加 `CameraROI(type="switch")`。
- ROI ID 已存在但类型不同：阻断。
- ROI ID 已存在且类型相同：默认不更新几何。

### CameraMeter

允许追加字段：

- `threshold_min`
- `threshold_max`
- `unit`
- `meter_type`
- `ocr_enabled`
- `alarm_rules`

默认不覆盖：

- `x / y / width / height`
- `center_x / center_y`
- `angle_min / angle_max`
- `needle_hsv_lower / needle_hsv_upper`
- `ocr_backend`
- `digital_*` 校准参数

### CameraIndicator

允许追加字段：

- `normal_state`
- `alarm_rules`
- `on_meaning`
- `off_meaning`

默认不覆盖：

- `x / y / width / height`
- `hsv_lower / hsv_upper`
- `brightness_min`

### CameraSwitch

允许追加字段：

- `normal_state`
- `alarm_rules`
- `states` 仅在新建 ROI 时写入

默认不覆盖：

- `x / y / width / height`
- `center_x / center_y`
- `detect_mode`
- `states` 已存在配置

## 幂等策略

Copilot 生成的 ID 使用稳定算法：

```text
copilot-{type}-{hash(camera_id + message)}
```

好处：

- 同一句话重复 dry-run 得到同一计划。
- 同一句话重复 execute 不会重复追加多个 ROI。
- 后续可以基于同一 ID 提示“已存在，是否追加规则”。

## 审计信息

每次真实写入建议返回：

```json
{
  "applied": true,
  "dry_run": false,
  "camera_id": "cam-001",
  "applied_changes": [],
  "skipped_changes": [],
  "runtime_sync": {},
  "rollback_snapshot_id": "local-response-only",
  "operator": "session-user-or-system",
  "source": "copilot_execute"
}
```

阶段 3 可先不新增审计表；如果要长期追踪，再考虑新增 `operation_logs` 或复用既有诊断历史。

## 后端实现建议

新增或扩展模块：

```text
backend/copilot/
  diff_builder.py
  apply_service.py
  safety.py
```

职责：

- `diff_builder.py`：比较计划与当前摄像机配置。
- `safety.py`：校验 token、冲突、坐标、必填字段。
- `apply_service.py`：只负责内存合并、保存、runtime sync、失败恢复。

现有模块保持：

```text
intent_parser.py
plan_builder.py
execution_service.py
```

`execution_service.py` 在阶段 3 中只做编排，不直接写复杂合并逻辑。

## 测试计划

### 单元测试

新增：

```text
tests/test_copilot_execute_safety.py
```

覆盖：

- dry-run 返回 apply_token。
- token 不匹配时拒绝写入。
- `dry_run=false` 但 `confirm_apply=false` 拒绝写入。
- 摄像机不存在拒绝写入。
- 同 ID 不同类型 ROI 阻断。
- 同 ID 同类型 ROI 默认跳过。
- `replace_existing=false` 不覆盖已有规则。
- 追加新 meter 时同步追加 `camera.rois`。
- 写入失败时尝试恢复 before 快照。

### API 测试

覆盖：

- 仪表越限指令可落库为 `meters + alarm_rules`。
- 指示灯状态指令可落库为 `indicators + alarm_rules`。
- 开关状态指令可落库为 `switches + alarm_rules`。
- 二次执行同一指令不会重复创建 ROI。
- execute 后 `GET /api/cameras/{camera_id}` 可看到新增配置。
- execute 后返回 `runtime_sync`。

### 回归测试

至少运行：

```text
tests/test_copilot_dry_run_api.py
tests/test_indicator_meter_api.py
tests/test_roi_alarm_rules.py
tests/test_camera_roi_preview.py
tests/test_camera_service.py
```

## 验收标准

阶段 3 完成后必须满足：

- Copilot execute 默认仍是 dry-run。
- 真实写入必须显式确认。
- 写入前后有 diff。
- 写入后能在摄像机详情中看到新增 ROI 配置。
- 不覆盖已有现场校准参数。
- 重复执行同一指令不会重复创建。
- 非 dry-run 写入失败时不破坏原配置。
- 原有手动 ROI 配置页面继续可用。

## 推荐实施顺序

1. 增加 `apply_token` 与 `diff_preview`，仍不落库。
2. 增加 `diff_builder.py` 和单元测试。
3. 增加 `apply_service.py`，但只在测试中调用。
4. 开放 `dry_run=false + confirm_apply=true` 的真实写入。
5. 增加前端确认弹窗。
6. 扩展更多自然语言模板。

## 当前下一步

建议下一步只做第 1 项：

- dry-run 响应增加 `apply_token`。
- dry-run 响应增加 `diff_preview`。
- execute 仍保持不落库。

这样可以继续降低风险，并为正式落库打好接口基础。

