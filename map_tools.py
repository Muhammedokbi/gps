"""Harita tuvali (QgsMapCanvas) uzerinde kullanilan ozel arac ve tuval siniflari."""

from qgis.core import QgsPointXY, QgsWkbTypes
from qgis.gui import QgsMapCanvas, QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor


class LockedMapCanvas(QgsMapCanvas):
    """Fare tekerlegiyle yakinlastirmayi da engelleyen QgsMapCanvas.

    Surukleyerek kaydirma zaten aktif bir QgsMapTool'a bagli oldugundan,
    varsayilan arac hicbir surukleme islemi yapmayan LockedMapTool oldugu
    surece kaydirma da devre disi kalir. Tekerlek olayi ise dogrudan
    QgsMapCanvas seviyesinde islendigi icin burada ayrica engellenir.
    """

    def wheelEvent(self, event):
        event.ignore()


class LockedMapTool(QgsMapTool):
    """Hicbir fareyle surukleme/kaydirma islemi yapmayan, haritayi sabit
    (kilitli) tutan varsayilan arac."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setCursor(Qt.ArrowCursor)


class RouteDrawTool(QgsMapTool):
    """Haritaya tiklayarak rota (nokta dizisi) cizmeyi saglayan arac.

    Sol tik: rotaya nokta ekler. Sag tik: rotayi bitirir.
    """

    def __init__(self, canvas, on_finished=None):
        super().__init__(canvas)
        self.on_finished = on_finished
        self.points = []
        self.rubber_band = QgsRubberBand(canvas, QgsWkbTypes.LineGeometry)
        self.rubber_band.setColor(QColor(220, 30, 30))
        self.rubber_band.setWidth(3)
        self.setCursor(Qt.CrossCursor)

    def canvasReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            point = self.toMapCoordinates(event.pos())
            self.points.append(QgsPointXY(point))
            self.rubber_band.addPoint(point, True)
        elif event.button() == Qt.RightButton:
            if self.on_finished:
                self.on_finished()

    def clear(self):
        self.points = []
        self.rubber_band.reset(QgsWkbTypes.LineGeometry)
