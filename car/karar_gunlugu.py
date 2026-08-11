"""Suruculuk sirasinda alinan her direksiyon kararini CSV loguna yazar.

main.py bu modulu ('karar_gunlugu') zaten kullaniyordu ama dosyasi projede
yoktu; suruculuk koduyla birlikte burada, ayni cagri imzasiyla (baslat/yaz/
kapat) yeniden olusturuldu."""

import csv
import os
import time

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")

FIELDS = [
    "timestamp_ms", "lat", "lon", "heading", "hiz", "hedef_idx",
    "xte", "viraj", "gps_pwm", "mod", "nihai_SN",
]

_log_file = None
_writer = None


def baslat():
    """Yeni bir log dosyasi acar: logs/gps_YYYYMMDD_HHMMSS.csv"""
    global _log_file, _writer
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, time.strftime("gps_%Y%m%d_%H%M%S.csv"))
    _log_file = open(path, "w", newline="")
    _writer = csv.DictWriter(_log_file, fieldnames=FIELDS)
    _writer.writeheader()


def yaz(**kwargs):
    if _writer is None:
        return
    _writer.writerow(kwargs)
    _log_file.flush()


def kapat():
    global _log_file, _writer
    if _log_file is not None:
        _log_file.close()
    _log_file = None
    _writer = None
