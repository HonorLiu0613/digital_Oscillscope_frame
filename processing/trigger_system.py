# -*- coding: utf-8 -*-
"""
触发系统

支持：
- 边沿触发（上升沿/下降沿）
- 脉宽触发（大于/小于指定时长）
- 斜率触发（dV/dt 超过阈值）
- 三种模式：Auto / Normal / Single
- 预触发/后触发比例控制
- 触发抑制（holdoff）
"""
import numpy as np
from dataclasses import dataclass
from typing import Optional
from config.channel_config import TriggerConfig


@dataclass
class TriggerEvent:
    """触发事件"""
    timestamp: float
    index: int           # 在原始数据中的索引
    channel: int
    level: float
    edge: str            # "rising" | "falling"


class TriggerDetector:
    """触发检测器"""

    def __init__(self, config: TriggerConfig):
        self.config = config
        self._last_trigger_time = -float('inf')
        self._single_triggered = False  # Single 模式触发状态
        self._armed = True

    def reset(self):
        """重置触发状态"""
        self._last_trigger_time = -float('inf')
        self._single_triggered = False
        self._armed = True

    def arm(self):
        """预备触发（Single 模式下重新预备）"""
        self._single_triggered = False
        self._armed = True

    def detect(
        self,
        timestamps: np.ndarray,
        data: np.ndarray,  # shape (n_channels, n_samples)
    ) -> Optional[TriggerEvent]:
        """
        在数据中检测触发事件。

        Args:
            timestamps: 时间戳数组
            data: 多通道数据，shape (n_channels, n_samples)

        Returns:
            触发事件，或 None
        """
        cfg = self.config
        if not cfg.enabled:
            return None

        n = len(timestamps)
        if n < 3:
            return None

        ch = cfg.source_channel
        if ch >= data.shape[0]:
            return None

        y = data[ch, :]

        # 检查 holdoff
        if timestamps[-1] - self._last_trigger_time < cfg.holdoff_sec:
            return None

        # 根据触发类型检测
        if cfg.trigger_type == "edge":
            event_idx = self._detect_edge(timestamps, y)
        elif cfg.trigger_type == "pulse_width":
            event_idx = self._detect_pulse_width(timestamps, y)
        elif cfg.trigger_type == "slope":
            event_idx = self._detect_slope(timestamps, y)
        else:
            return None

        if event_idx is not None and event_idx < n:
            event = TriggerEvent(
                timestamp=timestamps[event_idx],
                index=event_idx,
                channel=ch,
                level=cfg.trigger_level,
                edge=cfg.edge_direction,
            )
            self._last_trigger_time = timestamps[event_idx]

            if cfg.trigger_mode == "single":
                self._single_triggered = True
                self._armed = False

            return event

        return None

    def _detect_edge(self, t: np.ndarray, y: np.ndarray) -> Optional[int]:
        """检测边沿触发"""
        level = self.config.trigger_level
        direction = self.config.edge_direction

        # 从后往前找第一个边沿交叉点（优先最近的触发）
        for i in range(len(y) - 1, 0, -1):
            if direction == "rising":
                if y[i - 1] <= level < y[i]:
                    return i
            else:  # falling
                if y[i - 1] >= level > y[i]:
                    return i
        return None

    def _detect_pulse_width(self, t: np.ndarray, y: np.ndarray) -> Optional[int]:
        """检测脉宽触发"""
        level = self.config.trigger_level
        condition = self.config.pulse_width_condition
        target_width = self.config.pulse_width_sec
        direction = self.config.edge_direction

        # 找到所有跨电平点
        if direction == "rising":
            crossings = np.where((y[:-1] <= level) & (y[1:] > level))[0]
        else:
            crossings = np.where((y[:-1] >= level) & (y[1:] < level))[0]

        for i in range(len(crossings) - 1):
            # 从第一个交叉点到反向交叉点的宽度
            start_idx = crossings[i]
            end_idx = crossings[i + 1]
            pulse_width = t[end_idx] - t[start_idx]

            meets = (
                (condition == ">" and pulse_width > target_width) or
                (condition == "<" and pulse_width < target_width)
            )
            if meets:
                return end_idx

        return None

    def _detect_slope(self, t: np.ndarray, y: np.ndarray) -> Optional[int]:
        """检测斜率触发"""
        threshold = self.config.slope_threshold
        direction = self.config.edge_direction

        if len(t) < 2:
            return None

        dt = np.diff(t)
        dy = np.diff(y)

        with np.errstate(divide='ignore', invalid='ignore'):
            slope = np.abs(dy / np.maximum(dt, 1e-12))

        if direction == "rising":
            valid = (dy > 0) & (slope > threshold)
        else:
            valid = (dy < 0) & (slope > threshold)

        indices = np.where(valid)[0]
        if len(indices) > 0:
            # 返回最近的
            return indices[-1] + 1

        return None

    @property
    def can_trigger(self) -> bool:
        """是否可以触发"""
        cfg = self.config
        if cfg.trigger_mode == "single":
            return self._armed and not self._single_triggered
        return True

    @property
    def is_single_complete(self) -> bool:
        """Single 模式是否已完成"""
        return self.config.trigger_mode == "single" and self._single_triggered
