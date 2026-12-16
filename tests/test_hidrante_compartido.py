"""Un hidrante con dos válvulas: una por cada subunidad que riega.

    python3 tests/test_hidrante_compartido.py

Caso real (uva, 48 ha): de cada hidrante salen dos portalaterales, uno hacia
la subunidad de arriba y otro hacia la de abajo, cada uno con su válvula.
Hasta la 0.59 el plugin juntaba en una sola subunidad todo lo que salía de un
mismo hidrante (pensado para el hidrante al centro de un portalateral), así
que contaba una válvula, un turno y un lavado para las dos.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import lavado as lavado_mod         # noqa: E402
from agroft_hidraulica.core import metrado as metrado_mod       # noqa: E402
from agroft_hidraulica.core import reguladoras as reg_mod       # noqa: E402
from agroft_hidraulica.core import revision as revision_mod     # noqa: E402
from agroft_hidraulica.core import solver                       # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod        # noqa: E402
from agroft_hidraulica.core.catalogo import (                   # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import (                        # noqa: E402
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


def red_hidrante(poligonos=("S05", "S06"), n_lat=3, n_em=20, carga=140.0):
    """Hidrante H con dos portalaterales: uno hacia +y y otro hacia -y."""
    r = Red()
    r.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    r.add_nodo(Nodo("H", TipoNodo.HIDRANTE, 0, 100, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "H", 100, tuberia=pvc('3"')))
    for lado, poligono, signo in (("A", poligonos[0], 1), ("B", poligonos[1], -1)):
        anterior = "H"
        for i in range(n_lat):
            pn = f"P{lado}{i}"
            r.add_nodo(Nodo(pn, TipoNodo.UNION, 0, 100 + signo * 4 * (i + 1), 100))
            r.add_tramo(Tramo(f"T{pn}", TipoTramo.PORTALATERAL, anterior, pn, 4,
                              tuberia=pvc('1 1/2"'), subunidad=poligono))
            anterior = previo = pn
            for j in range(n_em):
                e = f"E{lado}{i}_{j}"
                r.add_nodo(Nodo(e, TipoNodo.EMISOR, j + 0.5, 100 + signo * 4 * (i + 1), 100,
                                emisor=NC))
                r.add_tramo(Tramo(f"T{e}", TipoTramo.LATERAL, previo, e, 1.0 if j else 0.5,
                                  tuberia=MANGUERA, subunidad=poligono))
                previo = e
    return r


class TestIdentificar(unittest.TestCase):

    def test_dos_poligonos_dos_subunidades(self):
        subs = su_mod.identificar(red_hidrante())
        self.assertEqual([s.id for s in subs], ["SU-H-S05", "SU-H-S06"])
        self.assertEqual({s.cabecera for s in subs}, {"H"})
        self.assertEqual([s.sector for s in subs], ["S05", "S06"])
        a, b = subs
        self.assertTrue(all(n.startswith("PA") or n.startswith("EA") for n in a.nodos[1:]))
        self.assertTrue(all(n.startswith("PB") or n.startswith("EB") for n in b.nodos[1:]))
        self.assertEqual((len(a.laterales), len(b.laterales)), (3, 3))

    def test_mismo_poligono_es_una_sola(self):
        """El hidrante al centro de un portalateral: dos ramas, una subunidad."""
        subs = su_mod.identificar(red_hidrante(("S05", "S05")))
        self.assertEqual([s.id for s in subs], ["SU-H"])
        self.assertEqual(len(subs[0].laterales), 6)

    def test_sin_dato_de_poligono_como_antes(self):
        subs = su_mod.identificar(red_hidrante(("", "")))
        self.assertEqual([s.id for s in subs], ["SU-H"])

    def test_cada_una_se_evalua_con_lo_suyo(self):
        red = red_hidrante()
        solver.resolver(red)
        subs = su_mod.evaluar(red)
        self.assertEqual(len(subs), 2)
        for s in subs:
            self.assertEqual(s.n_emisores, 60)
            self.assertIsNotNone(s.p_entrada)


class TestDespuesDeIdentificar(unittest.TestCase):

    def setUp(self):
        self.red = red_hidrante()
        solver.resolver(self.red)

    def test_metrado_cuenta_dos_valvulas(self):
        m = metrado_mod.calcular(self.red)
        valvulas = [p for p in m.partidas if p.categoria == "Válvula"]
        self.assertEqual(sum(p.cantidad for p in valvulas), 2)
        self.assertEqual({p.sector for p in valvulas}, {"S05", "S06"})

    def test_lavado_con_el_caudal_de_cada_una(self):
        res = lavado_mod.analizar(self.red)
        por_id = {s.id: s for s in res.subunidades}
        q_una = 60 * NC.q_nom_lh / 3600.0              # L/s de 60 goteros
        for sid in ("SU-H-S05", "SU-H-S06"):
            self.assertAlmostEqual(por_id[sid].q_riego_ls, q_una, places=4)

    def test_una_reguladora_para_cada_una(self):
        subs = su_mod.evaluar(self.red)
        prop = reg_mod.proponer(self.red, subs, umbral=0.0)
        self.assertEqual(len(prop.reguladoras), 2)
        nueva = reg_mod.con_reguladoras(self.red, prop.reguladoras)
        salidas = [n for n in nueva.nodos if n.startswith("H~PRV")]
        self.assertEqual(len(salidas), 2)
        # cada portalateral cuelga de la salida de SU válvula
        t = nueva.tramos
        self.assertEqual(t["TPA0"].nodo_ini, "H~PRV~SU-H-S05")
        self.assertEqual(t["TPB0"].nodo_ini, "H~PRV~SU-H-S06")
        self.assertEqual(nueva.validar(), [])


class TestNodosPisados(unittest.TestCase):

    def test_la_tolerancia_no_depende_del_zoom(self):
        """A 1:4200 un píxel eran 21 cm, y los nodos de una red de goteo a 20 cm
        salían como «ocupan el mismo punto»."""
        red = red_hidrante(n_lat=1, n_em=3)
        pos = {n.id: (n.x, n.y) for n in red.nodos.values()}
        pos["EA0_1"] = (pos["EA0_0"][0] + 0.2, pos["EA0_0"][1])
        problemas = revision_mod.revisar(red, posiciones=pos, tolerancia=0.21)
        self.assertNotIn("nodos_pisados", [p.clave for p in problemas])
        pos["EA0_1"] = (pos["EA0_0"][0] + 0.01, pos["EA0_0"][1])
        problemas = revision_mod.revisar(red, posiciones=pos, tolerancia=0.21)
        self.assertIn("nodos_pisados", [p.clave for p in problemas])


class TestNodosDePaso(unittest.TestCase):
    """Caso real: el último nodo de cada portalateral, de donde sale el último
    lateral, salía como «nodo de paso» y el aviso proponía «Unir tramos», que
    habría juntado un portalateral con un lateral."""

    def _red(self):
        r = Red()
        r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=130.0))
        anterior = "F"
        # una matriz dibujada en 6 trazos del mismo diámetro: 5 juntas
        for i in range(6):
            n = f"N{i}"
            r.add_nodo(Nodo(n, TipoNodo.UNION, 0, 10 * (i + 1), 100))
            r.add_tramo(Tramo(f"C{i}", TipoTramo.MATRIZ, anterior, n, 10, tuberia=pvc('3"')))
            anterior = n
        # 6 portalaterales que terminan donde arranca su último lateral
        for k in range(6):
            p, e = f"P{k}", f"E{k}"
            r.add_nodo(Nodo(p, TipoNodo.UNION, 5 + k, 60, 100))
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, 5 + k, 70, 100, emisor=NC))
            r.add_tramo(Tramo(f"M{k}", TipoTramo.PORTALATERAL, "N5", p, 0.4,
                              tuberia=pvc('1 1/2"')))
            r.add_tramo(Tramo(f"L{k}", TipoTramo.LATERAL, p, e, 10, tuberia=MANGUERA))
        return r

    def test_solo_las_juntas_de_la_misma_tuberia(self):
        problemas = revision_mod.revisar(self._red())
        de_paso = [p for p in problemas if p.clave == "nodo_de_paso"]
        self.assertEqual(len(de_paso), 1)
        self.assertEqual(de_paso[0].nodos, ["N0", "N1", "N2", "N3", "N4"])

    def test_los_codos_no_son_de_paso(self):
        """Caso real: los cinco «nodos de paso» de la matriz eran sus codos a 90°.
        Ahí el nodo guarda la cota y la presión de la esquina."""
        red = self._red()
        for i in (0, 2, 4):                          # la matriz zigzaguea en N0, N2, N4
            red.nodos[f"N{i}"].x = 8.0
        problemas = revision_mod.revisar(red)
        self.assertNotIn("nodo_de_paso", [p.clave for p in problemas])  # quedan < 5

    def test_un_punto_alto_no_es_de_paso(self):
        red = self._red()
        red.nodos["N2"].cota = 101.0                  # 1 m sobre la recta: ventosa
        problemas = revision_mod.revisar(red)
        self.assertNotIn("nodo_de_paso", [p.clave for p in problemas])
        red.nodos["N2"].cota = 100.3                  # 30 cm: sigue siendo de paso
        problemas = revision_mod.revisar(red)
        self.assertIn("nodo_de_paso", [p.clave for p in problemas])

    def test_un_cambio_de_diametro_no_es_de_paso(self):
        red = self._red()
        red.tramos["C3"].tuberia = pvc('2"')         # telescópica: reduce en N2 y N3
        problemas = revision_mod.revisar(red)
        self.assertNotIn("nodo_de_paso", [p.clave for p in problemas])  # quedan 3 (< 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
