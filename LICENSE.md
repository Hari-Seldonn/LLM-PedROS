# 许可现状与第三方来源

本次整理没有代替权利人授予新的项目统一开源许可。仓库可以作为代码展示和项目交付目录；公开上传本身不等于将全部代码统一许可为 MIT、Apache-2.0 或其他开源协议。

## 项目代码

- `ai_pkg` 与 `my_interfaces` 保留原包元数据中的 `Apache-2.0` 声明。
- `my_package` 的原始许可声明未指定，本整理版用 `LicenseRef-Unspecified` 明确记录该状态。
- 上述包元数据不是一份覆盖所有源码、模型和依赖的统一许可文本。权利人选定项目许可后，应补充相应完整文本，并核对包声明与第三方兼容性。
- 维护者字段使用中性占位信息；可由项目所有者在正式维护时填写公开联系信息。

关于 GitHub 仓库许可的说明，见 [GitHub 官方文档](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)。

## 第三方组件和模型

以下组件通过依赖安装或模型下载获取，不因本项目的整理而改变其自身许可：

| 组件 | 原始项目或许可入口 |
| --- | --- |
| ROS 2 / rclpy | https://github.com/ros2/rclpy |
| Sherpa-ONNX | https://github.com/k2-fsa/sherpa-onnx |
| 中文 14M 模型 | https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html |
| Ultralytics / YOLO26 权重 | https://www.ultralytics.com/license |
| MCP Python SDK | https://github.com/modelcontextprotocol/python-sdk |
| OpenAI Python SDK | https://github.com/openai/openai-python |
| sounddevice | https://github.com/spatialaudio/python-sounddevice |
| OpenCV | https://github.com/opencv/opencv |
| PyTorch | https://github.com/pytorch/pytorch |

DeepSeek API 是运行时可选外部服务，使用时需遵守相应服务条款。本仓库不包含 API 访问凭据，也不声称拥有第三方组件或预训练权重的版权。
