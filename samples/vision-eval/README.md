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
- `images/field/*.png`: 从现场或现场 ROI 样本导入后的脱敏验证图。

当前内置 `field_water_wet_001` 来自已脱敏的现场 ROI 水浸样本，可作为导入流程样例；现场拿到真实火灾、烟雾、入侵脱敏图后按同样命令追加。

## 追加现场脱敏截图

```powershell
python scripts/append_vision_eval_sample.py `
  --source-image C:\field\redacted\water_001.png `
  --sample-id field_water_001 `
  --label water `
  --split validation `
  --bbox 10,40,80,20
```

脚本会重新编码 PNG、限制长边尺寸、轻度模糊并移除源文件元数据，然后更新 `manifest.json`。

正式现场使用时，可以把同结构的真实脱敏截图追加进 `samples`，并用 `scripts/evaluate_visual_model.py --evaluation-set samples/vision-eval/manifest.json` 把评估集摘要写入模型评估报告和 registry。

## 登记模型产物包

推荐把一次训练/评估产物整理成如下结构：

```text
fire-smoke-water-v3/
  weights/best.pt
  labels.json
  evaluation/metrics.json
  evaluation/report.md
```

然后一次性登记为试点或正式模型：

```powershell
python scripts/register_visual_model_package.py `
  --package-root C:\models\fire-smoke-water-v3 `
  --model-name fire-smoke-water-v3 `
  --stage pilot `
  --registry-root assets\models\registry `
  --activate
```

登记后，系统设置页会显示模型文件、标签、指标、评估报告和训练输出目录；如使用 `--activate`，会同步进入当前模型并保留回滚历史。
