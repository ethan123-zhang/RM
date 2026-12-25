#!/usr/bin/env python3
import time

import cv2
import numpy as np
import rclpy
from rclpy._rclpy_pybind11 import RCLError
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile
from sensor_msgs.msg import Image, CompressedImage
from vision_yolo.msg import Box, Detections

from detector import Detector


class DetectionNode(Node):
    def __init__(self):
        super().__init__('vision_yolo')
        cv2.setNumThreads(self.declare_parameter('opencv_threads', 2).value)
        self.preview_hz = self.declare_parameter('preview_hz', 2.0).value
        self.audit = self.declare_parameter('audit', False).value
        self.detector = Detector()
        self.next_preview = 0.0
        self.results = self.create_publisher(Detections, '/vision/detections', 10)
        self.preview = self.create_publisher(CompressedImage, '/vision/preview/compressed', 1)
        self.create_subscription(Image, '/vision/camera/image_raw', self.detect, QoSProfile(depth=1))

    def detect(self, msg):
        start = time.monotonic_ns()
        if msg.encoding != 'bgr8' or msg.step < 3 * msg.width or len(msg.data) != msg.step * msg.height:
            self.get_logger().warning('Invalid BGR8 image', throttle_duration_sec=5.0)
            return
        image = np.ndarray((msg.height, msg.width, 3), np.uint8, buffer=msg.data,
                           strides=(msg.step, 3, 1))
        inputs = self.detector.pre(image)
        prepared = time.monotonic_ns()
        outputs = self.detector.run(*inputs)
        inferred = time.monotonic_ns()
        boxes, ids, scores = self.detector.post(outputs, msg.width, msg.height)
        result = Detections(header=msg.header)
        for (x, y, right, bottom), label, score in zip(boxes, ids, scores):
            result.boxes.append(Box(x_min=float(x), y_min=float(y), x_max=float(right),
                                    y_max=float(bottom), class_id=int(label), score=float(score)))
        self.results.publish(result)
        done = time.monotonic_ns()
        if self.audit:
            stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
            print(done, stamp, time.time_ns(), 1, start, prepared, inferred, len(boxes))
        now = time.monotonic()
        if self.preview_hz > 0 and now >= self.next_preview and self.preview.get_subscription_count():
            self.next_preview = now + 1 / self.preview_hz
            canvas = image.copy()
            for box in result.boxes:
                left = (int(box.x_min), int(box.y_min))
                right = (int(box.x_max), int(box.y_max))
                cv2.rectangle(canvas, left, right, (0, 255, 0), 2)
                cv2.putText(canvas, f'{box.class_id} {box.score:.2f}', left,
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            ok, encoded = cv2.imencode('.jpg', canvas)
            if ok:
                self.preview.publish(CompressedImage(header=msg.header, format='jpeg',
                                                     data=encoded.tobytes()))


def main():
    rclpy.init()
    node = DetectionNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except RCLError:
        if rclpy.ok():
            raise
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
