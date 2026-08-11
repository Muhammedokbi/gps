"""Ana pencere: harita tuvali, katman paneli, arac cubugu ve durum cubugu."""

import os
import sys
import time

from qgis.core import QgsCoordinateTransform, QgsPointXY, QgsProject, QgsLayerTreeModel, QgsRectangle, QgsWkbTypes
from qgis.gui import QgsLayerTreeView, QgsLayerTreeMapCanvasBridge, QgsMapToolPan, QgsRubberBand
from qgis.PyQt.QtCore import Qt, QProcess
from qgis.PyQt.QtGui import QColor, QGuiApplication
from qgis.PyQt.QtWidgets import (
    QMainWindow,
    QComboBox,
    QDockWidget,
    QToolBar,
    QAction,
    QActionGroup,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMessageBox,
)

from app.map_tools import (
    LockedMapCanvas, LockedMapTool, RouteDrawTool, SignAddTool, SignDeleteTool, SignMoveTool,
)
from app.point_shift import shift_layer_features
from app.route_export import save_route_csv
from app.signs import SIGN_TYPES, ensure_signs_layer
from ui.car_overlay import CarOverlay
from ui.control_panel import ControlPanel
from ui.clickable_label import ClickableLabel

try:
    # car.controller ve car.mavlink_service pymavlink'e ihtiyac duyar;
    # kurulu degilse (ör. QGIS'in kendi Python ortaminda pip install
    # pymavlink yapilmamissa) tum uygulamanin acilisini engellemesin -
    # sadece surus/canli konum ozellikleri devre disi kalsin.
    from car.config import CarConfig
    from car.controller import CarController
    from car.mavlink_service import MavlinkService
    from car.waypoints import read_waypoints
except ImportError as _car_import_error:
    CarController = None
    MavlinkService = None
    CarConfig = None
    read_waypoints = None
    CAR_IMPORT_ERROR = str(_car_import_error)
else:
    CAR_IMPORT_ERROR = None

try:
    # car.mqtt_link, koprulenme kartiyla (ArabaGumuluKontrolKodu/KopruEsp)
    # haberlesmek icin paho-mqtt'ye ihtiyac duyar; kurulu degilse otonom
    # surus komut gonderimi devre disi kalir ama uygulama yine acilir.
    from car.mqtt_link import MqttLink
except ImportError as _mqtt_import_error:
    MqttLink = None
    MQTT_IMPORT_ERROR = str(_mqtt_import_error)
else:
    MQTT_IMPORT_ERROR = None

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(APP_DIR)
KONUM_SCRIPT = os.path.join(PROJECT_ROOT, "scripts", "konum.py")
APP_NAME = "Ogaca"

# Her sehrin kilitli gorunumu: sabit olcek ve sabit merkez (harita
# CRS'inde, ör. WGS84 derece). Elle konumlandirma araciyla bulunup
# sabitlenmistir; kaydirma/yakinlastirma kapali oldugu icin kullanici
# tarafindan degistirilemez.
VIEW_SETTINGS = {
    "Gebze": {"scale": 270, "center": (29.50899311, 40.78996325)},
    "Zonguldak": {"scale": 92, "center": (31.767946, 41.454631)},
}

CITIES = ["Gebze", "Zonguldak"]


class MapViewer(QMainWindow):
    def __init__(self, harita_dir, city=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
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

        katmanlar_dock = QDockWidget("Katmanlar", self)
        katmanlar_dock.setWidget(self.layer_tree_view)
        self.addDockWidget(Qt.LeftDockWidgetArea, katmanlar_dock)

        # --- Kontrol paneli (Katmanlar'in altinda ayri bir bolme) ---
        # Pixhawk USB port secimi, surus/konum kaydi baslat-durdur ve
        # canli komut/durum log'u. bkz. ui/control_panel.py
        default_port = CarConfig().MAV_SERIAL if CarConfig is not None else ""
        self.control_panel = ControlPanel(default_port)
        self.control_panel.port_apply_requested.connect(self._apply_mav_port)
        self.control_panel.drive_toggle_requested.connect(self._toggle_driving)
        self.control_panel.konum_toggle_requested.connect(self._toggle_konum_logging)
        control_dock = QDockWidget("Kontrol", self)
        control_dock.setWidget(self.control_panel)
        self.addDockWidget(Qt.LeftDockWidgetArea, control_dock)
        self.splitDockWidget(katmanlar_dock, control_dock, Qt.Vertical)

        if MavlinkService is None:
            self.control_panel.set_driving_enabled(False)
            self.control_panel.drive_button.setToolTip(f"pymavlink kurulu degil: {CAR_IMPORT_ERROR}")
            self.control_panel.set_connection_state(False, f"pymavlink kurulu degil: {CAR_IMPORT_ERROR}")

        if MqttLink is None:
            self.control_panel.set_driving_enabled(False)
            self.control_panel.drive_button.setToolTip(f"paho-mqtt kurulu degil: {MQTT_IMPORT_ERROR}")
            self.control_panel.set_mqtt_connection_state(False, f"paho-mqtt kurulu degil: {MQTT_IMPORT_ERROR}")

        # Katman agacindaki isaret kutulari (checkbox) ile canvas'ta
        # gosterilen katmanlari otomatik senkronize eder.
        self.bridge = QgsLayerTreeMapCanvasBridge(self.project.layerTreeRoot(), self.canvas)

        # --- Harita araclari ---
        # Kaydirma/hareket ettirme kilitli: varsayilan arac hicbir surukleme
        # islemi yapmiyor. Rota cizmek icin ayri bir arac var.
        self.lock_tool = LockedMapTool(self.canvas)
        self.route_tool = RouteDrawTool(self.canvas, on_finished=self._finish_route_drawing)
        # Kamera etiketine tiklaninca haritayi elle surukleyebilmek icin
        # gecici olarak kullanilir (bkz. _toggle_camera_edit).
        self.pan_tool = QgsMapToolPan(self.canvas)
        self.camera_edit_mode = False

        # --- Tabela (trafik levhasi) noktalari ---
        # Katman ve araclar sehre gore degistigi icin gercek atama
        # load_project()'te yapilir (bkz. app/signs.py).
        self.signs_layer = None
        self.sign_add_tool = None
        self.sign_move_tool = None
        self.sign_delete_tool = None

        # --- Canli arac konumu (harita uzerinde araba.png) ---
        self.car_overlay = CarOverlay(self.canvas)
        self.car_controller = None
        self.konum_process = None
        self.mavlink_service = None
        self.has_fix = False

        # --- Koprulenme karti (MQTT): surus komutlari ve gomulu geri bildirim ---
        self.mqtt_link = None

        # Otonom surus baslayinca takip edilen rota bu rubber band ile
        # haritada gosterilir (elle rota cizmenin kirmizisindan ayirt
        # edilsin diye yesil).
        self.route_rubber_band = QgsRubberBand(self.canvas, QgsWkbTypes.LineGeometry)
        self.route_rubber_band.setColor(QColor(0, 170, 0))
        self.route_rubber_band.setWidth(3)

        self._build_toolbar()
        self._build_statusbar()

        self.canvas.setMapTool(self.lock_tool)
        self.canvas.xyCoordinates.connect(self._show_coordinates)
        self.canvas.scaleChanged.connect(self._show_scale)

        self._load_city(city or CITIES[0])

        # Arayuz acilir acilmaz canli konumu okumaya basla (surusten
        # bagimsiz); konum alinamazsa Kontrol panelinde uyari gorunur.
        if MavlinkService is not None:
            self._start_mavlink_service(default_port)

        # Ayni sekilde MQTT baglantisi da (koprulenme kartina) arayuz
        # acilir acilmaz kurulur; boylece gomulu geri bildirim "Otonoma
        # Baslat"a basmadan da izlenebilir.
        if MqttLink is not None:
            self.mqtt_link = MqttLink()
            self.mqtt_link.connection_changed.connect(self.control_panel.set_mqtt_connection_state)
            self.mqtt_link.feedback_received.connect(self.control_panel.set_embedded_feedback)
            self.mqtt_link.start()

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
        self._update_camera_label()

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

        toolbar.addSeparator()

        # Tabela (trafik levhasi) noktalari: tur secip haritaya tiklayarak
        # ekleme, var olan bir tabelayi surukleyerek tasima, tiklayarak
        # silme. bkz. app/signs.py, app/map_tools.py (SignAddTool/
        # SignMoveTool/SignDeleteTool).
        self.sign_type_combo = QComboBox()
        self.sign_type_combo.addItems(SIGN_TYPES)
        toolbar.addWidget(self.sign_type_combo)

        self.sign_add_action = QAction("Tabela Ekle", self, checkable=True)
        self.sign_add_action.triggered.connect(self._toggle_sign_add)
        toolbar.addAction(self.sign_add_action)

        self.sign_move_action = QAction("Tabela Tasi", self, checkable=True)
        self.sign_move_action.triggered.connect(self._toggle_sign_move)
        toolbar.addAction(self.sign_move_action)

        self.sign_delete_action = QAction("Tabela Sil", self, checkable=True)
        self.sign_delete_action.triggered.connect(self._toggle_sign_delete)
        toolbar.addAction(self.sign_delete_action)

        # Surus baslatma, konum kaydi ve Pixhawk port secimi artik "Kontrol"
        # panelinde (bkz. ui/control_panel.py, __init__'te olusturulur).

    def _build_statusbar(self):
        self.coord_label = QLabel("Koordinat: -")
        self.scale_label = ClickableLabel("Olcek: -")
        self.scale_label.setToolTip("Sabit olcegi degistirmek icin tiklayin")
        self.scale_label.clicked.connect(self._edit_scale)
        self.camera_label = ClickableLabel("Kamera: -")
        self.camera_label.setToolTip(
            "Tiklayip haritayi elle surukleyerek kamerayi tasiyin, "
            "bitirince tekrar tiklayip konumu kilitleyin"
        )
        self.camera_label.clicked.connect(self._toggle_camera_edit)
        self.statusBar().addPermanentWidget(self.coord_label)
        self.statusBar().addPermanentWidget(self.scale_label)
        self.statusBar().addPermanentWidget(self.camera_label)

    def _show_coordinates(self, point):
        self.coord_label.setText(f"Koordinat: {point.x():.6f}, {point.y():.6f}")

    def _show_scale(self, scale):
        self.scale_label.setText(f"Olcek: 1:{int(scale)}")

    def _edit_scale(self):
        """Durum cubugundaki 'Olcek' etiketine tiklaninca acilir; girilen
        deger o sehrin VIEW_SETTINGS'teki sabit olcegi olarak kalir."""
        current_scale = int(self.canvas.scale())
        value, ok = QInputDialog.getInt(
            self, "Olcegi Degistir", "Yeni sabit olcek (1:X):",
            current_scale, 10, 100000, 1,
        )
        if not ok:
            return
        VIEW_SETTINGS[self.current_city]["scale"] = value
        self.canvas.zoomScale(value)
        self.canvas.refresh()

    def _update_camera_label(self):
        if self.camera_edit_mode:
            return
        x, y = VIEW_SETTINGS[self.current_city]["center"]
        self.camera_label.setText(f"Kamera: {x:.6f}, {y:.6f}")

    def _toggle_camera_edit(self):
        """Durum cubugundaki 'Kamera' etiketine tiklaninca acilir/kapanir:
        acikken harita elle surukleneiblir (yakinlastirma yine kapali
        kalir); tekrar tiklaninca o an haritanin ortasindaki nokta o
        sehrin VIEW_SETTINGS'teki sabit kamera konumu olarak kaydedilir."""
        if not self.camera_edit_mode:
            if self.route_action.isChecked():
                self.route_action.setChecked(False)
            self.sign_add_action.setChecked(False)
            self.sign_move_action.setChecked(False)
            self.sign_delete_action.setChecked(False)
            self.camera_edit_mode = True
            self.canvas.setMapTool(self.pan_tool)
            self.camera_label.setText("Kamera: surukleyip birakin, sonra tekrar tiklayin")
        else:
            self.camera_edit_mode = False
            self.canvas.setMapTool(self.lock_tool)
            center = self.canvas.center()
            VIEW_SETTINGS[self.current_city]["center"] = (center.x(), center.y())
            self._update_camera_label()

    # --- Rota cizme ---

    def _toggle_route_drawing(self, checked):
        if checked:
            self.sign_add_action.setChecked(False)
            self.sign_move_action.setChecked(False)
            self.sign_delete_action.setChecked(False)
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

        default_path = os.path.join(self.harita_dir, self.current_city, "rota.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Rotayi Kaydet", default_path, "CSV (*.csv)")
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

    # --- Tabela (trafik levhasi) ---

    def _current_sign_type(self):
        return self.sign_type_combo.currentText()

    def _toggle_sign_add(self, checked):
        if checked:
            self.route_action.setChecked(False)
            self.sign_move_action.setChecked(False)
            self.sign_delete_action.setChecked(False)
            self.canvas.setMapTool(self.sign_add_tool)
        else:
            self.canvas.setMapTool(self.lock_tool)

    def _toggle_sign_move(self, checked):
        if checked:
            self.route_action.setChecked(False)
            self.sign_add_action.setChecked(False)
            self.sign_delete_action.setChecked(False)
            self.canvas.setMapTool(self.sign_move_tool)
        else:
            self.canvas.setMapTool(self.lock_tool)

    def _toggle_sign_delete(self, checked):
        if checked:
            self.route_action.setChecked(False)
            self.sign_add_action.setChecked(False)
            self.sign_move_action.setChecked(False)
            self.canvas.setMapTool(self.sign_delete_tool)
        else:
            self.canvas.setMapTool(self.lock_tool)

    def _on_sign_added(self, sign_type, point):
        self.canvas.refresh()
        self.statusBar().showMessage(f"Tabela eklendi: {sign_type} ({point.y():.6f}, {point.x():.6f})", 4000)

    def _on_sign_deleted(self):
        self.canvas.refresh()
        self.statusBar().showMessage("Tabela silindi.", 4000)

    # --- Arac suruculugu ---

    def _route_csv_for_city(self, city):
        """Aktif sehirde takip edilecek rota CSV'sini dondurur:
        Harita/<sehir>/rota.csv (QGIS'te "Rota Ciz" + "Rotayi Kaydet" ile
        olusturulur). Yoksa None doner."""
        path = os.path.join(self.harita_dir, city, "rota.csv")
        return path if os.path.exists(path) else None

    def _toggle_driving(self, checked):
        if not checked:
            # Durdurma her zaman calisabilmeli: buton devre disi
            # birakilmiyor, surus sirasinda da tiklanabiliyor.
            if self.car_controller is not None:
                self.car_controller.request_stop()
            return

        if self.car_controller is not None:
            QMessageBox.information(
                self, "Otonoma Baslat",
                "Onceki surus henuz tam olarak sonlanmadi, lutfen birkac saniye bekleyin.",
            )
            self.control_panel.set_driving_active(False)
            return

        if self.mqtt_link is None:
            QMessageBox.warning(
                self, "Otonoma Baslat",
                "Koprulenme kartina MQTT baglantisi yok (paho-mqtt kurulu degil), "
                "komut gonderilemez.",
            )
            self.control_panel.set_driving_active(False)
            return

        if not self.has_fix:
            QMessageBox.warning(
                self, "Otonoma Baslat",
                "Konum alinamiyor (GPS fix yok). Gecerli bir konum gelmeden "
                "otonom surus baslatilamaz.",
            )
            self.control_panel.set_driving_active(False)
            return

        route_csv = self._route_csv_for_city(self.current_city)
        if route_csv is None:
            QMessageBox.warning(
                self, "Otonoma Baslat",
                f"'{self.current_city}' icin rota bulunamadi "
                f"(beklenen dosya: Harita/{self.current_city}/rota.csv).\n"
                "Once 'Rota Ciz' ile haritaya bir rota cizip 'Rotayi Kaydet' ile kaydedin.",
            )
            self.control_panel.set_driving_active(False)
            return

        try:
            waypoints = read_waypoints(route_csv)
        except OSError as exc:
            QMessageBox.critical(self, "Otonoma Baslat", f"Rota okunamadi: {exc}")
            self.control_panel.set_driving_active(False)
            return
        if not waypoints:
            QMessageBox.warning(self, "Otonoma Baslat", "Rota dosyasi bos.")
            self.control_panel.set_driving_active(False)
            return

        confirm = QMessageBox.question(
            self, "Otonoma Baslat",
            f"Arac '{self.current_city}' rotasini takip ederek hareket edecek.\n"
            f"Rota dosyasi: {route_csv} ({len(waypoints)} nokta)\n\nDevam edilsin mi?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            self.control_panel.set_driving_active(False)
            return

        self.control_panel.set_driving_active(True)
        self.city_actions_set_enabled(False)
        self._draw_active_route(waypoints)

        self.car_controller = CarController(route_csv, self.mqtt_link)
        self.car_controller.status_changed.connect(self.control_panel.log)
        self.car_controller.command_sent.connect(self.control_panel.log)
        self.car_controller.finished_driving.connect(self._on_drive_finished)
        self.car_controller.start()

    def _draw_active_route(self, waypoints):
        self.route_rubber_band.reset(QgsWkbTypes.LineGeometry)
        for lat, lon, _ in waypoints:
            self.route_rubber_band.addPoint(QgsPointXY(lon, lat), True)

    def _on_drive_finished(self, reason):
        self.car_controller = None
        self.control_panel.set_driving_active(False)
        self.city_actions_set_enabled(True)
        self.route_rubber_band.reset(QgsWkbTypes.LineGeometry)

    def city_actions_set_enabled(self, enabled):
        for action in self.city_actions.values():
            action.setEnabled(enabled)

    # --- Canli konum (MavlinkService) ---

    def _start_mavlink_service(self, port):
        self.mavlink_service = MavlinkService(port=port)
        self.mavlink_service.position_changed.connect(self._on_live_position)
        self.mavlink_service.connection_changed.connect(self.control_panel.set_connection_state)
        self.mavlink_service.fix_lost.connect(self._on_fix_lost)
        self.mavlink_service.gps_status_changed.connect(
            lambda fix_type, name, sats: self.control_panel.set_gps_status(name, sats)
        )
        self.mavlink_service.imu_rate_changed.connect(self.control_panel.set_imu_rate)
        self.mavlink_service.start()

    def _apply_mav_port(self, port):
        if not port:
            return
        if self.mavlink_service is not None:
            self.mavlink_service.request_stop()
            self.mavlink_service.wait(3000)
        self.has_fix = False
        self.car_overlay.clear()
        self.control_panel.log(f"Port degistiriliyor: {port}")
        self._start_mavlink_service(port)

    def _on_live_position(self, lat, lon, heading):
        if not self.has_fix:
            # Ilk (veya fix kaybedildikten sonraki ilk) konum: log'a yazip
            # konumun gercekten islendigini goruntule.
            self.control_panel.log(f"Konum alindi: {lat:.7f}, {lon:.7f} hdg={heading:.1f}")
        self.has_fix = True
        self.control_panel.set_fix_ok()
        self.car_overlay.set_position(lat, lon, heading)
        if self.car_controller is not None:
            self.car_controller.feed_position(lat, lon, heading)

    def _on_fix_lost(self):
        self.has_fix = False
        self.car_overlay.clear()
        self.control_panel.set_fix_lost()

    # --- Konum kaydi (konum.py) ---
    # Her sehrin kendi Harita/<Sehir>/konum_kayitlari/ klasorune, zaman
    # damgali dosya adiyla (gps_YYYYMMDD_HHMMSS.csv) kaydeder. konum.py
    # ayri bir surec olarak calisir; ciktisi (nereye kaydettigi ve
    # olasi hatalari) Kontrol panelindeki log'a canli akitilir.

    def _toggle_konum_logging(self, checked):
        if checked:
            output_dir = os.path.join(self.harita_dir, self.current_city, "konum_kayitlari")
            os.makedirs(output_dir, exist_ok=True)
            csv_path = os.path.join(output_dir, time.strftime("gps_%Y%m%d_%H%M%S.csv"))
            port = self.mavlink_service.port if self.mavlink_service is not None else self.control_panel.port_combo.currentText().strip()
            baud = str(CarConfig().MAV_BAUD) if CarConfig is not None else "115200"

            self.konum_process = QProcess(self)
            self.konum_process.setProgram(sys.executable)
            self.konum_process.setArguments([KONUM_SCRIPT, csv_path, port, baud])
            self.konum_process.setWorkingDirectory(PROJECT_ROOT)
            self.konum_process.readyReadStandardOutput.connect(self._on_konum_output)
            self.konum_process.readyReadStandardError.connect(self._on_konum_output)
            self.konum_process.start()

            self.control_panel.set_konum_active(True)
            self.control_panel.log(f"Konum kaydi basladi: {csv_path}")
        else:
            if self.konum_process is not None and self.konum_process.state() != QProcess.NotRunning:
                self.konum_process.terminate()
                if not self.konum_process.waitForFinished(3000):
                    self.konum_process.kill()
            self.konum_process = None
            self.control_panel.set_konum_active(False)
            self.control_panel.log("Konum kaydi durduruldu.")

    def _on_konum_output(self):
        if self.konum_process is None:
            return
        out = bytes(self.konum_process.readAllStandardOutput()).decode(errors="replace")
        err = bytes(self.konum_process.readAllStandardError()).decode(errors="replace")
        for line in (out + err).splitlines():
            if line.strip():
                self.control_panel.log(f"[konum.py] {line.strip()}")

    def closeEvent(self, event):
        if self.car_controller is not None:
            self.car_controller.request_stop()
            self.car_controller.wait(3000)
        if self.mavlink_service is not None:
            self.mavlink_service.request_stop()
            self.mavlink_service.wait(3000)
        if self.mqtt_link is not None:
            self.mqtt_link.stop()
        if self.konum_process is not None and self.konum_process.state() != QProcess.NotRunning:
            self.konum_process.terminate()
            self.konum_process.waitForFinished(3000)
        self.control_panel.close_log()
        super().closeEvent(event)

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

        self.setWindowTitle(f"{APP_NAME} - {os.path.basename(path)}")

        # Sehir degisiminde aktif araci sifirla (onceki sehirde secili
        # kalmis rota/kamera/tabela araci yeni projede yanlislikla aktif
        # kalmasin).
        self.route_action.setChecked(False)
        self.sign_add_action.setChecked(False)
        self.sign_move_action.setChecked(False)
        self.sign_delete_action.setChecked(False)
        self.camera_edit_mode = False
        self.canvas.setMapTool(self.lock_tool)

        # Tabela katmani: bu sehir icin yoksa olusturulur, varsa oldugu
        # gibi yuklenir; projeye katman panelinde gorunmesi icin eklenir.
        self.signs_layer = ensure_signs_layer(self.harita_dir, self.current_city)
        self.project.addMapLayer(self.signs_layer)
        self.sign_add_tool = SignAddTool(
            self.canvas, self.signs_layer, self._current_sign_type, on_added=self._on_sign_added
        )
        self.sign_move_tool = SignMoveTool(self.canvas, self.signs_layer)
        self.sign_delete_tool = SignDeleteTool(self.canvas, self.signs_layer, on_deleted=self._on_sign_deleted)

        self.layer_tree_model.setRootGroup(self.project.layerTreeRoot())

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
