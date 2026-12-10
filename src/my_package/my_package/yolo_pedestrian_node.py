"""行人检测与跟踪控制节点（常驻，订阅 /enable 话题启停）.

节点常驻运行，通过订阅 /enable 话题 (std_msgs/Bool) 控制启停：
    - True  : 打开摄像头，开始 YOLO 行人检测
    - False : 关闭摄像头，停止检测

检测时调用 YOLO 模型检测画面中的行人(person)，根据目标框的位置与大小，
参考 detect.py 的决策逻辑产生控制指令(w/a/s/d/x)，并以自定义消息
my_interfaces/msg/Command 发布到 /pedestrian_command；同时发布
/pedestrian_status (std_msgs/Bool) 汇报当前启停状态。

指令含义:
    w: 前进   a: 左转   s: 后退   d: 右转   x: 停止
"""

from pathlib import Path

import cv2
import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool
from ultralytics import YOLO

from my_interfaces.msg import Command


class YoloPedestrianNode(Node):
    """使用 YOLO 做行人检测并发布跟踪指令的节点."""

    def __init__(self):
        super().__init__('yolo_pedestrian_node')

        # 发布自定义消息 Command(string cmd)
        self.cmd_pub = self.create_publisher(Command, 'pedestrian_command', 10)
        # 订阅 /enable 控制启停，发布 /pedestrian_status 汇报状态
        self.enable_sub = self.create_subscription(
            Bool, 'enable', self._enable_callback, 10)
        self.status_pub = self.create_publisher(Bool, 'pedestrian_status', 10)

        # 可调参数
        self.declare_parameter(
            'model_path', str(Path.home() / '.cache' / 'voice-pedestrian-robot' / 'yolo26n.pt'))
        self.declare_parameter('camera_index', 0)            # 摄像头编号
        self.declare_parameter('conf_thres', 0.55)           # 置信度阈值
        self.declare_parameter('iou_thres', 0.45)            # NMS IOU 阈值
        self.declare_parameter('process_rate', 30)         # 处理频率(Hz)
        self.declare_parameter('show_video', True)          # 是否显示检测画面(关闭可降低延迟)
        self.declare_parameter('imgsz', 320)                 # 推理输入分辨率(越小越快, CPU 建议 256/320)
        self.declare_parameter('center_band', 180)           # 居中判定带宽(像素)
        self.declare_parameter('area_forward', 58000.0)      # 面积小于该值 -> 前进 w
        self.declare_parameter('area_backward', 78260.0)     # 面积大于该值 -> 后退 s

        model_path = self.get_parameter('model_path').value
        self.camera_index = self.get_parameter('camera_index').value
        self.conf_thres = self.get_parameter('conf_thres').value
        self.iou_thres = self.get_parameter('iou_thres').value
        process_rate = self.get_parameter('process_rate').value
        self.show_video = self.get_parameter('show_video').value
        self.imgsz = self.get_parameter('imgsz').value
        self.center_band = self.get_parameter('center_band').value
        self.area_forward = self.get_parameter('area_forward').value
        self.area_backward = self.get_parameter('area_backward').value

        # 加载 YOLO 模型（常驻内存，收到 /enable 后立即开始检测）
        self.get_logger().info(f'加载模型: {model_path}')
        self.model = YOLO(model_path)

        # 摄像头延迟打开，等待 /enable 指令
        self.cap = None
        self._enabled = False

        # 定时处理
        self.timer = self.create_timer(1.0 / process_rate, self.timer_callback)
        self.get_logger().info('行人检测节点已启动（等待 /enable 指令）')
        self._publish_status()

    def _enable_callback(self, msg):
        """收到 /enable 指令，切换启停状态."""
        if msg.data and not self._enabled:
            self._enabled = True
            self._open_camera()
            self.get_logger().info('收到启动指令，开启行人检测')
            self._publish_status()
        elif not msg.data and self._enabled:
            self._enabled = False
            self._close_camera()
            self.get_logger().info('收到停止指令，关闭行人检测')
            self._publish_status()

    def _open_camera(self):
        if self.cap is None:
            self.cap = cv2.VideoCapture(self.camera_index)
            if not self.cap.isOpened():
                self.get_logger().error(f'无法打开摄像头 {self.camera_index}')

    def _close_camera(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def _publish_status(self):
        self.status_pub.publish(Bool(data=self._enabled))

    def timer_callback(self):
        """周期读取一帧、检测并发布指令."""
        if not self._enabled or self.cap is None:
            return
        ret, frame = self.cap.read()
        if not ret:
            self.get_logger().warning('读取画面失败', throttle_duration_sec=2.0)
            return

        cmd = self.decide_command(frame)
        msg = Command()
        msg.cmd = cmd
        self.cmd_pub.publish(msg)
        self.get_logger().info(f'发布指令: {cmd}')

        if self.show_video:
            self.draw_result(frame, cmd)

    def decide_command(self, frame):
        """根据目标框位置与大小返回 w/a/s/d/x 指令."""
        results = self.model.predict(
            source=frame,
            conf=self.conf_thres,
            iou=self.iou_thres,
            classes=[0],        # 只检测 person(COCO 类别 0)
            imgsz=self.imgsz,   # 缩小输入分辨率可显著降低 CPU 推理延迟
            verbose=False,
        )

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return 'x'          # 未检测到行人 -> 停止

        # 取置信度最高的目标框
        xyxy = boxes.xyxy.cpu().numpy()
        conf = boxes.conf.cpu().numpy()
        idx = int(conf.argmax())
        x1, y1, x2, y2 = xyxy[idx]

        area = (x2 - x1) * (y2 - y1)          # 目标框面积，近似距离
        box_center_x = x1 + (x2 - x1) / 2.0   # 目标框中心 x

        height, width = frame.shape[:2]
        frame_center_x = width / 2.0

        # 依据目标框位置决定左右转
        if box_center_x > frame_center_x + self.center_band:
            return 'd'          # 目标偏右 -> 右转
        if box_center_x < frame_center_x - self.center_band:
            return 'a'          # 目标偏左 -> 左转

        # 目标大致居中，按面积判断距离决定前进/后退
        if area > self.area_backward:
            return 's'          # 面积过大(太近) -> 后退
        if area < self.area_forward:
            return 'w'          # 面积过小(较远) -> 前进
        return 'x'              # 距离合适 -> 停止

    def draw_result(self, frame, cmd):
        """显示检测画面与当前指令."""
        label = f'cmd: {cmd}'
        cv2.putText(frame, label, (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
        cv2.imshow('yolo_pedestrian', frame)
        cv2.waitKey(1)

    def destroy_node(self):
        """释放资源."""
        self._close_camera()
        if self.show_video:
            cv2.destroyAllWindows()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = YoloPedestrianNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
