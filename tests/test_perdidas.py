"""Resumen de pérdidas de carga por tipo de tubería (core.perdidas).

    python3 tests/test_perdidas.py
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import epanet as ep_mod          # noqa: E402
from agroft_hidraulica.core import perdidas as P             # noqa: E402
from agroft_hidraulica.core import solver                    # noqa: E402
from agroft_hidraulica.core.catalogo import (                # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import (                     # noqa: E402
    ModoEmisor,
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

NC = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
CAT = catalogo_por_defecto()
MANGUERA = min(CAT.por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.8))
PVC = CAT.filtrar("PVC", 10.0)


def pvc(nominal):
    return next(t for t in PVC if t.nominal == nominal)


def red_prueba(n_lat=6, n_em=60, pendiente=0.0, locales=False, largos=None):
    """Fuente, matriz, portalateral de n_lat salidas y laterales de n_em emisores."""
    r = Red()
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.parametros.incluir_perdidas_locales = locales
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=120.0))
    r.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 0, 100, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "H", 100, tuberia=pvc('2"')))
    anterior = "H"
    for i in range(n_lat):
        pn = f"P{i}"
        r.add_nodo(Nodo(pn, TipoNodo.UNION, (i + 1) * 4, 100, 100))
        r.add_tramo(Tramo("TP" + pn, TipoTramo.PORTALATERAL, anterior, pn, 4,
                          tuberia=pvc('1 1/2"')))
        anterior = previo = pn
        n = (largos or [n_em] * n_lat)[i]
        for j in range(n):
            e = f"E{i}_{j}"
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, (i + 1) * 4, 100 + j + 0.5,
                            100 + pendiente * (j + 0.5), emisor=NC))
            r.add_tramo(Tramo("T" + e, TipoTramo.LATERAL, previo, e, 1.0 if j else 0.5,
                              tuberia=MANGUERA))
            previo = e
    return r


def critico(red):
    return min((n for n in red.nodos.values() if n.es_consumo), key=lambda n: n.presion).id


class TestResumen(unittest.TestCase):

    def setUp(self):
        self.red = red_prueba(largos=[60, 60, 60, 60, 60, 90])
        solver.resolver(self.red)
        self.c = critico(self.red)
        self.r = P.resumir(self.red, self.c)

    def test_longitudes_y_tramos_por_grupo(self):
        g = self.r.grupos
        self.assertEqual(g[P.CONDUCCION].tramos, 1)
        self.assertAlmostEqual(g[P.CONDUCCION].longitud, 100.0)
        self.assertEqual(g[P.TERCIARIAS].tramos, 6)
        self.assertAlmostEqual(g[P.TERCIARIAS].longitud, 24.0)
        self.assertEqual(g[P.LATERALES].tramos, 5 * 60 + 90)

    def test_la_ruta_critica_suma_lo_que_baja_la_carga(self):
        # sin bombas ni válvulas: fuente menos carga del crítico = suma de pérdidas
        caida = 120.0 - self.red.nodos[self.c].carga
        self.assertAlmostEqual(self.r.total_ruta, caida, places=4)
        self.assertAlmostEqual(sum(self.r.porcentaje(c) for c in P.GRUPOS), 100.0)

    def test_la_maxima_de_laterales_es_el_lateral_largo(self):
        g = self.r.grupos[P.LATERALES]
        self.assertTrue(g.nodo_maxima.startswith("E5_"), g.nodo_maxima)
        # suma a mano del lateral largo
        a_mano = sum(abs(self.red.tramos[f"TE5_{j}"].hf) for j in range(90))
        self.assertAlmostEqual(g.maxima, a_mano, places=6)
        # la máxima de laterales es mayor que la de uno corto
        corto = sum(abs(self.red.tramos[f"TE0_{j}"].hf) for j in range(60))
        self.assertGreater(g.maxima, corto)

    def test_terciaria_maxima_hasta_la_ultima_salida(self):
        a_mano = sum(abs(self.red.tramos[f"TPP{i}"].hf) for i in range(6))
        self.assertAlmostEqual(self.r.grupos[P.TERCIARIAS].maxima, a_mano, places=6)

    def test_velocidad_y_gradiente(self):
        m = self.red.tramos["M"]
        self.assertAlmostEqual(self.r.grupos[P.CONDUCCION].v_max, abs(m.velocidad))
        self.assertAlmostEqual(self.r.grupos[P.CONDUCCION].j_max, abs(m.grad_hidraulico))

    def test_tabla_y_frase(self):
        html = P.tabla_html(self.r)
        for texto in ("Laterales", "Terciarias", "Conducción", "Crít.", self.c, "Total",
                      "nowrap"):
            self.assertIn(texto, html)
        frase = self.r.frase()
        self.assertIn(f"hasta {self.c}", frase)
        self.assertIn("laterales", frase)
        self.assertIn("conducción", frase)

    def test_sin_nodo_critico_solo_maximas(self):
        r = P.resumir(self.red)
        self.assertEqual(r.frase(), "")
        html = P.tabla_html(r)
        self.assertIn("Máx.", html)
        self.assertNotIn("Crít.", html)
        self.assertNotIn("Total", html)

    def test_red_sin_calcular_no_falla(self):
        r = P.resumir(red_prueba(n_lat=2, n_em=5))
        self.assertEqual(r.grupos[P.LATERALES].maxima, 0.0)
        self.assertTrue(r.hay_datos())

    def test_red_vacia(self):
        self.assertEqual(P.tabla_html(P.resumir(Red())), "")


class TestConLocales(unittest.TestCase):

    def test_las_locales_se_cuentan_y_se_dicen(self):
        red = red_prueba(n_lat=3, n_em=40, locales=True)
        solver.resolver(red)
        c = critico(red)
        r = P.resumir(red, c)
        self.assertGreater(sum(g.local for g in r.grupos.values()), 0.0)
        self.assertAlmostEqual(r.total_ruta, 120.0 - red.nodos[c].carga, places=4)
        self.assertIn("pérdidas locales", P.tabla_html(r))


@unittest.skipUnless(ep_mod.detectar_motor().disponible, "sin motor EPANET")
class TestConEpanet(unittest.TestCase):

    def test_con_epanet_tambien_cuadra(self):
        red = red_prueba(n_lat=4, n_em=50, pendiente=0.01)
        res = ep_mod.simular(red)
        self.assertTrue(res.ok, res.mensajes)
        c = critico(red)
        r = P.resumir(red, c)
        caida = 120.0 - red.nodos[c].carga
        self.assertAlmostEqual(r.total_ruta, caida, delta=0.01)
        self.assertGreater(r.grupos[P.LATERALES].maxima, 0.0)


class TestCabezalYReguladoras(unittest.TestCase):
    """Caso real (uva, 48 ha): el registro decía «válvulas 48.05 m», que eran
    26.43 m del cabezal (una pérdida de verdad) y 21.62 m de una reductora (la
    presión que sobraba, quitada a propósito)."""

    def _red(self):
        from agroft_hidraulica.core.red import TipoValvula
        r = Red()
        r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=160.0))
        for i, n in enumerate(("A", "B", "H", "S")):
            r.add_nodo(Nodo(n, TipoNodo.UNION, 0, i + 1, 100))
        r.add_nodo(Nodo("E", TipoNodo.EMISOR, 0, 9, 100, emisor=NC))
        r.add_tramo(Tramo("CAB1", TipoTramo.VALVULA, "F", "A", 1, valvula=TipoValvula.GPV,
                          etiqueta="Cabezal de riego", curva_valvula=[(0, 0), (10, 26)]))
        r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "A", "B", 100, tuberia=pvc('2"')))
        r.add_tramo(Tramo("V1", TipoTramo.VALVULA, "B", "H", 0.5, valvula=TipoValvula.PRV,
                          consigna=10.0))
        r.add_tramo(Tramo("P", TipoTramo.PORTALATERAL, "H", "S", 4, tuberia=pvc('1 1/2"')))
        r.add_tramo(Tramo("L", TipoTramo.LATERAL, "S", "E", 10, tuberia=MANGUERA))
        for tid, hf in (("CAB1", 26.43), ("M", 2.98), ("V1", 21.62), ("P", 2.65), ("L", 0.57)):
            r.tramos[tid].hf = hf
        return r

    def test_se_separan(self):
        r = P.resumir(self._red(), "E")
        self.assertAlmostEqual(r.cabezal, 26.43)
        self.assertAlmostEqual(r.valvulas, 21.62)
        self.assertAlmostEqual(r.total_ruta, 26.43 + 21.62 + 2.98 + 2.65 + 0.57)
        frase = r.frase()
        self.assertIn("cabezal 26.43 m", frase)
        self.assertIn("válvulas reguladoras 21.62 m", frase)
        self.assertNotIn("válvulas 48", frase)
        html = P.tabla_html(r)
        self.assertIn(">Cabezal<", html)
        self.assertIn(">Reguladoras<", html)


if __name__ == "__main__":
    unittest.main()
