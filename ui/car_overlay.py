"""Harita uzerinde canli arac konumunu araba.png ile gosteren katman ogesi.

QgsMapCanvasItem'dan turetilir: harita kaydirilsa/yakinlastirilsa bile
(bu uygulamada kilitli olsa da) konumunu harita koordinatina gore dogru
tutar. Konum, CarController.position_changed sinyaliyle guncellenir."""

import os

from qgis.core import QgsPointXY
from qgis.gui import QgsMapCanvasItem
from qgis.PyQt.QtCore import QRectF, Qt
from qgis.PyQt.QtGui import QPixmap

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAR_ICON_PATH = os.path.join(PROJECT_DIR, "assets", "araba.png")

# araba.png varsayilan halinde yatay (govdesi sag-sol yonunde) duruyor;
# heading=0 (kuzey/yukari) ile hizalamak icin 90 derecelik duzeltme
# uygulaniyor. Yon ters gorunurse bu degeri -90 yapin.
ICON_HEADING_OFFSET_DEG = 90

ICON_SIZE_PX = 28


class CarOverlay(QgsMapCanvasItem):
    """Verilen lat/lon konumunda, heading'e gore dondurulmus araba.png'yi
    canvas uzerinde cizer."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self._pixmap = QPixmap(CAR_ICON_PATH)
        if not self._pixmap.isNull():
            self._pixmap = self._pixmap.scaled(
                ICON_SIZE_PX, ICON_SIZE_PX, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        self._center = QgsPointXY(0, 0)
        self._heading = 0.0
        self.setZValue(100)
        self.hide()

    def set_position(self, lat, lon, heading):
        self._center = QgsPointXY(lon, lat)
        self._heading = heading
        self.updatePosition()
        self.show()
        self.update()

    def clear(self):
        self.hide()

    def updatePosition(self):
        self.setPos(self.toCanvasCoordinates(self._center))

    def boundingRect(self):
        half = ICON_SIZE_PX
        return QRectF(-half, -half, half * 2, half * 2)

    def paint(self, painter, option=None, widget=None):
        if self._pixmap.isNull():
            return
        painter.save()
        painter.rotate(self._heading + ICON_HEADING_OFFSET_DEG)
        painter.drawPixmap(-self._pixmap.width() // 2, -self._pixmap.height() // 2, self._pixmap)
        painter.restore()
