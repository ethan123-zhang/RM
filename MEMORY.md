# 项目记忆索引（E:\RM）

> 这是**索引入口**，不存正文。项目状态的唯一"现在进行时"是 [PROGRESS.md](PROGRESS.md)；可迁移的原理/方法/实测结论进 aiVault（见下），项目里只留摘要与指针。

## 1. 当前状态

- 现在做什么、卡在哪、下一步：[PROGRESS.md](PROGRESS.md)（顶部区块，最新的在最前）。
- **RM 1V1 视觉系统（2026-12-22 启动）**：开发依据 [RM_1V1_视觉系统开发计划.md](RM_1V1_视觉系统开发计划.md)（V0.2）；
  阶段 01 已用 **USB-C 调试串口（COM27/921600）**打通板端：Ubuntu 22.04.5 / 4.0.3-Beta / A78AE×6 /
  ROS Humble 183 包 / `hbm_runtime` 0.1.0 均实测；rclpy 双节点、C++、官方 YOLO11 BPU 示例跑通；
  **2026-12-23 Intel 8265 已通过新增驱动联网**：`wlan0`、DHCP、公网 HTTPS、PC 与 S100 Ping 均验证通过；`sunrise` SSH 登录、SFTP 双向传输、C++ 编译运行、Python 和 ROS 2 环境已实测通过。视觉工作空间已迁移至 `/home/sunrise/vision_ws`，普通用户拥有并完成四包构建与三节点启停；日常开发优先通过 SSH。无线为临时连接，有线仍待验。历史记录 [docs/experiments/2026-12-22-s100-env/README.md](docs/experiments/2026-12-22-s100-env/README.md)，恢复办法见 [串口工具说明](tools/s100/README.md)。
  **阶段 02 已板端验收通过**：`vision/` 四包（bringup/camera/perception/diagnostics）在 `~/vision_ws`
  `colcon build` 4 包 7.4 s、统一 launch 起停干净、yaml 改值生效、日志可反查、多线程自检 2/1 对照；
  板端原无 colcon，用 WSL Jazzy 纯 Python colcon 0.21.3 临时引导到 `/usr/local`（网络恢复后换 apt），
  并先校时（原慢 17.3 h）。规范见 [决策稿](docs/decisions/2026-12-22-vision-workspace-and-conventions.md)，
  证据 [docs/experiments/2026-12-22-stage02-ros-workspace/](docs/experiments/2026-12-22-stage02-ros-workspace/README.md)。
  **阶段 03 已完成主体（2026-12-22）**：官方 YOLO11n 640 在 S100 上 **单流端到端 6.27 ms / 159.6 FPS**
  （1440×1080 输入、800 帧）、**两线程流水线 190.6 FPS**、**NV12 直供 218.5 FPS**；官方样例同条件
  109.7 FPS（1.46×）。精简后处理与官方 `pydev_demo` 后处理 3 图逐框一致（框差 ≤9e-5 px、分数全等），
  600 s / 116,349 帧稳定性 PASS（最小窗 193.1 FPS、RSS +1.1 MB），全板 CPU 64.5%（≈3.9/6 核）、
  BPU 单核占用 ≈57.8%。记录 [docs/experiments/2026-12-22-stage03-bpu-yolo-150fps/](docs/experiments/2026-12-22-stage03-bpu-yolo-150fps/README.md)，
  工具 [tools/s100/perf/](tools/s100/perf/README.md)。**阻塞**：03.03/03.07 需 x86 OE **3.10.0**
  转换镜像（CPU 版 10.9 GiB，`archive.d-robotics.cc/toolchain/oe/s100_s600_oe/oe_3.10.0/`）+
  校准集 + 公开数据集；03.02 已用官方归档与模型内嵌版本完成文档核实。
  **板端产物必须留本地备份**（2026-12-22 用户要求）：每次在 S100 上装/建/跑完，
  `py -3.12 tools/s100/backup_s100.py --slug <主题>` → `_backups/s100/<日期>-<主题>/`（不入库）；
  源码唯一来源仍是仓库 `vision/`，备份含 install 树、板端日志、colcon 引导包与 md5/一致性清单。
- **云台电机方向（2026-12-15 现场定案）**：摩擦轮 ID1 目标 **−3000 rpm**、ID2 **+3000 rpm**（对转），
  拨弹盘 ID3 **+600 rpm**，pitch 达妙**不驱动**；按 KEY 三个大疆一起一直转、再按停。
  详见 [cboard_chassis/README.md](cboard_chassis/README.md)「方向记录」与
  [交接](docs/handoffs/2026-12-15-gimbal-four-motor-bench.md)。
- 最近一次交接：[docs/handoffs/2026-12-01-gui-camera-perf-and-demo.md](docs/handoffs/2026-12-01-gui-camera-perf-and-demo.md)（**GUI+相机"周期性停顿"被推翻**：仿真连续、真实是 RTF 0.467 的慢放；新增 `tools/measure_rtf.py` 与 `camera_rate`，演示档 0.531；全过程一局含 TF 失效注入与自动恢复，并量出"低 RTF 下杀桥→重启须 ≤7 墙钟秒"的时序坑。**下一步只剩尺寸保真回填与实车上线**）。
- 上一轮：[docs/handoffs/2026-12-01-task7-delivery.md](docs/handoffs/2026-12-01-task7-delivery.md)（任务 7 交付、计划 0–7 收官：pytest 27 passed、旧栈回归无退化、README §10 交付清单）。
- 上一轮：[docs/handoffs/2026-11-30-tf-recovery-implemented.md](docs/handoffs/2026-11-30-tf-recovery-implemented.md)（S4/TF 恢复 A+C 已实施并验收：发布职责拆分 + `RECOVERING` 自动恢复；唯一发布者 7/7、注入 13/13、回归子集 12/12）。
- 上一轮：[docs/handoffs/2026-11-30-two-car-task6-acceptance-matrix.md](docs/handoffs/2026-11-30-two-car-task6-acceptance-matrix.md)（任务 6：7 场景 27 局 **27/27 PASS**）。
- 方案留档：[docs/handoffs/2026-11-30-tf-recovery-and-size-policy.md](docs/handoffs/2026-11-30-tf-recovery-and-size-policy.md)（TF 恢复 A+C 方案 + 尺寸保真口径；方案已于当晚落地）。

## 2. 交接记录（docs/handoffs/）

按会话追加，新文件优先于旧文件：

- [2026-12-01 晚 GUI+相机性能复核与两场演示（停顿时误判被推翻、measure_rtf、camera_rate、全过程注入恢复）](docs/handoffs/2026-12-01-gui-camera-perf-and-demo.md)
- [2026-12-15 云台四电机台架（模式 7）：大疆慢转 → 一直转、方向定案、达妙关闭、CAN bus-off 自愈](docs/handoffs/2026-12-15-gimbal-four-motor-bench.md)
- [2026-12-01 任务 7 交付（单测全绿、旧栈回归无退化、GUI 一局、README §10；计划 0–7 收官）](docs/handoffs/2026-12-01-task7-delivery.md)
- [2026-11-30 已实施：S4/TF 恢复 A+C（发布职责拆分、RECOVERING、唯一发布者 7/7、注入 13/13、回归 12/12）](docs/handoffs/2026-11-30-tf-recovery-implemented.md)
- [2026-11-30 方案：TF 恢复 A+C 与尺寸保真口径（当晚已落地）](docs/handoffs/2026-11-30-tf-recovery-and-size-policy.md)
- [2026-11-30 任务 6：双车验收矩阵（27/27 PASS、接触传感器、触发式场景时序、GUI 截图）](docs/handoffs/2026-11-30-two-car-task6-acceptance-matrix.md)
- [2026-11-29 C 板 × 达妙 DM-J4310-2EC V1.1：CAN 台架打通（问询式反馈 / ESC_ID 扫描 / 按住 KEY 匀速转）](docs/handoffs/2026-11-29-cboard-dm-j4310-motor-bench.md)
- [2026-11-29 任务 5：独立观测云台（云台关节 + 地图固定方向保持 + 验收）](docs/handoffs/2026-11-29-two-car-task5-observation-gimbal.md)
- [2026-11-28 任务 4：小陀螺与近障碍退出](docs/handoffs/2026-11-28-two-car-task4-spin.md)
- [2026-11-28 任务 3：双车生成、开赛信号与中央驻留](docs/handoffs/2026-11-28-two-car-task3-match-and-hold.md)
- [2026-11-28 会话收尾：任务 0–2 与任务 3 进入点](docs/handoffs/2026-11-28-two-car-session-closeout.md) / [任务 2](docs/handoffs/2026-11-28-two-car-task2-zones-and-map.md) / [任务 1](docs/handoffs/2026-11-28-two-car-task1-omni-base.md)
- [2026-11-26 哨兵仿真：footprint 0.62 收口 + 幽灵障碍根因 + 动力学敌车 + 比赛要素（相机/装甲板/让行）](docs/handoffs/2026-11-26-sentry-footprint-dynamics-competition.md)
- [2026-11-23 晚 哨兵仿真交互化+调参+"贴脸未识别"根因（下一步 a+c）](docs/handoffs/2026-11-23-sentry-sim-nav-tuning-and-limits.md)
- [2026-11-23 收尾：哨兵仿真闭环 + S100 迁移准备](docs/handoffs/2026-11-23-sentry-sim-session-closeout.md) / [S100 实车迁移清单与上车判据](docs/handoffs/2026-11-23-sentry-s100-migration.md)
- [2026-11-21 清场 domain 隔离 + 动态箱三档 + 0.62 m 超窄门（2.5 cm 栅格变体）](docs/handoffs/2026-11-21-domain-scope-cleanup-and-acceptance-tiers.md)
- [2026-11-20 未建图障碍物把 AMCL 带偏（窄缝后漂走）根因+beam skip 修复+gate_deep 回归](docs/handoffs/2026-11-20-amcl-unmapped-obstacle-drift.md)
- [2026-11-20 绕障+动态避障验收（副线 Gazebo）](docs/handoffs/2026-11-20-obstacle-avoidance-acceptance.md)
- [2026-11-20 翻转后场地 Nav2 地图+三目标闭环](docs/handoffs/2026-11-20-nav2-map-on-flipped-field.md) / [2026-11-19 碰撞 box+键盘遥控](docs/handoffs/2026-11-19-collision-box-and-keyboard-teleop.md) / [场地翻转+配色](docs/handoffs/2026-11-19-3v3-field-flip-and-colors.md)
- [2026-11-04 标定与首次实车回放收尾](docs/handoffs/2026-11-04-car-slam-lap-calibration-replay.md)
- [2026-11-03 路线复现收尾（任务03）](docs/handoffs/2026-11-03-car-slam-lap-closeout.md)
- [2026-11-02 路线讨论](docs/handoffs/2026-11-02-car-slam-lap-route-discussion.md) / [执行](docs/handoffs/2026-11-02-car-slam-lap-execution.md)
- [2026-10-29 C 板调速闭环](docs/handoffs/2026-10-29-cboard-speed-loop.md) / [阶段1→2](docs/handoffs/2026-10-29-stage1-to-stage2-next.md)

## 3. 实验与决策

- 实验记录（含实测数据与结论）：[docs/experiments/](docs/experiments/)；小车 ROS 控制三条线在 [2026-11-03-car-ros-control/README.md](docs/experiments/2026-11-03-car-ros-control/README.md)。
- 决策：[docs/decisions/](docs/decisions/)；问题复盘：[docs/issues/](docs/issues/)。
- 任务卡（带验收用例的实施规格）：[car_slam_lap/docs/tasks/](car_slam_lap/docs/tasks/)。

## 4. 知识库（aiVault，跨项目可迁移结论）

路径：`E:/Document/Ethan'vault/aiVault/wiki/`。项目里不重复正文，只引用。

- [Pose_Sensor_Lever_Arm](E:/Document/Ethan'vault/aiVault/wiki/concepts/Pose_Sensor_Lever_Arm.md) — 力臂使"位置+朝向"起点判据互斥
- [Differential_Drive_Point_Arrival](E:/Document/Ethan'vault/aiVault/wiki/concepts/Differential_Drive_Point_Arrival.md) — 追点转弯半径必须大于到位容差
- [Chassis_Command_Unit_Calibration](E:/Document/Ethan'vault/aiVault/wiki/concepts/Chassis_Command_Unit_Calibration.md) — 指令单位标定口径与死区
- [Nav2_Map_And_Localization_Verification](E:/Document/Ethan'vault/aiVault/wiki/concepts/Nav2_Map_And_Localization_Verification.md) — 自建栅格地图方向/定位一致性；未建图障碍物把 AMCL 拉走 2.9 m 的机理与 beam skip 修法、全样本定位判据
- [2D_Mapping_Low_Obstacle_BlindSpot](E:/Document/Ethan'vault/aiVault/wiki/concepts/2D_Mapping_Low_Obstacle_BlindSpot.md) — 3D 雷达建 2D 图漏低矮障碍（0.2 m 平台只检出 2–15%）；低矮按 CAD 先验
- [SLAM_Map_Frame_Alignment_Check](E:/Document/Ethan'vault/aiVault/wiki/concepts/SLAM_Map_Frame_Alignment_Check.md) — 设备端 SLAM 的 map 帧与 CAD 图对齐：到"边界面"距离场 + 粗搜精修，mm 级
- [ROS2_Humble_Jazzy_Compat_Traps](E:/Document/Ethan'vault/aiVault/wiki/concepts/ROS2_Humble_Jazzy_Compat_Traps.md) — 同一份代码双版本：tf2_sensor_msgs 纯头文件、C++17、ament_python、Nav2 参数不可跨版本搬
- [Nav2_Costmap_MPPI_Tuning_Traps](E:/Document/Ethan'vault/aiVault/wiki/concepts/Nav2_Costmap_MPPI_Tuning_Traps.md) — 起点在致命区/图层职责/MPPI temperature；补盲雷达高度口径、gz 帧名与 invalid-source 冻车、"过不去就停"用路径对内切区净空判定

## 5. 证据与产物

- 探针脚本与本机实验数据：`_probe/`（不入库，见 `.gitignore`）。
- 板端证据：`sunrise@10.77.156.239:~/car_ws/logs/<实验组>/`；部署副本 `~/car-deployments/`。
- 关键参数总表：[car_slam_lap/README.md](car_slam_lap/README.md)（串口/协议/坐标/速度比例）。
