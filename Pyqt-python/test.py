import sys
import re
import numpy as np
import matplotlib.pyplot as plt
import serial
import serial.tools.list_ports
from PyQt5.QtWidgets import (QApplication, QMainWindow, QComboBox, QPushButton,
                             QTextEdit, QVBoxLayout, QHBoxLayout, QWidget, QLabel,
                             QCheckBox, QSplitter, QFrame)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QTextCursor
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas

# 设置中文字体支持
plt.rcParams["font.family"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False  # 解决负号显示问题


class SerialThread(QThread):
    """串口数据接收线程"""
    data_received = pyqtSignal(str)
    thermal_data_ready = pyqtSignal(np.ndarray)
    debug_info = pyqtSignal(str)  # 调试信号

    def __init__(self, serial_port):
        super().__init__()
        self.serial_port = serial_port
        self.running = False
        self.data_buffer = ""
        # 改进的正则表达式，匹配完整数据块
        self.data_pattern = re.compile(
            r'==========================Waveshare==========================(.*?)==========================Waveshare==========================',
            re.DOTALL)

    def run(self):
        self.running = True
        self.debug_info.emit("开始接收数据...")
        while self.running and self.serial_port.is_open:
            try:
                if self.serial_port.in_waiting:
                    # 读取数据
                    data = self.serial_port.read(self.serial_port.in_waiting)
                    try:
                        text = data.decode('utf-8', errors='replace')
                        self.data_buffer += text
                        self.data_received.emit(text)

                        # 检查是否有完整的数据块
                        matches = self.data_pattern.findall(self.data_buffer)
                        self.debug_info.emit(f"找到 {len(matches)} 个完整数据块")

                        if matches:
                            # 处理最后一个完整的数据块
                            self.process_thermal_data(matches[-1])
                            # 保留缓冲区中未处理的部分
                            self.data_buffer = \
                            self.data_buffer.split('==========================Waveshare==========================')[-1]
                            self.debug_info.emit(f"数据块处理完成，缓冲区剩余: {len(self.data_buffer)} 字符")
                    except UnicodeDecodeError as e:
                        hex_text = ' '.join([f'{b:02X}' for b in data]) + ' '
                        self.data_received.emit(f"[二进制数据] {hex_text}")
                        self.debug_info.emit(f"解码错误: {str(e)}")
            except Exception as e:
                error_msg = f"接收错误: {str(e)}\n"
                self.data_received.emit(error_msg)
                self.debug_info.emit(error_msg)
                break
            self.msleep(10)  # 降低CPU占用

    def process_thermal_data(self, data_str):
        """处理温度数据并转换为numpy数组（24x32）"""
        try:
            self.debug_info.emit(f"开始处理数据块，原始长度: {len(data_str)}")

            # 清理数据块，移除空行和只包含空格的行
            lines = []
            for line in data_str.strip().split('\n'):
                stripped_line = line.strip()
                # 过滤掉包含'start'或'end'的行
                if stripped_line and 'start' not in stripped_line.lower() and 'end' not in stripped_line.lower():
                    lines.append(stripped_line)

            self.debug_info.emit(f"过滤后的数据块包含 {len(lines)} 行有效数据")

            if not lines:
                self.debug_info.emit("过滤后的数据块为空，跳过处理")
                return

            # 提取数值 - 合并所有行的数据
            all_values = []
            for i, line in enumerate(lines):
                # 分割并过滤空字符串
                values = [v for v in line.split() if v]
                self.debug_info.emit(f"第 {i + 1} 行有 {len(values)} 个值")

                try:
                    # 处理"err"标记和正常数值
                    for v in values:
                        if v.lower() == 'err':
                            all_values.append(np.nan)  # 错误值用NaN表示
                        else:
                            float_val = float(v)
                            # 检查是否在有效温度范围内
                            if -40 <= float_val <= 300:
                                all_values.append(float_val)
                            else:
                                all_values.append(np.nan)
                except ValueError as e:
                    self.debug_info.emit(f"第 {i + 1} 行数据转换失败: {str(e)}，内容: {line[:50]}...")

            # MLX90640 是 24x32 分辨率的红外传感器
            expected_count = 24 * 32  # 768个数据点
            self.debug_info.emit(f"提取到 {len(all_values)} 个数据点 (预期 {expected_count} 个)")

            # 检查数据点数量是否正确
            if len(all_values) != expected_count:
                self.debug_info.emit(f"数据点数量不匹配，预期 {expected_count} 个，实际 {len(all_values)} 个")
                # 尝试截断或填充以匹配预期尺寸
                if len(all_values) > expected_count:
                    all_values = all_values[:expected_count]
                else:
                    all_values += [np.nan] * (expected_count - len(all_values))

            # 转换为24x32的numpy数组
            thermal_array = np.array(all_values, dtype=np.float32).reshape(24, 32)
            self.debug_info.emit(f"数据转换完成，形状: {thermal_array.shape}")

            # 只有当数据有效时才发射信号
            if thermal_array.size > 0 and not np.all(np.isnan(thermal_array)):
                self.thermal_data_ready.emit(thermal_array)
            else:
                self.debug_info.emit("数据全部为NaN或为空，不更新热力图")

        except Exception as e:
            error_msg = f"数据解析错误: {str(e)}\n"
            self.data_received.emit(error_msg)
            self.debug_info.emit(error_msg)

    def stop(self):
        self.running = False
        self.wait()


class ThermalViewer(FigureCanvas):
    """热力图显示组件"""

    def __init__(self, parent=None, width=5, height=4, dpi=100):
        self.fig, self.ax = plt.subplots(figsize=(width, height), dpi=dpi)
        super().__init__(self.fig)
        self.setParent(parent)

        self.thermal_data = None
        self.im = None
        self.cbar = None

        # 初始化显示
        self.ax.set_title('MLX90640红外温度热力图')
        self.ax.set_xlabel('列 (32列)')
        self.ax.set_ylabel('行 (24行)')
        self.ax.text(0.5, 0.5, '等待数据...',
                     horizontalalignment='center',
                     verticalalignment='center',
                     transform=self.ax.transAxes)
        self.draw()

    def update_thermal_data(self, data):
        """更新热力图数据"""
        self.thermal_data = data

        # 清除现有图像
        self.ax.clear()

        if self.thermal_data is not None and self.thermal_data.size > 0:
            # 显示热力图
            self.im = self.ax.imshow(self.thermal_data, cmap='jet', aspect='auto')

            # 添加颜色条
            if self.cbar is None:
                self.cbar = self.fig.colorbar(self.im, ax=self.ax)
                self.cbar.set_label('温度 (℃)')
            else:
                self.cbar.update_normal(self.im)

            # 显示数据形状信息
            self.ax.set_title(f'MLX90640红外温度热力图 ({self.thermal_data.shape[0]}×{self.thermal_data.shape[1]})')
            self.ax.set_xlabel('列 (32列)')
            self.ax.set_ylabel('行 (24行)')
        else:
            # 没有有效数据时显示提示
            self.ax.text(0.5, 0.5, '未收到有效数据',
                         horizontalalignment='center',
                         verticalalignment='center',
                         transform=self.ax.transAxes)

        # 刷新图像
        self.draw()


class SerialThermalTool(QMainWindow):
    def __init__(self):
        super().__init__()
        self.serial_port = None
        self.receive_thread = None
        self.init_ui()
        self.refresh_ports()  # 初始刷新串口列表

        # 定时刷新串口列表（每5秒）
        self.port_timer = QTimer(self)
        self.port_timer.timeout.connect(self.refresh_ports)
        self.port_timer.start(5000)

    def init_ui(self):
        """初始化界面"""
        self.setWindowTitle("MLX90640红外热成像可视化工具")
        self.setGeometry(100, 100, 1400, 900)

        # 主布局
        main_layout = QVBoxLayout()

        # 1. 串口设置区域
        setting_layout = QHBoxLayout()

        # 串口选择
        self.port_combo = QComboBox()
        setting_layout.addWidget(QLabel("串口:"))
        setting_layout.addWidget(self.port_combo)

        # 波特率选择
        self.baudrate_combo = QComboBox()
        self.baudrate_combo.addItems(["9600", "115200", "57600", "38400", "19200", "4800", "256000", "400000", "921600", "1200000"])
        self.baudrate_combo.setCurrentText("115200")  # MLX90640通常使用115200波特率
        setting_layout.addWidget(QLabel("波特率:"))
        setting_layout.addWidget(self.baudrate_combo)

        # 连接/断开按钮
        self.connect_btn = QPushButton("打开串口")
        self.connect_btn.clicked.connect(self.toggle_connection)
        setting_layout.addWidget(self.connect_btn)

        # 刷新串口按钮
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.clicked.connect(self.refresh_ports)
        setting_layout.addWidget(self.refresh_btn)

        main_layout.addLayout(setting_layout)

        # 2. 中间显示区域（分割为数据区、调试区和热力图区）
        splitter = QSplitter(Qt.Horizontal)

        # 左侧数据和调试信息区域
        left_splitter = QSplitter(Qt.Vertical)

        # 数据显示区域
        data_frame = QFrame()
        data_layout = QVBoxLayout(data_frame)
        data_layout.addWidget(QLabel("接收数据:"))

        self.receive_text = QTextEdit()
        self.receive_text.setReadOnly(True)
        data_layout.addWidget(self.receive_text)

        left_splitter.addWidget(data_frame)

        # 调试信息区域
        debug_frame = QFrame()
        debug_layout = QVBoxLayout(debug_frame)
        debug_layout.addWidget(QLabel("调试信息:"))

        self.debug_text = QTextEdit()
        self.debug_text.setReadOnly(True)
        self.debug_text.setStyleSheet("color: #666;")
        debug_layout.addWidget(self.debug_text)

        left_splitter.addWidget(debug_frame)

        left_splitter.setSizes([400, 200])
        splitter.addWidget(left_splitter)

        # 热力图显示区域
        thermal_frame = QFrame()
        thermal_layout = QVBoxLayout(thermal_frame)
        thermal_layout.addWidget(QLabel("温度热力图:"))

        self.thermal_viewer = ThermalViewer(width=7, height=6, dpi=100)
        thermal_layout.addWidget(self.thermal_viewer)

        splitter.addWidget(thermal_frame)

        # 设置分割器比例
        splitter.setSizes([500, 900])
        main_layout.addWidget(splitter)

        # 3. 发送设置区域
        send_setting_layout = QHBoxLayout()

        self.hex_send_check = QCheckBox("十六进制发送")
        self.hex_show_check = QCheckBox("十六进制显示")
        send_setting_layout.addWidget(self.hex_send_check)
        send_setting_layout.addWidget(self.hex_show_check)

        main_layout.addLayout(send_setting_layout)

        # 4. 数据发送区域
        send_layout = QHBoxLayout()

        self.send_text = QTextEdit()
        self.send_text.setMaximumHeight(80)
        send_layout.addWidget(self.send_text)

        self.send_btn = QPushButton("发送")
        self.send_btn.clicked.connect(self.send_data)
        self.send_btn.setMaximumHeight(80)
        send_layout.addWidget(self.send_btn)

        main_layout.addLayout(send_layout)

        # 设置中心部件
        central_widget = QWidget()
        central_widget.setLayout(main_layout)
        self.setCentralWidget(central_widget)

    def refresh_ports(self):
        """刷新串口列表"""
        current_port = self.port_combo.currentText()
        self.port_combo.clear()

        # 获取所有可用串口
        ports = serial.tools.list_ports.comports()
        for port in ports:
            self.port_combo.addItem(f"{port.device} - {port.description}")

        # 恢复之前选择的串口
        if current_port and self.port_combo.findText(current_port) >= 0:
            self.port_combo.setCurrentText(current_port)

    def toggle_connection(self):
        """打开/关闭串口连接"""
        if self.serial_port and self.serial_port.is_open:
            # 关闭串口
            self.close_serial()
            self.connect_btn.setText("打开串口")
            self.receive_text.append("串口已关闭")
        else:
            # 打开串口
            try:
                # 获取选中的串口名（提取设备名部分）
                port_text = self.port_combo.currentText()
                if not port_text:
                    self.receive_text.append("请选择串口")
                    return
                port_name = port_text.split(" - ")[0]

                # 配置串口参数
                baudrate = int(self.baudrate_combo.currentText())
                self.serial_port = serial.Serial(
                    port=port_name,
                    baudrate=baudrate,
                    timeout=0.1,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    bytesize=serial.EIGHTBITS
                )

                if self.serial_port.is_open:
                    self.connect_btn.setText("关闭串口")
                    self.receive_text.append(f"串口 {port_name} 已打开，波特率 {baudrate}")

                    # 启动接收线程
                    self.receive_thread = SerialThread(self.serial_port)
                    self.receive_thread.data_received.connect(self.append_receive_data)
                    self.receive_thread.thermal_data_ready.connect(self.thermal_viewer.update_thermal_data)
                    self.receive_thread.debug_info.connect(self.append_debug_info)
                    self.receive_thread.start()
            except Exception as e:
                self.receive_text.append(f"打开失败: {str(e)}")
                self.debug_text.append(f"打开失败: {str(e)}")
                self.serial_port = None

    def append_receive_data(self, data):
        """添加接收的数据到显示区"""
        if self.hex_show_check.isChecked() and not data.startswith("[二进制数据]") and not data.startswith(
                "接收错误") and not data.startswith("数据解析错误"):
            # 如果需要十六进制显示，且不是错误信息
            try:
                # 尝试将文本转换为十六进制
                hex_data = ' '.join([f'{ord(c):02X}' for c in data]) + ' '
                self.receive_text.insertPlainText(hex_data)
            except:
                self.receive_text.insertPlainText(data)
        else:
            self.receive_text.insertPlainText(data)

        # 自动滚动到底部
        self.receive_text.moveCursor(QTextCursor.End)

    def append_debug_info(self, info):
        """添加调试信息"""
        from datetime import datetime
        current_time = datetime.now().strftime("%H:%M:%S")
        self.debug_text.append(f"[{current_time}] {info}")
        self.debug_text.moveCursor(QTextCursor.End)

    def send_data(self):
        """发送数据"""
        if not self.serial_port or not self.serial_port.is_open:
            self.receive_text.append("请先打开串口")
            return

        data = self.send_text.toPlainText()
        if not data:
            return

        try:
            if self.hex_send_check.isChecked():
                # 十六进制发送，需要先解析
                data = data.replace(' ', '')
                hex_data = bytes.fromhex(data)
                self.serial_port.write(hex_data)
                self.receive_text.append(f"发送(十六进制): {data}")
            else:
                # 字符串发送
                self.serial_port.write(data.encode('utf-8'))
                self.receive_text.append(f"发送: {data}")

            # 清空发送区
            self.send_text.clear()
        except Exception as e:
            self.receive_text.append(f"发送错误: {str(e)}")

    def close_serial(self):
        """关闭串口和接收线程"""
        if self.receive_thread and self.receive_thread.isRunning():
            self.receive_thread.stop()
            self.receive_thread = None

        if self.serial_port and self.serial_port.is_open:
            self.serial_port.close()
            self.serial_port = None

    def closeEvent(self, event):
        """窗口关闭时确保资源释放"""
        self.close_serial()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = SerialThermalTool()
    window.show()
    sys.exit(app.exec_())
