"""Golpe de ariete simulado por el método de las características.

    python3 tests/test_transitorio.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import ariete as ar                    # noqa: E402
from agroft_hidraulica.core import solver                          # noqa: E402
from agroft_hidraulica.core import transitorio as tr               # noqa: E402
from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo  # noqa: E402


def caso(h=35.0):
    red = red_bombeo(h=h)
    solver.resolver(red)
    return red, next(e for e in ar.analizar(red) if e.es_parada)


class TestMOC(unittest.TestCase):

    def test_sin_maniobra_el_regimen_se_queda(self):
        """Con la bomba en marcha todo el rato, la línea no se mueve."""
        red, e = caso(h=150.0)
        e.tiempo = 1e9
        r = tr.simular(red, e, duracion=5.0)
        for p in r.puntos:
            self.assertAlmostEqual(p.h_max, p.h0, delta=0.6)
            self.assertAlmostEqual(p.h_min, p.h0, delta=0.6)

    def test_parada_instantanea_es_joukowsky(self):
        red, e = caso(h=150.0)
        e.tiempo = 1e-3
        r = tr.simular(red, e)
        p0 = r.puntos[0]
        primera = p0.h0 - p0.z - r.serie_bomba[0][1]
        self.assertAlmostEqual(primera, e.celeridad * e.velocidad / ar.G,
                               delta=0.02 * e.celeridad * e.velocidad / ar.G)

    def test_sin_proteccion_llega_al_vapor(self):
        red, e = caso()
        r = tr.simular(red, e)
        self.assertAlmostEqual(r.p_min.p_min, r.p_vapor, places=6)
        self.assertTrue(r.separacion)
        self.assertEqual(r.proteccion, "")
        self.assertIn("Separación de columna", tr.texto(r, e.pn_min))
        # la envolvente cubre la línea entera
        self.assertAlmostEqual(r.puntos[-1].s, e.largo, delta=1.0)

    def test_el_calderin_la_salva(self):
        red, e = caso()
        r = tr.simular(red, e, e.calderin, con_calderin=True)
        self.assertGreater(r.p_min.p_min, 0.0)
        self.assertFalse(r.separacion)
        self.assertGreater(r.calderin_min_l, 0.0)        # no se vacía
        self.assertEqual(r.proteccion, "calderín")
        self.assertIn("Al calderín le quedan", tr.texto(r))

    def test_calderin_necesario(self):
        """Uno chico se vacía; se busca el volumen con el que no."""
        import dataclasses

        red, e = caso()
        chico = dataclasses.replace(e.calderin, aire_inicial_m3=e.calderin.aire_inicial_m3 * 0.3,
                                    aire_max_m3=e.calderin.aire_max_m3 * 0.3,
                                    volumen_total_m3=e.calderin.volumen_total_m3 * 0.3)
        r = tr.simular(red, e, chico, con_calderin=True)
        self.assertLess(r.calderin_min_l, 0)
        litros, r2 = tr.calderin_necesario(red, e, chico)
        self.assertGreater(litros, chico.litros)
        self.assertGreaterEqual(r2.calderin_min_l, 0)

    def test_un_calderin_para_todos_los_turnos(self):
        """De uno grande, el más chico que sirve en todos los casos."""
        red, e = caso()
        grande = tr._escalado(e.calderin, 3.0)
        c, resultados = tr.calderin_para_todos([(red, e), (red, e)], grande, p_min_adm=2.0)
        self.assertLess(c.volumen_total_m3, grande.volumen_total_m3)
        self.assertEqual(len(resultados), 2)
        for r in resultados:
            self.assertGreaterEqual(r.calderin_min_l, 0)
            self.assertGreaterEqual(r.p_min.p_min, 2.0 - 0.05)
        # uno un poco más chico ya no sirve
        menos = tr._escalado(c, 0.8)
        r = tr.simular(red, e, menos, con_calderin=True)
        self.assertTrue(r.calderin_min_l < 0 or r.p_min.p_min < 2.0 - 0.05)

    def test_ventosas_cortan_la_depresion_donde_estan(self):
        red, e = caso()
        r = tr.simular(red, e, ventosas=[("I2", 2 + 1000.0, 0.0)], con_ventosas=True)
        self.assertEqual(r.proteccion, "ventosas")
        self.assertFalse(r.separacion)
        self.assertGreaterEqual(r.puntos[0].p_min, tr.P_VENTOSA - 1e-6)
        self.assertGreater(r.p_min.p_min, r.p_vapor)

    def test_subunidades_que_cierran_no_vacian_la_linea(self):
        """Con las subunidades cerrando al perder presión la línea no se vacía
        por ellas: la depresión de una parada lenta es menor (0.114.0)."""
        for h in (35.0, 150.0):
            red, e = caso(h)
            e.tiempo = 30.0
            abierto = tr.simular(red, e).p_min.p_min
            red.parametros.subunidades_cierran = True
            red.parametros.presion_cierre_subunidad = 3.0
            cerrado = tr.simular(red, e).p_min.p_min
            self.assertGreater(cerrado, abierto + 0.5)

    def test_cierre_no_mueve_el_regimen(self):
        red, e = caso(h=150.0)
        red.parametros.subunidades_cierran = True
        e.tiempo = 1e9
        r = tr.simular(red, e, duracion=5.0)
        for p in r.puntos:
            self.assertAlmostEqual(p.h_min, p.h0, delta=0.6)

    def test_mas_ventosas_no_empeoran(self):
        red, e = caso()
        anterior = None
        for vs in ([], [1000.0], [500.0, 1000.0], [250.0, 500.0, 750.0, 1000.0]):
            r = tr.simular(red, e, ventosas=[("I2", 2 + s, 0.0) for s in vs],
                           con_ventosas=True)
            if anterior is not None:
                self.assertGreaterEqual(r.p_min.p_min, anterior - 0.3)
            anterior = r.p_min.p_min

    def test_sin_conduccion(self):
        red, e = caso()
        e.tramos = ["NO"]
        r = tr.simular(red, e)
        self.assertFalse(r.puntos)
        self.assertTrue(r.mensajes)


class TestPlugin(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:                                   # pragma: no cover
            import test_ciclo_vida as cv
        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, _P, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica
        cls.Plugin = AgroftHidraulica

    def test_simula_y_pasa_al_perfil(self):
        from agroft_hidraulica.core import perfil as pf

        p = self.Plugin(self.Iface())
        p.initGui()
        try:
            red, _e = caso()
            p.red, p._composicion_turnos = red, None
            p.simular_ariete()
            self.assertIsNotNone(p._transitorio)
            self.assertIn("Golpe de ariete simulado", p.panel.log.toPlainText())
            tramos, inicio = pf.ruta_hasta_nodo(red, "H")
            perfil = pf.perfil_de_ruta(red, tramos, inicio)
            p._completar_perfil(perfil, red)
            self.assertIn("simulado", perfil.ariete_texto)
            self.assertEqual(len(perfil.ariete_min), len(p._transitorio.puntos))
            self.assertEqual(p.DESPACHO["simular_ariete"], "simular_ariete")
        finally:
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
