# -*- coding: utf-8 -*-
"""
Digital Oscilloscope Framework

Usage:
    python main.py                    启动示波器（模拟信号模式）
    python main.py --mock             强制模拟信号模式
    python main.py --debug            开启调试日志

Requirements: PySide6, pyqtgraph, numpy
"""

import sys
import argparse
import logging

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QSurfaceFormat

from app.main_window import MainWindow


def setup_opengl():
    """配置 OpenGL Context，避免部分显卡驱动下 pyqtgraph 渲染异常"""
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.OpenGL)
    fmt.setProfile(QSurfaceFormat.CompatibilityProfile)
    fmt.setVersion(2, 1)
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    QSurfaceFormat.setDefaultFormat(fmt)


def main():
    parser = argparse.ArgumentParser(
        description="Digital Oscilloscope — 通用示波器框架"
    )
    parser.add_argument(
        "--mock", action="store_true", default=True,
        help="使用模拟信号源（默认）"
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="开启调试日志"
    )
    args = parser.parse_args()

    # 日志配置
    log_level = logging.DEBUG if args.debug else logging.WARNING
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
    )

    # OpenGL 配置
    setup_opengl()

    # 创建应用
    app = QApplication(sys.argv)
    app.setApplicationName("Digital Oscilloscope")
    app.setOrganizationName("OscilloscopeFramework")

    # 构建主窗口
    window = MainWindow()
    window.show()

    print("=" * 50)
    print("  Digital Oscilloscope Framework v1.0")
    print("  快捷键:")
    print("    滚轮        — 缩放时基（以光标为中心）")
    print("    左键拖拽    — 平移波形")
    print("    双击        — 自动适配量程")
    print("    右键        — 快捷菜单")
    print("    Ctrl+S      — 截图保存")
    print("    Ctrl+E      — 导出 CSV 数据")
    print("    Ctrl+A      — 自动适配量程")
    print("=" * 50)

    # 运行事件循环
    ret = app.exec()

    # 清理
    window._stop_mock_source()

    sys.exit(ret)


if __name__ == "__main__":
    main()
