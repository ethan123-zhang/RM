#!/usr/bin/env bash
# RDK S100 开发环境指纹采集：只读，不写系统配置、不启停服务、不驱动任何执行机构。
# 对应 RM_1V1_视觉系统开发计划.md 阶段 01：01.01 / 01.05 / 01.06 / 01.07 / 01.08 / 01.11
#
# 用法（板端）：
#   bash probe_s100_env.sh                 # 打到终端
#   bash probe_s100_env.sh /tmp/s100_env.txt   # 同时落文件，便于 scp 回 PC 存档
#
# 判据：所有小节都有输出、缺失项显式写作“未安装/不存在”，不猜测版本号。

set -u

OUT="${1:-}"

have() { command -v "$1" >/dev/null 2>&1; }

sec() {
  printf '\n=== %s ===\n' "$*"
}

kv() { # kv <标签> <命令...>：命令不存在时打印“未安装/不存在”
  local label="$1"
  shift
  if have "$1"; then
    printf '%s\n' "\$ $*"
    "$@" 2>&1 | sed 's/^/  /'
  else
    printf '%s\n' "\$ $*  -> 未安装/不存在"
  fi
}

collect() {
  printf 'RDK S100 环境指纹  %s\n' "$(date -Is 2>/dev/null || date)"
  printf '采集主机 %s\n' "$(hostname 2>/dev/null || echo unknown)"

  # ---------- 01.01 系统镜像 / CPU / 存储 ----------
  sec "01.01 系统 / CPU / 内存 / 存储"
  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    printf 'OS: %s  VERSION_ID=%s\n' "${PRETTY_NAME:-unknown}" "${VERSION_ID:-?}"
  fi
  [ -r /etc/version ] && printf 'RDK /etc/version: %s\n' "$(cat /etc/version)"
  kv "内核" uname -srm
  printf '架构: %s   CPU 逻辑核: %s\n' "$(uname -m)" "$(nproc 2>/dev/null || echo '?')"
  if [ -r /proc/cpuinfo ]; then
    grep -m1 -E '^(Model|Hardware|CPU implementer|Processor)' /proc/cpuinfo | sed 's/^/  /'
  fi
  [ -r /proc/device-tree/model ] && printf '设备树型号: %s\n' "$(tr -d '\0' < /proc/device-tree/model)"
  printf '$ free -h\n'
  free -h 2>&1 | sed 's/^/  /'
  printf '$ df -h / /boot\n'
  df -h / /boot 2>&1 | sed 's/^/  /'
  if have rdkos_info; then
    printf '$ rdkos_info\n'
    rdkos_info 2>&1 | sed -n '1,40p' | sed 's/^/  /'
  fi

  # ---------- 01.02 网络（记录现状，不改配置） ----------
  sec "01.02 网络接口现状"
  if have ifconfig; then
    ifconfig -a 2>&1 | sed -n '1,80p' | sed 's/^/  /'
  elif have ip; then
    ip -br a 2>&1 | sed 's/^/  /'
  fi
  if have ip; then
    printf '$ ip route show default\n'
    ip route show default 2>&1 | sed 's/^/  /'
  fi
  if have ping; then
    printf '$ ping -c1 -W1 192.168.127.1   # eth1 默认网关\n'
    ping -c1 -W1 192.168.127.1 2>&1 | tail -2 | sed 's/^/  /'
  fi

  # ---------- 01.05 Python ----------
  sec "01.05 Python 与虚拟环境"
  kv "python3" python3 -V
  printf 'which python3: %s\n' "$(command -v python3 || echo '无')"
  if have pip3; then
    printf '$ pip3 -V\n'
    pip3 -V 2>&1 | sed 's/^/  /'
    printf '$ pip3 list | wc -l\n'
    pip3 list 2>/dev/null | wc -l | sed 's/^/  /'
    printf '$ pip3 list（关键库）\n'
    pip3 list 2>/dev/null | grep -iE '^(numpy|opencv|torch|onnx|hbm|scipy|pyyaml) ' | sed 's/^/  /'
  fi
  if have python3; then
    printf '$ python3 -m venv --help（venv 是否可用）\n'
    if python3 -m venv --help >/dev/null 2>&1; then echo "  venv 可用"; else echo "  venv 不可用（需 python3-venv）"; fi
    python3 -c 'import sys;print("  sys.executable:",sys.executable);print("  sys.version:",sys.version.split()[0])' 2>&1
  fi

  # ---------- 01.06 编译工具 ----------
  sec "01.06 GCC / G++ / CMake / Make / Git"
  for t in gcc g++ cmake make git ninja; do
    if have "$t"; then
      "$t" --version 2>&1 | head -1 | sed 's/^/  /'
    else
      printf '  %s -> 未安装/不存在\n' "$t"
    fi
  done
  # ---------- 01.07 ROS 2 ----------
  sec "01.07 ROS 2"
  printf '$ ls -d /opt/ros/*/\n'
  ls -d /opt/ros/*/ 2>/dev/null | sed 's/^/  /' || echo "  无 /opt/ros"
  printf 'ROS_DISTRO=%s  ROS_DOMAIN_ID=%s\n' "${ROS_DISTRO:-未设置}" "${ROS_DOMAIN_ID:-未设置}"
  for d in /opt/ros/*; do
    [ -d "$d" ] || continue
    distro="$(basename "$d")"
    printf '$ source %s/setup.bash && ros2 pkg list | wc -l\n' "$d"
    ( # 子 shell：不污染当前环境
      . "$d/setup.bash" >/dev/null 2>&1 || exit 1
      ros2 pkg list 2>/dev/null | wc -l
      printf '  示例包 demo_nodes_cpp: %s\n' "$(ros2 pkg prefix demo_nodes_cpp 2>/dev/null || echo '未安装')"
      printf '  rclpy: %s\n' "$(python3 -c 'import rclpy,sys;print(rclpy.__file__)' 2>/dev/null || echo '不可导入')"
    ) 2>&1 | sed 's/^/  /'
  done

  # ---------- 01.08 BPU 运行环境 ----------
  sec "01.08 BPU 运行环境 / 模型工具链"
  printf '$ python3 -c "import hbm_runtime"\n'
  if have python3; then
    python3 -c 'import hbm_runtime as m; print("  hbm_runtime:", getattr(m,"__version__","版本未知"), m.__file__)' 2>&1 | sed 's/^/  /'
  fi
  if have pip3; then
    printf '$ pip3 show hbm-runtime\n'
    pip3 show hbm-runtime 2>/dev/null | sed -n '1,4p' | sed 's/^/  /'
  fi
  for p in /usr/hobot /opt/hobot /usr/lib/hobot /app; do
    printf '目录 %s: %s\n' "$p" "$([ -d "$p" ] && echo 存在 || echo 不存在)"
  done
  printf '$ 已安装的 hobot/tros/bpu 相关 deb 包\n'
  dpkg -l 2>/dev/null | awk '/^ii/ && ($2 ~ /hobot|tros|bpu|hb-|hbdk|hbm/) {print "  "$2, $3}' | sed -n '1,40p'
  printf '$ 板端现存 .hbm 模型（/opt /usr/share /home /app，深度 4）\n'
  find /opt /usr/share /home /app -maxdepth 4 -name '*.hbm' 2>/dev/null | sed -n '1,20p' | sed 's/^/  /'
  printf '$ 模型示例目录\n'
  ls -d /home/*/rdk_model_zoo* /opt/*model* /usr/share/*model* 2>/dev/null | sed 's/^/  /' || echo "  未发现"
  if have dmesg; then
    printf '$ dmesg | grep -iE "hobot|bpu" | tail -5\n'
    dmesg 2>/dev/null | grep -iE 'hobot|bpu' | tail -5 | sed 's/^/  /' || echo "  无匹配或无权限读取 dmesg"
  fi

  # ---------- 温度 ----------
  sec "温度（散热与 09.08 温度监测的前置数据）"
  for z in /sys/class/thermal/thermal_zone*; do
    [ -r "$z/temp" ] || continue
    printf '  %s: %s (%s)\n' "$(basename "$z")" "$(cat "$z/temp")" "$(cat "$z/type" 2>/dev/null || echo '?')"
  done

  # ---------- 外设枚举（阶段 04/05、07 的前置信息） ----------
  sec "USB / CAN 枚举（只读，不向总线发帧）"
  if have lsusb; then
    lsusb 2>&1 | sed 's/^/  /'
  else
    printf '  lsusb -> 未安装/不存在\n'
  fi
  if have ip; then
    ip -br link show type can 2>/dev/null | sed 's/^/  /' || echo "  无 CAN 接口"
  fi

  printf '\n=== 采集结束 ===\n'
}

if [ -n "$OUT" ]; then
  collect 2>&1 | tee "$OUT"
else
  collect
fi
