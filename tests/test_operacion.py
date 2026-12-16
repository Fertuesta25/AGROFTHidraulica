"""Turnos en el ciclo, lavado de laterales, cabezal, reguladoras, plano, MDE.

    python3 tests/test_operacion.py

Lo de core sin Qt; las acciones del plugin, los diálogos y lo que se guarda
en el proyecto, sobre PyQt real con el entorno simulado de `test_ciclo_vida`.
La composición de impresión y el MDE por bloques se contrastaron además con
QGIS 3.34 real (ver docs/desarrollo.md); aquí se prueban sus piezas.
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import unittest
from dataclasses import replace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import adt as adt_mod             # noqa: E402
from agroft_hidraulica.core import cabezal as cab             # noqa: E402
from agroft_hidraulica.core import hidraulica as hyd          # noqa: E402
from agroft_hidraulica.core import lavado                     # noqa: E402
from agroft_hidraulica.core import memoria as memoria_mod     # noqa: E402
from agroft_hidraulica.core import plano                      # noqa: E402
from agroft_hidraulica.core import reguladoras as reg         # noqa: E402
from agroft_hidraulica.core import solver                     # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod      # noqa: E402
from agroft_hidraulica.core import turnos as T                # noqa: E402
from agroft_hidraulica.core.red import ModoEmisor, TipoTramo, TipoValvula  # noqa: E402
from agroft_hidraulica.tests.test_subunidades_costos import (  # noqa: E402
    AC,
    NC,
    conduccion,
    subunidad,
)
from agroft_hidraulica.tests.test_lateral_equivalente import (  # noqa: E402
    detallado,
    equivalente,
)


def sectores(n=6, q=10.0, h=3.0):
    return [T.SectorRiego(f"S{i}", area_ha=2.0, caudal_ls=q, tiempo_h=h) for i in range(1, n + 1)]


# ---------------------------------------------------------------------------
# turnos en el ciclo de riego
# ---------------------------------------------------------------------------


class TestTurnosEnElCiclo(unittest.TestCase):

    def test_un_dia_como_antes(self):
        plan = T.planificar(sectores(), caudal_max=20.0, jornada=20.0)
        self.assertEqual(len(plan.turnos), 3)
        self.assertEqual({t.dia for t in plan.turnos}, {1})
        self.assertAlmostEqual(plan.horas_ocupadas, 9.0)
        self.assertTrue(plan.cabe)

    def test_lo_que_no_cabe_pasa_al_dia_siguiente(self):
        plan = T.planificar(sectores(), caudal_max=10.0, jornada=8.0, dias=3)
        self.assertEqual(len(plan.turnos), 6)
        self.assertEqual([t.dia for t in plan.turnos], [1, 1, 2, 2, 3, 3])
        self.assertEqual(plan.dias_usados, 3)
        self.assertAlmostEqual(plan.horas_ocupadas, 6.0)
        self.assertTrue(plan.cabe, plan.alertas)
        self.assertEqual(plan.turnos[2].inicio_h, 5.0)        # arranca a la hora del día 2
        self.assertIn("día 2", plan.filas()[2][5])
        self.assertIn("3 de los 3 días", plan.resumen())

    def test_si_no_cabe_dice_con_que_caudal_cabria(self):
        plan = T.planificar(sectores(), caudal_max=10.0, jornada=8.0, dias=1)
        self.assertFalse(plan.cabe)
        self.assertEqual(plan.sugerencia, (2, 30.0))
        self.assertTrue(any("Cabría en 2 turno(s) si hubiera 30.00 L/s" in a
                            for a in plan.alertas), plan.alertas)

    def test_ni_todo_junto(self):
        plan = T.planificar(sectores(h=10.0), jornada=8.0)
        self.assertIsNone(plan.sugerencia)
        self.assertTrue(any("Ni regando todo junto" in a for a in plan.alertas))

    def test_cabe_con_respeta_el_tiempo_de_cambio(self):
        k, q = T.cabe_con(sectores(n=4, h=2.0), jornada=8.0, tiempo_cambio=1.0)
        self.assertEqual((k, q), (3, 20.0))      # 4 turnos: 8 h + 3 h de cambios
        k, q = T.cabe_con(sectores(n=4, h=2.0), jornada=8.0)
        self.assertEqual((k, q), (4, 10.0))

    def test_sobran_horas_lo_dice(self):
        plan = T.planificar(sectores(n=2), caudal_max=20.0, jornada=20.0)
        self.assertTrue(any("Sobran" in m for m in plan.mensajes))
        # un sector por turno: no hay más turnos que hacer, no se sugiere
        plan = T.planificar(sectores(n=2), caudal_max=10.0, jornada=20.0)
        self.assertFalse(any("Sobran" in m for m in plan.mensajes))


# ---------------------------------------------------------------------------
# lavado de laterales
# ---------------------------------------------------------------------------


class TestLavado(unittest.TestCase):

    def test_a_mano_un_lateral_corto(self):
        """Un tramo, un emisor al final: Q = q_l + q_e en todo el largo."""
        red = subunidad(NC, n_lat=1, n_em=1, carga=115.0, modo=ModoEmisor.DEMANDA_FIJA)
        red.parametros.incluir_perdidas_locales = False
        red.parametros.metodo_perdida = "HW"       # la cuenta a mano es con HW
        solver.resolver(red)
        res = lavado.analizar(red)
        lat = res.subunidades[0].laterales[0]
        t = red.tramos["TE0_0"]
        q_l = 0.3 * t.tuberia.area_m2
        hf = hyd.hf(q_l + NC.q_nom_m3s, t.longitud, t.tuberia.di_m, "HW",
                    t.tuberia.c_hw, t.tuberia.rug_mm)
        self.assertAlmostEqual(lat.q_lavado_ls, q_l * 1000)
        self.assertAlmostEqual(lat.presion_necesaria, lavado.PRESION_SALIDA + hf)

    def test_equivalente_y_detallado_coinciden(self):
        valores = []
        for f in (detallado, equivalente):
            red = f(ModoEmisor.DEMANDA_FIJA, 0.0)
            solver.resolver(red)
            valores.append(lavado.analizar(red).subunidades[0].laterales[0].presion_necesaria)
        self.assertAlmostEqual(valores[0], valores[1], delta=0.05)

    def test_cuesta_arriba_pide_mas(self):
        llano = subunidad(n_lat=1, n_em=60, modo=ModoEmisor.DEMANDA_FIJA)
        arriba = subunidad(n_lat=1, n_em=60, pendiente=0.02, modo=ModoEmisor.DEMANDA_FIJA)
        for r in (llano, arriba):
            solver.resolver(r)
        a = lavado.analizar(llano).subunidades[0].laterales[0]
        b = lavado.analizar(arriba).subunidades[0].laterales[0]
        self.assertAlmostEqual(b.presion_necesaria - a.presion_necesaria, b.dz, delta=0.02)

    def test_sin_presion_no_cumple_y_grupos(self):
        red = subunidad(n_em=150, carga=106.0)
        solver.resolver(red)
        red.parametros.v_lavado = 1.0
        res = lavado.analizar(red)
        s = res.subunidades[0]
        self.assertFalse(s.cumple)
        self.assertTrue(any("no alcanza" in m for m in res.mensajes))
        self.assertGreaterEqual(s.grupos, 1)
        self.assertEqual(s.grupos, math.ceil(s.q_lavado_total_ls / s.q_riego_ls - 1e-9))

    def test_velocidad_del_proyecto(self):
        red = subunidad(n_lat=1, n_em=10)
        solver.resolver(red)
        red.parametros.v_lavado = 0.6
        lat = lavado.analizar(red).subunidades[0].laterales[0]
        self.assertAlmostEqual(lat.q_lavado_ls, 0.6 * red.tramos["TE0_9"].tuberia.area_m2 * 1000)

    def test_memoria(self):
        red = subunidad(n_em=40)
        solver.resolver(red)
        html = memoria_mod.componer(memoria_mod.DatosMemoria(red=red, lavado=lavado.analizar(red)))
        self.assertIn("Lavado de laterales", html)


# ---------------------------------------------------------------------------
# cabezal
# ---------------------------------------------------------------------------


class TestCabezal(unittest.TestCase):

    def test_por_defecto_da_la_adt_de_antes(self):
        red = conduccion()
        antes = adt_mod.calcular_adt(red)
        ahora = adt_mod.calcular_adt(red, cabezal=cab.por_defecto())
        self.assertAlmostEqual(antes.adt, ahora.adt)
        self.assertAlmostEqual(ahora.cabezal_lavado, 5.0)
        self.assertTrue(any("recién lavado" in m for m in ahora.mensajes))

    def test_crece_con_el_cuadrado_del_caudal(self):
        e = cab.Equipo("arena", "arena", True, 2.0, 10.0, 3.0)
        self.assertAlmostEqual(e.perdida(20.0), 8.0 + 3.0)
        self.assertAlmostEqual(e.perdida(20.0, sucio=False), 8.0)
        self.assertAlmostEqual(cab.Equipo("x", "x", False, 9.0).perdida(5.0), 0.0)

    def test_venturi_y_bomba_inyectora(self):
        v = cab.Equipo("fertirriego", "f", True, modo=cab.VENTURI, fraccion=0.3)
        self.assertAlmostEqual(v.perdida(10.0, aguas_abajo_m=35.0), 15.0)
        b = cab.Equipo("fertirriego", "f", True, 5.0, modo=cab.BOMBA_INYECTORA)
        self.assertEqual(b.perdida(10.0), 0.0)

    def test_el_venturi_mide_lo_que_pide_la_red(self):
        red = conduccion()
        equipos = [cab.Equipo("fertirriego", "fertirriego", True, modo=cab.VENTURI,
                              fraccion=0.25)]
        r = adt_mod.calcular_adt(red, cabezal=equipos)
        hf_red = next(c.valor for c in r.componentes if c.concepto == "Pérdida en la red")
        desnivel = next(c.valor for c in r.componentes if c.concepto == "Desnivel geométrico")
        cabezal = next(c.valor for c in r.componentes if c.concepto == "Cabezal de riego")
        self.assertAlmostEqual(cabezal, (hf_red + max(0, desnivel) + 20.0) * 0.25 / 0.75)

    def test_va_y_vuelve(self):
        equipos = cab.por_defecto()
        self.assertEqual(cab.de_dict(cab.a_dict(equipos)), equipos)


# ---------------------------------------------------------------------------
# reguladoras
# ---------------------------------------------------------------------------


class TestReguladoras(unittest.TestCase):

    def test_propone_con_consigna_sin_redondear(self):
        red = subunidad(NC, n_em=100, carga=125.0)
        solver.resolver(red)
        subs = su_mod.evaluar(red)
        res = reg.proponer(red, subs)
        self.assertEqual(len(res.reguladoras), 1)
        r = res.reguladoras[0]
        self.assertEqual(r.nodo, "H")
        # la necesaria más 0.5 m, al centímetro hacia arriba (sin el medio metro)
        esperada = subs[0].p_entrada_necesaria + 0.5
        self.assertGreaterEqual(r.consigna, esperada - 1e-9)
        self.assertLess(r.consigna, esperada + 0.01)
        self.assertLessEqual(hyd.velocidad(r.caudal_ls / 1000, r.di_mm / 1000), reg.V_MAX_VALVULA)

    def test_con_la_valvula_los_emisores_vuelven_al_nominal(self):
        red = subunidad(NC, n_em=100, carga=125.0)
        solver.resolver(red)
        subs = su_mod.evaluar(red)
        res = reg.proponer(red, subs)
        copia = reg.con_reguladoras(red, res.reguladoras)
        self.assertIn("PRV_H", copia.tramos)
        self.assertEqual(copia.tramos["PRV_H"].valvula, TipoValvula.PRV)
        self.assertEqual(copia.tramos["TPP0"].nodo_ini, "H~PRV")
        self.assertNotIn("PRV_H", red.tramos)            # la red de partida no se toca
        solver.resolver(copia)
        reg.comparar(res, subs, su_mod.evaluar(copia))
        q_antes, _p = res.antes["SU-H"]
        q_despues, _p = res.despues["SU-H"]
        self.assertGreater(q_antes, NC.q_nom_lh * 1.2)
        self.assertLess(abs(q_despues - NC.q_nom_lh) / NC.q_nom_lh, 0.10)

    def test_sin_presion_de_mas_no_propone(self):
        red = subunidad(NC, n_em=60, carga=111.0)
        solver.resolver(red)
        res = reg.proponer(red, su_mod.evaluar(red))
        self.assertEqual(res.reguladoras, [])
        self.assertIn("no hacen falta", res.mensajes[0])

    def test_autocompensante_por_encima_del_maximo(self):
        red = subunidad(AC, n_em=40, carga=150.0)
        solver.resolver(red)
        res = reg.proponer(red, su_mod.evaluar(red))
        self.assertEqual(res.reguladoras[0].motivo, "hay emisores por encima de su presión máxima")


# ---------------------------------------------------------------------------
# plano
# ---------------------------------------------------------------------------


class TestPlano(unittest.TestCase):

    def test_escala_normalizada(self):
        caja = plano.Caja(0, 0, 300, 200)
        self.assertEqual(plano.escala_para(250, 150, caja), 1000)
        self.assertEqual(plano.escala_para(500, 100, caja), 2000)
        self.assertIn(plano.escala_para(3000, 2000, caja), plano.ESCALAS)

    def test_segmento_de_la_escala_grafica(self):
        self.assertEqual(plano.segmento_redondo(90, 2000, 4), 25.0)
        self.assertEqual(plano.segmento_redondo(90, 10000, 4), 100.0)

    def test_las_cajas_caben_en_el_papel_y_no_se_pisan(self):
        for papel, (ancho, alto) in plano.PAPELES.items():
            for perfil in (True, False):
                cajas = plano.disposicion(papel, perfil)
                for nombre, c in cajas.items():
                    self.assertGreaterEqual(c.x, 0, (papel, nombre))
                    self.assertLessEqual(c.x + c.ancho, ancho + 1e-6, (papel, nombre))
                    self.assertLessEqual(c.y + c.alto, alto + 1e-6, (papel, nombre))
                m = cajas["mapa"]
                for otra in ("leyenda", "cajetin", "cuadro") + (("perfil",) if perfil else ()):
                    o = cajas[otra]
                    solapa = not (o.x >= m.x + m.ancho or o.x + o.ancho <= m.x
                                  or o.y >= m.y + m.alto or o.y + o.alto <= m.y)
                    self.assertFalse(solapa, (papel, otra))

    def test_cuadro_de_tuberias(self):
        red = subunidad(n_lat=2, n_em=5)
        filas = plano.cuadro_tuberias(red)
        self.assertEqual([f[1] for f in filas], ["matriz", "portalateral", "lateral"])
        self.assertAlmostEqual(sum(f[2] for f in filas),
                               sum(t.longitud for t in red.tramos.values()))
        self.assertIn("Total", plano.cuadro_html(filas))

    def test_cajetin_escapa(self):
        html = plano.cajetin_html("Fundo <A&B>, Ucayali", "Planta", "F. Tuesta", 12500)
        self.assertIn("Fundo &lt;A&amp;B&gt;, Ucayali", html)
        self.assertIn("1:12 500", html)


# ---------------------------------------------------------------------------
# la interfaz
# ---------------------------------------------------------------------------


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
        self.dock = self.panel.dock_resultados
        self.plugin._sectores_de_capas = lambda: ({}, {})

    def tearDown(self):
        self.plugin.unload()

    def test_dialogo_de_turnos_con_ciclo(self):
        from agroft_hidraulica.gui.dialogo_turnos import DialogoTurnos

        d = DialogoTurnos(None, sectores(), caudal_max=10.0, jornada=8.0, dias=3)
        self.assertEqual(d.spn_dias.value(), 3)
        self.assertTrue(d.plan.cabe)
        d.spn_dias.setValue(1)                       # rehace el cronograma al momento
        self.assertFalse(d.plan.cabe)
        self.assertIn("Cabría", d.lbl_avisos.text())

    def test_dias_del_ciclo_salen_de_la_agronomia(self):
        class Datos:
            intervalo = 2.6
        self.plugin._datos_agronomia = Datos()
        self.assertEqual(self.plugin._dias_del_ciclo(), 3)
        self.plugin._datos_agronomia = None
        self.assertEqual(self.plugin._dias_del_ciclo(), 1)

    def test_cabezal_del_panel(self):
        p = self.panel
        equipos = {e.clave: e for e in p.cabezal()}
        self.assertEqual(set(equipos), {"arena", "malla", "hidrociclon", "fertirriego",
                                        "valvulas", "medidor"})
        self.assertEqual([e.clave for e in p.cabezal()], [e.clave for e in cab.por_defecto()])
        p.cmb_fertirriego.setCurrentIndex(p.cmb_fertirriego.findData(cab.VENTURI))
        p.spn_venturi.setValue(25)
        self.assertFalse(p.spn_fertirriego.isEnabled())
        f = {e.clave: e for e in p.cabezal()}["fertirriego"]
        self.assertEqual((f.modo, f.fraccion), (cab.VENTURI, 0.25))
        estado = p.estado()["controles"]
        self.assertIn("cabezal_arena_lavado", estado)
        self.assertIn("ventosas_distancia", estado)
        self.assertIn("v_lavado", estado)

    def test_criterios_de_ventosas(self):
        self.panel.spn_ven_distancia.setValue(300)
        self.panel.spn_ven_pendiente.setValue(2.0)
        c = self.panel.criterios_ventosas()
        self.assertEqual(c.distancia_max_m, 300)
        self.assertAlmostEqual(c.cambio_pendiente, 0.02)

    def test_lavado_desde_la_barra(self):
        red = subunidad(n_em=40)
        solver.resolver(red)
        self.plugin.red = red
        self.plugin.despachar("lavado")
        self.assertIsNotNone(self.plugin._lavado)
        self.assertIn("Lavado de laterales", self.dock.verificaciones.toPlainText())

    def test_reguladoras_desde_la_barra(self):
        red = subunidad(NC, n_em=100, carga=125.0)
        solver.resolver(red)
        self.plugin.red = red
        publicadas = []
        self.plugin._publicar_reguladoras = lambda res: publicadas.append(res)
        self.plugin.despachar("reguladoras")
        res = self.plugin._reguladoras
        self.assertEqual(len(res.reguladoras), 1)
        self.assertIn("SU-H", res.despues)
        self.assertEqual(publicadas, [res])
        self.assertIn("Reguladoras de presión sugeridas", self.dock.verificaciones.toPlainText())

    def test_plano_desde_la_barra(self):
        import types

        from agroft_hidraulica.gis import capas as capas_mod  # noqa: F401
        from agroft_hidraulica.gui import dialogo_plano

        red = subunidad(n_lat=2, n_em=10)
        solver.resolver(red)
        self.plugin.red = red
        self.plugin._asegurar_capas = lambda: True
        llamadas = {}
        falso = types.ModuleType("agroft_hidraulica.gis.plano")
        falso.crear = lambda nombre, *a, **kw: llamadas.update(nombre=nombre, kw=kw) or "lay"
        falso.ruta_imagen = lambda: os.path.join(tempfile.gettempdir(), "perfil_prueba.png")
        falso.extension = lambda *a, **kw: None      # sin capas: la escala la pone crear()
        original_mod = sys.modules.get("agroft_hidraulica.gis.plano")
        sys.modules["agroft_hidraulica.gis.plano"] = falso
        import agroft_hidraulica.gis as gis_pkg
        original_attr = getattr(gis_pkg, "plano", None)
        gis_pkg.plano = falso
        original_dlg = dialogo_plano.DialogoPlano

        class Dialogo:
            def __init__(self, *a, **kw):
                pass

            def exec(self):
                return True

            def opciones(self):
                return {"titulo": "Fundo", "autor": "F", "papel": "A3", "lamina": "1 de 1",
                        "perfil": True}

        dialogo_plano.DialogoPlano = Dialogo
        abiertos = []
        self.plugin.iface.openLayoutDesigner = lambda lay: abiertos.append(lay)
        try:
            self.plugin.despachar("plano")
        finally:
            dialogo_plano.DialogoPlano = original_dlg
            if original_mod is not None:
                sys.modules["agroft_hidraulica.gis.plano"] = original_mod
            else:
                sys.modules.pop("agroft_hidraulica.gis.plano", None)
            if original_attr is not None:
                gis_pkg.plano = original_attr
        self.assertEqual(llamadas["nombre"], "AGROFT · Fundo")
        self.assertTrue(llamadas["kw"]["imagen_perfil"].endswith(".png"))
        self.assertTrue(os.path.exists(llamadas["kw"]["imagen_perfil"]))
        self.assertEqual(abiertos, ["lay"])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestMuestreoPorBloques(unittest.TestCase):
    """El MDE por teselas da lo mismo que `identify`, píxel a píxel."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cv._preparar_entorno()
        from agroft_hidraulica.gis import dem as dem_mod

        cls.dem_mod = dem_mod

    def capa(self, ancho=600, alto=500, rx=2.0, ry=3.0):
        from qgis.core import QgsRectangle

        x0, y1 = 1000.0, 9000.0
        valor = lambda c, f: None if (c, f) == (7, 9) else 100.0 + c * 0.1 + f * 0.01  # noqa: E731
        lecturas = []

        class Bloque:
            def __init__(self, c0, f0, w, h):
                self.c0, self.f0 = c0, f0

            def isValid(self):
                return True

            def isNoData(self, f, c):
                return valor(self.c0 + c, self.f0 + f) is None

            def value(self, f, c):
                return valor(self.c0 + c, self.f0 + f)

        class Proveedor:
            def block(self, banda, rect, w, h):
                lecturas.append((w, h))
                c0 = int(round((rect.xMinimum() - x0) / rx))
                f0 = int(round((y1 - rect.yMaximum()) / ry))
                return Bloque(c0, f0, w, h)

        class Capa:
            def dataProvider(self):
                return Proveedor()

            def crs(self):
                return None

            def extent(self):
                return QgsRectangle(x0, y1 - alto * ry, x0 + ancho * rx, y1)

            def rasterUnitsPerPixelX(self):
                return rx

            def rasterUnitsPerPixelY(self):
                return ry

            def width(self):
                return ancho

            def height(self):
                return alto

        return Capa(), valor, lecturas, (x0, y1, rx, ry)

    def test_mismo_valor_que_el_pixel(self):
        from qgis.core import QgsPointXY

        capa, valor, lecturas, (x0, y1, rx, ry) = self.capa()
        m = self.dem_mod.MuestreadorDEM(capa)
        for c, f in ((0, 0), (5, 5), (599, 499), (300, 260), (255, 256), (7, 9)):
            p = QgsPointXY(x0 + (c + 0.5) * rx, y1 - (f + 0.5) * ry)
            self.assertEqual(m.cota(p), valor(c, f), (c, f))
        self.assertIsNone(m.cota(QgsPointXY(x0 - 1, y1 - 1)))
        self.assertIsNone(m.cota(QgsPointXY(x0 + 1, y1 + 1)))

    def test_lee_cada_tesela_una_vez(self):
        from qgis.core import QgsPointXY

        capa, _v, lecturas, (x0, y1, rx, ry) = self.capa()
        m = self.dem_mod.MuestreadorDEM(capa)
        for k in range(2000):
            m.cota(QgsPointXY(x0 + 1 + k * 0.2, y1 - 1 - k * 0.1))
        self.assertEqual(len(lecturas), 1)
        self.assertEqual(lecturas[0], (256, 256))

    def test_si_el_bloque_falla_vuelve_a_identify(self):
        from qgis.core import QgsPointXY

        capa, _v, _l, (x0, y1, rx, ry) = self.capa()
        m = self.dem_mod.MuestreadorDEM(capa)

        def roto(*_a):
            raise RuntimeError("sin bloques")

        m._tesela = roto
        llamadas = []

        class Resultado:
            def isValid(self):
                return True

            def results(self):
                return {1: 42.0}

        m.provider = type("P", (), {"identify": lambda _s, p, f: llamadas.append(p) or Resultado()})()
        self.assertEqual(m.cota(QgsPointXY(x0 + 1, y1 - 1)), 42.0)
        self.assertFalse(m._por_bloques)
        self.assertEqual(len(llamadas), 1)


if __name__ == "__main__":
    unittest.main()
