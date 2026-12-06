# Phase 2 Progress: Production Activation Gate

## 本轮完成

本轮继续推进第 2 阶段中“模型注册门槛接入 release / build 阶段检查”的工作，已把正式激活约束从单纯的 registry 字段展示推进到可执行、可解释、可测试的闭环。

已完成能力：

1. 后端新增统一的视觉模型激活就绪判断，`production` 激活必须满足 `registration_gate.ready == true`。
2. `register_visual_model_package.py` 在 `--stage production --activate` 被门槛阻断时，会输出结构化 JSON，而不是只暴露异常堆栈。
3. 脚本输出新增 `activation_readiness`、`production_activation_ready`、`production_activation_block_text`，现场可以直接看到卡点。
4. 设置页模型列表新增正式激活受限说明，未达标模型的“正式”按钮仍禁用，同时显示未通过的门槛项。
5. 补充后端脚本失败路径测试、前端 formatter 测试，并通过发布包相关回归测试。

## 当前约束

- `pilot` 激活仍允许执行，用于现场试点、复核和灰度。
- `production` 激活被后端强制拦截，不能只靠前端按钮禁用。
- 门槛证据仍复用现有评测指标、现场 ROI 回放报告和样本覆盖治理报告，不新增第二套状态源。

## 验证记录

- `pytest tests/test_visual_model_registry.py -q`：通过，7 passed。
- `pytest tests/test_release_bundle.py tests/test_visual_model_registry.py -q`：通过，24 passed。
- `npm run test:unit -- modelRegistry`：通过，221 passed。
- `npm run build`：通过，并刷新 `frontend/dist/build-manifest.json`。

## 下一阶段建议

下一阶段建议继续做“正式发布前检查清单自动化”，目标是把模型门槛、配置、现场报告、回滚候选和预检结果聚合成一个发布结果，避免现场交付依赖人工逐项翻日志。

建议研发计划：

1. 新增发布前汇总脚本，例如 `scripts/verify_production_release.py`。
2. 汇总 `preflight_check.py`、视觉模型 `registration_gate`、当前 active model、ROI 回放报告、样本覆盖报告和 activation history。
3. 输出机器可读 JSON 和现场可读 Markdown。
4. 在 `build_release.ps1` 中加入该检查，默认阻断不达标的正式发布。
5. 在设置页或健康页增加“正式发布检查”入口，只读展示最新检查结果。

