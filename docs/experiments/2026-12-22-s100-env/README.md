# 2026-12-22 阶段 01：RDK S100 开发环境（串口实测）

> 依据：[RM_1V1_视觉系统开发计划.md](../../../RM_1V1_视觉系统开发计划.md) 阶段 01（P0）。
> 结论：**板端可达（USB-C 调试串口，921600），系统/工具链/ROS 2/BPU 运行环境已核实**；
> **有线网络未接通（无网线）**，SSH 与 VS Code Remote-SSH 无法验证；ROS 2 双节点示例与 BPU 官方示例**尚未执行**，
> 因此阶段 01 验收仍未达成（详见 §3）。原始串口记录见同目录 `console-*.txt`。

## 1. 访问方式（本次实际用到的）

| 项 | 值 | 证据 |
|---|---|---|
| 主机串口 | `COM27`（CH340，`USB-SERIAL CH340`），`COM28` 无任何响应 | `pnputil /enum-devices /class Ports`、`sniff.py` |
| 波特率 | 921600 8N1 | 官方文档 + 实测出现 `ubuntu login:` |
| 登录状态 | 打开即为 **root shell**（`root@ubuntu:~#`），未使用密码 | `diagnose_login.py` 记录 |
| 主机侧用户名 | 控制台 prompt 显示 `root@ubuntu` | — |
| 未使用 | 以太网、Wi-Fi、USB RNDIS | `ip -br a` 只有 `lo/eth0/eth1` |

> 串口在高波特率下**会丢字符**：早期一次性长写入导致命令被截断（出现 `-bash: lc: command not found`、
> `resize: unknown character 0x62`）。最终改为**分 8 字节、每条命令单独等空闲**，结果稳定；`console-slow*.txt` 即修正后的记录。

## 2. 实测结果（可直接抄进环境说明）

### 2.1 01.01 系统 / CPU / 存储

| 项 | 实测值 | 命令 |
|---|---|---|
| 板卡 | **D-Robotics RDK S100 V1P0**，Board Id `0x6A86` | `cat /proc/device-tree/model`、`rdkos_info` |
| 系统 | **Ubuntu 22.04.5 LTS (Jammy)** | `cat /etc/os-release` |
| 镜像版本 | **4.0.3-Beta** | `cat /etc/version` |
| 内核 | **6.1.112-rt43-DR-4.0.3-2508182243-g2e3829-ge68b6e**，`PREEMPT_RT`，aarch64 | `uname -a` |
| CPU | **Cortex-A78AE × 6**，1 cluster，1 thread/core | `lscpu` |
| 内存 | **9.3 GiB**，无 swap（空闲 6.7 GiB） | `free -h` |
| 存储 | eMMC `/dev/mmcblk0p17` **45 G，已用 8.6 G，可用 35 G（20%）**；`/boot` 53 M | `df -h / /boot` |
| 主机名 | `ubuntu` | `cat /etc/hostname` |
| 温度（空闲） | PVT 43.4 / 46.5 / 44.1 / 44.8 / **BPU 45.2 °C** | `rdkos_info`、`thermal_zone0` 42.8 °C |
| 负载（空闲 23 min） | **4.02 / 3.88 / 3.09**（6 核） | `uptime` —— 偏高，待查（§4） |

### 2.2 01.02 网络（ETH 未通）

```text
ip -br a      -> lo UNKNOWN 127.0.0.1/8 ; eth0 DOWN（无地址）; eth1 DOWN 192.168.127.10/24
ip route      -> 169.254.0.0/16 dev eth1 linkdown ; 192.168.127.0/24 dev eth1 src 192.168.127.10 linkdown
/sys/class/net/eth1/operstate -> down   （eth0 同为 down）
nmcli -t -f DEVICE,STATE dev  -> eth1:connected ; eth0:disconnected ; lo:unmanaged
```

- **官方静态地址已生效**：eth1 = `192.168.127.10/24`，与 [官方 1.4 远程登录](https://developer.d-robotics.cc/rdk_s_doc/Quick_start/remote_login) 一致。
- **链路未 up**（`operstate=down`、路由 `linkdown`）：没有插网线。`nmcli` 的 `connected` 是"已托管"语义，**不能当作链路已通**。
- 无 `wlan0`：Wi-Fi 模组未安装（`hobot-wifi 4.0.3` 驱动包已在，但没有无线网卡）。

### 2.3 01.05 Python / 01.06 编译工具

| 项 | 实测值 |
|---|---|
| Python | **3.10.12**（`/usr/bin/python3`，GCC 11.4.0 构建） |
| pip | 22.0.2（`/usr/lib/python3/dist-packages/pip`） |
| venv | **可用**（`python3 -m venv --help` 正常） |
| 关键 Python 包 | numpy **1.26.4**、opencv-python **4.11.0.86**、HBMRuntime **0.1.0** |
| GCC / G++ | **11.4.0**（Ubuntu 11.4.0-1ubuntu1~22.04） |
| CMake | **3.22.1** |
| Make | **4.3** |
| Git | **2.34.1** |
| Ninja | **未安装**（`ninja: command not found`；colcon 默认用 make，不影响） |

### 2.4 01.07 ROS 2

| 项 | 实测值 |
|---|---|
| 发行版 | **Humble**（`/opt/ros/humble/`） |
| 包数 | **183**（`ros2 pkg list \| wc -l`，两次一致） |
| deb 数 | **190**（`dpkg -l \| grep -c '^ii  ros-humble'`） |
| rclpy | 可导入：`/opt/ros/humble/local/lib/python3.10/dist-packages/rclpy/__init__.py` |
| 环境变量 | 登录 shell 里 `ROS_DISTRO` / `ROS_DOMAIN_ID` **均为空**，需手动 `source /opt/ros/humble/setup.bash` |
| `demo_nodes_cpp` | **未安装**（`ls /opt/ros/humble/share \| grep -c demo` = 0；无 demo-nodes deb） |
| Nav2 | **未安装**（`nav2-bringup` 无匹配 deb） |
| TogetheROS (tros) | **未安装**（无 `tros-*` deb） |

→ **双节点 talker/listener 示例跑不了**：镜像自带的是 ros-base 级安装，官方 demo 包不在其中，且当前无网络可 apt 安装。

### 2.5 01.08 BPU 运行环境

| 项 | 实测值 |
|---|---|
| 运行时 | `hbm_runtime` 可导入：`/usr/local/lib/python3.10/dist-packages/hbm_runtime/__init__.py`，pip 包名 **HBMRuntime 0.1.0** |
| 底层库 | 初始化日志 `[UCP] UCP version = 3.7.3` |
| 板端组件 | `hobot-dnn 4.0.3`、`hobot-camera 4.0.3`、`hobot-multimedia 4.0.3`、`hobot-models-basic 4.0.6`、`hobot-miniboot 4.0.3` 等 17 个 `hobot-*` 包 |
| 模型 | `/opt/hobot/model/s100/basic/` 共 **20 个 `.hbm`**，含 `yolov8_640x640_nv12.hbm`、`yolo11n_detect_nashe_640x640_nv12.hbm`、`yolo11n_pose_nashe_640x640_nv12.hbm`、`yolov3_darknet53_416x416_nv12.hbm`、`mobilenetv2_224x224_nv12.hbm`、`deeplabv3plus…` 等 |
| 示例 | `/app/pydev_demo/`（01_classification、**02_detection_sample/{01_ultralytics_yolov5x, 02_ultralytics_yolo11}**、04_pose…）、`/app/model/basic`、`/app/Can`、`/app/multimedia_samples` |
| 示例执行 | **未执行**（需要写输出/日志，超出本次"只读"授权） |

### 2.6 其他现场发现

| 项 | 实测 | 影响 |
|---|---|---|
| 板端时钟 | `date` = **2026-12-21 22:55 CST**；主机 2026-12-22 16:12 → 板子慢约 **17.3 小时**；`RTC time: Thu 1970-01-01` | ROS 时间戳、日志时间全部错位；阶段 02/05 前必须校时（RTC 无电池或未同步 NTP） |
| CAN | `/sys/class/net` 只有 `eth0 eth1 lo`，**无 `can*`**；`dmesg \| grep -i can` 只命中 PCI "scan" | 阶段 07 的 07.01 需先确认 CAN 是否需要设备树/overlay 才出现 |
| 摄像头 | 无 `/dev/video*`、无 `/dev/ttyUSB*` | 相机未接（符合阶段 04/05 尚未到货） |
| 登录用户 | `uptime` 显示 **2 users** | 除串口外还有一个登录会话（可能是桌面自动登录），共享台架时注意 |
| 空闲负载 | 4.02（6 核） | 待查：桌面/后台服务占 CPU；阶段 08 性能基线要排除此项 |

## 3. 任务执行结果（计划 §6.3 模板）

| 编号 | 状态 | 实际执行内容 | 测试方法与结果 | 遗留 / 风险 |
|---|---|---|---|---|
| 01.01 | **已验证完成** | 串口读取系统镜像、OS、架构、内核、内存、存储、温度 | §2.1 全部有实测输出 | 空闲负载 4.02 偏高，待查 |
| 01.02 | **阻塞（物理连接）** | 核实 eth1 静态地址已生效、链路状态 | `operstate=down`、路由 `linkdown`；无网线 | 接线后需 PC 侧同网段静态 IP |
| 01.03 | **阻塞** | 串口可达，SSH 未验证 | 无链路，`ssh` 无法测试 | 依赖 01.02 |
| 01.04 | **进行中** | 主机 `remote-ssh 0.128.0` 已装 | 无 IP 可填，未建连接 | 需 01.03 |
| 01.05 | **已验证完成** | Python/pip/venv/关键库 | §2.3 | pip 为系统 pip，装包需 `--break-system-packages` 或 venv |
| 01.06 | **已验证完成** | gcc/g++/cmake/make/git/ninja | §2.3 | ninja 未装（可选） |
| 01.07 | **部分完成** | Humble 安装与包数、rclpy 导入 | 183 包 / rclpy OK | **缺 demo_nodes_cpp**，双节点示例未跑 |
| 01.08 | **部分完成** | runtime、模型、示例目录核实 | §2.5 | **官方示例未执行**，不能算验收 |
| 01.09 | **进行中** | 仓库与 origin 已在 | `git remote -v` | 当前分支 `codex/car-local-obstacle-avoidance`，`main` 落后 |
| 01.10 | **等待硬件** | 确认无 `wlan0` | `ip -br a` | 驱动包在，缺模组 |
| 01.11 | **已验证完成** | 板端 + 主机侧版本汇总 | §2 + `docs/environment.md` §1.1 | 板端时钟错位需记录在案 |
| 01.12 | **待人工确认** | 已列清单（§5） | 未签 | AI 不接触实体发射机构 |

**阶段 01 验收（原文）**：有线网络与 SSH 稳定；Python/C++ 基础程序、ROS 2 示例和 BPU 官方示例正常运行；形成可复现的环境说明。
→ 当前 **0.5/4**：环境说明已成型；网络/SSH 未通；三件"程序/示例"都还没真正执行。

## 4. 本次暴露、需要后续处理的问题

1. **板端时钟慢 17 小时、RTC 停在 1970**：串口登录下无 NTP。任何带时间戳的实验记录会错位，阶段 02 起必须先校时并写进启动检查。
2. **无常驻 CAN 接口**：S100 默认没有 `can0`。阶段 07 的 07.01 要从"硬件接口资料 + 设备树/overlay"入手，不能假设 `ip link` 里有 CAN。
3. **ROS 2 是 ros-base 级安装**：没有 demo、没有 Nav2、没有 tros。阶段 02 的工作空间要自带最小示例；Nav2 需先解决离线安装来源。
4. **串口 921600 会丢字符**：不能拿它当可靠的数据通道；批量采集必须分块 + 逐条等空闲。也说明**正式开发必须走网线/SSH**。
5. **空闲负载 4.02 / 2 个登录会话**：性能测量（阶段 08）前要确认没有桌面/示例在跑。

## 5. 待人工确认：视觉实验与发射机构物理隔离（01.12）

团队现场逐项签字，任一项"否"则停止视觉实验（依据计划 §1、§9 权限原则）：

- [ ] 发射机构（拨弹盘、摩擦轮）动力线已物理断开
- [ ] S100 未连接任何发射相关控制链路（当前只有 USB-C 调试串口）
- [ ] 遥控器急停可随时触发，且已当场试过一次
- [ ] 实验时机器人架空或置于围挡内，轮子不落地
- [ ] 急停解除后只能人工恢复，不存在自动恢复动作

> 现状：S100 放在台架上，仅 USB-C 串口连着笔记本，未接云台/底盘/CAN/相机 —— 与"视觉实验阶段禁用发射"的方向一致，但仍需人工签字确认。

## 6. 下一步（需一次授权：允许在板端写临时文件并运行示例）

1. **P0 收尾**：板端 `date` 校时（人工确认时间源）→ 跑 01.07 的最小 rclpy 双节点（脚本放 `/tmp`）→ 跑 `/app/pydev_demo/02_detection_sample/02_ultralytics_yolo11` 的官方 BPU 示例（01.08）→ 阶段 01 验收转绿。
2. **网络**：插网线后 PC 设 `192.168.127.100/24`（计划 §6.1.6，需人工操作/授权），再验 SSH 与 Remote-SSH（01.02–01.04）。
3. **不等网络也能做**：01.12 签字 + 阶段 02 规范（工作空间、包划分、参数/日志、Git 分支）。

## 7. 回滚方式

- 板端：本次只执行了只读命令，**未改任何配置、未装包、未写文件**；无需回滚。
- 主机：`_probe/s100_serial/` 为临时脚本（已 gitignore）；仓库内只新增文档与采集脚本。
- 采集脚本：`tools/s100_env/probe_s100_env.sh` 可在 SSH 通后一次补齐同口径证据。

## 8. 复跑命令（照抄）

```powershell
# 主机（Windows）：串口登录与采集（只读）
py -3.12 E:\RM\_probe\s100_serial\diagnose_login.py COM27          # 确认是 root shell
py -3.12 E:\RM\_probe\s100_serial\console_slow.py  COM27 out1.log   # 系统/ROS/BPU 清单
py -3.12 E:\RM\_probe\s100_serial\console_slow2.py COM27 out2.log   # 网络/时钟/示例目录
```

```bash
# 板端（SSH 通后）：一次拿全
bash probe_s100_env.sh /tmp/s100_env.txt
```
