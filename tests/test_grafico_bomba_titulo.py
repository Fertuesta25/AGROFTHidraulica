"""0.104: el nombre de la bomba va de título del gráfico de curvas."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv      # noqa: E402
except ImportError:                                              # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                                 # noqa: E402


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class Titulo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()

    def test_titulo_y_pinta(self):
        from agroft_hidraulica.gui.dock_resultados import GraficoBomba

        g = GraficoBomba()
        g.resize(700, 400)
        self.assertEqual(g.titulo(), "")
        g.poner(bombas=[("Hidrostal 40-125 Ø125 3460 rpm", [(0, 30), (10, 26), (15, 14)])],
                sistemas=[("T2", [(0, 11), (10, 22), (20, 60)])], punto=(10.5, 23.8),
                diseno=(13.4, 31.5))
        self.assertEqual(g.titulo(), "Hidrostal 40-125 Ø125 3460 rpm")
        imagen = g.grab()                  # que pinte sin errores, con y sin título
        self.assertFalse(imagen.isNull())
        g.poner(bombas=[("A", [(0, 1), (1, 0.5)]), ("A", [(0, 2), (1, 1)]),
                        ("B", [(0, 3), (1, 2)])])
        self.assertEqual(g.titulo(), "A · B")
        self.assertFalse(g.grab().isNull())


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class NPSHAparte(unittest.TestCase):
    """0.105: el NPSH va en su propio gráfico, alineado en caudal con el de la bomba."""

    @classmethod
    def setUpClass(cls):
        cls.app, _p, _i = cv._preparar_entorno()

    def test_grafico_npsh(self):
        from agroft_hidraulica.gui.dock_resultados import GraficoBomba, GraficoNPSH

        b = GraficoBomba()
        b.poner(bombas=[("B", [(0, 30), (15, 14)])], sistemas=[("T2", [(0, 11), (21.5, 63)])],
                punto=(10.5, 23.8), npsh_d=[(0, 8), (21, 6.5)], npsh_r=[(0, 3), (15, 5)])
        self.assertEqual(b.eje_q(), (5.0, 25.0))
        n = GraficoNPSH()
        n.resize(700, 200)
        n.poner([(0, 8), (21, 6.5)], [(0, 3), (15, 5)], q_func=10.5, eje_q=b.eje_q())
        self.assertFalse(n.isHidden())
        q, d, r = n.margen()
        self.assertAlmostEqual(d, 8 - 1.5 * 10.5 / 21)
        self.assertAlmostEqual(r, 3 + 2 * 10.5 / 15)
        self.assertIn("margen +", n.texto_margen())
        self.assertFalse(n.grab().isNull())
        n.poner()
        self.assertTrue(n.isHidden())

    def test_la_bomba_ya_no_escala_con_el_npsh(self):
        from agroft_hidraulica.gui.dock_resultados import GraficoBomba

        b = GraficoBomba()
        b.poner(bombas=[("B", [(0, 3), (5, 2)])], npsh_d=[(0, 9), (40, 9)])
        self.assertEqual(b.eje_q(), (2, 6))          # con el NPSH a 40 L/s serían 50
