# -*- coding: utf-8 -*-
"""Símbolos que acompañan al zoom (0.126.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.tests import dobles_qgis  # noqa: E402,F401  (instala los dobles)
from agroft_hidraulica.gis import escala_simbolos as es             # noqa: E402


class TestFactor(unittest.TestCase):

    def test_a_la_escala_de_referencia_mide_lo_de_siempre(self):
        self.assertAlmostEqual(es.factor(es.ESCALA_REFERENCIA), 1.0)

    def test_de_cerca_crece_y_de_lejos_se_achica(self):
        self.assertGreater(es.factor(2500), 1.0)
        self.assertLess(es.factor(40000), 1.0)
        escalas = [500, 1000, 2500, 5000, 10000, 20000, 50000, 200000]
        factores = [es.factor(e) for e in escalas]
        self.assertEqual(factores, sorted(factores, reverse=True))

    def test_tiene_minimo_y_maximo(self):
        self.assertEqual(es.factor(1), es.FACTOR_MAX)
        self.assertEqual(es.factor(10_000_000), es.FACTOR_MIN)

    def test_mas_suave_que_el_terreno(self):
        """A la mitad de escala el símbolo no se duplica: crece bastante menos."""
        self.assertLess(es.factor(es.ESCALA_REFERENCIA / 2), 1.5)

    def test_escala_rara_no_rompe(self):
        for mala in (None, 0, -5, "x", float("nan")):
            self.assertEqual(es.factor(mala), 1.0)

    def test_la_expresion_dice_lo_mismo(self):
        e = es.expresion_tamano(2.1)
        self.assertTrue(e.startswith("2.100 * "))
        self.assertIn("@map_scale", e)
        self.assertIn("coalesce", e)            # en la leyenda no hay escala
        for escala in (800, 2500, 10000, 60000, 900000):
            texto = es.EXPRESION_FACTOR.replace(
                f"coalesce(@map_scale, {es.ESCALA_REFERENCIA:.0f})", str(escala)
            ).replace("^", "**")
            self.assertAlmostEqual(eval(texto), es.factor(escala))   # noqa: S307

    def test_un_marcador_que_no_se_deja_queda_como_estaba(self):
        class Terco:
            def size(self):
                raise RuntimeError("sin tamaño")
        t = Terco()
        self.assertIs(es.segun_zoom(t), t)
        self.assertIsNone(es.segun_zoom(None))


if __name__ == "__main__":
    unittest.main()
