"""Dividir el fundo (0.92): turnos, largo del lateral, numerar desde la fuente y
varias carreteras."""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

import test_sectorizar_gis as T                               # noqa: E402
from test_sectorizar_iguales import area_rectangulo           # noqa: E402

from agroft_hidraulica.core import sectorizar as sec         # noqa: E402
from agroft_hidraulica.gis import sectorizar as gis_sec      # noqa: E402


class TestTurnos(unittest.TestCase):

    def test_subunidades_por_turno(self):
        # uva: 48 ha en 4 turnos a 5.09 L/s·ha = 61 L/s por turno; con válvulas de 8 L/s
        self.assertEqual(sec.subunidades_por_turno(4, 48.0, 5.09, 8.0), 8)
        self.assertEqual(sec.subunidades_por_turno(4, 48.0, 5.09, 100.0), 1)
        self.assertEqual(sec.subunidades_por_turno(0, 48.0, 5.09, 8.0), 1)

    def test_justo_en_el_limite_no_suma_una_de_mas(self):
        self.assertEqual(sec.subunidades_por_turno(2, 10.0, 2.0, 5.0), 2)


class TestLargoDelLateral(unittest.TestCase):

    def test_la_rejilla_no_pasa_del_largo(self):
        nu, nv = sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0)
        sin = 1150.0 / nu
        nu2, _nv2 = sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0, max_u=100.0)
        self.assertGreater(sin, 100.0)
        self.assertLessEqual(1150.0 / nu2, 100.0 + 1e-9)

    def test_si_ya_cabe_no_cambia_nada(self):
        self.assertEqual(sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0),
                         sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0, max_u=5000.0))

    def test_iguales_suma_columnas_para_que_quepa(self):
        anillo = [(0, 0), (600, 0), (600, 200), (0, 200)]
        op = sec.Opciones(numero=6, iguales=True, largo_max_u=110.0)
        r = sec.construir_iguales(anillo, (0, 0), 0.0, op, area_rectangulo(600, 200), 120_000)
        self.assertEqual(len(r.celdas), 6)
        for esquinas in r.celdas.values():
            us = [p[0] for p in esquinas]
            self.assertLessEqual(max(us) - min(us), 110.0 + 1e-6)

    def test_iguales_avisa_si_no_alcanzan(self):
        anillo = [(0, 0), (600, 0), (600, 200), (0, 200)]
        op = sec.Opciones(numero=3, iguales=True, largo_max_u=110.0)
        r = sec.construir_iguales(anillo, (0, 0), 0.0, op, area_rectangulo(600, 200), 120_000)
        self.assertTrue(any("no caben" in a for a in r.avisos), r.avisos)

    def test_un_largo_negativo_se_rechaza(self):
        self.assertTrue(sec.Opciones(largo_max_u=-1).problemas())


class TestOrdenDesdeLaFuente(unittest.TestCase):

    def setUp(self):
        self.celdas = [(i, j) for j in range(2) for i in range(3)]
        self.centros = {(i, j): (50.0 + 100 * i, 50.0 + 100 * j) for i, j in self.celdas}

    def test_s1_es_la_mas_cercana_y_sigue_en_zigzag(self):
        orden = sec.orden_desde_fuente(self.celdas, self.centros, (320.0, -20.0))
        self.assertEqual(orden, [(2, 0), (1, 0), (0, 0), (0, 1), (1, 1), (2, 1)])

    def test_con_la_fuente_arriba_empieza_por_arriba(self):
        orden = sec.orden_desde_fuente(self.celdas, self.centros, (-20.0, 260.0))
        self.assertEqual(orden[0], (0, 1))
        self.assertEqual(orden[:3], [(0, 1), (1, 1), (2, 1)])
        self.assertEqual(sorted(orden), sorted(self.celdas))


@unittest.skipUnless(T.HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestDeVerdad(T.Base):

    def plan(self, anillo, opciones, **kw):
        feature = T.FeatureFalsa(T.geom_de(anillo))
        return gis_sec.calcular(self.capa, feature, T.HORIZONTAL, opciones, **kw)

    def test_ninguna_pasa_del_largo_del_lateral(self):
        for op in (sec.Opciones(numero=4, largo_max_u=120.0),
                   sec.Opciones(numero=4, iguales=True, largo_max_u=120.0)):
            p = self.plan(T.CUADRADO, op)
            self.assertTrue(p.ok, p.mensajes)
            self.assertEqual(p.largas, 0, [x.area_ha for x in p.piezas])
            for x in p.piezas:
                self.assertLessEqual(gis_sec._largo_u(x.geometria, (0, 0), 0.0), 120.0 + 1e-6)

    def test_con_separacion_larga_se_avisa(self):
        op = sec.Opciones(criterio=sec.POR_SEPARACION, separacion_u=400.0,
                          separacion_v=100.0, largo_max_u=150.0)
        p = self.plan(T.CUADRADO, op)
        self.assertGreater(p.largas, 0)
        self.assertTrue(any("largo máximo" in m for m in p.mensajes))

    def test_numerar_desde_la_fuente(self):
        op = sec.Opciones(numero=8, numeracion="fuente", prefijo="S")
        p = self.plan(T.CUADRADO, op, fuente=(410.0, 210.0))
        s1 = p.piezas[0].geometria.figura.centroid
        # la esquina de la fuente: arriba a la derecha
        self.assertGreater(s1.x, 300.0)
        self.assertGreater(s1.y, 100.0)

    def test_sin_fuente_se_numera_por_filas_y_se_dice(self):
        p = self.plan(T.CUADRADO, sec.Opciones(numero=8, numeracion="fuente"))
        self.assertTrue(p.ok)
        self.assertTrue(any("No hay fuente" in m for m in p.mensajes))

    def test_varias_carreteras(self):
        una = [(-10.0, 100.0), (410.0, 100.0)]
        otra = [(200.0, -10.0), (200.0, 210.0)]
        p = self.plan(T.CUADRADO, sec.Opciones(numero=8), carreteras=[una, otra],
                      ancho_carretera=6.0)
        self.assertTrue(p.ok, p.mensajes)
        carreteras = [c for c in p.calles if c.tipo == "carretera"]
        self.assertEqual(len(carreteras), 2)
        # cruz de 6 m: 400·6 + 200·6 − 36
        self.assertAlmostEqual(p.area_calles_ha * 10_000, 400 * 6 + 200 * 6 - 36, delta=1.0)
        sembrado = sum(x.geometria.area() for x in p.piezas)
        self.assertAlmostEqual(sembrado, 80_000 - (400 * 6 + 200 * 6 - 36), delta=1.0)


if __name__ == "__main__":
    unittest.main()
