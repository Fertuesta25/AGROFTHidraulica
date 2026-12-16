"""Exportar el .INP con la red completa, hasta los portalaterales o solo la matriz (0.110.0)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import inp as inp_mod                       # noqa: E402
from agroft_hidraulica.core import inp_niveles as niv                   # noqa: E402
from agroft_hidraulica.core import solver                               # noqa: E402
from agroft_hidraulica.core.red import TipoNodo, TipoTramo              # noqa: E402
from agroft_hidraulica.tests.test_subunidades_costos import AC, NC, subunidad  # noqa: E402


def demanda_total(red):
    return sum((n.demanda_m3s or 0.0) if n.tipo != TipoNodo.EMISOR else n.caudal_nominal_m3s
               for n in red.nodos.values() if n.tipo not in (TipoNodo.RESERVORIO,))


class TestReducir(unittest.TestCase):
    def setUp(self):
        self.red = subunidad(AC, n_lat=6, n_em=40)

    def test_completa_es_la_misma(self):
        r, avisos = niv.reducir(self.red, niv.COMPLETA)
        self.assertIs(r, self.red)
        self.assertEqual(avisos, [])

    def test_portalaterales(self):
        antes = len(self.red.nodos)
        r, avisos = niv.reducir(self.red, niv.PORTALATERALES, calculado=False)
        self.assertEqual(len(self.red.nodos), antes)          # la original no cambia
        self.assertFalse(any(n.tipo == TipoNodo.EMISOR for n in r.nodos.values()))
        self.assertFalse(any(t.tipo == TipoTramo.LATERAL for t in r.tramos.values()))
        self.assertIn("P0", r.nodos)
        q = 40 * AC.q_nom_m3s
        self.assertAlmostEqual(r.nodos["P0"].demanda_m3s, q)
        self.assertAlmostEqual(demanda_total(r), demanda_total(self.red))
        self.assertIn("6 lateral", avisos[0])
        self.assertIn("nominal", avisos[0])

    def test_matriz(self):
        r, avisos = niv.reducir(self.red, niv.MATRIZ, calculado=False)
        self.assertEqual(set(r.nodos), {"F", "H"})
        self.assertEqual(set(r.tramos), {"M"})
        self.assertAlmostEqual(r.nodos["H"].demanda_m3s, 240 * AC.q_nom_m3s)
        self.assertIn("1 subunidad", avisos[0])

    def test_misma_presion_en_la_cabecera(self):
        """Con autocompensantes el caudal no cambia: arriba se ve la misma presión."""
        solver.resolver(self.red)
        p_completa = self.red.nodos["H"].presion
        r, _ = niv.reducir(self.red, niv.MATRIZ)
        solver.resolver(r)
        self.assertAlmostEqual(r.nodos["H"].presion, p_completa, places=2)
        r2, _ = niv.reducir(self.red, niv.PORTALATERALES)
        solver.resolver(r2)
        self.assertAlmostEqual(r2.nodos["H"].presion, p_completa, places=2)

    def test_caudal_calculado(self):
        red = subunidad(NC, n_lat=3, n_em=30, carga=60.0)
        solver.resolver(red)
        emitido = sum(n.caudal_emitido_m3s for n in red.nodos.values() if n.es_consumo)
        r, avisos = niv.reducir(red, niv.MATRIZ, calculado=True)
        self.assertAlmostEqual(r.nodos["H"].demanda_m3s, emitido)
        self.assertIn("calculado", avisos[0])
        r2, _ = niv.reducir(red, niv.MATRIZ, calculado=False)
        self.assertNotAlmostEqual(r2.nodos["H"].demanda_m3s, emitido, places=7)

    def test_sin_subunidades(self):
        red = subunidad(AC, n_lat=1, n_em=2)
        red.tramos = {k: v for k, v in red.tramos.items() if v.tipo == TipoTramo.MATRIZ}
        red.nodos = {k: v for k, v in red.nodos.items() if k in ("F", "H")}
        r, avisos = niv.reducir(red, niv.MATRIZ)
        self.assertIs(r, red)
        self.assertIn("completa", avisos[0])

    def test_escribe_el_inp(self):
        r, _ = niv.reducir(self.red, niv.MATRIZ, calculado=False)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "m.inp")
            inp_mod.escribir_inp(r, ruta, titulo="prueba")
            texto = open(ruta, encoding="utf8").read()
        self.assertIn("[JUNCTIONS]", texto)
        self.assertNotIn("E0_0", texto)
        self.assertIn(" H ", texto)

    def test_nombre_sugerido(self):
        try:
            from agroft_hidraulica.gui.dialogo_exportar_inp import nombre_sugerido
        except Exception:  # noqa: BLE001  sin Qt
            self.skipTest("sin Qt")
        self.assertEqual(nombre_sugerido("red", niv.MATRIZ, 3), "red_matriz_T3.inp")
        self.assertEqual(nombre_sugerido("red", niv.COMPLETA, 0), "red.inp")


if __name__ == "__main__":
    unittest.main()
