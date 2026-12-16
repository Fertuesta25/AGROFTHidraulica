"""Dimensionar la conducción por presión, con los turnos.

    python3 tests/test_matriz_presion.py

Caso real (uva, 48 ha): con la matriz dimensionada por velocidad, S26, S31 y
S32 (hidrantes P09 y P010) se quedaban entre 7.5 y 8.9 m con 9 m pedidos en
el turno T3. Se agranda el tramo de conducción más rentable de su camino hasta
que lleguen, y se confirma volviendo a calcular.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import matriz_presion as mp           # noqa: E402
from agroft_hidraulica.core import solver                         # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod          # noqa: E402
from agroft_hidraulica.core.red import Nodo, TipoNodo, TipoTramo, Tramo  # noqa: E402
from agroft_hidraulica.tests.test_subunidades_costos import (     # noqa: E402
    AC, CAT, catalogo_con_precios, pvc, subunidad)
from dataclasses import replace                                   # noqa: E402
from agroft_hidraulica.core.catalogo import CatalogoTuberias      # noqa: E402

SIN_PRECIOS = CatalogoTuberias("s", [replace(t, costo=0.0) for t in CAT.tuberias])


def red_lejana(carga=110.0, largo=1200.0, diametro='1"'):
    """Una subunidad de goteros autocompensantes al final de una matriz larga y fina."""
    red = subunidad(AC, n_lat=6, n_em=60, carga=carga)
    m = red.tramos["M"]
    m.longitud = largo / 2
    m.tuberia = pvc(diametro)
    # la matriz en dos tramos, para ver que se elige el más rentable
    red.add_nodo(Nodo("J", TipoNodo.UNION, 0, 50, 100))
    m.nodo_fin = "J"
    red.add_tramo(Tramo("M2", TipoTramo.MATRIZ, "J", "H", largo / 2, tuberia=pvc(diametro)))
    solver.resolver(red)
    return red


class TestDimensionar(unittest.TestCase):

    def test_agranda_hasta_que_llega(self):
        red = red_lejana()
        subs = su_mod.evaluar(red)
        self.assertLess(subs[0].holgura, -0.5)               # no llega
        res = mp.dimensionar(red, subs, [(1, red)], catalogo_con_precios())
        self.assertTrue(res.cambios)
        self.assertFalse(res.pendientes)
        self.assertGreater(res.costo_total, 0)
        self.assertFalse(res.sin_precios)
        for c in res.cambios:
            self.assertGreater(c.despues.di_mm, c.antes.di_mm)
            self.assertEqual(c.despues.material, c.antes.material)
            self.assertEqual(c.despues.pn_bar, c.antes.pn_bar)
        # la red no se toca
        self.assertEqual(red.tramos["M"].tuberia.nominal, '1"')
        # aplicado y calculado de nuevo, llega
        for c in res.cambios:
            red.tramos[c.tramo].tuberia = c.despues
        red.limpiar_resultados()
        solver.resolver(red)
        subs = su_mod.evaluar(red)
        self.assertGreaterEqual(subs[0].holgura, -mp.TOLERANCIA_M - 0.05)
        self.assertIn("llegan todas", " ".join(res.mensajes))
        self.assertIn("<h3>Conducción por presión</h3>", mp.tabla_html(res))

    def test_nunca_de_menos_a_mas(self):
        red = red_lejana()
        res = mp.dimensionar(red, su_mod.evaluar(red), [(1, red)], catalogo_con_precios())
        di = {t: red.tramos[t].tuberia.di_mm for t in ("M", "M2")}
        for c in res.cambios:
            di[c.tramo] = c.despues.di_mm
        self.assertGreaterEqual(di["M"], di["M2"])

    def test_si_llega_no_toca_nada(self):
        red = red_lejana(carga=150.0, diametro='4"')
        subs = su_mod.evaluar(red)
        self.assertGreater(subs[0].holgura, 0)
        res = mp.dimensionar(red, subs, [(1, red)], CAT)
        self.assertEqual(res.cambios, [])
        self.assertIn("no hace falta", res.mensajes[0])

    def test_sin_precios_elige_por_volumen(self):
        red = red_lejana()
        res = mp.dimensionar(red, su_mod.evaluar(red), [(1, red)], SIN_PRECIOS)
        self.assertTrue(res.sin_precios)
        self.assertTrue(res.cambios)
        self.assertIn("sin precios", res.mensajes[0])

    def test_lo_que_no_alcanza_es_bomba(self):
        red = red_lejana(carga=103.0, diametro='4"')  # casi sin carga: ni el mayor alcanza
        res = mp.dimensionar(red, su_mod.evaluar(red), [(1, red)], CAT)
        self.assertTrue(res.pendientes)
        self.assertIn("más de bomba", " ".join(res.mensajes))

    def test_con_reductora_rebajando_no_es_cosa_del_tubo(self):
        """Si la reductora quita presión, lo que falta es consigna, no diámetro."""
        from agroft_hidraulica.core import reguladoras as reg

        red = red_lejana(carga=140.0, diametro='4"')
        subs = su_mod.evaluar(red)
        r = reg.proponer(red, subs).reguladoras[0]
        r.consigna = 4.0                              # consigna corta: el gotero no llega
        con = reg.con_reguladoras(red, [r])
        solver.resolver(con)
        subs = su_mod.evaluar(con)
        self.assertLess(subs[0].holgura, -0.5)
        self.assertEqual(mp.deficit_de_conduccion(con, subs[0], con), 0.0)
        res = mp.dimensionar(con, subs, [(1, con)], CAT)
        self.assertEqual(res.cambios, [])
        # con la válvula abierta y poca carga, sí es del tubo
        flojo = red_lejana()
        r2 = reg.Reguladora(**{**r.__dict__, "consigna": 50.0})
        con2 = reg.con_reguladoras(flojo, [r2])
        solver.resolver(con2)
        subs2 = su_mod.evaluar(con2)
        d = mp.deficit_de_conduccion(con2, subs2[0], con2)
        self.assertGreater(d, 0.5)
        self.assertTrue(mp.dimensionar(con2, subs2, [(1, con2)], CAT).cambios)

    def test_subunidad_fuera_de_los_turnos_no_cuenta(self):
        red = red_lejana()
        otra = red_lejana()
        otra.nodos.pop("H")                          # su turno no la tiene
        res = mp.dimensionar(red, su_mod.evaluar(red), [(1, otra)], CAT)
        self.assertEqual(res.deficits, {})


class TestPlugin(unittest.TestCase):
    """La acción del menú: propone, pregunta, escribe y vuelve a calcular."""

    @classmethod
    def setUpClass(cls):
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:                                   # pragma: no cover
            import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica
        cls.Plugin = AgroftHidraulica

    def test_propone_aplica_y_recalcula(self):
        from agroft_hidraulica.acciones import analisis as modulo
        from agroft_hidraulica.gis import resultados as res_mod

        p = self.Plugin(self.Iface())
        p.initGui()
        escritos, calculos = [], []
        orig_conf, orig_esc = modulo._confirmar, res_mod.escribir_tuberias
        modulo._confirmar = lambda *a: True
        res_mod.escribir_tuberias = lambda capa, tubs: escritos.append(tubs) or len(tubs)
        p.correr_analisis = lambda motor: calculos.append(motor)
        p._asegurar_capas = lambda: True
        try:
            # sin calcular, no hace nada
            p.red, p._subunidades = None, None
            p.agrandar_conduccion()
            self.assertIn("Calcule primero", p.panel.log.toPlainText())
            red = red_lejana()
            p.red, p._subunidades = red, su_mod.evaluar(red)
            p._composicion_turnos = None
            p.agrandar_conduccion()
            self.app.processEvents()
            self.assertEqual(len(escritos), 1)
            self.assertTrue(set(escritos[0]) <= {"M", "M2"})
            self.assertEqual(calculos, ["epanet"])
            self.assertIn("Conducción agrandada", p.panel.log.toPlainText())
            self.assertIsNotNone(p._presion_conduccion)
            self.assertEqual(p.DESPACHO["presion_conduccion"], "agrandar_conduccion")
        finally:
            modulo._confirmar, res_mod.escribir_tuberias = orig_conf, orig_esc
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
