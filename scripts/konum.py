"""Pixhawk'tan (MAVLink) GPS konumu okuyup CSV dosyasina kaydeden bagimsiz
betik.

main_window.py'deki "Otonoma Baslat" ile takip edilecek rota bu dosyadan
DEGIL, Harita/<Sehir>/rota.csv'den okunur (bkz. QGIS'te "Rota Ciz" +
"Rotayi Kaydet"); bu betik sadece ham GPS izini kaydetmek icin kullanilir.

Kullanim:
    python konum.py <csv_yolu> [port] [baud]

main_window.py'deki "Konum Kaydini Baslat" butonu bunu ayri bir surec
olarak, tam CSV yolunu (Harita/<Sehir>/konum_kayitlari/gps_<tarih_saat>.csv)
ve o an secili MAVLink port/baud degerini komut satiri argumani olarak
gecerek baslatir. Argumansiz calistirilirsa konum_kayitlari/ altina
zaman damgali bir dosyaya, /dev/ttyACM0 uzerinden 115200 baud'da kaydeder."""

import csv
import os
import sys
import time

from pymavlink import mavutil

DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "konum_kayitlari")
DEFAULT_PORT = "/dev/ttyACM0"
DEFAULT_BAUD = 115200


def default_csv_path():
    os.makedirs(DEFAULT_DIR, exist_ok=True)
    return os.path.join(DEFAULT_DIR, time.strftime("gps_%Y%m%d_%H%M%S.csv"))


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else default_csv_path()
    port = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_PORT
    baud = int(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_BAUD

    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)

    print(f"[INFO] MAVLink baglantisi kuruluyor: {port} @ {baud} baud...", flush=True)
    connection = mavutil.mavlink_connection(port, baud=baud)
    print(f"[INFO] Konum kaydi basladi: {csv_path}", flush=True)

    log_file = open(csv_path, "w", newline="")
    csv_writer = csv.writer(log_file)
    csv_writer.writerow(["timestamp", "lat", "lon", "alt_m", "heading"])

    latest_heading = 0.0

    try:
        while True:
            msg = connection.recv_match(type=["GLOBAL_POSITION_INT", "VFR_HUD"], blocking=True)
            if not msg:
                continue

            if msg.get_type() == "VFR_HUD":
                latest_heading = msg.heading

            elif msg.get_type() == "GLOBAL_POSITION_INT":
                lat = msg.lat / 1e7
                lon = msg.lon / 1e7
                alt = msg.alt / 1000.0
                timestamp = time.time()

                csv_writer.writerow(
                    [f"{timestamp:.2f}", f"{lat:.7f}", f"{lon:.7f}", f"{alt:.2f}", f"{latest_heading:.2f}"]
                )
                log_file.flush()

                print(
                    f"CSV'ye yazildi -> LAT: {lat:.7f}, LON: {lon:.7f}, "
                    f"ALT: {alt:.2f}m, HEADING: {latest_heading:.2f}",
                    flush=True,
                )
    except KeyboardInterrupt:
        print("[INFO] Program durduruldu.", flush=True)
    finally:
        log_file.close()


if __name__ == "__main__":
    main()
