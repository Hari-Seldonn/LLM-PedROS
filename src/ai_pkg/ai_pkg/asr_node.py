"""Continuous local Chinese ASR with partial/final ROS text topics."""

from pathlib import Path
import queue
import threading
import wave

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
import sherpa_onnx
import sounddevice as sd
from std_msgs.msg import String


MODEL_NAME = 'sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23'


class AsrNode(Node):
    """Capture audio independently of decoding and ROS callbacks."""

    def __init__(self):
        super().__init__('asr_node')
        defaults = {
            'model_dir': str(Path.home() / '.cache' / 'voice-pedestrian-robot' / MODEL_NAME),
            'device': -1,
            'sample_rate': 16000,
            'chunk_seconds': 0.1,
            'num_threads': 1,
            'endpoint_silence': 1.2,
            'max_utterance_seconds': 20.0,
            'audio_file': '',
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        self.config = {name: self.get_parameter(name).value for name in defaults}
        if self.config['sample_rate'] <= 0 or self.config['num_threads'] < 1:
            raise ValueError('sample_rate and num_threads must be positive')
        if not 0.02 <= self.config['chunk_seconds'] <= 0.5:
            raise ValueError('chunk_seconds must be between 0.02 and 0.5')
        if self.config['endpoint_silence'] <= 0:
            raise ValueError('endpoint_silence must be positive')
        if self.config['max_utterance_seconds'] <= 0:
            raise ValueError('max_utterance_seconds must be positive')

        partial_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        status_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.partial_pub = self.create_publisher(String, 'asr/partial', partial_qos)
        self.final_pub = self.create_publisher(String, 'asr/final', 10)
        self.status_pub = self.create_publisher(String, 'asr/status', status_qos)
        self._events = queue.SimpleQueue()
        self._audio = queue.Queue(maxsize=20)
        self._stop = threading.Event()
        self._audio_gap = threading.Event()
        self._capture_thread = None
        self._state = 'loading'
        self._last_partial = ''
        self.create_timer(0.02, self._publish_events)
        self.create_timer(2.0, self._publish_status)
        self._publish_status()
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def _publish_status(self):
        self.status_pub.publish(String(data=self._state))

    def _publish_events(self):
        while not self._events.empty():
            kind, text = self._events.get()
            if kind == 'partial':
                self.partial_pub.publish(String(data=text))
            elif kind == 'final':
                self.final_pub.publish(String(data=text))
                self.get_logger().info(f'最终识别: {text}')
            elif kind == 'warning':
                self.get_logger().warning(text)
            else:
                self._state = text
                self._publish_status()
                if text.startswith('error:'):
                    self.get_logger().error(text)
                else:
                    self.get_logger().info(text)

    def _create_recognizer(self):
        model_dir = Path(self.config['model_dir']).expanduser()
        names = {
            'tokens': 'tokens.txt',
            'encoder': 'encoder-epoch-99-avg-1.int8.onnx',
            'decoder': 'decoder-epoch-99-avg-1.onnx',
            'joiner': 'joiner-epoch-99-avg-1.int8.onnx',
        }
        paths = {key: str(model_dir / name) for key, name in names.items()}
        missing = [path for path in paths.values() if not Path(path).is_file()]
        if missing:
            raise FileNotFoundError('缺少 ASR 模型文件: ' + ', '.join(missing))
        return sherpa_onnx.OnlineRecognizer.from_transducer(
            **paths,
            num_threads=self.config['num_threads'],
            sample_rate=16000,
            feature_dim=80,
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=max(2.4, self.config['endpoint_silence']),
            rule2_min_trailing_silence=self.config['endpoint_silence'],
            rule3_min_utterance_length=self.config['max_utterance_seconds'],
            decoding_method='greedy_search',
            provider='cpu',
        )

    def _decode(self, samples, sample_rate):
        self._stream.accept_waveform(sample_rate, samples)
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)
        text = self._recognizer.get_result(self._stream).strip()
        if text != self._last_partial:
            self._events.put(('partial', text))
            self._last_partial = text
        if self._recognizer.is_endpoint(self._stream):
            self._finish_sentence(text)

    def _finish_sentence(self, text):
        if text:
            self._events.put(('final', text))
        self._recognizer.reset(self._stream)
        self._last_partial = ''
        self._events.put(('partial', ''))

    def _capture(self):
        try:
            device = self.config['device']
            if device < 0:
                device = None
            sample_rate = self.config['sample_rate']
            try:
                sd.check_input_settings(
                    device=device, channels=1, dtype='float32', samplerate=sample_rate)
            except sd.PortAudioError:
                sample_rate = int(sd.query_devices(device, 'input')['default_samplerate'])
                sd.check_input_settings(
                    device=device, channels=1, dtype='float32', samplerate=sample_rate)
                self._events.put(('warning', f'使用设备采样率 {sample_rate} Hz，模型内部重采样'))
            frames = max(1, int(sample_rate * self.config['chunk_seconds']))
            with sd.InputStream(
                device=device, channels=1, dtype='float32', samplerate=sample_rate,
                blocksize=frames,
            ) as source:
                self._events.put(('status', f'listening: {sample_rate} Hz'))
                while not self._stop.is_set():
                    samples, overflowed = source.read(frames)
                    if overflowed:
                        self._audio_gap.set()
                    try:
                        self._audio.put_nowait((samples.reshape(-1), sample_rate))
                    except queue.Full:
                        self._audio_gap.set()
                        try:
                            self._audio.get_nowait()
                        except queue.Empty:
                            pass
                        self._audio.put_nowait((samples.reshape(-1), sample_rate))
        except Exception as exc:
            if not self._stop.is_set():
                self._events.put(('status', f'error: 麦克风采集失败: {exc}'))
                self._stop.set()
    def _read_microphone(self):
        self._capture_thread = threading.Thread(target=self._capture, daemon=True)
        self._capture_thread.start()
        while not self._stop.is_set():
            try:
                samples, sample_rate = self._audio.get(timeout=0.2)
            except queue.Empty:
                continue
            if self._audio_gap.is_set():
                self._recognizer.reset(self._stream)
                self._last_partial = ''
                self._audio_gap.clear()
                self._events.put(('partial', ''))
                self._events.put(('warning', '音频溢出，已重置本句，避免拼接不完整指令'))
            self._decode(samples, sample_rate)

    def _read_file(self):
        """Replay a WAV through the same streaming decoder for repeatable checks."""
        with wave.open(str(Path(self.config['audio_file']).expanduser()), 'rb') as audio:
            if audio.getnchannels() != 1 or audio.getsampwidth() != 2:
                raise ValueError('audio_file 必须为单声道、16-bit PCM WAV')
            rate = audio.getframerate()
            frames = max(1, int(rate * self.config['chunk_seconds']))
            self._events.put(('status', 'file_processing'))
            while not self._stop.is_set():
                data = audio.readframes(frames)
                if not data:
                    break
                self._decode(np.frombuffer(data, dtype='<i2').astype(np.float32) / 32768, rate)
            if self._stop.is_set():
                return
            self._decode(np.zeros(int(rate * 1.5), dtype=np.float32), rate)
            self._stream.input_finished()
            while self._recognizer.is_ready(self._stream):
                self._recognizer.decode_stream(self._stream)
            self._finish_sentence(self._recognizer.get_result(self._stream).strip())
            self._events.put(('status', 'file_complete'))

    def _run(self):
        try:
            self._recognizer = self._create_recognizer()
            self._stream = self._recognizer.create_stream()
            if self.config['audio_file']:
                self._read_file()
            else:
                self._read_microphone()
        except Exception as exc:
            if not self._stop.is_set():
                self._events.put(('status', f'error: 语音识别失败: {exc}'))
            self._stop.set()

    def stop(self):
        self._stop.set()
        # The capture thread owns the PortAudio stream, including its close.
        if self._capture_thread is not None:
            self._capture_thread.join(timeout=3)
        self._worker.join(timeout=3)


def main(args=None):
    rclpy.init(args=args)
    node = AsrNode()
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
