#pragma once
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/image.hpp>

using Image = sensor_msgs::msg::Image;
constexpr int width = 1280;
constexpr int height = 720;
constexpr int stride = width * 3;
constexpr auto topic = "/vision/camera/image_raw";
constexpr auto frame_id = "vision_camera_optical_frame";

inline rclcpp::QoS image_qos(rclcpp::Node &node) {
  rclcpp::SensorDataQoS qos;
  qos.keep_last(12);
  if (node.declare_parameter("reliable", true)) qos.reliable();
  return qos;
}
