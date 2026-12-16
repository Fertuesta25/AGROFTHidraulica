"""Dividir el fundo (0.92.1): turnos al partir, calles con superficies iguales."""

from __future__ import annotations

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

IRREGULAR = [(0, 0), (420, 0), (380, 260), (150, 300), (0, 220)]


class TestTurnoDe(unittest.TestCase):

    def test_consecutivos(self):
        self.assertEqual([sec.turno_de(i, 9, 3) for i in range(9)],
                         [1, 1, 1, 2, 2, 2, 3, 3, 3])
        # 9 en 4: lo más parejo posible
        cuenta = [sum(1 for i in range(9) if sec.turno_de(i, 9, 4) == t) for t in (1, 2, 3, 4)]
        self.assertEqual(sorted(cuenta), [2, 2, 2, 3])

    def test_alternados(self):
        self.assertEqual([sec.turno_de(i, 6, 3, "alternados") for i in range(6)],
                         [1, 2, 3, 1, 2, 3])

    def test_sin_turnos(self):
        self.assertEqual(sec.turno_de(0, 5, 0), 0)


@unittest.skipUnless(T.HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestDeVerdad(T.Base):

    def plan(self, anillo, opciones):
        return gis_sec.calcular(self.capa, T.FeatureFalsa(T.geom_de(anillo)), T.HORIZONTAL,
                                opciones)

    def test_calles_con_superficies_iguales_por_debajo_del_medio_por_ciento(self):
        """Antes de la 0.92.1 las calles dejaban hasta un 6 % de diferencia."""
        for anillo in (T.EN_L, IRREGULAR, T.CUADRADO):
            for n in (8, 12, 20):
                op = sec.Opciones(numero=n, iguales=True, calle_paralela=6.0,
                                  calle_perpendicular=6.0)
                p = self.plan(anillo, op)
                areas = [x.area_ha for x in p.piezas]
                self.assertEqual(len(areas), n)
                media = sum(areas) / n
                self.assertLess((max(areas) - min(areas)) / media, 0.005, (anillo, n, areas))

    def test_turnos_consecutivos_y_escritos(self):
        op = sec.Opciones(numero=8, iguales=True, turnos=4, prefijo="S")
        p = self.plan(T.CUADRADO, op)
        self.assertEqual([x.turno for x in p.piezas], [1, 1, 2, 2, 3, 3, 4, 4])
        self.assertIn("4 turnos de 2.00 a 2.00 ha", p.resumen())
        _f, res = self.partir(T.CUADRADO, T.HORIZONTAL, opciones=op)
        self.assertEqual([f.attrs.get("turno") for f in self.capa.escritos],
                         ["T1", "T1", "T2", "T2", "T3", "T3", "T4", "T4"])

    def test_turnos_alternados(self):
        op = sec.Opciones(numero=6, iguales=True, turnos=3, modo_turnos="alternados")
        p = self.plan(T.CUADRADO, op)
        self.assertEqual([x.turno for x in p.piezas], [1, 2, 3, 1, 2, 3])

    def test_si_no_es_multiplo_se_avisa(self):
        p = self.plan(T.CUADRADO, sec.Opciones(numero=7, iguales=True, turnos=3))
        self.assertTrue(any("no se reparten igual" in m for m in p.mensajes), p.mensajes)

    def test_carretera_que_parte_el_fundo_con_superficies_iguales(self):
        """0.93: cada parte se reparte aparte; nada queda a caballo de la carretera."""
        carretera = [(-10.0, 120.0), (410.0, 120.0)]
        p = gis_sec.calcular(self.capa, T.FeatureFalsa(T.geom_de(T.CUADRADO)), T.HORIZONTAL,
                             sec.Opciones(numero=8, iguales=True), carreteras=[carretera],
                             ancho_carretera=6.0)
        self.assertTrue(p.ok, p.mensajes)
        self.assertEqual(p.partidos, 0)
        self.assertEqual(p.subunidades, 8)
        # iguales dentro de cada parte (5 abajo, 3 arriba); entre partes difieren
        # lo que obliga a repartir enteros: 4.68 ha / 5 y 3.08 ha / 3
        abajo = [x.area_ha for x in p.piezas if x.geometria.figura.centroid.y < 120]
        arriba = [x.area_ha for x in p.piezas if x.geometria.figura.centroid.y > 120]
        self.assertEqual((len(abajo), len(arriba)), (5, 3))
        for grupo in (abajo, arriba):
            self.assertLess((max(grupo) - min(grupo)) / min(grupo), 0.01, grupo)
        # ninguna pieza pisa la carretera
        franja = T.GeomGEOS(T.Polygon([(0, 117), (400, 117), (400, 123), (0, 123)]))
        for x in p.piezas:
            self.assertLess(x.geometria.intersection(franja).area(), 1e-6)

    def test_repartir_entre_partes(self):
        self.assertEqual(sec.repartir_entre_partes(8, [60.0, 20.0, 20.0]), [4, 2, 2])
        self.assertEqual(sum(sec.repartir_entre_partes(9, [50.0, 30.0, 20.0])), 9)
        # una parte diminuta lleva una igual
        self.assertEqual(sec.repartir_entre_partes(4, [99.0, 1.0]), [3, 1])
        # la mayor subunidad, lo menor posible
        self.assertEqual(sec.repartir_entre_partes(4, [30.0, 10.0]), [3, 1])

    def test_sin_turnos_no_se_escribe_el_campo(self):
        _f, _res = self.partir(T.CUADRADO, T.HORIZONTAL, opciones=sec.Opciones(numero=4))
        self.assertTrue(all("turno" not in f.attrs for f in self.capa.escritos))


if __name__ == "__main__":
    unittest.main()
