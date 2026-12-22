# SZURPVision 开源装甲板/能量机关模型：下载、ONNX 验证与 BPU 转换准备

日期：2026-12-22 · 状态：**验证完成 / BPU 转换阻塞（缺 OE 3.10.0 镜像）**
· 提交：`628c770`（`main`，已推送）

## 1. 目标

把 [SZURPVision/26_NNDeployment_Lib_and_Detection_Models](https://github.com/SZURPVision/26_NNDeployment_Lib_and_Detection_Models)
（RoboMaster 2026 赛季视觉模型统一部署库）里的模型拿到本地，验证是否可用，
并为 S100（Nash-e BPU）部署准备 `.hbm` 转换的输入。

## 2. 环境与分支

| 项 | 值 |
| :-- | :-- |
| 仓库 | `E:/RM`，`origin = https://github.com/ethan123-zhang/RM_Vision.git`，`main` |
| 本轮起点 | `b9a3567`（阶段 03 03.02 工具链版本核实） |
| 本机 | Windows，Python 3.10.1，`numpy 2.2.6` / `opencv 4.13.0` / `onnxruntime 1.23.2`（CPU）/ `onnx 1.22.0`；无 `openvino` |
| 板端 | S100 本轮**未操作**；USB 串口 CH340 在（COM27/COM28），Docker Desktop 已装（29.6.2）但未运行 |
| 网络 | DSH 终端走策略代理 `127.0.0.1:6605`，**白名单模式**：GitHub / 百度 / pypi / `archive.d-robotics.cc` 一律 403 |

模型与视频实体放在 `E:\RM\_downloads\NNdeployment\`（`_downloads/` 已被 `.gitignore` 忽略，不入库）。

## 3. 素材与模型清单

上游仓库 zip 由用户手动下载（462 MB）后解压，88 个文件 / 492 MB：

| 模型 | 格式 | 大小 | 契约（输入 → 输出） | 本轮验证 |
| :-- | :-- | --: | :-- | :-- |
| `Infantry-v8n-fp16-20260726-D1.8w-B16` | ONNX | 6,429,469 B<br>`sha256 8b735d0e68faf330…` | `1×3×480×640` → `1×21×6300` | ✅ 可用 |
| `Rune-v8n-fp16-20260624` | ONNX | 11,680,556 B<br>`sha256 e6e6bddf1f793ece…` | `1×3×480×640` → `1×18×6300` | ✅ 可用 |
| `Infantry-v8n-fp16-20260726-D1.8w-B16` | OpenVINO IR | 6.05 MB bin + 0.31 MB xml | 同上 | ⚠️ 未验（本机无 OpenVINO，S100 也用不到） |
| `Rune-v8n-fp16-20260624-D14367-B16` | OpenVINO IR | 5.54 MB bin + 0.28 MB xml | 同上 | ⚠️ 未验 |
| `Infantry-v5n-fp16-20250725` | OpenVINO IR | 3.75 MB bin + 0.25 MB xml | `1×3×640×640` → `1×25200×22` | ⚠️ 未验，**且没有 ONNX 版** |

另有 8 个测试视频（`装甲板.mp4` 640×480/24 fps/1684 帧；`符.avi` 1440×1080/50 fps/800 帧；
6 个 1440×1080 一致性视频，共 470 MB）、C++ 部署库源码、`detect.json`（阈值 0.5 / GPU）、
README 的训练指标（V8 装甲板 mAP50 99.15%、Color top1@50 94.13%）。

## 4. 问题表（现象 → 根因 → 修法 → 验证）

| # | 现象 | 根因 | 修法 | 验证 |
| :-- | :-- | :-- | :-- | :-- |
| 1 | 终端 `git clone` / `curl` 全 403：`[network: blocked pending approval] whitelist mode: the target is not matched by an allow rule` | DSH 网络策略白名单，未放行任何外网目标（连 `baidu.com`、`pypi.tuna` 都 403）；`danger-full-access` 沙箱升级不改变网络规则 | 用户手动下载 zip；我只用 `read_page`（Firecrawl 云抓取）查目录/README，再本地解压 | 解压后文件数与 GitHub API 目录清单一致，模型大小与 API 返回的 `size` 逐项相同 |
| 2 | README 只写"每候选 21 个值：颜色/类别/关键点"，不确定关键点坐标系与阈值语义 | 真实契约在 C++ 后处理 `network_postprocess.cpp`（969 行）与 `network_preprocess.cpp` 里 | 逐行复现：letterbox（`scale=min(480/h,640/w)`，BGR 124 填充）→ blob RGB/255/NCHW；装甲板 `[0:4]`颜色 / `[4:13]`类别 / `[13:21]`四关键点，IoU NMS 0.2；符 `[0:3]`三类别 / `[3:18]`五×(x,y,conf)，要求 ≥3 点 conf>0.8，中心距 NMS 100 px（大符 /3）；坐标 `(x-pad)/scale` 逆变换 + 越界丢弃 | 见 §5：6 个工程视频 0 误分类、装甲板全片 100% 命中、关键点落在灯条上 |
| 3 | 文件名带 `fp16`，`onnxruntime` 却报告输入输出都是 `tensor(float)` | 图内首尾各有一个 `Cast`：`float32 → Cast(to=10)=float16`，最后 `Cast(to=1)` 回 float32；权重是 fp16 | 删除两个 `Cast`（图输入/输出直接接管）、所有 fp16 initializer 转 fp32；Rune 本无 Cast | 见 §5.3：Rune 与原模型逐位一致（diff=0）；装甲板 max\|diff\|=0.343（张量量级 658–670），属原 fp16 前向的舍入误差，fp32 版更准 |
| 4 | `cv2.imwrite` 写中文路径的图不落盘，且落盘的名字是乱码 | Windows 上 OpenCV `imwrite` 不走宽字符路径 | 改用 `cv2.imencode` + `open(...,'wb')` | 6 个一致性视频的标注图正常落盘（乱码副本已删） |

## 5. 已完成（带验收证据）

### 5.1 测试图：20 张干净帧

从 `装甲板.mp4` / `符.avi` 各取 10 帧存为 JPG（`out/test_images/`），
再从磁盘读回、按契约解码，验证"图片输入"路径同样成立：

| 视频 | 有检出的图 | 说明 |
| :-- | --: | :-- |
| 装甲板 | 10/10 | 每帧 2–3 个蓝方装甲板 |
| 符 | 7/10 | 首帧、第 88 帧、末帧无目标（画面未进入或未达标） |

### 5.2 全片统计（ONNX CPU，onnxruntime 1.23.2，单线程调用）

| 视频 | 帧数 | 有检出的帧 | 检出/帧 | 类别分布 | 平均单帧 |
| :-- | --: | --: | --: | :-- | --: |
| `装甲板.mp4` | 1684 | **1684（100%）** | 2.45 | infantry4 1271 / infantry3 1235 / hero 1617 / engineer 1（全 blue） | 22.5 ms → 44 FPS |
| `符.avi` | 800 | 671（83.9%） | 1.35 | inactive 667 / small_active 413 | 20.1 ms → 50 FPS |
| 6 个一致性视频（各抽 12 帧） | 72 | 61 | 1.0–1.67 | **全部 engineer/red，误分类 0**（与 README 声明一致） | 21.5–28.6 ms |

### 5.3 BPU 转换准备（不需要 OE 镜像的部分）

| 产物 | 路径 | 说明 |
| :-- | :-- | :-- |
| fp32 装甲板图 | `bpu/Infantry-v8n-fp16-20260726-D1.8w-B16_fp32.onnx` | 12.15 MB，去掉 2 个 Cast、权重转 fp32 |
| fp32 符图 | `bpu/Rune-v8n-fp16-20260624_fp32.onnx` | 11.11 MB，原位校验 diff=0 |
| 校准集 | `bpu/calib_src/` 94 帧 5.8 MB | 8 个视频均匀抽帧，覆盖装甲板/符/远中近/陀螺 |

转换参数可直接复用板上官方 yolo11n 样例（`MARCH=nash-e`、`INPUT_SHAPE=1x3x480x640`、
`INPUT_TYPE_TRAIN=rgb`、`NORM_TYPE=data_scale`、`SCALE_VALUE=0.003921568627451`），
与这两个模型的预处理（RGB + ÷255）一致，不需要 head 裁剪。

## 6. 当前状态

- **本机**：两个 ONNX 模型验通，fp32 版与 94 帧校准集就绪；BPU 转换卡 OE 镜像。
- **板端**：本轮没碰。阶段 03 已确认板上只有 `HBMRuntime 0.1.0 + UCP 3.7.3 + DNN 3.7.3`，
  没有 `hb_mapper`/`hbdk`，转换只能在 x86 容器里做。
- **网络**：DSH 终端白名单全禁；OE 镜像 10.9 GiB 需用户手动下载。

## 7. 未完成 / 卡点

1. **BPU 转换（唯一硬阻塞）**：缺 `ai_toolchain_ubuntu_22_s100_s600_cpu_v3.10.0.tar`
   （11,697,333,248 B，`http://archive.d-robotics.cc/toolchain/oe/s100_s600_oe/oe_3.10.0/`）。
   Docker Desktop 已装未启动。缺镜像 → 无法 `hb_mapper` → 无 `.hbm` → 板端对拍无法开始。
2. **板端 ONNX↔HBM 对拍与延迟实测**：等 1。
3. **相机输入格式未确认**：S100 上相机出 NV12 还是 BGR，决定 `input_type_rt`（官方样例走 nv12）。
4. **V5 模型**：只有 OpenVINO IR，无 ONNX，当前链路验证不了。
5. **精度风险预案未实施**：INT8 关键点误差若超 2–3 px，需输出层改 fp16 或 head-cut
   （截断到最后一个 Conv、解码搬 CPU）。

## 8. 下次进入点

```powershell
# 1) 镜像到位后（E:\RM\_downloads\oe\*.tar）
docker load -i E:\RM\_downloads\oe\ai_toolchain_ubuntu_22_s100_s600_cpu_v3.10.0.tar
docker run -it --rm -v E:/RM/_downloads/NNdeployment:/work openexplorer/ai_toolchain_ubuntu_22_s100_s600_cpu:v3.10.0

# 2) 容器内转换（yaml 按板上官方 yolo11n 样例改写，MARCH=nash-e、480x640、rgb、1/255）
hb_mapper checker --model-type onnx --march nash-e --model /work/bpu/Infantry-v8n-fp16-20260726-D1.8w-B16_fp32.onnx
hb_mapper makertbin --config /work/bpu/armor_v8_480x640.yaml --model-type onnx

# 3) 板端对拍（串口 COM27，921600）：board_compare.py 待写，先复用 tools/s100/serial_console.py 上传模型
py -3.12 tools\s100\serial_console.py put <armor>.hbm /tmp/armor.hbm
```

## 9. 遗留风险

- **10.9 GiB 下载**：磁盘 E 剩 197 GB 够，但下载时长/占盘要用户点头。
- **BPU 算子支持未实测**：图里有 `Resize`×2、`MaxPool`×3、`Split`×8、`Reshape`，
  `hb_mapper` 可能报不支持，需改图（官方 YOLO 样例是能跑的，但不能外推）。
- **INT8 关键点精度**：输出张量里关键点已是像素坐标（0–640），整图 INT8 量化步长约 2.5 px，
  折算到 1440×1080 原图约 5.6 px，可能不够打自瞄——所以预案里保留 head-cut/输出 fp16。
- 装甲板全片 `hero` 类占比偏高（1617/4124），该视频无标注，类别正确性只有 6 个工程视频的
  「误分类 0」作旁证，不能保证英雄/前哨站类别都对。

## 10. 相关文件

| 路径 | 说明 |
| :-- | :-- |
| `E:\RM\_downloads\NNdeployment\26_NNDeployment_Lib_and_Detection_Models-main\` | 上游仓库解压（GitHub zip 462 MB → 492 MB） |
| `E:\RM\_downloads\NNdeployment\run_test.py` | 抽帧 + 单帧检测 + 可视化（`--count/--tag`） |
| `E:\RM\_downloads\NNdeployment\run_extended.py` | 8 个视频统计（一致性抽样 + 全片） |
| `E:\RM\_downloads\NNdeployment\prep_bpu.py` | fp16→fp32 去 Cast、数值对拍、生成校准集 |
| `E:\RM\_downloads\NNdeployment\inspect_onnx.py`、`inspect_onnx_head.py` | 算子直方图、头部结构与常量 |
| `tools/nndeployment/` | 上述脚本入库副本（模型/视频不入库） |
| `out/extended_report.json` | 8 个视频的逐项统计（命中率/类别/耗时） |
