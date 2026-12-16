"""Autoprueba del plugin en el QGIS en que está instalado.

La batería de pruebas del desarrollo corre con dobles de QGIS y con QGIS 3.34
(Qt 5). Lo que solo falla en otra versión —un enumerado que cambió de sitio
en QGIS 4, un método que Qt 6 ya no tiene— no se ve ahí. Esta autoprueba hace,
en el QGIS del usuario y sin tocar su proyecto, lo mismo que se hace al usar el
plugin: crea un GeoPackage temporal, dibuja una subunidad, la deshace y la
rehace, escribe y deshace miles de valores, calcula, revisa las subunidades,
redimensiona, saca el metrado, optimiza, diseña los portalaterales de una
subunidad, abre los diálogos,
activa herramientas y el autoensamblado, arma un plano y lo limpia todo.

Cada paso dice si pasó, cuánto tardó y, si falló, la traza completa: es lo que
hay que enviar si algo no anda. Se lanza desde **Proyecto → Autoprueba del
plugin en este QGIS** o, en la consola de Python de QGIS, con:

    from agroft_hidraulica import autoprueba
    print(autoprueba.ejecutar().texto())
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from typing import Callable, List, Optional

OK, FALLA, OMITIDO, AVISO = "OK", "FALLA", "omitido", "aviso"


@dataclass
class Paso:
    nombre: str
    estado: str
    detalle: str = ""
    segundos: float = 0.0


@dataclass
class Informe:
    pasos: List[Paso] = field(default_factory=list)
    cabecera: List[str] = field(default_factory=list)

    @property
    def fallos(self) -> int:
        return sum(1 for p in self.pasos if p.estado == FALLA)

    def texto(self) -> str:
        lineas = ["AGROFT Riego · autoprueba"] + self.cabecera + [""]
        ancho = max((len(p.nombre) for p in self.pasos), default=10)
        for p in self.pasos:
            lineas.append(f"{p.estado:8s} {p.nombre:<{ancho}}  {p.segundos:6.2f} s  "
                          f"{p.detalle.splitlines()[0] if p.detalle else ''}")
        fallidos = [p for p in self.pasos if p.estado == FALLA]
        if fallidos:
            lineas += ["", f"*** {len(fallidos)} paso(s) fallaron. Trazas: ***"]
            for p in fallidos:
                lineas += ["", f"--- {p.nombre} ---", p.detalle]
        else:
            lineas += ["", "Todo pasó."]
        con_aviso = [p for p in self.pasos if p.estado == AVISO]
        for p in con_aviso:
            lineas += ["", f"--- {p.nombre} ---", p.detalle]
        return "\n".join(lineas)


class _Fallo(AssertionError):
    pass


def _exigir(condicion, mensaje: str):
    if not condicion:
        raise _Fallo(mensaje)


def _version_plugin() -> str:
    try:
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "metadata.txt")
        with open(ruta, encoding="utf-8") as fh:
            for linea in fh:
                if linea.startswith("version="):
                    return linea.split("=", 1)[1].strip()
    except OSError:
        pass
    return "?"


def ejecutar(iface=None, progreso: Optional[Callable[[int, int, str], bool]] = None) -> Informe:
    """Corre todos los pasos. `progreso(i, total, nombre)` puede cancelar devolviendo False."""
    from qgis.core import Qgis, QgsProject

    informe = Informe()
    try:
        from qgis.PyQt.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    except ImportError:                                   # pragma: no cover
        PYQT_VERSION_STR = QT_VERSION_STR = "?"
    informe.cabecera = [
        f"Plugin {_version_plugin()} · QGIS {Qgis.QGIS_VERSION} · Qt {QT_VERSION_STR} · "
        f"PyQt {PYQT_VERSION_STR} · Python {sys.version.split()[0]} · {sys.platform}",
    ]
    ctx = _Contexto(iface)
    pasos = [
        ("capas en un GeoPackage temporal", ctx.crear_capas),
        ("dibujar una subunidad", ctx.dibujar),
        ("deshacer y rehacer el dibujo (las dos capas)", ctx.deshacer_dibujo),
        ("escribir y deshacer miles de valores", ctx.escritura_masiva),
        ("leer la red de las capas", ctx.leer_red),
        ("calcular con el solver interno", ctx.calcular),
        ("calcular con EPANET", ctx.calcular_epanet),
        ("subunidades y pérdidas", ctx.subunidades),
        ("redimensionar terciaria y laterales", ctx.redimensionar),
        ("metrado con accesorios", ctx.metrado),
        ("optimizar diámetros", ctx.optimizar),
        ("diseñar los portalaterales de una subunidad", ctx.disenar),
        ("ubicar elementos en subunidades", ctx.ubicar),
        ("fundos, subunidades, portalaterales y turnos", ctx.lotes),
        ("abrir los diálogos", ctx.dialogos),
        ("herramientas de mapa", ctx.herramientas),
        ("autoensamblado del proyecto", ctx.enganche),
        ("plano de impresión", ctx.plano),
        ("símbolos en el mapa (imagen)", ctx.imagenes),
    ]
    total = len(pasos) + 1
    # 0.107: lo que el plugin usa de QGIS y ya está obsoleto. No falla hoy, pero
    # es lo que deja de existir en la versión siguiente: se cuenta y se dice
    import warnings

    registro = warnings.catch_warnings(record=True)
    avisos = registro.__enter__()
    warnings.simplefilter("always", DeprecationWarning)
    try:
        for i, (nombre, funcion) in enumerate(pasos):
            if progreso is not None and progreso(i, total, nombre) is False:
                informe.pasos.append(Paso(nombre, OMITIDO, "cancelado"))
                continue
            t0 = time.perf_counter()
            try:
                detalle = funcion() or ""
                estado = OMITIDO if detalle.startswith("omitido") else OK
            except Exception:  # noqa: BLE001 - se informa, no se detiene la batería
                estado, detalle = FALLA, traceback.format_exc()
            informe.pasos.append(Paso(nombre, estado, detalle, time.perf_counter() - t0))
    finally:
        registro.__exit__(None, None, None)
        informe.pasos.append(_paso_obsoletos(avisos))
        t0 = time.perf_counter()
        try:
            ctx.limpiar()
            informe.pasos.append(Paso("limpiar lo creado", OK, "", time.perf_counter() - t0))
        except Exception:  # noqa: BLE001
            informe.pasos.append(Paso("limpiar lo creado", FALLA, traceback.format_exc(),
                                      time.perf_counter() - t0))
        if progreso is not None:
            progreso(total, total, "")
    return informe


def _paso_obsoletos(avisos) -> Paso:
    """Los avisos de API obsoleta que vienen de archivos del plugin."""
    carpeta = os.path.dirname(os.path.abspath(__file__))
    propios = []
    for a in avisos or ():
        if not issubclass(getattr(a, "category", Warning), DeprecationWarning):
            continue
        archivo = os.path.abspath(getattr(a, "filename", "") or "")
        if not archivo.startswith(carpeta):
            continue
        texto = f"{os.path.relpath(archivo, carpeta)}:{a.lineno}: {a.message}"
        if texto not in propios:
            propios.append(texto)
    if not propios:
        return Paso("API de QGIS obsoleta", OK, "ninguna")
    return Paso("API de QGIS obsoleta", AVISO,
                f"{len(propios)} uso(s) que la versión siguiente puede quitar:\n"
                + "\n".join(propios))


class _Contexto:
    """Lo que comparten los pasos: las capas temporales, la red, el enlace."""

    def __init__(self, iface=None):
        from .gis import deshacer as dh

        from qgis.core import QgsProject

        self.iface = iface
        try:
            self._sucio = QgsProject.instance().isDirty()
        except Exception:  # noqa: BLE001
            self._sucio = None
        self.carpeta = tempfile.mkdtemp(prefix="agroft_autoprueba_")
        self.nodos = self.tramos = self.sectores = None
        self.red = None
        self.enlace = dh.EnlaceDeshacer()
        self.layouts: List[str] = []

    # --- capas ------------------------------------------------------------

    def crear_capas(self):
        from qgis.core import QgsProject, QgsVectorLayer

        from .gis import capas as capas_mod

        ruta = os.path.join(self.carpeta, "autoprueba.gpkg")
        nodos, tramos, mensajes = capas_mod.crear_geopackage(ruta, 32718, sobrescribir=True)
        _exigir(nodos is not None and tramos is not None, "; ".join(mensajes))
        sectores = QgsVectorLayer(f"{ruta}|layername={capas_mod.CAPA_SECTORES}",
                                  "autoprueba_sectores", "ogr")
        nodos.setName("autoprueba_nodos")
        tramos.setName("autoprueba_tramos")
        QgsProject.instance().addMapLayers([nodos, tramos, sectores], False)
        self.nodos, self.tramos, self.sectores = nodos, tramos, sectores
        return f"{ruta}"

    def _catalogos(self):
        from .core.catalogo import catalogo_emisores_por_defecto, catalogo_por_defecto

        return catalogo_por_defecto(), catalogo_emisores_por_defecto()

    # --- dibujar y deshacer -------------------------------------------------

    def dibujar(self):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        from .core import geometria as geo
        from .core.red import ParametrosProyecto, TipoNodo
        from .gis import deshacer as dh
        from .gui.generadores import (
            ConfigLateral,
            ConfigPortalateral,
            ConfigTuberia,
            generar_portalateral,
            generar_tuberia,
        )

        cat, emis = self._catalogos()
        x0, y0 = 500000.0, 8500000.0
        sector = geo.Poligono(exterior=[(x0, y0), (x0 + 60, y0), (x0 + 60, y0 + 40),
                                        (x0, y0 + 40)], nombre="Prueba")
        f = QgsFeature(self.sectores.fields())
        f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in
                                                  sector.exterior + [sector.exterior[0]]]]))
        f["id"], f["nombre"] = "S1", "Prueba"
        self.sectores.dataProvider().addFeatures([f])
        self.sector = sector
        cl = ConfigLateral(emisor=emis.buscar("Gotero NC 2 L/h"), separacion=1.0)
        cfg = ConfigPortalateral(separacion_laterales=4.0, lados="auto", largo_lateral=60.0,
                                 config_lateral=cl, material="PVC", telescopico=True,
                                 sector=sector, subunidad="Prueba")
        with dh.paso("Autoprueba: reservorio y matriz", self.enlace):
            from .gis.constructor import BuscadorNodos  # noqa: F401 - que importe
            n = QgsFeature(self.nodos.fields())
            n.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x0 - 50, y0 + 20)))
            n["id"], n["tipo"], n["cota"], n["carga_fija"] = "F1", TipoNodo.RESERVORIO.value, \
                0.0, 14.0
            dh.escritura(self.nodos).addFeatures([n])
            matriz = next(t for t in cat.filtrar("PVC", 10.0) if t.nominal == '2"')
            generar_tuberia(self.nodos, self.tramos, [(x0 - 50, y0 + 20), (x0, y0 + 20)],
                            ConfigTuberia(tuberia=matriz))
        self._antes = (self.nodos.featureCount(), self.tramos.featureCount())
        from .gis import topologia as topo

        with dh.paso("Autoprueba: subunidad", self.enlace):
            # el portalateral cuelga del final de la matriz, como al dibujarlo
            cabecera = topo.nodo_para_conectar(self.nodos, self.tramos, (x0, y0 + 20), 0.5)
            _exigir(cabecera.ok, "no se encontró el final de la matriz para conectar")
            res = generar_portalateral(self.nodos, self.tramos, [(x0, y0 + 20), (x0 + 60, y0 + 20)],
                                       cfg, cat, ParametrosProyecto(),
                                       nodo_cabecera=cabecera.ids[0])
        _exigir(res.tramos_creados > 10, "; ".join(res.mensajes))
        self._despues = (self.nodos.featureCount(), self.tramos.featureCount())
        return f"{res.nodos_creados} nodos y {res.tramos_creados} tramos"

    def deshacer_dibujo(self):
        self.nodos.undoStack().undo()
        _exigir((self.nodos.featureCount(), self.tramos.featureCount()) == self._antes,
                f"tras Ctrl+Z quedan {self.nodos.featureCount()} nodos y "
                f"{self.tramos.featureCount()} tramos, se esperaban {self._antes}")
        self.nodos.undoStack().redo()
        _exigir((self.nodos.featureCount(), self.tramos.featureCount()) == self._despues,
                "rehacer no devolvió el dibujo")
        _exigir(self.nodos.commitChanges() and self.tramos.commitChanges(),
                f"no se pudo guardar: {self.tramos.commitErrors()[:2]}")
        return "Ctrl+Z en nodos deshizo también los tramos; rehacer y guardar, bien"

    def escritura_masiva(self):
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer

        from .gis import deshacer as dh

        capa = QgsVectorLayer("LineString?crs=EPSG:32718&field=id:string&field=di_mm:double",
                              "autoprueba_masiva", "memory")
        fs = []
        for i in range(5000):
            f = QgsFeature(capa.fields())
            f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(i, 0), QgsPointXY(i, 1)]))
            f["id"], f["di_mm"] = f"T{i}", 13.8
            fs.append(f)
        capa.dataProvider().addFeatures(fs)
        QgsProject.instance().addMapLayer(capa, False)
        self._masiva = capa
        i_di = capa.fields().indexOf("di_mm")
        capa.startEditing()
        with dh.paso("Autoprueba: escritura masiva", self.enlace):
            dh.escritura(capa).changeAttributeValues({f.id(): {i_di: 17.6}
                                                      for f in capa.getFeatures()})
        _exigir(all(abs(f["di_mm"] - 17.6) < 1e-9 for f in capa.getFeatures()),
                "no quedaron los valores nuevos")
        t0 = time.perf_counter()
        capa.undoStack().undo()
        t = time.perf_counter() - t0
        _exigir(all(abs(f["di_mm"] - 13.8) < 1e-9 for f in capa.getFeatures()),
                "deshacer no devolvió los valores")
        capa.rollBack()
        return f"5000 valores; deshacer tardó {t:.2f} s"

    # --- red y cálculo --------------------------------------------------------

    def leer_red(self):
        from .core.red import ParametrosProyecto
        from .gis import constructor

        cat, emis = self._catalogos()
        self.red, avisos = constructor.construir_red(self.nodos, self.tramos, emis,
                                                     ParametrosProyecto(), catalogo_tuberias=cat)
        _exigir(self.red.fuentes(), "la red no tiene fuente")
        return f"{len(self.red.nodos)} nodos, {len(self.red.tramos)} tramos"

    def calcular(self):
        from .core import solver

        r = solver.resolver(self.red)
        _exigir(getattr(r, "convergio", True), "el solver no convergió")
        pmin = min(n.presion for n in self.red.nodos.values()
                   if n.presion is not None and n.es_consumo)
        return f"presión mínima {pmin:.2f} m"

    def calcular_epanet(self):
        import copy

        from .core import epanet as ep_mod

        info = ep_mod.detectar_motor()
        if not info.disponible:
            return "omitido: no hay motor EPANET instalado"
        res = ep_mod.simular(copy.deepcopy(self.red), carpeta=os.path.join(self.carpeta, "epanet"))
        _exigir(res.ok, "; ".join(res.mensajes[:3]))
        return f"motor {res.motor}"

    def subunidades(self):
        from .core import subunidades as su_mod

        subs = su_mod.evaluar(self.red)
        _exigir(subs, "no se encontró ninguna subunidad")
        s = subs[0]
        _exigir(s.hf_lateral is not None and s.hf_portalateral is not None,
                "faltan las pérdidas de lateral y portalateral")
        return f"{s.id}: {s.estado}; hf lateral {s.hf_lateral:.2f} m"

    def redimensionar(self):
        from .core import laterales as lat_mod
        from .core import terciaria as ter_mod
        from .core.red import TipoTramo

        cat, _ = self._catalogos()
        porta = next(t for t in self.red.tramos.values() if t.tipo == TipoTramo.PORTALATERAL)
        ter, error = ter_mod.extraer(self.red, porta.id)
        _exigir(ter is not None, error)
        prop = ter_mod.proponer(ter, cat, ter_mod.carga_admisible(ter, self.red.parametros),
                                self.red.parametros, material="PVC")
        lat = next(t for t in self.red.tramos.values() if t.tipo == TipoTramo.LATERAL)
        laterales, error = lat_mod.alcance(self.red, lat.id, lat_mod.SUBUNIDAD)
        _exigir(laterales, error)
        evs = lat_mod.comparar(laterales, cat.filtrar("PE riego"), self.red.parametros)
        return f"terciaria {'cumple' if prop.ok else 'no cumple'}; {len(evs)} diámetros de lateral"

    def metrado(self):
        from .core import metrado as met

        m = met.calcular(self.red)
        _exigir(m.por_categoria("Tubería") and m.por_categoria("Accesorio"),
                "faltan tuberías o accesorios")
        return f"{len(m.partidas)} partidas"

    def optimizar(self):
        from .core import optimizacion as opt

        cat, _ = self._catalogos()
        res = opt.optimizar([opt.Turno(self.red, 1000, "la red", opt.holguras_de(self.red))],
                            cat, self.red.parametros)
        return f"{res.n_tramos} tramo(s) en juego, {len(res.cambios)} cambian"

    def disenar(self):
        from .core import diseno_subunidad as dis

        cat, emis = self._catalogos()
        crit = dis.Criterio(emisor=emis.buscar("Gotero NC 2 L/h"), sep_emisor=1.0,
                            sep_lineas=4.0, parametros=self.red.parametros, catalogo=cat)
        ops = dis.proponer(self.sector, 0.0, crit)
        _exigir(ops, "no salió ninguna opción")
        # dibujarla como lo hace la acción, en un paso, y deshacerla
        from dataclasses import replace

        from .gis import deshacer as dh
        from .gui.generadores import ConfigLateral, ConfigPortalateral, generar_portalateral

        op = ops[0]
        antes = (self.nodos.featureCount(), self.tramos.featureCount())
        cl = ConfigLateral(emisor=crit.emisor, separacion=1.0, tuberia=op.lateral_tuberia)
        base = ConfigPortalateral(separacion_laterales=4.0, config_lateral=cl, material="PVC",
                                  telescopico=True, sector=self.sector)
        creados = 0
        with dh.paso("Autoprueba: diseño", self.enlace):
            for su in op.subunidades:
                for rama in su.ramas:
                    lados, largo = dis.lados_de(rama, 0.0)
                    res = generar_portalateral(self.nodos, self.tramos, rama.trazo,
                                               replace(base, lados=lados, largo_lateral=largo),
                                               cat, self.red.parametros)
                    creados += res.tramos_creados
        _exigir(creados > 0, "el diseño no dibujó nada")
        self.nodos.undoStack().undo()
        _exigir((self.nodos.featureCount(), self.tramos.featureCount()) == antes,
                "deshacer el diseño no dejó las capas como estaban")
        return f"{len(ops)} opciones; dibujada y deshecha la mejor ({creados} tramos)"

    def ubicar(self):
        from .gis import sectores as sectores_mod

        loc = sectores_mod.LocalizadorSectores(self.sectores, self.nodos.crs())
        x, y = self.sector.exterior[0]
        _exigir(loc.sector(x + 10, y + 10) == "Prueba", "el punto no cayó en su subunidad")
        return "bien"

    def lotes(self):
        from qgis.core import QgsPointXY, QgsVectorLayer

        from .core import sectorizar as sec_nucleo
        from .core import turnos as turnos_mod
        from .gis import capas as capas_mod
        from .gis import lotes as lotes_mod
        from .gis import sectorizar as gis_sec
        from .gis import turnos as turnos_gis

        ruta = os.path.join(self.carpeta, "autoprueba.gpkg")
        lotes = QgsVectorLayer(f"{ruta}|layername={capas_mod.CAPA_LOTES}", "l", "ogr")
        _exigir(lotes.isValid(), "el GeoPackage no trae la capa de fundos")
        sectores = capas_mod.crear_capa_memoria(capas_mod.CAPA_SECTORES, "Polygon", 32718)
        x0, y0 = 600000.0, 8500000.0

        def anillo(x, w):
            return [(x, y0), (x + w, y0), (x + w, y0 + 200), (x, y0 + 200)]

        try:
            for capa in (lotes, sectores):
                capa.startEditing()
            for i, nombre in enumerate(("A", "B")):
                lotes_mod.crear(lotes, anillo(x0 + 200 * i, 200), nombre=nombre)
            for nombre, x in (("A", x0 + 50), ("B", x0 + 250)):
                lote = lotes_mod.elemento_en(lotes, QgsPointXY(x, y0 + 50))
                _exigir(lotes_mod.nombre_de(lote) == nombre, f"no se encontró el fundo {nombre}")
                res = gis_sec.sectorizar(
                    sectores, lote, [(x0 + 10, y0 + 10), (x0 + 190, y0 + 10)],
                    sec_nucleo.Opciones(numero=3),
                    geometria=lotes_mod.geometria_en(lote, lotes.crs(), sectores.crs()),
                    lote=nombre)
                _exigir(res.ok, "; ".join(res.mensajes))
            _exigir(lotes.featureCount() == 2, "dividir en subunidades borró un fundo")
            # los portalaterales de la red de esta autoprueba no caen en estas subunidades:
            # se comprueba que se identifican y que un turno las puede juntar
            subs, _mapa, _sueltos = turnos_gis.leer_subunidades(
                self.red, sectores, sectores.crs(), 3.0, lotes)
            _exigir(subs, "no se identificó ningún portalateral en la red")
            from .gis import subunidades_capa as su_capa

            formas = su_capa.poligonos(self.red, None, None, 4.0)
            _exigir(formas and all(g.area() > 0 for g in formas.values()),
                    "no se dibujó el área regada por los portalaterales")
            lote_de = lotes_mod.lotes_de_sectores(sectores, lotes)
            riego = [turnos_mod.SectorRiego(str(f["id"]), caudal_ls=5.0, tiempo_h=4.0,
                                            lote=lote_de[f.id()]) for f in sectores.getFeatures()]
            plan = turnos_mod.planificar(riego, caudal_max=10.0, jornada=20.0, por_lote=True)
            _exigir({t.lote for t in plan.turnos} == {"A", "B"}, "los turnos no van por fundo")
            pico, _c = plan.pico_simultaneo()
            return (f"{sectores.featureCount()} subunidades en 2 fundos; {len(subs)} "
                    f"portalateral(es) en la red, que riegan "
                    f"{sum(g.area() for g in formas.values()):.0f} m²; "
                    f"{len(plan.turnos)} turnos por fundo, {pico:.0f} L/s a la vez")
        finally:
            for capa in (lotes, sectores):
                try:
                    capa.rollBack()
                except RuntimeError:
                    pass
            del lotes

    # --- interfaz -------------------------------------------------------------

    def dialogos(self):
        from .core import diseno_subunidad as dis
        from .core import optimizacion as opt
        from .core import terciaria as ter_mod
        from .core.catalogo import CatalogoEmisores
        from .core.red import TipoTramo
        from .gui.dialogo_catalogo_emisores import DialogoCatalogoEmisores
        from .gui.dialogo_agronomia import DialogoAgronomia
        from .gui.dialogo_costos import DialogoCostos
        from .gui.dialogo_diseno import DialogoDiseno
        from .gui.dialogo_laterales import DialogoLaterales
        from .gui.dialogo_optimizar import DialogoOptimizar
        from .gui.dialogo_terciaria import DialogoTerciaria

        cat, emis = self._catalogos()
        porta = next(t for t in self.red.tramos.values() if t.tipo == TipoTramo.PORTALATERAL)
        lat = next(t for t in self.red.tramos.values() if t.tipo == TipoTramo.LATERAL)
        ter, _ = ter_mod.extraer(self.red, porta.id)
        hechos = []
        for nombre, crear in (
            ("catálogo de emisores", lambda: DialogoCatalogoEmisores(
                None, CatalogoEmisores("x", list(emis.emisores)))),
            ("costos", lambda: DialogoCostos(None, cat)),
            ("terciaria", lambda: DialogoTerciaria(None, ter, cat, self.red.parametros)),
            ("laterales", lambda: DialogoLaterales(None, self.red, lat.id, cat,
                                                   self.red.parametros)),
            ("diseño", lambda: DialogoDiseno(
                None, [(1, "Prueba")], 1, lambda fid: 90.0, cat.filtrar("PE riego"), None,
                lambda *a: (self.sector, dis.proponer(self.sector, 0.0, dis.Criterio(
                    emisor=emis.buscar("Gotero NC 2 L/h"), sep_emisor=1.0, sep_lineas=4.0,
                    parametros=self.red.parametros, catalogo=cat)), ""),
                puede_trazar=True)),
            ("agronomía con clima de CROPWAT", lambda: DialogoAgronomia(None)),
            ("optimizar", lambda: DialogoOptimizar(None, lambda tipos: opt.optimizar(
                [opt.Turno(self.red, 1000, "la red", opt.holguras_de(self.red))], cat,
                self.red.parametros, tipos=tipos))),
        ):
            d = crear()
            d.show()
            if hasattr(d, "calcular") and nombre in ("diseño", "optimizar"):
                d.calcular()
            if nombre == "diseño":
                d.poner_azimut(237.5)
                _exigir(abs(d.spn_azimut.value() - 57.5) < 1e-6, "la dirección trazada no entró")
            if nombre.startswith("agronomía"):
                self._clima_de_cropwat(d)
            d.close()
            d.deleteLater()
            hechos.append(nombre)
        return ", ".join(hechos)

    @staticmethod
    def _clima_de_cropwat(d):
        """Pega una tabla como la de CROPWAT y cambia la unidad del viento."""
        meses = ("January", "February", "March", "April", "May", "June", "July",
                 "August", "September", "October", "November", "December")
        filas = ["Month\tMin Temp\tMax Temp\tHumidity\tWind\tSun\tRad\tETo",
                 "\t°C\t°C\t%\tkm/day\thours\tMJ/m²/day\tmm/day"]
        filas += [f"{m}\t18.0\t29.0\t80\t173\t5.0\t17.0\t3.5" for m in meses]
        filas.append("Average\t18.0\t29.0\t80\t173\t5.0\t17.0\t3.5")
        tabla = d.pegar_clima("\n".join(filas))
        _exigir(tabla is not None and tabla.meses == 12, "no se leyeron los doce meses")
        _exigir(d._metodo() == "penman", "no pasó a Penman-Monteith")
        _exigir(abs(d.viento_ms(0) - 173 / 86.4) < 1e-3, "el viento no se convirtió de km/día")
        d.cmb_viento.setCurrentIndex(d.cmb_viento.findData("m/s"))
        _exigir(abs(d._celda(0, "Viento") - 2.0) < 0.01, "cambiar la unidad no convirtió")

    def herramientas(self):
        if self.iface is None:
            return "omitido: sin la interfaz de QGIS"
        from .gui.herramientas import (
            HerramientaLineaReferencia,
            HerramientaSector,
            HerramientaSenalar,
            HerramientaTuberia,
        )

        canvas = self.iface.mapCanvas()
        anterior = canvas.mapTool()
        creadas = [
            HerramientaSector(canvas, lambda c: None),
            HerramientaTuberia(canvas, lambda: None, lambda c: None),
            HerramientaSenalar(canvas, lambda x, y: None, "prueba"),
            HerramientaLineaReferencia(canvas, lambda c: None),
        ]
        soltadas = []
        # la dirección trazada para el diseño vuelve a abrir la ventana si se
        # cambia de herramienta a medio trazo: eso cuelga de esta señal
        creadas[-1].deactivated.connect(lambda: soltadas.append(True))
        for h in creadas:
            canvas.setMapTool(h)
            canvas.unsetMapTool(h)
        if anterior is not None:
            canvas.setMapTool(anterior)
        _exigir(soltadas, "la herramienta no avisó al soltarse")
        return f"{len(creadas)} herramientas"

    def enganche(self):
        from .gis.enganche import Enganche

        e = Enganche()
        avisos = e.activar([self.nodos, self.tramos], 12.0, centros=True)
        e.restaurar()
        _exigir(not avisos, "; ".join(avisos))
        return "activado y restaurado"

    def plano(self):
        from .gis import plano as plano_gis

        nombre = "AGROFT autoprueba"
        plano_gis.crear(nombre, [self.tramos, self.nodos], [self.tramos, self.nodos],
                        "Autoprueba", "AGROFT", red=self.red)
        self.layouts.append(nombre)
        return "composición creada"

    # --- imagen ---------------------------------------------------------------

    def imagenes(self):
        """Dibuja de verdad las ventosas, las purgas, una válvula y una bomba y
        mide la tinta: que estén, con su forma, por encima de las tuberías y
        que acompañen al zoom (0.126.0)."""
        from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

        from .core import ventosas as ven
        from .gis import capas as capas_mod
        from .gis import escala_simbolos as es
        from .gis import prueba_imagen as pi
        from .gis import resultados as res_gis
        from .gis import ventosas as ven_gis

        x0, y0, paso = 500000.0, 8500000.0, 400.0
        clases = (ven.EXPULSORA, ven.COMBINADA, ven.ADMISION_EXPULSION)
        accesorios = [
            ven.Accesorio(ven.VENTOSA, "punto alto de la conducción, con cambio de pendiente",
                          x0 + i * paso, y0, 100.0, f"T{i}", 10.0 * i, "DN 80", True, clase)
            for i, clase in enumerate(clases)]
        accesorios.append(ven.Accesorio(ven.PURGA, "punto bajo", x0 + 3 * paso, y0, 90.0,
                                        "T3", 30.0, "DN 50"))
        capa = ven_gis.capa(ven.ResultadoVentosas(accesorios=accesorios), 32718)
        _exigir(capa is not None and capa.isValid(), "no se creó la capa de ventosas")
        # la capa llegó a publicarse vacía (0.120.0 a 0.120.3): un nombre no cabía en su campo
        _exigir(capa.featureCount() == len(accesorios),
                f"la capa de ventosas tiene {capa.featureCount()} de {len(accesorios)} entidades")
        self._capas_imagen = [capa]

        ancho, alto, r = 240, 240, 60
        zona = pi.alrededor(ancho, alto, r)
        ref = es.ESCALA_REFERENCIA
        tintas, negros = {}, {}
        for i, clase in enumerate(clases):
            img = pi.dibujar([capa], (x0 + i * paso, y0), ref, ancho, alto)
            tintas[clase], negros[clase] = pi.tinta(img, zona), pi.oscuros(img, zona)
            _exigir(tintas[clase] > 20, f"la ventosa {clase} no se dibuja ({tintas[clase]} px)")
            # el círculo va sobre el vástago: lo dibujado queda del punto hacia arriba
            c = pi.caja(img)
            _exigir(c is not None and (c[1] + c[3]) / 2.0 < alto / 2.0,
                    f"la ventosa {clase} no queda sobre su punto ({c})")
        _exigir(negros[ven.EXPULSORA] < negros[ven.COMBINADA] < negros[ven.ADMISION_EXPULSION],
                f"el relleno no distingue las tres ventosas ({negros})")
        img = pi.dibujar([capa], (x0 + 3 * paso, y0), ref, ancho, alto)
        naranja = pi.tinta_de(img, (0xb4, 0x48, 0x0f), zona, 60)
        _exigir(naranja > 15, f"la purga no se dibuja con su color ({naranja} px)")
        c = pi.caja(img)
        _exigir(c is not None and (c[1] + c[3]) / 2.0 > alto / 2.0,
                f"la purga no cuelga de su punto ({c})")

        # con el zoom: más grande de cerca, más chica de lejos, sin desaparecer
        # una sola, para que de lejos no entren las vecinas en la imagen
        sola = ven_gis.capa(ven.ResultadoVentosas(accesorios=[accesorios[2]]), 32718)
        self._capas_imagen.append(sola)
        centro = (x0 + 2 * paso, y0)
        por_escala = {e: pi.tinta(pi.dibujar([sola], centro, e, ancho, alto), zona)
                      for e in (ref / 8.0, ref, ref * 8.0)}
        cerca, media, lejos = (por_escala[e] for e in sorted(por_escala))
        _exigir(cerca > media > lejos > 5,
                f"la ventosa no acompaña al zoom ({por_escala})")

        # válvula y bomba: su marcador, encima de una tubería que se dibuja después
        tramos = capas_mod.crear_capa_memoria(capas_mod.CAPA_TRAMOS, "LineString", 32718)
        nuevas = []
        for k, (tipo, v) in enumerate((("valvula", 1.0), ("bomba", 0.0))):
            cx = x0 + k * 2000.0
            f = QgsFeature(tramos.fields())
            f.setGeometry(QgsGeometry.fromPolylineXY(
                [QgsPointXY(cx - 4.0, y0 + 3000.0), QgsPointXY(cx + 4.0, y0 + 3000.0)]))
            f["tipo"], f["v_ms"] = tipo, v
            nuevas.append(f)
            g = QgsFeature(tramos.fields())            # la tubería que la cruza, después
            g.setGeometry(QgsGeometry.fromPolylineXY(
                [QgsPointXY(cx, y0 + 2800.0), QgsPointXY(cx, y0 + 3200.0)]))
            g["tipo"], g["v_ms"] = "tuberia", 1.2
            nuevas.append(g)
        tramos.dataProvider().addFeatures(nuevas)
        tramos.updateExtents()
        res_gis.estilo_velocidades(tramos)
        self._capas_imagen.append(tramos)
        detalle = []
        for k, tipo in enumerate(("valvula", "bomba")):
            centro = (x0 + k * 2000.0, y0 + 3000.0)
            # el marcador es de trazo oscuro; la tubería que lo cruza, de color
            # claro: si quedara debajo, en el centro no habría píxeles oscuros
            n = {e: pi.oscuros(pi.dibujar([tramos], centro, e, ancho, alto),
                               pi.alrededor(ancho, alto, 30), 110)
                 for e in (ref / 8.0, ref)}
            _exigir(n[ref] > 10,
                    f"el marcador de la {tipo} no se ve sobre la tubería ({n[ref]} px)")
            _exigir(n[ref / 8.0] > n[ref],
                    f"el marcador de la {tipo} no acompaña al zoom ({n})")
            detalle.append(f"{tipo} {n[ref]} px")
        return (f"ventosas {tintas[ven.EXPULSORA]}/{tintas[ven.COMBINADA]}/"
                f"{tintas[ven.ADMISION_EXPULSION]} px, purga {naranja} px, zoom "
                f"{cerca}>{media}>{lejos}, " + ", ".join(detalle))

    # --- limpiar --------------------------------------------------------------

    def limpiar(self):
        from qgis.core import QgsProject

        proyecto = QgsProject.instance()
        gestor = proyecto.layoutManager()
        for nombre in self.layouts:
            lay = gestor.layoutByName(nombre)
            if lay is not None:
                gestor.removeLayout(lay)
        capas = [c for c in (self.nodos, self.tramos, self.sectores,
                             getattr(self, "_masiva", None)) if c is not None]
        self._capas_imagen = []            # en memoria y fuera del proyecto: se sueltan
        for c in capas:
            try:
                if c.isEditable():
                    c.rollBack()
            except RuntimeError:
                pass
        self.enlace.olvidar()
        ids = [c.id() for c in capas]
        self.nodos = self.tramos = self.sectores = self._masiva = None
        proyecto.removeMapLayers(ids)
        shutil.rmtree(self.carpeta, ignore_errors=True)   # Windows puede tenerlo abierto
        if self._sucio is not None:
            # la autoprueba no cuenta como un cambio del proyecto del usuario
            proyecto.setDirty(self._sucio)
