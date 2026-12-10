# 安装与编译

## 1. 系统与 ROS

目标为 Ubuntu 24.04、ROS 2 Jazzy、Python 3.12。先按 [ROS 2 Jazzy 官方安装文档](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html) 安装 ROS，以下命令不负责配置 ROS 软件源。

```bash
sudo apt update
sudo apt install -y build-essential python3-venv python3-colcon-common-extensions \
  python3-rosdep ros-jazzy-ros-base ros-jazzy-ament-cmake \
  ros-jazzy-ament-cmake-python ros-jazzy-ament-index-python \
  ros-jazzy-rosidl-default-generators ros-jazzy-std-msgs ros-jazzy-launch-ros \
  libportaudio2 libgl1 libglib2.0-0
```

如果尚未初始化 rosdep，运行一次 `sudo rosdep init`，然后 `rosdep update`。已初始化时无需重复 init。在仓库根目录执行：

```bash
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src --ignore-src --rosdistro jazzy -r -y
```

## 2. Python 环境

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
touch .venv/COLCON_IGNORE
python -m pip install --upgrade pip
python -m pip install -r requirements-cpu.txt
python -m pip install -r requirements.txt
python -m pip check
```

`--system-site-packages` 使虚拟环境能访问 ROS 的 Python 包。ROS 环境仍然需要通过 `source /opt/ros/jazzy/setup.bash` 加载。

CPU PyTorch 从其官方 CPU wheel 源安装，再安装其余依赖。ARM 或 GPU 环境需要按 [PyTorch 官方说明](https://pytorch.org/get-started/locally/) 选择对应 wheel，本仓库没有验证这两种环境。

依赖版本来自参考运行环境，核心版本如下；它们是复现版本，不是“始终最新”的声明。

| 依赖 | 版本 |
| --- | --- |
| openai | 1.109.1 |
| mcp | 2.3.0 |
| sherpa-onnx | 2.0.3 |
| sounddevice | 0.5.6 |
| numpy | 2.5.4 |
| ultralytics | 8.4.224 |
| opencv-python | 5.1.0.95 |
| torch / torchvision，CPU | 2.15.0+cpu / 0.29.2+cpu |
| typing_extensions | 4.16.0 |

MCP 代码使用 `mcp.server.mcpserver.MCPServer` 和 SSE 客户端。若更换 SDK 版本，必须重新确认这两个接口，不能假定不同版本完全兼容。

## 3. 模型与构建

```bash
python scripts/download_models.py
bash scripts/build.sh
source install/setup.bash
ros2 pkg executables ai_pkg
ros2 pkg executables my_package
ros2 interface show my_interfaces/msg/Command
python scripts/check_runtime.py
```

`build.sh` 通过虚拟环境里的 Python 执行系统 colcon，避免生成使用系统 Python、却找不到 pip 依赖的节点入口。手动构建的等价方式是：

```bash
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
PYTHONPATH="/usr/lib/python3/dist-packages:${PYTHONPATH:-}" \
python /usr/bin/colcon build --symlink-install \
  --packages-select my_interfaces my_package ai_pkg
```

这个系统包路径只对构建进程生效，不要全局 export 到运行终端，否则旧系统包可能覆盖虚拟环境依赖，例如 PyTorch 使用的 `typing_extensions`。

## 4. 每个新终端的环境

在仓库根目录执行：

```bash
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
source install/setup.bash
```

需要 LLM 的终端额外加载本地 `.env`，该文件不会自动读取。检测、ASR 均在本机进行；DeepSeek 模式会将最终指令文本发送至 DeepSeek API。

## 5. 常见依赖错误

- 找不到 `rclpy`：检查 Python 版本和 ROS setup 是否已加载。
- 找不到 `my_interfaces`：先编译接口包，并加载当前工作区的 `install/setup.bash`。
- `PortAudio library not found`：确认系统安装 `libportaudio2`，它不是仅靠 pip 安装 sounddevice 就能替代的。
- ROS 入口找不到 pip 包：重新用 `build.sh` 构建，检查入口 shebang 是否指向当前虚拟环境。
- 不需要单独安装 PyAudio；默认 ASR 使用 sounddevice。旧分段录音模式另见使用文档。
