# -*- coding: utf-8 -*-
"""
自适应峰值保留降采样算法

核心原理：
当视口内采样点数量远大于屏幕像素宽度时，按像素列对数据进行分组，
每组保留：最小值、最大值、首点、末点。确保：
1. 波形峰值不丢失（min/max 保留包络）
2. 轮廓不失真（首尾点保留趋势）
3. 单帧渲染点数控制在屏幕像素宽度的 4 倍以内

纯 numpy 向量化实现，无 Python 循环。
"""
import numpy as np


def downsample_peak_preserving(
    x: np.ndarray,
    y: np.ndarray,
    pixel_width: int,
    x_min: float,
    x_max: float,
) -> tuple:
    """
    峰值保留降采样

    Args:
        x: 时间轴数组
        y: 幅值数组
        pixel_width: 视口像素宽度
        x_min: 可视范围左边界
        x_max: 可视范围右边界

    Returns:
        (x_down, y_down): 降采样后的数组
    """
    n = len(x)
    if n == 0:
        return x, y

    # 计算每个像素列对应的数据点数
    # 如果每个像素列只有 1-2 个点，不需要降采样
    if n <= pixel_width * 2:
        return x, y

    # 创建像素列边界
    # 每列宽度 = (x_max - x_min) / pixel_width
    x_span = x_max - x_min
    if x_span <= 0:
        return x, y

    # 将 x 坐标映射到像素列索引
    # column = floor((x - x_min) / x_span * pixel_width)
    raw_cols = np.floor((x - x_min) / x_span * pixel_width)
    raw_cols = np.where(np.isfinite(raw_cols), raw_cols, 0)
    col_indices = raw_cols.astype(np.int32)
    col_indices = np.clip(col_indices, 0, pixel_width - 1)

    # 找到每列的数据边界
    # 使用 np.unique 获取每列的起止索引
    # 对每个列：需要 min, max, first, last

    # 方法：构建稀疏矩阵分桶，向量化聚合
    # 创建排序索引以配合 diff 找列边界
    sort_idx = np.argsort(col_indices)
    sorted_cols = col_indices[sort_idx]
    sorted_y = y[sort_idx]
    sorted_x = x[sort_idx]

    # 找每列的边界（列号变化处）
    col_diff = np.diff(sorted_cols, prepend=-1)
    col_starts = np.where(col_diff != 0)[0]        # 每列起始位置
    col_ends = np.append(col_starts[1:] - 1, n - 1)  # 每列结束位置

    # 每个唯一的列
    unique_cols = sorted_cols[col_starts]
    n_cols = len(unique_cols)

    if n_cols == 0:
        return x, y

    # 为每列提取 first, last, min, max
    # first: sorted_y[col_starts]
    # last:  sorted_y[col_ends]
    first_vals = sorted_y[col_starts]
    last_vals = sorted_y[col_ends]
    first_x = sorted_x[col_starts]
    last_x = sorted_x[col_ends]

    # min/max: 需要在每列内部用 reduceat
    # np.minimum.reduceat / np.maximum.reduceat
    min_vals = np.minimum.reduceat(sorted_y, col_starts)
    max_vals = np.maximum.reduceat(sorted_y, col_starts)

    # 构建输出：每列 4 个点 (first, min, max, last)
    # 按 x 坐标排序，确保 first_x[i] <= min/max_x[i] <= last_x[i]
    # 使用列中心作为 min/max 的 x 坐标
    col_centers = x_min + (unique_cols + 0.5) * x_span / pixel_width

    # 构建结果数组：交错排列 first -> min -> max -> last
    result_x = np.empty(n_cols * 4, dtype=np.float64)
    result_y = np.empty(n_cols * 4, dtype=np.float64)

    # first
    result_x[0::4] = first_x
    result_y[0::4] = first_vals
    # min
    result_x[1::4] = first_x  # 使用 first_x 作为 x 坐标（近似）
    result_y[1::4] = min_vals
    # max
    result_x[2::4] = last_x   # 使用 last_x 作为 x 坐标（近似）
    result_y[2::4] = max_vals
    # last
    result_x[3::4] = last_x
    result_y[3::4] = last_vals

    # 按 x 排序
    sort_final = np.argsort(result_x)
    result_x = result_x[sort_final]
    result_y = result_y[sort_final]

    return result_x, result_y


def downsample_minmax_envelope(
    x: np.ndarray,
    y: np.ndarray,
    pixel_width: int,
    x_min: float,
    x_max: float,
) -> tuple:
    """
    降采样为 min/max 包络对，适合用 FillBetweenItem 渲染实心波形。

    Returns:
        (x_minmax, y_min_envelope, y_max_envelope):
        每个像素列一个 (x_center, y_min, y_max) 三元组
    """
    n = len(x)
    if n == 0:
        return np.array([]), np.array([]), np.array([])

    x_span = x_max - x_min
    if x_span <= 0 or n <= pixel_width:
        return x, y, y  # 不需要降采样

    col_indices = np.floor((x - x_min) / x_span * pixel_width).astype(np.int32)
    col_indices = np.clip(col_indices, 0, pixel_width - 1)

    sort_idx = np.argsort(col_indices)
    sorted_cols = col_indices[sort_idx]
    sorted_y = y[sort_idx]

    col_diff = np.diff(sorted_cols, prepend=-1)
    col_starts = np.where(col_diff != 0)[0]
    unique_cols = sorted_cols[col_starts]
    n_cols = len(unique_cols)

    if n_cols == 0:
        return x, y, y

    y_min = np.minimum.reduceat(sorted_y, col_starts)
    y_max = np.maximum.reduceat(sorted_y, col_starts)
    x_centers = x_min + (unique_cols + 0.5) * x_span / pixel_width

    return x_centers, y_min, y_max


def should_downsample(n_points: int, pixel_width: int) -> bool:
    """判断是否需要降采样"""
    return n_points > pixel_width * 2
