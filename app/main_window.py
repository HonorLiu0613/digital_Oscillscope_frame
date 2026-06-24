# -*- coding: utf-8 -*-
"""
示波器主窗口

布局：
┌────────────────────────────────────────────┬──────────┐
│  菜单栏                                     │          │
│  工具栏                                     │          │
├────────────────────────────────────────────┤  通道    │
│                                            │  控制    │
│        OscilloscopeWidget                  │  面板    │
│        (核心绘图区)                          │          │
│                                            │          │
├────────────────────────────────────────────┤          │
│  测量面板 / 状态栏                           │          │
└────────────────────────────────────────────┴──────────┘
"""
import os
import time as _time
import numpy as np
from datetime import datetime

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QLabel, QComboBox, QCheckBox, QDoubleSpinBox,
    QGroupBox, QToolBar, QStatusBar, QMenu, QSplitter,
    QDockWidget, QFrame, QSizePolicy, QMessageBox, QFileDialog,
    QScrollArea,
)
from PySide6.QtCore import Qt, QTimer, Signal, QSettings
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence

from core.oscilloscope_widget import OscilloscopeWidget
from acquisition.mock_generator import MockGenerator
from config.channel_config import ChannelConfig, TriggerConfig, DisplayConfig
from processing.measurement_engine import AutoMeasurements
from app.styles import DARK_QSS
from config.utils import (
    CHANNEL_COLORS, CHANNEL_NAMES,
    TIMEBASE_STEPS, format_timebase, format_frequency,
)

__version__ = "1.0.0"
__author__ = "Digital Oscilloscope Framework"


class ChannelControlPanel(QGroupBox):
    """单个通道的控制面板（紧凑布局）"""

    visibility_toggled = Signal(int, bool)
    range_changed = Signal(int, float, float)
    offset_changed = Signal(int, float)

    def __init__(self, channel_index: int, color: tuple, name: str):
        super().__init__(f"  {name}  ")
        self.channel_index = channel_index
        self.setMaximumHeight(130)

        color_str = f"rgb({color[0]},{color[1]},{color[2]})"
        self.setStyleSheet(
            f"QGroupBox::title {{ color: {color_str}; font-weight: bold; }}"
            f"QGroupBox {{ border: 1px solid {color_str}; "
            f"border-radius: 3px; margin-top: 8px; padding-top: 10px; "
            f"background-color: #222222; }}"
        )

        layout = QGridLayout(self)
        layout.setVerticalSpacing(1)
        layout.setHorizontalSpacing(4)
        layout.setContentsMargins(4, 2, 4, 2)

        row = 0
        self.cb_visible = QCheckBox("ON")
        self.cb_visible.setChecked(True)
        self.cb_visible.toggled.connect(
            lambda v: self.visibility_toggled.emit(channel_index, v)
        )
        layout.addWidget(self.cb_visible, row, 0)
        row += 1

        layout.addWidget(QLabel("Ymax:"), row, 0)
        self.spin_ymax = QDoubleSpinBox()
        self.spin_ymax.setRange(-100, 100)
        self.spin_ymax.setValue(5.0)
        self.spin_ymax.setSingleStep(0.5)
        self.spin_ymax.setDecimals(1)
        self.spin_ymax.valueChanged.connect(self._emit_range)
        layout.addWidget(self.spin_ymax, row, 1)
        row += 1

        layout.addWidget(QLabel("Ymin:"), row, 0)
        self.spin_ymin = QDoubleSpinBox()
        self.spin_ymin.setRange(-100, 100)
        self.spin_ymin.setValue(-5.0)
        self.spin_ymin.setSingleStep(0.5)
        self.spin_ymin.setDecimals(1)
        self.spin_ymin.valueChanged.connect(self._emit_range)
        layout.addWidget(self.spin_ymin, row, 1)
        row += 1

        layout.addWidget(QLabel("Offset:"), row, 0)
        self.spin_offset = QDoubleSpinBox()
        self.spin_offset.setRange(-20, 20)
        self.spin_offset.setValue(0.0)
        self.spin_offset.setSingleStep(0.5)
        self.spin_offset.setDecimals(1)
        self.spin_offset.valueChanged.connect(
            lambda v: self.offset_changed.emit(channel_index, v)
        )
        layout.addWidget(self.spin_offset, row, 1)

    def _emit_range(self):
        self.range_changed.emit(
            self.channel_index,
            self.spin_ymin.value(),
            self.spin_ymax.value(),
        )


class MeasurementPanel(QGroupBox):
    """自动测量结果显示面板（可折叠）"""

    def __init__(self):
        super().__init__("Measurements (click to expand)")
        self.setCheckable(True)
        self.setChecked(True)  # 默认展开
        self.setMaximumHeight(300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(1)

        self._labels = {}
        params = [
            ("Vpp", "Vpp"), ("Vmax", "Vmax"), ("Vmin", "Vmin"),
            ("Vavg", "Vavg"), ("VRMS", "VRMS"),
            ("Freq", "Freq"), ("Period", "Period"), ("Duty", "Duty"),
            ("Rise", "Rise"), ("Fall", "Fall"),
        ]
        for key, desc in params:
            row = QHBoxLayout()
            row.setSpacing(2)
            row.addWidget(QLabel(f"{desc}:"))
            lbl = QLabel("---")
            lbl.setFont(QFont("Consolas", 8))
            lbl.setStyleSheet("color: #aaaaff;")
            lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.addWidget(lbl)
            layout.addLayout(row)
            self._labels[key] = lbl

        self.toggled.connect(self._on_toggle)

    def _on_toggle(self, checked):
        if checked:
            self.setMaximumHeight(300)
        else:
            self.setMaximumHeight(24)

    def update_measurements(self, result: AutoMeasurements):
        """更新显示"""
        d = result.to_dict()
        if result.data_count < 2:
            for lbl in self._labels.values():
                lbl.setText("---")
            return

        fmt = {
            "Vmax": f"{d['Vmax']:.4f} V",
            "Vmin": f"{d['Vmin']:.4f} V",
            "Vavg": f"{d['Vavg']:.4f} V",
            "VRMS": f"{d['VRMS']:.4f} V",
            "Vpp": f"{d['Vpp']:.4f} V",
            "Freq": format_frequency(d['Freq']),
            "Period": f"{d['Period']*1e6:.2f} µs" if d['Period'] < 1e-3 else f"{d['Period']*1e3:.2f} ms",
            "Duty": f"{d['Duty']:.1f} %" if d['Duty'] > 0 else "---",
            "Rise": f"{d['Rise']*1e6:.2f} µs" if d['Rise'] > 1e-9 else "---",
            "Fall": f"{d['Fall']*1e6:.2f} µs" if d['Fall'] > 1e-9 else "---",
        }
        for key, lbl in self._labels.items():
            lbl.setText(fmt.get(key, "---"))


class MainWindow(QMainWindow):
    """示波器主窗口"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Digital Oscilloscope")
        self.resize(1200, 700)

        # ── 持久化设置（必须在 _setup_central 之前创建）──
        self._settings = QSettings("OscilloscopeFramework", "MainWindow")

        # ── 数据源（默认模拟模式）──
        self._data_source = None
        self._mock_generator: MockGenerator = None

        # ── 启动时间 ──
        self._start_time = _time.time()

        # ── 自动测量更新定时器 ──
        self._measurement_channel = 0
        self._measurement_timer = QTimer(self)
        self._measurement_timer.timeout.connect(self._update_measurements)
        self._measurement_timer.start(500)  # 每 500ms 更新

        # ── 构建 UI ──
        self._setup_central()
        self._setup_toolbar()
        self._setup_statusbar()
        self._setup_menu()

        # 应用主题
        self.setStyleSheet(DARK_QSS)

        # ── 启动默认数据源 ──
        self._start_mock_source()

        # ── 全局快捷键 ──
        from PySide6.QtGui import QShortcut
        QShortcut(QKeySequence("Space"), self, self._toggle_run)

    # ── UI 构建 ───────────────────────────────────────────

    def _setup_central(self):
        """构建中央布局"""
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(2, 2, 2, 2)
        main_layout.setSpacing(2)

        # ── 左侧：示波器绘图区 ──
        self._osc = OscilloscopeWidget(num_channels=4)
        self._osc.timebase_changed.connect(self._on_timebase_changed)
        self._osc.fps_updated.connect(self._on_fps_updated)

        # ── 右侧面板容器 ──
        right_widget = QWidget()
        right_widget.setMinimumWidth(220)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(1, 1, 1, 1)
        right_layout.setSpacing(2)

        # ── 通道控制 ──
        self._channel_panels = []
        for i in range(4):
            panel = ChannelControlPanel(i, CHANNEL_COLORS[i], CHANNEL_NAMES[i])
            panel.visibility_toggled.connect(self._osc.set_channel_visible)
            panel.range_changed.connect(self._set_channel_range)
            panel.offset_changed.connect(self._set_channel_offset)
            right_layout.addWidget(panel)
            self._channel_panels.append(panel)

        # 全开/全关按钮
        ch_btn_layout = QHBoxLayout()
        btn_all_on = QPushButton("All ON")
        btn_all_on.clicked.connect(self._all_channels_on)
        ch_btn_layout.addWidget(btn_all_on)
        btn_all_off = QPushButton("All OFF")
        btn_all_off.clicked.connect(self._all_channels_off)
        ch_btn_layout.addWidget(btn_all_off)
        right_layout.addLayout(ch_btn_layout)

        # ── 触发控制 ──
        trigger_group = QGroupBox("触发控制 (Trigger)")
        trigger_layout = QGridLayout(trigger_group)
        trigger_layout.setVerticalSpacing(3)

        row = 0
        # 触发模式
        trigger_layout.addWidget(QLabel("模式:"), row, 0)
        self._btn_trigger_mode = QPushButton("Auto")
        self._btn_trigger_mode.clicked.connect(self._cycle_trigger_mode)
        self._btn_trigger_mode.setStyleSheet(
            "background-color: #2a5a2a; font-weight: bold;"
        )
        trigger_layout.addWidget(self._btn_trigger_mode, row, 1)
        row += 1

        # 触发类型
        trigger_layout.addWidget(QLabel("类型:"), row, 0)
        self._btn_trigger_type = QPushButton("Edge ↑")
        self._btn_trigger_type.clicked.connect(self._cycle_trigger_type)
        trigger_layout.addWidget(self._btn_trigger_type, row, 1)
        row += 1

        # 触发源
        trigger_layout.addWidget(QLabel("源通道:"), row, 0)
        self._cb_trigger_source = QComboBox()
        self._cb_trigger_source.addItems(CHANNEL_NAMES[:4])
        self._cb_trigger_source.currentIndexChanged.connect(
            self._osc.set_trigger_source
        )
        trigger_layout.addWidget(self._cb_trigger_source, row, 1)
        row += 1

        # 触发电平
        trigger_layout.addWidget(QLabel("电平(V):"), row, 0)
        self._spin_trigger_level = QDoubleSpinBox()
        self._spin_trigger_level.setRange(-10, 10)
        self._spin_trigger_level.setValue(0.0)
        self._spin_trigger_level.setSingleStep(0.1)
        self._spin_trigger_level.valueChanged.connect(self._on_trigger_level_spin)
        trigger_layout.addWidget(self._spin_trigger_level, row, 1)
        row += 1

        # 预触发比例
        trigger_layout.addWidget(QLabel("预触发:"), row, 0)
        self._spin_pretrigger = QDoubleSpinBox()
        self._spin_pretrigger.setRange(0.0, 1.0)
        self._spin_pretrigger.setValue(0.5)
        self._spin_pretrigger.setSingleStep(0.05)
        self._spin_pretrigger.setDecimals(2)
        self._spin_pretrigger.valueChanged.connect(
            lambda v: setattr(self._osc.trigger_config, 'pre_trigger_ratio', v)
        )
        trigger_layout.addWidget(self._spin_pretrigger, row, 1)

        right_layout.addWidget(trigger_group)

        # ── 测量面板 ──
        self._measurement_panel = MeasurementPanel()
        right_layout.addWidget(self._measurement_panel)

        # 测量通道选择
        meas_ch_layout = QHBoxLayout()
        meas_ch_layout.addWidget(QLabel("测量通道:"))
        self._cb_meas_channel = QComboBox()
        self._cb_meas_channel.addItems(CHANNEL_NAMES[:4])
        self._cb_meas_channel.currentIndexChanged.connect(
            lambda i: setattr(self, '_measurement_channel', i)
        )
        meas_ch_layout.addWidget(self._cb_meas_channel)
        right_layout.addLayout(meas_ch_layout)

        right_layout.addStretch()

        # ── 将右侧面板放入可滚动区域 ──
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(right_widget)
        scroll_area.setMinimumWidth(240)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet(
            "QScrollArea { border: none; background-color: #1a1a1a; }"
        )

        # ── 组合布局 ──
        self._main_splitter = QSplitter(Qt.Horizontal)
        self._main_splitter.addWidget(self._osc)
        self._main_splitter.addWidget(scroll_area)
        self._main_splitter.setStretchFactor(0, 1)
        self._main_splitter.setStretchFactor(1, 0)

        # 恢复上次的分割位置
        saved_state = self._settings.value("splitterState")
        if saved_state is not None:
            self._main_splitter.restoreState(saved_state)

        main_layout.addWidget(self._main_splitter)

    def _setup_toolbar(self):
        """构建工具栏"""
        toolbar = QToolBar("主工具栏")
        toolbar.setObjectName("mainToolBar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        # 运行/暂停
        self._btn_run = QPushButton("Pause")
        self._btn_run.setObjectName("btn_stop")
        self._btn_run.clicked.connect(self._toggle_run)
        toolbar.addWidget(self._btn_run)

        # 清空
        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self._osc.clear_all)
        toolbar.addWidget(btn_clear)

        # 自动量程
        btn_autorange = QPushButton("Auto Fit")
        btn_autorange.clicked.connect(self._auto_fit_and_run)
        toolbar.addWidget(btn_autorange)

        toolbar.addSeparator()

        # 时基控制
        toolbar.addWidget(QLabel(" 时基: "))
        self._cb_timebase = QComboBox()
        self._cb_timebase.addItems([format_timebase(tb) for tb in TIMEBASE_STEPS])
        self._cb_timebase.setCurrentIndex(13)  # 1ms/div, 10ms 总窗口
        self._cb_timebase.currentIndexChanged.connect(
            lambda i: self._osc.set_timebase_step(i)
        )
        toolbar.addWidget(self._cb_timebase)

        toolbar.addSeparator()

        # Y 轴模式
        toolbar.addWidget(QLabel(" Y轴: "))
        self._cb_y_mode = QComboBox()
        self._cb_y_mode.addItems(["独立 (Independent)", "共享 (Shared)"])
        self._cb_y_mode.currentIndexChanged.connect(
            lambda i: setattr(
                self._osc.display_config, 'y_axis_mode',
                "independent" if i == 0 else "shared"
            )
        )
        toolbar.addWidget(self._cb_y_mode)

        toolbar.addSeparator()

        # 光标按钮
        btn_cursor = QPushButton("Cursors")
        btn_cursor.clicked.connect(self._toggle_cursors)
        toolbar.addWidget(btn_cursor)

        # 触发开关
        self._btn_trigger_enable = QPushButton("Trigger: ON")
        self._btn_trigger_enable.setStyleSheet(
            "background-color: #2a5a2a; font-weight: bold;"
        )
        self._btn_trigger_enable.clicked.connect(self._toggle_trigger)
        toolbar.addWidget(self._btn_trigger_enable)

        toolbar.addSeparator()

        # 截图
        btn_screenshot = QPushButton("Screenshot")
        btn_screenshot.clicked.connect(self._screenshot)
        toolbar.addWidget(btn_screenshot)

        # 导出
        btn_export = QPushButton("Export")
        btn_export.clicked.connect(self._export_data)
        toolbar.addWidget(btn_export)

    def _setup_statusbar(self):
        """构建状态栏"""
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)

        self._lbl_timebase = QLabel("时基: 1.00 ms/div")
        self._lbl_timebase.setStyleSheet("color: #aaaaff; padding: 0 8px;")
        self._statusbar.addPermanentWidget(self._lbl_timebase)

        self._lbl_fps = QLabel("FPS: --")
        self._lbl_fps.setStyleSheet("color: #88aa88; padding: 0 8px;")
        self._statusbar.addPermanentWidget(self._lbl_fps)

        self._lbl_trigger = QLabel("触发: Auto | Edge ↑ | CH1")
        self._lbl_trigger.setStyleSheet("color: #ffaaaa; padding: 0 8px;")
        self._statusbar.addPermanentWidget(self._lbl_trigger)

        self._lbl_cursor = QLabel("")
        self._lbl_cursor.setStyleSheet("color: #ffcc88; padding: 0 8px;")
        self._statusbar.addPermanentWidget(self._lbl_cursor)

        self._lbl_source = QLabel("数据源: Mock")
        self._lbl_source.setStyleSheet("color: #888888; padding: 0 8px;")
        self._statusbar.addPermanentWidget(self._lbl_source)

        self._lbl_runtime = QLabel("00:00:00")
        self._lbl_runtime.setStyleSheet("color: #888888; padding: 0 8px;")
        self._statusbar.addPermanentWidget(self._lbl_runtime)

        # 运行时间更新定时器
        self._runtime_timer = QTimer(self)
        self._runtime_timer.timeout.connect(self._update_runtime)
        self._runtime_timer.start(1000)

    def _setup_menu(self):
        """构建菜单栏"""
        menubar = self.menuBar()

        # 文件菜单
        file_menu = menubar.addMenu("文件(&F)")
        file_menu.addAction("截图保存", self._screenshot, QKeySequence("Ctrl+S"))
        file_menu.addAction("导出数据 (CSV)", self._export_data, QKeySequence("Ctrl+E"))
        file_menu.addSeparator()
        file_menu.addAction("退出(&X)", self.close, QKeySequence("Ctrl+Q"))

        # 视图菜单
        view_menu = menubar.addMenu("视图(&V)")
        view_menu.addAction("自动适配量程", self._auto_fit_and_run, QKeySequence("Ctrl+A"))
        view_menu.addAction("清空波形", self._osc.clear_all, QKeySequence("Ctrl+L"))
        view_menu.addSeparator()

        # 触发菜单
        trigger_menu = menubar.addMenu("触发(&T)")
        trigger_menu.addAction("切换触发模式", self._cycle_trigger_mode)
        trigger_menu.addAction("切换触发类型", self._cycle_trigger_type)
        trigger_menu.addAction("启用/禁用触发", self._toggle_trigger)

        # 帮助菜单
        help_menu = menubar.addMenu("帮助(&H)")
        help_menu.addAction("功能与快捷键", self._show_help)
        help_menu.addAction("关于", self._about)

    # ── 数据源 ────────────────────────────────────────────

    def _start_mock_source(self):
        """启动模拟信号源"""
        if self._mock_generator is not None:
            return

        self._mock_generator = MockGenerator(
            sample_rate=50000,
            channels=4,
            batch_size=500,
        )
        self._mock_generator.batch_ready.connect(self._osc.push_data_batch)
        self._mock_generator.start()
        self._lbl_source.setText("数据源: Mock (50kHz, 4ch)")

    def _stop_mock_source(self):
        """停止模拟信号源"""
        if self._mock_generator:
            self._mock_generator.stop()
            self._mock_generator = None

    # ── 工具栏回调 ────────────────────────────────────────

    def _toggle_run(self):
        """切换运行/暂停"""
        self._osc.toggle_freeze()
        self._update_run_button()

    def _auto_fit_and_run(self):
        """自动适配量程并切换到 Run 模式"""
        self._osc._auto_fit_and_run()
        self._update_run_button()

    def _update_run_button(self):
        """同步运行按钮状态"""
        if self._osc._is_frozen:
            self._btn_run.setText("Run")
            self._btn_run.setObjectName("btn_start")
        else:
            self._btn_run.setText("Pause")
            self._btn_run.setObjectName("btn_stop")
        # 强制刷新样式
        self._btn_run.style().unpolish(self._btn_run)
        self._btn_run.style().polish(self._btn_run)

    def _toggle_trigger(self):
        """切换触发启用"""
        cfg = self._osc.trigger_config
        cfg.enabled = not cfg.enabled
        if cfg.enabled:
            self._btn_trigger_enable.setText("Trigger: ON")
            self._btn_trigger_enable.setStyleSheet(
                "background-color: #2a5a2a; font-weight: bold;"
            )
        else:
            self._btn_trigger_enable.setText("Trigger: OFF")
            self._btn_trigger_enable.setStyleSheet(
                "background-color: #5a2a2a; font-weight: bold;"
            )

    def _toggle_cursors(self):
        """切换光标显示"""
        self._osc.toggle_cursors()

    def _cycle_trigger_mode(self):
        """循环触发模式"""
        self._osc.cycle_trigger_mode()
        mode = self._osc.trigger_config.trigger_mode
        labels = {"auto": "Auto", "normal": "Normal", "single": "Single"}
        self._btn_trigger_mode.setText(labels.get(mode, mode))
        self._update_trigger_status()

    def _cycle_trigger_type(self):
        """循环触发类型"""
        self._osc.cycle_trigger_type()
        ttype = self._osc.trigger_config.trigger_type
        labels = {"edge": "Edge ↑", "pulse_width": "Pulse >", "slope": "Slope dV"}
        self._btn_trigger_type.setText(labels.get(ttype, ttype))
        self._update_trigger_status()

    def _screenshot(self):
        """截图保存"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_path = f"screenshot_{timestamp}.png"
        path, _ = QFileDialog.getSaveFileName(
            self, "截图保存", default_path, "PNG (*.png)"
        )
        if path:
            pixmap = self._osc.grab()
            pixmap.save(path, "PNG")
            self._statusbar.showMessage(f"截图已保存: {path}", 3000)

    def _export_data(self):
        """导出 CSV 数据"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_path = f"data_{timestamp}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出数据", default_path, "CSV (*.csv)"
        )
        if not path:
            return

        ts, data = self._osc.buffer.get_all()
        if len(ts) == 0:
            return

        with open(path, 'w') as f:
            headers = "Timestamp," + ",".join(
                [f"CH{i}" for i in range(4)]
            )
            f.write(headers + "\n")
            for i in range(len(ts)):
                row = f"{ts[i]:.9f}," + ",".join(
                    [f"{data[ch, i]:.6f}" for ch in range(4)]
                )
                f.write(row + "\n")

        self._statusbar.showMessage(f"数据已导出: {path}", 3000)

    # ── 回调 ──────────────────────────────────────────────

    def _on_timebase_changed(self, tb: float):
        """时基变化 → 更新显示"""
        self._lbl_timebase.setText(f"时基: {format_timebase(tb)}")

    def _update_runtime(self):
        """更新运行时间显示"""
        elapsed = int(_time.time() - self._start_time)
        h = elapsed // 3600
        m = (elapsed % 3600) // 60
        s = elapsed % 60
        self._lbl_runtime.setText(f"{h:02d}:{m:02d}:{s:02d}")

    def _on_fps_updated(self, fps: float):
        """更新 FPS 显示"""
        self._lbl_fps.setText(f"FPS: {fps:.0f}")

    def _all_channels_on(self):
        """全部通道开启"""
        for i, panel in enumerate(self._channel_panels):
            panel.cb_visible.setChecked(True)
            self._osc.set_channel_visible(i, True)

    def _all_channels_off(self):
        """全部通道关闭"""
        for i, panel in enumerate(self._channel_panels):
            panel.cb_visible.setChecked(False)
            self._osc.set_channel_visible(i, False)

    def _set_channel_range(self, ch: int, ymin: float, ymax: float):
        self._osc.set_channel_range(ch, ymin, ymax)

    def _set_channel_offset(self, ch: int, offset: float):
        self._osc.channel_configs[ch].vertical_offset_div = offset

    def _on_trigger_level_spin(self, value: float):
        self._osc.trigger_config.trigger_level = value
        self._osc._trigger_line.setPos(value)

    def _update_trigger_status(self):
        """更新状态栏触发信息"""
        cfg = self._osc.trigger_config
        type_names = {"edge": "Edge", "pulse_width": "Pulse", "slope": "Slope"}
        dir_names = {"rising": "↑", "falling": "↓"}
        self._lbl_trigger.setText(
            f"触发: {cfg.trigger_mode} | "
            f"{type_names.get(cfg.trigger_type, cfg.trigger_type)} "
            f"{dir_names.get(cfg.edge_direction, '')} | "
            f"CH{cfg.source_channel + 1}"
        )

    def _update_measurements(self):
        """更新自动测量"""
        ch = self._measurement_channel
        result = self._osc.get_auto_measurements(ch)
        self._measurement_panel.update_measurements(result)

    def _show_help(self):
        """显示功能与快捷键说明"""
        QMessageBox.information(self, "功能与快捷键", (
            "【基本操作】\n"
            "  滚轮        — 缩放时基（以光标为中心）\n"
            "  左键拖拽    — 平移波形\n"
            "  双击        — 自动适配量程并开始运行\n"
            "  右键        — 快捷菜单\n\n"
            "【快捷键】\n"
            "  空格        — 运行/暂停\n"
            "  Ctrl+A      — 自动适配量程\n"
            "  Ctrl+S      — 截图保存\n"
            "  Ctrl+E      — 导出 CSV 数据\n"
            "  Ctrl+L      — 清空波形\n"
            "  Ctrl+Q      — 退出\n\n"
            "【通道控制】\n"
            "  All ON      — 开启全部通道\n"
            "  All OFF     — 关闭全部通道\n"
            "  Ymax/Ymin   — 调整垂直量程\n"
            "  Offset      — 调整垂直偏移\n\n"
            "【触发】\n"
            "  触发模式    — Auto / Normal / Single\n"
            "  触发类型    — Edge / Pulse Width / Slope\n\n"
            "【光标测量】\n"
            "  点击 Cursors 按钮开启\n"
            "  拖拽光标线测量时间差\n"
            "  双击光标吸附到波形峰值\n"
        ))

    def _about(self):
        QMessageBox.about(
            self, "关于",
            f"<h3>Digital Oscilloscope Framework</h3>"
            f"<p>版本: {__version__}</p>"
            f"<p>基于 PySide6 + pyqtgraph 的通用示波器 UI 框架</p>"
            f"<hr>"
            f"<p><b>功能特性:</b></p>"
            f"<ul>"
            f"<li>4 通道同时显示，独立量程控制</li>"
            f"<li>实时波形渲染，自适应峰值保留降采样</li>"
            f"<li>Auto / Normal / Single 触发模式</li>"
            f"<li>边沿 / 脉宽 / 斜率触发类型</li>"
            f"<li>双光标拖拽测量 + 峰值吸附</li>"
            f"<li>Vpp / RMS / 频率 / 周期 / 占空比自动测量</li>"
            f"<li>波形截图与 CSV 数据导出</li>"
            f"<li>标准 numpy 数据接口，易于接入自定义数据源</li>"
            f"</ul>"
            f"<hr>"
            f"<p><b>技术栈:</b></p>"
            f"<ul>"
            f"<li>渲染引擎: pyqtgraph (GraphicsView)</li>"
            f"<li>UI 框架: PySide6 (Qt for Python)</li>"
            f"<li>数据处理: NumPy</li>"
            f"</ul>"
            f"<hr>"
            f"<p>License: MIT License</p>"
            f"<p>© 2026 {__author__}</p>"
        )

    def closeEvent(self, event):
        """关闭时保存状态并清理"""
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("windowState", self.saveState())
        if hasattr(self, '_main_splitter'):
            self._settings.setValue("splitterState", self._main_splitter.saveState())

        self._stop_mock_source()
        event.accept()
