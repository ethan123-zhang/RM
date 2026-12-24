# 阶段 03.07 · YOLOv8n FP32 与 S100 INT8 的 COCO 精度对照

2026-12-24 完成 03.07 的数据集级评估。S100 INT8 的 mAP50–95 从 FP32 的 **39.96%** 降至 **25.31%**，差 **−14.66 个百分点**。两端完成全部样本，输入张量逐图校验一致。开发计划未设允许降幅，实测数值用于后续精度决策。

## 样本与口径

- 本机 494 张图全部匹配 COCO val2017 官方标注。按 03.03 清单排除全部 64 张校准图，剩余 430 张全部纳入，不按预测表现筛选。校准和验证图 ID 交集为 0。验证子集含 3,291 条标注（含 crowd），有非 crowd 标注的类别 78 个。
- 复用 03.03 的通用 YOLOv8n 640 FP32 ONNX 和 O0 `nash-e` HBM。HBM 内部以 INT8 为主，含部分 INT16。FP32 使用 ONNX Runtime CPU，INT8 在 S100 BPU core 0 运行。验证集未用于重新量化。
- 同一 JPEG 输入包经 114 填边、640×640 RGB NCHW、除以 255。430/430 对 FP32 输入张量的 SHA-256 相同。复用同一后处理源码，按最高分取类别，置信度下限 0.001、逐类 NMS IoU 0.70、每图保留最多 300 框。主机与板端 OpenCV 分别为 4.13.0、4.11.0。
- 使用 `pycocotools.COCOeval` bbox 默认评估规则，`maxDets=100`，图像 ID 限定为这 430 张。指标适用于该验证子集。[COCO 检测评估口径](https://cocodataset.org/dataset/detection-eval.htm)

## 实测结果

| 指标 | FP32 CPU | S100 INT8 | 差值（S100 − FP32） |
|---|---:|---:|---:|
| mAP50–95 | 39.96% | 25.31% | −14.66 个百分点 |
| mAP50 | 54.83% | 42.93% | −11.90 个百分点 |
| AP75 | 44.40% | 26.54% | −17.86 个百分点 |

差值使用未四舍五入的数值计算。后处理输出框数为 FP32 61,836，S100 30,616。AP75 的降幅大于 AP50。

## 复验材料

- 本地备份 `_backups/s100/2026-12-24-stage03-coco-ap/` 包含图像 ID 与校准 ID 清单、官方标注、两端预测及输入哈希、COCOeval 日志、未舍入指标、脚本和 `SHA256SUMS`。用于实机复验的 JPEG 包原样保存在其中。`fixtures.npz` 实际为 JPEG ZIP，`board.npz` 实际为预测 JSON，沿用原 SFTP 脚本的文件名。
- 官方 `instances_val2017.json` 取自 COCO 2017 实例标注压缩包，SHA-256 为 `e8c7f7908f1d7278341fae127d0da654f102f11bd7b21d8aeefa635b8c810b6f`。[COCO 官方下载清单](https://github.com/cocodataset/cocodataset.github.io/blob/master/dataset/download.htm)
- 两份模型的 SHA-256 与 [03.03 验收材料](../2026-12-24-stage03-int8-ptq/README.md) 一致。样本包和 HBM 上传校验通过，板端结果回传校验通过。
