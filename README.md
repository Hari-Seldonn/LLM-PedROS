# ROS 2 语音交互行人检测与跟随指令系统
本仓库代码项目最早为作者自我学习而开发实现的部分行人检测跟踪机器人上位机代码，曾和搭载**OpenEuler**操作系统的机器人在**华为鲲鹏应用创新大赛全国总决赛中获奖**。本项目继续完善，添加了些许功能。


通过麦克风持续接收中文语音，在本地使用 Sherpa-ONNX 流式转写，通过 DeepSeek 理解检测启停意图，再经 MCP/SSE 调用 ROS 2 工具，控制 YOLO 行人检测节点。检测节点根据行人框位置和面积发布 `w/a/s/d/x` 指令，供下游底盘控制节点订阅。

本仓库包含从语音输入到运动指令发布的三个 ROS 包。底盘串口桥接与下位机固件未包含在内。当前“跟随”是逐帧检测框驱动的决策，没有持续维护目标 ID。

## 系统结构

```text
麦克风 → asr_node → /asr/final → llm_agent_node
                                    ↓ DeepSeek 意图解析
                              MCP Client / SSE
                                    ↓
                              mcp_server_node
                                    ↓ /enable
                           yolo_pedestrian_node
                                    ↓ /pedestrian_command
                           下游底盘节点（外部）
```

| 包 | 内容 |
| --- | --- |
| `ai_pkg` | ASR、LLM 智能体、MCP 服务、统一启动文件与参数 |
| `my_package` | YOLO 行人检测与检测框控制决策 |
| `my_interfaces` | 自定义消息 `Command`，字段为 `string cmd` |

## 环境

- 目标系统：Ubuntu 24.04、ROS 2 Jazzy、Python 3.12。
- 默认按 CPU 环境组织依赖；摄像头和麦克风需能被 Ubuntu 访问。
- 自由语言意图理解需要自行配置 `DEEPSEEK_API_KEY`；没有密钥时可使用完整指令白名单。
- 识别模型和检测权重不随源码上传，通过下载脚本准备。
- Windows 可用于存放和上传此目录；这里的 ROS 运行步骤面向 Ubuntu。

完整依赖和 Python 解释器说明见 [安装与编译](docs/INSTALL.md)。

## 快速启动

以下命令均在仓库根目录执行，前提是已安装 ROS 2 Jazzy 及其构建工具，详见安装文档。

```bash
source /opt/ros/jazzy/setup.bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
touch .venv/COLCON_IGNORE
python -m pip install --upgrade pip
python -m pip install -r requirements-cpu.txt
python -m pip install -r requirements.txt

python scripts/download_models.py
bash scripts/build.sh
source install/setup.bash
```

需要 DeepSeek 时，在本机复制 `.env.example` 为 `.env`，编辑并填入自己的密钥，然后显式加载：

```bash
cp .env.example .env
# 编辑 .env 后执行；此文件已被 .gitignore 排除。
set -a
source .env
set +a

ros2 launch ai_pkg voice_pedestrian.launch.py
```

启动文件默认开启四个节点，唤醒词为“机器人”。可以说“机器人，启动行人检测”或“机器人，开始跟随”；“停止跟随”等完整停止指令允许不带唤醒词。当前唤醒词采用精确前缀匹配。

无需调用 DeepSeek 的调试方法见 [使用说明](docs/USAGE.md)。修改设备、阈值和唤醒词的方法见 [参数参考](docs/PARAMETERS.md)。

## 输出接口

| Topic | 类型 | 内容 |
| --- | --- | --- |
| `/asr/partial` | `std_msgs/msg/String` | 中间转写，仅展示，不用于执行控制 |
| `/asr/final` | `std_msgs/msg/String` | 句尾确认后的完整文本 |
| `/enable` | `std_msgs/msg/Bool` | 检测启停指令 |
| `/pedestrian_status` | `std_msgs/msg/Bool` | 检测节点的软件启用状态 |
| `/pedestrian_command` | `my_interfaces/msg/Command` | `w` 前进、`a` 左转、`s` 后退、`d` 右转、`x` 停止 |
| `/llm_output` | `std_msgs/msg/String` | 工具结果与处理提示，不是语音播报 |

该接口沿用原实现。启动与关闭检测不会直接操作串口。

## 文档导航

- [安装与编译](docs/INSTALL.md)
- [启动、调试与验证](docs/USAGE.md)
- [节点、Topic 与执行逻辑](docs/ARCHITECTURE.md)
- [参数参考](docs/PARAMETERS.md)
- [模型准备](models/README.md)
- [ASR 调优与已知限制](docs/ASR_TUNING.md)
- [底盘接入与当前实现边界](docs/INTEGRATION.md)
- [本地发布版的整理变更](docs/CHANGES.md)
- [验证记录](docs/VALIDATION.md)
- [敏感信息处理](SECURITY.md)
- [许可现状与第三方来源](LICENSE.md)

## 检查源码目录

以下源码检查针对准备上传的干净目录；如果目录中已有运行用的 `.env`，会拒绝通过，以免手动上传时带入凭据。构建脚本本身不执行发布检查。

```bash
# 不需要 ROS，不调用网络或硬件。
python scripts/check_project.py

# 需要完成编译，并加载 ROS、虚拟环境与 install/setup.bash。
python scripts/check_runtime.py
```

本项目保留现有小型中文识别模型与检测决策，没有将尚未验证的 ASR 升级方案混入发布版。当前能力与验证范围以文档为准。
