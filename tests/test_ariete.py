"""Golpe de ariete: celeridad, Joukowsky, Michaud y Mendiluce.

    python3 tests/test_ariete.py

Los números de comparación se sacan aquí a mano, con las fórmulas de los
libros escritas otra vez, para que un error del módulo no se pueda esconder
detrás de la misma cuenta.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from core import ariete as ar                # noqa: E402
from core import solver as solver_mod        # noqa: E402
from core.bomba import CurvaBomba            # noqa: E402
from core.catalogo import Tuberia            # noqa: E402
from core.red import (                       # noqa: E402
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

#: PVC 110 mm clase 10: pared de 5.3 mm (NTP-ISO 4422).
PVC110 = Tuberia("PVC", "C-10", "110 mm", 110.0, 99.4, 10.0, 150.0, 0.0015,
                 espesor_mm=5.3)
PVC110_C5 = Tuberia("PVC", "C-5", "110 mm", 110.0, 104.6, 5.0, 150.0, 0.0015,
                    espesor_mm=2.7)


def a_mano(e_pa: float, d_e: float) -> float:
    return math.sqrt(2.19e9 / 998.2) / math.sqrt(1 + 2.19e9 / e_pa * d_e)


class TestCeleridad(unittest.TestCase):

    def test_pvc_con_espesor(self):
        self.assertAlmostEqual(ar.celeridad(PVC110), a_mano(3.0e9, 99.4 / 5.3), places=6)
        self.assertTrue(350 < ar.celeridad(PVC110) < 450)

    def test_pe_por_su_sdr(self):
        pe = Tuberia("PE 100", "PN 10", "90 mm", 90.0, 79.2, 10.0, 150.0, 0.007, sdr=17)
        self.assertAlmostEqual(ar.celeridad(pe), a_mano(1.1e9, 15.0), places=6)

    def test_sin_espesor_ni_sdr_sale_de_los_diametros(self):
        t = Tuberia("PVC", "C-10", "x", 110.0, 99.4, 10.0, 150.0, 0.0015)
        self.assertAlmostEqual(ar.celeridad(t), a_mano(3.0e9, 99.4 / 5.3), places=6)

    def test_el_acero_es_mucho_mas_rapido_que_el_plastico(self):
        hg = Tuberia("HG", "SCH-40", '4"', 114.3, 102.3, 60.0, 120.0, 0.15,
                     espesor_mm=6.0)
        self.assertGreater(ar.celeridad(hg), 1100)
        self.assertGreater(ar.celeridad(hg), 2.5 * ar.celeridad(PVC110))

    def test_material_desconocido_no_inventa(self):
        raro = Tuberia("Bambú", "x", "x", 110.0, 99.4, 10.0, 150.0, 0.0015)
        self.assertIsNone(ar.celeridad(raro))

    def test_el_prefijo_encuentra_el_material(self):
        self.assertEqual(ar.modulo_material("pe 100 pn10"), 1.1e9)
        self.assertEqual(ar.modulo_material("PVC-U"), 3.0e9)


class TestFormulas(unittest.TestCase):

    def test_joukowsky(self):
        self.assertAlmostEqual(ar.joukowsky(400.0, 1.5), 400 * 1.5 / ar.G)

    def test_michaud(self):
        self.assertAlmostEqual(ar.michaud(1000.0, 1.5, 10.0), 2 * 1000 * 1.5 / (ar.G * 10))

    def test_mendiluce_caso_de_libro(self):
        # L = 1000, v = 1.5, Hm = 50 → Hm/L = 0.05 → C = 1; K = 1.5
        esperado = 1.0 + 1.5 * 1000 * 1.5 / (ar.G * 50)
        self.assertAlmostEqual(ar.tiempo_parada_mendiluce(1000, 1.5, 50), esperado)

    def test_mendiluce_coeficientes_de_tabla(self):
        self.assertEqual(ar._k_mendiluce(300), 2.0)
        self.assertEqual(ar._k_mendiluce(1000), 1.5)
        self.assertEqual(ar._k_mendiluce(3000), 1.0)
        self.assertAlmostEqual(ar._c_mendiluce(0.10), 1.0)
        self.assertAlmostEqual(ar._c_mendiluce(0.30), 0.6)
        self.assertAlmostEqual(ar._c_mendiluce(0.45), 0.0)

    def test_una_bomba_de_mucha_altura_para_casi_de_golpe(self):
        self.assertLess(ar.tiempo_parada_mendiluce(200, 1.0, 120),
                        ar.tiempo_parada_mendiluce(200, 1.0, 20))


def red_bombeo(largo: float = 1000.0, tubo: Tuberia = PVC110, q: float = 0.012,
               h: float = 50.0) -> Red:
    """Pozo → bomba → impulsión de `largo` → hidrante, todo a la misma cota."""
    red = Red(parametros=ParametrosProyecto())
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("W", TipoNodo.BOMBEO, 0, 0, 100.0, carga_fija=100.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 2, 0, 100.0))
    red.add_nodo(Nodo("M", TipoNodo.UNION, 2 + largo / 2, 0, 100.0))
    red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 2 + largo, 0, 100.0, demanda_m3s=q))
    red.add_tramo(Tramo("P", TipoTramo.BOMBA, "W", "B", 2.0,
                        bomba=CurvaBomba.de_un_punto(q, h)))
    red.add_tramo(Tramo("I1", TipoTramo.IMPULSION, "B", "M", largo / 2, tuberia=tubo))
    red.add_tramo(Tramo("I2", TipoTramo.MATRIZ, "M", "H", largo / 2, tuberia=tubo))
    return red


class TestEscenarios(unittest.TestCase):

    def test_sin_calcular_no_hay_escenarios(self):
        self.assertEqual(ar.analizar(red_bombeo()), [])

    def test_la_conduccion_sigue_impulsion_y_matriz(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        self.assertEqual(ar.conduccion(red, "B"), ["I1", "I2"])

    def test_la_conduccion_elige_la_rama_de_mas_caudal(self):
        red = red_bombeo()
        red.add_nodo(Nodo("X", TipoNodo.HIDRANTE, 600, 50, 100.0, demanda_m3s=0.001))
        red.add_tramo(Tramo("R", TipoTramo.MATRIZ, "M", "X", 50.0, tuberia=PVC110))
        solver_mod.resolver(red)
        self.assertEqual(ar.conduccion(red, "B"), ["I1", "I2"])

    def test_atraviesa_el_cabezal(self):
        """Caso real (uva, 48 ha): bomba, cabezal (GPV) y matriz. La conducción
        se cortaba en el cabezal y salía «No hay conducción que analizar»."""
        from core.red import TipoValvula
        red = red_bombeo()
        red.add_nodo(Nodo("C", TipoNodo.UNION, 3, 0, 100.0))
        red.tramos["I1"].nodo_ini = "C"
        red.add_tramo(Tramo("CAB1", TipoTramo.VALVULA, "B", "C", 1.0,
                            valvula=TipoValvula.GPV, etiqueta="Cabezal de riego",
                            diametro_valvula=100.0,
                            curva_valvula=[(0.0, 0.0), (12.0, 8.0), (30.0, 40.0)]))
        solver_mod.resolver(red)
        self.assertEqual(ar.conduccion(red, "B"), ["I1", "I2"])
        maniobras = [e.maniobra for e in ar.analizar(red)]
        self.assertIn("parada de la bomba P", maniobras)
        self.assertIn("cierre de válvula al final", maniobras)

    def test_otra_valvula_si_corta(self):
        from core.red import TipoValvula
        red = red_bombeo()
        red.add_nodo(Nodo("C", TipoNodo.UNION, 3, 0, 100.0))
        red.tramos["I1"].nodo_ini = "C"
        red.add_tramo(Tramo("V", TipoTramo.VALVULA, "B", "C", 1.0,
                            valvula=TipoValvula.PRV, consigna=30.0, diametro_valvula=100.0))
        solver_mod.resolver(red)
        self.assertEqual(ar.conduccion(red, "B"), [])

    def test_parada_de_bomba_con_mendiluce(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        esc = [e for e in ar.analizar(red) if e.maniobra.startswith("parada")]
        self.assertEqual(len(esc), 1)
        e = esc[0]
        v = red.tramos["I1"].velocidad
        hm = -red.tramos["P"].hf
        t = ar.tiempo_parada_mendiluce(1000.0, v, hm)
        self.assertAlmostEqual(e.tiempo, t)
        self.assertAlmostEqual(e.largo, 1000.0)
        a = ar.celeridad(PVC110)
        self.assertAlmostEqual(e.celeridad, a)
        if t < 2000.0 / a:
            self.assertAlmostEqual(e.sobrepresion, a * v / ar.G)
        else:
            self.assertAlmostEqual(e.sobrepresion, 2000.0 * v / (ar.G * t))

    def test_cierre_rapido_es_joukowsky_y_lento_michaud(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        a = ar.celeridad(PVC110)
        v = red.tramos["I1"].velocidad
        rapido = [e for e in ar.analizar(red, 1.0) if e.maniobra.startswith("cierre")][0]
        self.assertTrue(rapido.rapido)
        self.assertAlmostEqual(rapido.sobrepresion, a * v / ar.G)
        lento = [e for e in ar.analizar(red, 60.0) if e.maniobra.startswith("cierre")][0]
        self.assertFalse(lento.rapido)
        self.assertAlmostEqual(lento.sobrepresion, 2 * 1000 * v / (ar.G * 60))
        self.assertAlmostEqual(lento.largo_critico, a * 60 / 2)

    def test_la_serie_mezcla_celeridades_por_tiempo_de_viaje(self):
        red = red_bombeo()
        red.tramos["I2"].tuberia = PVC110_C5
        solver_mod.resolver(red)
        e = ar.analizar(red, 1.0)[-1]
        a1, a2 = ar.celeridad(PVC110), ar.celeridad(PVC110_C5)
        self.assertAlmostEqual(e.celeridad, 1000.0 / (500 / a1 + 500 / a2))
        self.assertEqual(e.pn_min, 5.0 * 10.197)
        self.assertEqual(e.tramo_debil, "I2")

    def test_un_cierre_brusco_sobre_clase_corta_avisa(self):
        red = red_bombeo(tubo=PVC110_C5, q=0.015)
        solver_mod.resolver(red)
        escenarios = ar.analizar(red, 1.0)
        cierre = [e for e in escenarios if e.maniobra.startswith("cierre")][0]
        self.assertTrue(cierre.excede_pn)
        textos = ar.mensajes(escenarios)
        self.assertTrue(any("cierre de válvula" in t for t in textos), textos)

    def test_un_cierre_lento_no_avisa(self):
        red = red_bombeo(tubo=PVC110, q=0.008, h=30.0)
        solver_mod.resolver(red)
        cierre = [e for e in ar.analizar(red, 120.0) if e.maniobra.startswith("cierre")][0]
        self.assertFalse(cierre.excede_pn)
        self.assertFalse(cierre.depresion_peligrosa)

    def test_por_gravedad_solo_hay_cierre(self):
        red = Red(parametros=ParametrosProyecto())
        red.parametros.incluir_perdidas_locales = False
        red.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, 100.0, carga_fija=100.0))
        red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 500, 0, 60.0, demanda_m3s=0.01))
        red.add_tramo(Tramo("T", TipoTramo.MATRIZ, "R", "H", 500.0, tuberia=PVC110))
        solver_mod.resolver(red)
        escenarios = ar.analizar(red)
        self.assertEqual([e.maniobra for e in escenarios], ["cierre de válvula al final"])

    def test_la_tabla(self):
        red = red_bombeo()
        solver_mod.resolver(red)
        html = ar.tabla_html(ar.analizar(red))
        self.assertIn("parada de la bomba P", html)
        self.assertIn("No hay conducción", ar.tabla_html([]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
