"""La ADT con reductoras: manda el emisor que más le pide a la bomba.

    python3 tests/test_adt_reductoras.py

Caso real (uva, 48 ha): con una reductora por subunidad, ajustadas para dejar
al gotero más desfavorable de cada una en su presión de diseño, todos los
emisores quedan en esa presión y el «de menor margen» sale casi al azar. Hasta
la 0.82.10 la ADT de cada turno seguía la ruta a ese emisor y daba 56 m donde
la subunidad que de verdad manda (la más alta y lejana) pedía 64. Además, de la
reductora no contaba nada, ni la pérdida de su propio cuerpo (2.85 m en una
Bermad de 2" con Kv 52 a 7.64 L/s), que la bomba sí tiene que vencer.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import adt as adt_mod               # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from agroft_hidraulica.core.red import (                        # noqa: E402
    ModoEmisor,
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    TipoValvula,
    Tramo,
)
from test_hidrante_compartido import MANGUERA, NC, pvc          # noqa: E402

#: Kv 52 (m³/h a 1 bar): ΔP (m) = (Q·3.6/52)²·10.197, Q en L/s
CURVA_KV52 = [(q, (q * 3.6 / 52.0) ** 2 * 10.197) for q in (0.0, 0.2, 0.4, 0.6, 1.0)]


def red_dos_reductoras(consigna=12.0):
    """F → J; de J salen dos ramas con su reductora: A abajo y cerca, B arriba y lejos."""
    r = Red()
    r.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    r.parametros.margen_seguridad = 0.0
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=150.0))
    r.add_nodo(Nodo("J", TipoNodo.UNION, 0, 50, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "J", 50, tuberia=pvc('2"')))
    for rama, cota, largo in (("A", 100.0, 20.0), ("B", 112.0, 300.0)):
        r.add_nodo(Nodo(f"V{rama}", TipoNodo.UNION, largo, 50, cota))
        r.add_tramo(Tramo(f"C{rama}", TipoTramo.MATRIZ, "J", f"V{rama}", largo,
                          tuberia=pvc('1"')))
        r.add_nodo(Nodo(f"H{rama}", TipoNodo.UNION, largo + 1, 50, cota))
        r.add_tramo(Tramo(f"VA{rama}", TipoTramo.VALVULA, f"V{rama}", f"H{rama}", 1.0,
                          valvula=TipoValvula.PRV, consigna=consigna,
                          diametro_valvula=25.0, curva_valvula=list(CURVA_KV52)))
        previo = f"H{rama}"
        for j in range(20):
            e = f"E{rama}{j}"
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, largo + 1 + j, 50, cota, emisor=NC))
            r.add_tramo(Tramo(f"T{e}", TipoTramo.LATERAL, previo, e, 1.0, tuberia=MANGUERA))
            previo = e
    return r


class TestADTConReductoras(unittest.TestCase):

    def setUp(self):
        self.red = red_dos_reductoras()
        solver.resolver(self.red)

    def test_manda_la_rama_que_mas_pide(self):
        a = adt_mod.calcular_adt(self.red)
        self.assertTrue(a.nodo_critico.startswith("EB"), a.nodo_critico)
        # y es la mayor de las dos ramas, cada una por su emisor más exigente
        pide = {}
        for rama in "AB":
            pide[rama] = max(adt_mod.calcular_adt(self.red, nodo_critico_id=f"E{rama}{j}").adt
                             for j in range(20))
        self.assertAlmostEqual(a.adt, max(pide.values()), places=6)
        self.assertGreater(pide["B"], pide["A"])

    def test_cuenta_la_perdida_propia_de_la_reductora(self):
        t = self.red.tramos["VAB"]
        propia = adt_mod.perdida_propia(t)
        self.assertGreater(propia, 0.0)
        self.assertAlmostEqual(adt_mod.hf_que_cuenta(t), min(t.hf, propia))
        a = adt_mod.calcular_adt(self.red)
        _n, tramos = adt_mod._ruta_a_fuente(self.red, a.nodo_critico)
        sin_prv = sum(self.red.tramos[x].hf or 0.0 for x in tramos
                      if x != "VAB" and not self.red.tramos[x].es_bomba)
        red = next(c.valor for c in a.componentes if c.concepto == "Pérdida en la red")
        self.assertAlmostEqual(red, sin_prv + adt_mod.hf_que_cuenta(t), places=6)

    def test_sin_reductoras_es_el_de_menor_margen(self):
        r = red_dos_reductoras()
        for rama in "AB":
            r.tramos[f"VA{rama}"].valvula = TipoValvula.GPV
            r.tramos[f"VA{rama}"].consigna = 0.0
        solver.resolver(r)
        self.assertEqual(adt_mod._nodo_mas_exigente(r).id, adt_mod._nodo_critico(r).id)


class TestVelocidadMaximaDelTurno(unittest.TestCase):
    """«V máx» de la tabla de turnos: solo tuberías (0.82.13)."""

    def test_sin_valvulas(self):
        from agroft_hidraulica.core import turnos as turnos_mod

        red = red_dos_reductoras()
        solver.resolver(red)
        tuberias = [abs(t.velocidad) for t in red.tramos.values()
                    if t.velocidad is not None and not t.es_valvula and not t.es_bomba]
        self.assertAlmostEqual(turnos_mod.velocidad_max_tuberias(red), max(tuberias))
        # la de una válvula (su cuerpo de 25 mm) no entra aunque sea mayor
        valvulas = [abs(t.velocidad or 0.0) for t in red.tramos.values() if t.es_valvula]
        self.assertGreater(max(valvulas), 0.0)


class TestMargenEnPorcentaje(unittest.TestCase):
    """El margen de seguridad de la ADT en metros o en porcentaje (0.82.12)."""

    def test_porcentaje_de_la_adt(self):
        red = red_dos_reductoras()
        solver.resolver(red)
        red.parametros.margen_seguridad = 0.0
        # el agua 20 m por debajo del terreno: ADT positiva
        base = adt_mod.calcular_adt(red, cota_fuente=80.0).adt
        self.assertGreater(base, 0)
        red.parametros.margen_seguridad, red.parametros.margen_seguridad_modo = 5.0, "pct"
        a = adt_mod.calcular_adt(red, cota_fuente=80.0)
        self.assertAlmostEqual(a.adt, base * 1.05, places=6)
        margen = next(c for c in a.componentes if c.concepto == "Margen de seguridad")
        self.assertIn("5 %", margen.detalle)
        self.assertEqual(adt_mod.texto_margen(red.parametros), "5 % de la ADT")

    def test_metros_como_antes(self):
        red = red_dos_reductoras()
        solver.resolver(red)
        red.parametros.margen_seguridad = 0.0
        base = adt_mod.calcular_adt(red).adt
        red.parametros.margen_seguridad = 3.0           # el modo por omisión es «m»
        self.assertAlmostEqual(adt_mod.calcular_adt(red).adt, base + 3.0, places=6)
        self.assertEqual(adt_mod.texto_margen(red.parametros), "3 m")


if __name__ == "__main__":
    unittest.main()
