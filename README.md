# Digital Oscilloscope Framework

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/PySide6-6.x-orange.svg)](https://doc.qt.io/qtforpython-6/)

基于 PySide6 + pyqtgraph 的通用数字示波器 UI 框架，提供专业级波形渲染与交互体验。

## ✨ 特性

- **4 通道同屏显示** — 独立颜色 / 量程 / 偏移控制
- **实时波形渲染** — 峰值保留降采样 + 视口裁剪，50kHz 流畅渲染
- **专业触发系统** — Auto / Normal / Single 模式，边沿 / 脉宽 / 斜率触发
- **双光标测量** — 拖拽光标 + 峰值吸附，精确测量时间差与频率
- **自动参数测量** — Vpp / Vmax / Vmin / Vavg / VRMS / 频率 / 周期 / 占空比 / 上升下降时间
- **丰富交互** — 滚轮缩放、抓手拖拽、双击自动量程、右键快捷菜单
- **数据导出** — 波形截图 PNG、数据导出 CSV
- **可扩展架构** — 标准 numpy 接口，轻松接入自定义数据源

## 🚀 快速开始

### 安装依赖

```bash
pip install PySide6 pyqtgraph numpy
```

### 运行程序

```bash
python main.py
```

启动后默认使用模拟信号源，可直接体验示波器功能。

## 📁 项目结构

```
digital_oscilloscope/
├── main.py                       # 程序入口
├── config/
│   ├── utils.py                  # 常量定义 / 时基档位 / 格式化函数
│   └── channel_config.py         # 通道 / 触发 / 显示 配置数据类
├── acquisition/
│   ├── ring_buffer.py            # 线程安全环形缓存
│   └── mock_generator.py         # 模拟信号发生器
├── processing/
│   ├── downsampler.py            # 峰值保留降采样算法
│   ├── trigger_system.py         # 触发检测引擎
│   └── measurement_engine.py     # 自动测量 + 光标吸附
├── core/
│   └── oscilloscope_widget.py    # 核心绘图组件（ViewBox / Axis / 曲线 / 交互）
└── app/
    ├── main_window.py            # 主窗口布局与控制
    └── styles.py                 # 深色主题样式表
```

## 🎮 操作指南

### 波形交互

| 操作 | 区域 | 效果 |
|:---:|:---:|:---|
| 滚轮 | 波形区 | 以光标为中心缩放时基 |
| 滚轮 | X 轴 | 仅缩放时基 |
| 滚轮 | Y 轴 | 仅缩放垂直量程 |
| 左键拖拽 | 波形区 | 抓手平移波形 |
| 左键拖拽 | X / Y 轴 | 单轴平移 |
| 双击 | 波形区 | 自动适配量程 |
| 右键 | 任意区域 | 快捷菜单 |

### 快捷键

| 快捷键 | 功能 |
|:---:|:---|
| `Space` | 运行 / 暂停 |
| `Ctrl+A` | 自动适配量程 |
| `Ctrl+S` | 截图保存 PNG |
| `Ctrl+E` | 导出数据 CSV |
| `Ctrl+L` | 清空波形 |
| `Ctrl+Q` | 退出程序 |

### 触发控制

| 参数 | 选项 | 说明 |
|:---:|:---:|:---|
| Mode | Auto / Normal / Single | Auto=无触发自动刷新; Normal=仅触发刷新; Single=触发一次冻结 |
| Type | Edge / Pulse / Slope | 边沿 / 脉宽 / 斜率触发 |
| Source | CH1 ~ CH4 | 触发信号源 |
| Level | 拖拽红色虚线或输入 | 触发电平 |
| Pre-trigger | 0 ~ 1 | 触发点在屏幕位置比例 |

### 光标测量

1. 点击工具栏 `Cursors` 按钮开启光标
2. 拖拽黄色(C1)/蓝色(C2)竖线到目标位置
3. 顶部显示时间差 `dt` 和频率 `1/dt`
4. 右键选择 `Snap to Peaks` 吸附到波形峰值

### 自动测量

右侧 `Measurements` 面板展开，选择通道后自动计算：
- 电压参数：Vpp / Vmax / Vmin / Vavg / VRMS
- 时域参数：频率 / 周期 / 占空比 / 上升时间 / 下降时间

## 🔌 接入自定义数据源

实现标准数据源接口即可接入任意采集卡或数据生成器：

```python
from PySide6.QtCore import QObject, Signal
import numpy as np

class MyDataSource(QObject):
    """
    自定义数据源示例

    信号格式:
        data_batch: (timestamps, data)
        - timestamps: (N,) float64 数组，单位：秒
        - data: (channels, N) float64 数组，单位：伏特
    """
    data_batch = Signal(np.ndarray, np.ndarray)

    def start(self):
        """启动数据采集"""
        pass

    def stop(self):
        """停止数据采集"""
        pass

# 使用示例
from app.main_window import MainWindow

window = MainWindow()
source = MyDataSource()
source.data_batch.connect(window._osc.push_data_batch)
source.start()
window.show()
```

### 调整通道数

修改 `config/utils.py` 中的常量：

```python
# 通道颜色 (R, G, B)
CHANNEL_COLORS = [
    (255, 255, 50),   # 黄
    (50, 255, 150),   # 绿
    (50, 180, 255),   # 蓝
    (255, 100, 180),  # 粉
]

# 通道名称
CHANNEL_NAMES = ["CH1", "CH2", "CH3", "CH4"]
```

## ⚡ 性能参数

| 参数 | 值 | 说明 |
|:---:|:---:|:---|
| 缓冲区大小 | 500,000 点 | 50kHz 下约 10 秒，覆盖最大时基 10s/div |
| 渲染帧率 | 30 FPS | 可在 `config/utils.py` 中调整 `DEFAULT_FPS` |
| 降采样触发 | 数据点 > 像素×2 | 使用峰值保留算法，保证波形不失真 |
| 时基范围 | 100 ns/div ~ 10 s/div | 25 个标准档位 |

## 🛠️ 技术栈

- **渲染引擎**: [pyqtgraph](http://www.pyqtgraph.org/) — 基于 Qt GraphicsView 的高性能 scientific plotting
- **UI 框架**: [PySide6](https://doc.qt.io/qtforpython-6/) — Qt 6 官方 Python 绑定
- **数据处理**: [NumPy](https://numpy.org/) — 高性能数值计算

## 📄 License

本项目采用 [MIT License](LICENSE) 开源协议，可自由用于商业和个人项目。

```
MIT License

Copyright (c) 2026 Digital Oscilloscope Framework

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 🤝 Contributing

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建特性分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 创建 Pull Request

## 📧 Contact

如有问题或建议，请通过 GitHub Issues 联系。

---

**Digital Oscilloscope Framework** — 让波形可视化更简单
