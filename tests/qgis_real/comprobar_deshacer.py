"""Escribir miles de valores dentro de un paso y deshacerlo, con QGIS de verdad.

En el búfer de edición, QGIS deshace un paso con N valores en un tiempo que
crece con N²: 30 000 valores tardaban más de un minuto. Las escrituras grandes
van por el proveedor con un comando propio en la pila de la capa. Aquí se
comprueba que escribir, deshacer, rehacer, descartar y guardar dejan los
valores que tocan, y que deshacer es rápido.

Lo lanza `tests/test_qgis_real.py`. Termina con 0 si todo cuadra.
"""

import os
import sys
import tempfile
import time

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

N = 15000
fallos = []
memoria = QgsVectorLayer("LineString?crs=EPSG:32718&field=id:string&field=material:string"
                         "&field=di_mm:double", "red_tramos", "memory")
fs = []
for i in range(N):
    f = QgsFeature(memoria.fields())
    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(i, 0), QgsPointXY(i, 1)]))
    f["id"], f["material"], f["di_mm"] = f"T{i}", "PE riego", 13.8
    fs.append(f)
memoria.dataProvider().addFeatures(fs)
ruta = os.path.join(tempfile.mkdtemp(), "red.gpkg")
op = QgsVectorFileWriter.SaveVectorOptions()
op.driverName = "GPKG"
QgsVectorFileWriter.writeAsVectorFormatV3(memoria, ruta, QgsCoordinateTransformContext(), op)
capa = QgsVectorLayer(ruta, "red_tramos", "ogr")
QgsProject.instance().addMapLayer(capa)
i_mat, i_di = capa.fields().indexOf("material"), capa.fields().indexOf("di_mm")
fids = [f.id() for f in capa.getFeatures()]


def valores():
    return {f.id(): (f["material"], f["di_mm"]) for f in capa.getFeatures()}


# una edición pendiente en el búfer, en el mismo campo: esa va por el búfer
capa.startEditing()
capa.changeAttributeValue(fids[0], i_mat, "a mano")
enlace = dh.EnlaceDeshacer()
t = time.time()
with dh.paso("Cambiar laterales", enlace):
    dh.escritura(capa).changeAttributeValues(
        {fid: {i_mat: "Rivulis", i_di: 15.3} for fid in fids})
escribir = time.time() - t
v = valores()
if any(m != "Rivulis" or abs(d - 15.3) > 1e-9 for m, d in v.values()):
    fallos.append("la escritura no dejó los valores nuevos")
t = time.time()
capa.undoStack().undo()
deshacer = time.time() - t
v = valores()
if v[fids[0]][0] != "a mano" or any(v[f] != ("PE riego", 13.8) for f in fids[1:]):
    fallos.append(f"deshacer no devolvió los valores: {v[fids[0]]}, {v[fids[1]]}")
if deshacer > 5.0:
    fallos.append(f"deshacer tardó {deshacer:.1f} s")
capa.undoStack().redo()
if valores()[fids[5]] != ("Rivulis", 15.3):
    fallos.append("rehacer no volvió a poner los valores")
# descartar las ediciones devuelve todo, también lo escrito en el proveedor
capa.rollBack()
v = valores()
if v[fids[0]] != ("PE riego", 13.8) or v[fids[5]] != ("PE riego", 13.8):
    fallos.append(f"descartar no devolvió los valores: {v[fids[0]]}, {v[fids[5]]}")
# y guardar los deja en el GeoPackage
capa.startEditing()
with dh.paso("Otra vez", enlace):
    dh.escritura(capa).changeAttributeValues({fid: {i_di: 17.6} for fid in fids})
if not capa.commitChanges():
    fallos.append(f"no se pudo guardar: {capa.commitErrors()}")
otra = QgsVectorLayer(ruta, "otra", "ogr")
if any(abs(f["di_mm"] - 17.6) > 1e-9 for f in otra.getFeatures()):
    fallos.append("lo guardado no está en el GeoPackage")
enlace.olvidar()

print(f"escribir {escribir:.2f} s, deshacer {deshacer:.2f} s ({N} tramos, 2 campos)")
print("\n".join(fallos) if fallos else "todo cuadra")
sys.exit(1 if fallos else 0)
