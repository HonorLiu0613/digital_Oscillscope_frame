# -*- coding: utf-8 -*-
"""
深色主题 QSS 样式表
"""

DARK_QSS = """
/* ── 全局 ── */
QMainWindow, QWidget {
    background-color: #1a1a1a;
    color: #cccccc;
    font-size: 9pt;
}

/* ── 菜单栏 ── */
QMenuBar {
    background-color: #2a2a2a;
    border-bottom: 1px solid #3a3a3a;
    padding: 2px;
}
QMenuBar::item {
    padding: 4px 12px;
    border-radius: 3px;
}
QMenuBar::item:selected {
    background-color: #444444;
}
QMenu {
    background-color: #2a2a2a;
    border: 1px solid #3a3a3a;
    color: #cccccc;
}
QMenu::item {
    padding: 6px 28px 6px 20px;
}
QMenu::item:selected {
    background-color: #3a6fc5;
}
QMenu::separator {
    height: 1px;
    background-color: #3a3a3a;
    margin: 4px 8px;
}
QMenu::item:checked {
    background-color: #2a4a7a;
}

/* ── 工具栏 ── */
QToolBar {
    background-color: #2a2a2a;
    border-bottom: 1px solid #3a3a3a;
    padding: 2px;
    spacing: 2px;
}
QToolBar::separator {
    width: 1px;
    background-color: #3a3a3a;
    margin: 4px 4px;
}

/* ── 按钮 ── */
QPushButton {
    background-color: #333333;
    border: 1px solid #555555;
    border-radius: 4px;
    padding: 5px 14px;
    color: #cccccc;
}
QPushButton:hover {
    background-color: #444444;
    border-color: #666666;
}
QPushButton:pressed {
    background-color: #2a2a2a;
}
QPushButton:checked {
    background-color: #2a5a2a;
    border-color: #3a8a3a;
}
QPushButton:disabled {
    background-color: #252525;
    color: #666666;
}
/* 工具栏按钮更紧凑 */
QToolBar QPushButton {
    padding: 4px 10px;
    min-width: 28px;
}
/* 开始/暂停按钮特殊样式 */
QPushButton#btn_start {
    background-color: #2a6a2a;
    border-color: #3a8a3a;
    font-weight: bold;
}
QPushButton#btn_start:hover {
    background-color: #3a7a3a;
}
QPushButton#btn_stop {
    background-color: #8a3a2a;
    border-color: #aa4a3a;
    font-weight: bold;
}
QPushButton#btn_stop:hover {
    background-color: #aa4a3a;
}

/* ── 分组框 ── */
QGroupBox {
    border: 1px solid #3a3a3a;
    border-radius: 4px;
    margin-top: 12px;
    padding-top: 14px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 8px;
    color: #aaaaaa;
}

/* ── 输入控件 ── */
QComboBox, QDoubleSpinBox, QSpinBox {
    background-color: #2a2a2a;
    border: 1px solid #444444;
    border-radius: 3px;
    padding: 3px 6px;
    color: #cccccc;
    min-height: 22px;
}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {
    border-color: #666666;
}
QDoubleSpinBox::up-button, QSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    border-left: 1px solid #444444;
    width: 16px;
}
QDoubleSpinBox::down-button, QSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    border-left: 1px solid #444444;
    border-top: 1px solid #444444;
    width: 16px;
}
QDoubleSpinBox::up-arrow, QSpinBox::up-arrow {
    image: none;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-bottom: 5px solid #bbbbbb;
    width: 0; height: 0;
}
QDoubleSpinBox::down-arrow, QSpinBox::down-arrow {
    image: none;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 5px solid #bbbbbb;
    width: 0; height: 0;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #2a2a2a;
    border: 1px solid #444444;
    color: #cccccc;
    selection-background-color: #3a6fc5;
    outline: none;
}

/* ── 复选框 ── */
QCheckBox {
    color: #cccccc;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #555555;
    border-radius: 3px;
    background-color: #2a2a2a;
}
QCheckBox::indicator:checked {
    background-color: #3a6fc5;
    border-color: #5a9ff5;
}

/* ── 标签 ── */
QLabel {
    color: #cccccc;
}

/* ── 滑块 ── */
QSlider::groove:horizontal {
    background: #333333;
    height: 6px;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #3a6fc5;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}
QSlider::sub-page:horizontal {
    background: #3a6fc5;
    border-radius: 3px;
}

/* ── 滚动条 ── */
QScrollBar:horizontal, QScrollBar:vertical {
    background: #1a1a1a;
    border: none;
}
QScrollBar:horizontal { height: 8px; }
QScrollBar:vertical { width: 8px; }
QScrollBar::handle:horizontal, QScrollBar::handle:vertical {
    background: #444444;
    border-radius: 4px;
    min-height: 20px;
    min-width: 20px;
}
QScrollBar::handle:horizontal:hover, QScrollBar::handle:vertical:hover {
    background: #555555;
}
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }

/* ── 分割线 ── */
QSplitter::handle {
    background-color: #333333;
    width: 2px;
}

/* ── Dock Widget ── */
QDockWidget {
    titlebar-close-icon: none;
    color: #cccccc;
}
QDockWidget::title {
    background-color: #2a2a2a;
    border-bottom: 1px solid #3a3a3a;
    padding: 4px 8px;
    text-align: left;
}

/* ── 状态栏 ── */
QStatusBar {
    background-color: #2a2a2a;
    border-top: 1px solid #3a3a3a;
    color: #888888;
    font-size: 8pt;
}

/* ── Tab Widget ── */
QTabWidget::pane {
    border: 1px solid #3a3a3a;
    background-color: #1a1a1a;
}
QTabBar::tab {
    background-color: #2a2a2a;
    border: 1px solid #3a3a3a;
    padding: 4px 12px;
    margin-right: 1px;
    color: #888888;
}
QTabBar::tab:selected {
    background-color: #1a1a1a;
    color: #cccccc;
    border-bottom-color: #1a1a1a;
}
QTabBar::tab:hover {
    background-color: #333333;
}
"""
