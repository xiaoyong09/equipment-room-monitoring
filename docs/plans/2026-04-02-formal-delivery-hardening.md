# 正式交付版加固 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 把系统推进到可正式单机交付的状态，补齐生产托管、部署预检查和交付脚本。

**Architecture:** 保持 FastAPI + SQLite + Vue 单体结构不变，由后端托管前端构建产物，并新增部署检查模块供 API 和脚本复用。

**Tech Stack:** Python, FastAPI, pytest, PowerShell, Nginx, Vue 3, Vite

---

### Task 1: 增加正式交付回归测试

**Files:**
- Create: `tests/test_delivery_readiness.py`

**Step 1: Write the failing test**

- 验证 `/api/health/ready` 在模型和前端构建缺失时返回未就绪
- 验证 `/` 和 SPA 路由在存在构建产物时返回前端页面

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_delivery_readiness.py -q`

Expected: FAIL

**Step 3: Write minimal implementation**

- 实现正式交付相关的路径解析和就绪检查
- 实现根路径和 SPA 静态托管

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_delivery_readiness.py -q`

Expected: PASS

### Task 2: 增强后端健康与就绪检查

**Files:**
- Create: `backend/core/deployment.py`
- Modify: `main.py`

**Step 1: Add deployment check helpers**

- 抽离前端 dist 路径、数据库可写性、模型存在性、配置存在性检查

**Step 2: Expose readiness endpoints**

- 增强 `/api/health`
- 新增 `/api/health/ready`

**Step 3: Verify**

Run: `pytest tests/test_delivery_readiness.py -q`

Expected: PASS

### Task 3: 补正式交付脚本和配置样例

**Files:**
- Create: `scripts/preflight_check.py`
- Create: `scripts/start_backend.ps1`
- Create: `scripts/build_release.ps1`
- Create: `deploy/nginx/monitoring.conf`

**Step 1: Add scripts**

- 预检查脚本输出结构化结果并返回明确退出码
- 启动脚本以生产模式运行后端
- 构建脚本完成前端构建和交付前检查

**Step 2: Verify**

Run: `python scripts/preflight_check.py`

Expected: 能输出当前环境结果

### Task 4: 更新正式交付文档

**Files:**
- Modify: `README.md`

**Step 1: Document production path**

- 补正式交付启动方式、脚本说明和剩余限制

**Step 2: Run final verification**

Run: `pytest -q`
Run: `python scripts/preflight_check.py`
Run: `npm run lint`
Run: `npm run build`

Expected: 全部通过，或明确记录剩余风险
