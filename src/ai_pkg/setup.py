from glob import glob
from setuptools import find_packages, setup

package_name = 'ai_pkg'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Project contributors',
    maintainer_email='maintainer@example.com',
    description='AI 智能体包：MCP 工具服务器节点与 LLM 智能体节点',
    license='Apache-2.0',
    extras_require={
        'test': ['pytest'],
    },
    entry_points={
        'console_scripts': [
            'asr_node = ai_pkg.asr_node:main',
            'mcp_server_node = ai_pkg.mcp_server_node:main',
            'llm_agent_node = ai_pkg.llm_agent_node:main',
        ],
    },
)
