# 启动、调试与验证

以下步骤均从仓库根目录开始，并先加载安装文档中的三个环境。默认模型根目录是 `~/.cache/voice-pedestrian-robot`。

## 完整链路

```bash
set -a
source .env
set +a
ros2 launch ai_pkg voice_pedestrian.launch.py
```

默认不开启视频窗口，便于无桌面运行。需要更换参数时复制配置文件；该副本名称以 `local` 开头，会被 Git 忽略：

```bash
cp src/ai_pkg/config/robot.yaml local.robot.yaml
# 修改 camera_index、device、wake_word、show_video 等参数。
ros2 launch ai_pkg voice_pedestrian.launch.py params_file:="$PWD/local.robot.yaml"
```

如果模型下载在其他目录：

```bash
ros2 launch ai_pkg voice_pedestrian.launch.py model_root:="$PWD/models"
```

摄像头在收到启动指令后才打开，但 YOLO 模型会在节点启动时加载。

## 不调用 DeepSeek 的调试

在 `local.robot.yaml` 将 `llm_agent_node.ros__parameters.use_llm` 设为 `false`。节点会使用完整指令白名单，支持“启动行人检测”“开始跟随”“停止跟随”等，不能替代自由语言理解。

仅测试文本到 MCP，先停用摄像头和麦克风节点：

```bash
ros2 launch ai_pkg voice_pedestrian.launch.py \
  params_file:="$PWD/local.robot.yaml" start_asr:=false start_yolo:=false
```

在另一终端观察 `/enable`，然后发布测试文本。配置中的唤醒词默认是“机器人”：

```bash
ros2 topic echo /enable
# 在另一个已加载环境的终端中执行：
ros2 topic pub --once /asr/final std_msgs/msg/String \
  "{data: '机器人，启动行人检测'}"
ros2 topic pub --once /asr/final std_msgs/msg/String "{data: '停止跟随'}"
```

没有启动 YOLO 时，上述检查只能验证启停指令发布，不能证明摄像头或检测已经工作。

## 分别启动四个节点

每条命令在独立终端执行；LLM 所在终端配置密钥。`asr_node` 和 YOLO 会使用默认缓存模型路径。

```bash
ros2 run ai_pkg mcp_server_node
ros2 run my_package yolo_pedestrian --ros-args -p show_video:=false
ros2 run ai_pkg llm_agent_node --ros-args -p input_mode:=topic -p wake_word:=机器人
ros2 run ai_pkg asr_node
```

直接启动节点不会自动加载统一 YAML；其他参数使用节点内部默认值。

## 观察结果

```bash
ros2 topic echo /asr/final
ros2 topic echo /asr/status --qos-durability transient_local
ros2 topic echo /asr/partial --qos-reliability best_effort
ros2 topic echo /llm_output
ros2 topic echo /pedestrian_status
ros2 topic echo /pedestrian_command
```

以上各命令应分别运行。`/pedestrian_status=True` 仅表示软件启用，不是摄像头健康检查。

## 麦克风选择与离线 WAV

```bash
python -c "import sounddevice as sd; print(sd.query_devices())"
ros2 run ai_pkg asr_node --ros-args -p device:=0
```

设备编号与机器相关，`0` 只是示例，请按实际列表选择。`-1` 使用系统默认输入。虚拟机中还要确认宿主机麦克风输入或 USB 透传已正确连接。

用自己的单声道、16-bit PCM WAV 复现识别：

```bash
ros2 run ai_pkg asr_node --ros-args -p audio_file:="$PWD/sample.wav"
```

文件回放完成后节点会保留运行并报告 `file_complete`，使用 Ctrl+C 结束。不要同时启动两份 ASR 向同一 Topic 发布。

## 隔离集成检查

```bash
python scripts/check_runtime.py --integration
```

此脚本使用独立 ROS 域 183、仅本机发现和 MCP 端口 18183，不启动 YOLO、摄像头、麦克风或底盘，不调用 DeepSeek。它验证真实 MCP/SSE 启动链路、本地停止和否定句处理。

可附加 `--asr-model <模型目录> --audio-file <WAV路径>` 验证真实 ASR 文件回放。脚本会先关闭控制消费者，再回放录音。

## 保留的旧输入模式

- `input_mode:=text`：从标准输入读取文字，适合直接运行单个 LLM 节点调试。
- `input_mode:=voice`：依赖 `requirements-legacy.txt`、系统 `alsa-utils` 的 `arecord` 和网络 Google ASR；它按固定时长录音，不是默认的流式识别方案。
