"""Ana pencere: harita tuvali, katman paneli, arac cubugu ve durum cubugu."""

import os

from qgis.core import QgsCoordinateTransform, QgsPointXY, QgsProject, QgsLayerTreeModel, QgsRectangle
from qgis.gui import QgsLayerTreeView, QgsLayerTreeMapCanvasBridge
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QGuiApplication
from qgis.PyQt.QtWidgets import (
    QMainWindow,
    QDockWidget,
    QToolBar,
    QAction,
    QActionGroup,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMessageBox,
)

from map_tools import LockedMapCanvas, LockedMapTool, RouteDrawTool
from point_shift import shift_layer_features
from route_export import save_route_csv

# Her sehrin kilitli gorunumu: sabit olcek ve sabit merkez (harita
# CRS'inde, ör. WGS84 derece). Elle konumlandirma araciyla bulunup
# sabitlenmistir; kaydirma/yakinlastirma kapali oldugu icin kullanici
# tarafindan degistirilemez.
VIEW_SETTINGS = {
    "Gebze": {"scale": 270, "center": (29.50899311, 40.78996325)},
    "Zonguldak": {"scale": 140, "center": (31.76795828, 41.45460885)},
}

CITIES = ["Gebze", "Zonguldak"]


class MapViewer(QMainWindow):
    def __init__(self, harita_dir, city=None):
        super().__init__()
        self.setWindowTitle("Harita Goruntuleyici")
        self.resize(1200, 850)
        self._center_on_screen()

        self.harita_dir = harita_dir
        self.current_city = None
        self.project = QgsProject.instance()

        # --- Harita tuvali ---
        # Fare tekerlegiyle yakinlastirmayi da engelleyen kilitli tuval.
        self.canvas = LockedMapCanvas()
        self.canvas.setCanvasColor(Qt.white)
        self.canvas.enableAntiAliasing(True)
        self.setCentralWidget(self.canvas)

        # --- Katman paneli ---
        self.layer_tree_view = QgsLayerTreeView()
        self.layer_tree_model = QgsLayerTreeModel(self.project.layerTreeRoot())
        self.layer_tree_model.setFlag(QgsLayerTreeModel.AllowNodeReorder, True)
        self.layer_tree_model.setFlag(QgsLayerTreeModel.AllowNodeRename, True)
        self.layer_tree_model.setFlag(QgsLayerTreeModel.AllowNodeChangeVisibility, True)
        self.layer_tree_view.setModel(self.layer_tree_model)

        dock = QDockWidget("Katmanlar", self)
        dock.setWidget(self.layer_tree_view)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

        # Katman agacindaki isaret kutulari (checkbox) ile canvas'ta
        # gosterilen katmanlari otomatik senkronize eder.
        self.bridge = QgsLayerTreeMapCanvasBridge(self.project.layerTreeRoot(), self.canvas)

        # --- Harita araclari ---
        # Kaydirma/hareket ettirme kilitli: varsayilan arac hicbir surukleme
        # islemi yapmiyor. Rota cizmek icin ayri bir arac var.
        self.lock_tool = LockedMapTool(self.canvas)
        self.route_tool = RouteDrawTool(self.canvas, on_finished=self._finish_route_drawing)

        self._build_toolbar()
        self._build_statusbar()

        self.canvas.setMapTool(self.lock_tool)
        self.canvas.xyCoordinates.connect(self._show_coordinates)
        self.canvas.scaleChanged.connect(self._show_scale)

        self._load_city(city or CITIES[0])

    def _center_on_screen(self):
        screen_geometry = QGuiApplication.primaryScreen().availableGeometry()
        frame_geometry = self.frameGeometry()
        frame_geometry.moveCenter(screen_geometry.center())
        self.move(frame_geometry.topLeft())

    def showEvent(self, event):
        super().showEvent(event)
        # Pencere ilk kez gercekten gorunur oldugunda (canvas gercek
        # boyutuna kavustugunda) sabit gorunumu bir daha uygula; daha once
        # (henuz gosterilmeden) hesaplanan olcek/merkez, canvas boyutu
        # degistigi icin hafifce kayabiliyor.
        if not getattr(self, "_view_locked_after_show", False):
            self._lock_view()
            self._view_locked_after_show = True

    def _lock_view(self):
        """Haritayi aktif sehrin VIEW_SETTINGS'teki sabit olcegine ve
        merkezine kilitler."""
        settings = VIEW_SETTINGS[self.current_city]
        self.canvas.zoomScale(settings["scale"])
        self.canvas.setCenter(QgsPointXY(*settings["center"]))
        self.canvas.refresh()

    def _build_toolbar(self):
        toolbar = QToolBar("Araclar", self)
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        # Sehir secici: her sehrin kendi Harita/<Sehir>/map.qgz projesi vardir.
        self.city_actions = {}
        city_group = QActionGroup(self)
        city_group.setExclusive(True)
        for city in CITIES:
            action = QAction(city, self, checkable=True)
            action.triggered.connect(lambda checked, c=city: self._load_city(c))
            city_group.addAction(action)
            toolbar.addAction(action)
            self.city_actions[city] = action

        toolbar.addSeparator()

        # Harita kilitli: kaydirma/yakinlastirma/uzaklastirma kapali, gorunum
        # her zaman sehrin sabit olcek/merkezinde (VIEW_SETTINGS) kalir. Tek
        # secilebilir "arac" rota cizmedir.
        self.route_action = QAction("Rota Ciz", self, checkable=True)
        self.route_action.triggered.connect(self._toggle_route_drawing)
        toolbar.addAction(self.route_action)

        refresh_action = QAction("Yenile", self)
        refresh_action.triggered.connect(self.canvas.refresh)
        toolbar.addAction(refresh_action)

        toolbar.addSeparator()

        self.clear_route_action = QAction("Rotayi Temizle", self)
        self.clear_route_action.triggered.connect(self._clear_route)
        toolbar.addAction(self.clear_route_action)

        self.save_route_action = QAction("Rotayi Kaydet", self)
        self.save_route_action.triggered.connect(self._save_route_dialog)
        toolbar.addAction(self.save_route_action)

        toolbar.addSeparator()

        self.shift_points_action = QAction("Noktalari Kaydir", self)
        self.shift_points_action.triggered.connect(self._shift_points_dialog)
        toolbar.addAction(self.shift_points_action)

    def _build_statusbar(self):
        self.coord_label = QLabel("Koordinat: -")
        self.scale_label = QLabel("Olcek: -")
        self.statusBar().addPermanentWidget(self.coord_label)
        self.statusBar().addPermanentWidget(self.scale_label)

    def _show_coordinates(self, point):
        self.coord_label.setText(f"Koordinat: {point.x():.6f}, {point.y():.6f}")

    def _show_scale(self, scale):
        self.scale_label.setText(f"Olcek: 1:{int(scale)}")

    # --- Rota cizme ---

    def _toggle_route_drawing(self, checked):
        if checked:
            self.canvas.setMapTool(self.route_tool)
        else:
            self.canvas.setMapTool(self.lock_tool)

    def _finish_route_drawing(self):
        self.canvas.setMapTool(self.lock_tool)
        self.route_action.setChecked(False)

    def _clear_route(self):
        self.route_tool.clear()

    def _save_route_dialog(self):
        points = self.route_tool.points
        if len(points) < 2:
            QMessageBox.information(
                self, "Rota Kaydet",
                "Kaydetmeden once en az iki nokta iceren bir rota cizin (Rota Ciz araci ile haritaya tiklayin).",
            )
            return

        path, _ = QFileDialog.getSaveFileName(self, "Rotayi Kaydet", "rota.csv", "CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"

        dest_crs = self.canvas.mapSettings().destinationCrs()
        try:
            save_route_csv(path, points, dest_crs, self.project.transformContext())
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Hata", f"Rota kaydedilemedi: {exc}")
            return

        QMessageBox.information(self, "Rota Kaydet", f"Rota kaydedildi: {path}")

    # --- Nokta kaydirma ---

    def _shift_points_dialog(self):
        layer = self.layer_tree_view.currentLayer()
        if layer is None:
            layers = self.project.mapLayersByName("konumlar")
            layer = layers[0] if layers else None
        if layer is None:
            QMessageBox.warning(
                self, "Noktalari Kaydir",
                "Kaydirilacak katman bulunamadi. Once katman panelinden bir katman secin.",
            )
            return

        north, ok = QInputDialog.getDouble(
            self, "Noktalari Kaydir",
            f"'{layer.name()}' katmanini kuzeye kac metre kaydirayim?\n(guneye kaydirmak icin negatif deger girin)",
            0.0, -1000.0, 1000.0, 2,
        )
        if not ok:
            return

        east, ok = QInputDialog.getDouble(
            self, "Noktalari Kaydir",
            f"'{layer.name()}' katmanini doguya kac metre kaydirayim?\n(batiya kaydirmak icin negatif deger girin)",
            0.0, -1000.0, 1000.0, 2,
        )
        if not ok:
            return

        if north == 0 and east == 0:
            return

        try:
            shifted = shift_layer_features(layer, north, east)
        except (ValueError, RuntimeError) as exc:
            QMessageBox.critical(self, "Hata", str(exc))
            return

        self.canvas.refresh()
        QMessageBox.information(
            self, "Noktalari Kaydir",
            f"'{layer.name()}' katmanindaki {shifted} ozellik kaydirildi ve kaynak dosyaya kaydedildi.",
        )

    # --- Sehir / proje yukleme ---

    def _load_city(self, city):
        path = os.path.join(self.harita_dir, city, "map.qgz")
        if not os.path.exists(path):
            QMessageBox.information(
                self, "Proje bulunamadi",
                f"'{city}' icin henuz bir harita eklenmemis.\n"
                f"Beklenen dosya: {path}",
            )
            action = self.city_actions.get(city)
            if action is not None:
                action.setChecked(city == self.current_city)
            return

        self.current_city = city
        action = self.city_actions.get(city)
        if action is not None:
            action.setChecked(True)
        self.load_project(path)

    def load_project(self, path):
        ok = self.project.read(path)
        if not ok:
            QMessageBox.critical(self, "Hata", f"Proje acilamadi: {path}")
            return

        self.setWindowTitle(f"Harita Goruntuleyici - {os.path.basename(path)}")
        self.layer_tree_model.setRootGroup(self.project.layerTreeRoot())

        # Sehir degisiminde aktif araci sifirla (onceki sehirde secili
        # kalmis rota araci yeni projede yanlislikla aktif kalmasin).
        self.route_action.setChecked(False)
        self.canvas.setMapTool(self.lock_tool)

        self.canvas.setDestinationCrs(self.project.crs())
        self.bridge.setCanvasLayers()

        # Projenin kendi kayitli goruntusunu (QGIS Desktop'ta en son goruldugu
        # hali) kullanmayi dene; yoksa gorunur katmanlardan hesapla. Ardindan
        # gorunum her zaman sabit olcek/merkeze kilitlenir.
        if not self._zoom_to_saved_view():
            self.zoom_to_full_extent()
        self._lock_view()

    def _zoom_to_saved_view(self):
        try:
            ref_extent = self.project.viewSettings().defaultViewExtent()
        except AttributeError:
            return False
        if ref_extent is None or ref_extent.isEmpty():
            return False

        dest_crs = self.project.crs()
        extent = QgsRectangle(ref_extent)
        if ref_extent.crs().isValid() and ref_extent.crs() != dest_crs:
            transform = QgsCoordinateTransform(ref_extent.crs(), dest_crs, self.project.transformContext())
            extent = transform.transformBoundingBox(extent)

        self.canvas.setExtent(extent)
        self.canvas.refresh()
        return True

    def zoom_to_full_extent(self):
        root = self.project.layerTreeRoot()
        dest_crs = self.project.crs()
        transform_context = self.project.transformContext()
        extent = None

        for layer in self.project.mapLayers().values():
            node = root.findLayer(layer.id())
            if node is not None and not node.isVisible():
                continue
            layer_extent = layer.extent()
            if layer_extent.isEmpty():
                continue
            if layer.crs() != dest_crs:
                try:
                    transform = QgsCoordinateTransform(layer.crs(), dest_crs, transform_context)
                    layer_extent = transform.transformBoundingBox(layer_extent)
                except Exception:
                    continue
            if extent is None:
                extent = QgsRectangle(layer_extent)
            else:
                extent.combineExtentWith(layer_extent)

        if extent is not None and not extent.isEmpty():
            extent.scale(1.05)
            self.canvas.setExtent(extent)
            self.canvas.refresh()
