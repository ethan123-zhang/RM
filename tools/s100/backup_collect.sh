#!/bin/sh
# 在 S100 板端收集可备份产物到 /tmp/s100_backup（只打包，不改系统）。
# 由主机 backup_s100.py 上传并执行，再用 serial get 拉回本地目录。
set -e

OUT=/tmp/s100_backup
rm -rf "$OUT"
mkdir -p "$OUT"

cd /root/vision_ws
tar -czf "$OUT/vision_ws_install.tgz" install

cd /
tar -czf "$OUT/board_logs.tgz" \
    root/.ros/log \
    tmp/stack.log tmp/stack10.log tmp/stack_final.log \
    tmp/selftest_multi.log tmp/selftest_multi2.log \
    tmp/selftest_single.log tmp/selftest_final.log 2>/dev/null || true

cd /root/vision_ws/src
find . -type f | sort | xargs md5sum > "$OUT/src_md5.txt"

{
    echo "== collected_at =="
    date -Is
    echo "== version =="
    cat /etc/version
    echo "== uname =="
    uname -a
    echo "== nproc/mem/load =="
    nproc
    free -h | head -2
    uptime
    echo "== thermal =="
    cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null
    echo "== net =="
    ip -br a
    echo "== which colcon =="
    which colcon
    grep -m1 '^Version:' \
        /usr/local/lib/python3.10/dist-packages/colcon_core-*.egg-info/PKG-INFO
    md5sum /usr/local/bin/colcon
    echo "== ros vision pkgs =="
    bash -c '. /opt/ros/humble/setup.bash && cd /root/vision_ws && . install/setup.bash && ros2 pkg list | grep "^vision" | sort'
    echo "== dir sizes (MB) =="
    du -sm /root/vision_ws/install /root/vision_ws/src /root/vision_ws/build \
        /root/.ros/log /tmp/s100_backup 2>/dev/null
} > "$OUT/board_state.txt" 2>&1

cd "$OUT"
md5sum *.tgz *.txt > md5sums.txt
echo "COLLECT_OK"
