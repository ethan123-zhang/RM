# vision —— RM 1V1 视觉软件工作空间（阶段 02 骨架）

> 依据 [决策稿](../docs/decisions/2026-12-22-vision-workspace-and-conventions.md) 与
> [开发计划](../RM_1V1_视觉系统开发计划.md) 阶段 02。范围只到"独立通用视觉实验 / 只读诊断 / 安全告警"，
> **不含**任何瞄准、发射或执行机构话题（计划 §1、§6.1.5）。

## 1. 布局

```text
vision/                     # 仓库内版本化源码
├── vision_bringup/         # launch、参数装配、统一启动入口 + 多线程自检节点
├── vision_camera/          # 相机图像源；硬件到货前用合成图案代替（阶段 05 换 MVS SDK）
├── vision_perception/      # 通用视觉实验（阶段 03/06 扩 YOLO/BPU）
└── vision_diagnostics/     # 只读状态监测与告警（阶段 07/09 扩 CAN/IMU）
```

板上正式工作空间为 `/home/sunrise/vision_ws`。日常通过 SSH 以 `sunrise` 登录后进行构建、运行和调试，变更应同步回仓库内的版本化源码。串口部署工具 `tools/s100/vision_deploy.py` 用于离线恢复时替换源码目录，使用前先保存板端未同步的修改。
构建产物 `build/ install/ log/` 不入库。

## 2. 包与接口

| 包 | 可执行文件 | 话题 | 作用 |
|---|---|---|---|
| `vision_bringup` | `vision_selftest` | `/vision/bringup/selftest`、`/vision/bringup/selftest_report` | 多线程机制验证（单/多线程、callback group 对照） |
| `vision_camera` | `vision_pattern_camera` | `/vision/camera/image_raw`（`sensor_msgs/Image`, bgr8） | 无相机时的确定性图像源 |
| `vision_perception` | `vision_image_stats` | `/vision/perception/stats`（`std_msgs/Float32MultiArray`：灰度均值、标准差、边缘占比） | 通用图像统计示例 |
| `vision_diagnostics` | `vision_health` | `/vision/diagnostics`（`diagnostic_msgs/DiagnosticArray`） | 只读健康项：负载、内存、SoC 温度、磁盘、RTC 偏差 |

所有节点**不发布**任何底盘/云台/拨弹/摩擦轮话题，也**不写** CAN 帧。

## 3. 参数与启动

- 每个包的 `config/<节点名>.yaml` 是该节点参数的唯一来源；节点内不写死设备路径、阈值、分辨率。
- `vision_bringup/launch/vision_stack.launch.py` 负责装配三个节点；`selftest.launch.py` 只起自检节点。
- 改参数：改 yaml → 重新 build（`--symlink-install` 时改 yaml 无需重编）→ 重启 launch。

板端常用命令：

```bash
source /opt/ros/humble/setup.bash
cd ~/vision_ws && colcon build --symlink-install
source install/setup.bash
ros2 launch vision_bringup vision_stack.launch.py
```

## 4. 日志与实验记录

- ROS 运行日志留在板端 `~/.ros/log/`；实验结论写 `docs/experiments/<日期>-<slug>/README.md`。
- 每个节点启动时打印版本、ROS 发行版、关键参数，便于把日志反查到参数。
- 原始 rosbag/图像序列/模型不入库。

## 5. 当前状态（2026-12-23）

- 板端 Ubuntu 22.04 + Humble **已验收**：`colcon build --symlink-install` 4 包全过；
  `ros2 launch vision_bringup vision_stack.launch.py` 三节点起停干净；yaml 改值生效；
  日志目录与参数行可反查。证据：
  [2026-12-22-stage02-ros-workspace](../docs/experiments/2026-12-22-stage02-ros-workspace/README.md)。
- 前置：板端原本**没有 colcon 且无网络**，现用 WSL Jazzy 的纯 Python colcon 临时引导到
  `/usr/local`（`tools/s100/README.md` §3），网络恢复后应换回 apt 版。
- 2026-12-23 Intel 8265 无线网络及 SSH 实际开发已验收。视觉工作空间迁移至 `sunrise` 家目录后，四包重建 7.31 s，并再次验证三节点正常启动和退出。eth1 有线链路及相机/镜头实物待验。
