# S100 BPU 端到端性能工具（阶段 03）

在 S100 板上测 YOLO11n 640×640 INT8 的推理链路吞吐。只读运行，不改板端配置。

| 脚本 | 用途 |
|---|---|
| `bench_yolo11_s100.py` | 官方模型的分阶段计时 + 端到端吞吐 + 10 min 稳定性；与官方后处理做逐框 parity |
| `bench_model_one.py` | 单个 `.hbm` 的纯 BPU 推理耗时（候选模型对比） |

前置：板上已有 `/opt/hobot/model/s100/basic/*.hbm` 与 `/app/pydev_demo`。脚本放板端 `/tmp` 跑，
不依赖 ROS。

## 1. 上传与运行

```powershell
cd E:\RM\tools\s100
py -3.12 serial_console.py put ..\..\tools\s100\perf\bench_yolo11_s100.py /tmp/bench_yolo11_s100.py
py -3.12 serial_console.py put ..\..\tools\s100\perf\bench_model_one.py /tmp/bench_model_one.py
# 板端
py -3.12 serial_console.py exec "cd /tmp && python3 bench_yolo11_s100.py --mode parity --src-size 1440x1080"
py -3.12 serial_console.py exec "cd /tmp && python3 bench_yolo11_s100.py --mode bench --n 800 --src-size 1440x1080"
```

`--src-size 1440x1080` 是计划中的工业相机分辨率（MV-CS016-10UC）；`native` 则用三张官方图的原尺寸。

## 2. 三个模式

- `--mode parity`：精简后处理 vs `/app/pydev_demo/utils` 官方后处理，逐图比较检测框（按 score 排序后
  对齐）、类别和分数。判据：id 全等、框差 < 1e-2 px、分数差 < 1e-5。
- `--mode bench`：输出 `MODEL_ONLY`（BPU）、`PRE`（letterbox+NV12）、`POST`（DFL+NMS）、
  `E2E_SERIAL`（单线程全链路）、`E2E_NV12`（NV12 已备好的相机/ISP 路径）、`PIPE2`/`PIPE3`（流水线）。
- `--mode stability --seconds 600`：PIPE2 连跑，30 s 一窗打印 fps/CPU/RSS/温度，末行给 PASS/FAIL
  （判据：每窗 fps ≥ 150、RSS 不涨、无异常）。

## 3. 2026-12-22 实测（4.0.3-Beta / HBDK 4.1.17 / yolo11n 640）

1440×1080 输入、3 张官方图轮转、800 帧：

| 项 | 均值 | 说明 |
|---|---|---|
| MODEL_ONLY | 2.98 ms（335 FPS） | BPU 单核，官方模型 7 输出头 |
| PRE | 1.50 ms | 1440×1080 → letterbox 640×480 → NV12 |
| POST | 1.02 ms | 只对过阈 anchor 做 DFL/反量化 + 轻量 NMS |
| E2E_SERIAL | 6.27 ms（**159.6 FPS**） | 单线程全链路 |
| E2E_NV12 | 4.58 ms（218.5 FPS） | 相机/ISP 直接给 NV12 时的链路预算 |
| PIPE2 | **190.6 FPS** | 预处理线程 + 主线程推理/后处理 |

与官方 Python 样例（同模型，1352×900）：官方后处理 3.53 ms、端到端 110 FPS；本工具的瓶颈是
BPU 2.98 ms，后处理降到 1.02 ms。详见
[docs/experiments/2026-12-22-stage03-bpu-yolo-150fps](../../../docs/experiments/2026-12-22-stage03-bpu-yolo-150fps/README.md)。
