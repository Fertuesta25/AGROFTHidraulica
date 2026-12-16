# -*- coding: utf-8 -*-
"""Temperatura del agua y altitud en el cálculo (0.115.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import hidraulica as hyd              # noqa: E402
from agroft_hidraulica.core import npsh                           # noqa: E402
from agroft_hidraulica.core import solver                         # noqa: E402
from agroft_hidraulica.core import transitorio as tr              # noqa: E402
from agroft_hidraulica.tests.test_transitorio import caso         # noqa: E402


class TestViscosidad(unittest.TestCase):

    def tearDown(self):
        hyd.fijar_temperatura_agua(20.0)

    def test_tablas(self):
        # m2/s de las tablas: 10 °C 1.307e-6, 20 °C 1.004e-6, 30 °C 0.801e-6
        self.assertAlmostEqual(hyd.viscosidad_agua(20.0), 1.004e-6, delta=1e-12)
        self.assertAlmostEqual(hyd.viscosidad_agua(10.0), 1.307e-6, delta=0.02e-6)
        self.assertAlmostEqual(hyd.viscosidad_agua(30.0), 0.801e-6, delta=0.02e-6)

    def test_el_agua_fria_pierde_mas_en_darcy(self):
        q, d = 200.0 / 3_600_000.0, 0.0136
        base = hyd.hf_darcy_weisbach(q, 100.0, d)
        hyd.fijar_temperatura_agua(10.0)
        fria = hyd.hf_darcy_weisbach(q, 100.0, d)
        hyd.fijar_temperatura_agua(30.0)
        tibia = hyd.hf_darcy_weisbach(q, 100.0, d)
        self.assertGreater(fria, base * 1.02)
        self.assertLess(tibia, base * 0.98)
        # Hazen-Williams no depende de la temperatura
        self.assertEqual(hyd.hf_hazen_williams(q, 100.0, d),
                         hyd.hf(q, 100.0, d, "HW"))

    def test_valor_absurdo_deja_20(self):
        self.assertAlmostEqual(hyd.fijar_temperatura_agua(None), hyd.NU_AGUA_20C)
        self.assertAlmostEqual(hyd.fijar_temperatura_agua(500.0), hyd.NU_AGUA_20C)

    def test_el_solver_usa_la_del_proyecto(self):
        red, _e = caso()
        hyd.fijar_temperatura_agua(5.0)
        red.parametros.temperatura_agua = 20.0
        solver.resolver(red)
        self.assertAlmostEqual(hyd.viscosidad_del_proyecto(), hyd.NU_AGUA_20C)

    def test_inp_lleva_la_viscosidad(self):
        from agroft_hidraulica.core import inp
        red, _e = caso()
        red.parametros.temperatura_agua = 10.0
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "r.inp")
            inp.escribir_inp(red, ruta)
            with open(ruta, encoding="utf-8", errors="replace") as fh:
                texto = fh.read()
        self.assertIn(f"{hyd.viscosidad_relativa(10.0):.4f}", texto)


class TestAtmosfera(unittest.TestCase):

    def test_nivel_del_mar(self):
        red, _e = caso()
        for f in red.fuentes():
            f.cota = 0.0
        p_atm, p_vapor = npsh.atmosfera_de(red)
        self.assertAlmostEqual(p_atm, 10.33, delta=0.01)
        self.assertAlmostEqual(p_vapor, -10.09, delta=0.01)

    def test_en_altura_la_columna_se_separa_antes(self):
        red, e = caso()
        r0 = tr.simular(red, e)
        subida = 3000.0
        for n in red.nodos.values():
            n.cota = (n.cota or 0.0) + subida
            if n.carga is not None:
                n.carga += subida
            if getattr(n, "carga_fija", None) is not None:
                n.carga_fija += subida
        r = tr.simular(red, e)
        self.assertGreater(r.p_vapor, r0.p_vapor + 2.5)
        self.assertAlmostEqual(r.p_vapor, -6.9, delta=0.15)
        self.assertAlmostEqual(r.p_min.p_min, r.p_vapor, places=6)

    def test_agua_caliente_sube_la_presion_de_vapor(self):
        red, _e = caso()
        frio = npsh.atmosfera_de(red)[1]
        red.parametros.temperatura_agua = 40.0
        self.assertGreater(npsh.atmosfera_de(red)[1], frio + 0.4)


if __name__ == "__main__":
    unittest.main()
