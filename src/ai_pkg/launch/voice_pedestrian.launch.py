"""Launch the speech -> intent -> MCP -> pedestrian-command pipeline."""

from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    share = Path(get_package_share_directory('ai_pkg'))
    config = LaunchConfiguration('params_file')
    model_root = LaunchConfiguration('model_root')
    asr_name = 'sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23'
    arguments = [
        DeclareLaunchArgument('params_file', default_value=str(share / 'config' / 'robot.yaml')),
        DeclareLaunchArgument('model_root', default_value=str(
            Path.home() / '.cache' / 'voice-pedestrian-robot')),
        DeclareLaunchArgument('start_asr', default_value='true'),
        DeclareLaunchArgument('start_yolo', default_value='true'),
    ]
    return LaunchDescription(arguments + [
        Node(package='ai_pkg', executable='mcp_server_node',
             name='mcp_server_node', output='screen', parameters=[config]),
        Node(package='ai_pkg', executable='llm_agent_node',
             name='llm_agent_node', output='screen', parameters=[config]),
        Node(package='my_package', executable='yolo_pedestrian',
             name='yolo_pedestrian_node', output='screen',
             condition=IfCondition(LaunchConfiguration('start_yolo')),
             parameters=[config, {'model_path': ParameterValue(
                 PathJoinSubstitution([model_root, 'yolo26n.pt']), value_type=str)}]),
        Node(package='ai_pkg', executable='asr_node', name='asr_node', output='screen',
             condition=IfCondition(LaunchConfiguration('start_asr')),
             parameters=[config, {'model_dir': ParameterValue(
                 PathJoinSubstitution([model_root, asr_name]), value_type=str)}]),
    ])
