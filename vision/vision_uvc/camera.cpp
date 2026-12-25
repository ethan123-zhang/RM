#include "image.hpp"
#include <std_msgs/msg/header.hpp>
#include <filesystem>
#include <opencv2/imgcodecs.hpp>
#include <linux/videodev2.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>
#include <array>
#include <condition_variable>
#include <deque>
#include <fstream>
#include <thread>

namespace {
struct Frame {
  uint32_t sequence;
  int64_t stamp;
  std::vector<uint8_t> jpeg;
  std::unique_ptr<Image> image;
  bool complete = false;
};

class Pipeline {
  using Slot = std::shared_ptr<Frame>;
  std::mutex mutex;
  std::condition_variable jobs, results;
  std::deque<Slot> pending, ordered;
  bool stopping = false;
  std::array<std::thread, 3> workers;
  std::thread sender;
  rclcpp::Publisher<Image>::SharedPtr publisher;
  rclcpp::Publisher<std_msgs::msg::Header>::SharedPtr heartbeat;
  bool audit;
  unsigned dropped = 0, failures = 0, sent = 0;

  void decode() {
    while (true) {
      std::unique_lock guard(mutex);
      jobs.wait(guard, [&]{ return stopping || !pending.empty(); });
      if (pending.empty()) return;
      auto slot = pending.front();
      pending.pop_front();
      guard.unlock();
      try {
        auto msg = std::make_unique<Image>();
        msg->header.stamp = rclcpp::Time(slot->stamp);
        msg->header.frame_id = frame_id;
        msg->height = height;
        msg->width = width;
        msg->encoding = "bgr8";
        msg->step = stride;
        msg->data.resize(height * stride);
        cv::Mat target(height, width, CV_8UC3, msg->data.data());
        auto decoded = cv::imdecode(slot->jpeg, cv::IMREAD_COLOR, &target);
        if (!decoded.empty() && decoded.data == msg->data.data())
          slot->image = std::move(msg);
      } catch (const cv::Exception &) {
        // The sender retires failed slots in order as well.
      }
      guard.lock();
      slot->complete = true;
      guard.unlock();
      results.notify_one();
    }
  }

  void publish() {
    while (true) {
      std::unique_lock guard(mutex);
      results.wait(guard, [&]{
        return ordered.empty() ? stopping : ordered.front()->complete;
      });
      if (ordered.empty()) return;
      auto slot = ordered.front();
      ordered.pop_front();
      guard.unlock();
      if (!slot->image) {
        ++failures;
        continue;
      }
      if (!rclcpp::ok()) continue;
      try {
        const auto header = slot->image->header;
        publisher->publish(std::move(slot->image));
        ++sent;
        if (sent == 1 || sent % 18 == 0) heartbeat->publish(header);
        if (audit) printf("%u %ld\n", slot->sequence, long(slot->stamp));
      } catch (const rclcpp::exceptions::RCLError &e) {
        if (rclcpp::ok()) fprintf(stderr, "publish: %s\n", e.what());
        ++failures;
      }
    }
  }

public:
  explicit Pipeline(rclcpp::Node &node)
      : publisher(node.create_publisher<Image>(topic, image_qos(node))),
        heartbeat(node.create_publisher<std_msgs::msg::Header>("/vision/camera/heartbeat", 1)),
        audit(node.declare_parameter("audit", false)) {
    for (auto &worker : workers) worker = std::thread(&Pipeline::decode, this);
    sender = std::thread(&Pipeline::publish, this);
  }
  void submit(Slot slot) {
    std::lock_guard guard(mutex);
    // Reject new arrivals at capacity. No sequence number is awaited.
    if (ordered.size() >= 12) {
      ++dropped;
      return;
    }
    ordered.push_back(slot);
    pending.push_back(std::move(slot));
    jobs.notify_one();
  }
  ~Pipeline() {
    {
      std::lock_guard guard(mutex);
      stopping = true;
    }
    jobs.notify_all();
    results.notify_one();
    for (auto &worker : workers) worker.join();
    sender.join();
    fprintf(stderr, "published=%u dropped=%u failed=%u\n", sent, dropped, failures);
  }
};

class Camera {
  int fd = -1;
  std::vector<std::pair<uint8_t *, size_t>> buffers;
  void call(unsigned long operation, void *arg) {
    if (ioctl(fd, operation, arg) < 0)
      throw std::system_error(errno, std::generic_category(), "V4L2");
  }
public:
  ~Camera() {
    if (fd < 0) return;
    int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    ioctl(fd, VIDIOC_STREAMOFF, &type);
    for (auto [data, size] : buffers) munmap(data, size);
    close(fd);
  }
  void run(rclcpp::Node &node) {
    const auto device = node.declare_parameter<std::string>("device", "/dev/video0");
    const auto name = std::filesystem::canonical(device).filename().string();
    const auto usb = "/sys/class/video4linux/" + name + "/device/../";
    std::string vendor, product;
    std::ifstream(usb + "idVendor") >> vendor;
    std::ifstream(usb + "idProduct") >> product;
    if (vendor != "1bca" || product != "28c5") throw std::runtime_error("Expected ZSKJ 1bca:28c5");
    fd = open(device.c_str(), O_RDWR | O_NONBLOCK);
    if (fd < 0) throw std::system_error(errno, std::generic_category(), device);
    v4l2_format format{};
    format.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    auto &pix = format.fmt.pix;
    pix.width = width;
    pix.height = height;
    pix.pixelformat = V4L2_PIX_FMT_MJPEG;
    call(VIDIOC_S_FMT, &format);
    v4l2_streamparm params{};
    params.type = format.type;
    auto &interval = params.parm.capture.timeperframe;
    interval = {1, 180};
    call(VIDIOC_S_PARM, &params);
    call(VIDIOC_G_PARM, &params);
    if (pix.width != width || pix.height != height || pix.pixelformat != V4L2_PIX_FMT_MJPEG ||
        !interval.numerator || interval.denominator != 180 * interval.numerator)
      throw std::runtime_error("Expected 1280x720 MJPG 180 FPS");
    v4l2_requestbuffers request{};
    request.count = 12;
    request.type = format.type;
    request.memory = V4L2_MEMORY_MMAP;
    call(VIDIOC_REQBUFS, &request);
    for (unsigned i = 0; i < request.count; ++i) {
      v4l2_buffer b{};
      b.type = format.type;
      b.memory = request.memory;
      b.index = i;
      call(VIDIOC_QUERYBUF, &b);
      auto data = mmap(nullptr, b.length, PROT_READ, MAP_SHARED, fd, b.m.offset);
      if (data == MAP_FAILED) throw std::system_error(errno, std::generic_category(), "mmap");
      buffers.emplace_back(static_cast<uint8_t *>(data), b.length);
      call(VIDIOC_QBUF, &b);
    }
    int type = format.type;
    call(VIDIOC_STREAMON, &type);
    Pipeline pipeline(node);
    RCLCPP_INFO(node.get_logger(), "vision_uvc 0.1.0 %s MJPG 1280x720 180 FPS, 3 decoders, %s", device.c_str(), topic);
    // UVC supplies monotonic timestamps. Keep a fixed offset to preserve order.
    timespec mono{};
    clock_gettime(CLOCK_MONOTONIC, &mono);
    const int64_t offset = node.now().nanoseconds() - (mono.tv_sec * 1000000000LL + mono.tv_nsec);
    int64_t last_stamp = 0;
    while (rclcpp::ok()) {
      pollfd descriptor{fd, POLLIN, 0};
      int status = poll(&descriptor, 1, 1000);
      if (status < 0 && errno == EINTR) continue;
      if (status <= 0 || !(descriptor.revents & POLLIN)) throw std::runtime_error("Camera timeout or disconnect");
      v4l2_buffer b{};
      b.type = format.type;
      b.memory = request.memory;
      if (ioctl(fd, VIDIOC_DQBUF, &b) < 0) {
        if (errno == EAGAIN || errno == EINTR) continue;
        throw std::system_error(errno, std::generic_category(), "DQBUF");
      }
      if ((b.flags & V4L2_BUF_FLAG_TIMESTAMP_MASK) != V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC)
        throw std::runtime_error("Expected monotonic camera timestamps");
      auto [data, size] = buffers.at(b.index);
      if ((b.flags & V4L2_BUF_FLAG_ERROR) || !b.bytesused || b.bytesused > size) {
        call(VIDIOC_QBUF, &b);
        continue;
      }
      auto slot = std::make_shared<Frame>();
      slot->sequence = b.sequence;
      slot->stamp = offset + b.timestamp.tv_sec * 1000000000LL + b.timestamp.tv_usec * 1000LL;
      // Several UVC frames can share a timestamp during startup.
      slot->stamp = std::max(slot->stamp, last_stamp + 1);
      last_stamp = slot->stamp;
      slot->jpeg.assign(data, data + b.bytesused);
      call(VIDIOC_QBUF, &b);
      pipeline.submit(std::move(slot));
    }
  }
};
}

int main(int argc, char **argv) {
  rclcpp::init(argc, argv);
  int status = 0;
  try {
    rclcpp::Node node("vision_uvc");
    if (node.get_parameter("use_sim_time").as_bool()) throw std::runtime_error("Real camera requires system time");
    cv::setNumThreads(1);
    Camera camera;
    camera.run(node);
  } catch (const std::exception &e) {
    fprintf(stderr, "%s\n", e.what());
    status = 1;
  }
  rclcpp::shutdown();
  return status;
}
