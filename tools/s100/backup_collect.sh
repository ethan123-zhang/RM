#!/bin/sh
# 在 S100 板端收集可备份产物到 /tmp/s100_backup（只打包，不改系统）。
# 由主机 backup_s100.py 上传并执行，再用 serial get 拉回本地目录。
set -e

OUT=/tmp/s100_backup
WORKSPACE=${S100_VISION_WS:-/home/sunrise/vision_ws}
rm -rf "$OUT"
mkdir -p "$OUT"

cd "$WORKSPACE"
tar -czf "$OUT/vision_ws_install.tgz" install

cd /
tar -czf "$OUT/board_logs.tgz" \
    home/sunrise/.ros/log root/.ros/log \
    tmp/stack.log tmp/stack10.log tmp/stack_final.log \
    tmp/selftest_multi.log tmp/selftest_multi2.log \
    tmp/selftest_single.log tmp/selftest_final.log 2>/dev/null || true

# 阶段 03（BPU 性能）板端脚本、日志与结果图
cd /tmp
tar -czf "$OUT/stage03_perf.tgz" \
    bench_final.py bench_model_one.py bench_yolo.py bench_fast.py \
    bench_micro.py bench_pre2.py bench_post2.py bench_post3.py bench_post4.py \
    bench_pipe.py bench_v2.py \
    stab1440.log bench1440*.log benchnative*.log models.log parity*.log \
    official1440.log post4.log stage03_official.log kite1440.jpg \
    stage03_result_yolo11.jpg 2>/dev/null || true

cd "$WORKSPACE/src"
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
    bash -c '. /opt/ros/humble/setup.bash && cd "$1" && . install/setup.bash && ros2 pkg list | grep "^vision" | sort' sh "$WORKSPACE"
    echo "== dir sizes (MB) =="
    du -sm "$WORKSPACE/install" "$WORKSPACE/src" "$WORKSPACE/build" \
        /home/sunrise/.ros/log /root/.ros/log /tmp/s100_backup 2>/dev/null
} > "$OUT/board_state.txt" 2>&1

cd "$OUT"
md5sum *.tgz *.txt > md5sums.txt
echo "COLLECT_OK"
