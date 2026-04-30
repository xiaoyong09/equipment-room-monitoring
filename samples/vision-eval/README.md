# 通用视觉小规模评估集

这个目录用于试点阶段快速复核通用视觉类别，不替代正式验收集。

## 类别

- `fire`: 明火或火焰风险画面。
- `smoke`: 烟雾、白烟或灰烟风险画面。
- `water`: 地面积水、漏水或反光湿区画面。
- `intrusion`: 非授权人员进入或越界画面。

## 文件

- `manifest.json`: 样本清单、类别、标注框和用途分组。
- `images/*.png`: 已脱敏或合成的 smoke 级样本图。

正式现场使用时，可以把同结构的真实脱敏截图追加进 `samples`，并用 `scripts/evaluate_visual_model.py --evaluation-set samples/vision-eval/manifest.json` 把评估集摘要写入模型评估报告和 registry。
