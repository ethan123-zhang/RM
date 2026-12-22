"""合成图像源：无相机硬件时给视觉链路提供确定性输入（阶段 05 换成 MVS SDK）。"""

import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image


class PatternCamera(Node):

    def __init__(self):
        super().__init__('vision_pattern_camera')
        self.declare_parameter('width', 320)
        self.declare_parameter('height', 240)
        self.declare_parameter('fps', 5.0)
        self.declare_parameter('frame_id', 'vision_camera_bench')

        self.width = int(self.get_parameter('width').value)
        self.height = int(self.get_parameter('height').value)
        self.fps = float(self.get_parameter('fps').value)
        self.frame_id = self.get_parameter('frame_id').value
        self._frames = 0

        self.pub = self.create_publisher(Image, '/vision/camera/image_raw', 10)
        self.timer = self.create_timer(1.0 / self.fps, self._publish)
        self.get_logger().info(
            f'params: width={self.width} height={self.height} fps={self.fps} '
            f'frame_id={self.frame_id}')

    def _publish(self):
        image = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        ramp = np.linspace(0, 255, self.width, dtype=np.uint8)
        image[:, :, 0] = ramp[np.newaxis, :]
        image[:, :, 1] = np.linspace(0, 255, self.height, dtype=np.uint8)[:, np.newaxis]
        bar_x = (self._frames * 7) % self.width
        image[:, bar_x:bar_x + 8, 2] = 255

        msg = Image()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = self.frame_id
        msg.height = self.height
        msg.width = self.width
        msg.encoding = 'bgr8'
        msg.is_bigendian = False
        msg.step = 3 * self.width
        msg.data = image.tobytes()
        self.pub.publish(msg)
        self._frames += 1


def main(args=None):
    rclpy.init(args=args)
    node = PatternCamera()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
