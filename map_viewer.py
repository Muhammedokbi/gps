"""
Harita/<Sehir>/map.qgz dosyalarini kendi PyQt arayuzunde gosteren
uygulamanin giris noktasi.

QGIS masaustu programi hic acilmaz; sadece QGIS'in motoru (PyQGIS/Qt
kutuphaneleri) arka planda kullanilir. Harita, bu betigin olusturdugu
kendi penceresinde (QgsMapCanvas) gosterilir.

Kod klasorlere bolunmustur:
  - app/     : QGIS ana penceresi ve harita araclari (main_window.py,
               map_tools.py, point_shift.py, route_export.py)
  - car/     : aracin GPS/rota takibiyle suruculugu (MAVLink, direksiyon)
  - ui/      : harita uzerindeki canli arac katmani ve Kontrol paneli
  - scripts/ : bagimsiz calistirilabilir yardimci betikler (konum.py, main.py)
  - assets/  : gorseller (araba.png)

Sehir projeleri Harita/<Sehir>/map.qgz altinda beklenir (ör. Harita/Gebze,
Harita/Zonguldak).

Bu betik normal Python ile degil, QGIS'in kendi Python ortamiyla
calistirilmalidir (bkz. run_map_viewer.bat).
"""

import os
import sys

from qgis.core import QgsApplication

from app.main_window import MapViewer

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HARITA_DIR = os.path.join(SCRIPT_DIR, "Harita")


def main():
    city = sys.argv[1] if len(sys.argv) > 1 else None

    qgis_prefix = os.environ.get("QGIS_PREFIX_PATH")
    if qgis_prefix:
        QgsApplication.setPrefixPath(qgis_prefix, True)

    # QgsApplication IS the QApplication (GUI event loop) - do not create
    # a second QApplication instance alongside it.
    qgs_app = QgsApplication([], True)
    qgs_app.initQgis()

    window = MapViewer(HARITA_DIR, city)
    window.show()

    exit_code = qgs_app.exec_()
    qgs_app.exitQgis()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
