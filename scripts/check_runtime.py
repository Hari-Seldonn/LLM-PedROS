#!/usr/bin/env python3
"""Check ROS/runtime imports; optional isolated integration without camera or motors."""

import argparse
import importlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--integration', action='store_true')
    parser.add_argument('--asr-model', type=Path)
    parser.add_argument('--audio-file', type=Path)
    args = parser.parse_args()
    if args.integration:
        os.environ['ROS_DOMAIN_ID'] = '183'
        os.environ['ROS_LOCALHOST_ONLY'] = '1'
    for name in ('rclpy', 'std_msgs.msg', 'my_interfaces.msg', 'sherpa_onnx',
                 'sounddevice', 'numpy', 'cv2', 'torch', 'ultralytics',
                 'openai', 'mcp.client.sse', 'mcp.server.mcpserver',
                 'ai_pkg.asr_node', 'my_package.yolo_pedestrian_node'):
        importlib.import_module(name)
    print('PASS: runtime imports and generated custom message')
    if not args.integration:
        return
    import rclpy
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from std_msgs.msg import Bool, String
    from ai_pkg.llm_agent_node import LlmAgentNode
    cases = {
        '启动行人检测': 'start', '机器人开始跟随': 'start',
        '停止跟随': 'stop', '不要启动行人检测': 'none',
        '怎么启动行人检测': 'none', '你好': 'none',
    }
    for text, expected in cases.items():
        assert LlmAgentNode._decide_action_fallback(text) == expected, text
    print('PASS: complete-phrase parsing, negation and question cases')
    rclpy.init()
    node = rclpy.create_node('release_check_probe')
    enables, replies, finals, statuses = [], [], [], []
    node.create_subscription(Bool, '/enable', lambda m: enables.append(m.data), 10)
    node.create_subscription(String, '/llm_output', lambda m: replies.append(m.data), 10)
    node.create_subscription(String, '/asr/final', lambda m: finals.append(m.data), 10)
    node.create_subscription(String, '/asr/status', lambda m: statuses.append(m.data),
                             QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    final_pub = node.create_publisher(String, '/asr/final', 10)
    partial_pub = node.create_publisher(String, '/asr/partial', 10)
    processes = []
    log_files = []

    def spawn(module, parameters):
        log = tempfile.TemporaryFile(mode='w+')
        command = [sys.executable, '-m', module, '--ros-args']
        for name, value in parameters.items():
            command += ['-p', f'{name}:={value}']
        process = subprocess.Popen(command, stdout=log, stderr=log, start_new_session=True)
        processes.append(process)
        log_files.append(log)

    def wait_for(predicate, seconds=15):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.05)
            if predicate():
                return
            if any(p.poll() is not None for p in processes):
                raise RuntimeError('A checked node exited before the test completed')
        raise TimeoutError('Integration condition timed out')

    try:
        spawn('ai_pkg.mcp_server_node', {'mcp_port': 18183})
        spawn('ai_pkg.llm_agent_node', {
            'input_mode': 'topic', 'use_llm': 'false', 'wake_word': "''",
            'mcp_url': 'http://127.0.0.1:18183/sse'})
        wait_for(lambda: final_pub.get_subscription_count() >= 2)
        final_pub.publish(String(data='启动行人检测'))
        wait_for(lambda: True in enables)
        final_pub.publish(String(data='停止跟随'))
        wait_for(lambda: enables and enables[-1] is False)
        before = len(enables)
        previous_replies = len(replies)
        final_pub.publish(String(data='不要启动行人检测'))
        wait_for(lambda: len(replies) > previous_replies and '未匹配' in replies[-1])
        assert True not in enables[before:]
        print('PASS: final text -> actual MCP/SSE -> /enable=True; local stop; negation')
        # Stop control consumers before replaying an arbitrary test utterance.
        for process in processes:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
                process.wait(timeout=8)
        processes.clear()
        if args.asr_model and args.audio_file:
            finals.clear()
            statuses.clear()
            spawn('ai_pkg.asr_node', {
                'model_dir': str(args.asr_model.resolve()),
                'audio_file': str(args.audio_file.resolve())})
            wait_for(lambda: 'file_complete' in statuses and bool(finals), seconds=40)
            assert all(isinstance(text, str) and text.strip() for text in finals)
            print('PASS: actual streaming ASR WAV replay; final messages:', len(finals))
    except Exception:
        for log in log_files:
            log.flush()
            log.seek(0)
            print(log.read()[-6000:])
        raise
    finally:
        for process in processes:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for log in log_files:
            log.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
