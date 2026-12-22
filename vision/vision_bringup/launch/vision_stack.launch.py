from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
import os


def _config(package, filename):
    return os.path.join(get_package_share_directory(package), 'config', filename)


def generate_launch_description():
    log_level = LaunchConfiguration('log_level')
    return LaunchDescription([
        DeclareLaunchArgument('log_level', default_value='info'),
        Node(
            package='vision_camera',
            executable='vision_pattern_camera',
            name='vision_pattern_camera',
            parameters=[_config('vision_camera', 'pattern_camera.yaml')],
            arguments=['--ros-args', '--log-level', log_level],
            output='screen',
        ),
        Node(
            package='vision_perception',
            executable='vision_image_stats',
            name='vision_image_stats',
            parameters=[_config('vision_perception', 'image_stats.yaml')],
            arguments=['--ros-args', '--log-level', log_level],
            output='screen',
        ),
        Node(
            package='vision_diagnostics',
            executable='vision_health',
            name='vision_health',
            parameters=[_config('vision_diagnostics', 'health.yaml')],
            arguments=['--ros-args', '--log-level', log_level],
            output='screen',
        ),
    ])
