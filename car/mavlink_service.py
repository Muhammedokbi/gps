"""Pixhawk'a (MAVLink) tek baglantiyi tutan, uygulama acilir acilmaz
calismaya baslayan paylasimli servis.

Hem canli harita gosterimi hem de (surus sirasinda) CarController ayni bu
servisten beslenir; boylece ayni USB porta iki ayri baglanti acilip "port
mesgul" hatasi alinmaz. Port calisirken degistirilmek istenirse mevcut
baglanti kapatilip yenisi acilir (bkz. MainWindow._apply_mav_port).

Konumun yaninda GPS/RTK fix durumu (GPS_RAW_INT) ve IMU veri hizi
(ATTITUDE mesaj frekansi) da buradan okunup Kontrol paneline yansitilir."""

import time

from qgis.PyQt.QtCore import QThread, pyqtSignal
from pymavlink import mavutil

from car.config import CarConfig

# Bu sureden uzun süre yeni konum gelmezse "konum alinamadi" sayilir.
FIX_TIMEOUT_S = 5.0

# MAVLink GPS_FIX_TYPE degerleri (bkz. common.xml).
GPS_FIX_NAMES = {
    0: "GPS yok",
    1: "Fix yok",
    2: "2D Fix",
    3: "3D Fix",
    4: "DGPS",
    5: "RTK Float",
    6: "RTK Fixed",
    7: "Statik",
    8: "PPP",
}


class MavlinkService(QThread):
    position_changed = pyqtSignal(float, float, float)  # lat, lon, heading
    connection_changed = pyqtSignal(bool, str)  # baglandi mi, mesaj
    fix_lost = pyqtSignal()
    gps_status_changed = pyqtSignal(int, str, int)  # fix_type, fix_type_adi, uydu_sayisi
    imu_rate_changed = pyqtSignal(float)  # Hz

    def __init__(self, port=None, baud=None, config=None, parent=None):
        super().__init__(parent)
        self.cfg = config or CarConfig()
        self.port = port or self.cfg.MAV_SERIAL
        self.baud = baud or self.cfg.MAV_BAUD
        self._stop_requested = False

    def request_stop(self):
        self._stop_requested = True

    def run(self):
        self._stop_requested = False
        try:
            mav = mavutil.mavlink_connection(self.port, baud=self.baud)
        except Exception as exc:
            self.connection_changed.emit(False, f"Pixhawk'a baglanamadi ({self.port}): {exc}")
            return

        self.connection_changed.emit(True, f"Pixhawk'a baglanildi ({self.port}).")

        last_fix_time = time.monotonic()
        fix_warned = False
        imu_count = 0
        imu_window_start = time.monotonic()

        try:
            while not self._stop_requested:
                msg = mav.recv_match(
                    type=["GLOBAL_POSITION_INT", "GPS_RAW_INT", "ATTITUDE"],
                    blocking=True, timeout=1,
                )
                if msg is None:
                    if not fix_warned and time.monotonic() - last_fix_time > FIX_TIMEOUT_S:
                        fix_warned = True
                        self.fix_lost.emit()
                    continue

                msg_type = msg.get_type()

                if msg_type == "ATTITUDE":
                    imu_count += 1
                    now = time.monotonic()
                    elapsed = now - imu_window_start
                    if elapsed >= 1.0:
                        self.imu_rate_changed.emit(imu_count / elapsed)
                        imu_count = 0
                        imu_window_start = now
                    continue

                if msg_type == "GPS_RAW_INT":
                    fix_name = GPS_FIX_NAMES.get(msg.fix_type, f"Bilinmiyor ({msg.fix_type})")
                    self.gps_status_changed.emit(msg.fix_type, fix_name, msg.satellites_visible)
                    continue

                # GLOBAL_POSITION_INT
                lat = msg.lat / 1e7
                lon = msg.lon / 1e7
                # GPS fix yoksa mesaj 0,0 gelir; bunu gecerli konum sayma.
                if abs(lat) < 1.0 and abs(lon) < 1.0:
                    continue

                heading = (msg.hdg / 100) if msg.hdg != 65535 else 0.0
                last_fix_time = time.monotonic()
                fix_warned = False
                self.position_changed.emit(lat, lon, heading)
        finally:
            mav.close()
            self.connection_changed.emit(False, "Pixhawk baglantisi kapatildi.")
