from glob import glob
import os

from setuptools import setup

package_name = 'vision_perception'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        (os.path.join('share', package_name), ['package.xml']),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Ethan',
    maintainer_email='ethan@rm-vision.local',
    description='Generic image statistics for the vision workspace.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'vision_image_stats = vision_perception.stats_node:main',
        ],
    },
)
