"""Hedefe gore direksiyon acisi hesaplama ve MQTT'ye gonderilecek komut
metinlerini olusturma.

Komut sayi araligi (1201-1401 = "double ackerman") AnaBeyin .ino'daki
KomutOku() ile birebir eslesir; degistirilirse orada da guncellenmelidir."""

import random

from car.geo import bearing_deg

STEERING_CENTER = 1301
STEERING_RANGE = 100
STEERING_MIN = 1201
STEERING_MAX = 1401
# Hedefle aramizdaki aci farki bu dereceyi gecince direksiyon tam kilide gider.
MAX_ANGLE_DEG = 18


def calculate_steering_smooth(current_lat, current_lon, current_heading, target_lat, target_lon):
    target_bearing = bearing_deg(current_lat, current_lon, target_lat, target_lon)

    diff = target_bearing - current_heading
    if diff > 180:
        diff -= 360
    if diff < -180:
        diff += 360

    angle_ratio = max(-1, min(1, diff / MAX_ANGLE_DEG))
    steering_val = int(STEERING_CENTER + angle_ratio * STEERING_RANGE)
    return max(STEERING_MIN, min(STEERING_MAX, steering_val))


def apply_center_jitter(steering):
    """Direksiyon tam ortadaysa (STEERING_CENTER) kucuk bir rastgele oynama
    ekler; bazi surucu kartlar hep ayni degeri gorunce komutu 'bayat'
    sanip yoksayabiliyor."""
    if abs(steering - STEERING_CENTER) < 2:
        steering += random.choice([-1, 0, 1])
        steering = max(STEERING_MIN, min(STEERING_MAX, steering))
    return steering


def format_drive_command(value):
    """MQTT /oGaca/surus topic'ine gonderilecek 'SN####' komut metnini
    olusturur (bkz. ArabaGumuluKontrolKodu/AnaBeyin: esp_now_veri_geldi,
    KomutOku)."""
    return f"SN{value}"
