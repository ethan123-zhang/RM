"""ROS 2 最小自检：两个节点、一个话题，验证 rclpy + DDS + 多线程执行器可用。

用途：板端镜像没有 demo_nodes_cpp，用这个替代计划 01.07 的"ROS 2 示例"验收。
运行（板端）：source /opt/ros/humble/setup.bash && python3 rclpy_selftest.py
判据：3 s 内收到 >= 3 条，末行打印 SELF_TEST PASS。
"""

import threading
import time

import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import String

seen = []


class Pub(Node):
    def __init__(self):
        super().__init__("probe_pub")
        self.pub = self.create_publisher(String, "probe_topic", 10)
        self.n = 0
        self.create_timer(0.1, self.tick)

    def tick(self):
        self.n += 1
        msg = String()
        msg.data = "hello-%d" % self.n
        self.pub.publish(msg)


class Sub(Node):
    def __init__(self):
        super().__init__("probe_sub")
        self.create_subscription(String, "probe_topic", self.cb, 10)

    def cb(self, msg):
        seen.append(msg.data)


rclpy.init()
pub = Pub()
sub = Sub()
ex = MultiThreadedExecutor()
ex.add_node(pub)
ex.add_node(sub)
th = threading.Thread(target=ex.spin, daemon=True)
th.start()
time.sleep(3.0)
ex.shutdown()
print("RECEIVED", len(seen), seen[:3])
print("SELF_TEST", "PASS" if len(seen) >= 3 else "FAIL")
