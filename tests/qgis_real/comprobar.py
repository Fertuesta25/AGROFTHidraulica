"""Comprobaciones contra un QGIS de verdad, fuera de los dobles.

Lo lanza `tests/test_qgis_real.py` con un Python que tenga `qgis` instalado.
Arma una red, sus capas en memoria, el plano con perfil y lo exporta a PNG; y
contrasta el MDE por teselas con `identify` sobre un GeoTIFF comprimido.
Termina con código 0 si todo cuadra.
"""

import os
import random
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))

from qgis.core import (  # noqa: E402
    QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry,
    QgsLayoutExporter, QgsLayoutItemMap, QgsPointXY, QgsProject, QgsRasterLayer,
    QgsVectorLayer,
)

app = QgsApplication([], False)
app.initQgis()

from agroft_hidraulica.core import perfil as perfil_mod, solver  # noqa: E402
from agroft_hidraulica.core.catalogo import (  # noqa: E402
    catalogo_emisores_por_defecto, catalogo_por_defecto)
from agroft_hidraulica.core.red import (  # noqa: E402
    ModoEmisor, Nodo, Red, TipoNodo, TipoTramo, Tramo)
from agroft_hidraulica.gis import plano as plano_gis  # noqa: E402
from agroft_hidraulica.gis.dem import FORMATO_VALOR, MuestreadorDEM  # noqa: E402
from agroft_hidraulica.gui import perfil as gui_perfil  # noqa: E402

fallos = []
tmp = tempfile.mkdtemp(prefix="agroft_real_")

# --- red y capas ------------------------------------------------------------
cat = catalogo_por_defecto()
gotero = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
pvc = lambda n: next(t for t in cat.filtrar("PVC", 10.0) if t.nominal == n)  # noqa: E731
manguera = min(cat.por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.8))
red = Red()
red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
x0, y0 = 500000.0, 8500000.0
red.add_nodo(Nodo("F", TipoNodo.RESERVORIO, x0, y0, 100, carga_fija=125))
red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, x0, y0 + 300, 104))
red.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "H", 300, tuberia=pvc('3"')))
anterior = "H"
for i in range(5):
    pn = f"P{i}"
    red.add_nodo(Nodo(pn, TipoNodo.UNION, x0 + (i + 1) * 4, y0 + 300, 104))
    red.add_tramo(Tramo("T" + pn, TipoTramo.PORTALATERAL, anterior, pn, 4, tuberia=pvc('1 1/2"')))
    anterior = previo = pn
    for j in range(40):
        e = f"E{i}_{j}"
        red.add_nodo(Nodo(e, TipoNodo.EMISOR, x0 + (i + 1) * 4, y0 + 300 + j + 0.5,
                          104 + 0.02 * j, emisor=gotero))
        red.add_tramo(Tramo("T" + e, TipoTramo.LATERAL, previo, e, 1.0, tuberia=manguera))
        previo = e
solver.resolver(red)

proyecto = QgsProject.instance()
proyecto.setCrs(QgsCoordinateReferenceSystem("EPSG:32718"))
tramos = QgsVectorLayer("LineString?crs=EPSG:32718&field=id:string", "tramos", "memory")
nodos = QgsVectorLayer("Point?crs=EPSG:32718&field=id:string", "nodos", "memory")
for capa, elementos in ((tramos, red.tramos.values()), (nodos, red.nodos.values())):
    nuevos = []
    for el in elementos:
        f = QgsFeature(capa.fields())
        if capa is tramos:
            a, b = red.nodos[el.nodo_ini], red.nodos[el.nodo_fin]
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(a.x, a.y), QgsPointXY(b.x, b.y)]))
        else:
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(el.x, el.y)))
        f["id"] = el.id
        nuevos.append(f)
    capa.dataProvider().addFeatures(nuevos)
    capa.updateExtents()
proyecto.addMapLayers([tramos, nodos])

# --- plano ------------------------------------------------------------------
perfil = perfil_mod.perfil_hasta(red, "TE4_39")
imagen = os.path.join(tmp, "perfil.png")
if not gui_perfil.imagen(perfil, imagen, 1100, 300):
    fallos.append("no se guardó la imagen del perfil")
layout = plano_gis.crear("AGROFT prueba", [tramos, nodos], [tramos, nodos], "Fundo <prueba>",
                         "F. Tuesta", red=red, papel="A3", imagen_perfil=imagen)
if proyecto.layoutManager().layoutByName("AGROFT prueba") is not layout:
    fallos.append("la composición no quedó en el proyecto")
mapa = [i for i in layout.items() if isinstance(i, QgsLayoutItemMap)][0]
if abs(mapa.scale() - 2000) > 1:
    fallos.append(f"escala {mapa.scale()} en vez de 1:2000")
ajustes = QgsLayoutExporter.ImageExportSettings()
ajustes.dpi = 50
salida = os.path.join(tmp, "plano.png")
if QgsLayoutExporter(layout).exportToImage(salida, ajustes) != QgsLayoutExporter.Success:
    fallos.append("no se pudo exportar el plano")
# rehacerlo reemplaza, no duplica
plano_gis.crear("AGROFT prueba", [tramos, nodos], [tramos, nodos], "Fundo", "F", red=red)
if len([l for l in proyecto.layoutManager().layouts() if l.name() == "AGROFT prueba"]) != 1:
    fallos.append("rehacer el plano lo duplicó")

# --- MDE por teselas contra identify ---------------------------------------
try:
    from osgeo import gdal, osr

    ruta = os.path.join(tmp, "mde.tif")
    nx, ny = 1300, 900
    ds = gdal.GetDriverByName("GTiff").Create(ruta, nx, ny, 1, gdal.GDT_Float32,
                                               options=["COMPRESS=DEFLATE", "TILED=YES"])
    ds.SetGeoTransform((x0, 2.5, 0, y0, 0, -2.5))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(32718)
    ds.SetProjection(sr.ExportToWkt())
    banda = ds.GetRasterBand(1)
    random.seed(3)
    filas = [[100.0 + random.random() * 50 for _ in range(nx)] for _ in range(ny)]
    for f in range(10, 20):
        for c in range(10, 20):
            filas[f][c] = -9999.0
    import struct

    for f, fila in enumerate(filas):
        banda.WriteRaster(0, f, nx, 1, struct.pack(f"{nx}f", *fila), buf_type=gdal.GDT_Float32)
    banda.SetNoDataValue(-9999.0)
    ds = None
    mde = QgsRasterLayer(ruta, "mde")
    m = MuestreadorDEM(mde)
    puntos = [QgsPointXY(x0 + random.uniform(-50, nx * 2.5 + 50),
                         y0 - random.uniform(-50, ny * 2.5 + 50)) for _ in range(3000)]
    puntos.append(QgsPointXY(x0 + 12 * 2.5 + 1, y0 - 12 * 2.5 - 1))   # sin dato

    def identificar(p):
        r = mde.dataProvider().identify(p, FORMATO_VALOR)
        v = r.results().get(1) if r.isValid() else None
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return None if v != v else v

    distintos = [p for p in puntos
                 if (lambda a, b: (a is None) != (b is None) or (a is not None and abs(a - b) > 1e-4))(
                     m.cota(p), identificar(p))]
    if distintos:
        fallos.append(f"{len(distintos)} puntos del MDE no dan lo mismo que identify")
    if not m._por_bloques:
        fallos.append("el MDE no se leyó por bloques")
except ImportError:
    print("sin GDAL de Python: no se comprueba el MDE")

print("\n".join(fallos) if fallos else "todo cuadra")
sys.exit(1 if fallos else 0)
