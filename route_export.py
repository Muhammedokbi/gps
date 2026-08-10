"""Cizilen rota noktalarini latitude,longitude,heading formatinda CSV'ye
kaydetme mantigi. Arayuzden (QMessageBox, QFileDialog vb.) bagimsizdir."""

import csv
import math

from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform

WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")


def bearing(p1, p2):
    """Iki nokta arasindaki pusula yonunu (derece, 0=kuzey, saat yonu) hesaplar."""
    dlon = p2.x() - p1.x()
    dlat = p2.y() - p1.y()
    angle = math.degrees(math.atan2(dlon, dlat))
    return (angle + 360) % 360


def to_wgs84(points, source_crs, transform_context):
    if source_crs == WGS84:
        return list(points)
    transform = QgsCoordinateTransform(source_crs, WGS84, transform_context)
    return [transform.transform(p) for p in points]


def points_to_rows(points):
    """WGS84 noktalarini (latitude, longitude, heading) satirlarina cevirir.
    Son noktanin heading'i, kendisinden onceki segmentin yonunu tekrar eder."""
    rows = []
    for i, point in enumerate(points):
        if i < len(points) - 1:
            heading = bearing(point, points[i + 1])
        elif rows:
            heading = rows[-1][2]
        else:
            heading = 0.0
        rows.append((point.y(), point.x(), round(heading, 1)))
    return rows


def save_route_csv(path, points, source_crs, transform_context):
    """Rota noktalarini CSV dosyasina yazar. En az 2 nokta gerekir."""
    if len(points) < 2:
        raise ValueError("Rota en az iki nokta icermeli.")

    wgs84_points = to_wgs84(points, source_crs, transform_context)
    rows = points_to_rows(wgs84_points)

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["latitude", "longitude", "heading"])
        writer.writerows(rows)
