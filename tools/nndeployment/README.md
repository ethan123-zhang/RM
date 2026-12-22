# tools/nndeployment

验证 SZURPVision 开源 RoboMaster 模型（[26_NNDeployment_Lib_and_Detection_Models](https://github.com/SZURPVision/26_NNDeployment_Lib_and_Detection_Models)）
的 ONNX 版本，并为 S100（Nash-e BPU）转换准备输入。**模型与视频不入库**，放在被 `.gitignore` 忽略的
`_downloads/` 下；脚本默认按该路径找，可用环境变量覆盖。

依赖：`python 3.10+`、`numpy`、`opencv-python`、`onnxruntime`、`onnx`。

| 脚本 | 作用 | 主要输出 |
| :-- | :-- | :-- |
| `run_test.py` | 从两个演示视频各抽 N 帧 → 磁盘读回 → 按仓库 C++ 后处理契约解码 → 画关键点/类别/颜色 | `out/<tag>/{armor,rune}/*.jpg`、`out/<tag>/report.json` |
| `run_extended.py` | 8 个视频统计：6 个一致性视频抽样类别分布 + `装甲板.mp4`/`符.avi` 全片命中率与耗时 | `out/extended_report.json`、`out/videos/*.jpg` |
| `prep_bpu.py` | 装甲板模型去掉首尾 `Cast`（内部为 fp16）、权重转 fp32 并与原图对拍；从 8 个视频抽 94 帧做校准集 | `bpu/*_fp32.onnx`、`bpu/calib_src/*.jpg` |

```powershell
# 上游仓库解压后的根目录（默认值见脚本；换机器时设这两个变量）
$env:NND_ROOT = "E:\RM\_downloads\NNdeployment\26_NNDeployment_Lib_and_Detection_Models-main"
$env:NND_BPU  = "E:\RM\_downloads\NNdeployment\bpu"
python tools\nndeployment\prep_bpu.py
python tools\nndeployment\run_test.py --count 10
python tools\nndeployment\run_extended.py
```

解码契约（复现自上游 `src/core/algorithm/NNdeployment`）：

- 预处理：`scale = min(480/h, 640/w)`，等比缩放后 BGR 124 居中填充；BGR→RGB、÷255、NCHW
- 装甲板 `1×21×6300`：`[0:4]` 蓝/红/白/紫、`[4:13]` 9 类、`[13:21]` 四关键点（像素坐标），
  IoU NMS 0.2，坐标 `(x-pad)/scale` 逆变换，越界丢弃
- 能量机关 `1×18×6300`：`[0:3]` 三类别、`[3:18]` 五个 `(x, y, conf)`，要求 ≥3 点 `conf>0.8`；
  中心距 NMS 100 px（大符 1/3）
