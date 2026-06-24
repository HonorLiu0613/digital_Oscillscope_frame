# -*- coding: utf-8 -*-
"""
通道、触发、显示配置数据类
"""
from dataclasses import dataclass, field
from typing import Tuple


@dataclass
class ChannelConfig:
    """单个通道的完整配置"""
    index: int                         # 通道索引 0-3
    name: str = "CH1"                  # 通道名称（用户可自定义）
    color: Tuple[int, int, int] = (255, 255, 50)  # RGB 颜色
    visible: bool = True               # 是否显示
    line_width: float = 1.2            # 线宽

    # 垂直量程
    y_min: float = -5.0                # Y 轴下限 (V)
    y_max: float = 5.0                 # Y 轴上限 (V)
    auto_range: bool = True            # 自动量程开关

    # 垂直偏移（以屏幕格数为单位，0=屏幕中央）
    vertical_offset_div: float = 0.0

    # 垂直增益（用于缩放此通道，1.0 = 无缩放）
    vertical_gain: float = 1.0

    # 耦合方式: "DC" | "AC" | "GND"
    coupling: str = "DC"

    # 探头衰减比（1x, 10x, 100x）
    probe_attenuation: float = 1.0

    def get_effective_range(self) -> Tuple[float, float]:
        """获取考虑了偏移和增益后的有效 Y 范围"""
        span = (self.y_max - self.y_min) / self.vertical_gain
        center = (self.y_max + self.y_min) / 2 - self.vertical_offset_div * span / 10
        half = span / 2
        return (center - half, center + half)

    def volts_per_division(self) -> float:
        """计算当前 volts/div（考虑增益后）"""
        span = self.y_max - self.y_min
        return span / (10 * self.vertical_gain)


@dataclass
class TriggerConfig:
    """触发系统配置"""
    enabled: bool = True
    source_channel: int = 0            # 触发源通道
    trigger_type: str = "edge"         # "edge" | "pulse_width" | "slope"
    edge_direction: str = "rising"     # "rising" | "falling"
    trigger_level: float = 0.0         # 触发电平 (V)

    # 脉宽触发参数
    pulse_width_condition: str = ">"   # ">" | "<"
    pulse_width_sec: float = 1e-6      # 脉宽时间阈值

    # 斜率触发参数
    slope_threshold: float = 1e6       # dV/dt 阈值 (V/s)

    trigger_mode: str = "auto"         # "auto" | "normal" | "single"
    pre_trigger_ratio: float = 0.5     # 预触发比例（0-1），0.5=触发点在屏幕中央
    holdoff_sec: float = 0.0           # 触发抑制时间

    # 触发位置偏移（以屏幕百分比计，-0.5 到 +0.5）
    horizontal_offset: float = 0.0

    auto_timeout_sec: float = 0.05     # Auto 模式下无触发时的超时自动刷新


@dataclass
class DisplayConfig:
    """显示配置"""
    timebase: float = 1e-3             # 时基 (s/div)
    x_range_min: float = -5e-3         # X 轴下限
    x_range_max: float = 5e-3          # X 轴上限

    scroll_mode: str = "continuous"    # "continuous" | "triggered" | "frozen"
    y_axis_mode: str = "independent"   # "shared" | "independent"
    enable_anti_alias: bool = False    # 抗锯齿开关
    grid_visible: bool = True          # 网格显示
    max_fps: int = 30                  # 最大帧率
    max_buffer_samples: int = 100_000  # 最大缓存采样点数
