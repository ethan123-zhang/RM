# 2026-12-22 阶段 01：RDK S100 开发环境（首次执行记录）

> 依据：[RM_1V1_视觉系统开发计划.md](../../../RM_1V1_视觉系统开发计划.md) 阶段 01（P0，前置条件"S100 可正常启动"）。
> 结论：**环境检查无法开始** —— 笔记本有线网卡无链路、仓库与主机均无 S100 的地址/凭据记录，
> 板端所有检查项（01.01、01.02、01.03、01.05–01.08、01.11）**全部阻塞**，阶段 01 验收 0/4。
> 已完成的只有主机侧准备（01.04 的扩展、01.09 的仓库核对）与取证工具（`tools/s100_env/probe_s100_env.sh`）。

## 1. 本次实际检查到的事实

### 1.1 主机侧（E:\RM 所在笔记本，2026-12-22 15:59）

| 项 | 实测结果 | 证据 |
|---|---|---|
| 有线网卡 | `Realtek Gaming GbE Family Controller`，**Media disconnected**（无链路），DHCP 已关闭 | `ipconfig /all` |
| WLAN | `10.193.202.146`（校园网段） | `ipconfig /all` |
| WSL 虚拟网卡 | `172.28.240.1`（与板端无关） | `ipconfig /all` |
| 试探常见板端地址 | `192.168.5.10`、`192.168.5.11`（历史 Jetson/鲁班猫）、`192.168.1.10`、`192.168.0.100` **均不可达** | `Test-Connection` |
| mDNS 试探 | `rdk-s100.local` / `s100.local` / `s100p.local` / `rdk-s100p.local` 均无解析 | `Resolve-DnsName` |
| 历史连接记录 | `~/.ssh/known_hosts` 无 S100 条目；`~/.ssh/config` 只有 X5/Jetson/鲁班猫 | 文件内容 |
| 仓库内记录 | 全库检索无 S100 的 IP、账号或连接日志；`docs/environment.md` 只有 RDK X5 | `grep S100` 结果仅计划/迁移文档中的"待验证" |
| SSH 客户端 | `OpenSSH_for_Windows_9.5p1` | `ssh -V` |
| VS Code | `ms-vscode-remote.remote-ssh 0.128.0` 已安装 | `code --list-extensions` |
| GitHub 连通 | `git ls-remote origin` 失败：`schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS` | 命令输出 |

结论：S100 已到货（计划 §1.1），但**这台笔记本从未与它建立过网络连接**，因此不是"配置文件写错"，而是物理连接与地址还没建立。

### 1.2 板端官方默认值（用于接线后的首次登录，不是实测值）

来源：[RDK S100/S600 用户手册 1.4 远程登录](https://developer.d-robotics.cc/rdk_s_doc/Quick_start/remote_login)。

| 项 | 官方默认值 |
|---|---|
| 普通用户 | `sunrise` / `sunrise` |
| root | `root` / `root` |
| eth1（外侧有线口） | **静态** `192.168.127.10/24`，网关 `192.168.127.1` |
| eth0 | DHCP，由路由器分配 |
| PC 直连板端 | 需把 PC 以太网设为同网段静态地址，手册示例 `192.168.127.100` |
| 调试串口 | 921600 / 8 / 无校验 / 1，`root` 登录 |
| BPU 工具链 | OpenExplorer 镜像 `ai_toolchain_ubuntu_22_s100_*.tar`，目标芯片类型 `nash-e`，板端运行时 `hbm_runtime`，模型为 `.hbm`（来源：[D-Robotics rdk_LeRobot_tools 全流程指南](https://github.com/D-Robotics/rdk_LeRobot_tools/blob/stable/doc/WORKFLOW_GUIDE_CN.md)） |

> 这些是**待验证的默认值**，已写入 `docs/environment.md` 时一律标注"官方默认，未实测"。

## 2. 任务执行结果（计划 §6.3 模板）

| 编号 | 计划优先级 | 本次状态 | 实际执行内容 / 阻塞原因 |
|---|---|---|---|
| 01.01 检查系统镜像、OS、CPU 架构、存储 | P0 | **阻塞** | 无板端访问。已写好只读采集脚本，一次输出 `/etc/os-release`、`/etc/version`、`rdkos_info`、`uname -m`、`free -h`、`df -h` |
| 01.02 配置并验证有线网络 | P0 | **阻塞** | 笔记本以太网口 Media disconnected；未接线。已核实官方静态地址方案（PC `192.168.127.100` ↔ 板 `192.168.127.10`） |
| 01.03 验证 SSH 连接 | P0 | **阻塞** | 依赖 01.02。客户端与默认凭据已确认 |
| 01.04 配置 VS Code Remote-SSH | P1 | **部分** | 扩展 `remote-ssh 0.128.0` 已装；`~/.ssh/config` 尚未加 S100 条目（无 IP 可填）。连通性无法验证 |
| 01.05 检查 Python 及虚拟环境 | P0 | **阻塞** | 无板端访问。采集脚本已覆盖 `python3 -V`、`pip3 -V`、`venv` 可用性、关键库版本 |
| 01.06 检查 GCC/G++/CMake | P1 | **阻塞** | 同上，脚本覆盖 `gcc/g++/cmake/make/git/ninja --version` |
| 01.07 检查 ROS 2 版本及基本运行环境 | P0 | **阻塞** | 同上，脚本遍历 `/opt/ros/*` 并在子 shell 里 `source` 后报包数、`demo_nodes_cpp`、`rclpy` 可导入性 |
| 01.08 检查 BPU 环境并跑官方示例 | P0 | **阻塞** | 同上，脚本只查 `hbm_runtime` 可导入性、`hbm-runtime` 包、hobot/tros deb、现存 `.hbm`、`dmesg`；**示例未运行**，不能算完成 |
| 01.09 建立 Git 仓库 | P1 | **部分完成** | 本仓已存在并配好 `origin = github.com/ethan123-zhang/RM_Vision`；**当前分支是 `codex/car-local-obstacle-avoidance`，不是 `main`**（`docs/conventions.md` §4 要求 main）；有未跟踪文件。未擅自切分支 |
| 01.10 Wi-Fi 模组配置 | P2 | **等待硬件** | Wi-Fi 模组尚未安装（计划 §1.1） |
| 01.11 记录系统、SDK、依赖、工具版本 | P1 | **阻塞** | 板端部分依赖 01.01/05–08；主机侧版本已录（见 §3） |
| 01.12 确认视觉实验环境与发射机构物理隔离 | P0 | **待人工确认** | 需团队现场确认，清单见 §5；AI 不接触实体发射机构 |

**阶段 01 验收（计划原文）：** 有线网络与 SSH 稳定；Python/C++ 基础程序、ROS 2 示例和 BPU 官方示例正常运行；形成可复现的环境说明。
→ 本次 **0/4 项可验收**，全部卡在物理连接，不标记任何一项为完成。

## 3. 本次可确认的主机侧版本（01.11 的一半）

| 工具 | 版本 |
|---|---|
| Python（默认 `python`） | 3.10.1（另有 3.12 可选） |
| Git | 2.53.0.windows.2 |
| SSH | OpenSSH_for_Windows_9.5p1 / LibreSSL 3.8.2 |
| VS Code Remote-SSH | 0.128.0（`remote-ssh-edit` 0.87.0、`remote-explorer` 0.5.0） |
| PowerShell | 由 DSH 会话提供（`pwsh`） |

板端版本待接通后由采集脚本一次性补齐，届时写入 `docs/environment.md` §1.1。

## 4. 本次新增 / 修改

| 文件 | 说明 |
|---|---|
| `tools/s100_env/probe_s100_env.sh` | 板端只读环境指纹采集，覆盖 01.01/02/05/06/07/08，一次输出可存档 |
| `docs/experiments/2026-12-22-s100-env/README.md` | 本文件 |
| `docs/environment.md` | 新增 §1.1 S100 条目（官方默认值，标注未实测） |
| `RM_1V1_视觉系统开发计划.md` | 阶段 01 状态列按实际结果更新 |
| `PROGRESS.md`、`MEMORY.md` | 进度与索引指针 |

### 4.1 采集脚本用法与验收方式

```bash
# 板端（接通后）
bash -n probe_s100_env.sh                  # 先做语法检查（本机无法验证 bash，未执行过）
bash probe_s100_env.sh /tmp/s100_env.txt
```

判据：六个小节都有输出；缺失项必须显式打印"未安装/不存在"；不出现命令把脚本挂住（`ping` 已限 `-W1`）。
**该脚本尚未在任何 bash 上执行过**：本机 WSL 报 `Wsl/E_ACCESSDENIED`，Git Bash 在沙箱内无法创建信号管道。首次运行时先 `bash -n`。

## 5. 待人工执行的动作（按顺序）

1. **上电与接线**：S100 接 12 V 供电，板端 eth1 ↔ 笔记本以太网口。
2. **网络配置（需确认后执行）**：把笔记本 `以太网` 设为静态 `192.168.127.100 / 255.255.255.0 / 网关 192.168.127.1`
   —— 属于计划 §6.1.6 的"网络关键配置变更"，由人操作或明确授权后再改；改完若不通，回退为"自动获取 IP"。
3. **连通性**：`ping 192.168.127.10` → `ssh sunrise@192.168.127.10`（首次接受 hostkey）。
4. **兜底**：若网络不通，用调试串口（921600 8N1，`root`/`root`）登录执行 `ifconfig -a`，把实际 IP 记进 `docs/environment.md`。
5. **01.12 安全确认**（团队现场逐项签字，任一项"否"则停止视觉实验）：

   - [ ] 发射机构（拨弹盘、摩擦轮）动力线已物理断开
   - [ ] 视觉实验上位机（S100）未连接任何发射相关控制链路
   - [ ] 遥控器急停可随时触发，且已当场试过一次
   - [ ] 实验时机器人架空或置于包围内，轮子不落地
   - [ ] 急停解除后只能人工恢复，不存在自动恢复动作

## 6. 遗留问题与风险

| 项 | 风险 | 处理 |
|---|---|---|
| 从未连接过 S100 | 默认地址/镜像版本与官方文档可能不一致 | 先查 `eth1` 是否真是 `192.168.127.10`；不符则以串口实测为准 |
| 有线网卡只能直连 | 接上后 WLAN 校园网仍在，路由可能抢默认网关 | 直连网段 `192.168.127.0/24` 与 `10.193.202.0/24` 不冲突，无需改 WLAN |
| 仓库不在 `main` | 后续提交会落到 codex 分支 | 提交前与用户确认是否切回 `main` |
| GitHub 推送被本地 schannel 拦 | 本轮无法推送，难满足"收尾必推" | 待用户切热点/起代理后再推，或修 git 凭据 |
| 脚本未执行过 | 首次可能报 syntax/取值错误 | 板端先 `bash -n`，再逐节核对输出 |

## 7. 回滚方式

- 笔记本网络：把 `以太网` 改回"自动获取 IP（DHCP）"。
- 文件：删除 `tools/s100_env/`，还原 `docs/environment.md`、计划状态列与 `PROGRESS.md`/`MEMORY.md` 的对应提交。
- 未修改板端任何配置，无需板端回滚。

## 8. 下一项可执行任务

- 板端可达后：跑采集脚本 → 填 `docs/environment.md` §1.1 → 01.07 跑 ROS 2 双节点示例 → 01.08 跑官方 BPU 示例 → 03.01。
- 不等硬件也能做的 P0：**04.01 海康 MVS SDK Linux AArch64 兼容性核实**（官方规格书）、**07.01/07.02 S100 与两块 C 板的 CAN 资源核实**（官方文档 + 已有 C 板工程）。
