"""MCP 工具服务器节点（标准 MCP 协议）.

以 SSE 传输对外提供标准 MCP 服务，暴露行人检测启停工具：
    - start_pedestrian_detection  发布 /enable=True 启动行人检测
    - stop_pedestrian_detection   发布 /enable=False 停止行人检测
    - get_detection_status        查询行人检测节点运行状态

启停通过 ROS 话题 /enable (std_msgs/Bool) 下发，由 yolo_pedestrian_node
订阅执行；mcp_server_node 同时订阅 /pedestrian_status (std_msgs/Bool)
获取真实启停状态。

MCP SSE 端点默认: http://127.0.0.1:8000/sse
可用 ROS 参数覆盖: mcp_host / mcp_port
"""

import threading

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Bool
from mcp.server.mcpserver import MCPServer


class McpServerNode(Node):
    """MCP 工具服务器节点."""

    def __init__(self):
        super().__init__('mcp_server_node')

        self.declare_parameter('mcp_host', '127.0.0.1')
        self.declare_parameter('mcp_port', 8000)
        host = self.get_parameter('mcp_host').value
        port = self.get_parameter('mcp_port').value

        # 发布 /enable 控制 yolo 节点启停，订阅 /pedestrian_status 获取状态
        self._enable_pub = self.create_publisher(Bool, 'enable', 10)
        self._status = None  # None=未知, True=运行中, False=已停止
        self.create_subscription(
            Bool, 'pedestrian_status', self._status_callback, 10)

        self._mcp = MCPServer('pedestrian_detection_mcp')
        self._register_tools()

        # MCP server(SSE) 阻塞运行在独立线程，主线程跑 ROS spin
        self._sse_thread = threading.Thread(
            target=self._mcp.run,
            kwargs={'transport': 'sse', 'host': host, 'port': port},
            daemon=True,
        )
        self._sse_thread.start()

        self.get_logger().info(
            f'MCP 服务器节点已启动，SSE 端点: http://{host}:{port}/sse')

    def _status_callback(self, msg):
        self._status = msg.data

    def _register_tools(self):
        @self._mcp.tool(description='启动行人检测')
        async def start_pedestrian_detection() -> str:
            self._enable_pub.publish(Bool(data=True))
            self.get_logger().info('已发布 /enable=True 启动行人检测')
            return 'started'

        @self._mcp.tool(description='停止行人检测')
        async def stop_pedestrian_detection() -> str:
            self._enable_pub.publish(Bool(data=False))
            self.get_logger().info('已发布 /enable=False 停止行人检测')
            return 'stopped'

        @self._mcp.tool(description='查询行人检测运行状态')
        async def get_detection_status() -> str:
            if self._status is None:
                return 'unknown'
            return 'running' if self._status else 'stopped'


def main(args=None):
    rclpy.init(args=args)
    node = McpServerNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()