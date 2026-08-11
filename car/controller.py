"""Belirlenen rotayi, disaridan beslenen canli konuma gore takip ederek
MQTT uzerinden direksiyon/hiz komutu gonderen arka plan is parcacigi.

Pixhawk'a BURADAN baglanilmaz: tek MAVLink baglantisini car/mavlink_service.py
(MavlinkService) tutar, bu sinif sadece feed_position() ile disaridan
beslenen konumu kullanir. Ayni sekilde MQTT baglantisi da tektir: tek
MqttLink (bkz. car/mqtt_link.py) disaridan verilir, burada yeniden
baglanti acilmaz. Boylece canli konum, surus baslamadan once de, surus
bitince de gosterilmeye/calismaya devam eder.
"""

import json
import queue
import socket
import time

from qgis.PyQt.QtCore import QThread, pyqtSignal

from car import karar_gunlugu
from car.config import CarConfig
from car.geo import haversine
from car.steering import apply_center_jitter, calculate_steering_smooth, format_drive_command
from car.waypoints import read_waypoints, find_closest_idx, find_lookahead_target


class CarController(QThread):
    """route_csv'deki rotayi takip ederek araci surer.

    Sinyaller:
      status_changed(mesaj): kullaniciya gosterilecek durum metni.
      command_sent(mesaj): her direksiyon komutunda log/terminal icin satir.
      finished_driving(sebep): "tamamlandi" / "udp_dur" / "durduruldu" / "hata".
    """

    status_changed = pyqtSignal(str)
    command_sent = pyqtSignal(str)
    finished_driving = pyqtSignal(str)

    def __init__(self, route_csv, mqtt_link, config=None, parent=None):
        super().__init__(parent)
        self.route_csv = route_csv
        self.mqtt_link = mqtt_link
        self.cfg = config or CarConfig()
        self._stop_requested = False
        self._positions = queue.Queue()

    def request_stop(self):
        self._stop_requested = True

    def feed_position(self, lat, lon, heading):
        """MavlinkService'ten gelen her yeni konumu bu kuyruga koyar.
        Ana (arayuz) is parcacigindan cagrilir, Queue thread-safe'dir."""
        self._positions.put((lat, lon, heading))

    def _wait_for_position(self, timeout):
        try:
            return self._positions.get(timeout=timeout)
        except queue.Empty:
            return None

    def _send(self, value):
        self.mqtt_link.publish_drive_command(format_drive_command(value))
        return value

    def run(self):
        cfg = self.cfg

        try:
            waypoints = read_waypoints(self.route_csv)
        except OSError as exc:
            self.status_changed.emit(f"Rota okunamadi: {exc}")
            self.finished_driving.emit("hata")
            return
        if not waypoints:
            self.status_changed.emit("Rota bos veya bulunamadi.")
            self.finished_driving.emit("hata")
            return

        llm_udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock.bind(("0.0.0.0", cfg.UDP_STOP_PORT))
        udp_sock.setblocking(False)

        idx = 0
        self.status_changed.emit("Ilk konum bekleniyor...")
        init_pos = self._wait_for_position(timeout=15)
        if init_pos is not None:
            init_lat, init_lon, _ = init_pos
            min_dist = float("inf")
            for i, wp in enumerate(waypoints):
                d = haversine(init_lat, init_lon, wp[0], wp[1])
                if d < min_dist:
                    min_dist = d
                    idx = i
            self.status_changed.emit(f"En yakin noktadan ({idx + 1}. nokta) baslaniyor.")
        else:
            self.status_changed.emit("Ilk GPS verisi alinamadi, 1. noktadan baslaniyor.")

        karar_gunlugu.baslat()

        # Beklerken kuyrukta biriken bayat konumlari temizle, yoksa dongu
        # eski konumlarla ise baslar.
        while not self._positions.empty():
            try:
                self._positions.get_nowait()
            except queue.Empty:
                break

        # Komut birkac kez gonderilir; tek gonderim bazen kontrolcuye ulasmiyordu.
        for _ in range(3):
            self._send(cfg.SPEED_FORWARD)
        self.status_changed.emit("Baslatildi, arac hareket ediyor.")

        finish_reason = "durduruldu"
        last_valid_lat = last_valid_lon = None
        reject_count = 0
        last_wp_i = len(waypoints) - 1

        try:
            while not self._stop_requested:
                try:
                    data, addr = udp_sock.recvfrom(1024)
                    self.status_changed.emit(f"UDP DUR mesaji alindi {addr} -> arac durduruluyor.")
                    self._send(1301)
                    self._send(500)
                    finish_reason = "udp_dur"
                    break
                except BlockingIOError:
                    pass

                pos = self._wait_for_position(timeout=1)
                if pos is None:
                    continue
                current_lat, current_lon, current_heading = pos

                # GPS'te sacma sicramalar varsa filtrele.
                if last_valid_lat is not None:
                    jump_dist = haversine(last_valid_lat, last_valid_lon, current_lat, current_lon)
                    if jump_dist > 10.0:
                        reject_count += 1
                        # Ust uste 20 red -> referans konum bozuk demektir, sifirla.
                        if reject_count >= 20:
                            last_valid_lat = None
                            last_valid_lon = None
                            reject_count = 0
                        continue

                reject_count = 0
                last_valid_lat = current_lat
                last_valid_lon = current_lon

                idx, cross_track = find_closest_idx(waypoints, current_lat, current_lon, idx)
                target_idx = find_lookahead_target(waypoints, idx, cfg.LOOKAHEAD_M)
                target_lat, target_lon, _ = waypoints[target_idx]

                finish_dist = haversine(current_lat, current_lon,
                                         waypoints[last_wp_i][0], waypoints[last_wp_i][1])
                if idx >= last_wp_i - 2 and finish_dist < cfg.FINISH_DIST:
                    self._send(1301)
                    self._send(500)
                    finish_reason = "tamamlandi"
                    break

                steering = calculate_steering_smooth(
                    current_lat, current_lon, current_heading, target_lat, target_lon
                )
                steering = apply_center_jitter(steering)
                nihai_sn = self._send(steering)
                self.command_sent.emit(
                    f"SN{nihai_sn} -> konum {current_lat:.6f},{current_lon:.6f} "
                    f"hedef#{target_idx} xte={cross_track:.2f}m"
                )

                karar_gunlugu.yaz(
                    timestamp_ms=int(time.time() * 1000),
                    lat=current_lat,
                    lon=current_lon,
                    heading=current_heading,
                    hiz=cfg.SPEED_FORWARD,
                    hedef_idx=target_idx,
                    xte=cross_track,
                    viraj="belirsiz",
                    gps_pwm=steering,
                    mod="belirsiz",
                    nihai_SN=nihai_sn,
                )

                telemetri = {
                    "timestamp_ms": int(time.time() * 1000),
                    "lat": current_lat,
                    "lon": current_lon,
                    "heading": current_heading,
                    "hiz": cfg.SPEED_FORWARD,
                    "hedef_idx": target_idx,
                    "xte": cross_track,
                    "viraj": "belirsiz",
                    "gps_pwm": steering,
                    "mod": "belirsiz",
                    "nihai_SN": nihai_sn,
                }
                try:
                    llm_udp_sock.sendto(
                        json.dumps(telemetri).encode("utf-8"), (cfg.UDP_LLM_IP, cfg.UDP_LLM_PORT)
                    )
                except OSError as exc:
                    self.status_changed.emit(f"LLM UDP gonderim hatasi: {exc}")

            if self._stop_requested and finish_reason == "durduruldu":
                self._send(1301)
                self._send(500)
        finally:
            karar_gunlugu.kapat()
            udp_sock.close()
            llm_udp_sock.close()

        self.status_changed.emit({
            "tamamlandi": "Rota tamamlandi.",
            "udp_dur": "Arac UDP DUR ile durduruldu.",
            "durduruldu": "Surus kullanici tarafindan durduruldu.",
        }.get(finish_reason, "Surus bitti."))
        self.finished_driving.emit(finish_reason)
