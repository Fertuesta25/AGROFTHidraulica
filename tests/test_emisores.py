"""Estado de cada emisor, aviso sobre la presión máxima y uniformidad de emisión.

    python3 tests/test_emisores.py

La uniformidad se contrasta con la fórmula de Keller y Karmeli escrita aquí a
mano, y con un ejemplo numérico de libro.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from core import emisores as em                        # noqa: E402
from core import memoria as mem                        # noqa: E402
from core import solver as solver_mod                  # noqa: E402
from core.catalogo import (                            # noqa: E402
    Emisor,
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from core.red import (                                 # noqa: E402
    ModoEmisor,
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

AC = catalogo_emisores_por_defecto().buscar("Gotero AC 2 L/h")   # 7 a 40 m, CV 0.03
LATERAL = min(catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.6))


def emisor_en(presion, emisor=AC, q_lh=None):
    n = Nodo("E", TipoNodo.EMISOR, 0, 0, 100, emisor=emisor)
    n.presion = presion
    if q_lh is not None:
        n.caudal_emitido_m3s = q_lh / 3_600_000.0
    return n


def lateral(carga, n=40, cota_final=100.0, emisor=AC):
    """Reservorio → lateral de `n` goteros, con la cota subiendo o bajando."""
    r = Red(parametros=ParametrosProyecto())
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.parametros.incluir_perdidas_locales = False
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    ant = "F"
    for i in range(1, n + 1):
        cota = 100 + (cota_final - 100) * i / n
        r.add_nodo(Nodo(f"E{i}", TipoNodo.EMISOR, i * 0.5, 0, cota, emisor=emisor))
        r.add_tramo(Tramo(f"T{i}", TipoTramo.LATERAL, ant, f"E{i}", 0.5, tuberia=LATERAL))
        ant = f"E{i}"
    return r


class TestEstado(unittest.TestCase):

    def test_las_tres_bandas(self):
        self.assertEqual(em.estado(emisor_en(3.0)), em.BAJO)
        self.assertEqual(em.estado(emisor_en(15.0)), em.EN_RANGO)
        self.assertEqual(em.estado(emisor_en(45.0)), em.SOBRE)

    def test_la_tolerancia_no_marca_por_centesimas(self):
        self.assertEqual(em.estado(emisor_en(6.97)), em.EN_RANGO)
        self.assertEqual(em.estado(emisor_en(40.03)), em.EN_RANGO)

    def test_sin_presion_o_sin_emisor_no_hay_estado(self):
        self.assertIsNone(em.estado(emisor_en(None)))
        hidrante = Nodo("H", TipoNodo.HIDRANTE, 0, 0, 0)
        hidrante.presion = 20
        self.assertIsNone(em.estado(hidrante))

    def test_porcentaje_del_nominal(self):
        self.assertAlmostEqual(em.pct_nominal(emisor_en(15, q_lh=1.5)), 75.0)
        self.assertIsNone(em.pct_nominal(emisor_en(15)))

    def test_resumen_y_peor_caso(self):
        red = Red()
        for i, p in enumerate([3.0, 5.0, 15.0, 42.0, 50.0]):
            n = emisor_en(p)
            n.id = f"E{i}"
            red.add_nodo(n)
        r = em.resumir(red)
        self.assertEqual(r.cuenta, {em.BAJO: 2, em.EN_RANGO: 1, em.SOBRE: 2})
        self.assertEqual(r.peor_bajo[0], "E0")
        self.assertEqual(r.peor_sobre[0], "E4")
        texto = em.mensaje_sobre_maximo(r)
        self.assertIn("2 emisor(es) por encima", texto)
        self.assertIn("E4 con 50.0 m", texto)


class TestSobreElMaximoEnElCalculo(unittest.TestCase):

    def test_una_cabecera_con_mucho_desnivel_avisa(self):
        # 60 m de carga sobre un lateral que baja 25 m: al final pasa de 40 m
        red = lateral(carga=160.0, cota_final=75.0)
        res = solver_mod.resolver(red)
        self.assertGreater(res.emisores_sobre_maximo, 0)
        self.assertTrue(any("por encima de su presión máxima" in m for m in res.mensajes))

    def test_una_subunidad_en_banda_no_avisa(self):
        res = solver_mod.resolver(lateral(carga=115.0))
        self.assertEqual(res.emisores_sobre_maximo, 0)
        self.assertEqual(res.emisores_bajo_minimo, 0)
        self.assertFalse(any("máxima" in m for m in res.mensajes))


class TestUniformidad(unittest.TestCase):

    def test_formula_de_keller_y_karmeli(self):
        red = Red()
        for i, q in enumerate([1.8, 2.0, 2.0, 2.2]):
            n = emisor_en(15, q_lh=q)
            n.id = f"E{i}"
            red.add_nodo(n)
        ue = em.uniformidad_emision(red, emisores_por_planta=4)
        esperado = 100 * (1 - 1.27 * 0.03 / math.sqrt(4)) * 1.8 / 2.0
        self.assertAlmostEqual(ue.ue, esperado, places=9)
        self.assertEqual((ue.n, ue.cv, ue.emisores), (4, 0.03, 4))

    def test_ejemplo_de_libro(self):
        """CV 0.05, un emisor por planta, q mín/q medio 0.95 → UE ≈ 88.97 %."""
        e = Emisor("x", "gotero", 4.0, 0.5, 4.0, 10, 5, 20, cv=0.05)
        red = Red()
        for i, q in enumerate([3.8, 4.2]):
            n = emisor_en(10, emisor=e, q_lh=q)
            n.id = f"E{i}"
            red.add_nodo(n)
        ue = em.uniformidad_emision(red, 1)
        self.assertAlmostEqual(ue.ue, 100 * (1 - 0.0635) * 0.95, places=6)
        self.assertEqual(ue.calificacion, "buena")

    def test_mas_emisores_por_planta_mejora_la_uniformidad(self):
        red = lateral(carga=115.0)
        solver_mod.resolver(red)
        self.assertGreater(em.uniformidad_emision(red, 4).ue,
                           em.uniformidad_emision(red, 1).ue)

    def test_la_aspersion_no_entra(self):
        aspersor = catalogo_emisores_por_defecto().buscar("Aspersor 1 m3/h") or next(
            e for e in catalogo_emisores_por_defecto().emisores if e.tipo == "aspersor")
        red = Red()
        red.add_nodo(emisor_en(30, emisor=aspersor, q_lh=1000))
        self.assertIsNone(em.uniformidad_emision(red))

    def test_con_varios_cv_se_toma_el_mayor(self):
        otro = Emisor("NC", "gotero", 1.0, 0.5, 4.0, 10, 5, 20, cv=0.08)
        red = Red()
        for i, (e, q) in enumerate([(AC, 2.0), (otro, 4.0)]):
            n = emisor_en(10, emisor=e, q_lh=q)
            n.id = f"E{i}"
            red.add_nodo(n)
        ue = em.uniformidad_emision(red)
        self.assertEqual(ue.cv, 0.08)
        self.assertTrue(ue.varios_cv)

    def test_sale_en_las_metricas_con_los_emisores_por_planta(self):
        red = lateral(carga=115.0)
        red.parametros.emisores_por_planta = 3
        res = solver_mod.resolver(red)
        self.assertIsNotNone(res.uniformidad_emision)
        self.assertEqual(res.uniformidad_emision.n, 3)
        self.assertGreater(res.uniformidad_emision.ue, 90.0)

    def test_y_en_la_memoria(self):
        red = lateral(carga=160.0, cota_final=75.0)
        res = solver_mod.resolver(red)
        html = mem.componer(mem.DatosMemoria(red=red, res_solver=res))
        self.assertIn("Keller y Karmeli", html)
        self.assertIn("sobre máximo", html)
        self.assertIn("por encima de su presión máxima", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
