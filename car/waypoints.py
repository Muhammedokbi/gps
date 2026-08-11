"""Rota (waypoint) CSV dosyalarini okuma ve rota uzerinde en yakin/ileri
nokta arama."""

import csv

from car.geo import haversine


def read_waypoints(csv_path):
    """Iki formati da destekler:
    - QGIS'ten kaydedilmis/duzenlenmis CSV: lat,lon            (2 sutun)
    - konum.py'nin yazdigi log: timestamp,lat,lon,alt,heading  (5 sutun)
    Bozuk satirlar (0,0 gibi) otomatik atlanir."""
    waypoints = []
    with open(csv_path, newline="") as csvfile:
        reader = csv.reader(csvfile)
        next(reader)  # baslik satiri
        for row in reader:
            try:
                if len(row) >= 5:
                    lat, lon, heading = float(row[1]), float(row[2]), float(row[4])
                else:
                    lat, lon = float(row[0]), float(row[1])
                    heading = 0.0  # QGIS CSV'sinde heading yok; kullanilmiyor zaten
                if abs(lat) < 1.0 or abs(lon) < 1.0:
                    continue
                waypoints.append((lat, lon, heading))
            except (ValueError, IndexError):
                pass
    return waypoints


def find_closest_idx(waypoints, lat, lon, start_idx, search_window=200):
    """Aracin rotadaki en yakin noktasini bulur.
    Sadece start_idx'ten ileriye bakar, boylece rota geriye sarmaz."""
    end = min(start_idx + search_window, len(waypoints))
    best_i = start_idx
    best_d = float("inf")
    for i in range(start_idx, end):
        d = haversine(lat, lon, waypoints[i][0], waypoints[i][1])
        if d < best_d:
            best_d = d
            best_i = i
    return best_i, best_d


def find_lookahead_target(waypoints, start_idx, lookahead_m):
    """start_idx'ten itibaren rota UZERINDE lookahead_m metre yuruyup
    hedef noktayi secer. Nokta sayisina degil gercek mesafeye dayanir."""
    acc = 0.0
    i = start_idx
    while i < len(waypoints) - 1:
        d = haversine(waypoints[i][0], waypoints[i][1], waypoints[i + 1][0], waypoints[i + 1][1])
        acc += d
        i += 1
        if acc >= lookahead_m:
            break
    return i
