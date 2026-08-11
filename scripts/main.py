"""Terminalden, QGIS arayuzu olmadan dogrudan surus baslatmak icin ince
komut satiri sarmalayicisi.

Asil surus mantigi (rota takibi, direksiyon hesaplama, MQTT komutlari, LLM
telemetrisi, UDP DUR) car/controller.py'de; Pixhawk'tan konum okuma
car/mavlink_service.py'de; koprulenme kartiyla (ArabaGumuluKontrolKodu/
KopruEsp) MQTT haberlesmesi car/mqtt_link.py'de. Arayuzlu kullanim icin
bunun yerine main_window.py (run_map_viewer.bat) uzerindeki Kontrol
panelini kullanin; orada canli konum QGIS haritasinda araba.png ile de
gosterilir."""

import os
import sys

# scripts/ proje kokunun altinda oldugu icin, car/ paketini bulabilmesi
# icin proje kokunu sys.path'e ekle (nereden calistirilirsa calistirilsin).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qgis.PyQt.QtCore import QCoreApplication

from car.controller import CarController
from car.mavlink_service import MavlinkService
from car.mqtt_link import MqttLink


def main():
    route_csv = sys.argv[1] if len(sys.argv) > 1 else "gps_log.csv"
    port = sys.argv[2] if len(sys.argv) > 2 else None

    app = QCoreApplication(sys.argv)

    mavlink = MavlinkService(port=port)
    mqtt_link = MqttLink()
    controller = CarController(route_csv, mqtt_link)

    mavlink.connection_changed.connect(lambda ok, msg: print(f"[MAVLINK] {msg}"))
    mavlink.fix_lost.connect(lambda: print("[MAVLINK] Konum alinamadi."))
    mavlink.position_changed.connect(
        lambda lat, lon, hdg: print(f"[KONUM] {lat:.7f}, {lon:.7f} hdg={hdg:.1f}")
    )
    mavlink.position_changed.connect(controller.feed_position)
    mavlink.gps_status_changed.connect(lambda ft, name, sats: print(f"[GPS] {name} ({sats} uydu)"))
    mavlink.imu_rate_changed.connect(lambda hz: print(f"[IMU] {hz:.1f} Hz"))

    mqtt_link.connection_changed.connect(lambda ok, msg: print(f"[MQTT] {msg}"))
    mqtt_link.feedback_received.connect(lambda alan, deger: print(f"[GOMULU] {alan}={deger}"))

    controller.status_changed.connect(lambda msg: print(f"[INFO] {msg}"))
    controller.command_sent.connect(lambda msg: print(f"[KOMUT] {msg}"))
    controller.finished_driving.connect(lambda reason: (mavlink.request_stop(), mqtt_link.stop(), app.quit()))

    mavlink.start()
    mqtt_link.start()
    controller.start()

    try:
        app.exec_()
    except KeyboardInterrupt:
        print("[INFO] Program kullanici tarafindan durduruldu.")
        controller.request_stop()
        mavlink.request_stop()
        mqtt_link.stop()
        controller.wait()
        mavlink.wait()


if __name__ == "__main__":
    main()
