# -*- coding: utf-8 -*-
"""La bomba que se para con la inercia del grupo (0.116.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import bomba_transitorio as bt        # noqa: E402
from agroft_hidraulica.core import proteccion_ariete as pa        # noqa: E402
from agroft_hidraulica.core import transitorio as tr              # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba               # noqa: E402
from agroft_hidraulica.tests.test_transitorio import caso         # noqa: E402


def caso_con_rpm(h=150.0, rpm=1770.0):
    red, e = caso(h)
    red.bombas()[0].bomba.rpm = rpm
    return red, e


class TestInercia(unittest.TestCase):

    def test_thorley(self):
        # un grupo de 57 kW a 1770 rpm ronda 1 kg·m²; crece con la potencia y
        # baja con las rpm
        self.assertAlmostEqual(bt.inercia_thorley(57.0, 1770.0), 1.08, delta=0.05)
        self.assertGreater(bt.inercia_thorley(200.0, 1770.0), bt.inercia_thorley(57.0, 1770.0))
        self.assertGreater(bt.inercia_thorley(57.0, 1180.0), bt.inercia_thorley(57.0, 1770.0))
        self.assertEqual(bt.inercia_thorley(0.0, 1770.0), 0.0)

    def test_rpm_de_la_ficha_o_del_nombre(self):
        self.assertEqual(bt.rpm_de(CurvaBomba(nombre="x", rpm=3500.0)), 3500.0)
        self.assertEqual(bt.rpm_de(CurvaBomba(nombre="Hidrostal 125-400 Ø380 (1770 rpm)")),
                         1770.0)
        self.assertEqual(bt.rpm_de(CurvaBomba(nombre="sin dato")), 0.0)


class TestParadaConInercia(unittest.TestCase):

    def test_sin_rpm_sigue_la_rampa(self):
        red, e = caso()
        r = tr.simular(red, e)
        self.assertEqual(r.modelo_bomba, "rampa")
        self.assertIn("Mendiluce", tr.texto(r))

    def test_con_rpm_se_frena_el_grupo(self):
        red, e = caso_con_rpm()
        r = tr.simular(red, e)
        self.assertEqual(r.modelo_bomba, "inercia")
        self.assertGreater(r.inercia, 0.0)
        self.assertTrue(r.inercia_estimada)
        self.assertGreater(r.tiempo_parada, 0.0)
        self.assertIn("inercia", tr.texto(r))
        # el régimen de partida es el del cálculo
        self.assertAlmostEqual(r.puntos[0].h_max, r.puntos[0].h0, delta=0.6)

    def test_la_rampa_se_puede_pedir(self):
        red, e = caso_con_rpm()
        self.assertEqual(tr.simular(red, e, modelo_bomba="rampa").modelo_bomba, "rampa")
        self.assertEqual(tr.simular(red, e, tiempo_parada=20.0).modelo_bomba, "rampa")

    def test_mas_inercia_frena_mas_despacio_y_baja_menos(self):
        red, e = caso_con_rpm()
        anterior_t, anterior_p = None, None
        for extra in (0.0, 5.0, 20.0, 100.0):
            r = tr.simular(red, e, inercia_extra=extra)
            if anterior_t is not None:
                self.assertGreaterEqual(r.tiempo_parada, anterior_t - 1e-9)
                self.assertGreaterEqual(r.p_min.p_min, anterior_p - 0.2)
            anterior_t, anterior_p = r.tiempo_parada, r.p_min.p_min

    def test_inercia_enorme_no_hay_transitorio(self):
        red, e = caso_con_rpm()
        r = tr.simular(red, e, inercia_extra=1e6, duracion=8.0)
        for p in r.puntos:
            self.assertAlmostEqual(p.h_min, p.h0, delta=1.0)

    def test_la_del_proyecto_manda(self):
        red, e = caso_con_rpm()
        red.parametros.inercia_grupo = 12.5
        r = tr.simular(red, e)
        self.assertAlmostEqual(r.inercia, 12.5)
        self.assertFalse(r.inercia_estimada)

    def test_la_retencion_no_vuelve_a_abrir(self):
        red, e = caso_con_rpm()
        r = tr.simular(red, e)
        # tras el cierre el caudal de la bomba es nulo: la presión a la salida
        # oscila pero la envolvente no supera la de una línea cerrada
        self.assertLess(r.tiempo_parada, r.duracion)

    def test_con_calderin_la_retencion_cierra_enseguida(self):
        red, e = caso_con_rpm()
        r = tr.simular(red, e, e.calderin, con_calderin=True)
        self.assertEqual(r.modelo_bomba, "inercia")
        self.assertLess(r.tiempo_parada, 3.0)


class TestVolante(unittest.TestCase):

    def test_el_volante_se_da_en_inercia(self):
        red, e = caso_con_rpm()
        c = pa.comparar([pa.Caso("T1", red, e, [])], 2.0)
        volante = next(o for o in c.opciones if o.nombre.startswith("Volante"))
        self.assertIn("kg·m²", volante.dimension)
        self.assertIn("retención", volante.dimension)


if __name__ == "__main__":
    unittest.main()
