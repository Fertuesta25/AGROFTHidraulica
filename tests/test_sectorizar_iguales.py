"""Dividir el fundo (0.90.2): superficies iguales, tope al fundir y vista previa."""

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

from agroft_hidraulica.core import sectorizar as sec         # noqa: E402
from agroft_hidraulica.gis import sectorizar as gis_sec      # noqa: E402


def area_rectangulo(ancho, alto):
    """area_local de un fundo rectangular [0, ancho] x [0, alto], sin GEOS."""
    def area(u0, u1, v0, v1):
        du = max(0.0, min(u1, ancho) - max(u0, 0.0))
        dv = max(0.0, min(v1, alto) - max(v0, 0.0))
        return du * dv
    return area


def area_triangulo(base, alto):
    """Triángulo rectángulo (0,0)-(base,0)-(0,alto): integra por franjas."""
    def area(u0, u1, v0, v1, pasos=400):
        u0, u1 = max(0.0, u0), min(base, u1)
        if u1 <= u0:
            return 0.0
        h = (u1 - u0) / pasos
        total = 0.0
        for k in range(pasos):
            u = u0 + (k + 0.5) * h
            techo = alto * (1 - u / base)
            total += max(0.0, min(v1, techo) - max(v0, 0.0)) * h
        return total
    return area


class TestCortesIguales(unittest.TestCase):

    def test_en_un_rectangulo_son_los_de_siempre(self):
        a = area_rectangulo(400, 200)
        cortes = sec.cortes_iguales(0, 400, [1, 1, 1, 1], lambda x0, x1: a(x0, x1, 0, 200))
        for c, esperado in zip(cortes, (0, 100, 200, 300, 400)):
            self.assertAlmostEqual(c, esperado, places=3)

    def test_en_un_triangulo_las_franjas_se_ensanchan(self):
        a = area_triangulo(300, 200)
        cortes = sec.cortes_iguales(0, 300, [1, 1, 1], lambda x0, x1: a(x0, x1, 0, 200))
        tramos = [a(cortes[k], cortes[k + 1], 0, 200) for k in range(3)]
        for t in tramos:
            self.assertAlmostEqual(t, sum(tramos) / 3, delta=sum(tramos) * 0.002)
        anchos = [cortes[k + 1] - cortes[k] for k in range(3)]
        self.assertLess(anchos[0], anchos[1])
        self.assertLess(anchos[1], anchos[2])

    def test_los_pesos_reparten_en_proporcion(self):
        a = area_rectangulo(300, 100)
        cortes = sec.cortes_iguales(0, 300, [1, 2], lambda x0, x1: a(x0, x1, 0, 100))
        self.assertAlmostEqual(cortes[1], 100.0, places=3)

    def test_las_filas_sobrantes_van_a_las_columnas_mas_altas(self):
        self.assertEqual(sec.filas_por_columna(7, 3, [10, 30, 20]), [2, 3, 2])
        self.assertEqual(sum(sec.filas_por_columna(11, 4, [1, 1, 1, 1])), 11)


class TestConstruirIguales(unittest.TestCase):

    def test_sale_justo_el_numero_pedido(self):
        anillo = [(0, 0), (300, 0), (0, 200)]
        a = area_triangulo(300, 200)
        for n in (5, 7, 8, 13):
            r = sec.construir_iguales(anillo, (0, 0), 0.0, sec.Opciones(numero=n, iguales=True),
                                      a, 300 * 200 / 2)
            self.assertEqual(len(r.celdas), n, n)

    def test_por_superficie(self):
        anillo = [(0, 0), (400, 0), (400, 200), (0, 200)]
        op = sec.Opciones(criterio=sec.POR_SUPERFICIE, superficie_ha=1.0, iguales=True)
        r = sec.construir_iguales(anillo, (0, 0), 0.0, op, area_rectangulo(400, 200), 80_000)
        self.assertEqual(len(r.celdas), 8)


@unittest.skipUnless(T.HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestIgualesDeVerdad(T.Base):
    """Con GEOS: el fundo en L, que con rejilla regular deja retales."""

    def test_en_ele_todas_miden_lo_mismo(self):
        for n in (6, 9, 12):
            self.capa = T.CapaFalsa()
            _f, res = self.partir(T.EN_L, T.HORIZONTAL,
                                  opciones=sec.Opciones(numero=n, iguales=True))
            self.assertTrue(res.ok, res.mensajes)
            self.assertEqual(len(res.ids), n, res.ids)
            media = sum(res.areas_ha) / n
            for a in res.areas_ha:
                self.assertAlmostEqual(a, media, delta=media * 0.01)

    def test_regular_en_ele_no_las_da_iguales(self):
        """El contraste: sin «iguales» el mismo fundo da tamaños dispares."""
        _f, res = self.partir(T.EN_L, T.HORIZONTAL, opciones=sec.Opciones(numero=9))
        self.assertGreater(max(res.areas_ha) / min(res.areas_ha), 1.2)

    def test_iguales_no_pierde_superficie(self):
        area = T.geom_de(T.EN_L).area() / 10_000.0
        linea = [(0.0, 0.0), (math.cos(math.radians(31.0)), math.sin(math.radians(31.0)))]
        _f, res = self.partir(T.EN_L, linea, opciones=sec.Opciones(numero=10, iguales=True))
        self.assertAlmostEqual(self.superficie_escrita(), area, places=6)

    def test_iguales_con_calles(self):
        op = sec.Opciones(numero=8, iguales=True, calle_paralela=6.0, calle_perpendicular=6.0)
        _f, res = self.partir(T.CUADRADO, T.HORIZONTAL, opciones=op)
        self.assertTrue(res.ok, res.mensajes)
        self.assertEqual(len(res.ids), 8)
        media = sum(res.areas_ha) / 8
        for a in res.areas_ha:
            self.assertAlmostEqual(a, media, delta=media * 0.01)
        self.assertTrue(res.calles)

    def test_franjas_iguales(self):
        op = sec.Opciones(numero=5, iguales=True, modo=sec.FRANJAS_PARALELAS)
        _f, res = self.partir(T.EN_L, T.HORIZONTAL, opciones=op)
        self.assertEqual(len(res.ids), 5)
        media = sum(res.areas_ha) / 5
        for a in res.areas_ha:
            self.assertAlmostEqual(a, media, delta=media * 0.01)


@unittest.skipUnless(T.HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestTopeDeVerdad(T.Base):

    def test_ninguna_pasa_del_tope(self):
        """El error de la 0.90.1: con fusión al 50 % salía una subunidad muy mayor."""
        for tope in (0.0, 0.15, 0.3):
            self.capa = T.CapaFalsa()
            op = sec.Opciones(fraccion_retal=0.5, tope_fusion=tope, **T.POR_PASO)
            _f, res = self.partir(T.EN_L, T.HORIZONTAL, opciones=op)
            entera = 150 * 150 / 10_000.0
            for a in res.areas_ha:
                self.assertLessEqual(a, entera * (1 + tope) + 1e-9, (tope, res.areas_ha))

    def test_los_que_no_caben_se_avisan(self):
        op = sec.Opciones(fraccion_retal=0.5, tope_fusion=0.0, **T.POR_PASO)
        _f, res = self.partir(T.EN_L, T.HORIZONTAL, opciones=op)
        self.assertTrue(any("no se fundieron" in m for m in res.mensajes), res.mensajes)


@unittest.skipUnless(T.HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestCalcularSinEscribir(T.Base):

    def test_calcular_no_toca_la_capa(self):
        feature = T.FeatureFalsa(T.geom_de(T.CUADRADO))
        plan = gis_sec.calcular(self.capa, feature, T.HORIZONTAL, sec.Opciones(numero=8))
        self.assertTrue(plan.ok)
        self.assertEqual(len(plan.piezas), 8)
        self.assertEqual(self.capa.escritos, [])
        self.assertIn("8 subunidades", plan.resumen())

    def test_lo_escrito_es_lo_previsto(self):
        feature = T.FeatureFalsa(T.geom_de(T.EN_L))
        op = sec.Opciones(numero=9)
        plan = gis_sec.calcular(self.capa, feature, T.HORIZONTAL, op)
        _f, res = self.partir(T.EN_L, T.HORIZONTAL, opciones=op)
        self.assertEqual(res.ids, [p.etiqueta for p in plan.piezas])
        self.assertEqual(res.areas_ha, [p.area_ha for p in plan.piezas])


if __name__ == "__main__":
    unittest.main()
