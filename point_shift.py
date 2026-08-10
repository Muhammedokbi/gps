"""Bir noktalar (veya herhangi bir geometri) katmanindaki tum ozellikleri
kuzey/dogu metre cinsinden bir miktar kaydirip katmanin kaynagina
(ör. GeoPackage dosyasina) kalici olarak yazan mantik."""

import math

METERS_PER_DEGREE_LAT = 111320.0


def shift_layer_features(layer, north_meters, east_meters):
    """Katmandaki tum ozellikleri verilen metre miktari kadar kaydirir ve
    degisikligi katmanin kaynagina kalici olarak yazar (commitChanges).

    Katman WGS84 (derece) veya benzeri aci-tabanli bir CRS'te varsayilir;
    metre->derece donusumu, katmanin ortalama enlemine gore yaklasik
    (equirectangular) olarak yapilir. Kucuk (bina/saha olceginde) alanlar
    icin yeterince dogrudur.

    Basari halinde kaydirilan ozellik sayisini dondurur.
    """
    extent = layer.extent()
    if extent.isEmpty():
        raise ValueError("Katmanda hicbir ozellik yok.")

    reference_lat = (extent.yMinimum() + extent.yMaximum()) / 2.0
    meters_per_degree_lon = METERS_PER_DEGREE_LAT * math.cos(math.radians(reference_lat))
    if meters_per_degree_lon <= 0:
        raise ValueError("Kaydirma bu enlemde hesaplanamiyor.")

    dlat = north_meters / METERS_PER_DEGREE_LAT
    dlon = east_meters / meters_per_degree_lon

    if not layer.isEditable():
        if not layer.startEditing():
            raise RuntimeError("Katman duzenleme moduna alinamadi.")

    shifted = 0
    for feature in layer.getFeatures():
        geom = feature.geometry()
        if geom is None or geom.isEmpty():
            continue
        geom.translate(dlon, dlat)
        layer.changeGeometry(feature.id(), geom)
        shifted += 1

    if not layer.commitChanges():
        errors = layer.commitErrors()
        layer.rollBack()
        raise RuntimeError("Degisiklikler kaydedilemedi: " + "; ".join(errors))

    return shifted
