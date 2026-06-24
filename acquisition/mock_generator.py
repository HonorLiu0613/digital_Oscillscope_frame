# -*- coding: utf-8 -*-
"""
模拟信号发生器 —— 用于无硬件环境下的调试与渲染验证

生成 4 通道模拟波形，包含：
- CH0: 纯正弦波 1kHz, ±5V —— 用于验证基本波形渲染
- CH1: 正弦波 2.5kHz, ±2.5V —— 不同频率叠加测试
- CH2: 方波 500Hz, ±3V —— 验证陡峭边沿渲染
- CH3: 锯齿波 1kHz, ±4V —— 验证线性变化渲染

所有波形叠加少量噪声，模拟真实信号特性。
可通过 Signal 参数动态调整频率、幅值、噪声等。
"""
import time
import math
import threading
import numpy as np
from PySide6.QtCore import QObject, Signal


class MockGenerator(QObject):
    """模拟信号发生器，产生多通道测试波形"""

    # 信号：发送 (timestamp, values_list)
    data_ready = Signal(float, list)

    # 批量数据信号：(timestamps_array, data_matrix_4xN)
    batch_ready = Signal(np.ndarray, np.ndarray)

    def __init__(
        self,
        sample_rate: int = 10000,
        channels: int = 4,
        batch_size: int = 200,
    ):
        """
        Args:
            sample_rate: 模拟采样率 (Hz)
            channels: 通道数
            batch_size: 每次发送的批量采样点数
        """
        super().__init__()
        self.sample_rate = sample_rate
        self.channels = channels
        self.batch_size = batch_size

        # 每个通道的波形参数 [频率Hz, 幅值V, 偏置V, 类型str, 相位rad]
        self.wave_params = [
            [500.0,    5.0,  0.0, "sine",    0.0],          # CH0: 500Hz 正弦, +/-5V
            [1500.0,   3.0,  0.0, "sine",    0.0],          # CH1: 1.5kHz 正弦, +/-3V
            [200.0,    3.5,  0.0, "square",  0.0],          # CH2: 200Hz 方波, +/-3.5V
            [3000.0,   4.0,  0.0, "sawtooth", 0.0],         # CH3: 3kHz 锯齿波, +/-4V
        ]

        self.noise_amplitude = 0.02   # 噪声幅值
        self._running = False
        self._thread = None
        self._start_time = 0.0

    def set_channel_wave(self, ch: int, freq: float, amp: float,
                          offset: float = 0.0, wave_type: str = "sine",
                          phase: float = 0.0):
        """动态修改通道波形参数"""
        if 0 <= ch < self.channels:
            self.wave_params[ch] = [freq, amp, offset, wave_type, phase]

    def start(self):
        """启动信号生成"""
        if self._running:
            return
        self._running = True
        self._start_time = time.time()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        print(f"[MockGenerator] 启动: {self.sample_rate} Hz, "
              f"{self.channels} 通道, 批量={self.batch_size}")

    def stop(self):
        """停止信号生成"""
        self._running = False
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.0)
        print("[MockGenerator] 已停止")

    def _generate_wave(self, t: float, params: list) -> float:
        """生成单个采样点的波形值"""
        freq, amp, offset, wtype, phase = params
        omega = 2.0 * math.pi * freq
        phase_total = omega * t + phase

        if wtype == "sine":
            value = math.sin(phase_total)
        elif wtype == "square":
            value = 1.0 if (phase_total % (2 * math.pi)) < math.pi else -1.0
        elif wtype == "sawtooth":
            value = 2.0 * ((phase_total % (2 * math.pi)) / (2 * math.pi)) - 1.0
        elif wtype == "triangle":
            p = (phase_total % (2 * math.pi)) / (2 * math.pi)  # 0-1
            value = 4.0 * abs(p - 0.5) * 2.0 - 1.0
        elif wtype == "dc":
            value = 0.0
        else:
            value = math.sin(phase_total)

        # 加小幅噪声
        value += np.random.normal(0, self.noise_amplitude)
        return amp * value + offset

    def _run(self):
        """后台生成线程"""
        interval = self.batch_size / self.sample_rate
        sample_interval = 1.0 / self.sample_rate
        batch_count = 0

        while self._running:
            elapsed = time.time() - self._start_time

            # 批量生成
            ts = np.zeros(self.batch_size, dtype=np.float64)
            data = np.zeros((self.channels, self.batch_size), dtype=np.float64)

            for i in range(self.batch_size):
                t = elapsed + i * sample_interval
                ts[i] = t
                for ch in range(self.channels):
                    data[ch, i] = self._generate_wave(t, self.wave_params[ch])

            # 发出批量数据
            self.batch_ready.emit(ts, data)

            batch_count += 1
            if batch_count <= 3:
                print(f"[MockGenerator] 批次 #{batch_count}: "
                      f"t=[{ts[0]:.3f}..{ts[-1]:.3f}], "
                      f"CH0={data[0,0]:.3f}..{data[0,-1]:.3f}")

            # 控制速率
            time.sleep(interval * 0.95)  # 略快于理论间隔以补偿开销
