import os
from glob import glob

from setuptools import find_packages, setup

package_name = 'jrk_ros2'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/config', ['config/params.yaml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='utec',
    maintainer_email='mpuchuri@utec.edu.pe',
    description='ROS 2 USB driver for the Pololu Jrk G2 motor controller.',
    license='Apache-2.0',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'jrk_node = jrk_ros2.nodes.jrk_node:main',
            'jrk_dashboard = jrk_ros2.scripts.jrk_dashboard:main',
        ],
    },
)
