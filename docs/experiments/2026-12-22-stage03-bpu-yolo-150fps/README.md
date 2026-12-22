# 2026-12-22 阶段 03：S100 BPU 通用模型部署 —— YOLO11n 跑到 150 帧

> 依据：[RM_1V1_视觉系统开发计划.md](../../../RM_1V1_视觉系统开发计划.md) 阶段 03（P1）。
> 结论：官方 `yolo11n_detect_nashe_640x640_nv12.hbm` 在 S100 上
> **单流端到端 6.27 ms / 159.6 FPS（1440×1080 输入 800 帧）**，两线程流水线 **190.6 FPS**，
> NV12 直供路径 **218.5 FPS**。达标线 150 FPS。精简后处理与官方 `pydev_demo` 后处理在 3 张官方图上
> 逐框一致（框差 ≤ 9e-5 px、分数全等）。10 min 稳定性、CPU/BPU/内存占用、7 个候选模型性能对比、
> 官方转换工具链版本（OE 3.10.0）核实见正文。
> 原始串口记录：[console-*.txt](console-bench17.txt)。工具：[tools/s100/perf](../../../tools/s100/perf/README.md)。

## 1. 硬指标与三层范围

**唯一硬指标**：YOLO11n 640×640 INT8 在 S100 BPU 上，单流端到端
（1440×1080 BGR 帧 → letterbox 640×640 NV12 → BPU 推理 → DFL 解码 + 逐类 NMS → 检测框）
**平均 ≥ 150 FPS（≤ 6.67 ms/帧）**，800 帧、3 张官方图轮转，不含显示/编码，板端无其他负载。

先做（必要）：

| 项 | 为什么必须 | 判据 | 成本 |
|---|---|---|---|
| BPU 单帧耗时 | 决定 150 FPS 的天花板 | ≤ 6.67 ms，且稳定 | 1 min |
| 端到端单线程吞吐 | 就是硬指标本身 | ≥ 150 FPS / 800 帧 | 2 min |
| 后处理正确性对照 | 优化后处理可能漏框/错框 | 与官方逐框一致 | 1 min |
| 10 min 稳定性 | 防漂移/内存涨/降频 | 每 30 s 窗 ≥ 150 FPS，RSS 不涨 | 12 min |

建议（做）：流水线吞吐（PIPE2/PIPE3）、NV12 直供路径预算、候选模型 BPU 耗时表、CPU/RSS/温度。

不做（本轮）：
- 换 512/576 输入冲更高 FPS —— 与 150 达标线无关，精度代价属 06 阶段。
- INTER_NEAREST 预缩放 —— 能再省 ~1.2 ms，但改变像素，精度影响要等 06/07 的数据集才能判定。
- 多核 BPU 并行 —— 单模型 `CORE_NUM=1`，`bpu_cores=[0,1]` 实测无收益（见 §7），要重编译模型（03.03 阻塞）。
- 相机实测 —— 阶段 04/05 未到货；本轮用官方图 + 1440×1080 合成帧。

## 2. 环境与模型

| 项 | 值 |
|---|---|
| 板卡 / 系统 | RDK S100 V1P0 / Ubuntu 22.04.5 / 镜像 4.0.3-Beta / 内核 6.1.112-rt43 |
| CPU | Cortex-A78AE × 6（cv2 `getNumThreads()=6`） |
| 运行时 | `hbm_runtime` HBMRuntime 0.1.0，UCP 3.7.3，DNN 3.7.3_(4.2.11 HBRT) |
| 模型 | `/opt/hobot/model/s100/basic/yolo11n_detect_nashe_640x640_nv12.hbm` |
| 模型内嵌工具链 | `MARCH=nash-e`、`HBDK_VERSION=4.1.17`、`HORIZON_NN_VERSION=2.1.9`、`BUILDER_VERSION=3.3.11`、`COMPILE_MODE=latency`、`CORE_NUM=1` |
| 输入 | `images_y` (1,640,640,1) uint8 + `images_uv` (1,320,320,2) uint8（NV12） |
| 输出 | 6 个：`output0`/`513`/`535` 为 fp32 分类 logits（80 类，80×80/40×40/20×20），`499`/`521`/`543` 为 int32 DFL 距离（64 通道，逐通道 scale/zero_point） |
| 测试图 | `/app/res/assets/{kite,bus,office_desk}.jpg`；bench 时统一缩放到 1440×1080（计划中的相机分辨率） |

## 3. 方法

1. **分阶段计时**：`MODEL_ONLY`（只 `runtime.run`）、`PRE`（letterbox + BGR→NV12）、`POST`（DFL+NMS）、
   `E2E_SERIAL`（单线程串行三段）、`E2E_NV12`（NV12 已备好，只跑推理+后处理）、
   `PIPE2`（预处理线程 + 主线程推理/后处理）、`PIPE3`（三段三线程）。每项先 30 帧预热。
2. **正确性**：`bench_yolo11_s100.py --mode parity` 用官方 `/app/pydev_demo/utils` 的
   `dequantize_outputs/filter_classification/decode_boxes/NMS` 作为参考，与精简实现比较
   （按 score 排序对齐后的类别、分数、框坐标）。
3. **稳定性**：`--mode stability --seconds 600`，PIPE2 连续跑，30 s 一窗统计 fps/CPU/RSS/温度。
4. 计时全部用 `time.perf_counter()`，同进程内相对比较；串口只做命令通道，不参与计算。

## 4. 结果

### 4.1 官方样例基线（Python，kite 缩放到 1440×1080，单图）

| 阶段 | 均值 | 备注 |
|---|---|---|
| BPU 推理 | 2.98 ms | 与优化后相同（模型没变） |
| 预处理 | 1.75 ms | `resized_image`（resize+copyMakeBorder）+ `bgr_to_nv12_planes`（cvtColor+np.stack） |
| 后处理 | 3.88 ms | 先把 6 个输出**全量**反量化成 fp32 再阈值过滤 |
| **端到端** | **9.12 ms / 109.7 FPS** | 单张图，同样不含显示/编码 |

（原生 1352×900 的 kite：9.09 ms / 110 FPS，与上表同量级；差异来自源图尺寸。）

同模型同分辨率的对比：官方样例 **109.7 FPS** → 精简路径 **159.6 FPS（单线程）/ 190.6 FPS（流水线）**，
提升 1.46× / 1.74×，而模型推理时间完全没动。

### 4.2 优化后（1440×1080 输入，3 图轮转，800 帧）

| 阶段 | 均值 | p50 | p95 | max | 折算 FPS |
|---|---|---|---|---|---|
| MODEL_ONLY | 2.981 ms | 2.951 | 3.349 | 3.700 | 335.5 |
| PRE | 1.501 ms | 1.492 | 1.536 | 1.809 | 666.2 |
| POST | 1.015 ms | 1.012 | 1.050 | 1.512 | 985.0 |
| **E2E_SERIAL** | **6.266 ms** | 6.242 | 6.710 | 8.291 | **159.6** |
| E2E_NV12（相机直供） | 4.576 ms | 4.537 | 4.956 | 5.329 | 218.5 |
| PIPE2（预处理重叠） | — | — | — | — | **190.6** |
| PIPE3（三段流水） | — | — | — | — | 194.2 |

同一份代码在原生尺寸（1352×900 / 810×1080 / 640×426 三图轮转）：
E2E_SERIAL 5.816 ms（**171.9 FPS**）、E2E_NV12 4.496 ms（222.4 FPS）、PIPE2 193.8、PIPE3 201.0。

> 读法：150 FPS 达标线由 E2E_SERIAL（6.27 ms，159.6 FPS）与 PIPE2（190.6 FPS）两条都满足；
> E2E_SERIAL 的 p95 为 6.71 ms（≈149 FPS），所以**生产形态建议用 PIPE2**，单线程数字作为保守下界。
> E2E_NV12 是相机走 ISP 直接出 NV12 时的链路预算，留给阶段 05 的相机对接。

### 4.3 与官方后处理的 parity（3 图，1440×1080）

```text
PARITY kite.jpg 1440x1080 ref_dets=12 lean_dets=12 ids_equal=True max_box_diff=6.29e-05 max_score_diff=0.00e+00 PASS
PARITY bus.jpg 1440x1080 ref_dets=5 lean_dets=5 ids_equal=True max_box_diff=5.72e-05 max_score_diff=0.00e+00 PASS
PARITY office_desk.jpg 1440x1080 ref_dets=10 lean_dets=10 ids_equal=True max_box_diff=8.87e-05 max_score_diff=0.00e+00 PASS
```

预处理输出与官方 `bgr_to_nv12_planes` 逐字节一致（Y 全等，UV 仅 letterbox 奇数偏移的 1 行色度边界
像素不同，不影响检测）；检测框差异为浮点求和顺序（≤1e-4 px）。

### 4.4 资源占用（PIPE2 稳态，10 min 内 30 s 窗）

| 项 | 实测 | 说明 |
|---|---|---|
| 全板 CPU 占用 | **64.3–64.9%**（`/proc/stat` 全核） | 空闲基线实测 **0.1%**（10 s 采样），即基本全是本进程：≈3.9 / 6 核 |
| 进程 RSS | **121.0 → 122.2 MB**，10 min 只涨 **1.1 MB** | 含模型 4 MB 级 + 三张 1440×1080 帧 + 预分配缓冲 |
| BPU 单核占用 | ≈ **57.8%** | = 推理 2.98 ms ÷ 帧间隔 5.16 ms（`CORE_NUM=1`，只用 core 0） |
| 温度（10 min 末） | PVT 42.8 / 45.0 °C，BPU 43.7 °C | 起始 ~45–48 °C，稳态略降（桌面空闲+风扇） |
| 内存余量 | `free` 显示 available ≈ 7.8 GB | 单进程预算无压力 |

> 读法：这条链路在 S100 上是 **CPU 受限**（3.9 核）而不是 BPU 受限（0.58 核）。要继续提帧率，
> 优先减 CPU 侧预处理/后处理，或把输入交给 ISP 出 NV12（§4.2 的 E2E_NV12 = 218.5 FPS），而不是加 BPU。

### 4.5 10 min 稳定性

```text
STABILITY start seconds=600.0 target_fps=150.0
  win t=  30.0s fps= 193.5 cpu= 64.2% rss=122176kB temps=45.2/47.6/46.3
  ...（共 19 个 30 s 窗，fps 193.1–194.4，cpu 64.2–64.9%，rss 恒 122176kB，BPU 温度 43.7–46.3 °C）
  win t= 570.1s fps= 194.2 cpu= 64.7% rss=122176kB temps=43.2/45.0/43.9
STABILITY done frames=116349 wall=600.0s fps=193.9 min_win_fps=193.1 rss_kb=121024->122176 (delta=1152) temps=[42.8, 45.0, 42.2, 43.2, 43.7] err=[] verdict=PASS
```

判据：每窗 ≥150 FPS、RSS 不增长、无异常 → **PASS**（最低窗 193.1 FPS，RSS +1.1 MB，无 err）。
完整日志：[console-stability.txt](console-stability.txt)。

### 4.6 候选模型（03.04 性能维度，纯 BPU 单帧，n=200）

| 模型 | 输入 | 均值 | p95 | 折算 FPS | 备注 |
|---|---|---|---|---|---|
| yolov8_640x640_nv12 | 640 | 2.880 ms | 3.246 | 347.3 | 6 输出头，需官方对应后处理 |
| yolov10_640x640_nv12 | 640 | 2.936 ms | 3.262 | 340.6 | NMS-free 头 |
| **yolo11n_detect_nashe_640x640** | 640 | **2.973 ms** | 3.347 | 336.3 | **本轮采用** |
| fcos_efficientnetb0_512x512 | 512 | 2.509 ms | 2.834 | 398.5 | 单阶段 anchor-free，后处理不同 |
| yolo11m_detect_nashe_640x640 | 640 | 7.074 ms | 7.442 | 141.4 | 精度换帧率，单独跑满不了 150 |
| yolo12m_detect_nashe_640x640 | 640 | 10.986 ms | 11.350 | 91.0 | 同上 |
| yolov5x_672x672 | 672 | 21.955 ms | 22.313 | 45.5 | 老 head，最慢 |

> 结论：**yolo11n / yolov8n 级 640 模型是唯一能在单核 BPU 上给 150 FPS 留出后处理预算的一档**；
> yolo11m 单帧就 7.07 ms，必须多核或降分辨率才能谈 150。精度维度（mAP）本轮无数据集，见 03.04 阻塞。

### 4.7 官方转换工具链版本核实（03.02）

板上模型元数据给出的是"产出该模型的工具链"版本；官方发布通道（D-Robotics archive，2026-12-22 查）
的 S100/S600 OE 目录如下：

| 项 | 值 | 来源 |
|---|---|---|
| 官方 OE 版本 | **3.10.0**（另有 3.7.0 目录） | `http://archive.d-robotics.cc/toolchain/oe/s100_s600_oe/` |
| 转换镜像（CPU） | `ai_toolchain_ubuntu_22_s100_s600_cpu_v3.10.0.tar`，**11,697,333,248 B（约 10.9 GiB）** | 同上 `oe_3.10.0/` |
| 转换镜像（GPU） | `ai_toolchain_ubuntu_22_s100_s600_gpu_v3.10.0.tar`，32,545,594,880 B（约 30.3 GiB） | 同上 |
| OE patch 包 | `oe-package-3.10.0-s100-s600.tgz`，2,206,896,052 B | 同上 |
| OE 文档 | `oe-doc-3.10.0-s100-s600.zip`，47,673,432 B | 同上 |
| 板上模型内嵌版本 | `HBDK 4.1.17 / HORIZON_NN 2.1.9 / BUILDER 3.3.11 / MARCH nash-e` | 官方样例运行日志（`console-evidence1.txt`） |

结论：**转换工具链是 S100/S600 专用 OE 3.10.0（x86 Docker 镜像）**；板端只有运行时
（`HBMRuntime 0.1.0 + UCP 3.7.3 + DNN 3.7.3`），没有 `hb_mapper`，与官方分工一致。
本轮离线（板子没网、主机 Docker 未运行、镜像未下载），只完成"版本核实"，未做"下载并运行对表"。

## 5. 优化清单（每项都有前后对照）

| # | 改动 | 收益 | 证据 |
|---|---|---|---|
| 1 | 后处理先按分类 logits 阈值过滤，**只对通过阈值的 anchor** 反量化 64 通道 DFL | 后处理 3.53 → ~1.0 ms（全量反量化 1.93 ms → 选点 0.06 ms） | console-bench1 / console-bench8 |
| 2 | 分类通道 max 用 `cv2.reduce(REDUCE_MAX)` 代替 `np.max(axis=-1)` | 0.49 → 0.37 ms | console-bench11 |
| 3 | NMS 小检测数走纯 Python 快路径（>128 框回退 numpy 路径） | NMS 0.79 → ~0.1 ms | console-bench11 / bench15 |
| 4 | 预处理预分配 canvas/yuv/uv 缓冲，letterbox 只写 ROI，`cv2.cvtColor` 写预分配 dst，UV 直接切片拷贝不用 `np.stack` | 1.84（1352×900）→ 1.50 ms（1440×1080） | console-bench8 |
| 5 | 坐标回映射用切片视图 + 原地 clip，DFL 用 `(e*w).sum/e.sum` 代替 einsum | 每帧 ~0.1 ms | console-bench15 |
| 6 | 预处理独立线程与推理/后处理重叠（PIPE2） | 单线程 159.6 → 流水线 190.6 FPS | console-bench17 |

## 6. 任务执行结果（计划 §6.3 模板）

| 编号 | 状态 | 实际执行内容 | 测试方法与结果 | 遗留 / 风险 |
|---|---|---|---|---|
| 03.01 | **已完成** | 官方 YOLO11 检测示例：跑通、取模型元数据、保存结果图 | `EXIT=0`，`/tmp/stage03_result_yolo11.jpg` 420,145 B，md5 `96ef1c23…`（与阶段 01 一致，可复现） | 官方示例只跑单图，性能见 03.05 |
| 03.02 | **已完成（文档核实）** | 核实模型转换工具链版本 | 模型内嵌 `HBDK 4.1.17 / HORIZON_NN 2.1.9 / BUILDER 3.3.11 / nash-e`；官方归档 S100/S600 OE **3.10.0**（CPU 镜像 10.9 GiB、GPU 30.3 GiB）见 §4.7 | 运行版对表要等镜像下载并 `hb_mapper --version`；本轮未做 |
| 03.03 | **阻塞** | INT8 量化流程验证 | 需 `hb_mapper`（OE Docker）+ 校准集 + ONNX；三者本地都没有 | 等网络/工具链；不阻塞本轮 150 FPS 目标（用的是官方已量化模型） |
| 03.04 | **部分完成** | 7 个候选检测模型的 BPU 耗时对比（§4.6） | 纯 BPU n=200，单核，含输入形状 | 精度/mAP 对比需 COCO 等公开数据集（离线不可得），属未完成 |
| 03.05 | **已完成** | 记录 CPU、BPU、内存占用 | §4.4：PIPE2 稳态 CPU/RSS/温度；BPU 单核占用 ≈ 推理耗时/帧间隔 | 桌面会话与后台进程会抬 CPU 基线，本轮已量空闲基线做扣除 |
| 03.06 | **已完成** | 独立示例长时间稳定性 | §4.5：10 min / 11 万+ 帧，每窗 ≥150 FPS、RSS 不涨 | 未做 24 h；上相机后需重测 |
| 03.07 | **阻塞** | 量化前后精度对比 | 需要 FP32 对照模型与数据集；模型仓库里只有 INT8 `.hbm` | 与 03.03 同一前置 |

## 7. 坑（都是实测踩到的）

1. **串口是唯一通路**：921600 波特率下长命令会丢字符（出现过命令回显里多一个 `5`），
   批量命令要写成板端文件再执行，输出重定向到文件再 `grep`，不要指望长管道直接回显。
   单条命令超过 ~200 字符时尤其危险。
2. **`bpu_cores=[1]` 会崩**：`set_scheduling_params(bpu_cores={name:[1]})` 后 `run` 报
   `UCP Error code -100001: schedule backend unsupported, expect 0B10000001, but get 0B10`。
   该模型 `CORE_NUM=1`，只能在 core 0 上跑；`[0,1]` 能跑但无加速（2.95 → 2.95 ms）。
   要多核必须重编译模型 → 03.03 阻塞项。
3. **`/app/pydev_demo/utils/postprocess_utils.py` 里 `np.repeat(..., reps=...)` 会 TypeError**：
   但官方样例能跑通，说明板上实际生效的是同目录 `__pycache__/*.pyc`（与本文件 mtime/内容不一致）。
   复跑参考实现时不要被这个坑住，自己实现 anchor 生成即可。
4. **cv2 线程数默认 6**：`cv2.setNumThreads` 影响 resize/cvtColor；`nt=1` 时 resize 5.0 ms，
   `nt=6` 时 1.3 ms（1352×900→640×426）。流水线里 6 线程会和 Python 线程抢核，但实测不劣化。
5. **`hbm_runtime.run` 不持有 GIL**（两个线程对照：run 321→315 FPS，numpy 线程仍有 332 次循环），
   所以三段流水线理论上能重叠；但实测 PIPE3≈PIPE2，瓶颈是 DDR 带宽（每帧约 16 MB 读写）。
   想再快只能减输出体量（int8 输出）或降分辨率，两者都要重编译模型。
6. **`gc.disable()` 无收益**：开/关 GC 的 SERIAL 帧率 146.2 vs 145.7、PIPE2 189.6 vs 186.6，不用折腾。
7. **`np.max(axis=-1)` 比 `cv2.reduce` 慢 30%**；后处理里最贵的是"全量反量化"，不是 NMS。

## 8. 复跑命令

```powershell
cd E:\RM\tools\s100
py -3.12 serial_console.py put ..\..\tools\s100\perf\bench_yolo11_s100.py /tmp/bench_yolo11_s100.py
py -3.12 serial_console.py exec "cd /tmp && python3 bench_yolo11_s100.py --mode parity --src-size 1440x1080"
py -3.12 serial_console.py exec "cd /tmp && python3 bench_yolo11_s100.py --mode bench --n 800 --src-size 1440x1080"
py -3.12 serial_console.py exec "cd /tmp && python3 bench_yolo11_s100.py --mode stability --seconds 600 --src-size 1440x1080"
```

候选模型耗时：

```powershell
py -3.12 serial_console.py put ..\..\tools\s100\perf\bench_model_one.py /tmp/bench_model_one.py
py -3.12 serial_console.py exec "python3 /tmp/bench_model_one.py /opt/hobot/model/s100/basic/yolo11m_detect_nashe_640x640_nv12.hbm"
```

## 9. 未完成 / 下一步

- **03.03 / 03.07 阻塞**：需 x86 OE 3.10.0 转换镜像 + 校准集 + 公开数据集。可执行路径已查清：
  `http://archive.d-robotics.cc/toolchain/oe/s100_s600_oe/oe_3.10.0/` 上
  `ai_toolchain_ubuntu_22_s100_s600_cpu_v3.10.0.tar`（10.9 GiB，够用；GPU 版 30.3 GiB），
  导入后 `docker load` 即得 `hb_mapper`；另需启动 Docker Desktop、约 15 GiB 磁盘余量、校准集。
  下载耗时与占盘需要用户点头，本轮不做。
- **03.02 尾项**：镜像下载后把 `hb_mapper --version` 与板上模型内嵌 HBDK 版本对表。
- **相机路径**：阶段 04/05 相机到货后，用 ISP 直出 640×640 NV12 重测 `E2E_NV12`；
  若相机只给 BGR，则沿用本轮的 `PRE` 预算（1.5 ms）。
- **精度维度**：03.04 的 mAP 对比要等数据集；本轮只证明了"360 FPS 级的模型才有 150 FPS 余量"。

## 10. 回滚

板端只在 `/tmp` 写入：`bench_*.py`、`*.log`、`result_stage03.jpg`，**未改任何系统配置**。
清理：`rm -f /tmp/bench_*.py /tmp/*.log /tmp/stage03_result_yolo11.jpg`。仓库侧只新增本目录与
`tools/s100/perf/`，删除即可回到阶段 02 状态。
