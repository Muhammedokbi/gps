"""Tabela (trafik levhasi) noktalari: tur listesi ve katman olusturma/yukleme.

Tabela noktalari, GPS/rota noktalarindan (konumlar katmani) ayri, kendi
GeoPackage dosyasinda (Harita/<Sehir>/tabelalar.gpkg) tutulur; her sehir
projesi acildiginda katman yoksa olusturulur, varsa oldugu gibi yuklenir.

SIGN_TYPES, QGIS'teki SVG sembol kutuphanesindeki kategorilerden sadece
GERCEK tabela (levha_*) olanlaridir; car_agent, trafik_koni, lamba_trafik,
yaya_insan, zemin_yaya_gecidi, node_pin_point, waypoint gibi tabela
OLMAYAN kategoriler kasitli olarak disarida birakildi."""

import os

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsField,
    QgsFields,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsRendererCategory,
    QgsTextFormat,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor

SIGN_TYPES = [
    "levha_dur",
    "levha_durak",
    "levha_engel",
    "levha_girilmez",
    "levha_ileri_veya_saga_yon",
    "levha_ileri_veya_sola_yon",
    "levha_park",
    "levha_park_yapilmaz",
    "levha_park_yapilmaz_2",
    "levha_engelli",
    "levha_saga_donulmez",
    "levha_saga_mecburi_yon",
    "levha_sagdan_gidiniz",
    "levha_soldan_gidiniz",
    "levha_ada",
    "levha_sola_donulmez",
    "levha_sola_mecburi_yon",
    "levha_tasit_trafigine_kapali",
    "levha_yaya_gecidi",
    "levha_yol_calismasi",
]

LAYER_NAME = "tabelalar"


def _create_empty_layer(gpkg_path):
    fields = QgsFields()
    fields.append(QgsField("tur", QVariant.String))
    fields.append(QgsField("latitude", QVariant.Double))
    fields.append(QgsField("longitude", QVariant.Double))

    save_options = QgsVectorFileWriter.SaveVectorOptions()
    save_options.driverName = "GPKG"
    save_options.fileEncoding = "UTF-8"
    save_options.layerName = LAYER_NAME

    writer = QgsVectorFileWriter.create(
        gpkg_path, fields, QgsWkbTypes.Point,
        QgsCoordinateReferenceSystem("EPSG:4326"),
        QgsCoordinateTransformContext(), save_options,
    )
    if writer.hasError():
        raise RuntimeError(f"Tabela katmani olusturulamadi: {writer.errorMessage()}")
    del writer


def _style_signs_layer(layer):
    """Her tabela turune ayri (sabit/tekrarlanabilir) bir renk verir ve
    fotograf eklenene kadar her noktanin turunu haritada yazi olarak
    gosterir (bkz. label)."""
    categories = []
    for i, sign_type in enumerate(SIGN_TYPES):
        # Altin oran adimi: turler arka arkaya birbirine yakin renk almasin.
        hue = int((i * 137.508) % 360)
        color = QColor.fromHsv(hue, 210, 230)
        symbol = QgsMarkerSymbol.createSimple({
            "name": "circle",
            "color": color.name(),
            "size": "3.6",
            "outline_color": "black",
            "outline_width": "0.4",
        })
        categories.append(QgsRendererCategory(sign_type, symbol, sign_type))
    layer.setRenderer(QgsCategorizedSymbolRenderer("tur", categories))

    label_settings = QgsPalLayerSettings()
    label_settings.fieldName = "tur"
    label_settings.enabled = True
    text_format = QgsTextFormat()
    text_format.setSize(8)
    label_settings.setFormat(text_format)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(label_settings))
    layer.setLabelsEnabled(True)

    # Haritaya tiklayinca/uzerine gelince tur adini gosteren tooltip.
    layer.setMapTipTemplate("[% \"tur\" %]")


def ensure_signs_layer(harita_dir, city):
    """Harita/<sehir>/tabelalar.gpkg dosyasini (yoksa olusturarak) yukler,
    her tur icin ayri renk ve etiket uygular, QgsVectorLayer olarak dondurur."""
    gpkg_path = os.path.join(harita_dir, city, "tabelalar.gpkg")
    if not os.path.exists(gpkg_path):
        _create_empty_layer(gpkg_path)

    layer = QgsVectorLayer(f"{gpkg_path}|layername={LAYER_NAME}", LAYER_NAME, "ogr")
    if not layer.isValid():
        raise RuntimeError(f"Tabela katmani acilamadi: {gpkg_path}")
    _style_signs_layer(layer)
    return layer
