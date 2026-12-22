"""只读健康监测：负载、内存、SoC 温度、磁盘、RTC 与系统时钟偏差。

不写任何设备，不访问 CAN，仅读 /proc、/sys 与 statvfs。
"""

import os
import shutil
import time

import rclpy
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from rclpy.node import Node

from vision_diagnostics.health_core import level_for

# Humble 的 DiagnosticStatus.level 是 `byte`，Python 侧是长度 1 的 bytes
LEVEL_VALUES = (
    DiagnosticStatus.OK, DiagnosticStatus.WARN, DiagnosticStatus.ERROR)


def _read_first_line(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.readline().strip()
    except OSError:
        return None


class HealthNode(Node):

    def __init__(self):
        super().__init__('vision_health')
        self.declare_parameter('period_s', 2.0)
        self.declare_parameter('thermal_path', '/sys/class/thermal/thermal_zone0/temp')
        self.declare_parameter('load_warn', 4.0)
        self.declare_parameter('temp_warn_c', 75.0)
        self.declare_parameter('disk_warn_percent', 90.0)

        self.thermal_path = self.get_parameter('thermal_path').value
        self.load_warn = float(self.get_parameter('load_warn').value)
        self.temp_warn_c = float(self.get_parameter('temp_warn_c').value)
        self.disk_warn_percent = float(self.get_parameter('disk_warn_percent').value)

        self.pub = self.create_publisher(
            DiagnosticArray, '/vision/diagnostics', 10)
        self.create_timer(float(self.get_parameter('period_s').value), self._publish)
        self.get_logger().info(
            f'params: period_s={self.get_parameter("period_s").value} '
            f'thermal_path={self.thermal_path} load_warn={self.load_warn} '
            f'temp_warn_c={self.temp_warn_c} '
            f'disk_warn_percent={self.disk_warn_percent}')

    def _status(self, name, level, message, pairs):
        status = DiagnosticStatus()
        status.name = name
        status.level = LEVEL_VALUES[level]
        status.message = message
        status.hardware_id = 'rdk-s100'
        status.values = [KeyValue(key=k, value=str(v)) for k, v in pairs]
        return status

    def _load_status(self):
        load1 = os.getloadavg()[0]
        return self._status(
            'vision/load', level_for(load1, self.load_warn, self.load_warn * 1.5),
            f'load1={load1:.2f}', [('load1', f'{load1:.2f}')])

    def _memory_status(self):
        total = available = None
        try:
            with open('/proc/meminfo', encoding='utf-8') as handle:
                for line in handle:
                    if line.startswith('MemTotal:'):
                        total = int(line.split()[1]) // 1024
                    elif line.startswith('MemAvailable:'):
                        available = int(line.split()[1]) // 1024
        except OSError:
            pass
        used_percent = (100.0 * (total - available) / total
                        if total and available is not None else 0.0)
        return self._status(
            'vision/memory', level_for(used_percent, 85.0, 95.0),
            f'used={used_percent:.0f}%',
            [('total_mib', total), ('available_mib', available)])

    def _thermal_status(self):
        raw = _read_first_line(self.thermal_path)
        temp_c = float(raw) / 1000.0 if raw else float('nan')
        return self._status(
            'vision/thermal', level_for(temp_c, self.temp_warn_c, self.temp_warn_c + 10),
            f'temp_c={temp_c:.1f}', [('temp_c', f'{temp_c:.1f}')])

    def _disk_status(self):
        usage = shutil.disk_usage('/')
        used_percent = 100.0 * usage.used / usage.total
        return self._status(
            'vision/disk', level_for(used_percent, self.disk_warn_percent, 97.0),
            f'used={used_percent:.0f}%',
            [('free_gib', f'{usage.free / 1024 ** 3:.1f}')])

    def _clock_status(self):
        rtc_raw = _read_first_line('/sys/class/rtc/rtc0/since_epoch')
        if not rtc_raw:
            return self._status('vision/clock', 2, 'rtc unavailable', [])
        skew = time.time() - float(rtc_raw)
        return self._status(
            'vision/clock', level_for(abs(skew), 5.0, 60.0),
            f'rtc_skew_s={skew:.1f}', [('rtc_skew_s', f'{skew:.1f}')])

    def _publish(self):
        array = DiagnosticArray()
        array.header.stamp = self.get_clock().now().to_msg()
        array.status = [
            self._load_status(),
            self._memory_status(),
            self._thermal_status(),
            self._disk_status(),
            self._clock_status(),
        ]
        self.pub.publish(array)
        self.get_logger().info(
            'health: ' + ', '.join(f'{s.name}={s.message}' for s in array.status))


def main(args=None):
    rclpy.init(args=args)
    node = HealthNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
