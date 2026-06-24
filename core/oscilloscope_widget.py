# -*- coding: utf-8 -*-
"""
示波器核心绘图组件

基于 pyqtgraph 原生 GraphicsView 渲染架构：
- 自定义 ViewBox：鼠标缩放/平移/双击/右键菜单
- 自定义 AxisItem：轴区域滚轮/拖拽
- 多通道波形渲染（降采样 + 视口裁剪）
- 触发线、光标线叠加
- 通道标签（可拖拽调整垂直偏移）
"""
import time
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal, QTimer, QPointF
from PySide6.QtGui import QColor, QFont, QPen

from acquisition.ring_buffer import RingBuffer
from processing.downsampler import downsample_peak_preserving, should_downsample
from config.channel_config import ChannelConfig, DisplayConfig, TriggerConfig
from processing.trigger_system import TriggerDetector
from processing.measurement_engine import MeasurementEngine, CursorMeasurement, AutoMeasurements
from config.utils import (
    CHANNEL_COLORS, CHANNEL_NAMES,
    TIMEBASE_STEPS, HORIZONTAL_DIVISIONS,
    DEFAULT_MAX_SAMPLES, DEFAULT_FPS,
    snap_to_timebase, format_timebase,
)


# ── 自定义 ViewBox ───────────────────────────────────────

class OscilloscopeViewBox(pg.ViewBox):
    """
    示波器主视图区域。

    交互逻辑：
    - 滚轮：以鼠标位置为中心缩放 X 轴
    - 左键拖拽：水平+垂直平移
    - 中键拖拽：仅水平平移
    - 双击：自动适配 X/Y 量程
    - 右键：弹出快捷菜单
    """

    # 信号
    mouse_moved = Signal(float, float)          # 鼠标在数据坐标中的位置
    double_clicked = Signal()                    # 双击 → 自动量程
    right_clicked = Signal(object)               # 右键 → 传递 QPoint
    wheel_zoomed = Signal(float, float, float)   # 滚轮缩放 (factor, center_x, center_y)
    view_changed = Signal()                      # 视图范围改变
    user_interaction_started = Signal()          # 用户开始交互
    user_interaction_ended = Signal()            # 用户结束交互

    def __init__(self, parent_oscilloscope=None):
        super().__init__()
        self._osc = parent_oscilloscope
        self._last_mouse_pos = None
        self._panning = False

        # 禁用默认的右键菜单和自动范围
        self.setMenuEnabled(False)
        self.setMouseEnabled(x=True, y=True)
        self.setLimits(minXRange=1e-9, maxXRange=1000.0)

        # 程序化 setXRange/setYRange 也触发 view_changed
        self.sigRangeChanged.connect(lambda *_: self.view_changed.emit())

    def mouseDragEvent(self, ev):
        """处理拖拽事件：左键=平移，中键=水平平移"""
        if ev.button() == Qt.LeftButton:
            if ev.isStart():
                self._panning = True
                self._last_mouse_pos = ev.pos()
                self.user_interaction_started.emit()
                ev.accept()
                return

            if self._panning and self._last_mouse_pos is not None:
                delta = ev.pos() - self._last_mouse_pos
                self._last_mouse_pos = ev.pos()

                # 将像素位移转换为数据坐标位移
                scale_x = abs(self.viewPixelSize()[0]) if hasattr(self, 'viewPixelSize') else 1.0
                scale_y = abs(self.viewPixelSize()[1]) if hasattr(self, 'viewPixelSize') else 1.0

                dx = -delta.x() * scale_x
                dy = delta.y() * scale_y

                # 平移视口
                x_range, y_range = self.viewRange()
                self.setXRange(x_range[0] + dx, x_range[1] + dx, padding=0)
                self.setYRange(y_range[0] + dy, y_range[1] + dy, padding=0)

                self.view_changed.emit()
                ev.accept()
                return

            if ev.isFinish():
                self._panning = False
                self._last_mouse_pos = None
                self.user_interaction_ended.emit()
                ev.accept()
                return

        elif ev.button() == Qt.MiddleButton:
            # 中键仅水平平移
            if ev.isStart():
                self._last_mouse_pos = ev.pos()
                ev.accept()
                return

            if self._last_mouse_pos is not None:
                delta = ev.pos() - self._last_mouse_pos
                self._last_mouse_pos = ev.pos()

                scale_x = self.viewPixelSize()[0] if hasattr(self, 'viewPixelSize') else 1.0
                dx = -delta.x() * scale_x

                x_range, _ = self.viewRange()
                self.setXRange(x_range[0] + dx, x_range[1] + dx, padding=0)
                self.view_changed.emit()
                ev.accept()
                return

            if ev.isFinish():
                self._last_mouse_pos = None
                ev.accept()
                return

        super().mouseDragEvent(ev)

    def mouseClickEvent(self, ev):
        """处理点击事件"""
        if ev.button() == Qt.RightButton:
            # 右键菜单
            self.right_clicked.emit(ev.screenPos().toPoint())
            ev.accept()
            return

        if ev.double():
            # 双击 → 自动量程
            self.double_clicked.emit()
            ev.accept()
            return

        super().mouseClickEvent(ev)

    def wheelEvent(self, ev, axis=None):
        """
        处理滚轮事件：以鼠标光标为中心缩放 X 轴。
        缩放过程中鼠标指向的波形点位置保持不动。
        """
        # 标记用户交互
        self.user_interaction_started.emit()

        # 获取鼠标在 ViewBox 坐标中的位置
        pos = ev.pos()
        mouse_point = self.mapToView(QPointF(pos))

        # 计算缩放因子
        delta = ev.delta()
        if delta > 0:
            factor = 0.85  # 放大（范围缩小）
        else:
            factor = 1.0 / 0.85  # 缩小（范围扩大）

        # 获取当前X范围
        x_range, y_range = self.viewRange()
        x_center = mouse_point.x()

        # 以鼠标位置为中心缩放X轴
        new_left = x_center - (x_center - x_range[0]) * factor
        new_right = x_center + (x_range[1] - x_center) * factor

        # 限幅
        if new_right - new_left > 1e-12:
            self.setXRange(new_left, new_right, padding=0)

        self.wheel_zoomed.emit(factor, mouse_point.x(), mouse_point.y())
        self.view_changed.emit()

        # 延迟标记交互结束
        QTimer.singleShot(300, self.user_interaction_ended.emit)
        ev.accept()

    def hoverEvent(self, ev):
        """鼠标移动"""
        if not ev.isExit():
            pos = self.mapToView(ev.pos())
            self.mouse_moved.emit(pos.x(), pos.y())


# ── 自定义坐标轴 ─────────────────────────────────────────

class OscilloscopeXAxis(pg.AxisItem):
    """X 轴：滚轮缩放时基，左键拖拽水平平移"""

    wheel_scaled = Signal(float)          # 缩放因子
    dragged = Signal(float)               # 平移量

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._dragging = False
        self._last_x = None

    def wheelEvent(self, ev):
        delta = ev.delta()
        factor = 0.85 if delta > 0 else 1.0 / 0.85
        self.wheel_scaled.emit(factor)
        ev.accept()

    def mouseDragEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            if ev.isStart():
                self._dragging = True
                self._last_x = ev.pos().x()
                ev.accept()
                return
            if self._dragging and self._last_x is not None:
                delta = ev.pos().x() - self._last_x
                self._last_x = ev.pos().x()
                self.dragged.emit(delta)
                ev.accept()
                return
            if ev.isFinish():
                self._dragging = False
                ev.accept()
                return
        super().mouseDragEvent(ev)


class OscilloscopeYAxis(pg.AxisItem):
    """Y 轴：滚轮缩放垂直量程，左键拖拽垂直平移"""

    wheel_scaled = Signal(float)          # 缩放因子
    dragged = Signal(float)               # 平移量

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._dragging = False
        self._last_y = None

    def wheelEvent(self, ev):
        delta = ev.delta()
        factor = 0.85 if delta > 0 else 1.0 / 0.85
        self.wheel_scaled.emit(factor)
        ev.accept()

    def mouseDragEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            if ev.isStart():
                self._dragging = True
                self._last_y = ev.pos().y()
                ev.accept()
                return
            if self._dragging and self._last_y is not None:
                delta = ev.pos().y() - self._last_y
                self._last_y = ev.pos().y()
                self.dragged.emit(delta)
                ev.accept()
                return
            if ev.isFinish():
                self._dragging = False
                ev.accept()
                return
        super().mouseDragEvent(ev)


# ── 示波器绘图组件 ───────────────────────────────────────

class OscilloscopeWidget(pg.GraphicsLayoutWidget):
    """
    示波器核心绘图组件。

    整合：自定义 ViewBox + 自定义坐标轴 + 多通道曲线 +
          触发线 + 光标线 + 通道标签 + 降采样渲染
    """

    # 状态变化信号
    timebase_changed = Signal(float)
    channel_config_changed = Signal(int)
    fps_updated = Signal(float)

    def __init__(self, num_channels: int = 4, parent=None):
        super().__init__(parent)

        self.num_channels = num_channels

        # ── 通道配置 ──
        self.channel_configs = [
            ChannelConfig(
                index=i,
                name=CHANNEL_NAMES[i],
                color=CHANNEL_COLORS[i],
            )
            for i in range(num_channels)
        ]

        # ── 显示配置 ──
        self.display_config = DisplayConfig()

        # ── 触发配置 ──
        self.trigger_config = TriggerConfig()

        # ── 环形缓存 ──
        self.buffer = RingBuffer(
            num_channels=num_channels,
            max_samples=DEFAULT_MAX_SAMPLES,
        )

        # ── 触发检测器 ──
        self.trigger_detector = TriggerDetector(self.trigger_config)

        # ── 光标测量 ──
        self.cursor_measurement = CursorMeasurement()

        # ── 渲染状态 ──
        self._is_frozen = False           # 冻结/暂停
        self._frozen_view = None          # 冻结时的视图范围
        self._frozen_ts = None            # 冻结时的数据快照（时间）
        self._frozen_data = None          # 冻结时的数据快照（通道）
        self._user_interacting = False    # 用户正在拖拽/缩放
        self._render_counter = 0
        self._last_render_time = 0
        # FPS 统计
        self._fps_frame_count = 0
        self._fps_last_time = time.time()
        # 归一化缓存（只在数据变化时重新计算）
        self._norm_gen = -1               # 上次归一化时的 buffer generation
        self._norm_ts = None              # 归一化后的时间轴
        self._norm_data = None            # 归一化后的数据

        # ── 构建 UI ──
        self._setup_plot()
        self._setup_curves()
        self._setup_cursors()
        self._setup_trigger_line()

        # ── 刷新定时器 ──
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._on_refresh)
        self._refresh_timer.start(int(1000 / DEFAULT_FPS))

        # ── ViewBox 变化时更新时基显示 ──
        self._vb.view_changed.connect(self._on_view_changed)
        self._vb.user_interaction_started.connect(self._on_user_interact_start)
        self._vb.user_interaction_ended.connect(self._on_user_interact_end)

    # ── 构建函数 ─────────────────────────────────────────

    def _setup_plot(self):
        """构建绘图区域"""
        # 自定义 ViewBox
        self._vb = OscilloscopeViewBox(parent_oscilloscope=self)
        self._vb.double_clicked.connect(self._auto_fit_and_run)
        self._vb.right_clicked.connect(self._on_right_click)
        self._vb.wheel_zoomed.connect(self._on_wheel_zoom)
        self._vb.mouse_moved.connect(self._on_mouse_move)

        # 自定义坐标轴
        self._x_axis = OscilloscopeXAxis('bottom')
        self._y_axis = OscilloscopeYAxis('left')

        # 坐标轴交互连接
        self._x_axis.wheel_scaled.connect(self._on_x_axis_wheel)
        self._x_axis.dragged.connect(self._on_x_axis_drag)
        self._y_axis.wheel_scaled.connect(self._on_y_axis_wheel)
        self._y_axis.dragged.connect(self._on_y_axis_drag)

        # PlotItem
        self._plot = pg.PlotItem(
            viewBox=self._vb,
            axisItems={'bottom': self._x_axis, 'left': self._y_axis},
        )
        self._plot.showGrid(x=True, y=True, alpha=0.3)
        self._plot.setLabel('bottom', 'Time', units='s')
        self._plot.setLabel('left', 'Voltage', units='V')

        # 添加到布局
        self.addItem(self._plot, row=0, col=0)

        # 背景色
        self._vb.setBackgroundColor(pg.mkColor(25, 25, 30))

        # 设置初始显示范围
        tb = TIMEBASE_STEPS[13]  # 1ms/div
        self._vb.setXRange(-tb * HORIZONTAL_DIVISIONS / 2,
                           tb * HORIZONTAL_DIVISIONS / 2, padding=0)
        self._vb.setYRange(-5, 5, padding=0.05)

        # ── 光标线（InfiniteLine angle=90 movable=True，对标触发线）──
        self._cursor1_line = pg.InfiniteLine(
            angle=90, movable=True,
            pen=pg.mkPen(color=(255, 220, 50), width=2.5, style=Qt.DashLine),
            label="C1", labelOpts={'color': (255, 220, 50), 'position': 0.95},
        )
        self._cursor1_line.setPos(0)
        self._cursor1_line.setZValue(1000)
        self._cursor1_line.sigPositionChanged.connect(self._on_cursor1_dragged)
        self._plot.addItem(self._cursor1_line)

        self._cursor2_line = pg.InfiniteLine(
            angle=90, movable=True,
            pen=pg.mkPen(color=(50, 200, 255), width=2.5, style=Qt.DashLine),
            label="C2", labelOpts={'color': (50, 200, 255), 'position': 0.95},
        )
        self._cursor2_line.setPos(0)
        self._cursor2_line.setZValue(1000)
        self._cursor2_line.sigPositionChanged.connect(self._on_cursor2_dragged)
        self._plot.addItem(self._cursor2_line)

        # 光标读数标签
        self._cursor_label = pg.TextItem(
            text="", color=(255, 255, 200),
            anchor=(0, 1), border=pg.mkPen(color=(100, 100, 100)),
            fill=pg.mkColor(30, 30, 30, 220),
        )
        self._cursor_label.setZValue(1001)
        self._cursor_label.hide()
        self._plot.addItem(self._cursor_label)

        self._cursors_active = False
        self._cursor1_line.hide()
        self._cursor2_line.hide()
        # 光标视口比例（0~1，固定在屏幕位置）
        self._cursor1_frac = 1.0 / 3.0
        self._cursor2_frac = 2.0 / 3.0
        print("[Oscilloscope] Cursors created (InfiniteLine movable, initially hidden)")

    def _setup_curves(self):
        """创建通道曲线"""
        self._curves = []
        for i in range(self.num_channels):
            cfg = self.channel_configs[i]
            color = cfg.color
            pen = pg.mkPen(color=color, width=cfg.line_width)
            curve = pg.PlotDataItem(pen=pen, name=cfg.name, antialias=False)
            self._plot.addItem(curve)
            self._curves.append(curve)

    def _setup_cursors(self):
        """光标已在 _setup_plot 中创建，此处仅初始化状态"""
        pass

    def _setup_trigger_line(self):
        """创建触发电平线"""
        self._trigger_line = pg.InfiniteLine(
            angle=0, movable=True,
            pen=pg.mkPen(color=(255, 100, 100), width=1.5, style=Qt.DashLine),
            label="T {value:.2f} V",
            labelOpts={'color': (255, 100, 100), 'position': 0.98},
        )
        self._trigger_line.setPos(self.trigger_config.trigger_level)
        self._trigger_line.sigPositionChanged.connect(self._on_trigger_level_changed)
        self._plot.addItem(self._trigger_line)

    # ── 数据输入接口 ──────────────────────────────────────

    def push_data(self, timestamp: float, values: list):
        """逐点写入数据"""
        self.buffer.push(timestamp, values)

    def push_data_batch(self, timestamps: np.ndarray, data: np.ndarray):
        """批量写入数据"""
        self.buffer.push_batch(timestamps, data)

    def is_buffer_empty(self) -> bool:
        return self.buffer.is_empty

    # ── 刷新渲染 ──────────────────────────────────────────

    def _on_refresh(self):
        """定时刷新波形（由定时器驱动，默认 30fps）"""
        if not self.isVisible():
            return

        # 帧率限制
        now = time.time()
        min_interval = 1.0 / self.display_config.max_fps
        if now - self._last_render_time < min_interval:
            return
        self._last_render_time = now

        if self.buffer.is_empty:
            return

        self._render_counter += 1
        if self._render_counter <= 3:
            print(f"[Oscilloscope] Render frame #{self._render_counter}, buffer={self.buffer.count}")
        self._render_waveforms()

        # FPS 统计（每秒更新一次）
        self._fps_frame_count += 1
        now = time.time()
        if now - self._fps_last_time >= 1.0:
            fps = self._fps_frame_count / (now - self._fps_last_time)
            self._fps_frame_count = 0
            self._fps_last_time = now
            self.fps_updated.emit(fps)

    @staticmethod
    def _normalize_timestamps(ts, data):
        """检测时间跳跃，去掉间隔拼接连续时间轴"""
        if len(ts) <= 2:
            return ts, data, False

        dt = np.diff(ts)
        median_dt = np.median(dt)
        if median_dt <= 0:
            return ts, data, False

        gap_mask = dt > median_dt * 5
        if not np.any(gap_mask):
            return ts, data, False

        gap_indices = np.where(gap_mask)[0] + 1
        segments = np.split(np.arange(len(ts)), gap_indices)
        new_ts = np.empty(len(ts), dtype=ts.dtype)
        new_data = np.empty_like(data)
        offset = 0.0
        dst = 0
        for seg in segments:
            seg_len = len(seg)
            seg_ts = ts[seg]
            seg_ts_norm = seg_ts - seg_ts[0] + offset
            new_ts[dst:dst + seg_len] = seg_ts_norm
            new_data[:, dst:dst + seg_len] = data[:, seg]
            offset = seg_ts_norm[-1] + median_dt
            dst += seg_len
        return new_ts[:dst], new_data[:, :dst], True

    def _render_waveforms(self):
        """渲染所有通道波形"""
        # 获取当前视口 X 范围
        x_range = self._vb.viewRange()
        x_min, x_max = x_range[0][0], x_range[0][1]

        x_span = x_max - x_min
        if x_span <= 0:
            return

        # ── 滚动模式：自动跟踪最新数据 ──
        if (self.display_config.scroll_mode == "continuous"
                and not self._is_frozen
                and not self._user_interacting):
            latest = self.buffer.get_latest_timestamp()
            if latest > 0:
                span = x_max - x_min
                x_min = latest - span
                x_max = latest
                self._vb.setXRange(x_min, x_max, padding=0)

        # 获取原始数据（或冻结快照）
        if self._is_frozen and self._frozen_ts is not None:
            raw_ts = self._frozen_ts
            raw_data = self._frozen_data
            cur_gen = -1  # 冻结数据不变，用固定 gen
        else:
            raw_ts, raw_data = self.buffer.get_all()
            cur_gen = self.buffer.generation

        if len(raw_ts) < 2:
            return

        # 仅在数据变化时重新归一化并缓存
        _data_changed = cur_gen != self._norm_gen
        if _data_changed:
            all_ts, all_data, _ = self._normalize_timestamps(raw_ts, raw_data)
            self._norm_ts = all_ts
            self._norm_data = all_data
            self._norm_gen = cur_gen
        else:
            all_ts = self._norm_ts
            all_data = self._norm_data

        if all_ts is None or len(all_ts) < 2:
            return

        # 数据变化且用户未操作时，平移到最新数据（保持当前时基）
        if _data_changed and not self._user_interacting:
            span = x_max - x_min
            x_min = all_ts[-1] - span
            x_max = all_ts[-1]
            self._vb.setXRange(x_min, x_max, padding=0)

        if all_ts is None or len(all_ts) < 2:
            return

        # 视口裁剪（在归一化后的数据上）
        mask = (all_ts >= x_min - x_span * 0.02) & (all_ts <= x_max + x_span * 0.02)
        if np.any(mask):
            ts = all_ts[mask]
            data = all_data[:, mask]
        else:
            ts = all_ts
            data = all_data

        if len(ts) < 2:
            return

        # 获取视口像素宽度
        pixel_width = self._vb.width()
        if pixel_width <= 0:
            pixel_width = 800

        # 渲染每个通道
        for i in range(self.num_channels):
            cfg = self.channel_configs[i]
            curve = self._curves[i]

            if not cfg.visible:
                curve.setVisible(False)
                continue

            y = data[i, :].copy()
            y = y * cfg.vertical_gain + cfg.vertical_offset_div * (cfg.y_max - cfg.y_min) / HORIZONTAL_DIVISIONS

            # 降采样
            if should_downsample(len(ts), pixel_width):
                x_ds, y_ds = downsample_peak_preserving(
                    ts, y, pixel_width, x_min, x_max
                )
            else:
                x_ds, y_ds = ts, y

            if len(x_ds) > 0:
                curve.setData(x_ds, y_ds)
                curve.setVisible(True)
            else:
                curve.setVisible(False)

        # 光标激活时更新读数标签位置（不移动光标线本身，保留用户拖拽位置）
        if self._cursors_active:
            self._update_cursor_label()

    # ── ViewBox 事件处理 ──────────────────────────────────

    def _on_wheel_zoom(self, factor: float, center_x: float, center_y: float):
        """滚轮缩放后更新时基显示和量程"""
        x_range = self._vb.viewRange()[0]
        tb = (x_range[1] - x_range[0]) / HORIZONTAL_DIVISIONS
        snapped = snap_to_timebase(tb)
        self.display_config.timebase = snapped
        self.timebase_changed.emit(snapped)

    def _on_view_changed(self):
        """视图改变 → 更新时基，同步光标位置"""
        x_range = self._vb.viewRange()[0]
        tb = (x_range[1] - x_range[0]) / HORIZONTAL_DIVISIONS
        if tb > 0:
            self.display_config.timebase = tb
            self.timebase_changed.emit(tb)
        if self._cursors_active:
            self._sync_cursor_positions()
            self._update_cursor_label()

    def _on_user_interact_start(self):
        """用户开始拖拽/缩放 → 暂停自动滚动"""
        self._user_interacting = True

    def _on_user_interact_end(self):
        """用户结束拖拽/缩放 → 恢复自动滚动"""
        self._user_interacting = False

    def _on_mouse_move(self, x: float, y: float):
        """鼠标移动 → 更新状态栏坐标"""
        pass  # 通过信号连接到主窗口

    def _on_right_click(self, screen_pos):
        """右键 → 弹菜单"""
        from PySide6.QtWidgets import QMenu
        menu = QMenu()

        # 暂停/继续
        if self._is_frozen:
            menu.addAction("Continue", self.toggle_freeze)
        else:
            menu.addAction("Pause", self.toggle_freeze)

        menu.addSeparator()
        menu.addAction("Clear", self.clear_all)
        menu.addAction("Auto Range", self.auto_range)
        menu.addSeparator()

        # Cursors submenu
        cursor_menu = menu.addMenu("Cursors")
        if self._cursors_active:
            cursor_menu.addAction("Snap to Peaks", self._snap_cursors_to_peaks)
            cursor_menu.addAction("Hide Cursors", self.toggle_cursors)
        else:
            cursor_menu.addAction("Show Cursors", self.toggle_cursors)

        # Export
        menu.addSeparator()
        menu.addAction("Screenshot", self._placeholder)
        menu.addAction("Export Data", self._placeholder)

        menu.exec(screen_pos)

    def _on_x_axis_wheel(self, factor: float):
        """X 轴滚轮 → 仅缩放水平时基"""
        x_range = self._vb.viewRange()[0]
        center = (x_range[0] + x_range[1]) / 2
        half = (x_range[1] - x_range[0]) / 2 * factor
        self._vb.setXRange(center - half, center + half, padding=0)
        self._vb.view_changed.emit()

    def _on_x_axis_drag(self, delta_px: float):
        """X 轴拖拽 → 抓手模式：拖左=看右边"""
        scale_x = self._vb.viewPixelSize()[0] if hasattr(self._vb, 'viewPixelSize') else 1.0
        dx = -delta_px * scale_x
        x_range = self._vb.viewRange()[0]
        self._vb.setXRange(x_range[0] + dx, x_range[1] + dx, padding=0)
        self._vb.view_changed.emit()

    def _on_y_axis_wheel(self, factor: float):
        """Y 轴滚轮 → 仅缩放垂直量程"""
        y_range = self._vb.viewRange()[1]
        center = (y_range[0] + y_range[1]) / 2
        half = (y_range[1] - y_range[0]) / 2 * factor
        self._vb.setYRange(center - half, center + half, padding=0)

    def _on_y_axis_drag(self, delta_px: float):
        """Y 轴拖拽 → 抓手模式：拖上=看下面"""
        tr = self._vb.childGroup.transform()
        scale_y = 1.0 / (tr.m22() if tr.m22() != 0 else 0.01)
        dy = delta_px * scale_y
        y_range = self._vb.viewRange()[1]
        self._vb.setYRange(y_range[0] + dy, y_range[1] + dy, padding=0)

    # ── 触发 ──────────────────────────────────────────────

    def _on_trigger_level_changed(self, line):
        """触发线被拖拽"""
        self.trigger_config.trigger_level = line.value()
        self.trigger_detector.config = self.trigger_config

    def cycle_trigger_mode(self):
        """循环切换触发模式"""
        modes = ["auto", "normal", "single"]
        idx = modes.index(self.trigger_config.trigger_mode)
        self.trigger_config.trigger_mode = modes[(idx + 1) % 3]
        self.trigger_detector.config = self.trigger_config
        if self.trigger_config.trigger_mode == "single":
            self.trigger_detector.arm()

    def cycle_trigger_type(self):
        """循环切换触发类型"""
        types = ["edge", "pulse_width", "slope"]
        idx = types.index(self.trigger_config.trigger_type)
        self.trigger_config.trigger_type = types[(idx + 1) % 3]
        self.trigger_detector.config = self.trigger_config

    # ── 光标 ──────────────────────────────────────────────

    def _on_cursor1_dragged(self, line):
        """光标 1 被拖拽 → 更新比例和测量值"""
        x_range = self._vb.viewRange()[0]
        span = x_range[1] - x_range[0]
        if span > 0:
            self._cursor1_frac = (line.value() - x_range[0]) / span
        self.cursor_measurement.cursor1_x = line.value()
        if self._cursors_active:
            self._update_cursor_label()

    def _on_cursor2_dragged(self, line):
        """光标 2 被拖拽 → 更新比例和测量值"""
        x_range = self._vb.viewRange()[0]
        span = x_range[1] - x_range[0]
        if span > 0:
            self._cursor2_frac = (line.value() - x_range[0]) / span
        self.cursor_measurement.cursor2_x = line.value()
        if self._cursors_active:
            self._update_cursor_label()

    def _update_cursor_lines(self):
        """把光标移到当前视口 1/3 和 2/3 位置，并记录比例"""
        x_range = self._vb.viewRange()[0]
        span = x_range[1] - x_range[0]
        self._cursor1_frac = 1.0 / 3.0
        self._cursor2_frac = 2.0 / 3.0
        x1 = x_range[0] + span * self._cursor1_frac
        x2 = x_range[0] + span * self._cursor2_frac
        self._cursor1_line.setPos(x1)
        self._cursor2_line.setPos(x2)
        self.cursor_measurement.cursor1_x = x1
        self.cursor_measurement.cursor2_x = x2

    def _sync_cursor_positions(self):
        """根据视口比例重算光标数据坐标（光标固定在屏幕位置）"""
        x_range = self._vb.viewRange()[0]
        span = x_range[1] - x_range[0]
        x1 = x_range[0] + span * self._cursor1_frac
        x2 = x_range[0] + span * self._cursor2_frac
        self._cursor1_line.setPos(x1)
        self._cursor2_line.setPos(x2)
        self.cursor_measurement.cursor1_x = x1
        self.cursor_measurement.cursor2_x = x2

    def _snap_cursors_to_peaks(self):
        """光标吸附到最近通道波形的峰值"""
        ts, data = self.buffer.get_all()
        if len(ts) < 4:
            return
        # 用第一个可见通道
        ch = 0
        for i in range(self.num_channels):
            if self.channel_configs[i].visible:
                ch = i
                break
        y = data[ch, :]
        x_range = self._vb.viewRange()[0]
        px_ratio = (x_range[1] - x_range[0]) / max(self._vb.width(), 1)

        from processing.measurement_engine import MeasurementEngine
        sx1, sy1 = MeasurementEngine.snap_to_peak(
            self.cursor_measurement.cursor1_x, 0, ts, y,
            snap_threshold_pixels=20, pixel_to_data_ratio=px_ratio,
        )
        sx2, sy2 = MeasurementEngine.snap_to_peak(
            self.cursor_measurement.cursor2_x, 0, ts, y,
            snap_threshold_pixels=20, pixel_to_data_ratio=px_ratio,
        )
        self._cursor1_line.setPos(sx1)
        self._cursor2_line.setPos(sx2)
        self.cursor_measurement.cursor1_x = sx1
        self.cursor_measurement.cursor2_x = sx2

    def _update_cursor_label(self):
        """更新光标读数标签（固定在视口顶部）"""
        if self._cursor_label is None or not self._cursors_active:
            return
        cm = self.cursor_measurement
        text = f"dt={cm.delta_t*1e6:.1f}us  1/dt={cm.frequency:.1f}Hz"
        self._cursor_label.setText(text)
        x_range, y_range = self._vb.viewRange()
        x_span = x_range[1] - x_range[0]
        y_span = y_range[1] - y_range[0]
        # X 跟随两光标中点，Y 固定在视口顶部下方 5%
        label_x = (cm.cursor1_x + cm.cursor2_x) / 2
        # 确保 label_x 在当前视口内
        label_x = max(x_range[0] + x_span * 0.05, min(label_x, x_range[1] - x_span * 0.05))
        self._cursor_label.setPos(label_x, y_range[1] - y_span * 0.05)
        self._cursor_label.show()

    def toggle_cursors(self):
        """切换光标：激活时放到视口内，可拖拽；关闭时隐藏"""
        self._cursors_active = not self._cursors_active
        if self._cursors_active:
            self._update_cursor_lines()
            self._cursor1_line.show()
            self._cursor2_line.show()
            self._update_cursor_label()
            print(f"[Oscilloscope] Cursors ON (draggable, snap with double-click)")
        else:
            self._cursor1_line.hide()
            self._cursor2_line.hide()
            if self._cursor_label:
                self._cursor_label.hide()
            print("[Oscilloscope] Cursors OFF")

    # ── 公共操作 ──────────────────────────────────────────

    def toggle_freeze(self):
        """切换冻结/恢复（真暂停：冻结时保存数据快照）"""
        self._is_frozen = not self._is_frozen
        if self._is_frozen:
            self._frozen_view = (
                self._vb.viewRange()[0][0],
                self._vb.viewRange()[0][1],
            )
            self._frozen_ts, self._frozen_data = self.buffer.get_all()
            self.display_config.scroll_mode = "frozen"
        else:
            self._frozen_view = None
            self._frozen_ts = None
            self._frozen_data = None
            self.display_config.scroll_mode = "continuous"
        # 重置归一化缓存，下一帧重新计算
        self._norm_gen = -2

    def clear_all(self):
        """清空所有数据与波形"""
        self.buffer.clear()
        for curve in self._curves:
            curve.clear()
        self.trigger_detector.reset()

    def _auto_fit_and_run(self):
        """自动适配量程并切换到 Run 模式"""
        if self._is_frozen:
            self.toggle_freeze()
        self.auto_range()

    def auto_range(self, target_cycles: int = 4):
        """
        自动适配 X/Y 量程（对标商用示波器）。

        X 轴：测量信号周期 → 计算时基显示 target_cycles 个周期 → 吸附到标准档位
        Y 轴：计算信号峰峰值 → 留 8% 余量 → 居中显示

        Args:
            target_cycles: 屏幕上显示的目标周期数，默认 4 个
        """
        ts, data = self.buffer.get_all()
        if len(ts) < 10:
            return

        # ── 找第一个可见通道用于周期测量 ──
        measure_ch = 0
        for i in range(self.num_channels):
            if self.channel_configs[i].visible:
                measure_ch = i
                break

        ch_data = data[measure_ch, :]

        # ── Y 轴：基于信号峰峰值 ──
        finite = ch_data[np.isfinite(ch_data)]
        if len(finite) < 2:
            return
        y_min = float(np.min(finite))
        y_max = float(np.max(finite))
        y_margin = max((y_max - y_min) * 0.08, 0.05)
        self._vb.setYRange(y_min - y_margin, y_max + y_margin, padding=0)

        # ── X 轴：基于信号周期 ──
        # 用触发配置中的触发电平作为过零参考
        level = self.trigger_config.trigger_level
        if level < y_min or level > y_max:
            level = (y_min + y_max) / 2  # 用中间电平

        # 测频率/周期
        periods = self._measure_periods(ts, ch_data, level)
        if len(periods) >= 1:
            avg_period = float(np.mean(periods))
            if avg_period > 1e-12:
                # 计算目标时基：target_cycles 个周期铺满 10 格
                target_tb = (avg_period * target_cycles) / HORIZONTAL_DIVISIONS

                # 吸附到最近的档位
                best_tb = TIMEBASE_STEPS[0]
                for tb in TIMEBASE_STEPS:
                    if abs(tb - target_tb) < abs(best_tb - target_tb):
                        best_tb = tb

                # 以最新数据为中心
                latest = ts[-1]
                half_span = best_tb * HORIZONTAL_DIVISIONS / 2
                self._vb.setXRange(latest - half_span, latest + half_span, padding=0)
                self.display_config.timebase = best_tb
                self.timebase_changed.emit(best_tb)
                self._on_view_changed()
                return

        # ── 无法测周期时的降级方案：显示最近 10ms ──
        latest = ts[-1]
        fallback_tb = 1e-3  # 1ms/div
        half_span = fallback_tb * HORIZONTAL_DIVISIONS / 2
        self._vb.setXRange(latest - half_span, latest + half_span, padding=0)
        self.display_config.timebase = fallback_tb
        self.timebase_changed.emit(fallback_tb)
        self._on_view_changed()

    def _measure_periods(self, t: np.ndarray, y: np.ndarray, level: float):
        """
        测量信号周期列表（上升沿过电平法）。

        Returns:
            周期数组 (seconds)，如果检测不到返回空数组
        """
        # 找上升沿过电平点
        crossings = np.where((y[:-1] <= level) & (y[1:] > level))[0]
        if len(crossings) < 2:
            return np.array([])

        # 计算相邻上升沿之间的周期
        periods = np.diff(t[crossings])
        # 过滤异常值（偏离中位数超过 50% 的）
        if len(periods) >= 3:
            median = np.median(periods)
            valid = (periods > median * 0.5) & (periods < median * 1.5)
            periods = periods[valid]

        return periods

    def set_timebase(self, tb: float):
        """设置时基档位"""
        x_range = self._vb.viewRange()[0]
        center = (x_range[0] + x_range[1]) / 2
        half = tb * HORIZONTAL_DIVISIONS / 2
        self._vb.setXRange(center - half, center + half, padding=0)
        self.display_config.timebase = tb
        self.timebase_changed.emit(tb)

    def set_timebase_step(self, step_index: int):
        """按索引设置时基档位"""
        if 0 <= step_index < len(TIMEBASE_STEPS):
            self.set_timebase(TIMEBASE_STEPS[step_index])

    def set_channel_visible(self, channel: int, visible: bool):
        """设置通道可见性"""
        if 0 <= channel < self.num_channels:
            self.channel_configs[channel].visible = visible

    def set_channel_range(self, channel: int, y_min: float, y_max: float):
        """设置通道垂直量程"""
        if 0 <= channel < self.num_channels:
            self.channel_configs[channel].y_min = y_min
            self.channel_configs[channel].y_max = y_max

    def get_auto_measurements(self, channel: int) -> AutoMeasurements:
        """获取通道自动测量参数"""
        ts, data = self.buffer.get_all()
        if len(ts) < 2 or channel >= data.shape[0]:
            return AutoMeasurements(channel=channel)

        # 仅测量视口内数据
        x_range = self._vb.viewRange()[0]
        mask = (ts >= x_range[0]) & (ts <= x_range[1])
        if np.any(mask):
            return MeasurementEngine.compute_auto_measurements(
                ts[mask], data[channel, mask], channel,
                self.trigger_config.trigger_level,
            )
        return AutoMeasurements(channel=channel)

    def set_trigger_source(self, channel: int):
        """设置触发源通道"""
        self.trigger_config.source_channel = channel
        self.trigger_detector.config = self.trigger_config

    def _placeholder(self):
        """占位功能"""
        pass
