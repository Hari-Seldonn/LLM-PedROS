"""ROS text/ASR input -> DeepSeek intent -> existing MCP detection tools.

Use input_mode:=topic with the independent asr_node for continuous listening.
The original text and fixed-recording voice modes remain available.
"""

import asyncio
import json
import os
import queue
import re
import select
import subprocess
import sys
import threading
import time

from mcp import ClientSession
from mcp.client.sse import sse_client
from openai import AsyncOpenAI
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Bool, String


DEFAULT_MCP_URL = 'http://127.0.0.1:8000/sse'
AUDIO_PATH = '/tmp/ai_pkg_audio.wav'
SYSTEM_PROMPT = (
    '你是机器人指令理解助手，判断用户是否要求启动或停止行人检测/人物跟随。'
    '否定、假设、仅询问功能的句子不执行操作。'
    '只返回 JSON：{"action":"start"}、{"action":"stop"} 或 {"action":"none"}。'
)
START_COMMANDS = {
    '启动', '开启', '开始', '打开', '运行', 'start', 'on',
    '启动行人检测', '开启行人检测', '开始行人检测', '打开行人检测',
    '启动人物检测', '开启人物检测', '开始人物检测', '打开人物检测',
    '开始检测', '启动检测', '开始跟随', '启动跟随', '开始人物跟随',
    '开始跟随前面的人', '开始跟随前方的人',
}
STOP_COMMANDS = {
    '停车', '停', '停下', '停止', '关闭', '结束', '停掉', 'stop', 'off',
    '停止运行', '停止跟随', '停止人物跟随', '结束跟随', '关闭跟随',
    '停止检测', '关闭检测', '结束检测', '停止行人检测', '关闭行人检测',
    '结束行人检测', '停止人物检测', '关闭人物检测',
}


def normalize_command(text):
    """Match complete control phrases instead of keyword substrings."""
    text = re.sub(r'[\s，。！？、,.!?；;：:]+', '', text).lower()
    return re.sub(r'^(?:(?:机器人|请你|请|帮我))+', '', text)


class LlmAgentNode(Node):
    """Keep ROS input callbacks responsive while awaiting network requests."""

    def __init__(self):
        super().__init__('llm_agent_node')
        defaults = {
            'mcp_url': DEFAULT_MCP_URL,
            'record_seconds': 3.0,
            'input_mode': 'topic',
            'asr_topic': '/asr/final',
            'wake_word': '',
            'use_llm': True,
            'llm_model': 'deepseek-chat',
            'llm_timeout': 15.0,
            'max_command_age': 20.0,
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        self.config = {name: self.get_parameter(name).value for name in defaults}
        self.mcp_url = self.config['mcp_url']
        self.input_mode = self.config['input_mode']
        self.record_seconds = max(1, int(self.config['record_seconds']))
        if self.input_mode not in ('voice', 'text', 'topic'):
            self.get_logger().warning('未知 input_mode，回退为 voice')
            self.input_mode = 'voice'
        if self.config['llm_timeout'] <= 0 or self.config['max_command_age'] <= 0:
            raise ValueError('llm_timeout and max_command_age must be positive')

        api_key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
        self._llm = None
        if api_key and self.config['use_llm']:
            self._llm = AsyncOpenAI(
                api_key=api_key, base_url='https://api.deepseek.com',
                timeout=self.config['llm_timeout'], max_retries=0,
            )
        else:
            self.get_logger().warning('使用完整指令白名单解析；自由表达需要 DeepSeek')

        self.output_pub = self.create_publisher(String, 'llm_output', 10)
        self._enable_pub = self.create_publisher(Bool, 'enable', 10)
        self._requests = queue.Queue(maxsize=8)
        self._lock = threading.Lock()
        self._generation = 0
        self._shutdown = threading.Event()
        if self.input_mode == 'topic':
            self._asr_sub = self.create_subscription(
                String, self.config['asr_topic'], self._asr_callback, 10)
        else:
            self._input_thread = threading.Thread(target=self._input_loop, daemon=True)
            self._input_thread.start()
        self._thread = threading.Thread(target=self._thread_main, daemon=True)
        self._thread.start()
        self.get_logger().info(f'智能体已启动，输入模式: {self.input_mode}')

    def _asr_callback(self, msg):
        self._submit_text(msg.data)

    def _submit_text(self, text):
        text = text.strip()
        if not text or self._shutdown.is_set():
            return
        wake_word = self.config['wake_word'].strip()
        if wake_word and text.startswith(wake_word):
            text = text[len(wake_word):].strip(' ，,：:')
        elif wake_word and normalize_command(text) not in STOP_COMMANDS:
            return
        if not text:
            return
        if normalize_command(text) in STOP_COMMANDS:
            with self._lock:
                self._generation += 1
            self._disable_detection()
            self._publish('已直接下发 /enable=False 停止检测，旧请求已失效')
            return
        with self._lock:
            generation = self._generation
        request = (text, generation, time.monotonic())
        try:
            self._requests.put_nowait(request)
        except queue.Full:
            self._publish('输入队列已满，本条指令未执行，请重试')

    def _disable_detection(self):
        if rclpy.ok(context=self.context):
            self._enable_pub.publish(Bool(data=False))

    def _request_valid(self, generation, received):
        with self._lock:
            current = self._generation
        return (
            not self._shutdown.is_set()
            and generation == current
            and time.monotonic() - received <= self.config['max_command_age']
        )

    def _input_loop(self):
        if self.input_mode == 'voice':
            try:
                import speech_recognition as sr
                self._recognizer = sr.Recognizer()
            except ImportError:
                self.get_logger().warning('缺少 speech_recognition，切换为 text 模式')
                self.input_mode = 'text'
        while not self._shutdown.is_set():
            if self.input_mode == 'text':
                ready, _, _ = select.select([sys.stdin], [], [], 0.2)
                if not ready:
                    continue
                text = sys.stdin.readline()
                if not text:
                    return
            else:
                text = self._record_and_recognize()
            self._submit_text(text)

    def _record_and_recognize(self):
        import speech_recognition as sr
        try:
            proc = subprocess.run(
                ['arecord', '-q', '-f', 'S16_LE', '-r', '16000',
                 '-d', str(self.record_seconds), AUDIO_PATH],
                timeout=self.record_seconds + 3,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            if proc.returncode:
                raise RuntimeError(proc.stderr.decode(errors='replace').strip())
            with sr.AudioFile(AUDIO_PATH) as source:
                audio = self._recognizer.record(source)
            return self._recognizer.recognize_google(audio, language='zh-CN').strip()
        except sr.UnknownValueError:
            return ''
        except Exception as exc:
            self.get_logger().warning(f'分段语音输入失败: {exc}')
            self._shutdown.wait(1)
            return ''

    def _thread_main(self):
        try:
            asyncio.run(self._async_run())
        except Exception as exc:
            if not self._shutdown.is_set():
                self.get_logger().error(f'智能体网络线程异常: {exc}')

    async def _async_run(self):
        try:
            while not self._shutdown.is_set():
                try:
                    async with sse_client(self.mcp_url, timeout=5) as (read, write):
                        async with ClientSession(read, write) as session:
                            await session.initialize()
                            self.get_logger().info(f'已连接 MCP: {self.mcp_url}')
                            await self._main_loop(session)
                except Exception as exc:
                    if not self._shutdown.is_set():
                        self.get_logger().warning(f'MCP 连接异常: {exc}，稍后重试')
                        await asyncio.sleep(1)
        finally:
            if self._llm is not None:
                await self._llm.close()

    async def _main_loop(self, session):
        while not self._shutdown.is_set():
            try:
                text, generation, received = self._requests.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.05)
                continue
            if not self._request_valid(generation, received):
                continue
            self.get_logger().info(f'处理指令: {text}')
            action = await self._decide_action(text)
            if not self._request_valid(generation, received):
                self.get_logger().info('已丢弃停车前或已过期的意图结果')
                continue
            if action not in ('start', 'stop'):
                self._publish('未匹配到行人检测启停任务')
                continue
            tool = 'start_pedestrian_detection' if action == 'start' else 'stop_pedestrian_detection'
            result = await asyncio.wait_for(session.call_tool(tool, {}), timeout=10)
            if not self._request_valid(generation, received):
                self._disable_detection()
                continue
            self._publish(self._extract_text(result))

    async def _decide_action(self, text):
        if self._llm is not None:
            try:
                response = await self._llm.chat.completions.create(
                    model=self.config['llm_model'],
                    messages=[{'role': 'system', 'content': SYSTEM_PROMPT},
                              {'role': 'user', 'content': text}],
                    response_format={'type': 'json_object'},
                    stream=False,
                )
                action = json.loads(response.choices[0].message.content).get('action')
                if action in ('start', 'stop', 'none'):
                    return action
            except Exception as exc:
                self.get_logger().warning(f'LLM 解析失败，使用完整指令白名单: {exc}')
        return self._decide_action_fallback(text)

    @staticmethod
    def _decide_action_fallback(text):
        text = normalize_command(text)
        if text in STOP_COMMANDS:
            return 'stop'
        if text in START_COMMANDS:
            return 'start'
        return 'none'

    @staticmethod
    def _extract_text(result):
        parts = [block.text for block in getattr(result, 'content', [])
                 if getattr(block, 'text', None)]
        return ' '.join(parts) if parts else str(result)

    def _publish(self, text):
        if rclpy.ok(context=self.context):
            self.output_pub.publish(String(data=text))
            self.get_logger().info(text)

    def stop(self):
        with self._lock:
            self._generation += 1
        self._shutdown.set()
        self._disable_detection()
        self._thread.join(timeout=2)


def main(args=None):
    rclpy.init(args=args)
    node = LlmAgentNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.stop()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
