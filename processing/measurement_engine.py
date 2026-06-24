# -*- coding: utf-8 -*-
"""
测量引擎

功能：
1. 双十字光标测量：时间差、幅值差、频率、峰峰值
2. 自动参数测量：最大值、最小值、平均值、有效值(RMS)、
   峰峰值、频率、周期、占空比
"""
import numpy as np
from dataclasses import dataclass, field
from typing import Optional, Tuple
from config.utils import format_frequency


@dataclass
class CursorMeasurement:
    """光标测量结果"""
    # 光标 1
    cursor1_x: float = 0.0
    cursor1_y: float = 0.0
    # 光标 2
    cursor2_x: float = 0.0
    cursor2_y: float = 0.0

    @property
    def delta_t(self) -> float:
        return abs(self.cursor2_x - self.cursor1_x)

    @property
    def delta_y(self) -> float:
        return abs(self.cursor2_y - self.cursor1_y)

    @property
    def frequency(self) -> float:
        dt = self.delta_t
        return 1.0 / dt if dt > 1e-12 else 0.0

    @property
    def summary(self) -> str:
        dt = self.delta_t
        dy = self.delta_y
        freq = self.frequency
        lines = [
            f"Δt = {dt*1e6:.2f} µs" if dt < 1e-3 else f"Δt = {dt*1e3:.2f} ms",
            f"ΔV = {dy:.4f} V",
            f"1/Δt = {format_frequency(freq)}",
        ]
        return "  |  ".join(lines)


@dataclass
class AutoMeasurements:
    """自动参数测量结果"""
    channel: int = 0
    v_max: float = 0.0          # 最大值
    v_min: float = 0.0          # 最小值
    v_avg: float = 0.0          # 平均值
    v_rms: float = 0.0          # 有效值
    v_pp: float = 0.0           # 峰峰值
    frequency: float = 0.0      # 频率 (Hz)
    period: float = 0.0         # 周期 (s)
    duty_cycle: float = 0.0     # 占空比 (%)
    rise_time: float = 0.0      # 上升时间 (s, 10%-90%)
    fall_time: float = 0.0      # 下降时间 (s, 90%-10%)
    data_count: int = 0         # 有效数据点数

    def to_dict(self) -> dict:
        return {
            "Vmax": self.v_max,
            "Vmin": self.v_min,
            "Vavg": self.v_avg,
            "VRMS": self.v_rms,
            "Vpp": self.v_pp,
            "Freq": self.frequency,
            "Period": self.period,
            "Duty": self.duty_cycle,
            "Rise": self.rise_time,
            "Fall": self.fall_time,
        }


class MeasurementEngine:
    """测量引擎"""

    @staticmethod
    def compute_auto_measurements(
        timestamps: np.ndarray,
        y: np.ndarray,
        channel: int = 0,
        trigger_level: float = 0.0,
    ) -> AutoMeasurements:
        """
        计算通道的自动参数测量。

        Args:
            timestamps: 时间戳数组
            y: 通道数据数组
            channel: 通道索引
            trigger_level: 用于计算占空比/频率的参考电平

        Returns:
            AutoMeasurements 对象
        """
        result = AutoMeasurements(channel=channel)

        if len(y) == 0:
            return result

        # 过滤有限值
        mask = np.isfinite(y)
        y_finite = y[mask]
        t_finite = timestamps[mask]
        result.data_count = len(y_finite)

        if len(y_finite) < 2:
            return result

        # 基本统计
        result.v_max = float(np.max(y_finite))
        result.v_min = float(np.min(y_finite))
        result.v_avg = float(np.mean(y_finite))
        result.v_pp = result.v_max - result.v_min

        # RMS（均方根值）
        result.v_rms = float(np.sqrt(np.mean(y_finite ** 2)))

        # 频率和周期：通过过零/过电平检测
        freq, period = MeasurementEngine._measure_frequency(t_finite, y_finite, trigger_level)
        result.frequency = freq
        result.period = period

        # 上升/下降时间 (10%-90%)
        result.rise_time = MeasurementEngine._measure_rise_time(
            t_finite, y_finite, result.v_min, result.v_max
        )
        result.fall_time = MeasurementEngine._measure_fall_time(
            t_finite, y_finite, result.v_min, result.v_max
        )

        # 占空比
        if freq > 0 and period > 0:
            result.duty_cycle = MeasurementEngine._measure_duty_cycle(
                t_finite, y_finite, trigger_level
            )

        return result

    @staticmethod
    def _measure_frequency(t: np.ndarray, y: np.ndarray, level: float) -> Tuple[float, float]:
        """测量频率和周期（上升沿过电平法）"""
        # 找到上升沿跨越电平的点
        crossings = np.where((y[:-1] <= level) & (y[1:] > level))[0]
        if len(crossings) < 2:
            return 0.0, 0.0

        # 取最后几个周期求平均
        periods = np.diff(t[crossings])
        if len(periods) == 0:
            return 0.0, 0.0

        avg_period = float(np.mean(periods))
        if avg_period < 1e-12:
            return 0.0, 0.0

        return 1.0 / avg_period, avg_period

    @staticmethod
    def _measure_rise_time(
        t: np.ndarray, y: np.ndarray, v_min: float, v_max: float
    ) -> float:
        """测量上升时间 (10% → 90%)"""
        v10 = v_min + 0.1 * (v_max - v_min)
        v90 = v_min + 0.9 * (v_max - v_min)

        # 找到所有上升沿
        rising = np.where((y[:-1] <= v10) & (y[1:] > v10))[0]

        if len(rising) == 0:
            return 0.0

        # 取最后一个上升沿
        i_start = rising[-1]

        # 从 i_start 开始找首次超过 v90 的点
        future = np.where(y[i_start:] >= v90)[0]
        if len(future) == 0:
            return 0.0

        i_end = i_start + future[0]
        if i_end >= len(t):
            return 0.0

        rise = t[i_end] - t[i_start]
        return max(0.0, float(rise))

    @staticmethod
    def _measure_fall_time(
        t: np.ndarray, y: np.ndarray, v_min: float, v_max: float
    ) -> float:
        """测量下降时间 (90% → 10%)"""
        v90 = v_min + 0.9 * (v_max - v_min)
        v10 = v_min + 0.1 * (v_max - v_min)

        falling = np.where((y[:-1] >= v90) & (y[1:] < v90))[0]

        if len(falling) == 0:
            return 0.0

        i_start = falling[-1]

        future = np.where(y[i_start:] <= v10)[0]
        if len(future) == 0:
            return 0.0

        i_end = i_start + future[0]
        if i_end >= len(t):
            return 0.0

        fall = t[i_end] - t[i_start]
        return max(0.0, float(fall))

    @staticmethod
    def _measure_duty_cycle(t: np.ndarray, y: np.ndarray, level: float) -> float:
        """测量占空比（高于电平的时间占比）"""
        rising = np.where((y[:-1] <= level) & (y[1:] > level))[0]
        falling = np.where((y[:-1] >= level) & (y[1:] < level))[0]

        if len(rising) < 1 or len(falling) < 1:
            return 0.0

        # 使用最后一对完整的上升/下降沿
        # 确保 falling 在 rising 之后
        if rising[-1] < falling[-1]:
            high_time = t[falling[-1]] - t[rising[-1]]
            period = t[rising[-1]] - t[rising[-2]] if len(rising) >= 2 else 0.001

            if abs(period) < 1e-12:
                # 使用整个窗口估算周期
                period = t[-1] - t[0]

            if period > 1e-12:
                return min(100.0, max(0.0, (high_time / period) * 100.0))

        return 0.0

    @staticmethod
    def snap_to_peak(
        x: float, y_target: float,
        timestamps: np.ndarray, data: np.ndarray,
        snap_threshold_pixels: float = 10.0,
        pixel_to_data_ratio: float = 1.0,
    ) -> Tuple[float, float]:
        """
        将光标吸附到最近的波形峰值。

        Args:
            x: 光标当前 X 位置
            y_target: 当前 Y 目标
            timestamps: 时间数据
            data: 通道数据
            snap_threshold_pixels: 吸附阈值（像素）
            pixel_to_data_ratio: 像素到数据坐标的转换比

        Returns:
            (snapped_x, snapped_y)
        """
        if len(data) == 0:
            return x, y_target

        # 在 x 附近搜索峰值
        threshold = snap_threshold_pixels * pixel_to_data_ratio
        nearby = np.where(np.abs(timestamps - x) < threshold)[0]

        if len(nearby) == 0:
            return x, y_target

        # 找绝对值最大的峰值
        y_nearby = np.abs(data[nearby])
        idx_max = nearby[np.argmax(y_nearby)]

        return timestamps[idx_max], data[idx_max]
