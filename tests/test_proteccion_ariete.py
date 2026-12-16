"""Protección frente al golpe de ariete por parada de la bomba.

    python3 tests/test_proteccion_ariete.py

Caso real (uva, 48 ha): al pararse la bomba BB1, la onda bajaba a −27.6 m
(692 m de conducción, 1.45 m/s, parada en 3.3 s < 2L/a). El aviso solo decía
«ponga ventosas». Ahora se elige la protección (ventosas trifuncionales
anti-golpe, calderín antiariete o los dos), se dimensiona el calderín por
columna rígida (Vibert, politrópico) y «Ventosas» pone siempre la de la salida
de la bomba, aunque el cabezal esté en medio, con su DN orientativo.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import ariete as ar                  # noqa: E402
from agroft_hidraulica.core import solver as solver_mod          # noqa: E402
from agroft_hidraulica.core import ventosas as ven               # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba              # noqa: E402
from agroft_hidraulica.core.catalogo import Tuberia              # noqa: E402
from agroft_hidraulica.core.red import (                         # noqa: E402
    Nodo, ParametrosProyecto, Red, TipoNodo, TipoTramo, TipoValvula, Tramo)

PVC250 = Tuberia("PVC", "C-10", '10"', 250.0, 232.0, 10.0, 150.0, 0.0015, espesor_mm=9.0)


def red_bombeo(largo=1500.0, q=0.0612, h=35.0, cabezal=False):
    red = Red(parametros=ParametrosProyecto())
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("W", TipoNodo.BOMBEO, 0, 0, 100.0, carga_fija=100.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 2, 0, 100.0))
    inicio = "B"
    if cabezal:
        red.add_nodo(Nodo("C", TipoNodo.UNION, 3, 0, 100.0))
        red.add_tramo(Tramo("CAB1", TipoTramo.VALVULA, "B", "C", 1.0,
                            valvula=TipoValvula.GPV, etiqueta="Cabezal de riego",
                            diametro_valvula=250.0,
                            curva_valvula=[(0.0, 0.0), (60.0, 5.0), (120.0, 20.0)]))
        inicio = "C"
    red.add_nodo(Nodo("M", TipoNodo.UNION, 3 + largo / 2, 0, 100.0))
    red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 3 + largo, 0, 100.0, demanda_m3s=q))
    red.add_tramo(Tramo("P", TipoTramo.BOMBA, "W", "B", 2.0,
                        bomba=CurvaBomba.de_un_punto(q, h)))
    red.add_tramo(Tramo("I1", TipoTramo.MATRIZ, inicio, "M", largo / 2, tuberia=PVC250))
    red.add_tramo(Tramo("I2", TipoTramo.MATRIZ, "M", "H", largo / 2, tuberia=PVC250))
    return red


def parada(red, **kw):
    solver_mod.resolver(red)
    return next(e for e in ar.analizar(red, **kw) if e.es_parada)


class TestCalderin(unittest.TestCase):

    def test_la_expansion_absorbe_la_energia_de_la_columna(self):
        c = ar.dimensionar_calderin(3.125, 39.98, 29.19, 39.98, p_min_adm=2.0)
        z0, zmin = 39.98 + ar.P_ATM, c.p_vaso_min + ar.P_ATM
        # el trabajo neto del aire es la energía cinética de la columna
        f = ar._f_expansion(z0 / zmin, ar.N_POLITROPICO)
        self.assertAlmostEqual(z0 * c.aire_inicial_m3 * f, 3.125, places=6)
        self.assertAlmostEqual(c.p_min_linea, 2.0)
        self.assertAlmostEqual(c.aire_max_m3, c.aire_inicial_m3 * (z0 / zmin) ** (1 / 1.2))
        self.assertAlmostEqual(c.volumen_total_m3, c.aire_max_m3 / 0.8)
        # el caso real: un depósito de medio metro cúbico, más o menos
        self.assertGreater(c.litros, 350)
        self.assertLess(c.litros, 650)
        # al volver la columna sube por encima de la de marcha
        self.assertGreater(c.p_max_linea, 39.98)

    def test_mas_margen_pide_mas_calderin(self):
        a = ar.dimensionar_calderin(3.0, 40.0, 30.0, 40.0, p_min_adm=0.0)
        b = ar.dimensionar_calderin(3.0, 40.0, 30.0, 40.0, p_min_adm=10.0)
        self.assertGreater(b.volumen_total_m3, a.volumen_total_m3)

    def test_sin_presion_de_sobra_no_hay_calderin(self):
        self.assertIsNone(ar.dimensionar_calderin(3.0, 40.0, 1.0, 40.0, p_min_adm=2.0))
        self.assertIsNone(ar.dimensionar_calderin(0.0, 40.0, 30.0, 40.0))
        self.assertIsNone(ar.dimensionar_calderin(3.0, None, 30.0, 40.0))

    def test_integrado_sin_rozamiento_es_vibert(self):
        L, A, q0 = 692.0, 0.0422, 0.0612
        v = q0 / A
        inercia = L * A * v * v / (2 * ar.G)
        vibert = ar.dimensionar_calderin(inercia, 39.98, 29.19, 39.98, 2.0)
        num = ar.dimensionar_calderin(inercia, 39.98, 29.19, 39.98, 2.0,
                                      inertancia=L / (ar.G * A), caudal=q0, hf=1e-6)
        self.assertTrue(num.con_rozamiento)
        self.assertAlmostEqual(num.aire_inicial_m3, vibert.aire_inicial_m3,
                               delta=0.01 * vibert.aire_inicial_m3)
        self.assertAlmostEqual(num.p_max_linea, vibert.p_max_linea, delta=0.5)

    def test_el_rozamiento_baja_la_sobrepresion_de_vuelta(self):
        L, A, q0 = 692.0, 0.0422, 0.0612
        v = q0 / A
        inercia = L * A * v * v / (2 * ar.G)
        liso = ar.dimensionar_calderin(inercia, 39.98, 29.19, 39.98, 2.0,
                                       inertancia=L / (ar.G * A), caudal=q0, hf=1e-6)
        real = ar.dimensionar_calderin(inercia, 39.98, 29.19, 39.98, 2.0,
                                       inertancia=L / (ar.G * A), caudal=q0, hf=6.7)
        self.assertLess(real.p_max_linea, liso.p_max_linea - 10.0)
        self.assertAlmostEqual(real.p_min_linea, 2.0, delta=0.05)

    def test_tobera_si_la_vuelta_pasa_la_clase(self):
        L, A, q0 = 692.0, 0.0422, 0.0612
        v = q0 / A
        inercia = L * A * v * v / (2 * ar.G)
        c = ar.dimensionar_calderin(inercia, 39.98, 29.19, 39.98, 2.0,
                                    inertancia=L / (ar.G * A), caudal=q0, hf=6.7, pn=60.0)
        self.assertGreater(c.tobera_m, 0.0)
        self.assertGreater(c.p_max_sin_tobera, 60.0)
        self.assertLessEqual(c.p_max_linea, 60.0 + 0.05)
        sin = ar.dimensionar_calderin(inercia, 39.98, 29.19, 39.98, 2.0,
                                      inertancia=L / (ar.G * A), caudal=q0, hf=6.7, pn=200.0)
        self.assertEqual(sin.tobera_m, 0.0)

    def test_calderin_muy_chico_no_revienta(self):
        """Caso real: en un turno, la búsqueda probaba un aire tan chico que un paso
        intermedio lo dejaba negativo y salía un número complejo."""
        zmin, zmax = ar._oscilar(5000.0, 0.06, 5.0, 50.0, 1e-5, 1.2)
        self.assertIsInstance(zmin, float)
        self.assertIsInstance(zmax, float)

    def test_inercia_de_la_conduccion(self):
        red = red_bombeo()
        e = parada(red)
        area = math.pi * 0.232 ** 2 / 4
        v = red.tramos["I1"].velocidad
        self.assertAlmostEqual(e.inercia, 1500 * area * v * v / (2 * ar.G), places=4)
        self.assertIsNotNone(e.calderin)
        self.assertTrue(e.calderin.con_rozamiento)


class TestProteccion(unittest.TestCase):

    def test_sin_proteccion_avisa_y_sugiere_calderin(self):
        e = parada(red_bombeo())
        self.assertTrue(e.depresion_peligrosa)
        texto = " ".join(ar.mensajes([e]))
        self.assertIn("ventosas trifuncionales anti-golpe", texto)
        self.assertIn("calderín antiariete de unos", texto)
        self.assertEqual(ar.mensajes_proteccion([e]), [])

    def test_con_calderin_no_hay_depresion(self):
        e = parada(red_bombeo(), proteccion="calderin", p_min_adm=2.0)
        self.assertTrue(e.con_calderin)
        self.assertAlmostEqual(e.p_min, 2.0)
        self.assertFalse(e.depresion_peligrosa)
        self.assertLess(e.p_min_sin_proteccion, -8.0)
        self.assertFalse(any("depresión" in m for m in ar.mensajes([e])))
        info = " ".join(ar.mensajes_proteccion([e]))
        self.assertIn("Calderín antiariete para la parada de la bomba P", info)
        self.assertIn("no baja de 2.0 m", info)
        self.assertIn("calderín antiariete", ar.tabla_html([e]))

    def test_con_ventosas_la_depresion_se_corta(self):
        e = parada(red_bombeo(), proteccion="ventosas")
        self.assertAlmostEqual(e.p_min, ar.P_VENTOSA)
        self.assertFalse(e.depresion_peligrosa)
        self.assertIn("entre dos ventosas", " ".join(ar.mensajes_proteccion([e])))

    def test_la_proteccion_sale_de_los_parametros(self):
        red = red_bombeo()
        red.parametros.proteccion_ariete = "calderin_ventosas"
        red.parametros.presion_min_transitorio = 5.0
        e = parada(red)
        self.assertTrue(e.con_calderin and e.con_ventosas)
        self.assertAlmostEqual(e.p_min, 5.0)

    def test_el_cierre_de_valvula_no_se_protege(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        cierre = [e for e in ar.analizar(red, 0.5, proteccion="calderin") if not e.es_parada]
        self.assertTrue(cierre)
        self.assertFalse(cierre[0].con_calderin)


class TestVentosaDeLaBomba(unittest.TestCase):

    def test_con_el_cabezal_en_medio_tambien_sale(self):
        red = red_bombeo(cabezal=True)
        self.assertIn("C", ven.salidas_de_bomba(red))
        res = ven.ubicar(red, antigolpe=True)
        bomba = [a for a in res.accesorios if a.motivo == "a la salida de la bomba"]
        self.assertEqual(len(bomba), 1)
        self.assertEqual(bomba[0].dn, "DN 100")         # 10" → DN 80, un paso más
        self.assertTrue(bomba[0].antigolpe)
        self.assertEqual(bomba[0].descripcion, "Ventosa de admisión y expulsión anti-golpe")
        self.assertIn("<th>DN</th>", ven.tabla_html(res))

    def test_dn_orientativo(self):
        self.assertEqual(ven.dn_ventosa(90.0), "DN 25")
        self.assertEqual(ven.dn_ventosa(150.0), "DN 50")
        self.assertEqual(ven.dn_ventosa(232.0), "DN 80")
        self.assertEqual(ven.dn_ventosa(232.0, un_paso_mas=True), "DN 100")
        self.assertEqual(ven.dn_ventosa(None), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
