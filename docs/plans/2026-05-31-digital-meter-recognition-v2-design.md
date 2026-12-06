# 数字仪表识别 V2 重构方案

## 背景

当前数字仪表识别链路已经具备以下能力：

- ROI 及数字显示窗二次裁剪配置
- 数字表 `ocr_backend` 插件化入口
- 数值范围、位数、小数点、倍率/偏移等约束校验
- 运行时稳定窗口和诊断信息输出

但现场红色 LED 数码管的识别效果仍然明显不足，主要问题集中在：

- 红色 LED 笔段粘连，列投影无法稳定分割
- 玻璃反光、残影、弱笔段导致严格查表大量拒识
- 当前默认灰度阈值路径没有充分利用颜色信息
- 当前红色 backend 为避免误报过于保守，现场可读率偏低
- 测试样本以合成图和保护性拒识为主，缺少面向现场失败模式的回放评估

结论：不建议继续在当前默认灰度七段识别路径上零散修补。应保留外围业务框架，重建数字仪表识别内核，优先重做红色 LED 路径。

## 明确目标

本次 V2 重构的目标不是“推倒整个数字表功能”，而是：

1. 保留现有前后端配置、API、运行时、告警、约束校验链路
2. 重建数字仪表识别引擎，尤其是红色 LED backend
3. 引入现场样本驱动的离线回放评估，替代主观调参
4. 在保证误报可控的前提下，显著提升现场可识别率

非目标：

- 不在第一阶段引入重型深度学习 OCR 依赖作为默认方案
- 不重做模拟指针表识别
- 不改变当前数字表的业务字段语义

## 对现状的技术判断

### 现有实现的主要短板

当前代码位于：

- [backend/core/meter_detector.py](H:/设备机房监控系统/backend/core/meter_detector.py)
- [backend/core/digital_ocr.py](H:/设备机房监控系统/backend/core/digital_ocr.py)

主要短板如下：

1. 默认路径过度依赖灰度 Otsu 阈值
2. 分割主要依赖列投影 run，处理半粘连能力弱
3. 红色 LED backend 为防止假 8/9 使用 `score > 0` 即拒绝，导致大量拒识
4. 当前识别是“单路径 + 单结果”，缺少候选分割和候选序列评分
5. 现场失败图像没有形成系统化回放数据集

### 当前架构值得保留的部分

以下能力不建议推倒：

1. `ocr_backend` 插件机制
2. 数字显示窗二次裁剪配置
3. 位数、小数点、数值范围、倍率/偏移约束
4. 运行时 `meter_stability_window` 平滑机制
5. 诊断信息和回退逻辑

结论：应重写“识别引擎”，不应重写“业务外壳”。

## 对现有建议代码的吸收与取舍

### 值得吸收的思路

1. HSV 颜色空间提取目标颜色
2. CLAHE 局部对比度增强
3. 面向粘连的分割增强
4. 模糊匹配思路，但必须带评分和约束
5. 滑动窗口时序滤波

### 不建议直接照搬的部分

1. 单段红色 HSV 范围过窄，应保留双红区间
2. `_split_digits()` 的过滤与强制切分逻辑冲突
3. 小数点检测依赖固定像素距离，缺少比例适配
4. 七段区域划分过于理想化，未考虑现场透视和发光扩散
5. 汉明距离为 1 直接认定数字，误报风险过高
6. 卡尔曼滤波不是首要方案，优先级低于字符串投票和约束回放

结论：建议吸收思路，不建议整段替换。

## V2 总体架构

新增 backend：

- `red_led_segment_field_v2`
- `dark_lcd_segment_field_v2`

可选保留：

- `opencv_digit`
- `seven_segment_field`
- `red_led_segment_field`
- `external_command`

V2 识别链路分为 6 层：

1. ROI 与显示窗裁剪
2. 图像质量分析
3. 颜色感知预处理
4. 多候选分割
5. 候选数字与候选序列评分
6. 时序稳定与结果仲裁

## 模块拆分建议

建议在 [backend/core/digital_ocr.py](H:/设备机房监控系统/backend/core/digital_ocr.py) 内先完成重构，必要时再拆分独立模块。

建议新增以下内部模块函数：

### 1. 质量分析

- `_analyze_digital_frame_quality(frame, config) -> dict`

输出：

- 亮度中位数
- 饱和度分布
- 模糊评分
- 红色占比
- 高光占比
- 低对比风险

用途：

- 诊断输出
- 动态选择预处理参数
- 决定是否直接降级或返回低置信度

### 2. 颜色感知预处理

- `_preprocess_red_led_frame_v2(frame, config) -> dict`
- `_preprocess_dark_lcd_frame_v2(frame, config) -> dict`

建议输出多张中间图：

- `mask_primary`
- `mask_relaxed`
- `binary_primary`
- `binary_relaxed`
- `enhanced_gray`

红色 LED 建议处理：

- HSV 双红区间提取
- V 通道与灰度融合
- CLAHE
- 针对发光段的闭运算
- 针对噪点和细碎反光的开运算
- 动态阈值

### 3. 多候选分割

- `_build_digit_segmentation_candidates(binary, config, metadata) -> list[dict]`

候选来源：

- 列投影分割
- 连通域聚类分割
- 已知位数等宽切分
- 大粘连块二次切分
- 小数点显式剥离后的再分割

每个候选包含：

- `digit_runs`
- `decimal_candidates`
- `segmentation_score`
- `strategy`

### 4. 单数字评分

- `_score_digit_candidate(mask, bounds, config) -> list[dict]`

不再只返回一个 digit，而是返回排序后的候选：

- `digit`
- `segment_state`
- `segment_distance`
- `fill_score`
- `shape_score`
- `confidence`

对于红色 LED：

- 允许有限模糊匹配
- 但必须保留“误报惩罚”
- 尤其对 `8/9/3/0` 的混淆需要额外惩罚项

### 5. 序列评分与约束仲裁

- `_score_sequence_candidate(candidate, config, history) -> Optional[dict]`

综合以下因素：

- 位数约束
- 小数点约束
- 数值范围约束
- 相邻位宽度和间距一致性
- 小数点位置合理性
- 与上一帧读数一致性
- 与历史稳定值偏差
- 最大跳变量约束

输出：

- `text`
- `confidence`
- `sequence_score`
- `diagnostics`

### 6. 时序稳定层

- `_select_stable_digital_reading(current_candidates, history, config) -> Optional[dict]`

建议引入两层稳定逻辑：

1. 字符串投票
2. 数值约束与跳变抑制

优先策略：

- 若高置信字符串连续出现，直接输出
- 若当前帧低置信但与历史稳定值一致，可保持上一稳定值
- 若当前结果越界或跳变过大，降级为不可读或保留上一有效值

## 红色 LED V2 的重点改造

红色 LED 是当前现场问题核心，应优先单独建设。

### 红色 LED V2 目标

1. 提升在粘连场景下的分割能力
2. 提升对弱笔段和轻微残影的容忍度
3. 保持对假 8、假 9 的抑制
4. 对小数点和末位弱段更稳

### 红色 LED V2 具体策略

1. 颜色提取优先
红色 LED 路径不再以灰度二值化为主入口，而是以红色掩膜为主。

2. 多阈值并行
同一帧生成严格版和宽松版 mask：

- 严格版：高精度，低误报
- 宽松版：更适合弱笔段恢复

后续在序列评分阶段统一选择。

3. 预估位数优先切分
若配置中已有 `digital_min_digits/digital_max_digits`，优先生成等宽切分候选，而不是完全依赖连通域。

4. 粘连数字二次切分
对超宽 run 不只按平均宽度硬切，还要参考局部投影谷值和段激活密度。

5. 模糊匹配受控放开
允许有限的 `segment_distance <= 1` 候选进入候选池，但不能直接认定，必须经过序列级仲裁。

6. 小数点单独建模
小数点不应只是“附属小连通域”，而应输出独立候选并进入序列评分。

## 数据与测试策略

### 必须新增的样本组织

建议新增目录：

- `samples/field-roi/images/digital-red-led/`
- `samples/field-roi/images/digital-dark-lcd/`
- `samples/field-roi/labels/digital-meter-readings.json`

每个样本至少记录：

- `id`
- `image`
- `expected_text`
- `expected_value`
- `roi`
- `challenge_tags`
- `polarity`
- `digit_count`

推荐 challenge tags：

- `digit_merge`
- `weak_last_digit`
- `decimal_point_attached`
- `reflection`
- `afterglow`
- `low_contrast`
- `tilted_crop`
- `unit_nearby`
- `border_interference`

### 必须新增的测试类型

1. 合成单元测试
用于验证分割与映射逻辑不退化

2. 现场样本回放测试
用于验证真实识别率

3. 安全回归测试
确保明显错误不会被放行

建议新增测试文件：

- `tests/test_digital_ocr_red_led_v2.py`
- `tests/test_digital_ocr_field_replay.py`

### 验收指标建议

第一阶段先用离线样本验收：

- 红色 LED 样本可读率显著高于当前 backend
- 明显错误值误报率不高于当前 backend
- 对既有合成测试不回退

建议定义：

- `strict_accuracy`
- `tolerant_accuracy`
- `false_accept_rate`
- `unreadable_rate`

其中最重要的是：

- 在现场失败样本上，`v2` 的 `tolerant_accuracy` 必须明显高于当前 `red_led_segment_field`

## 分阶段实施计划

### 阶段 1：并行引入 V2，不切默认

目标：

- 搭建 `red_led_segment_field_v2`
- 建立现场样本回放测试
- 输出更详细诊断信息

交付：

- 新 backend 可通过 `ocr_backend` 显式选择
- 样本评估脚本可跑
- 不影响现网默认路径

### 阶段 2：样本驱动调优

目标：

- 在现场失败样本上反复调优预处理、切分和评分
- 引入多候选序列仲裁

交付：

- V2 相比旧 backend 有明确量化优势

### 阶段 3：切换默认红色 LED 路径

目标：

- 在满足验收指标后，将数字表红色 LED 推荐 backend 切换为 `red_led_segment_field_v2`

交付：

- 前端推荐项更新
- 文档和运行手册同步

## 推荐实施顺序

建议按以下顺序推进：

1. 建立现场失败样本集与回放测试
2. 实现红色 LED V2 预处理
3. 实现多候选分割
4. 实现单数字评分与序列评分
5. 接入时序稳定层
6. 与旧 backend 做离线对比
7. 再考虑 dark LCD V2

## 最终建议

明确建议如下：

1. 不要继续在当前默认灰度七段路径上小修小补
2. 不要直接整段替换为外部建议代码
3. 保留现有业务框架，重建数字表识别内核
4. 优先实现 `red_led_segment_field_v2`
5. 用现场失败样本回放评估驱动迭代，而不是凭主观感觉调参

如果进入实现阶段，第一批代码应优先落在：

- [backend/core/digital_ocr.py](H:/设备机房监控系统/backend/core/digital_ocr.py)
- `tests/test_digital_ocr_red_led_v2.py`
- `tests/test_digital_ocr_field_replay.py`
- `samples/field-roi/images/digital-red-led/`

