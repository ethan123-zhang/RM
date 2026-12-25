#include "image.hpp"
#include <chrono>
#include <cstdio>

int main(int argc, char **argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<rclcpp::Node>("vision_uvc_receiver");
  auto sub = node->create_subscription<Image>(topic, image_qos(*node),
    [&](Image::ConstSharedPtr msg) {
      const auto tick = std::chrono::steady_clock::now().time_since_epoch();
      const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(tick).count();
      const bool valid = msg->width == width && msg->height == height && msg->step == stride &&
        msg->encoding == "bgr8" && msg->data.size() == height * stride && msg->header.frame_id == frame_id;
      printf("%ld %ld %ld %d\n", long(ns), long(rclcpp::Time(msg->header.stamp).nanoseconds()),
             long(node->now().nanoseconds()), valid);
    });
  rclcpp::spin(node);
  rclcpp::shutdown();
}
