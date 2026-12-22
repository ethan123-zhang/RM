from launch import LaunchDescription
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
import os


def generate_launch_description():
    config = os.path.join(
        get_package_share_directory('vision_bringup'), 'config', 'selftest.yaml')
    return LaunchDescription([
        Node(
            package='vision_bringup',
            executable='vision_selftest',
            name='vision_selftest',
            parameters=[config],
            output='screen',
        ),
    ])
