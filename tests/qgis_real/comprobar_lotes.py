"""Predios o lotes contra QGIS de verdad: crear, sectorizar, subunidades y turnos.

Lo lanza `tests/test_qgis_real.py`. Termina con 0 si todo cuadra.
"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))

from qgis.core import (  # noqa: E402
    QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer,
)

app = QgsApplication([], False)
app.initQgis()

from agroft_hidraulica.core import sectorizar as sec_nucleo  # noqa: E402
from agroft_hidraulica.core import turnos as turnos_mod  # noqa: E402
from agroft_hidraulica.gis import capas as capas_mod  # noqa: E402
from agroft_hidraulica.gis import lotes as lotes_mod  # noqa: E402
from agroft_hidraulica.gis import sectores as sec  # noqa: E402
from agroft_hidraulica.gis import sectorizar as gis_sec  # noqa: E402

fallos = []
x0, y0 = 500000.0, 8500000.0


def anillo(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


carpeta = tempfile.mkdtemp(prefix="agroft_lotes_")
ruta = os.path.join(carpeta, "lotes.gpkg")
nodos, tramos, msgs = capas_mod.crear_geopackage(ruta, 32718)
lotes = QgsVectorLayer(f"{ruta}|layername={capas_mod.CAPA_LOTES}", capas_mod.CAPA_LOTES, "ogr")
sectores, _m = capas_mod.asegurar_capa_sectores(ruta, 32718)
if not (lotes.isValid() and sectores is not None):
    print("el GeoPackage nuevo no trae predios y sectores", msgs)
    sys.exit(1)
if QgsVectorLayer(f"{ruta}|layername=riego_predio", "x", "ogr").isValid():
    fallos.append("sigue creándose una capa de predio aparte")
if sectores.fields().indexOf("lote") < 0:
    fallos.append("la capa de sectores nueva no tiene el campo lote")
QgsProject.instance().addMapLayers([lotes, sectores])
if lotes_mod.buscar_lotes() is not lotes:
    fallos.append("no se encuentra la capa de predios por su nombre")
if capas_mod.buscar_capa_sectores() is not sectores:
    fallos.append("la capa de predios se confundió con la de sectores")

for capa in (lotes, sectores):
    capa.startEditing()

lb, m = lotes_mod.crear(lotes, anillo(x0 + 200, y0, 200, 200), nombre="Lote B")
la, m = lotes_mod.crear(lotes, anillo(x0, y0, 200, 200), nombre="Lote A", cultivo="palma")
if (la, lb) != ("L2", "L1"):
    fallos.append(f"ids de los predios {la} {lb}")

lote_a = lotes_mod.elemento_en(lotes, QgsPointXY(x0 + 50, y0 + 50))
if lotes_mod.nombre_de(lote_a) != "Lote A":
    fallos.append("no se encontró el lote bajo el clic")


def partir(lote, numero, reemplazar=()):
    op = sec_nucleo.Opciones(numero=numero)
    geometria = lotes_mod.geometria_en(lote, lotes.crs(), sectores.crs())
    return gis_sec.sectorizar(
        sectores, lote, [(x0 + 10, y0 + 10), (x0 + 190, y0 + 10)], op,
        geometria=geometria, lote=lotes_mod.nombre_de(lote), reemplazar=reemplazar,
        borrar_original=True)


res = partir(lote_a, 4)
if not res.ok:
    fallos.append(f"sectorizar el lote: {res.mensajes}")
if lotes.featureCount() != 2:
    fallos.append("sectorizar borró el lote")
del_a = lotes_mod.sectores_del_lote(sectores, "Lote A")
if len(del_a) != len(res.ids) or not res.ids:
    fallos.append(f"sectores del lote: {len(del_a)} de {len(res.ids)}")
if res.ids and not res.ids[0].startswith("Lote A-S"):
    fallos.append(f"prefijo de los sectores: {res.ids}")
if abs(sum(res.areas_ha) - 4.0) > 0.01:
    fallos.append(f"área repartida {sum(res.areas_ha)} en vez de 4 ha")

# volver a sectorizar el mismo lote reemplaza los suyos y no toca los demás
lote_b = lotes_mod.elemento_en(lotes, QgsPointXY(x0 + 250, y0 + 50))
res_b = partir(lote_b, 2)
res2 = partir(lote_a, 2, reemplazar=del_a)
if len(lotes_mod.sectores_del_lote(sectores, "Lote A")) != len(res2.ids):
    fallos.append("al volver a sectorizar quedaron sectores viejos del lote")
if len(lotes_mod.sectores_del_lote(sectores, "Lote B")) != len(res_b.ids):
    fallos.append("volver a sectorizar el lote A tocó los del B")

# un sector sin campo lote se ubica por su posición
f = QgsFeature(sectores.fields())
f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in
                                          anillo(x0 + 300, y0 + 150, 20, 20)]]))
f["id"] = "SUELTO"
f["nombre"] = "SUELTO"
sectores.addFeature(f)
lote_de = lotes_mod.lotes_de_sectores(sectores, lotes)
suelto = next(x.id() for x in sectores.getFeatures() if x["id"] == "SUELTO")
if lote_de.get(suelto) != "Lote B":
    fallos.append(f"el sector suelto no se ubicó en su lote: {lote_de.get(suelto)!r}")

# turnos por lote con lo que hay en la capa
riego = [turnos_mod.SectorRiego(str(x["id"]), caudal_ls=5.0, tiempo_h=4.0, lote=lote_de[x.id()])
         for x in sectores.getFeatures()]
plan = turnos_mod.planificar(riego, caudal_max=10.0, jornada=20.0, por_lote=True)
if not plan.por_lote or {t.lote for t in plan.turnos} != {"Lote A", "Lote B"}:
    fallos.append(f"turnos por lote: {[(t.lote, t.sectores) for t in plan.turnos]}")
for t in plan.turnos:
    if len({lote_de[x.id()] for x in sectores.getFeatures() if str(x["id"]) in t.sectores}) != 1:
        fallos.append(f"el turno {t.nombre} mezcla lotes")

# copiar lotes de otra capa, con su nombre
origen = QgsVectorLayer("Polygon?crs=EPSG:32718&field=NOMBRE:string&field=CULTIVO:string",
                        "catastro", "memory")
nuevo = QgsFeature(origen.fields())
nuevo.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in
                                              anillo(x0 + 50, y0 + 300, 100, 100)]]))
nuevo["NOMBRE"], nuevo["CULTIVO"] = "Lote C", "cacao"
origen.dataProvider().addFeatures([nuevo])
n, msgs = sec.copiar_de(origen, lotes, campo_nombre="NOMBRE", campo_cultivo="CULTIVO",
                        prefijo="L", que="predios o lotes")
c = [x for x in lotes.getFeatures() if x["nombre"] == "Lote C"]
if n != 1 or not c or c[0]["cultivo"] != "cacao":
    fallos.append(f"copiar lotes: {n} {msgs}")
if lotes.fields().indexOf("retiro_m") >= 0:
    fallos.append("copiar lotes le añadió campos de sectores")
if not any("predios o lotes copiados" in x for x in msgs):
    fallos.append(f"mensaje de copia: {msgs}")

# las subunidades de la red, en sus sectores: un turno puede juntar de dos
from agroft_hidraulica.core import solver  # noqa: E402
from agroft_hidraulica.core.catalogo import (  # noqa: E402
    catalogo_emisores_por_defecto, catalogo_por_defecto,
)
from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, TipoTramo, Tramo  # noqa: E402
from agroft_hidraulica.gis import turnos as turnos_gis  # noqa: E402

gotero = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
tubo = catalogo_por_defecto().filtrar("PVC")[0]
red = Red()
red.add_nodo(Nodo("F", TipoNodo.RESERVORIO, x0 - 50, y0 + 100, 100, carga_fija=130))
red.add_nodo(Nodo("J", TipoNodo.UNION, x0 + 100, y0 + 100, 100))
red.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "J", 150, tuberia=tubo))
sectores_de_a = sorted({str(f["id"]): f for f in sectores.getFeatures()
                        if f["lote"] == "Lote A"}.items())
for s_i, (sid, f) in enumerate(sectores_de_a):
    centro = f.geometry().pointOnSurface().asPoint()
    for k in range(2):        # dos subunidades por sector
        h = f"H{s_i}_{k}"
        red.add_nodo(Nodo(h, TipoNodo.HIDRANTE, centro.x() + k * 3, centro.y(), 100))
        red.add_tramo(Tramo("T" + h, TipoTramo.SECUNDARIA, "J", h, 50, tuberia=tubo))
        previo = h
        for e in range(3):
            n = f"E{s_i}_{k}_{e}"
            red.add_nodo(Nodo(n, TipoNodo.EMISOR, centro.x() + k * 3, centro.y() + e + 1, 100,
                              emisor=gotero))
            red.add_tramo(Tramo("T" + n, TipoTramo.LATERAL, previo, n, 1.0, tuberia=tubo))
            previo = n
solver.resolver(red)
subs, mapa_su, sueltos = turnos_gis.leer_subunidades(red, sectores, sectores.crs(), 3.0, lotes)
if len(subs) != 2 * len(sectores_de_a) or sueltos:
    fallos.append(f"subunidades: {len(subs)} para {len(sectores_de_a)} sectores, sueltos {sueltos}")
nombres_a = {lotes_mod.nombre_de(f) for _s, f in sectores_de_a}
if any(su.lote != "Lote A" or su.sector not in nombres_a for su in subs):
    fallos.append(f"subunidad sin su sector o su predio: {[(s.nombre, s.sector, s.lote) for s in subs]}")
if subs and not subs[0].nombre.endswith("-1"):
    fallos.append(f"nombre de la subunidad {subs[0].nombre}")
area_a = sum(f["area_ha"] for _s, f in sectores_de_a)
if abs(sum(s.area_ha for s in subs) - area_a) > 1e-6:
    fallos.append("las áreas de las subunidades no suman las de sus sectores")
plan = turnos_mod.planificar(subs, caudal_max=subs[0].caudal_ls * 3 + 1e-6, jornada=20.0,
                             unidad="subunidad")
textos = turnos_gis.turnos_por_sector(plan)
n, msgs = turnos_gis.escribir_turnos(sectores, plan.asignacion(), textos)
escritos = {str(f["nombre"]): f["turno"] for f in sectores.getFeatures() if f["lote"] == "Lote A"}
if not n or any(not v for v in escritos.values()):
    fallos.append(f"turnos por subunidad en la capa: {escritos} {msgs}")
if not any("," in str(v) for v in escritos.values()) and len(plan.turnos) > len(escritos):
    fallos.append(f"ningún sector riega en dos turnos: {escritos}")

# un predio en U con cotas (de un plano 3D): las celdas lo parten en dos piezas
# y la geometría trae Z; la capa de sectores es Polygon 2D y no lo admitía al
# guardar («el tipo de geometría no es compatible con la capa actual»)
u = QgsGeometry.fromWkt(
    f"PolygonZ(({x0} {y0 + 600} 10, {x0 + 300} {y0 + 600} 10, {x0 + 300} {y0 + 900} 10, "
    f"{x0 + 200} {y0 + 900} 10, {x0 + 200} {y0 + 700} 10, {x0 + 100} {y0 + 700} 10, "
    f"{x0 + 100} {y0 + 900} 10, {x0} {y0 + 900} 10, {x0} {y0 + 600} 10))")
lote_u = QgsFeature(lotes.fields())
lote_u.setGeometry(u)
res_u = gis_sec.sectorizar(
    sectores, lote_u, [(x0 + 5, y0 + 605), (x0 + 295, y0 + 605)],
    sec_nucleo.Opciones(numero=2), geometria=QgsGeometry(u), lote="U")
if not res_u.ok:
    fallos.append(f"sectorizar el predio en U: {res_u.mensajes}")
nuevos_u = [f for f in sectores.getFeatures() if f["lote"] == "U"]
if any(f.geometry().isMultipart() or f.geometry().constGet().is3D() for f in nuevos_u):
    fallos.append("quedaron sectores multiparte o con Z")
if abs(sum(f.geometry().area() for f in nuevos_u) - u.area()) > 1.0:
    fallos.append("las piezas del predio en U no suman su área")

# portalateral con el hidrante al centro, en capas de verdad: dos ramas del
# mismo hidrante y todo conectado
from dataclasses import replace as _replace  # noqa: E402

from agroft_hidraulica.gui.generadores import (  # noqa: E402
    ConfigLateral, ConfigPortalateral, generar_portalateral,
)
from agroft_hidraulica.core.red import ParametrosProyecto  # noqa: E402

cn = capas_mod.crear_capa_memoria(capas_mod.CAPA_NODOS, "Point", 32718)
ct = capas_mod.crear_capa_memoria(capas_mod.CAPA_TRAMOS, "LineString", 32718)
cfg_p = ConfigPortalateral(separacion_laterales=10.0, lados="ambos", largo_lateral=20.0,
                           config_lateral=ConfigLateral(emisor=gotero, separacion=2.0),
                           material="PVC", hidrante="centro")
res_p = generar_portalateral(cn, ct, [(x0, y0 - 300), (x0 + 100, y0 - 300)], cfg_p,
                             catalogo_por_defecto(), ParametrosProyecto())
hid = [f for f in cn.getFeatures() if f["tipo"] == "hidrante"]
if len(hid) != 1 or abs(hid[0].geometry().asPoint().x() - (x0 + 50)) > 1e-6:
    fallos.append(f"hidrante al centro: {[h.geometry().asPoint() for h in hid]} {res_p.mensajes[:3]}")
else:
    ramas = [f for f in ct.getFeatures()
             if f["tipo"] == "portalateral" and f["nodo_ini"] == hid[0]["id"]]
    if len(ramas) != 2:
        fallos.append(f"del hidrante al centro salen {len(ramas)} ramas")
    vecinos = {}
    for t in ct.getFeatures():
        vecinos.setdefault(t["nodo_ini"], []).append(t["nodo_fin"])
        vecinos.setdefault(t["nodo_fin"], []).append(t["nodo_ini"])
    vistos, pila = set(), [hid[0]["id"]]
    while pila:
        n = pila.pop()
        if n not in vistos:
            vistos.add(n)
            pila.extend(vecinos.get(n, []))
    if len(vistos) != cn.featureCount():
        fallos.append(f"el portalateral al centro no quedó conectado: {len(vistos)} de "
                      f"{cn.featureCount()} nodos")

# la capa de subunidades: dos portalaterales en un sector de 100 × 50, cada uno
# con laterales cada 10 m hacia el norte; sus áreas suman la del sector
from agroft_hidraulica.gis import constructor as constructor_mod  # noqa: E402
from agroft_hidraulica.gis import subunidades_capa as su_capa  # noqa: E402

xs, ys = x0 + 2000, y0
cn2 = capas_mod.crear_capa_memoria(capas_mod.CAPA_NODOS, "Point", 32718)
ct2 = capas_mod.crear_capa_memoria(capas_mod.CAPA_TRAMOS, "LineString", 32718)
sec2 = capas_mod.crear_capa_memoria(capas_mod.CAPA_SECTORES, "Polygon", 32718)
caja = QgsFeature(sec2.fields())
caja.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in
                                             anillo(xs, ys, 100, 50)]]))
caja["id"], caja["nombre"] = "S9", "S9"
sec2.dataProvider().addFeatures([caja])
cfg_s = ConfigPortalateral(separacion_laterales=10.0, lados="izq", largo_lateral=50.0,
                           config_lateral=ConfigLateral(emisor=gotero, separacion=2.0),
                           material="PVC")
for x_ini in (xs, xs + 50):
    generar_portalateral(cn2, ct2, [(x_ini, ys), (x_ini + 50, ys)], cfg_s,
                         catalogo_por_defecto(), ParametrosProyecto())
red2, _av = constructor_mod.construir_red(cn2, ct2, catalogo_emisores_por_defecto())
# una fuente con su tubería a cada hidrante: sin fuente no hay árbol de la red
red2.add_nodo(Nodo("F", TipoNodo.RESERVORIO, xs + 50, ys - 30, 100, carga_fija=130))
for h in [n for n in red2.nodos.values() if n.tipo == TipoNodo.HIDRANTE]:
    red2.add_tramo(Tramo("C" + h.id, TipoTramo.SECUNDARIA, "F", h.id, 40, tuberia=tubo))
formas = su_capa.poligonos(red2, sec2, sec2.crs(), 10.0)
areas = sorted(round(g.area()) for g in formas.values())
if len(formas) != 2 or any(abs(a - 2500) > 0.01 * 2500 for a in areas):
    fallos.append(f"subunidades: {len(formas)} polígonos de {areas} m² (se esperaban 2 de 2500)")
juntas = QgsGeometry.unaryUnion(list(formas.values()))
if abs(juntas.area() - sum(g.area() for g in formas.values())) > 1.0:
    fallos.append("las subunidades se superponen")
unidades, _m, _s = turnos_gis.leer_subunidades(red2, sec2, sec2.crs(), formas=formas)
if not unidades or any(abs(u.area_ha - 0.25) > 0.01 for u in unidades):
    fallos.append(f"área de las subunidades: {[u.area_ha for u in unidades]}")
capa_su = capas_mod.crear_capa_memoria(capas_mod.CAPA_SUBUNIDADES, "Polygon", 32718)
n_su, m_su = su_capa.escribir(capa_su, unidades, formas, {unidades[0].id: 2})
escritas = {f["nombre"]: (f["turno"], f["sector"]) for f in capa_su.getFeatures()}
if n_su != 2 or ("T2", "S9") not in escritas.values():
    fallos.append(f"escribir subunidades: {escritas} {m_su}")
# el mismo sector partido en dos polígonos con el mismo id (lo que deja la
# herramienta de partir de QGIS): cada subunidad se recorta a la pieza en que
# riega, no a la última que se leyó, que la dejaba en una tira del lindero
sec_p = capas_mod.crear_capa_memoria(capas_mod.CAPA_SECTORES, "Polygon", 32718)
for x_ini in (xs, xs + 50):
    pieza = QgsFeature(sec_p.fields())
    pieza.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in
                                                  anillo(x_ini, ys, 50, 50)]]))
    pieza["id"], pieza["nombre"] = "S9", "S9"
    sec_p.dataProvider().addFeatures([pieza])
formas_p = su_capa.poligonos(red2, sec_p, sec_p.crs(), 10.0)
areas_p = sorted(round(g.area()) for g in formas_p.values())
if len(formas_p) != 2 or any(abs(a - 2500) > 0.01 * 2500 for a in areas_p):
    fallos.append(f"subunidades con el sector partido: {areas_p} m² (se esperaban 2 de 2500)")
if not any("2 polígonos de sector tienen el id S9" in t
           for _n, t in __import__("agroft_hidraulica.gis.revision_predios",
                                   fromlist=["revisar"]).revisar(None, sec_p)):
    fallos.append("la revisión no avisa de dos polígonos con el mismo id")
un_p, _m, _s = turnos_gis.leer_subunidades(red2, sec_p, sec_p.crs())
if abs(sum(u.area_ha for u in un_p) - 0.5) > 0.01:
    fallos.append(f"área de las subunidades del sector partido: {[u.area_ha for u in un_p]}")
# separar las piezas: cada una con su id, su nombre y su área
for f in sec_p.getFeatures():
    sec_p.dataProvider().changeAttributeValues({f.id(): {sec_p.fields().indexOf("area_ha"): 0.5}})
n_sep, m_sep = sec.separar_ids_repetidos(sec_p)
sep = sorted((f["id"], f["nombre"], f["area_ha"], round(f.geometry().centroid().asPoint().x()))
             for f in sec_p.getFeatures())
if n_sep != 2 or [x[:3] for x in sep] != [("S9a", "S9a", 0.25), ("S9b", "S9b", 0.25)]:
    fallos.append(f"separar ids repetidos: {sep} {m_sep}")
elif sep[0][3] > sep[1][3]:
    fallos.append(f"las letras no van de oeste a este con la misma latitud: {sep}")
if sec.ids_repetidos(sec_p):
    fallos.append("quedaron ids repetidos")
if sec.separar_ids_repetidos(sec_p)[0] != 0:
    fallos.append("separar dos veces cambió algo")
if su_capa.separacion_de_laterales([(0, 0), (1, 0), (9, 0), (10, 0), (18, 0), (19, 0)]) != 8:
    fallos.append("separación con dos laterales por línea")

# revisar predios y sectores: un sector que se sale, dos que se pisan, uno sin
# predio y una subunidad que riega en dos sectores
from agroft_hidraulica.gis import revision_predios as rev  # noqa: E402

pr = capas_mod.crear_capa_memoria(capas_mod.CAPA_LOTES, "Polygon", 32718)
sc = capas_mod.crear_capa_memoria(capas_mod.CAPA_SECTORES, "Polygon", 32718)
xr, yr = x0 + 5000, y0


def poner(capa, nombre, x, y, w, h, lote=""):
    f = QgsFeature(capa.fields())
    f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in anillo(x, y, w, h)]]))
    f["id"], f["nombre"] = nombre, nombre
    if lote:
        f["lote"] = lote
    capa.dataProvider().addFeatures([f])


poner(pr, "P1", xr, yr, 200, 100)
poner(sc, "A", xr, yr, 100, 100, "P1")
poner(sc, "B", xr + 90, yr, 100, 100, "P1")        # pisa 10 m a A
poner(sc, "C", xr + 180, yr, 30, 100, "P2")        # sale 10 de sus 30 m y dice P2
poner(sc, "D", xr + 500, yr, 50, 50)               # sin predio
hall = rev.revisar(pr, sc)
textos = " | ".join(t for _n, t in hall)
for esperado in ("A y B se superponen", "C sale 0.100 ha (33 %)",
                 "C dice ser del predio P2", "D no está en ningún predio"):
    if esperado not in textos:
        fallos.append(f"revisión: falta «{esperado}» en {textos}")
if "D sale" in textos:
    fallos.append("un sector entero fuera se dice dos veces")
if hall[0][0] != rev.ERROR:
    fallos.append("la revisión no pone primero lo grave")
# una subunidad con laterales en dos sectores
red3 = Red()
red3.add_nodo(Nodo("F", TipoNodo.RESERVORIO, xr - 20, yr + 50, 100, carga_fija=130))
red3.add_nodo(Nodo("H", TipoNodo.HIDRANTE, xr + 50, yr + 50, 100))
red3.add_tramo(Tramo("M", TipoTramo.SECUNDARIA, "F", "H", 70, tuberia=tubo))
previo = "H"
for k, x in enumerate((xr + 60, xr + 80, xr + 120, xr + 140)):
    n = f"E{k}"
    red3.add_nodo(Nodo(n, TipoNodo.EMISOR, x, yr + 50, 100, emisor=gotero))
    red3.add_tramo(Tramo("T" + n, TipoTramo.LATERAL, previo, n, 20, tuberia=tubo))
    previo = n
hall = rev.revisar(pr, sc, red3, sc.crs())
if not any("riega en varios sectores" in t for _n, t in hall):
    fallos.append(f"revisión: no vio la subunidad repartida: {hall}")
limpio = capas_mod.crear_capa_memoria(capas_mod.CAPA_SECTORES, "Polygon", 32718)
poner(limpio, "A", xr, yr, 100, 100, "P1")
if rev.revisar(pr, limpio)[0][0] != rev.OK:
    fallos.append("revisión de un caso limpio con avisos")

for capa in (lotes, sectores):
    if not capa.commitChanges():
        fallos.append(f"no se pudo guardar {capa.name()}: {capa.commitErrors()}")

# autoensamblado: la capa de predios siempre, y todas las visibles al dibujar el predio
from qgis.core import QgsRectangle  # noqa: E402

from agroft_hidraulica.acciones.dibujo import AccionesDibujo  # noqa: E402
from agroft_hidraulica.gis.enganche import EngancheLocal  # noqa: E402

camino = QgsVectorLayer("LineString?crs=EPSG:32718", "camino", "memory")
hito = QgsVectorLayer("Point?crs=EPSG:32718", "hitos", "memory")
oculta = QgsVectorLayer("LineString?crs=EPSG:32718", "oculta", "memory")
for capa, geom in ((camino, QgsGeometry.fromPolylineXY([QgsPointXY(x0 - 300, y0 + 500),
                                                       QgsPointXY(x0 - 100, y0 + 520)])),
                   (hito, QgsGeometry.fromPointXY(QgsPointXY(x0 - 250, y0 + 400))),
                   (oculta, QgsGeometry.fromPolylineXY([QgsPointXY(x0 - 290, y0 + 450),
                                                       QgsPointXY(x0 - 280, y0 + 460)]))):
    elemento = QgsFeature()
    elemento.setGeometry(geom)
    capa.dataProvider().addFeatures([elemento])
QgsProject.instance().addMapLayers([camino, hito, oculta])
QgsProject.instance().layerTreeRoot().findLayer(oculta.id()).setItemVisibilityChecked(False)


class Falso(AccionesDibujo):
    def __init__(self):
        self.capa_nodos = self.capa_tramos = None
        self.panel = None
        self.herramienta = type("H", (), {"enganchar_todo": True})()

    def _buscar_capa_sectores(self):
        return sectores


falso = Falso()
if lotes not in falso._capas_enganchables():
    fallos.append("la capa de predios no engancha")
visibles = falso._capas_visibles()
if camino not in visibles or hito not in visibles or oculta in visibles:
    fallos.append(f"capas visibles: {[c.name() for c in visibles]}")
if lotes in visibles or sectores in visibles:
    fallos.append("las capas del plugin se cuentan dos veces")
motor = EngancheLocal()
motor.refrescar(falso._capas_enganchables(), falso._capas_extra_de_enganche(),
                QgsRectangle(x0 - 1000, y0 - 1000, x0 + 1000, y0 + 1000), lotes.crs())
c = motor.enganchar(x0 - 299.5, y0 + 500.4, 2.0)
if c is None or abs(c.x - (x0 - 300)) > 1e-6:
    fallos.append("no engancha al vértice del camino")
c = motor.enganchar(x0 - 250.3, y0 + 400.2, 2.0)
if c is None or abs(c.y - (y0 + 400)) > 1e-6:
    fallos.append("no engancha al hito")
if motor.enganchar(x0 - 290.2, y0 + 450.1, 1.0) is not None:
    fallos.append("engancha a una capa apagada")
c = motor.enganchar(x0 + 200.3, y0 + 199.8, 2.0)
if c is None or abs(c.x - (x0 + 200)) > 1e-6:
    fallos.append("no engancha al vértice de un predio")
falso.herramienta = None
if camino in falso._capas_extra_de_enganche():
    fallos.append("sin predio de por medio, engancha a todas las capas")

# autoensamblado: activar con capas en el proyecto, cerrar una mientras la
# herramienta sigue (Cerrar capas de resultados) y restaurar. Antes, la copia
# guardada quedaba con un puntero a la capa borrada y QGIS se cerraba.
from agroft_hidraulica.gis import enganche as enganche_mod  # noqa: E402

proy = QgsProject.instance()
fija = QgsVectorLayer("LineString?crs=EPSG:32718", "fija", "memory")
efimera = QgsVectorLayer("Point?crs=EPSG:32718", "resultado_efimero", "memory")
proy.addMapLayers([fija, efimera])
cfg0 = proy.snappingConfig()
cfg0.setEnabled(False)
cfg0.setTolerance(7.0)
aj = cfg0.individualLayerSettings(efimera)
aj.setEnabled(True)
cfg0.setIndividualLayerSettings(efimera, aj)
proy.setSnappingConfig(cfg0)
fija_antes = proy.snappingConfig().individualLayerSettings(fija).enabled()
eng = enganche_mod.Enganche()
eng.activar([fija], tolerancia=15.0)
proy.removeMapLayer(efimera.id())
app.processEvents()
for _ in range(3):   # que la memoria liberada se reutilice
    proy.addMapLayer(QgsVectorLayer("Point?crs=EPSG:32718", "otra", "memory"))
eng.restaurar()
cfg1 = proy.snappingConfig()
if cfg1.enabled() or abs(cfg1.tolerance() - 7.0) > 1e-9:
    fallos.append(f"restaurar el autoensamblado: {cfg1.enabled()} {cfg1.tolerance()}")
if cfg1.individualLayerSettings(fija).enabled() != fija_antes:
    fallos.append("la capa que encendió el plugin no volvió a como estaba")

if fallos:
    print("\n".join(fallos))
    sys.exit(1)
print("todo cuadra")
sys.exit(0)
