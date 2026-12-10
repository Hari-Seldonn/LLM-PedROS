# 模型准备

本目录只保存模型清单和说明，不随 Git 分发二进制权重、压缩包或录音。

## 自动准备

完成 Python 依赖安装后，在仓库根目录执行：

```bash
python scripts/download_models.py
```

默认保存到 `~/.cache/voice-pedestrian-robot`，与节点和启动文件默认路径一致。也可指定位置：

```bash
python scripts/download_models.py --directory "$PWD/models"
ros2 launch ai_pkg voice_pedestrian.launch.py model_root:="$PWD/models"
```

脚本从 Sherpa 官方发布下载 ASR 压缩包，只读取允许列表中的四个普通文件；YOLO 权重使用 Ultralytics 官方下载器获取。下载前不会删除已有模型，校验失败时报告错误。

清单中的 SHA-256 是参考环境文件的指纹，用于确认复现时使用相同内容，不代表另行签发的上游签名。如果官方资产被替换，应先核对变更与来源，再更新清单。

## ASR

模型名：`sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23`。

这是用于 CPU 流式识别的小型中文模型，本次整理保留原有选择。实际使用：

```text
sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23/
├── tokens.txt
├── encoder-epoch-99-avg-1.int8.onnx
├── decoder-epoch-99-avg-1.onnx
└── joiner-epoch-99-avg-1.int8.onnx
```

官方来源：[Sherpa 模型说明](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html#csukuangfj-sherpa-onnx-streaming-zipformer-zh-14m-2023-02-23-chinese)、[发布压缩包](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23.tar.bz2)。

## YOLO

参考权重：`yolo26n.pt`，本项目仅使用 person 类别。来源：[Ultralytics YOLO26 官方文档](https://docs.ultralytics.com/models/yolo26/)。

权重加载前应确认其来源；模型相关许可见 [许可说明](../LICENSE.md)。

## 离线环境

在能联网的相同 Python 环境下载模型，再复制整个模型根目录到目标机器，使用相同 `model_root` 启动。可先检查指纹：

```bash
python scripts/download_models.py --directory /path/to/models --verify-only
```

也可以分别指定 `--only asr` 或 `--only yolo`。如果已有四个 ASR 文件，无需保留完整压缩包或其他精度版本。
