"""'Kontrol' paneli: Pixhawk USB port secimi, surus/konum kaydi baslat-
durdur butonlari, canli komut/durum log'u ve GPS yoksa gosterilen
'konum alinamadi' uyarisi.

MainWindow ile sadece sinyaller (port_apply_requested, drive_toggle_requested,
konum_toggle_requested) ve durum guncelleme metodlariyla konusur; MAVLink/
surus mantigindan tamamen habersizdir."""

import os
import time

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QPixmap
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

try:
    from serial.tools import list_ports
except ImportError:
    list_ports = None

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAR_ICON_PATH = os.path.join(PROJECT_DIR, "assets", "araba.png")


class ControlPanel(QWidget):
    port_apply_requested = pyqtSignal(str)
    drive_toggle_requested = pyqtSignal(bool)
    konum_toggle_requested = pyqtSignal(bool)

    def __init__(self, default_port, parent=None):
        super().__init__(parent)

        log_dir = os.path.join(PROJECT_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, time.strftime("oturum_%Y%m%d_%H%M%S.log"))
        self._log_file = open(log_path, "a", encoding="utf-8")

        layout = QVBoxLayout(self)

        # --- Pixhawk USB port secimi ---
        port_box = QGroupBox("Pixhawk Baglantisi")
        port_layout = QHBoxLayout(port_box)
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self._refresh_ports(default_port)
        port_layout.addWidget(self.port_combo, stretch=1)
        refresh_btn = QPushButton("Yenile")
        refresh_btn.clicked.connect(lambda: self._refresh_ports(self.port_combo.currentText()))
        port_layout.addWidget(refresh_btn)
        apply_btn = QPushButton("Uygula")
        apply_btn.clicked.connect(
            lambda: self.port_apply_requested.emit(self.port_combo.currentText().strip())
        )
        port_layout.addWidget(apply_btn)
        layout.addWidget(port_box)

        self.connection_label = QLabel("Pixhawk: -")
        self.connection_label.setWordWrap(True)
        layout.addWidget(self.connection_label)

        self.mqtt_connection_label = QLabel("MQTT (koprulenme karti): -")
        self.mqtt_connection_label.setWordWrap(True)
        layout.addWidget(self.mqtt_connection_label)

        # --- Telemetri: GPS/RTK fix, IMU hizi, gomulu (AnaBeyin) geri bildirimi ---
        telemetry_box = QGroupBox("Telemetri")
        telemetry_layout = QVBoxLayout(telemetry_box)
        self.gps_fix_label = QLabel("GPS/RTK: -")
        self.imu_rate_label = QLabel("IMU: -")
        self.embedded_label = QLabel("Gomulu: -")
        self.embedded_label.setWordWrap(True)
        for widget in (self.gps_fix_label, self.imu_rate_label, self.embedded_label):
            telemetry_layout.addWidget(widget)
        layout.addWidget(telemetry_box)
        self._feedback = {}

        # --- "Konum alinamadi" uyarisi (GPS fix yokken gorunur) ---
        self.no_fix_widget = QWidget()
        no_fix_layout = QHBoxLayout(self.no_fix_widget)
        no_fix_layout.setContentsMargins(0, 0, 0, 0)
        icon_label = QLabel()
        pixmap = QPixmap(CAR_ICON_PATH)
        if not pixmap.isNull():
            icon_label.setPixmap(pixmap.scaledToWidth(48, Qt.SmoothTransformation))
        no_fix_layout.addWidget(icon_label)
        no_fix_layout.addWidget(QLabel("Konum alinamadi"))
        no_fix_layout.addStretch()
        layout.addWidget(self.no_fix_widget)
        self.no_fix_widget.hide()

        # --- Baslat/durdur butonlari ---
        self.drive_button = QPushButton("Otonoma Baslat")
        self.drive_button.setCheckable(True)
        self.drive_button.toggled.connect(self.drive_toggle_requested.emit)
        layout.addWidget(self.drive_button)

        self.konum_button = QPushButton("Konum Kaydini Baslat")
        self.konum_button.setCheckable(True)
        self.konum_button.toggled.connect(self.konum_toggle_requested.emit)
        layout.addWidget(self.konum_button)

        # --- Anlik komut/durum log'u (terminal) ---
        layout.addWidget(QLabel("Log"))
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        layout.addWidget(self.log_view, stretch=1)

    def _refresh_ports(self, keep_text=None):
        self.port_combo.clear()
        ports = [p.device for p in list_ports.comports()] if list_ports is not None else []
        if keep_text and keep_text not in ports:
            ports.insert(0, keep_text)
        self.port_combo.addItems(ports)
        if keep_text:
            self.port_combo.setCurrentText(keep_text)

    def log(self, message):
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
        self.log_view.appendPlainText(line)
        self._log_file.write(line + "\n")
        self._log_file.flush()

    def close_log(self):
        if not self._log_file.closed:
            self._log_file.close()

    def set_connection_state(self, connected, message):
        self.connection_label.setText(f"Pixhawk: {message}")
        if connected:
            self.no_fix_widget.hide()
        self.log(message)

    def set_mqtt_connection_state(self, connected, message):
        self.mqtt_connection_label.setText(f"MQTT (koprulenme karti): {message}")
        self.log(message)

    def set_fix_lost(self):
        self.no_fix_widget.show()
        self.log("Konum alinamadi.")

    def set_fix_ok(self):
        self.no_fix_widget.hide()

    def set_gps_status(self, fix_type_name, satellites):
        self.gps_fix_label.setText(f"GPS/RTK: {fix_type_name} ({satellites} uydu)")

    def set_imu_rate(self, hz):
        self.imu_rate_label.setText(f"IMU: {hz:.1f} Hz")

    def set_embedded_feedback(self, field, value):
        """AnaBeyin'den MQTT ile gelen tek bir geri bildirim alanini
        gunceller (bkz. car/mqtt_link.py: feedback_received sinyali)."""
        self._feedback[field] = value
        labels = {
            "mod": "Mod",
            "hiz_sol": "Hiz Sol",
            "hiz_sag": "Hiz Sag",
            "son_komut_ms": "Son Komut (ms)",
            "diferansiyel": "Diferansiyel",
            "sinyal": "Sinyal",
            "farlar": "Farlar",
        }
        parcalar = [f"{labels.get(k, k)}: {v}" for k, v in self._feedback.items()]
        self.embedded_label.setText("Gomulu: " + ", ".join(parcalar))

    def set_driving_active(self, active):
        self.drive_button.blockSignals(True)
        self.drive_button.setChecked(active)
        self.drive_button.blockSignals(False)
        self.drive_button.setText("Otonoma Durdur" if active else "Otonoma Baslat")

    def set_driving_enabled(self, enabled):
        self.drive_button.setEnabled(enabled)

    def set_konum_active(self, active):
        self.konum_button.blockSignals(True)
        self.konum_button.setChecked(active)
        self.konum_button.blockSignals(False)
        self.konum_button.setText("Konum Kaydini Durdur" if active else "Konum Kaydini Baslat")
