@echo off
rem map_viewer.py'yi QGIS'in kendi Python ortamiyla calistirir.
rem QGIS masaustu programi acilmaz; sadece PyQGIS motoru arka planda kullanilir.

set QGIS_BIN=C:\Program Files\QGIS 3.44.13\bin

call "%QGIS_BIN%\python-qgis-ltr.bat" "%~dp0map_viewer.py" %*
