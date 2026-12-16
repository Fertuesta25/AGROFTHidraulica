# -*- coding: utf-8 -*-
"""Escenario con variador: rpm, Hz y presiones por turno (0.117.0)."""
from __future__ import annotations

import copy
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import solver                         # noqa: E402
from agroft_hidraulica.core import variador as var                # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba               # noqa: E402
from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo  # noqa: E402


def red_con_curva(q=0.0612, rpm=1770.0):
    """Bombeo con una curva de tres puntos a la que le sobra altura."""
    red = red_bombeo(q=q)
    b = red.bombas()[0]
    b.bomba = CurvaBomba(puntos=[(0.0, 70.0), (0.06, 60.0), (0.12, 30.0)],
                         nombre="Prueba 1770 rpm" if rpm else "Prueba", rpm=rpm)
    return red


def resolver(r):
    solver.resolver(r)
    return True


def adt_fija(metros):
    def adt_de(r):
        t = r.bombas()[0]
        return SimpleNamespace(adt=metros, caudal_m3s=abs(t.caudal_m3s or 0.0))
    return adt_de


class TestEscenario(unittest.TestCase):

    def test_giro_rpm_y_hz(self):
        red = red_con_curva()
        res = var.escenario([("T1", red)], "P", adt_fija(40.0), resolver, frecuencia=60.0)
        self.assertEqual(len(res.filas), 1)
        f = res.filas[0]
        self.assertLess(f.velocidad, 1.0)
        self.assertGreaterEqual(f.velocidad, var.N_MIN)
        self.assertAlmostEqual(f.hz, 60.0 * f.velocidad)
        self.assertAlmostEqual(f.rpm, 1770.0 * f.velocidad)
        self.assertEqual(res.rpm_nominal, 1770.0)
        # con variador la bomba da la ADT; a velocidad fija, la de su curva
        self.assertAlmostEqual(f.variador.h_bomba, 40.0, delta=0.3)
        self.assertGreater(f.fija.h_bomba, f.variador.h_bomba + 5.0)

    def test_las_presiones_bajan_lo_que_baja_la_bomba(self):
        red = red_con_curva()
        f = var.escenario([("T1", red)], "P", adt_fija(40.0), resolver).filas[0]
        baja = f.fija.h_bomba - f.variador.h_bomba
        self.assertAlmostEqual(f.fija.p_salida - f.variador.p_salida, baja, delta=0.05)
        self.assertAlmostEqual(f.fija.p_max - f.variador.p_max, baja, delta=0.05)
        self.assertAlmostEqual(f.fija.p_min - f.variador.p_min, baja, delta=0.05)
        self.assertLess(f.variador.kw_eje, f.fija.kw_eje)

    def test_si_no_llega_gira_a_plena_y_lo_dice(self):
        red = red_con_curva()
        f = var.escenario([("T1", red)], "P", adt_fija(90.0), resolver).filas[0]
        self.assertAlmostEqual(f.velocidad, 1.0)
        self.assertAlmostEqual(f.hz, 60.0)
        self.assertIn("plena velocidad", f.aviso)

    def test_50_hz(self):
        red = red_con_curva()
        res = var.escenario([("T1", red)], "P", adt_fija(40.0), resolver, frecuencia=50.0)
        self.assertAlmostEqual(res.filas[0].hz, 50.0 * res.filas[0].velocidad)

    def test_sin_rpm_da_el_giro_y_avisa(self):
        red = red_con_curva(rpm=0.0)
        res = var.escenario([("T1", red)], "P", adt_fija(40.0), resolver)
        self.assertEqual(res.filas[0].rpm, 0.0)
        self.assertTrue(any("rpm" in m for m in res.mensajes))
        self.assertIn("—", var.texto_escenario(res))

    def test_tramos_sobre_su_clase(self):
        red = red_con_curva()
        for t in red.tramos.values():
            if t.tuberia is not None:
                t.tuberia = copy.replace(t.tuberia, pn_bar=5.0) if hasattr(copy, "replace") \
                    else t.tuberia
        f = var.escenario([("T1", red)], "P", adt_fija(40.0), resolver).filas[0]
        self.assertGreaterEqual(f.fija.sobre_pn, f.variador.sobre_pn)

    def test_varios_turnos_y_texto(self):
        casos = [("T1", red_con_curva(q=0.05)), ("T2", red_con_curva(q=0.07))]
        res = var.escenario(casos, "P", adt_fija(40.0), resolver)
        self.assertEqual([f.nombre for f in res.filas], ["T1", "T2"])
        html = var.texto_escenario(res)
        for trozo in ("rpm", "Hz", "Salida de la bomba", "Máxima de la red", "T1", "T2"):
            self.assertIn(trozo, html)

    def test_sin_curva(self):
        red = red_con_curva()
        red.bombas()[0].bomba = CurvaBomba()
        res = var.escenario([("T1", red)], "P", adt_fija(40.0), resolver)
        self.assertFalse(res.filas)
        self.assertIn("no tiene curva", var.texto_escenario(res))


if __name__ == "__main__":
    unittest.main()
