# -*- coding: utf-8 -*-
"""
线程安全的环形缓存

解决「前后图像交叉」问题的关键：
- 数据始终按时间戳排序
- 缓冲区回绕时正确处理连续性
- get_view() 返回的时间窗口数据保证单调递增
"""
import threading
import numpy as np


class RingBuffer:
    """线程安全的固定大小环形缓存，存储多通道时序数据"""

    def __init__(self, num_channels: int = 4, max_samples: int = 500_000):
        self.num_channels = num_channels
        self.max_samples = max_samples

        # 预分配 numpy 数组
        self._timestamps = np.zeros(max_samples, dtype=np.float64)
        self._data = np.zeros((num_channels, max_samples), dtype=np.float64)

        self._write_cursor = 0          # 下一个写入位置
        self._total_written = 0         # 历史总写入数（用于判断是否写满过）
        self._lock = threading.RLock()  # 可重入锁
        self._generation = 0            # 数据变更计数器

    def push(self, timestamp: float, values: list):
        """写入一个采样点（DAQ 线程调用）"""
        with self._lock:
            idx = self._write_cursor
            self._timestamps[idx] = timestamp
            self._data[:, idx] = values[:self.num_channels]
            self._write_cursor = (idx + 1) % self.max_samples
            self._total_written += 1
            self._generation += 1

    def push_batch(self, timestamps: np.ndarray, values: np.ndarray):
        """批量写入采样点"""
        n = len(timestamps)
        with self._lock:
            for i in range(n):
                idx = self._write_cursor
                self._timestamps[idx] = timestamps[i]
                self._data[:, idx] = values[:, i]
                self._write_cursor = (idx + 1) % self.max_samples
            self._total_written += n
            self._generation += 1

    @property
    def count(self) -> int:
        """当前有效数据点数"""
        return min(self._total_written, self.max_samples)

    @property
    def is_empty(self) -> bool:
        return self._total_written == 0

    @property
    def generation(self) -> int:
        """数据变更计数器，用于检测数据是否更新"""
        return self._generation

    def _reconstruct_contiguous(self):
        """
        将环形存储重建为按时间递增的连续数组。
        """
        count = self.count
        cursor = self._write_cursor

        if self._total_written <= self.max_samples:
            # 缓冲区未写满，数据天然连续
            ts = self._timestamps[:count].copy()
            data = self._data[:, :count].copy()
        else:
            # 缓冲区已写满回绕：拼接 [cursor:end] + [0:cursor]，保留全部历史
            ts = np.empty(count, dtype=np.float64)
            data = np.empty((self.num_channels, count), dtype=np.float64)

            tail_len = self.max_samples - cursor
            ts[:tail_len] = self._timestamps[cursor:]
            ts[tail_len:] = self._timestamps[:cursor]

            data[:, :tail_len] = self._data[:, cursor:]
            data[:, tail_len:] = self._data[:, :cursor]

        return ts, data

    def get_all(self):
        """获取全部数据（时间递增顺序）"""
        with self._lock:
            return self._reconstruct_contiguous()

    def get_view(self, t_min: float, t_max: float):
        """
        获取时间窗口 [t_min, t_max] 内的数据。

        关键优化：直接在环形存储上定位，避免全量缓冲区拷贝。
        仅在时间窗口范围内提取数据，大幅降低内存带宽消耗。

        返回 (timestamps, data_2d) 切片。
        """
        with self._lock:
            count = self.count
            if count == 0:
                return np.array([], dtype=np.float64), np.empty((self.num_channels, 0))

            cursor = self._write_cursor

            if self._total_written <= self.max_samples:
                # 缓冲区未写满，数据自然连续
                ts_seg = self._timestamps[:count]
                i_s = max(0, np.searchsorted(ts_seg, t_min, side='left') - 1)
                i_e = min(count, np.searchsorted(ts_seg, t_max, side='right') + 1)
                return ts_seg[i_s:i_e].copy(), self._data[:, i_s:i_e].copy()
            else:
                # 缓冲区已回绕，分尾段 [cursor:end] 和头段 [0:cursor]
                tail_len = self.max_samples - cursor
                head_len = cursor

                ts_tail = self._timestamps[cursor:self.max_samples]
                ts_head = self._timestamps[0:cursor]

                # 在两段中分别定位
                i_ts = max(0, np.searchsorted(ts_tail, t_min, side='left') - 1)
                i_te = min(tail_len, np.searchsorted(ts_tail, t_max, side='right') + 1)
                i_hs = max(0, np.searchsorted(ts_head, t_min, side='left') - 1)
                i_he = min(head_len, np.searchsorted(ts_head, t_max, side='right') + 1)

                # 从两段拼接结果（只拷贝窗口内数据）
                parts_ts = []
                parts_data = []
                if i_te > i_ts:
                    parts_ts.append(ts_tail[i_ts:i_te])
                    parts_data.append(self._data[:, cursor + i_ts:cursor + i_te])
                if i_he > i_hs:
                    parts_ts.append(ts_head[i_hs:i_he])
                    parts_data.append(self._data[:, i_hs:i_he])

                if len(parts_ts) == 0:
                    return np.array([], dtype=np.float64), np.empty((self.num_channels, 0))
                elif len(parts_ts) == 1:
                    return np.asarray(parts_ts[0]), np.asarray(parts_data[0])
                else:
                    return (np.concatenate(parts_ts),
                            np.concatenate(parts_data, axis=1))

    def get_latest_timestamp(self) -> float:
        """获取最新数据的时间戳"""
        with self._lock:
            if self._total_written == 0:
                return 0.0
            idx = (self._write_cursor - 1) % self.max_samples
            return self._timestamps[idx]

    def get_channel_data(self, channel: int):
        """获取单通道全部数据"""
        with self._lock:
            ts, data = self._reconstruct_contiguous()
            return ts, data[channel, :]

    def clear(self):
        """清空缓冲区"""
        with self._lock:
            self._timestamps.fill(0)
            self._data.fill(0)
            self._write_cursor = 0
            self._total_written = 0

    def resize(self, new_max_samples: int):
        """调整缓冲区大小（会丢失所有数据）"""
        with self._lock:
            self.max_samples = new_max_samples
            self._timestamps = np.zeros(new_max_samples, dtype=np.float64)
            self._data = np.zeros((self.num_channels, new_max_samples), dtype=np.float64)
            self._write_cursor = 0
            self._total_written = 0
