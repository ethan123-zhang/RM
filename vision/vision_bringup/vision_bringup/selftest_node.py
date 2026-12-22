"""ROS 2 多线程机制自检节点（计划 02.05）。

一个发布者 + 两个订阅者，订阅回调各睡 sink_delay_ms。用 executor 与
callback_group 两个参数对照"回调能否并发"，把结论打成日志与话题：
  executor=single 或 callback_group=exclusive -> max_concurrent 恒为 1
  executor=multi 且 callback_group=reentrant -> max_concurrent 为 2
"""

import threading

import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import String

import time


class SelftestNode(Node):

    def __init__(self):
        super().__init__('vision_selftest')
        self.declare_parameter('pub_rate_hz', 5.0)
        self.declare_parameter('sink_delay_ms', 120)
        self.declare_parameter('executor', 'multi')
        self.declare_parameter('callback_group', 'reentrant')
        self.declare_parameter('report_period_s', 2.0)

        self.pub_rate_hz = self.get_parameter('pub_rate_hz').value
        self.sink_delay_s = self.get_parameter('sink_delay_ms').value / 1000.0
        self.executor_type = self.get_parameter('executor').value
        self.group_type = self.get_parameter('callback_group').value
        self.report_period_s = self.get_parameter('report_period_s').value

        self._lock = threading.Lock()
        self._active = 0
        self._max_concurrent = 0
        self._recv = 0
        self._sent = 0

        self.pub = self.create_publisher(String, '/vision/bringup/selftest', 10)
        self.report_pub = self.create_publisher(
            String, '/vision/bringup/selftest_report', 10)
        if self.group_type == 'reentrant':
            group = ReentrantCallbackGroup()
        else:
            group = MutuallyExclusiveCallbackGroup()
        self.create_subscription(
            String, '/vision/bringup/selftest', self._on_a, 10, callback_group=group)
        self.create_subscription(
            String, '/vision/bringup/selftest', self._on_b, 10, callback_group=group)

        self.create_timer(1.0 / self.pub_rate_hz, self._publish)
        self.create_timer(self.report_period_s, self._report)
        self.get_logger().info(
            f'params: pub_rate_hz={self.pub_rate_hz} sink_delay_ms='
            f'{self.sink_delay_s * 1000:.0f} executor={self.executor_type} '
            f'callback_group={self.group_type}')

    def _sink(self):
        with self._lock:
            self._active += 1
            self._max_concurrent = max(self._max_concurrent, self._active)
        time.sleep(self.sink_delay_s)
        with self._lock:
            self._active -= 1
            self._recv += 1

    def _on_a(self, _msg):
        self._sink()

    def _on_b(self, _msg):
        self._sink()

    def _publish(self):
        self.pub.publish(String(data=str(self._sent)))
        with self._lock:
            self._sent += 1

    def _report(self):
        with self._lock:
            sent, recv = self._sent, self._recv
            max_concurrent = self._max_concurrent
        text = (
            f'executor={self.executor_type} callback_group={self.group_type} '
            f'sent={sent} recv={recv} max_concurrent={max_concurrent}')
        self.get_logger().info(text)
        self.report_pub.publish(String(data=text))


def main(args=None):
    rclpy.init(args=args)
    node = SelftestNode()
    executor = (MultiThreadedExecutor() if node.executor_type == 'multi'
                else SingleThreadedExecutor())
    try:
        rclpy.spin(node, executor)
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
