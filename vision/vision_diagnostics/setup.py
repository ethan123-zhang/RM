from glob import glob
import os

from setuptools import setup

package_name = 'vision_diagnostics'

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
    description='Read-only health monitoring for the vision workspace.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'vision_health = vision_diagnostics.health_node:main',
        ],
    },
)
