#!/usr/bin/env python3
import time

import rclpy
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Header
from vision_yolo.msg import Detections


class Monitor(Node):
    def __init__(self):
        super().__init__('vision_stream_monitor')
        self.timeout = self.declare_parameter('timeout_s', 0.5).value
        if self.timeout <= 0:
            raise ValueError('timeout_s must be positive')
        self.last = {}
        self.started = time.monotonic()
        self.levels = {}
        self.create_subscription(Header, '/vision/camera/heartbeat',
                                 lambda msg: self.record('camera', msg), 1)
        self.create_subscription(Detections, '/vision/detections',
                                 lambda msg: self.record('detector', msg.header), 1)
        self.pub = self.create_publisher(DiagnosticArray, '/vision/diagnostics', 10)
        self.create_timer(0.1, self.check)

    def record(self, key, header):
        stamp = header.stamp.sec * 10**9 + header.stamp.nanosec
        if stamp > self.last.get(key, (0, 0))[0]:
            self.last[key] = stamp, time.monotonic()

    def check(self):
        now = time.monotonic()
        report = DiagnosticArray()
        report.header.stamp = self.get_clock().now().to_msg()
        for key in ('camera', 'detector'):
            stamp, seen = self.last.get(key, (0, self.started))
            age = now - seen
            state = DiagnosticStatus.OK
            message = 'receiving'
            if not stamp and age < 3.0:
                state, message = DiagnosticStatus.WARN, 'waiting for first frame'
            elif age >= self.timeout:
                state, message = DiagnosticStatus.ERROR, 'stream timeout'
            status = DiagnosticStatus(name='vision/' + key, level=state, message=message,
                                      hardware_id='rdk-s100')
            if stamp:
                status.values = [KeyValue(key='age_ms', value=f'{age * 1000:.1f}')]
            report.status.append(status)
            if self.levels.get(key) != state:
                detail = f'{key}: {message} stamp={stamp} age_ms={age * 1000:.1f}'
                if state == DiagnosticStatus.ERROR:
                    self.get_logger().error(detail)
                else:
                    self.get_logger().info(detail)
                self.levels[key] = state
        self.pub.publish(report)


def main():
    rclpy.init()
    node = Monitor()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
