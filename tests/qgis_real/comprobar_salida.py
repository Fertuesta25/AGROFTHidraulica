"""Salir de QGIS después de dibujar: el enlace del Ctrl+Z con las capas ya borradas.

Al cerrar QGIS se borran las capas del proyecto ANTES de descargar los
complementos. El enlace que une el Ctrl+Z de nodos y tramos desconectaba
entonces señales de capas muertas y QGIS se cerraba con un access violation.
Aquí las capas salen de un proyecto leído de disco, como en la vida real: son
de QGIS y no de Python, así que sip no se entera de que mueren.

Lo lanza `tests/test_qgis_real.py`. Termina con 0 si todo cuadra; con el
fallo, el proceso muere con un segfault.
"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))

from qgis.core import (  # noqa: E402
    QgsApplication, QgsCoordinateTransformContext, QgsFeature, QgsGeometry,
    QgsPointXY, QgsProject, QgsVectorFileWriter, QgsVectorLayer,
)

app = QgsApplication([], False)
app.initQgis()

from agroft_hidraulica.gis import deshacer as dh  # noqa: E402

fallos = []
carpeta = tempfile.mkdtemp()
proyecto = QgsProject.instance()
for nombre in ("red_nodos", "red_tramos"):
    memoria = QgsVectorLayer("Point?crs=EPSG:32718&field=id:string", nombre, "memory")
    ruta = os.path.join(carpeta, nombre + ".gpkg")
    opciones = QgsVectorFileWriter.SaveVectorOptions()
    opciones.driverName = "GPKG"
    QgsVectorFileWriter.writeAsVectorFormatV3(
        memoria, ruta, QgsCoordinateTransformContext(), opciones)
    proyecto.addMapLayer(QgsVectorLayer(ruta, nombre, "ogr"))
archivo = os.path.join(carpeta, "salida.qgz")
proyecto.write(archivo)
proyecto.clear()
proyecto.read(archivo)

enlace = dh.EnlaceDeshacer()
capas = list(proyecto.mapLayers().values())
for capa in capas:
    capa.startEditing()
with dh.paso("Dibujar", enlace):
    for capa in capas:
        f = QgsFeature(capa.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(1, 1)))
        f["id"] = "A"
        dh.escritura(capa).addFeatures([f])
if len(enlace._grupos) != 1:
    fallos.append(f"el paso no se enlazó: {len(enlace._grupos)} grupos")
del capas
proyecto.clear()                       # QGIS borra las capas, como al salir
if enlace._grupos or enlace._senales or enlace._conectadas:
    fallos.append("el enlace sigue guardando capas borradas")
enlace.olvidar()                       # lo que hace unload(): aquí reventaba

print("\n".join(fallos) if fallos else "todo cuadra")
sys.exit(1 if fallos else 0)
