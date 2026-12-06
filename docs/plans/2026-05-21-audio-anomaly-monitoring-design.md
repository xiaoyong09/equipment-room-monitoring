# 设备房声纹异常监测研发设计

## 目标

在现有本地服务器架构上增加“不同设备房声音异常报警”能力。第一阶段不追求复杂深度学习模型，而是先把现场能落地的链路跑通：音频点位配置、网络音频接入、正常基线、轻量异常评分、报警联动摄像头抓拍、测试闭环。后续再按现场样本补 AutoEncoder/ONNX 模型。

## 主方案

采用“前端低成本拾音 + 设备房内数字化 + 服务器集中分析”的方案：

- 优先复用 IPC 摄像头音频输入或 IP 网络音频编码器，统一输出 RTSP/网络音频流。
- 禁止长距离拉裸麦克风模拟线或 USB 线，避免工频干扰、衰减和掉线。
- 声纹点位作为独立领域对象 `AudioSource` 管理，不强塞到摄像头 ROI 或普通传感器里。
- 每个声纹点位绑定 `linked_camera_id`，声音报警发生时联动对应摄像头抓拍。
- 第一阶段使用轻量特征异常检测：RMS、峰值、过零率、频谱质心、低/中/高频能量比例等。
- 第二阶段在现场正常/异常样本足够后补 `Log-Mel + AutoEncoder + ONNX Runtime`。

## 数据模型

`AudioSource` 表示一个现场声纹监测点：

- `name`：点位名称，如 1 号配电柜声纹。
- `source_kind`：`ipc_audio`、`ip_audio_encoder`、`rtsp`、`file`。
- `stream_url`：RTSP 或本地测试音频源。
- `room`、`location`：机房和安装位置。
- `linked_camera_id`：报警抓拍摄像头。
- `baseline_status`：`none`、`collecting`、`ready`、`failed`。
- `baseline_profile`：正常基线统计量和阈值。
- `warning_threshold`、`critical_threshold`：异常分数阈值。
- `consecutive_seconds`：连续超限确认时间。
- `current_score`、`last_score_at`、`last_error`：运行状态。

## 报警链路

新增 `alarm_type = sound_anomaly`，`source_type = audio`。报警数据里保存：

- `audio_source_id`
- `audio_source_name`
- `anomaly_score`
- `warning_threshold`
- `critical_threshold`
- `linked_camera_id`
- `features`

告警投递、工单、Webhook、值守大屏继续复用现有流程。快照服务通过 `linked_camera_id` 从摄像头抓图，避免声音报警没有现场画面证据。

## 基线与阈值

第一阶段基线策略：

1. 现场选择一个设备正常运行时段采集样本。
2. 提取轻量音频特征，计算每个特征的均值和标准差。
3. 用特征 z-score 距离形成异常分数。
4. 初始阈值为基线分数均值加 `3σ`，严重阈值为 `5σ`。
5. 基线质量不达标时不允许启用正式报警，只允许预览评分。

动态更新策略暂不自动在线学习。后续只允许“人工确认正常样本后再更新基线”，并保留旧基线以便回滚。

## 现场配置体验

第一阶段页面/接口要让现场人员能完成：

- 新增声纹点位。
- 选择接入方式：摄像头音频口、IP 音频编码器、RTSP 流。
- 填 RTSP 地址并测试配置。
- 绑定联动摄像头。
- 上传/采集正常样本生成基线。
- 查看当前异常分数和阈值。
- 启用或暂停报警。

## 分阶段交付

### 阶段 1：研发骨架

- 音频点位模型、数据库表和 CRUD API。
- 轻量音频特征提取与基线评分工具。
- 声音异常报警类型和联动摄像头抓拍。
- 测试接口支持手工提交特征/分数触发报警。

### 阶段 2：现场可测

- 增加“声纹监测”中文测试页面。
- 增加 FFmpeg 拉流诊断和基线采集任务。
- 增加测试说明文档和安装包依赖说明。

### 阶段 3：算法增强

- 基于现场样本训练 AutoEncoder。
- 导出 ONNX 并接入 ONNX Runtime 推理。
- 增加工况基线切换：运行、停止、变频等。

## 风险控制

- 不把 WebRTC VAD 当成设备声音检测器，只用于标记人声污染。
- 不简单屏蔽 300Hz-3400Hz 全频段，避免误杀真实机械故障特征。
- 不默认使用 I2S/PDM 数字 MEMS 自研桥接板，避免现场维护复杂度过高。
- 不做无限制自动学习，防止异常声音被系统学成“正常”。
