"""Tanque unidireccional, volante de inercia y más ventosas (0.113.0)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import proteccion_ariete as pa             # noqa: E402
from agroft_hidraulica.core import transitorio as tr                   # noqa: E402
from agroft_hidraulica.tests.test_transitorio import caso               # noqa: E402


class TestModelos(unittest.TestCase):
    def setUp(self):
        self.red, self.e = caso()
        self.sin = tr.simular(self.red, self.e)

    def test_tanque_sostiene_la_presion(self):
        largo = self.sin.puntos[-1].s
        punto = min(self.sin.puntos, key=lambda x: abs(x.s - 0.8 * largo))
        nivel = punto.z + min(4.0, punto.h0 - punto.z - 2.0)
        tq = tr.TanqueUnidireccional(punto.s, nivel, 50.0)
        r = tr.simular(self.red, self.e, tanques=[tq])
        # en una línea llana el vapor sigue cerca de la bomba, pero menos
        self.assertLess(len(r.separacion), len(self.sin.separacion))
        self.assertEqual(len(r.tanques), 1)
        self.assertGreater(r.tanques[0][1], 0.0)          # entregó agua
        # en el punto del tanque la carga no baja de su lámina
        en = min(r.puntos, key=lambda x: abs(x.s - punto.s))
        self.assertGreaterEqual(en.h_min, nivel - 0.05)

    def test_tanque_chico_se_vacia(self):
        largo = self.sin.puntos[-1].s
        punto = min(self.sin.puntos, key=lambda x: abs(x.s - 0.8 * largo))
        tq = tr.TanqueUnidireccional(punto.s, punto.z + 2.0, 0.001, alto_agua=0.5)
        r = tr.simular(self.red, self.e, tanques=[tq])
        self.assertTrue(r.tanques[0][2])

    def test_volante_alarga_la_parada(self):
        lento = tr.simular(self.red, self.e, tiempo_parada=self.e.tiempo * 10)
        self.assertGreater(lento.p_min.p_min, self.sin.p_min.p_min)
        self.assertAlmostEqual(lento.tiempo_parada, self.e.tiempo * 10)

    def test_ventosas_por_distancia(self):
        zona = [p.s for p in self.sin.puntos if p.p_min < 0]
        extra = zona[::3]
        r = tr.simular(self.red, self.e, ventosas_s=extra)
        self.assertGreater(r.p_min.p_min, self.sin.p_min.p_min)
        self.assertGreaterEqual(r.p_min.p_min, r.p_vapor)


class TestComparar(unittest.TestCase):
    def test_tres_opciones(self):
        red, e = caso()
        c = pa.comparar([pa.Caso("T1", red, e)], 2.0, potencia_kw=30.0, rpm=1750.0)
        nombres = [o.nombre for o in c.opciones]
        self.assertEqual(nombres[0], "Sin protección")
        for n in ("Más ventosas", "Tanque unidireccional", "Volante de inercia"):
            self.assertIn(n, nombres)
        sin = c.opciones[0]
        self.assertFalse(sin.cumple)
        vol = next(o for o in c.opciones if o.nombre == "Volante de inercia")
        self.assertGreater(vol.p_min, sin.p_min)
        mas = next(o for o in c.opciones if o.nombre == "Más ventosas")
        self.assertGreater(mas.p_min, sin.p_min)
        self.assertIn("kg·m²", vol.dimension)
        h = pa.tabla_html(c)
        self.assertIn("Tanque unidireccional", h)
        self.assertIn("P mín T1", h)

    def test_sin_casos(self):
        c = pa.comparar([])
        self.assertIn("No hay", pa.tabla_html(c))


if __name__ == "__main__":
    unittest.main()
