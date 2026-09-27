"""DDA contra PDA: el reparto por sector, con un motor de mentira y con EPANET.

    python3 tests/test_comparar.py
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from core import comparar as cmp                       # noqa: E402
from core import epanet as ep_mod                      # noqa: E402
from core import memoria as mem                        # noqa: E402
from core.catalogo import catalogo_emisores_por_defecto, catalogo_por_defecto  # noqa: E402
from core.red import (                                 # noqa: E402
    ModoEmisor,
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

AC = catalogo_emisores_por_defecto().buscar("Gotero AC 2 L/h")
LATERAL = min(catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.6))


def lateral(carga, n=80, subida=0.0):
    r = Red(parametros=ParametrosProyecto())
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    ant = "F"
    for i in range(1, n + 1):
        r.add_nodo(Nodo(f"E{i}", TipoNodo.EMISOR, i * 0.5, 0, 100 + subida * i, emisor=AC))
        r.add_tramo(Tramo(f"T{i}", TipoTramo.LATERAL, ant, f"E{i}", 0.5, tuberia=LATERAL))
        ant = f"E{i}"
    return r


def mitades(n=80):
    return {f"E{i}": ("A" if i <= n // 2 else "B") for i in range(1, n + 1)}


class _Res:
    def __init__(self, ok=True, mensajes=()):
        self.ok = ok
        self.mensajes = list(mensajes)


def motor_falso(red):
    """DDA entrega todo con 5 m; PDA, la mitad a los del sector B."""
    pda = red.parametros.modelo_demanda == "PDA"
    for nid, n in red.nodos.items():
        if not n.es_consumo:
            continue
        mitad = pda and int(nid[1:]) > 40
        n.caudal_emitido_m3s = n.caudal_nominal_m3s * (0.5 if mitad else 1.0)
        n.presion = 3.0 if mitad else 5.0
    return _Res()


class TestConMotorFalso(unittest.TestCase):

    def test_reparte_por_sector_y_ordena_por_deficit(self):
        c = cmp.comparar(lateral(110), motor_falso, mitades())
        self.assertTrue(c.ok)
        self.assertEqual([f.sector for f in c.filas], ["B", "A"])
        b, a = c.filas
        self.assertAlmostEqual(b.deficit_pct, 50.0)
        self.assertAlmostEqual(a.deficit_pct, 0.0)
        self.assertAlmostEqual(c.total.deficit_pct, 25.0)
        self.assertEqual(c.total.consumos, 80)
        self.assertFalse(c.holgada)
        self.assertIn("«B»", c.mensajes[0])

    def test_no_toca_la_red_original(self):
        red = lateral(110)
        cmp.comparar(red, motor_falso, mitades())
        self.assertIsNone(red.nodos["E1"].presion)
        self.assertEqual(red.parametros.modelo_demanda, "auto")

    def test_sin_sectores_todo_va_a_uno(self):
        c = cmp.comparar(lateral(110), motor_falso)
        self.assertEqual([f.sector for f in c.filas], [cmp.SIN_SECTOR])

    def test_un_fallo_del_motor_se_dice(self):
        c = cmp.comparar(lateral(110), lambda r: _Res(False, ["Error 200"]))
        self.assertFalse(c.ok)
        self.assertIn("Error 200", c.mensajes)
        self.assertIn("Error 200", cmp.tabla_html(c))

    def test_la_tabla_y_la_memoria(self):
        c = cmp.comparar(lateral(110), motor_falso, mitades())
        html = cmp.tabla_html(c)
        self.assertIn("Toda la red", html)
        self.assertIn("50.0 %", html)
        memoria = mem.componer(mem.DatosMemoria(red=lateral(110), comparacion=c))
        self.assertIn("Comparación DDA y PDA", memoria)


@unittest.skipUnless(ep_mod.detectar_motor().disponible, "sin motor EPANET")
class TestConEpanet(unittest.TestCase):

    def test_con_presion_de_sobra_coinciden(self):
        c = cmp.comparar(lateral(115), ep_mod.simular, mitades())
        self.assertTrue(c.ok, c.mensajes)
        self.assertTrue(c.holgada)
        self.assertLess(abs(c.total.pda_ls - c.total.pedido_ls), 0.01 * c.total.pedido_ls)

    def test_sin_presion_pda_entrega_menos_y_dda_da_presiones_bajas(self):
        # 4 m en cabecera frente a 7 m de mínimo, y el lateral sube
        c = cmp.comparar(lateral(104, subida=0.02), ep_mod.simular, mitades())
        self.assertTrue(c.ok, c.mensajes)
        self.assertFalse(c.holgada)
        self.assertGreater(c.total.deficit_pct, 10.0)
        self.assertAlmostEqual(c.total.dda_ls, c.total.pedido_ls, delta=1e-4)
        self.assertEqual(c.filas[0].sector, "B", "el final del lateral es el peor")
        self.assertLess(c.total.p_min_dda, AC.p_min_mca)


if __name__ == "__main__":
    unittest.main(verbosity=2)
