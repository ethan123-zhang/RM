"""订阅图像、发布灰度统计与边缘占比（阶段 02 的链路示例）。"""

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_msgs.msg import Float32MultiArray

from vision_perception.stats_core import compute_stats


class ImageStats(Node):

    def __init__(self):
        super().__init__('vision_image_stats')
        self.declare_parameter('canny_low', 60)
        self.declare_parameter('canny_high', 160)
        self.declare_parameter('downscale', 2)
        self.declare_parameter('log_period_s', 2.0)

        self.canny_low = int(self.get_parameter('canny_low').value)
        self.canny_high = int(self.get_parameter('canny_high').value)
        self.downscale = int(self.get_parameter('downscale').value)
        self.count = 0

        self.pub = self.create_publisher(
            Float32MultiArray, '/vision/perception/stats', 10)
        self.create_subscription(
            Image, '/vision/camera/image_raw', self._on_image, 10)
        self.create_timer(
            float(self.get_parameter('log_period_s').value), self._log)
        self.get_logger().info(
            f'params: canny_low={self.canny_low} canny_high={self.canny_high} '
            f'downscale={self.downscale}')

    def _on_image(self, msg):
        if msg.encoding != 'bgr8' or msg.height == 0 or msg.width == 0:
            return
        image = np.frombuffer(msg.data, dtype=np.uint8).reshape(
            msg.height, msg.width, 3)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        stats = compute_stats(
            gray, self.canny_low, self.canny_high, self.downscale)
        out = Float32MultiArray()
        out.data = list(stats)
        self.pub.publish(out)
        self.count += 1

    def _log(self):
        if self.count:
            self.get_logger().info(f'processed_frames={self.count}')
            self.count = 0


def main(args=None):
    rclpy.init(args=args)
    node = ImageStats()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
