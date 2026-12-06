# 现场反馈问题专项修复 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 修复现场反馈中的音频交付缺依赖、Modbus 传感器建档不闭环、指示灯反光误判三类问题。

**Architecture:** 保持现有服务边界不变，在分发层补 `ffmpeg` 自动发现，在网关服务层补传感器到 `register_map` 的同步写入，在指示灯检测器中追加高光抑制条件，并全部以回归测试驱动。

**Tech Stack:** FastAPI, Python, pytest, Vue 3, Pinia, Element Plus

---

### Task 1: 音频打包链路回归

**Files:**
- Modify: `tests/test_release_bundle.py`
- Modify: `tests/test_preinstalled_release_script.py`
- Modify: `backend/core/distribution.py`

**Step 1: Write the failing test**

- 增加“未配置 `ffmpeg_path`，但系统 PATH 可解析到 `ffmpeg.exe` 时，离线包仍应复制 `ffmpeg`”测试。

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_release_bundle.py -k ffmpeg -q`

**Step 3: Write minimal implementation**

- 在分发层增加 `ffmpeg` 自动发现函数。
- 保持显式配置优先，其次尝试项目内常见路径，再尝试 `shutil.which("ffmpeg")`。

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_release_bundle.py tests/test_preinstalled_release_script.py -k ffmpeg -q`

**Step 5: Commit**

- 本轮不提交，只保留本地变更。

### Task 2: Modbus 传感器建档闭环

**Files:**
- Modify: `backend/services/gateway_service.py`
- Modify: `main.py`
- Modify: `tests/test_gateway_protocol_api.py`
- Modify: `tests/test_gateway_polling.py`
- Modify: `frontend/src/views/Sensors.vue`
- Modify: `frontend/src/stores/sensor.js`
- Modify: `frontend/src/utils/api.js`

**Step 1: Write the failing test**

- 增加 API 测试：创建绑定 `modbus-tcp` 网关的传感器并提交寄存器映射后，`gateway.protocol_config.register_map` 被同步更新。

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_gateway_protocol_api.py tests/test_gateway_polling.py -q`

**Step 3: Write minimal implementation**

- 在后端创建传感器接口中支持 `modbus_mapping`。
- 在网关服务中新增“将传感器映射写入 register_map”的方法。
- 前端在绑定 `modbus-tcp` 网关时展示映射字段。

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_gateway_protocol_api.py tests/test_gateway_polling.py -q`

**Step 5: Commit**

- 本轮不提交，只保留本地变更。

### Task 3: 指示灯反光误判回归

**Files:**
- Modify: `tests/test_indicator_detector.py`
- Modify: `backend/core/indicator_detector.py`

**Step 1: Write the failing test**

- 增加“未点亮绿色灯罩 + 白色反光斑”应判 `off` 的测试。

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_detector.py -q`

**Step 3: Write minimal implementation**

- 增加低饱和超高亮反光占比判断。
- 仅在高亮由真实彩色亮区支撑时才允许亮灯判定成立。

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_detector.py -q`

**Step 5: Commit**

- 本轮不提交，只保留本地变更。

### Task 4: 集中验证

**Files:**
- Verify only

**Step 1: Run targeted verification**

Run:

`pytest tests/test_indicator_detector.py tests/test_audio_source_service.py tests/test_release_bundle.py tests/test_preinstalled_release_script.py tests/test_delivery_readiness.py tests/test_gateway_protocol_api.py tests/test_gateway_polling.py -q`

**Step 2: Review failures**

- 若失败，只继续修根因，不做顺手重构。

**Step 3: Summarize**

- 输出“原因 -> 修改 -> 验证 -> 剩余风险”。
