# Site Acceptance Automation Design

**Goal**

把现场验收从“人工照着清单逐项点”收敛成“脚本自动跑主链路 + 报告输出 + 少量人工确认项”的交付流程。

**Recommended Approach**

采用“Python 核心 runner + PowerShell 编排器”的双层设计：

- Python 负责 HTTP、鉴权、关键 API、报告生成，这部分最适合做单元测试。
- PowerShell 负责现场编排，串联 `preflight_check.py`、WinSW 验证、恢复烟测，以及必要的 WebSocket 探测。
- 报告同时输出 JSON 和 Markdown，便于程序消费和现场留档。

**Why This Approach**

- 能最大化复用现有 Python 验证逻辑和现有 PowerShell 交付脚本。
- 把易变的现场流程留给编排脚本，把可测试的逻辑留给 Python。
- 即使缺少 WinSW、HTTPS 或真实设备，也能部分执行并明确报告哪些项是自动通过、哪些项待人工确认。

**Scope**

自动化覆盖：

- 预检
- 健康检查 / 就绪检查
- 登录与受保护 API 验证
- 根路径 / docs 验证
- WebSocket 基础连通性验证
- 可选 WinSW 验证
- 可选恢复烟测
- 报告落盘

保留为人工确认：

- 真实摄像头画面与分析结果
- 真实传感器/网关联调
- 音频设备是否实际播报
- HTTPS 证书与防火墙策略

**Output**

- `scripts/site_acceptance.py`
- `scripts/run_site_acceptance.ps1`
- `tests/test_site_acceptance.py`
- 更新后的 `docs/现场验收最短清单.md`
- 新增的现场验收报告说明文档
