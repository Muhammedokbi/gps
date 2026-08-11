"""Harita tuvali (QgsMapCanvas) uzerinde kullanilan ozel arac ve tuval siniflari."""

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsWkbTypes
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


class SignAddTool(QgsMapTool):
    """Haritaya tiklayarak, o an secili turde (get_sign_type()) bir tabela
    noktasi ekler ve katmana kalici olarak yazar."""

    def __init__(self, canvas, layer, get_sign_type, on_added=None):
        super().__init__(canvas)
        self.layer = layer
        self.get_sign_type = get_sign_type
        self.on_added = on_added
        self.setCursor(Qt.CrossCursor)

    def canvasReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        sign_type = self.get_sign_type()
        if not sign_type:
            return

        point = self.toMapCoordinates(event.pos())
        feature = QgsFeature(self.layer.fields())
        feature.setGeometry(QgsGeometry.fromPointXY(point))
        feature.setAttribute("tur", sign_type)
        feature.setAttribute("latitude", point.y())
        feature.setAttribute("longitude", point.x())

        if not self.layer.isEditable():
            self.layer.startEditing()
        self.layer.addFeature(feature)
        self.layer.commitChanges()

        if self.on_added:
            self.on_added(sign_type, point)


def _find_nearest_feature(layer, canvas, point, search_radius_px):
    """layer'daki noktalar arasindan point'e (harita koordinati) en yakin
    olani search_radius_px piksel icindeyse fid'ini dondurur, yoksa None."""
    search_map_units = search_radius_px * canvas.mapUnitsPerPixel()
    best_fid = None
    best_dist = None
    for feature in layer.getFeatures():
        geom = feature.geometry()
        if geom is None or geom.isEmpty():
            continue
        dist = geom.distance(QgsGeometry.fromPointXY(point))
        if dist <= search_map_units and (best_dist is None or dist < best_dist):
            best_dist = dist
            best_fid = feature.id()
    return best_fid


class SignMoveTool(QgsMapTool):
    """Var olan bir tabela noktasina basip surukleyerek tasir; fare
    birakildiginda yeni konum katmana kalici olarak yazilir."""

    SEARCH_RADIUS_PX = 15

    def __init__(self, canvas, layer):
        super().__init__(canvas)
        self.layer = layer
        self.setCursor(Qt.OpenHandCursor)
        self._dragging_fid = None
        self.rubber_band = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
        self.rubber_band.setColor(QColor(255, 140, 0))
        self.rubber_band.setIconSize(14)

    def canvasPressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        point = self.toMapCoordinates(event.pos())
        fid = _find_nearest_feature(self.layer, self.canvas(), point, self.SEARCH_RADIUS_PX)
        if fid is None:
            return
        self._dragging_fid = fid
        self.setCursor(Qt.ClosedHandCursor)
        self.rubber_band.reset(QgsWkbTypes.PointGeometry)
        self.rubber_band.addPoint(point)

    def canvasMoveEvent(self, event):
        if self._dragging_fid is None:
            return
        point = self.toMapCoordinates(event.pos())
        self.rubber_band.reset(QgsWkbTypes.PointGeometry)
        self.rubber_band.addPoint(point)

    def canvasReleaseEvent(self, event):
        if self._dragging_fid is None:
            return
        point = self.toMapCoordinates(event.pos())

        if not self.layer.isEditable():
            self.layer.startEditing()
        self.layer.changeGeometry(self._dragging_fid, QgsGeometry.fromPointXY(point))
        self.layer.changeAttributeValue(
            self._dragging_fid, self.layer.fields().indexOf("latitude"), point.y()
        )
        self.layer.changeAttributeValue(
            self._dragging_fid, self.layer.fields().indexOf("longitude"), point.x()
        )
        self.layer.commitChanges()

        self._dragging_fid = None
        self.setCursor(Qt.OpenHandCursor)
        self.rubber_band.reset(QgsWkbTypes.PointGeometry)


class SignDeleteTool(QgsMapTool):
    """Tiklanan en yakin tabela noktasini katmandan kalici olarak siler."""

    SEARCH_RADIUS_PX = 15

    def __init__(self, canvas, layer, on_deleted=None):
        super().__init__(canvas)
        self.layer = layer
        self.on_deleted = on_deleted
        self.setCursor(Qt.ForbiddenCursor)

    def canvasReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        point = self.toMapCoordinates(event.pos())
        fid = _find_nearest_feature(self.layer, self.canvas(), point, self.SEARCH_RADIUS_PX)
        if fid is None:
            return

        if not self.layer.isEditable():
            self.layer.startEditing()
        self.layer.deleteFeature(fid)
        self.layer.commitChanges()

        if self.on_deleted:
            self.on_deleted()
