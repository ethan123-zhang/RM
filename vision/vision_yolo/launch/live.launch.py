from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('device', default_value='/dev/video0'),
        Node(package='vision_yolo', executable='monitor', output='screen',
             respawn=True, respawn_delay=1.0),
        Node(package='vision_uvc', executable='camera', output='screen',
             parameters=[{'device': LaunchConfiguration('device')}],
             respawn=True, respawn_delay=1.0),
        Node(package='vision_yolo', executable='detector', output='screen',
             respawn=True, respawn_delay=1.0),
    ])
