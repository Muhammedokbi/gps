"""Cografi hesaplamalar: iki nokta arasi mesafe ve yon (bearing)."""

import math

EARTH_RADIUS_M = 6371000


def haversine(lat1, lon1, lat2, lon2):
    """Iki lat/lon noktasi arasindaki mesafeyi metre cinsinden dondurur."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_M * c


def bearing_deg(lat1, lon1, lat2, lon2):
    """1. noktadan 2. noktaya olan yonu derece cinsinden (kuzeyden saat
    yonunde, 0-360) dondurur."""
    y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) -
         math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.cos(math.radians(lon2 - lon1)))
    return (math.degrees(math.atan2(y, x)) + 360) % 360
