# -*- coding: utf-8 -*-
"""
常量定义与辅助函数

时基档位、通道配置、格式化工具等。
"""

import numpy as np

# ── 标准时基档位（秒/格）─────────────────────────────────
TIMEBASE_STEPS = [
    100e-9, 200e-9, 500e-9,
    1e-6, 2e-6, 5e-6,
    10e-6, 20e-6, 50e-6,
    100e-6, 200e-6, 500e-6,
    1e-3, 2e-3, 5e-3,
    10e-3, 20e-3, 50e-3,
    100e-3, 200e-3, 500e-3,
    1.0, 2.0, 5.0, 10.0,
]

# 水平格数
HORIZONTAL_DIVISIONS = 10

# 默认配置
DEFAULT_MAX_SAMPLES = 500_000      # 环形缓存最大点数（50kHz下约100秒，覆盖最大时基10s/div）
DEFAULT_FPS = 30                     # 最大刷新帧率
DEFAULT_CHANNEL_COUNT = 4            # 默认 4 通道

# 通道默认颜色（高对比度、适合深色背景）
CHANNEL_COLORS = [
    (255, 255, 50),   # 黄
    (50, 255, 150),   # 绿
    (50, 180, 255),   # 蓝
    (255, 100, 180),  # 粉
]

# 通道默认名称
CHANNEL_NAMES = ["CH1", "CH2", "CH3", "CH4"]


def snap_to_timebase(value: float) -> float:
    """将连续缩放值吸附到最近的时基档位"""
    best = TIMEBASE_STEPS[0]
    for step in TIMEBASE_STEPS:
        if abs(step - value) < abs(best - value):
            best = step
    return best


def format_timebase(tb: float) -> str:
    """格式化时基显示"""
    if tb >= 1.0:
        return f"{tb:.1f} s/div"
    elif tb >= 1e-3:
        return f"{tb*1e3:.1f} ms/div"
    elif tb >= 1e-6:
        return f"{tb*1e6:.1f} µs/div"
    else:
        return f"{tb*1e9:.1f} ns/div"


def format_frequency(hz: float) -> str:
    """格式化频率显示"""
    if hz >= 1e6:
        return f"{hz/1e6:.3f} MHz"
    elif hz >= 1e3:
        return f"{hz/1e3:.3f} kHz"
    else:
        return f"{hz:.3f} Hz"


def compute_view_range(viewbox_state, divisions=HORIZONTAL_DIVISIONS):
    """从 ViewBox 状态计算当前 X 视口范围"""
    x_range, _ = viewbox_state['viewRange']
    return x_range[0], x_range[1]
