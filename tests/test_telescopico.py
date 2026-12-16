"""El portalateral telescópico: óptimo exacto y rápido con muchas salidas.

    python3 tests/test_telescopico.py

La programación dinámica poda con dos cotas (la carga que falta y el costo que
falta). Aquí se contrasta contra la fuerza bruta, que prueba todos los cortes
y todos los diámetros, en casos pequeños al azar; y se comprueba que un
portalateral con salidas cada 2 m, el que tardaba casi un minuto, sale en
menos de dos segundos.
"""

from __future__ import annotations

import itertools
import os
import random
import sys
import time
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import dimensionado as dim          # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_por_defecto  # noqa: E402
from agroft_hidraulica.core.red import ParametrosProyecto        # noqa: E402

CAT = catalogo_por_defecto()
P = ParametrosProyecto()


def segmentos(n, q_salida, sep, dz=0.0):
    return [
        dim.SegmentoPortalateral(f"s{i}", sep, q_salida * (n - i), dz)
        for i in range(n)
    ]


def fuerza_bruta(segs, material, dh, max_d, pn=None):
    """Todos los repartos en bloques contiguos de diámetro no creciente."""
    cand = sorted(CAT.filtrar(material, pn), key=lambda t: -t.di_mm)
    hay_costos = any(t.costo > 0 for t in cand)
    n = len(segs)
    h = [[None if t.velocidad(s.caudal_m3s) > P.v_max else dim._hf_seg(s, t, P.metodo_perdida)
          for t in cand] for s in segs]
    c = [[(t.costo if hay_costos else t.di_mm ** 2) * s.longitud for t in cand] for s in segs]
    presupuesto = dh - sum(s.dz for s in segs)
    mejor = None
    for k in range(1, max_d + 1):
        for cortes in itertools.combinations(range(1, n), k - 1):
            limites = (0,) + cortes + (n,)
            # de mayor a menor diámetro: índices crecientes en `cand`
            for dias in itertools.combinations(range(len(cand)), k):
                ht = ct = 0.0
                ok = True
                for b in range(k):
                    for i in range(limites[b], limites[b + 1]):
                        hh = h[i][dias[b]]
                        if hh is None:
                            ok = False
                            break
                        ht += hh
                        ct += c[i][dias[b]]
                    if not ok:
                        break
                if ok and ht <= presupuesto and (mejor is None or ct < mejor - 1e-9):
                    mejor = ct
    return mejor


class TestTelescopico(unittest.TestCase):

    def costo_dp(self, segs, material, dh, max_d):
        r = dim.dimensionar_portalateral(segs, CAT, dh, P, material=material,
                                         telescopico=True, max_diametros=max_d)
        if not r.ok:
            return None
        cand = CAT.filtrar(material)
        hay_costos = any(t.costo > 0 for t in cand)
        return sum((t.costo if hay_costos else t.di_mm ** 2) * s.longitud
                   for s, t in r.asignacion)

    def test_coincide_con_la_fuerza_bruta(self):
        azar = random.Random(7)
        casos = 0
        for _ in range(15):
            n = azar.randint(3, 6)
            q = azar.uniform(0.0002, 0.0015)
            sep = azar.choice([3.0, 6.0, 9.0, 12.0])
            dh = azar.uniform(0.8, 4.0)
            max_d = azar.randint(1, 3)
            material = azar.choice(["PVC", "PE 80"])
            segs = segmentos(n, q, sep, azar.choice([0.0, 0.05, -0.05]))
            with self.subTest(n=n, q=q, sep=sep, dh=dh, max_d=max_d, mat=material):
                esperado = fuerza_bruta(segs, material, dh, max_d)
                obtenido = self.costo_dp(segs, material, dh, max_d)
                if esperado is None:
                    self.assertIsNone(obtenido)
                else:
                    casos += 1
                    self.assertIsNotNone(obtenido)
                    self.assertAlmostEqual(obtenido, esperado, delta=1e-6 * esperado)
        self.assertGreater(casos, 5, "casi ningún caso factible: la prueba no prueba")

    def test_nunca_mas_caro_que_el_diametro_unico(self):
        segs = segmentos(40, 0.0003, 3.0)
        uno = dim.dimensionar_portalateral(segs, CAT, 3.0, P, material="PVC", telescopico=False)
        varios = dim.dimensionar_portalateral(segs, CAT, 3.0, P, material="PVC",
                                              telescopico=True, max_diametros=3)
        self.assertTrue(uno.ok and varios.ok)
        costo = lambda r: sum(t.di_mm ** 2 * s.longitud for s, t in r.asignacion)  # noqa: E731
        self.assertLessEqual(costo(varios), costo(uno) + 1e-6)

    def test_sesenta_salidas_cada_dos_metros_es_rapido(self):
        """El caso que colgaba QGIS casi un minuto."""
        segs = segmentos(60, 60 * 2.0 / 3.6e6 * 2, 2.0)     # 60 emisores de 2 L/h a cada lado
        inicio = time.perf_counter()
        r = dim.dimensionar_portalateral(segs, CAT, 6.0, P, material="PE 80",
                                         telescopico=True, max_diametros=2)
        self.assertTrue(r.ok, r.mensajes)
        self.assertLess(time.perf_counter() - inicio, 2.0)
        diametros = [t.di_mm for _s, t in r.asignacion]
        self.assertEqual(diametros, sorted(diametros, reverse=True))
        self.assertLessEqual(len(set(diametros)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
