# 试点部署加固 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将系统提升为单机可部署的试点版本，修复关键闭环和交付阻塞项。

**Architecture:** 保持当前 FastAPI + SQLite + Vue 单体结构不变，在后端补齐报警事件总线和启动状态诊断，在前端切换为真实数据展示，并通过最小化测试锁住核心回归风险。

**Tech Stack:** Python, FastAPI, SQLite, pytest, Vue 3, Pinia, Vite, Element Plus

---

### Task 1: 建立后端回归测试骨架

**Files:**
- Create: `tests/conftest.py`
- Create: `tests/test_alarm_flow.py`
- Modify: `requirements.txt`

**Step 1: Write the failing test**

- 编写测试验证以下行为：
  - 传感器超阈值上报后返回 200 且创建 `pending` 报警。
  - 报警创建后能通过 WebSocket 接收到 `alarm_created` 事件。

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_alarm_flow.py -q`

Expected: FAIL，表现为报警类型错误或 WebSocket 未收到预期事件。

**Step 3: Write minimal implementation**

- 增加测试用 app/client 辅助。
- 引入项目测试依赖，确保测试环境能运行。

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_alarm_flow.py -q`

Expected: PASS

### Task 2: 修复报警创建与事件广播

**Files:**
- Modify: `backend/models/alarm.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `main.py`

**Step 1: Write the failing test**

- 为不同传感器类型映射到合法报警枚举。
- 为报警事件创建、更新、解决、关闭、忽略增加统一广播结构。

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_alarm_flow.py -q`

Expected: FAIL，问题集中在非法枚举和事件未广播。

**Step 3: Write minimal implementation**

- 修复 `create_sensor_alarm` 的类型映射。
- 为报警服务增加订阅后广播回调。
- 启动时注册订阅，向 `/ws` 推送报警事件。

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_alarm_flow.py -q`

Expected: PASS

### Task 3: 修复摄像头分析假启动

**Files:**
- Modify: `backend/core/video_processor.py`
- Modify: `backend/services/camera_service.py`
- Create: `tests/test_camera_service.py`

**Step 1: Write the failing test**

- 测试模型加载失败或处理器未真正就绪时，`start_analysis` 返回失败且摄像头状态不为 `analyzing`。

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_camera_service.py -q`

Expected: FAIL，当前实现会把失败场景写成成功。

**Step 3: Write minimal implementation**

- 让处理器暴露模型与连接诊断状态。
- 在 `CameraService.start_analysis` 中依据真实启动结果写回状态。

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_camera_service.py -q`

Expected: PASS

### Task 4: 切换前端到真实数据与可执行质量门禁

**Files:**
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/views/Dashboard.vue`
- Modify: `frontend/src/views/Alarms.vue`
- Modify: `frontend/src/stores/alarm.js`
- Modify: `frontend/package.json`
- Create: `frontend/.gitignore`

**Step 1: Write the failing verification target**

- 前端 lint 需能执行。
- Dashboard 不再显示硬编码趋势数据。
- 报警总数和实时角标来自真实接口和 WebSocket。

**Step 2: Run verification to verify it fails**

Run: `npm run lint`

Expected: FAIL，当前缺少 `frontend/.gitignore` 且存在演示态逻辑。

**Step 3: Write minimal implementation**

- 新增前端 `.gitignore`。
- 调整报警 store 和页面使用真实总数。
- Dashboard 加载真实传感器历史，无数据则展示空态。

**Step 4: Run verification to verify it passes**

Run: `npm run lint`

Expected: PASS

### Task 5: 补齐试点部署资料与最终验证

**Files:**
- Modify: `README.md`
- Modify: `requirements.txt`

**Step 1: Write the failing verification target**

- 明确 Python/Node 版本。
- 说明 Windows 单机启动步骤与已知限制。
- 修复 `requirements.txt` 编码与依赖可安装性。

**Step 2: Run verification to verify current issues**

Run: `python -m pip install -r requirements.txt`

Expected: 当前失败或存在兼容性问题。

**Step 3: Write minimal implementation**

- 将依赖文件改为 UTF-8、补齐测试依赖。
- 在 README 中增加试点部署说明和验证命令。

**Step 4: Run full verification**

Run: `pytest -q`
Run: `npm run lint`
Run: `npm run build`
Run: `python -m pip install -r requirements.txt`

Expected: 全部通过，或明确记录剩余环境限制。
