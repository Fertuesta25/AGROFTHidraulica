"""El diagrama de la red matriz (línea de cargas sobre el agua de la fuente).

    python3 tests/test_diagrama_matriz.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import adt as adt_mod               # noqa: E402
from agroft_hidraulica.core import diagrama_matriz as dm        # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from test_adt_reductoras import red_dos_reductoras              # noqa: E402


class TestCalcular(unittest.TestCase):

    def setUp(self):
        self.red = red_dos_reductoras()
        self.red.tramos["VAA"].subunidad = "S1"
        self.red.tramos["VAB"].subunidad = "S2"
        solver.resolver(self.red)
        self.res = adt_mod.calcular_adt(self.red)
        self.d = dm.calcular(self.red, self.res, turno="T1")

    def test_alturas_sobre_el_agua(self):
        self.assertAlmostEqual(self.d.agua, 150.0)
        self.assertFalse(self.d.vacio)
        j = self.d.nodos["J"]
        self.assertAlmostEqual(j.h, self.red.nodos["J"].carga - 150.0, places=6)
        self.assertAlmostEqual(j.terreno, -50.0, places=6)
        self.assertAlmostEqual(j.h - j.terreno, j.presion, places=6)

    def test_valvulas_con_nombre_y_lo_que_dejan(self):
        nombres = [v.nombre for v in self.d.valvulas]
        self.assertEqual(len(nombres), 2)
        self.assertTrue(nombres[0].startswith("S1"), nombres)
        for v in self.d.valvulas:
            self.assertLessEqual(v.h_sale, v.h_llega + 1e-9)
            self.assertIn(v.subunidad, ("S1", "S2"))

    def test_la_carga_baja_en_el_sentido_del_agua(self):
        for t in self.d.activos:
            self.assertGreaterEqual(self.d.nodos[t.a].h + 1e-9, self.d.nodos[t.b].h, t.id)

    def test_composicion_suma_la_adt(self):
        self.assertAlmostEqual(self.d.adt, self.res.adt)
        self.assertAlmostEqual(sum(v for _k, v in self.d.composicion), self.res.adt, places=2)
        claves = " ".join(k for k, _v in self.d.composicion)
        self.assertIn("Matriz hasta la válvula", claves)
        self.assertNotIn("Pérdida en la red", claves)

    def test_textos(self):
        self.assertIn("ADT requerida", dm.texto(self.d))
        filas = dm.filas_texto(self.d)
        self.assertIn("Composición de la ADT", filas)
        self.assertIn("válvula", filas)

    def test_rotulo_cabezal(self):
        """La barra es lo que entrega la bomba; la ADT, lo que pide el turno."""
        d = dm.DiagramaMatriz(turno="T1", adt=60.93,
                              cabezal=dm.Cabezal("N1", 66.645, 57.645))
        r = dm.rotulo_cabezal(d)
        self.assertIn("Bomba 66.6 m (ADT requerida 60.9 m)", r)
        self.assertIn("cabezal −9.0 m → 57.6", r)       # 66.6 − 9.0, no 60.9 − 9.0
        # con el variador ajustado a la ADT, un solo número
        d.cabezal = dm.Cabezal("N1", 60.93, 51.93)
        r = dm.rotulo_cabezal(d)
        self.assertTrue(r.startswith("ADT 60.9 m"))
        self.assertNotIn("requerida", r)
        self.assertIn("→ 51.9", r)
        self.assertEqual(dm.rotulo_cabezal(dm.DiagramaMatriz()), "")

    def test_rotulos_presion_o_carga(self):
        """Diagrama de presiones: los rótulos dicen la presión, la de la tabla de válvulas."""
        v = self.d.valvulas[0]
        self.assertAlmostEqual(dm.valor_rotulo(v, dm.ROTULO_PRESION), v.p_llega)
        self.assertAlmostEqual(dm.valor_rotulo(v, dm.ROTULO_CARGA), v.h_llega)
        n = next(iter(self.d.nodos.values()))
        self.assertAlmostEqual(dm.valor_rotulo(n, dm.ROTULO_PRESION), n.presion)
        self.assertAlmostEqual(dm.valor_rotulo(n, dm.ROTULO_CARGA), n.h)
        # presión = carga − (cota sobre el agua de la fuente)
        self.assertAlmostEqual(n.presion, n.h - n.terreno, places=6)
        self.assertEqual(dm.titulo_diagrama(dm.ROTULO_PRESION),
                         "Diagrama de presiones de la red matriz")
        self.assertIn("Línea de cargas", dm.titulo_diagrama(dm.ROTULO_CARGA))
        self.assertEqual({k for k, _n in dm.ROTULOS}, {dm.ROTULO_PRESION, dm.ROTULO_CARGA})

    def test_rotulo_cabezal_en_presion(self):
        d = dm.DiagramaMatriz(adt=60.93, cabezal=dm.Cabezal("N1", 66.645, 57.645))
        d.nodos["N1"] = dm.NodoM("N1", 0, 0, 407.04, 66.645, -1.48, 68.12)
        d.nodos["N2"] = dm.NodoM("N2", 0, 0, 407.05, 57.645, -1.47, 59.11)
        r = dm.rotulo_cabezal(d, dm.ROTULO_PRESION)
        self.assertIn("cabezal −9.0 m · sale con 59.1 m de presión", r)
        self.assertNotIn("→", r)
        self.assertIn("→ 57.6", dm.rotulo_cabezal(d))           # por omisión, la carga

    def test_activos_en(self):
        anillo = [(0, 0), (1, 0), (1, 1)]
        polis = [("S1", "S1", "1", anillo), ("S9", "S9", "2", anillo)]
        self.assertEqual(dm.activos_en(self.d, polis), [True, False])

    def test_sin_caudal_queda_vacio(self):
        red = red_dos_reductoras()
        d = dm.calcular(red)
        self.assertTrue(d.vacio)
        self.assertTrue(d.notas)
        self.assertEqual(dm.filas_texto(d), "")


class TestCurvas(unittest.TestCase):

    def test_plano_inclinado(self):
        xs = [float(i) for i in range(11)]
        ys = [float(j) for j in range(6)]
        z = [[100.0 + x for x in xs] for _y in ys]
        curvas = dm.curvas_de_nivel(xs, ys, z, 1.0)
        # niveles 101..109 cortan el interior; cada uno una sola línea vertical
        for nivel in range(101, 110):
            self.assertIn(float(nivel), curvas)
            puntos = [q for linea in curvas[float(nivel)] for q in linea]
            self.assertGreaterEqual(len(puntos), len(ys))
            for x, _y in puntos:
                self.assertAlmostEqual(x, nivel - 100.0)

    def test_huecos_y_plano(self):
        self.assertEqual(dm.curvas_de_nivel([0, 1], [0, 1], [[5, 5], [5, 5]]), {})
        self.assertEqual(dm.curvas_de_nivel([0, 1], [0, 1], [[None, None], [None, None]]), {})

    def test_unir(self):
        segs = [((0, 0), (1, 0)), ((2, 0), (1, 0)), ((2, 0), (3, 0)), ((10, 10), (11, 10))]
        lineas = sorted(dm._unir(segs), key=len)
        self.assertEqual(len(lineas), 2)
        self.assertEqual(len(lineas[1]), 4)

    def test_recortar_curvas(self):
        cuadro = [(0, 0), (10, 0), (10, 10), (0, 10)]
        curvas = {5.0: [[(-5, 5), (2, 5), (5, 5), (8, 5), (15, 5)]], 6.0: [[(20, 0), (30, 0)]]}
        r = dm.recortar_curvas(curvas, [cuadro])
        self.assertEqual(r, {5.0: [[(2, 5), (5, 5), (8, 5)]]})

    def test_suavizar_y_terreno(self):
        xs = [0.0, 10.0, 20.0]
        ys = [0.0, 10.0]
        z = [[100.0, 110.0, 100.0], [100.0, 110.0, None]]
        sz = dm.suavizar(z, 1)
        self.assertIsNone(sz[1][2])
        self.assertLess(sz[0][1], 110.0)          # el pico baja
        self.assertGreater(sz[0][0], 100.0)
        plano = dm.Terreno(([0.0, 10.0], [0.0, 10.0], [[100.0, 110.0], [100.0, 110.0]]), agua=95.0, pasadas=0)
        self.assertAlmostEqual(plano(5.0, 5.0), 10.0)
        self.assertAlmostEqual(plano(0.0, 0.0), 5.0)
        self.assertAlmostEqual(plano(50.0, 5.0), 15.0)   # fuera: el borde

    def test_puntos_a_lo_largo(self):
        self.assertEqual(dm.puntos_a_lo_largo([(0, 0), (4, 0), (4, 4)], 2), [(4.0, 0.0)])
        self.assertEqual(dm.puntos_a_lo_largo([(0, 0), (8, 0)], 4), [(2.0, 0.0), (4.0, 0.0), (6.0, 0.0)])

    def test_densificar(self):
        pts = dm.densificar([(0, 0), (10, 0)], 2.5)
        self.assertEqual(len(pts), 5)
        self.assertEqual(pts[-1], (10.0, 0.0))

    def test_rejilla_idw(self):
        puntos = [(0, 0, 10.0), (10, 0, 20.0), (0, 10, 10.0), (10, 10, 20.0)]
        xs, ys, z = dm.rejilla_idw(puntos, (0, 0, 10, 10), n=5)
        self.assertEqual(len(xs), 5)
        self.assertAlmostEqual(z[0][0], 10.0)
        self.assertAlmostEqual(z[-1][-1], 20.0)
        self.assertTrue(10.0 < z[2][2] < 20.0)


if __name__ == "__main__":
    unittest.main()
