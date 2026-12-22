# 2026-12-22 阶段 02 首次执行：ROS 2 工作空间落地与板端四项验收

> 计划：[RM_1V1_视觉系统开发计划.md](../../../RM_1V1_视觉系统开发计划.md) 阶段 02
> 规范：[docs/decisions/2026-12-22-vision-workspace-and-conventions.md](../../decisions/2026-12-22-vision-workspace-and-conventions.md)
> 代码：[vision/](../../../vision/README.md)、工具：[tools/s100/](../../../tools/s100/README.md)
> 结论：**阶段 02 四项验收全部在 RDK S100 板端通过**（构建 / 起停 / 参数 / 日志）；
> 前置的网络（01.02–01.04）仍阻塞，colcon 用离线引导临时安装。

## 1. 环境指纹

| 项 | 值 |
|---|---|
| 板卡 | RDK S100 V1P0（Board Id `0x6A86`），Ubuntu 22.04.5，`/etc/version` 4.0.3-Beta |
| 内核 / CPU | 6.1.112-rt43 PREEMPT_RT，Cortex-A78AE ×6，9.3 GiB |
| ROS 2 | Humble（`/opt/ros/humble`，183 包），ros-base 级 |
| Python | 3.10.12；numpy 1.26.4；opencv 4.11.0.86；PyYAML 5.4.1 |
| 通路 | USB-C 调试串口 `COM27` @ 921600 8N1（root shell），**无以太网、无 SSH** |
| 主机侧 | Windows 11 + Python 3.12（pyserial 3.5）+ WSL Ubuntu-24.04（ROS 2 Jazzy，本机 colcon 来源） |
| 运行时间 | 2026-12-22 17:09–17:18（板端时间已校时） |

## 2. 执行步骤

### 2.1 先校时（决策稿 §2.6 要求）

板端开机时钟慢 17.3 h（RTC 停 1970、无 NTP），先于阶段 02 修掉，否则所有日志与话题时间戳错位：

```bash
date -s "2026-12-22 17:09:00"
hwclock -w                       # RTC 写入成功，/sys/class/rtc/rtc0/since_epoch 与 date +%s 一致
```

验收：`vision/clock` 诊断项输出 `rtc_skew_s=0.0`（校准前为负 6 万秒量级）。

### 2.2 板端 colcon（镜像没装、又没有网络）

`ros-base` 镜像里 **没有 `colcon`**（`which colcon` 空、`/opt/ros/humble/share/ament_python` 也不存在），
apt/pip 都需要网络，而板子没网。临时从**本机 WSL 的 ROS 2 Jazzy** 打包纯 Python colcon 经串口上行：

```bash
# 主机侧（WSL Ubuntu-24.04）
cd /usr/lib/python3/dist-packages
tar -czf colcon-jazzy.tgz --exclude='*/__pycache__' --exclude='*/tests' \
  colcon_core colcon_core-*.egg-info colcon_bash colcon_bash-*.egg-info \
  colcon_cmake colcon_cmake-*.egg-info colcon_library_path colcon_library_path-*.egg-info \
  colcon_metadata colcon_metadata-*.egg-info colcon_output colcon_output-*.egg-info \
  colcon_package_information colcon_package_information-*.egg-info \
  colcon_package_selection colcon_package_selection-*.egg-info \
  colcon_parallel_executor colcon_parallel_executor-*.egg-info \
  colcon_pkg_config colcon_pkg_config-*.egg-info \
  colcon_python_setup_py colcon_python_setup_py-*.egg-info \
  colcon_recursive_crawl colcon_recursive_crawl-*.egg-info \
  colcon_ros colcon_ros-*.egg-info colcon_test_result colcon_test_result-*.egg-info
cd / && tar -czf colcon-bin.tgz usr/bin/colcon
# colcon-jazzy.tgz 163,028 B / md5 d649758b5ff04f53da1ad6a5c04357e2
# colcon-bin.tgz      598 B / md5 c9f9df31d04b8aed15e5137056e0bf65
```

```bash
# 板端（root）
mkdir -p /usr/local/lib/python3.10/dist-packages
tar -xzf /tmp/colcon-jazzy.tgz -C /usr/local/lib/python3.10/dist-packages
tar -xzf /tmp/colcon-bin.tgz -C /usr/local/bin --strip-components=2 && chmod +x /usr/local/bin/colcon
python3 -m compileall -q /usr/local/lib/python3.10/dist-packages/colcon_core   # 3.10 语法通过
colcon --help                                                                  # 命令可用
```

依赖核对（板端已具备）：`colcon-core 0.21.3` 声明 `Requires-Python >=3.6`；`packaging 25.0`、
`pkg_resources`（setuptools 80.9）、`catkin_pkg 1.0.0` 均在。安装后 `/usr/local/lib/python3.10/dist-packages`
下 28 个 `colcon*` 目录，`colcon_core` 占 1.4 MB。

> 这是**临时引导**：网络恢复后应 `apt install python3-colcon-common-extensions` 并删掉 `/usr/local` 这份拷贝；
> 它与 Humble 自带 colcon 版本不同（Jazzy 0.21.3），目前只验了 `build`，`test/install` 等子命令未验。

### 2.3 部署源码

`tools/s100/vision_deploy.py` 把 `vision/` 打成 tar.gz，一次上行到板端 `~/vision_ws/src/`（35 个文件 / 9,422 B）：

```powershell
py -3.12 tools\s100\vision_deploy.py --port COM27
# 板端: ~/vision_ws/src/vision/{vision_bringup,vision_camera,vision_perception,vision_diagnostics}
```

### 2.4 构建

```bash
cd ~/vision_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install
```

结果：`Summary: 4 packages finished [7.36s]`，**0 错误、0 stderr**（曾因 `setup.py` 的 `tests_require`
触发 setuptools 警告，删掉该字段后干净）。

## 3. 阶段 02 四项验收

| 验收项 | 判据 | 实测结果 |
|---|---|---|
| 工作空间可构建 | `colcon build` 0 错误；`ros2 pkg list` 见 4 个包 | **PASS**：4 packages finished 7.36 s；`vision_bringup / vision_camera / vision_perception / vision_diagnostics` 全部可见 |
| 示例可独立启动/退出 | 不依赖 demo 包；Ctrl-C 干净退出；无僵尸 | **PASS**：`ros2 launch vision_bringup vision_stack.launch.py` 起 3 节点；SIGINT 后 `ZOMBIES=0`、`NODES=0`；`ros2 run vision_diagnostics vision_health` 也能独立起停 |
| 配置可追溯 | 改 yaml 一个值 → 行为变化；参数在 git 里 | **PASS**：`pattern_camera.yaml` 的 `fps` 5.0→10.0 后，日志 `params: ... fps=10.0`、`ros2 topic hz` 实测 **10.008 Hz**；改回 5.0 后 **5.001 Hz**；yaml 随包入 git |
| 日志可追溯 | 每次运行有日志目录；能反查运行时间与参数 | **PASS**：`~/.ros/log/<时间戳>-ubuntu-<pid>/launch.log` 记录启动时间与子进程 pid；`~/.ros/log/python3_<pid>_<ts>.log` 内有各节点 `params:` 行（camera/perception/health/selftest） |

原始串口 transcript：[console-stage02-accept.txt](console-stage02-accept.txt)（含每条命令与板端回显）。

### 3.1 统一启动（02.06）实测片段

```text
[INFO] [vision_health-3]: params: period_s=2.0 thermal_path=/sys/class/thermal/thermal_zone0/temp ...
[INFO] [vision_pattern_camera-1]: params: width=320 height=240 fps=5.0 frame_id=vision_camera_bench
[INFO] [vision_image_stats-2]: params: canny_low=60 canny_high=160 downscale=2
average rate: 5.001 ... window: 7
average rate: 5.000
ZOMBIES=0
NODES=0
```

### 3.2 多线程机制（02.05）实测

`vision_selftest` 一个发布者 + 两个订阅回调（各睡 150 ms），用两个参数对照：

| 配置（selftest.yaml） | 观测 | 结论 |
|---|---|---|
| `executor=multi`, `callback_group=reentrant` | `max_concurrent=2`（默认配置，最终保留） | 多线程 + ReentrantCallbackGroup 时回调可并发 |
| `executor=single`, `callback_group=reentrant` | `max_concurrent=1` | 单线程执行器串行执行，组类型不发散 |

改法只是 `vision_bringup/config/selftest.yaml` 里一个值，重新 build 后重启生效 —— 同时作为 02.03 的旁证。

### 3.3 接口与安全边界（决策稿 §2.7）

本阶段节点只发布：`/vision/camera/image_raw`、`/vision/perception/stats`、
`/vision/diagnostics`、`/vision/bringup/selftest_report`；**没有**任何底盘/云台/拨弹/摩擦轮话题，
不写 CAN，不访问执行机构（代码里也没有相关 API 调用）。

## 4. 踩坑与处理

| 现象 | 根因 | 处理 |
|---|---|---|
| `base64 -d` 直接读串口 tty，8 KB 文件只落地 3,071 B | tty/canonical 输入路径在大流量下截断（约 4 KB 处） | 改成两步：`cat > file.b64` 先落 base64 **文本**（每行 512 字符、逐行 flush），再 `base64 -d`。163 KB tar 包实测 md5 一致 |
| 长命令偶发前半截丢失、出现 `resize: unknown character 0x62` | `bash -lc` 的登录 shell 会跑 profile 里的终端程序，把仍在 UART 缓冲区里的字符读走 | 全程不用 `bash -lc`；进入 shell 后 `source /opt/ros/humble/setup.bash` 一次，环境留在当前 shell |
| `colcon build` 每个包 stderr 有 `Unknown distribution option: 'tests_require'` | setuptools 80 对 `tests_require` 的弃用告警 | 从 4 个 `setup.py` 删除该字段；我们没有 pytest 测试路径 |
| `vision_health` 启动即退出：`AssertionError: 'level' field must be of type 'bytes'` | Humble 的 `DiagnosticStatus.level` 是 `byte`，Python 侧是长度 1 的 `bytes` | 节点里用 `DiagnosticStatus.OK/WARN/ERROR` 常量映射（`LEVEL_VALUES`） |
| 改 yaml 后行为没变 | `--symlink-install` 只 symlink Python 模块；`data_files`（config yaml）是复制到 install 的 | 改 yaml 后重新 `colcon build`（7 s）再重启 |

## 5. 未完成 / 风险

1. **01.02–01.04 网络仍阻塞**：eth1 未插网线，SSH 从未建立；本阶段所有板端操作都走串口（18 KB/s 级）。
2. **colcon 是临时引导**：Jazzy 0.21.3 的纯 Python 拷贝，非 apt 包；升级/清理需重做，`test/install` 子命令未验。
3. **板端负载基线高**：`load average ≈ 4.5` 但 CPU 占用很低（GNOME 桌面会话 + I/O wait 迹象），
   阶段 08 的性能测量前应先关桌面/示例并重新量基线。
4. **ROS 2 是 ros-base 级**：`ament_python` 包靠 colcon + setuptools 直接 build 通过，但这依赖上面那份 colcon；
   等网络恢复后应复核 apt 版 colcon 行为。
5. 01.12（发射机构物理隔离签字）仍未做，阶段 02 的软件节点与执行机构无接口，但实验前仍应签字。
6. 仓库已推送：`origin` 自动重定向到 `ethan123-zhang/RM.git`；本轮三个提交
   （`534e8dc` / `498fe4b` / `f570460`）已同步，`git rev-parse HEAD` 与 `origin/main` 一致
   （2026-12-22 收盘时）。

## 6. 复现入口

```powershell
# 主机（Windows）
py -3.12 tools\s100\serial_console.py exec "date -Is" "uptime"
py -3.12 tools\s100\vision_deploy.py --port COM27
# 板端
cd ~/vision_ws && source /opt/ros/humble/setup.bash && colcon build --symlink-install
source install/setup.bash && ros2 launch vision_bringup vision_stack.launch.py
python3 src/vision/vision_perception/test/test_stats.py      # 2 tests OK
python3 src/vision/vision_diagnostics/test/test_health.py    # 1 test OK
```

本地备份（收工前拉取，不入库）：`_backups/s100/2026-12-22-stage02/`，含
`vision_ws_install.tgz`、`board_logs.tgz`、`board_state.txt`、`src_md5.txt`、colcon 引导包与
`manifest.md`（板端源码 ↔ 仓库 35 文件 0 差异；拉回后已用板端 md5 复核）。
