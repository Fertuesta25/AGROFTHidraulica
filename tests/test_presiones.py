"""Presión nominal: la de trabajo y la de la red parada con la bomba en cierre.

    python3 tests/test_presiones.py

Las presiones esperadas se escriben a mano, desde las cotas y la curva: si el
módulo y la prueba compartieran la cuenta, un error común pasaría inadvertido.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from core import presiones as pres          # noqa: E402
from core import revision as rev            # noqa: E402
from core import solver as solver_mod       # noqa: E402
from core.bomba import CurvaBomba           # noqa: E402
from core.catalogo import Tuberia           # noqa: E402
from core.red import (                      # noqa: E402
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    TipoValvula,
    Tramo,
)


def tubo(pn_bar: float, clase: str = "") -> Tuberia:
    return Tuberia(
        material="PVC", clase=clase or f"C-{pn_bar:g}", nominal='2"', de_mm=63.0,
        di_mm=57.0, pn_bar=pn_bar, c_hw=150.0, rug_mm=0.0015,
    )


def red_por_gravedad(cota_baja: float = 40.0, pn_bar: float = 5.0) -> Red:
    """Reservorio a 100 m → tubería → hidrante a `cota_baja`."""
    red = Red(parametros=ParametrosProyecto())
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, 100.0, carga_fija=100.0))
    red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 500, 0, cota_baja, demanda_m3s=0.002))
    red.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R", "H", 500.0, tuberia=tubo(pn_bar)))
    return red


def red_con_bomba(h_diseno: float = 45.0, cota_baja: float = 70.0,
                  pn_bar: float = 5.0) -> Red:
    """Pozo (lámina a 90) → bomba → matriz que baja a `cota_baja` → hidrante."""
    red = Red(parametros=ParametrosProyecto())
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("W", TipoNodo.BOMBEO, 0, 0, 100.0, carga_fija=90.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 2, 0, 100.0))
    red.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 800, 0, cota_baja, demanda_m3s=0.010))
    red.add_tramo(Tramo("P", TipoTramo.BOMBA, "W", "B", 2.0,
                        bomba=CurvaBomba.de_un_punto(0.010, h_diseno)))
    red.add_tramo(Tramo("M", TipoTramo.MATRIZ, "B", "H", 800.0,
                        tuberia=Tuberia("PVC", f"C-{pn_bar:g}", '4"', 110.0, 101.6,
                                        pn_bar, 150.0, 0.0015)))
    return red


class TestPresionNominal(unittest.TestCase):

    def test_un_bar_son_diez_metros_y_pico(self):
        self.assertAlmostEqual(pres.pn_mca(Tramo("x", TipoTramo.MATRIZ, "a", "b", 1,
                                                 tuberia=tubo(10.0))), 101.97)

    def test_sin_tubo_no_hay_pn(self):
        self.assertIsNone(pres.pn_mca(Tramo("x", TipoTramo.MATRIZ, "a", "b", 1)))


class TestLaRedParada(unittest.TestCase):

    def test_por_gravedad_la_estatica_es_el_desnivel(self):
        p = pres.presiones_estaticas(red_por_gravedad(cota_baja=40.0))
        self.assertAlmostEqual(p["H"], 60.0)
        self.assertAlmostEqual(p["R"], 0.0)

    def test_la_bomba_en_cierre_suma_su_altura_de_cierre(self):
        # lámina a 90, cierre = 1.33 × 45 = 59.85, hidrante a cota 70
        p = pres.presiones_estaticas(red_con_bomba(h_diseno=45.0, cota_baja=70.0))
        self.assertAlmostEqual(p["H"], 90.0 + 1.33 * 45.0 - 70.0, places=6)

    def test_el_ajuste_de_velocidad_escala_con_n_al_cuadrado(self):
        red = red_con_bomba(h_diseno=45.0, cota_baja=70.0)
        red.tramos["P"].velocidad_bomba = 0.9
        p = pres.presiones_estaticas(red)
        self.assertAlmostEqual(p["H"], 90.0 + 0.81 * 1.33 * 45.0 - 70.0, places=6)

    def test_la_bomba_no_empuja_hacia_atras(self):
        """Un nodo aguas arriba de la bomba no recibe su altura de cierre."""
        red = red_con_bomba()
        red.add_nodo(Nodo("A", TipoNodo.UNION, -5, 0, 95.0))
        red.add_tramo(Tramo("S", TipoTramo.IMPULSION, "A", "W", 5.0, tuberia=tubo(10)))
        p = pres.presiones_estaticas(red)
        self.assertAlmostEqual(p["A"], 90.0 - 95.0)

    def test_una_reductora_limita_la_presion_aguas_abajo(self):
        red = red_por_gravedad(cota_baja=40.0)
        # R → T1 → N → PRV(20 m) → H2 a cota 30
        red.add_nodo(Nodo("N", TipoNodo.UNION, 510, 0, 40.0))
        red.add_nodo(Nodo("H2", TipoNodo.HIDRANTE, 600, 0, 30.0, demanda_m3s=0.001))
        red.add_tramo(Tramo("T2", TipoTramo.MATRIZ, "H", "N", 10.0, tuberia=tubo(10)))
        red.add_tramo(Tramo("V", TipoTramo.VALVULA, "N", "H2", 0.0,
                            valvula=TipoValvula.PRV, consigna=20.0,
                            diametro_valvula=50.0))
        p = pres.presiones_estaticas(red)
        self.assertAlmostEqual(p["N"], 60.0)
        self.assertAlmostEqual(p["H2"], 20.0)

    def test_un_nodo_sin_fuente_no_tiene_estatica(self):
        red = red_por_gravedad()
        red.add_nodo(Nodo("Z", TipoNodo.UNION, 900, 0, 10.0))
        self.assertNotIn("Z", pres.presiones_estaticas(red))


class TestVerificacion(unittest.TestCase):

    def test_una_clase_holgada_no_da_avisos(self):
        red = red_por_gravedad(cota_baja=40.0, pn_bar=10.0)   # 60 m < 102 m
        self.assertEqual(rev.presion_nominal(red), [])

    def test_la_red_parada_delata_una_clase_corta(self):
        # 60 m de desnivel sobre un C-5 (51 m): en marcha no se sabe, parada sí
        red = red_por_gravedad(cota_baja=40.0, pn_bar=5.0)
        filas = pres.verificar_pn(red)
        self.assertEqual(len(filas), 1)
        self.assertTrue(filas[0].excede_estatica)
        self.assertFalse(filas[0].excede_trabajo)
        problemas = rev.presion_nominal(red)
        self.assertEqual([p.clave for p in problemas], ["pn_parada"])
        self.assertEqual(problemas[0].tramos, ["T1"])
        self.assertFalse(problemas[0].bloquea, "es un aviso: la red se calcula igual")

    def test_la_bomba_en_cierre_revienta_lo_que_en_marcha_aguanta(self):
        """El caso que motiva la comprobación."""
        red = red_con_bomba(h_diseno=45.0, cota_baja=70.0, pn_bar=5.0)
        solver_mod.resolver(red)
        fila = pres.verificar_pn(red)[0]
        # en marcha: 90 + 45 − 70 menos las pérdidas, unos 64 m > 51 m
        self.assertTrue(fila.excede_trabajo)
        self.assertGreater(fila.p_estatica, fila.p_trabajo)

        red = red_con_bomba(h_diseno=30.0, cota_baja=70.0, pn_bar=5.0)
        solver_mod.resolver(red)
        fila = pres.verificar_pn(red)[0]
        # en marcha 90 + 30 − 70 ≈ 50 m, justo por debajo de 51; parada 59.9 m
        self.assertFalse(fila.excede_trabajo, fila.p_trabajo)
        self.assertTrue(fila.excede_estatica, fila.p_estatica)

    def test_la_de_trabajo_se_reporta_una_vez_y_primero(self):
        red = red_con_bomba(h_diseno=45.0, cota_baja=70.0, pn_bar=5.0)
        solver_mod.resolver(red)
        claves = [p.clave for p in rev.presion_nominal(red)]
        self.assertEqual(claves, ["pn_trabajo"])

    def test_entra_en_la_revision_general(self):
        red = red_por_gravedad(cota_baja=40.0, pn_bar=5.0)
        self.assertIn("pn_parada", [p.clave for p in rev.revisar(red)])

    def test_el_uso_es_la_peor_presion_sobre_la_pn(self):
        red = red_por_gravedad(cota_baja=40.0, pn_bar=5.0)
        fila = pres.verificar_pn(red)[0]
        self.assertAlmostEqual(fila.uso_pct, 100 * 60.0 / (5 * pres.BAR_A_MCA))

    def test_la_tabla_marca_en_rojo_lo_que_pasa(self):
        html = pres.tabla_html(pres.verificar_pn(red_por_gravedad(pn_bar=5.0)))
        self.assertIn("#b91c1c", html)
        self.assertIn("T1", html)
        vacia = pres.tabla_html(
            pres.verificar_pn(red_por_gravedad(pn_bar=10.0)), solo_problemas=True
        )
        self.assertIn("Ninguna", vacia)


if __name__ == "__main__":
    unittest.main(verbosity=2)
