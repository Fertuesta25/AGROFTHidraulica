"""Dibujar sectores siguiendo bordes, copiarlos de otra capa y ordenarlos.

    python3 tests/test_sectores_orden.py

El orden es Python puro. La herramienta de dibujo y las acciones, sobre PyQt
real con el entorno simulado de `test_ciclo_vida`. Copiar, ordenar la capa,
quitar solapes y enganchar a una capa en otro SRC se comprueban con QGIS real
en `tests/qgis_real/comprobar_sectores.py`.
"""

from __future__ import annotations

import os
import random
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import geometria as geo           # noqa: E402
from agroft_hidraulica.core import orden_sectores as o        # noqa: E402
from agroft_hidraulica.core import turnos as T                # noqa: E402


def rejilla(filas=3, columnas=4, girar=0.0, ruido=3.0):
    import math

    random.seed(7)
    piezas = []
    a = math.radians(girar)
    for f in range(filas):
        for c in range(columnas):
            x, y = c * 100.0 + random.uniform(-ruido, ruido), -f * 80.0 + random.uniform(-ruido, ruido)
            xr, yr = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
            piezas.append(o.Pieza(f"f{f}c{c}", xr, yr, 90.0, 70.0))
    random.shuffle(piezas)
    return piezas


class TestOrden(unittest.TestCase):

    def test_filas_de_norte_a_sur(self):
        self.assertEqual(o.ordenar(rejilla(), o.NORTE_SUR)[:5],
                         ["f0c0", "f0c1", "f0c2", "f0c3", "f1c0"])

    def test_serpentina(self):
        orden = o.ordenar(rejilla(), o.SERPENTINA)
        self.assertEqual(orden[3:8], ["f0c3", "f1c3", "f1c2", "f1c1", "f1c0"])

    def test_columnas(self):
        self.assertEqual(o.ordenar(rejilla(), o.OESTE_ESTE)[:4], ["f0c0", "f1c0", "f2c0", "f0c1"])

    def test_filas_giradas(self):
        """Con las calles a 30°, las filas se leen a 30° y no de este a oeste."""
        piezas = rejilla(girar=30.0)
        self.assertEqual(o.ordenar(piezas, o.NORTE_SUR, angulo=30.0)[:4],
                         ["f0c0", "f0c1", "f0c2", "f0c3"])
        self.assertNotEqual(o.ordenar(piezas, o.NORTE_SUR)[:4],
                            ["f0c0", "f0c1", "f0c2", "f0c3"])

    def test_distancia_y_al_reves(self):
        piezas = rejilla()
        cerca = o.ordenar(piezas, o.DISTANCIA, origen=(300.0, -160.0))
        self.assertEqual(cerca[0], "f2c3")
        self.assertEqual(o.ordenar(piezas, o.DISTANCIA, True, origen=(300.0, -160.0)),
                         list(reversed(cerca)))

    def test_por_campo_natural_y_vacios_al_final(self):
        piezas = [o.Pieza(i, 0, 0, valor=v) for i, v in enumerate(["L10", "L2", None, "L1", "", "3"])]
        self.assertEqual(o.ordenar(piezas, o.CAMPO), [5, 3, 1, 0, 2, 4])
        self.assertEqual(o.ordenar(piezas, o.CAMPO, True)[-2:], [2, 4])
        self.assertEqual(o.ordenar(piezas, o.CAMPO, True)[0], 0)

    def test_como_en_la_capa(self):
        piezas = rejilla()
        self.assertEqual(o.ordenar(piezas, o.CAPA), [p.clave for p in piezas])

    def test_nombres(self):
        self.assertEqual(o.nombres(3), ["S1", "S2", "S3"])
        self.assertEqual(o.nombres(12, "L")[:2], ["L01", "L02"])
        self.assertEqual(o.nombres(2, inicio=9), ["S09", "S10"])

    def test_turnos_seguidos(self):
        self.assertEqual(o.en_orden_consecutivo([4, 4, 3, 3, 3, 3], 10), [[0, 1], [2, 3], [4, 5]])
        self.assertEqual(o.en_orden_consecutivo([4, 4, 3, 3, 3, 3], turnos=2),
                         [[0, 1, 2], [3, 4, 5]])
        self.assertEqual(o.en_orden_consecutivo([15, 2], 10), [[0], [1]])

    def test_turnos_seguidos_es_el_optimo(self):
        """La partición lineal da el menor pico posible, contra la fuerza bruta."""
        from itertools import combinations

        random.seed(3)
        for _ in range(30):
            q = [random.uniform(1, 10) for _ in range(7)]
            k = random.randint(1, 4)
            grupos = o.en_orden_consecutivo(q, turnos=k)
            pico = max(sum(q[i] for i in g) for g in grupos)
            mejor = min(
                max(sum(q[a:b]) for a, b in zip((0,) + c, c + (len(q),)))
                for c in combinations(range(1, len(q)), k - 1)
            )
            self.assertAlmostEqual(pico, mejor)

    def test_el_plan_sigue_el_orden(self):
        s = [T.SectorRiego(f"S{i:02d}", caudal_ls=q, tiempo_h=2)
             for i, q in enumerate([4, 4, 3, 3, 3, 3], 1)]
        plan = T.planificar(s, caudal_max=10, jornada=20, en_orden=True)
        self.assertEqual([t.sectores for t in plan.turnos],
                         [["S01", "S02"], ["S03", "S04"], ["S05", "S06"]])


class TestCaminoPorElBorde(unittest.TestCase):

    CUADRO = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]

    def test_por_el_lado_corto(self):
        s = lambda p: geo.abscisa_en(self.CUADRO, p)   # noqa: E731
        self.assertEqual(geo.camino_por_anillo(self.CUADRO, s((5, 0)), s((10, 5))), [(10, 0)])
        self.assertEqual(geo.camino_por_anillo(self.CUADRO, s((5, 0)), s((0, 5))), [(0, 0)])
        self.assertEqual(geo.camino_por_anillo(self.CUADRO, s((0, 5)), s((5, 0))), [(0, 0)])
        self.assertEqual(geo.camino_por_anillo(self.CUADRO, s((2, 0)), s((8, 10))),
                         [(10, 0), (10, 10)])

    def test_linea_abierta_en_los_dos_sentidos(self):
        linea = [(0, 0), (1, 1), (2, 0), (3, 1)]
        self.assertEqual(geo.camino_por_anillo(linea, 0.2, 4.0), [(1, 1), (2, 0)])
        self.assertEqual(geo.camino_por_anillo(linea, 4.0, 0.2), [(2, 0), (1, 1)])

    @unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
    def test_enganche_lleva_anillo_y_abscisa(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cv._preparar_entorno()
        from agroft_hidraulica.gis.enganche import EngancheLocal

        local = EngancheLocal()
        local.lineas = [("sectores", list(self.CUADRO))]
        a = local.enganchar(10.05, 4.0, 0.5)
        b = local.enganchar(4.0, 10.1, 0.5)
        self.assertEqual((a.anillo, b.anillo), (0, 0))
        self.assertAlmostEqual(a.s, 14.0)
        self.assertEqual(local.camino(a, b), [(10, 10)])
        self.assertEqual(local.camino(a, None), [])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestInterfaz(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.Proyecto.instance().entradas.clear()
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.panel = self.plugin.panel

    def tearDown(self):
        self.plugin.unload()

    def _herramienta(self, seguir=True):
        from agroft_hidraulica.gis.enganche import EngancheLocal
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        capturas = []
        h = HerramientaSector(self.plugin.canvas, capturas.append)
        local = EngancheLocal()
        # el sector vecino: un cuadro de 100 m con un vértice en la esquina NE
        local.lineas = [("sectores", [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)])]
        h.enganche_local = local
        h.seguir_borde = seguir
        h.canvas.mapUnitsPerPixel = lambda: 0.1
        return h, capturas

    def _clic(self, h, x, y, boton="izquierdo"):
        from agroft_hidraulica.compat import BOTON_DERECHO, BOTON_IZQUIERDO
        from dobles_qgis import PuntoXY

        valor = BOTON_IZQUIERDO if boton == "izquierdo" else BOTON_DERECHO

        class Evento:
            def pos(self):
                return None

            def button(self):
                return valor

        h.toMapCoordinates = lambda _p: PuntoXY(x, y)
        h.canvasReleaseEvent(Evento())

    def test_dos_clics_en_el_borde_copian_la_esquina(self):
        h, capturas = self._herramienta()
        self._clic(h, 100.3, 40.0)        # borde este del vecino
        self._clic(h, 60.0, 100.2)        # borde norte: la esquina va en medio
        self._clic(h, 60.0, 160.0)
        self._clic(h, 160.0, 160.0)
        self._clic(h, 0, 0, "derecho")
        self.assertEqual(capturas[0][:3], [(100.0, 40.0), (100.0, 100.0), (60.0, 100.0)])

    def test_sin_seguir_no_copia(self):
        h, capturas = self._herramienta(seguir=False)
        for x, y in ((100.3, 40.0), (60.0, 100.2), (60.0, 160.0)):
            self._clic(h, x, y)
        self._clic(h, 0, 0, "derecho")
        self.assertEqual(len(capturas[0]), 3)

    def test_el_cierre_tambien_sigue_el_borde(self):
        h, capturas = self._herramienta()
        self._clic(h, 100.3, 40.0)        # este
        self._clic(h, 160.0, 40.0)
        self._clic(h, 160.0, 160.0)
        self._clic(h, 60.0, 100.2)        # norte: al cerrar se vuelve por la esquina
        self._clic(h, 0, 0, "derecho")
        self.assertEqual(capturas[0][-1], (100.0, 100.0))

    def _mover(self, h, x, y):
        from dobles_qgis import PuntoXY

        class Evento:
            def pos(self):
                return None

        h.toMapCoordinates = lambda _p: PuntoXY(x, y)
        h.canvasMoveEvent(Evento())

    def _teclear(self, h, texto):
        from agroft_hidraulica.gui.herramientas import TECLA_ENTER

        for t in texto:
            class Tecla:
                def text(self, t=t):
                    return "" if t == "\n" else t

                def key(self, t=t):
                    return TECLA_ENTER if t == "\n" else 0

            h.keyPressEvent(Tecla())

    def test_lados_de_longitud_fija(self):
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        capturas = []
        h = HerramientaSector(self.plugin.canvas, capturas.append,
                              obtener_longitud=lambda: 50.0)
        h.canvas.mapUnitsPerPixel = lambda: 0.1
        self._clic(h, 200, 200)
        self._clic(h, 230, 200)
        self._clic(h, 250, 290)
        self._clic(h, 0, 0, "derecho")
        pts = capturas[0]
        self.assertEqual(pts[0], (200, 200))
        self.assertAlmostEqual(geo.distancia(pts[0], pts[1]), 50.0, places=6)
        self.assertAlmostEqual(geo.distancia(pts[1], pts[2]), 50.0, places=6)

    def test_azimut_cada_15_grados_sin_mayusculas(self):
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        capturas = []
        h = HerramientaSector(self.plugin.canvas, capturas.append,
                              obtener_azimut=lambda: (True, 15.0))
        h.canvas.mapUnitsPerPixel = lambda: 0.1
        self._clic(h, 200, 200)
        self._clic(h, 300, 210)            # azimut 84.3° → 90°
        self._clic(h, 330, 290)            # desde (≈300.5, 200): 20.6° → 15°
        self._clic(h, 0, 0, "derecho")
        p0, p1, p2 = capturas[0]
        self.assertAlmostEqual(p1[1], 200.0, places=6)
        self.assertAlmostEqual(geo.azimut_norte(p1, p2), 15.0, places=6)
        self.assertIn("múltiplos de 15°", h.nota_restriccion())

    def test_sin_ajuste_la_direccion_es_libre(self):
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        capturas = []
        h = HerramientaSector(self.plugin.canvas, capturas.append,
                              obtener_azimut=lambda: (False, 15.0))
        h.canvas.mapUnitsPerPixel = lambda: 0.1
        for x, y in ((200, 200), (300, 210), (330, 290)):
            self._clic(h, x, y)
        self._clic(h, 0, 0, "derecho")
        self.assertEqual(capturas[0][1], (300, 210))

    def test_teclear_la_medida_del_lado(self):
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        capturas = []
        h = HerramientaSector(self.plugin.canvas, capturas.append,
                              obtener_azimut=lambda: (True, 15.0))
        h.canvas.mapUnitsPerPixel = lambda: 0.1
        self._clic(h, 200, 200)
        self._mover(h, 260, 203)
        self._teclear(h, "40\n")
        self.assertEqual(len(h.puntos), 2)
        self.assertAlmostEqual(h.puntos[1].x(), 240.0, places=6)
        self.assertAlmostEqual(h.puntos[1].y(), 200.0, places=6)
        self.assertEqual(h._enganches[-1], None)
        self.assertEqual(len(h._enganches), 2)

    def test_un_lado_ajustado_no_sigue_el_borde(self):
        """Si el ajuste movió el vértice, ya no está sobre el borde enganchado."""
        h, capturas = self._herramienta()
        h._obtener_longitud = lambda: 30.0
        self._clic(h, 100.3, 40.0)        # borde este, enganchado
        self._clic(h, 60.0, 100.2)        # a 30 m: ya no cae en el borde norte
        self._clic(h, 160.0, 160.0)
        self._clic(h, 0, 0, "derecho")
        self.assertEqual(len(capturas[0]), 3)

    def test_panel_lado_y_azimut(self):
        p = self.panel
        self.assertEqual(p.longitud_lado_sector(), 0.0)
        self.assertEqual(p.azimut_sector(), (False, 15.0))
        p.chk_azimut_sector.setChecked(True)
        p.spn_lado_sector.setValue(25.0)
        self.assertEqual(p.azimut_sector(), (True, 15.0))
        self.assertEqual(p.longitud_lado_sector(), 25.0)
        controles = p.estado()["controles"]
        for k in ("lado_sector", "azimut_sector", "paso_azimut_sector"):
            self.assertIn(k, controles)
        op = self.plugin._opciones_sector()
        self.assertEqual(op["obtener_longitud"](), 25.0)

    def test_panel_del_sector(self):
        p = self.panel
        self.assertIn("g_dibujo_sector", p.PAGINAS["sector"])
        self.assertTrue(p.seguir_borde())
        self.assertTrue(p.sin_solapes())
        self.assertIsNone(p.capa_referencia_sector())
        estado = p.estado()["controles"]
        self.assertIn("sector_seguir_borde", estado)

    def test_el_panel_pasa_seguir_borde_a_la_herramienta(self):
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        h = HerramientaSector(self.plugin.canvas, lambda c: None)
        self.panel.chk_seguir_borde.setChecked(False)
        self.plugin._refrescar_enganche_local(h)
        self.assertFalse(h.seguir_borde)

    def test_las_capas_del_cultivo_enganchan(self):
        """Líneas y plantas del cultivo: entran en el enganche, leídas por zona."""
        from agroft_hidraulica.gis import capas as capas_mod

        class Capa:
            def __init__(self, nombre):
                self._n = nombre

            def name(self):
                return self._n

        lineas, plantas, otra = (Capa(capas_mod.CAPA_LINEAS_SIEMBRA),
                                 Capa(capas_mod.CAPA_PLANTAS), Capa("curvas"))
        proyecto = self.Proyecto.instance()
        original = proyecto.mapLayers
        proyecto.mapLayers = lambda: {"a": lineas, "b": plantas, "c": otra}
        llamadas = []
        self.plugin.enganche_local.refrescar = (
            lambda capas, extras=(), extension=None, crs=None: llamadas.append(list(extras)))
        try:
            self.assertEqual(self.plugin._capas_de_siembra(), [lineas, plantas])
            self.plugin._refrescar_enganche_local()
            self.assertEqual(llamadas[-1], [lineas, plantas])
            # al mover el mapa con una herramienta activa se vuelven a leer
            self.plugin.herramienta = type("H", (), {})()
            self.plugin._al_mover_el_mapa()
            self.assertEqual(len(llamadas), 2)
            self.plugin.herramienta = None
            self.panel.chk_enganche_siembra.setChecked(False)
            self.assertEqual(self.plugin._capas_de_siembra(), [])
        finally:
            proyecto.mapLayers = original
        self.assertIn("enganche_siembra", self.panel.estado()["controles"])

    def test_enganche_al_centro_de_los_segmentos(self):
        """La opción del panel llega al enganche propio y al de QGIS."""
        self.assertTrue(self.panel.enganche_a_centros())
        self.plugin._refrescar_enganche_local()
        self.assertTrue(self.plugin.enganche_local.centros)
        self.panel.chk_enganche_centros.setChecked(False)
        self.plugin._refrescar_enganche_local()
        self.assertFalse(self.plugin.enganche_local.centros)
        self.assertIn("enganche_centros", self.panel.estado()["controles"])
        self.panel.chk_enganche_centros.setChecked(True)

    def test_la_cabecera_busca_la_red(self):
        """El primer punto del portalateral se pasa a `nodo_para_conectar`."""
        from agroft_hidraulica.gis import topologia as topo
        from agroft_hidraulica.gis.topologia import ResultadoTopologia

        vistos = []

        def falso(_n, _t, punto, tol, tipo_nodo="hidrante"):
            vistos.append((punto, tol))
            r = ResultadoTopologia(ok=True, ids=["N9", "T1", "T2"])
            r.mensajes.append("partido")
            return r

        original = topo.nodo_para_conectar
        topo.nodo_para_conectar = falso
        try:
            nid, mensajes = self.plugin._cabecera_en_la_red((3.0, 4.0))
        finally:
            topo.nodo_para_conectar = original
        self.assertEqual((nid, mensajes), ("N9", ["partido"]))
        self.assertEqual(vistos[0][0], (3.0, 4.0))
        self.assertGreater(vistos[0][1], 0)

    def test_sector_con_lineas_y_plantas(self):
        """Dibujar el sector y sembrarlo: la dirección es la del primer lado."""
        from agroft_hidraulica.gui.herramientas import HerramientaSector

        class F:
            def __init__(self, sid):
                self.sid = sid

            def __getitem__(self, k):
                return self.sid

        class Capa:
            def getFeatures(self):
                return [F("S1"), F("S2")]

            def crs(self):
                return None

        capa = Capa()
        self.plugin._buscar_capa_sectores = lambda: capa
        self.plugin.despachar("sector_siembra")
        self.assertIsInstance(self.plugin.herramienta, HerramientaSector)
        self.assertIn("g_dibujo_sector", self.panel.PAGINAS["sector_siembra"])

        llamadas = {}
        self.plugin._crear_sector = lambda coords: llamadas.setdefault("crear", coords) and "S2"
        self.plugin._sembrar_en = lambda c, ref, ida, f: llamadas.update(ref=ref, f=f.sid)
        anillo = [(0.0, 0.0), (0.0, 0.0), (100.0, 0.0), (100.0, 50.0), (0.0, 50.0)]
        self.plugin._sector_y_siembra(anillo)
        self.assertEqual(llamadas["ref"], [(0.0, 0.0), (100.0, 0.0)])
        self.assertEqual(llamadas["f"], "S2")

        llamadas.clear()
        self.plugin._crear_sector = lambda coords: None      # no se guardó: no se siembra
        self.plugin._sector_y_siembra(anillo)
        self.assertNotIn("ref", llamadas)

    def test_laterales_por_linea_en_el_panel(self):
        p = self.panel
        self.assertFalse(p.spn_entre_laterales.isEnabled())
        p.spn_lat_por_linea.setValue(3)
        p.spn_entre_laterales.setValue(1.5)
        self.assertTrue(p.spn_entre_laterales.isEnabled())
        cfg = p.config_portalateral()
        self.assertEqual((cfg.laterales_por_linea, cfg.entre_laterales), (3, 1.5))
        estado = p.estado()["controles"]
        self.assertEqual(estado["porta_laterales_por_linea"], 3)

    def test_copiar_y_ordenar_llaman_a_la_capa(self):
        from agroft_hidraulica.gis import sectores as sectores_mod
        from agroft_hidraulica.gui import dialogo_sectores as dlg

        llamadas = {}

        class Capa:
            def __init__(self, nombre):
                self._n = nombre

            def name(self):
                return self._n

            def featureCount(self):
                return 3

            def fields(self):
                return []

            def crs(self):
                return None

            def selectedFeatureCount(self):
                return 0

            def selectedFeatureIds(self):
                return []

        destino, origen = Capa("riego_sectores"), Capa("lotes")
        self.plugin._buscar_capa_sectores = lambda: destino
        self.plugin._capas_de_poligonos = lambda: [origen]

        class Copiar:
            def __init__(self, padre, capas, n):
                llamadas["capas"] = capas

            def exec(self):
                return True

            def opciones(self):
                return {"capa": origen, "solo_seleccion": False, "campo_nombre": "nom",
                        "campo_cultivo": "", "prefijo": "L", "retiro": 0.0,
                        "separar_partes": True, "reemplazar": False, "modo": o.CAMPO,
                        "campo_orden": "lote", "descendente": False, "angulo": 0.0}

        class Ordenar:
            def __init__(self, *a):
                pass

            def exec(self):
                return True

            def opciones(self):
                return {"modo": o.SERPENTINA, "campo": "", "descendente": False,
                        "angulo": 15.0, "renombrar": True, "prefijo": "S", "inicio": 1,
                        "cambiar_id": True, "solo_seleccion": False}

        originales = (dlg.DialogoCopiarSectores, dlg.DialogoOrdenarSectores,
                      sectores_mod.copiar_de, sectores_mod.ordenar_capa)
        dlg.DialogoCopiarSectores, dlg.DialogoOrdenarSectores = Copiar, Ordenar
        sectores_mod.copiar_de = lambda *a: llamadas.setdefault("copiar", a) and (4, ["ok"])
        sectores_mod.ordenar_capa = lambda *a: llamadas.setdefault("ordenar", a) and ([1], ["ok"])
        try:
            self.plugin.despachar("copiar_sectores")
            self.plugin.despachar("ordenar_sectores")
        finally:
            (dlg.DialogoCopiarSectores, dlg.DialogoOrdenarSectores,
             sectores_mod.copiar_de, sectores_mod.ordenar_capa) = originales
        self.assertEqual(llamadas["capas"], [origen])
        a = llamadas["copiar"]
        self.assertEqual((a[0], a[1], a[3], a[5], a[6], a[10]),
                         (origen, destino, "nom", o.CAMPO, "lote", "L"))
        b = llamadas["ordenar"]
        self.assertEqual((b[0], b[1], b[4], b[6], b[9]), (destino, o.SERPENTINA, 15.0, True, True))

    def test_dialogos(self):
        from agroft_hidraulica.gui.dialogo_sectores import (
            DialogoCopiarSectores,
            DialogoOrdenarSectores,
        )

        d = DialogoOrdenarSectores(None, ["id", "nombre", "orden", "lote"], 5)
        self.assertEqual(d.orden.cmb_campo.currentText(), "orden")
        self.assertFalse(d.orden.cmb_campo.isEnabled())       # modo por posición
        d.orden.cmb_modo.setCurrentIndex(d.orden.cmb_modo.findData(o.CAMPO))
        self.assertTrue(d.orden.cmb_campo.isEnabled())
        self.assertEqual(d.opciones()["campo"], "orden")
        d.chk_renombrar.setChecked(False)
        self.assertFalse(d.opciones()["cambiar_id"])

        class Campo:
            def __init__(self, n):
                self._n = n

            def name(self):
                return self._n

        class Capa:
            def name(self):
                return "lotes"

            def fields(self):
                return [Campo("LOTE_NUM"), Campo("Nombre"), Campo("cultivo")]

            def featureCount(self):
                return 8

            def selectedFeatureCount(self):
                return 0

        c = DialogoCopiarSectores(None, [Capa()], hay_sectores=2)
        op = c.opciones()
        self.assertEqual(op["campo_nombre"], "Nombre")
        self.assertEqual(op["campo_cultivo"], "cultivo")
        self.assertFalse(op["reemplazar"])
        self.assertIn("8 polígono", c.lbl_info.text())
        self.assertFalse(c.chk_seleccion.isEnabled())

    def test_turnos_en_orden_desde_el_dialogo(self):
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        s = [T.SectorRiego(f"S{i:02d}", caudal_ls=q, tiempo_h=2)
             for i, q in enumerate([4, 4, 3, 3, 3, 3], 1)]
        d = DialogoTurnos(None, s, caudal_max=10.0, jornada=20.0)
        d.chk_en_orden.setChecked(True)
        d.repartir()
        self.assertEqual([t.sectores for t in d.plan.turnos][0], ["S01", "S02"])


if __name__ == "__main__":
    unittest.main()
