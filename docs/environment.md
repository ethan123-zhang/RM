# 环境与资料清单

> 变更板卡、镜像、SDK 或关键依赖时更新本文件。目的：换机/换人后能复现同一套环境。

## 1. 硬件

| 项 | 值 | 备注 |
| :--- | :--- | :--- |
| 主控板 | RDK X5（D-Robotics），8 核 aarch64 / 3062 MB / 32 GB SD | Ubuntu 22.04.5，kernel 6.1.83（2026-10-20 重灌实测） |
| 空间感知 | Odin1（奥丁之眼），USB3 `2207:0019 hawk` | 1600×1296 RGB + 49152 点 DTOF，10 Hz，SuperSpeed 5000M；见 `x5_odin/README.md` |
| 相机 | 待补充 | 型号、分辨率、接口、帧率（YOLO 链路另算，见 `x5_yolo/`） |
| 算力单元 | RDK X5 BPU | 工具链 hb_mapper 1.24.3 / hbdk 3.49.15 |
| 小车下位机 | STM32F103C8T6 最小系统 | USART1=X5、USART2=DT7、CAN1=PA11/PA12 |
| 电机控制器 | XHSMCUW50 双驱无刷 | 15–82V，CAN 250K（实测），扩展帧 `0x1314` |
| CAN 收发器 | SN65HVD230 模块 | 3.3V，H1: GND/3V3/R/D，H2: CANH/CANL，板载 120Ω |
| 小车电池 | 22.8V（6S） | 控制器直供；12V/5V 各一路降压 |
| 遥控 | DT7 + 接收机 | 100000 8E1，s2 到底 = 硬急停 |

### 1.1 RDK S100（RM 1V1 视觉计算平台，2026-12-22 起）

> 依据：[RM_1V1_视觉系统开发计划.md](../RM_1V1_视觉系统开发计划.md) §1.1/阶段 01。
> 实测记录（2026-12-22，USB-C 调试串口）：[docs/experiments/2026-12-22-s100-env/README.md](experiments/2026-12-22-s100-env/README.md)。
> "实测"列写"未测"的，表示该项仍需接线/联网后才能核实，**不要按官方默认值当结论用**。

| 项 | 实测值（2026-12-22） | 官方默认 / 说明 |
| :--- | :--- | :--- |
| 板卡 | **RDK S100 V1P0**，Board Id `0x6A86` | 丝印待与实物核对 |
| 系统 | **Ubuntu 22.04.5 LTS**，`/etc/version` = **4.0.3-Beta** | — |
| 内核 | **6.1.112-rt43-DR-4.0.3**，`PREEMPT_RT`，aarch64 | 实时内核 |
| CPU / 内存 / 存储 | **Cortex-A78AE ×6**；**9.3 GiB** 无 swap；eMMC **45 G（可用 35 G）** | — |
| 主机名 | `ubuntu` | — |
| 默认账号 | —（串口直开 root shell，未用密码） | `sunrise`/`sunrise`、`root`/`root`；[官方 1.4 远程登录](https://developer.d-robotics.cc/rdk_s_doc/Quick_start/remote_login) |
| eth1（外侧有线口） | 地址 **`192.168.127.10/24`** 已配置；**链路 down（未插网线）** | 静态；PC 直连设同网段（手册示例 `192.168.127.100`） |
| eth0 | **down**，无地址 | DHCP |
| eth2/eth3 | 未在本机出现 | 万兆口（S100 部分型号） |
| 无线 | **Intel Wireless-AC 8265（2026-12-23）**，PCI `8086:24fd`，已自行编译签名 `iwlwifi` / `iwlmvm` 并补齐固件 `iwlwifi-8265-36.ucode`，`wlan0` 已验证 DHCP、DNS、公网 HTTPS 与 PC 到板端的无线网络通信 | 当前采用临时无线连接；重启后需重新连接，驱动恢复见 [S100 工具说明](../tools/s100/README.md) |
| 调试串口 | **COM27 / 921600 8N1** 可用；`COM28` 无响应 | 串口会丢字符，批量采集需分块 |
| 板端时钟 | **慢约 17.3 h**（2026-12-21 22:55 vs 主机 16:12），`RTC time 1970-01-01` | 无 NTP；阶段 02 起先校时 |
| Python | **3.10.12**；pip 22.0.2；venv 可用 | numpy 1.26.4 / opencv-python 4.11.0.86 |
| 编译工具 | gcc/g++ **11.4.0**、cmake **3.22.1**、make **4.3**、git **2.34.1**；**ninja 未装**；C++ 编译运行实测通过（`CXX_OK 6`） | — |
| colcon | 镜像**原无** colcon；2026-12-22 阶段 02 用 WSL Jazzy 的纯 Python colcon 0.21.3 临时引导到 `/usr/local`（`colcon build` 已验证） | 网络恢复后改回 `apt install python3-colcon-common-extensions`，见实验记录 |
| ROS 2 | **Humble**，183 包 / 190 deb，**双节点 pub/sub 实测通过**（自写最小 rclpy，3 s 收 30 条）；**无 demo_nodes_cpp、无 Nav2、无 tros** | 需 `source /opt/ros/humble/setup.bash`（默认未 source） |
| BPU 运行时 | **`hbm_runtime`（HBMRuntime 0.1.0，UCP 3.7.3）** 可导入 | 目标类型 `nash-e`，模型 `.hbm` |
| BPU 模型 | `/opt/hobot/model/s100/basic/` **20 个 `.hbm`**（yolov8_640、yolo11n_detect_nashe、yolo11n_pose…） | 转换用 OpenExplorer 镜像 `ai_toolchain_ubuntu_22_s100_*.tar` |
| 官方示例 | **已跑通** `/app/pydev_demo/02_detection_sample/02_ultralytics_yolo11`（YOLO11 检测，`EXIT=0`，结果图 1352×900 / 420 KB）；模型 `nash-e`、HBDK 4.1.17、HORIZON_NN 2.1.9 | 其余示例（分类/姿态/分割）未跑 |
| CAN | **无 `can*` 网卡**（只有 eth0/eth1/lo） | 阶段 07 需查设备树/overlay |
| 板端用户 | `/home/root`、`/home/sunrise` | — |

板端环境一次采集（只读，覆盖计划 01.01/01.02/01.05–01.08）：

```bash
bash tools/s100_env/probe_s100_env.sh /tmp/s100_env.txt
```

接通判据：笔记本 `以太网` 有链路、`ping 192.168.127.10` 通、`ssh sunrise@192.168.127.10` 能登录。
截至 2026-12-23：eth1 有线链路仍未接；无线已联网，`sunrise` SSH 登录、SFTP 上传下载、g++ 编译运行、Python 及 ROS 2 `rclpy` 导入均已验证。正式视觉工作空间已迁移至 `/home/sunrise/vision_ws`，普通用户拥有全部文件，四包重新构建、三节点运行与正常退出均通过。原 `/root/vision_ws` 保留作回退，串口保留为调试通道。

## 2. 系统镜像

| 项 | 值 |
| :--- | :--- |
| 文件 | `rdk-x5-ubuntu22-preinstalled-desktop-3.5.0-arm64.img` |
| 大小 | 10,393,485,312 字节（约 9.68 GiB / 10.39 GB） |
| SHA256 | `02FD5223871C2D8D027B0C9AB3B57E6448F29C427C45C2D6AD7951622BDC2284` |
| 入库 | **否**：超过 GitHub 单文件 100 MB 限制，且 LFS 免费额度不足 |
| 获取 | 官方发布渠道（具体下载页待补充） |

校验：

```powershell
Get-FileHash "RDK_X5镜像/rdk-x5-ubuntu22-preinstalled-desktop-3.5.0-arm64.img" -Algorithm SHA256
```

重灌记录（2026-10-20，原卡损坏）：

- 镜像 SHA256 与上表一致（复核过）；Rufus / balenaEtcher 写卡，**首次上电自动扩容**，rootfs 29 GB。
- 板端指纹：kernel 6.1.83、内存 3062 MB（默认无 swap）、`/opt/ros/humble` 190 包。
- 网络：DHCP `172.17.90.239`，SSH `sunrise / sunrise`；plink 首次连接需 `-hostkey SHA256:K8oy…Bb4`。
- 完整恢复步骤与踩坑见 `x5_odin/README.md` §11。

## 3. 工具链

| 工具 | 版本 | 用途 |
| :--- | :--- | :--- |
| Python | 3.10.1 | `_extract/extractor.py`（仅标准库） |
| WSL Ubuntu | 22.04 / Python 3.10.12 | 本地训练与 ONNX 验证 |
| X5 模型转换 | hb_mapper 1.24.3（`pip install rdkx5-yolo-mapper`）+ hbdk 3.49.15 | 生成 Bayes-e `.bin` |
| 交叉编译工具链 | 待补充 | |

### 3.1 C 板（STM32F407）编译与烧写

| 项 | 值 | 备注 |
| :--- | :--- | :--- |
| 编译 | Keil MDK 5.38（**AC5**，ARMCC V5.06 u5）+ `Keil.STM32F4xx_DFP 2.17.1` | 完整路径 `D:\Keil5`；AC5 必须装 |
| 命令行编译 | `UV4 -b <prj> -j0 -t chassis_task -o build.log` | 可用，**VS Code 任务已封装** |
| **烧写** | **Keil 界面按 F8** | 唯一可靠路径 |
| 烧写配置 | `Options → Debug → Use: ST-Link Debugger` + Flash Download 有 `STM32F4xx 1xx Flash` | 存在 `MDK-ARM/chassis_task.uvoptx`（用户级） |
| ST-Link | V2 克隆，FW V2J37S7 | SWD 四线，GND 必接，3.3V 可不接 |

**禁用的烧写方式**（2026-10-26 实测，详见 `docs/issues/2026-10-26-cboard-flash-toolchain.md`）：

| 方式 | 现象 | 结论 |
| :--- | :--- | :--- |
| **STM32CubeProgrammer**（含 DFU） | 能报 SN/FW/电压，但建立不了 SWD（`No Device ID`）；同一时刻 Keil 却能烧 | **禁用**：不要用它烧录，也不要用它的输出判断硬件好坏 |
| `UV4 -f` 命令行 | 破解版必崩 `0xC0000409`，或 `Internal DLL Error` | 不可用 |
| Keil `Debug` 选成 ULINK2/ME | F8 报 `No ULINK2/ME Device found` | 必须选 ST-Link Debugger |

## 4. 官方资料

三份 RM2027 V1.0.0（20261015）文档。`相关文件/` 保留加密原件，`相关文件/未加密可AI访问/` 保留解密版（供 AI 读取与文本提取）。两版对应同一文档，字节数与哈希不同是加密容器差异。

| 文档 | 加密原件 | 未加密版 | 字节数（加密 / 未加密） |
| :--- | :---: | :---: | :--- |
| 比赛规则手册 | ✓ | ✓ | 13,455,593 / 13,456,852 |
| 参赛手册 | ✓ | ✓ | 1,130,880 / 1,129,443 |
| 机器人制作规范手册 | ✓ | ✓ | 18,240,763 / 18,243,661 |

SHA256：

```text
规则-加密      A8FD7B7F6EA5212B9E4DFA590B478827992598D91912ED671653C8BDD9727FD6
规则-未加密    44907DFFAA6EB7F15471A570C1DE30A3D25F94C4C8D7BB1B8BDDC08A8F252412
参赛-加密      969FB865B7DCA28360325D198FD47A7158CB7C8CFE3E0FD6D51BC556B67B2950
参赛-未加密    D7F846B25DC37FDEECACA672F81DE1910E4265471BCACDABAC4388793D143359
规范-加密      3287FE5F521F8801CE69632032EA17A9C8D8A099091558F58618CD7721154A3C
规范-未加密    585992A5575C2CB06CA89E1E29445A676BCD44C635A0576D5F2A2FCBCEF5E719
```

## 4.1 小车硬件资料（2026-10-21 入库）

| 文件 | 内容 | 用途 |
| :--- | :--- | :--- |
| `car_slam_lap/双驱无刷电机控制器规格书A4pdf.pdf` | XHSMCUW50 规格书 6.3/6.4 | CAN 文档 500K（实测 250K）、`0x1314`、混控帧/ACK |
| `car_slam_lap/双驱动CAN控制接口使用说明.pdf` | CAN 接口说明 | 5–20 ms 周期、信号丢失 |
| `car_slam_lap/CAN收发器原理图.pdf` | SN65HVD230 模块原理图 | H1/H2 引脚、120Ω、10K |
| `car_slam_lap/CAN收发器说明书.pdf` | TI SN65HVD230 datasheet | 3.3V、1 Mbps、RS 模式 |

接线与上电顺序见 `car_slam_lap/WIRING.md`。

## 5. 文本提取

```powershell
python _extract/extractor.py "相关文件/未加密可AI访问/<文档>.pdf" "_extract/<文档>.txt"
```

当前产物：

| 文件 | 来源 |
| :--- | :--- |
| `_extract/rules.txt` | 比赛规则手册 |
| `_extract/entry.txt` | 参赛手册 |
| `_extract/build.txt` | 机器人制作规范手册 |

## 6. 复现检查

- [x] 镜像 SHA256 与上表一致（2026-10-20 复核）
- [ ] Python 3 可用
- [ ] 三份 PDF 的 SHA256 与上表一致
- [x] 板端系统版本与镜像一致（2026-10-20：Ubuntu 22.04.5 / kernel 6.1.83）
- [ ] S100 有线链路 + SSH 可达（2026-12-22 未插网线，阻塞）
- [x] S100 无线链路及公网可达（2026-12-23：Intel 8265，DHCP、DNS、HTTPS 200，PC 到板端 Ping 4/4，TCP/22 可达）
- [x] S100 无线 SSH 远程开发实际验收（2026-12-23：登录、SFTP、C++ 编译执行、Python 与 ROS 2 环境验证）
- [x] S100 普通 SSH 用户视觉工作空间验收（2026-12-23：源码一致、权限可写、四包构建、三节点启停通过）
- [x] S100 串口可达（2026-12-22：COM27 / 921600，root shell）
- [x] S100 板端版本填入 §1.1 实测列（2026-12-22）
