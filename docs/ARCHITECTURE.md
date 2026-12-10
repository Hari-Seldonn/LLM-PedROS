# 节点、Topic 与执行逻辑

## 执行顺序

1. `asr_node` 常驻加载中文 Transducer 模型。采集线程读取单声道音频，解码线程执行流式推理，ROS 主线程发布事件。
2. 解码结果变化时发布 `/asr/partial`；检测到句尾后将非空文本发布到 `/asr/final`，随后重置当前识别流。
3. `llm_agent_node` 接收最终文本，处理唤醒词，并优先识别完整停止短语。一般请求进入有界队列，由异步工作线程处理。
4. DeepSeek 返回 `start`、`stop` 或 `none`。未配置密钥、关闭 LLM 或调用失败时，使用完整短语白名单回退。
5. 启动意图通过 MCP/SSE 调用 `start_pedestrian_detection`，由服务发布 `/enable=True`。停止意图可调用对应工具；本地完整停止短语直接发布 `/enable=False`。
6. YOLO 收到启用后打开摄像头，检测 COCO `person` 类别，选择当前帧置信度最高的检测框，发布 `Command.cmd`。

## Topic

以下名称是在默认根命名空间运行时的解析结果。源码使用部分相对名称，修改 namespace 时需同步核对参数和订阅。

| Topic | 类型 | 发布者 → 订阅者 | QoS 与含义 |
| --- | --- | --- | --- |
| `/asr/partial` | `std_msgs/msg/String` | ASR → 调试界面 | best effort，depth 1；可能重复修订 |
| `/asr/final` | `std_msgs/msg/String` | ASR → LLM | reliable，volatile，depth 10 |
| `/asr/status` | `std_msgs/msg/String` | ASR → 调试界面 | transient local，depth 1；约 2 秒心跳 |
| `/enable` | `std_msgs/msg/Bool` | MCP 或 LLM 本地停止 → YOLO | reliable，volatile，depth 10 |
| `/pedestrian_status` | `std_msgs/msg/Bool` | YOLO → MCP | 软件启停状态，depth 10 |
| `/pedestrian_command` | `my_interfaces/msg/Command` | YOLO → 外部底盘节点 | reliable，depth 10；单字段 `cmd` |
| `/llm_output` | `std_msgs/msg/String` | LLM → 调试界面 | 工具返回及处理提示，depth 10 |

`/enable` 没有锁存。应先确保检测节点已经加载模型并完成订阅，再发出启动指令；启动期间发送的早期指令可能丢失。

## MCP 工具

默认 SSE 地址为 `http://127.0.0.1:8000/sse`。MCP 是工具调用层，Topic 发布由服务工具内部执行。

| 工具 | 行为 | 返回 |
| --- | --- | --- |
| `start_pedestrian_detection` | 发布 `/enable=True` | `started` |
| `stop_pedestrian_detection` | 发布 `/enable=False` | `stopped` |
| `get_detection_status` | 读取最近一次软件状态 | `unknown/running/stopped` |

工具返回 `started/stopped` 代表已发布消息，没有等待摄像头或电机执行确认。当前 LLM 的意图集合只有启停和无操作，未将任意状态查询自动映射成第三种工具调用。

## 决策规则

先左右调整，再根据目标框面积前后调整：

| 条件 | 指令 |
| --- | --- |
| 没有行人框 | `x` |
| 框中心位于画面中心右侧带宽之外 | `d` |
| 框中心位于画面中心左侧带宽之外 | `a` |
| 框大致居中，面积大于后退阈值 | `s` |
| 框大致居中，面积小于前进阈值 | `w` |
| 框大致居中且面积在阈值之间 | `x` |

框面积只是距离代理，并非米制距离。阈值基于摄像头画面的像素尺度，换分辨率、镜头或安装位置后需要重新标定。

## 并发与请求有效期

- ASR 音频队列容量 20 个块。溢出或丢帧后重置当前句，避免拼接残缺音频。
- LLM 请求队列容量 8；队满时拒绝新请求并发布提示。
- 接收完整停止短语时递增请求代次，使先前排队或等待 LLM 的请求失效。
- 请求超过 `max_command_age` 时丢弃；工具调用期间失效时补发 `/enable=False`。
- 这些措施控制的是检测任务状态，不构成电机层急停或通信看门狗。
