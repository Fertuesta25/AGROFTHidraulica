"""Con variador: cada turno se resuelve con la bomba al giro justo para su ADT.

    python3 tests/test_variador_turnos.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import adt as adt_mod               # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from agroft_hidraulica.core import variador as var              # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba             # noqa: E402
from agroft_hidraulica.core.red import Nodo, TipoNodo, TipoTramo, Tramo  # noqa: E402
from test_adt_reductoras import red_dos_reductoras             # noqa: E402

GRANDE = [(0.0, 80.0), (0.001, 77.0), (0.002, 68.0), (0.003, 52.0)]
CHICA = [(0.0, 30.0), (0.001, 28.0), (0.002, 22.0)]


def con_bomba(puntos):
    """La red de dos reductoras, alimentada por una bomba desde un pozo a la cota 100."""
    r = red_dos_reductoras()
    r.nodos["F"].tipo = TipoNodo.BOMBEO
    r.nodos["F"].carga_fija = 100.0
    r.add_nodo(Nodo("B", TipoNodo.UNION, 0, 1, 100))
    r.tramos["M"].nodo_ini = "B"
    r.add_tramo(Tramo("P", TipoTramo.BOMBA, "F", "B", 1.0, bomba=CurvaBomba(puntos=list(puntos))))
    solver.resolver(r)
    return r


def ajustar(r, **kw):
    return var.ajustar_al_turno(r, "P", lambda x: adt_mod.calcular_adt(x),
                                lambda x: solver.resolver(x) is not None, **kw)


class TestAjusteAlTurno(unittest.TestCase):

    def test_baja_el_giro_hasta_la_adt(self):
        r = con_bomba(GRANDE)
        sin = -r.tramos["P"].hf
        aj = ajustar(r, n_min=0.5)
        self.assertEqual(aj.aviso, "")
        self.assertAlmostEqual(aj.h_fija, sin)
        self.assertLess(aj.velocidad, 1.0)
        self.assertAlmostEqual(r.tramos["P"].velocidad_bomba, aj.velocidad)
        # la bomba da ya justo la ADT y la red quedó calculada con ese giro
        self.assertAlmostEqual(aj.h_ajustada, aj.adt, delta=0.05)
        self.assertAlmostEqual(-r.tramos["P"].hf, aj.adt, delta=0.05)
        self.assertLessEqual(aj.iteraciones, 3)
        # y el emisor más exigente sigue con su presión de diseño
        pmin = min(n.presion for n in r.nodos.values() if n.tipo == TipoNodo.EMISOR)
        self.assertGreater(pmin, 11.9)

    def test_no_baja_del_minimo(self):
        r = con_bomba(GRANDE)
        aj = ajustar(r, n_min=0.9)
        self.assertAlmostEqual(aj.velocidad, 0.9)
        self.assertGreater(aj.h_ajustada, aj.adt)      # sobra: lo quitan las reguladoras

    def test_bomba_que_no_llega(self):
        r = con_bomba(CHICA)
        aj = ajustar(r)
        self.assertEqual(aj.velocidad, 1.0)            # nunca por encima de la nominal
        self.assertIn("ni a plena velocidad llega", aj.aviso)

    def test_texto(self):
        aj = var.AjusteTurno(velocidad=0.9641, h_ajustada=60.93)
        self.assertEqual(var.texto_ajustes([("T1", aj)]), "T1 96.4 % (60.9 m)")
        self.assertEqual(var.texto_ajustes([("T1", aj), ("T2", var.AjusteTurno(0.5))]),
                         "T1 96.4 % (60.9 m); T2 50.0 %")


if __name__ == "__main__":
    unittest.main()
