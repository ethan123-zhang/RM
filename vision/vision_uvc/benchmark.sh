#!/bin/bash
set -e
cd "$(dirname "$0")/../../.."
source /opt/ros/humble/setup.bash
source install/setup.bash
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=72 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
bin=install/vision_uvc/lib/vision_uvc
dir=${1:?output directory required}
duration=${2:-60}
mkdir "$dir"
"$bin/receiver" >"$dir/rx" 2>"$dir/rx.log" &
rx=$!
trap 'kill -INT "$rx" 2>/dev/null || true' EXIT
sleep 1
"$bin/camera" --ros-args -p audit:=true >"$dir/tx" 2>"$dir/tx.log" &
tx=$!
trap 'kill -INT "$tx" "$rx" 2>/dev/null || true' EXIT
sleep 4
kill -0 "$tx" "$rx"
for ((i=0;i<duration;i+=5)); do
  ps -p "$tx,$rx" -o pid=,rss=,pcpu=,time= >>"$dir/resources"
  sleep 5
done
kill -INT "$tx"
wait "$tx"
sleep 1
kill -INT "$rx"
wait "$rx"
python3 src/vision/vision_uvc/report.py "$dir" "$duration"
