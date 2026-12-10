# 参数参考

统一配置为 `src/ai_pkg/config/robot.yaml`。建议复制为仓库根目录的 `local.robot.yaml` 后修改，并通过 `params_file` 加载。

## 启动文件参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `params_file` | ai_pkg 安装目录中的 config/robot.yaml | 四个节点的参数文件 |
| `model_root` | `~/.cache/voice-pedestrian-robot` | YOLO 文件和 ASR 子目录的共同父目录 |
| `start_asr` | `true` | 是否启动 ASR 节点 |
| `start_yolo` | `true` | 是否启动 YOLO 节点 |

启动文件将根据 `model_root` 覆盖 ASR 的 `model_dir` 和 YOLO 的 `model_path`。更换模型文件名时需同步调整识别器实现及启动文件。

## asr_node

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `model_dir` | 默认模型根目录下的中文 14M 模型目录 | 直接启动节点时可覆盖 |
| `device` | `-1` | 系统默认输入；非负数为设备编号 |
| `sample_rate` | `16000` | 期望采集采样率；设备不支持时使用其默认采样率并内部重采样 |
| `chunk_seconds` | `0.1` | 音频块时长，允许 0.02～0.5 秒 |
| `num_threads` | `1` | 模型推理线程数 |
| `endpoint_silence` | `1.2` | 已识别到内容时的句尾静音阈值，秒 |
| `max_utterance_seconds` | `20.0` | 最长句段阈值，秒 |
| `audio_file` | 空字符串 | 非空时使用 PCM16 单声道 WAV 回放，替代麦克风 |

当前解码方式固定为 `greedy_search`，不支持通过 ROS 参数直接开启热词。

## llm_agent_node

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `input_mode` | `topic` | `topic/text/voice`，发布版默认 topic |
| `asr_topic` | `/asr/final` | 最终转写输入 |
| `wake_word` | 节点内部为空；统一配置为“机器人” | 精确匹配句首；完整停止短语可绕过 |
| `use_llm` | `true` | 关闭时只使用完整指令白名单 |
| `llm_model` | `deepseek-chat` | API 模型标识 |
| `llm_timeout` | `15.0` | 单次 API 超时，秒 |
| `max_command_age` | `20.0` | 请求最大有效时间，秒 |
| `mcp_url` | `http://127.0.0.1:8000/sse` | MCP/SSE 地址 |
| `record_seconds` | `3.0` | 仅旧 voice 模式使用；取整且至少 1 秒 |

密钥通过环境变量 `DEEPSEEK_API_KEY` 配置，不属于 ROS 参数。缺少密钥时会回退白名单，不使用源码中的占位密钥调用 API。

## mcp_server_node

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `mcp_host` | `127.0.0.1` | 默认仅监听本机 |
| `mcp_port` | `8000` | SSE 端口 |

修改端口时须同步修改 LLM 的 `mcp_url`。

## yolo_pedestrian_node

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `model_path` | 默认模型根目录下的 yolo26n.pt | COCO person 类别编号为 0 |
| `camera_index` | `0` | OpenCV 摄像头编号 |
| `conf_thres` | `0.55` | 检测置信度阈值 |
| `iou_thres` | `0.45` | 传给 Ultralytics 的 IoU 参数 |
| `process_rate` | `30` | 定时回调目标频率；不代表实际能达到 30 FPS |
| `show_video` | 节点内部 true；统一配置 false | 是否显示窗口 |
| `imgsz` | `320` | YOLO 推理尺寸 |
| `center_band` | `180` | 画面中心左右的像素带宽 |
| `area_forward` | `58000.0` | 框面积小于此值时前进 |
| `area_backward` | `78260.0` | 框面积大于此值时后退 |

维持 `area_forward < area_backward`，并按实际相机标定。当前代码未对所有参数组合执行完整校验。
