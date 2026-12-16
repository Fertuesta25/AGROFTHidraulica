"""Optimizar los diámetros de la conducción de toda la red a la vez.

    python3 tests/test_optimizacion.py

El cálculo es Python puro, sobre una red con una matriz y dos secundarias de
largo muy distinto; el diálogo y la acción, sobre PyQt real con el entorno
simulado de `test_ciclo_vida`.
"""

from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
    from agroft_hidraulica.tests import test_subunidades_costos as tsc  # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402
    import test_subunidades_costos as tsc                     # noqa: E402

from agroft_hidraulica.core import optimizacion as opt        # noqa: E402
from agroft_hidraulica.core import solver                     # noqa: E402
from agroft_hidraulica.core.catalogo import CatalogoTuberias, catalogo_por_defecto  # noqa: E402
from agroft_hidraulica.core.red import (                      # noqa: E402
    ModoEmisor,
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)


def con_precios():
    base = catalogo_por_defecto()
    return CatalogoTuberias(base.nombre, [replace(t, costo=round(0.004 * t.di_mm ** 1.6, 2))
                                          for t in base.tuberias])


CAT = con_precios()


def pvc(nominal, clase="C-10"):
    return next(t for t in CAT.filtrar("PVC") if t.nominal == nominal and t.clase == clase)


def subunidad_en(r: Red, cab: str, x0: float, y0: float, prefijo: str, n_lat=4, n_em=40):
    anterior = cab
    for i in range(n_lat):
        pn = f"{prefijo}P{i}"
        r.add_nodo(Nodo(pn, TipoNodo.UNION, x0 + (i + 1) * 4, y0, 100))
        r.add_tramo(Tramo("T" + pn, TipoTramo.PORTALATERAL, anterior, pn, 4,
                          tuberia=pvc('1 1/2"')))
        anterior = previo = pn
        for j in range(n_em):
            e = f"{prefijo}E{i}_{j}"
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, x0 + (i + 1) * 4, y0 + j + 0.5, 100,
                            emisor=tsc.NC))
            r.add_tramo(Tramo("T" + e, TipoTramo.LATERAL, previo, e, 1.0 if j else 0.5,
                              tuberia=tsc.MANGUERA))
            previo = e


def red_ramificada(carga=118.0, matriz='4"'):
    """F —300 m— J; J —400 m— H1 (lejos); J —20 m— H2 (cerca)."""
    r = Red()
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    r.add_nodo(Nodo("J", TipoNodo.UNION, 300, 0, 100))
    r.add_nodo(Nodo("H1", TipoNodo.HIDRANTE, 700, 0, 100))
    r.add_nodo(Nodo("H2", TipoNodo.HIDRANTE, 300, 20, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "J", 300, tuberia=pvc(matriz)))
    r.add_tramo(Tramo("S1", TipoTramo.SECUNDARIA, "J", "H1", 400, tuberia=pvc(matriz)))
    r.add_tramo(Tramo("S2", TipoTramo.SECUNDARIA, "J", "H2", 20, tuberia=pvc(matriz)))
    subunidad_en(r, "H1", 700, 0, "a")
    subunidad_en(r, "H2", 300, 20, "b")
    solver.resolver(r)
    return r


def turno(red, horas=1000.0):
    return opt.Turno(red, horas, "la red", opt.holguras_de(red))


class TestOptimizar(unittest.TestCase):

    def test_holguras_en_las_entradas(self):
        t = turno(red_ramificada())
        self.assertEqual(sorted(t.holguras), ["H1", "H2"])
        self.assertTrue(all(v > 0 for v in t.holguras.values()))

    def test_gravedad_baja_la_inversion_con_la_presion_justa(self):
        red = red_ramificada()
        res = opt.optimizar([turno(red)], CAT, red.parametros, bombeado=False)
        self.assertTrue(res.cumple)
        self.assertLess(res.inversion_despues, res.inversion_antes)
        self.assertLessEqual(res.deficit_despues["la red"], opt.TOLERANCIA_M)
        nuevos = {c.tramo: c.nueva for c in res.cambios}
        # la secundaria corta a la subunidad cercana puede ir más fina que la larga
        s1 = nuevos.get("S1", red.tramos["S1"].tuberia)
        s2 = nuevos.get("S2", red.tramos["S2"].tuberia)
        self.assertLessEqual(s2.di_mm, s1.di_mm)
        # y lo propuesto, calculado de nuevo, cumple de verdad
        for tid, tub in res.asignacion.items():
            red.tramos[tid].tuberia = tub
        solver.resolver(red)
        self.assertTrue(all(v > -0.3 for v in opt.holguras_de(red).values()),
                        opt.holguras_de(red))

    def test_sin_carga_suficiente_no_cumple(self):
        red = red_ramificada(carga=104.0)
        res = opt.optimizar([turno(red)], CAT, red.parametros, bombeado=False)
        self.assertFalse(res.cumple)
        self.assertIn("Ni con los mayores", res.mensajes[0])

    def test_con_bombeo_la_energia_cara_pide_tubos_mas_gruesos(self):
        red = red_ramificada()
        barata = replace(red.parametros, tarifa_energia=0.01)
        cara = replace(red.parametros, tarifa_energia=5.0)
        a = opt.optimizar([turno(red, 3000)], CAT, barata, bombeado=True)
        b = opt.optimizar([turno(red, 3000)], CAT, cara, bombeado=True)
        suma = lambda r: sum(t.di_mm for t in r.asignacion.values())  # noqa: E731
        self.assertGreaterEqual(suma(b), suma(a))
        self.assertLessEqual(b.anual_despues, b.anual_antes + 1e-6)

    def test_solo_los_tipos_pedidos(self):
        red = red_ramificada()
        res = opt.optimizar([turno(red)], CAT, red.parametros, tipos=[TipoTramo.MATRIZ])
        self.assertEqual(set(res.asignacion), {"M"})

    def test_sin_precios_usa_el_material(self):
        red = red_ramificada()
        res = opt.optimizar([turno(red)], catalogo_por_defecto(), red.parametros, bombeado=True)
        self.assertFalse(res.con_precios)
        self.assertFalse(res.bombeado)
        self.assertIn("material", res.mensajes[0])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestInterfaz(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()

    def tearDown(self):
        self.plugin.unload()

    def test_dialogo(self):
        from agroft_hidraulica.gui.dialogo_optimizar import DialogoOptimizar

        red = red_ramificada()
        d = DialogoOptimizar(None, lambda tipos: opt.optimizar(
            [turno(red)], CAT, red.parametros, tipos=tipos))
        res = d.calcular()
        self.assertTrue(res.cambios)
        self.assertEqual(d.tabla.rowCount(), len(res.cambios))
        self.assertTrue(d.btn_ok.isEnabled())
        self.assertIn("Inversión", d.lbl_resumen.text())
        self.assertEqual(set(d.cambios()), {c.tramo for c in res.cambios})

    def test_sin_calcular_lo_dice(self):
        self.plugin.red = None
        self.plugin.despachar("optimizar")
        self.assertIn("Calcule primero", self.plugin.panel.log.toPlainText())

    def test_aplicar(self):
        from agroft_hidraulica.acciones import economia as eco_acc
        from agroft_hidraulica.gui import dialogo_optimizar as dlg

        p = self.plugin
        p.red = red_ramificada()
        p.panel.catalogo_tuberias = CAT
        escritos = []

        class Falso(dlg.DialogoOptimizar):
            def exec(self):
                return True

        original_d, original_w = dlg.DialogoOptimizar, eco_acc.res_mod.escribir_tuberias
        dlg.DialogoOptimizar = Falso
        eco_acc.res_mod.escribir_tuberias = lambda capa, c: escritos.append(c) or len(c)
        p._asegurar_capas = lambda: True
        p.capa_tramos = object()
        try:
            p.despachar("optimizar")
        finally:
            dlg.DialogoOptimizar = original_d
            eco_acc.res_mod.escribir_tuberias = original_w
            p.capa_tramos = None
            p.red = None
        self.assertTrue(escritos and escritos[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
