"""DDA contra PDA por turno (0.112.0): cada turno con sus subunidades abiertas."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import comparar as cmp                     # noqa: E402
from agroft_hidraulica.tests.test_inp_eps import dos_subunidades       # noqa: E402


class _Res:
    ok = True
    mensajes = []


def motor(red):
    """Con las dos subunidades abiertas no alcanza: PDA entrega la mitad."""
    juntas = any(n.startswith("E") for n in red.nodos) and any(n.startswith("G") for n in red.nodos)
    pda = red.parametros.modelo_demanda == "PDA"
    for n in red.nodos.values():
        if not n.es_consumo:
            continue
        falta = juntas and pda
        n.caudal_emitido_m3s = n.caudal_nominal_m3s * (0.5 if falta else 1.0)
        n.presion = (-20.0 if juntas else 12.0) if not pda else (3.0 if juntas else 12.0)
    return _Res()


class TestPorTurnos(unittest.TestCase):
    def setUp(self):
        self.red, self.plan, self.mapa = dos_subunidades()

    def test_todo_abierto_falta_por_turno_no(self):
        junto = cmp.comparar(self.red, motor, self.mapa)
        self.assertAlmostEqual(junto.total.deficit_pct, 50.0)
        ct = cmp.comparar_por_turnos(self.red, motor, self.mapa, self.plan, self.mapa)
        self.assertTrue(ct.ok)
        self.assertEqual([n for n, _c in ct.por_turno], [1, 2])
        self.assertTrue(ct.holgada)
        for _n, c in ct.por_turno:
            self.assertEqual(c.total.deficit_pct, 0.0)
            self.assertLess(c.total.consumos, junto.total.consumos)   # solo las del turno
        self.assertIn("coinciden en los 2 turnos", ct.mensajes[0])

    def test_tabla_y_critico(self):
        ct = cmp.comparar_por_turnos(self.red, motor, self.mapa, self.plan, self.mapa)
        self.assertIsNotNone(ct.critico)
        h = cmp.tabla_html(ct)
        self.assertIn("★", h)
        self.assertIn("por subunidad", h)
        self.assertEqual(h.count("<table"), 2)

    def test_turno_que_no_alcanza(self):
        def motor_t2(red):
            pda = red.parametros.modelo_demanda == "PDA"
            del_2 = any(n.startswith("G") for n in red.nodos)
            for n in red.nodos.values():
                if n.es_consumo:
                    n.caudal_emitido_m3s = n.caudal_nominal_m3s * (0.8 if del_2 and pda else 1.0)
                    n.presion = 5.0 if del_2 else 12.0
            return _Res()

        ct = cmp.comparar_por_turnos(self.red, motor_t2, self.mapa, self.plan, self.mapa)
        self.assertFalse(ct.holgada)
        self.assertEqual(ct.critico[0], 2)
        self.assertIn("turno 2, falta el 20.0 %", ct.mensajes[0])


if __name__ == "__main__":
    unittest.main()
