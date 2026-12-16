"""Sectores contra QGIS de verdad: copiar de otra capa, ordenar, solapes y bordes.

Lo lanza `tests/test_qgis_real.py`. Termina con 0 si todo cuadra.
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))

from qgis.core import (  # noqa: E402
    QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer,
)

app = QgsApplication([], False)
app.initQgis()

from agroft_hidraulica.gis import enganche as eng  # noqa: E402
from agroft_hidraulica.gis import sectores as sec  # noqa: E402

fallos = []


def caja(x, y, w=100, h=80):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(x, y), QgsPointXY(x + w, y),
                                       QgsPointXY(x + w, y + h), QgsPointXY(x, y + h),
                                       QgsPointXY(x, y)]])


x0, y0 = 500000.0, 8500000.0
# origen en EPSG:32718 con 2 filas × 3 lotes, numerados al revés, uno multiparte
origen = QgsVectorLayer("MultiPolygon?crs=EPSG:32718&field=lote:integer&field=nom:string",
                        "lotes", "memory")
feats = []
numero = 6
for fila in range(2):
    for col in range(3):
        f = QgsFeature(origen.fields())
        g = caja(x0 + col * 110, y0 - fila * 90)
        if (fila, col) == (1, 2):
            g = QgsGeometry.unaryUnion([g, caja(x0 + 400, y0 - 90, 30, 30)])
        f.setGeometry(g)
        f["lote"] = numero
        f["nom"] = f"Lote {numero}"
        numero -= 1
        feats.append(f)
origen.dataProvider().addFeatures(feats)

destino = QgsVectorLayer(
    "Polygon?crs=EPSG:32718&field=id:string&field=nombre:string&field=cultivo:string"
    "&field=turno:string&field=area_ha:double&field=retiro_m:double&field=notas:string",
    "riego_sectores", "memory")
QgsProject.instance().addMapLayers([origen, destino])
destino.startEditing()

n, msgs = sec.copiar_de(origen, destino, modo="norte_sur", separar_partes=True)
if n != 7:
    fallos.append(f"copiar: {n} sectores en vez de 7 ({msgs})")
if destino.fields().indexOf("orden") < 0:
    fallos.append("no se añadió el campo orden")
por_orden = sorted(destino.getFeatures(), key=lambda f: f["orden"])
ids = [f["id"] for f in por_orden]
if ids[:3] != ["S1", "S2", "S3"]:
    fallos.append(f"ids {ids}")
# el primero (norte-oeste) es el lote 6
primero = por_orden[0].geometry().boundingBox()
if abs(primero.xMinimum() - x0) > 1 or abs(primero.yMinimum() - y0) > 1:
    fallos.append("el primero no es el del noroeste")

# por campo, descendente
sec.ordenar_capa(destino, "campo", campo="cultivo")   # vacío: no revienta
fids, msgs = sec.ordenar_capa(destino, "norte_sur", renombrar=True, cambiar_id=True,
                              prefijo="T", inicio=1)
nombres = [f["nombre"] for f in sorted(destino.getFeatures(), key=lambda f: f["orden"])]
if nombres[0] != "T1" or len(set(nombres)) != 7:
    fallos.append(f"renombrar: {nombres}")

# copiar con nombre y orden desde campos: el orden lo dice «lote»
destino2 = QgsVectorLayer(destino.source(), "d2", "memory")
d2 = QgsVectorLayer("Polygon?crs=EPSG:32718&field=id:string&field=nombre:string"
                    "&field=area_ha:double&field=orden:integer", "s2", "memory")
d2.startEditing()
n, msgs = sec.copiar_de(origen, d2, campo_nombre="nom", modo="campo", campo_orden="lote",
                        separar_partes=False)
orden_nombres = [f["nombre"] for f in sorted(d2.getFeatures(), key=lambda f: f["orden"])]
if orden_nombres != [f"Lote {i}" for i in range(1, 7)]:
    fallos.append(f"orden por campo: {orden_nombres}")

# solapes
nuevo = caja(x0 + 50, y0, 100, 80)       # pisa medio lote 6 y medio lote 5? (hueco de 10 m)
resto, aviso = sec.quitar_solapes(d2, nuevo)
if resto is None or resto.area() >= nuevo.area() or "pisaban" not in aviso:
    fallos.append(f"solapes: {aviso}")
dentro = caja(x0 + 10, y0 + 10, 20, 20)
resto, aviso = sec.quitar_solapes(d2, dentro)
if resto is not None:
    fallos.append("un sector dentro de otro debería quedarse en nada")

# seguir el borde: dos clics en el lado este del lote 6 copian su esquina
local = eng.EngancheLocal()
local.refrescar([d2])
a = local.enganchar(x0 + 100, y0 + 40, 1.0)       # en el borde este
b = local.enganchar(x0 + 60, y0 + 80, 1.0)        # en el borde norte
camino = local.camino(a, b)
if [(round(x), round(y)) for x, y in camino] != [(round(x0 + 100), round(y0 + 80))]:
    fallos.append(f"camino por el borde: {camino}")

# capa de referencia en otro SRC, filtrada por extensión
ref = QgsVectorLayer("Polygon?crs=EPSG:4326", "ref", "memory")
from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform  # noqa: E402

ct = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:32718"),
                            QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
g = caja(x0 + 1000, y0, 50, 50)
g.transform(ct)
f = QgsFeature()
f.setGeometry(g)
ref.dataProvider().addFeatures([f])
local.refrescar([], [ref], caja(x0 + 900, y0 - 100, 300, 300).boundingBox(),
                QgsCoordinateReferenceSystem("EPSG:32718"))
c = local.enganchar(x0 + 1000.2, y0 + 25, 1.0)
if c is None or abs(c.x - (x0 + 1000)) > 0.05:
    fallos.append(f"referencia en otro SRC: {c}")
local.refrescar([], [ref], caja(x0 - 5000, y0 - 5000, 100, 100).boundingBox(),
                QgsCoordinateReferenceSystem("EPSG:32718"))
if not local.vacio:
    fallos.append("la extensión no filtró la capa de referencia")

# plantas (puntos) leídas solo alrededor de la vista
plantas = QgsVectorLayer("Point?crs=EPSG:32718", "riego_plantas", "memory")
pts = []
for i in range(300):
    for j in range(100):
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x0 + i * 9.0, y0 + j * 7.8)))
        pts.append(f)
plantas.dataProvider().addFeatures(pts)
local.refrescar([], [plantas], caja(x0 + 100, y0 + 100, 60, 60).boundingBox(),
                QgsCoordinateReferenceSystem("EPSG:32718"))
c = local.enganchar(x0 + 9 * 13 + 0.3, y0 + 7.8 * 15 - 0.2, 1.0)
if c is None or abs(c.x - (x0 + 117)) > 1e-6 or abs(c.y - (y0 + 117)) > 1e-6:
    fallos.append(f"planta: {c}")
if not (0 < len(local.puntos) < 200):
    fallos.append(f"se leyeron {len(local.puntos)} plantas para una vista de 60 m")

# portalateral colgado del centro de una tubería: enganche, partir y generar
from agroft_hidraulica.core import geometria as geo  # noqa: E402
from agroft_hidraulica.core.catalogo import (  # noqa: E402
    catalogo_emisores_por_defecto, catalogo_por_defecto)
from agroft_hidraulica.core.red import ParametrosProyecto  # noqa: E402
from agroft_hidraulica.gis import capas as capas_mod  # noqa: E402
from agroft_hidraulica.gis import topologia as topo  # noqa: E402
from agroft_hidraulica.gui.generadores import (  # noqa: E402
    ConfigLateral, ConfigPortalateral, generar_portalateral)

if eng._tipos(True) is None:
    fallos.append("MiddleOfSegment no reconocido en esta versión de QGIS")
nodos = capas_mod.crear_capa_memoria(capas_mod.CAPA_NODOS, "Point", 32718)
tramos = capas_mod.crear_capa_memoria(capas_mod.CAPA_TRAMOS, "LineString", 32718)
QgsProject.instance().addMapLayers([nodos, tramos])
for nid, y in (("A", -20.0), ("B", 120.0)):
    f = QgsFeature(nodos.fields())
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x0, y0 + y)))
    f["id"], f["tipo"], f["cota"] = nid, "union", 100.0
    nodos.dataProvider().addFeatures([f])
f = QgsFeature(tramos.fields())
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x0, y0 - 20), QgsPointXY(x0, y0 + 120)]))
f["id"], f["tipo"], f["nodo_ini"], f["nodo_fin"] = "T1", "tuberia", "A", "B"
f["di_mm"], f["c_hw"] = 50.0, 150.0
tramos.dataProvider().addFeatures([f])
local = eng.EngancheLocal()
local.refrescar([nodos, tramos])
c = local.enganchar(x0 + 0.4, y0 + 49.0, 2.0)
if c is None or c.clase != "centro" or abs(c.y - (y0 + 50)) > 1e-6:
    fallos.append(f"centro del segmento: {c}")
else:
    nodos.startEditing()
    tramos.startEditing()
    r = topo.nodo_para_conectar(nodos, tramos, (c.x, c.y), 0.5)
    if not r.ok:
        fallos.append(f"no se partió la tubería: {r.mensajes}")
    else:
        sector = geo.Poligono(exterior=[(x0, y0), (x0 + 100, y0), (x0 + 100, y0 + 100),
                                        (x0, y0 + 100)], nombre="S1")
        cfg = ConfigPortalateral(
            separacion_laterales=10.0, lados="auto", largo_lateral=200.0,
            config_lateral=ConfigLateral(
                emisor=catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h"),
                separacion=2.0, primero_a_mitad=True),
            material="PVC", telescopico=False, sector=sector)
        generar_portalateral(nodos, tramos, [(c.x, c.y), (x0 + 100, c.y)], cfg,
                             catalogo_por_defecto(), ParametrosProyecto(),
                             nodo_cabecera=r.ids[0])
        nid = r.ids[0]
        salen = [t for t in tramos.getFeatures() if t["nodo_ini"] == nid]
        llegan = [t for t in tramos.getFeatures() if t["nodo_fin"] == nid]
        tipos = sorted(str(t["tipo"]) for t in salen)
        if len(llegan) != 1 or tipos != ["portalateral", "tuberia"]:
            fallos.append(f"conexión en {nid}: llegan {len(llegan)}, salen {tipos}")
        hidrantes = [n["id"] for n in nodos.getFeatures() if n["tipo"] == "hidrante"]
        if hidrantes != [nid]:
            fallos.append(f"hidrantes: {hidrantes}")

# a qué sector pertenece cada elemento de la red, por su posición
import time as _time  # noqa: E402

from qgis.core import QgsCoordinateReferenceSystem as _Crs  # noqa: E402

geo4326 = QgsVectorLayer("Polygon?crs=EPSG:4326&field=id:string&field=nombre:string",
                         "sectores_4326", "memory")
ct = sec.transformacion(_Crs("EPSG:32718"), _Crs("EPSG:4326"))
feats = []
for k, (ox, nombre) in enumerate(((0, "Norte A"), (200, "Norte B"))):
    g = caja(x0 + 5000 + ox, y0 + 5000, 150, 150)
    g.transform(ct)
    f = QgsFeature(geo4326.fields())
    f.setGeometry(g)
    f["id"], f["nombre"] = f"S{k}", nombre
    feats.append(f)
geo4326.dataProvider().addFeatures(feats)
loc = sec.LocalizadorSectores(geo4326, _Crs("EPSG:32718"))
puntos = {f"E{i}": (x0 + 5000 + (i % 350), y0 + 5000 + (i // 350) % 150) for i in range(20000)}
t0 = _time.time()
asignados = {k: loc.sector(x, y) for k, (x, y) in puntos.items()}
duracion = _time.time() - t0
if asignados["E10"] != "Norte A" or asignados["E260"] != "Norte B" or asignados["E170"] != "":
    fallos.append(f"ubicar en sectores: {asignados['E10']!r} {asignados['E260']!r} "
                  f"{asignados['E170']!r}")
if duracion > 5.0:
    fallos.append(f"ubicar 20 000 puntos tardó {duracion:.1f} s")
print(f"ubicar 20 000 puntos en sectores: {duracion:.2f} s")

print("\n".join(fallos) if fallos else "todo cuadra")
sys.exit(1 if fallos else 0)
