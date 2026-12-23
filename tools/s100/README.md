# S100 串口工具

板端 `eth1` 尚未插网线（`operstate=down`）。2026-12-23 已通过 Intel 8265 建立临时 Wi-Fi 连接，串口继续作为调试与离线恢复通道：

| 项 | 值 |
|---|---|
| 端口 | `COM27`（`COM28` 无响应） |
| 波特率 | 921600 8N1 |
| 登录 | `root` / `root`（常驻 root shell，掉线才需登录） |

## 1. 命令与文件

```powershell
py -3.12 serial_console.py exec "date -Is" "uptime"      # 逐条执行
py -3.12 serial_console.py run cmds.txt --out run.log    # 批量
py -3.12 serial_console.py put .\local.bin /tmp/local.bin
py -3.12 serial_console.py get /tmp/out.txt .\out.txt
```

串口经验（都踩过）：

- **不要用 `bash -lc`**：登录 shell 会跑 profile 里的终端程序，把仍在 UART
  缓冲区里的字符读走，表现为命令前半截丢失 + `resize: unknown character`。
  进入 shell 后先 `source /opt/ros/humble/setup.bash` 一次，环境会留在当前 shell。
- 文件传输分两步：`stty -echo` 后 `cat > file.b64` 先落 base64 **文本**（每行 512
  字符、逐行 flush），Ctrl-D 收尾，再在板上 `base64 -d`。**不要**让 `base64 -d`
  直接读 tty：实测 8 KB 会在 4 KB 附近截断（只落地 3,071 B）。两步法 163 KB tar
  实测 md5 一致，端到端约 18 KB/s（含命令往返）。
- 长输出命令（`colcon build`）用 `run --stream` 或分段看，别把 300 s 全憋在缓冲里。

## 2. 部署与构建

2026-12-23 起日常通过 SSH 登录 `sunrise`，正式工作空间为 `/home/sunrise/vision_ws`。

```bash
ssh sunrise@<S100当前无线IP>
source /opt/ros/humble/setup.bash
cd ~/vision_ws
colcon build --symlink-install
source install/setup.bash
```

串口部署作为离线恢复入口，会替换板端 `src/vision`，先保存未同步的板端修改：

```powershell
py -3.12 vision_deploy.py            # 仓库 vision/ -> /home/sunrise/vision_ws/src/vision
```

## 3. 板端 colcon（镜像里没有、且当前无网）

2026-12-22 实测：`ros-base` 镜像缺 `colcon`，apt/pip 都要网络，板子又没网。
临时方案是从本机 WSL 的 ROS 2 Jazzy 里打包**纯 Python 的 colcon**，
经串口上行后解到 `/usr/local/lib/python3.10/dist-packages/`；Jazzy 侧
`colcon-core 0.21.3` 声明 `Requires-Python >=3.6`，在板端 Python 3.10 上
`compileall` 通过即可用。等网络恢复后应改回 `apt install python3-colcon-common-extensions`，
删掉 `/usr/local` 下这份拷贝。

```powershell
# 1) 主机 WSL 侧打包（命令与文件清单见实验记录 §2.2）
#    colcon-jazzy.tgz 163,028 B / colcon-bin.tgz 598 B
py -3.12 serial_console.py put .\colcon-jazzy.tgz /tmp/colcon-jazzy.tgz
py -3.12 serial_console.py put .\colcon-bin.tgz /tmp/colcon-bin.tgz
# 2) 板端解包
py -3.12 serial_console.py exec "mkdir -p /usr/local/lib/python3.10/dist-packages" `
  "tar -xzf /tmp/colcon-jazzy.tgz -C /usr/local/lib/python3.10/dist-packages" `
  "tar -xzf /tmp/colcon-bin.tgz -C /usr/local/bin --strip-components=2" `
  "chmod +x /usr/local/bin/colcon" "colcon --help | head -3"
```

## 4. 板端产物备份到本地

板上做过的安装/构建/运行结果，收工前拉一份到本地：

```powershell
py -3.12 backup_s100.py --port COM27 --slug stage02
# 默认落盘 _backups/s100/<YYYY-MM-DD>-<slug>/（_backups/ 在 .gitignore，本地留档）
```

内容：`vision_ws_install.tgz`（板端 install 树）、`board_logs.tgz`（`~/.ros/log` 与 /tmp 运行日志）、
`board_state.txt`（系统/ROS/colcon 快照）、`src_md5.txt`（板端源码逐文件 md5）、板端 colcon 引导包、
`manifest.md`（大小/md5/恢复步骤/源码一致性）。拉回后用板端 `md5sums.txt` 复核一遍；
`manifest.md` 里会写"板端 `vision/` ↔ 仓库 `vision/`"的逐文件比对结果——源码唯一来源仍是 git，
备份只用于取证与快速还原。

板端收集脚本是 `backup_collect.sh`（上传到 `/tmp` 执行，只打包不改系统），产物留在
`/tmp/s100_backup/`，断线后可只重跑拉取。

## 5. 板端性能基准（阶段 03）

BPU 模型吞吐与端到端帧率工具在 [perf/](perf/README.md)：`bench_yolo11_s100.py`（分阶段计时 +
parity + 10 min 稳定性）、`bench_model_one.py`（单模型纯 BPU 耗时）。
2026-12-22 实测 YOLO11n 640 单流端到端 6.27 ms / 159.6 FPS、PIPE2 190.6 FPS，记录见
[docs/experiments/2026-12-22-stage03-bpu-yolo-150fps/](../../docs/experiments/2026-12-22-stage03-bpu-yolo-150fps/README.md)。

## 6. Intel Wireless-AC 8265（2026-12-23 实测）

PCI ID `8086:24fd` 可枚举，原镜像未启用 Intel 无线驱动。使用 Linux 6.1.112 的 `iwlwifi` 源码与板端原有内核头文件编译两个模块，安装 `iwlwifi-8265-36.ucode` 后成功生成 `wlan0`。现有内核启用强制模块签名，使用板端官方 Kbuild 流程签名。

备份位于 `_backups/s100/2026-12-23-intel-8265/installed-driver.tar.gz`（包含已签名模块、固件和编译日志）。只适用于本轮实测的内核 `6.1.112-rt43-DR-4.0.3-2508182243-g2e3829-ge68b6e`。安装位置：

- `/lib/modules/$(uname -r)/extra/intel-8265/iwlwifi.ko`
- `/lib/modules/$(uname -r)/extra/intel-8265/iwlmvm.ko`
- `/lib/firmware/iwlwifi-8265-36.ucode`

恢复模块前核对备份 SHA256、`modinfo -F vermagic` 和 `uname -r`，并核对签名。安装后运行 `depmod -a`、`modprobe iwlwifi`、`modprobe iwlmvm`，以 `lspci -nnk`、`iw dev`、固件加载日志与 `nmcli device status` 核验。

实测无线网络 DHCP、网关 4/4、公网 ICMP 3/3、DNS、HTTPS 200、PC 到板端 Ping 4/4 及 SSH TCP/22 可达。后续已核验主机指纹并以 `sunrise` 登录，SFTP 双向传输、C++ 编译执行、Python 与 ROS 2 `rclpy` 导入均通过。视觉工作空间已迁至 `/home/sunrise/vision_ws`（`sunrise` 所有），四包构建 7.31 s、三节点正常启停通过，原 `/root/vision_ws` 保留作回退。连接使用临时 NetworkManager 配置，凭据不持久化，重启后需重新连接，驱动的重启后自动加载尚未实测。
