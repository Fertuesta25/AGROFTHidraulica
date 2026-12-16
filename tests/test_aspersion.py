"""Aspersión: el montaje sobre estaca y el marco contra el diámetro mojado.

    python3 tests/test_aspersion.py

Caso: VYR-802 AG con boquilla de 4 mm a 3 bar (1030 L/h), sobre estaca de
1.3 m con 1.5 m de microtubo de 13 mm, marco 12 × 12 m.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import adt as adt_mod                # noqa: E402
from agroft_hidraulica.core import agronomia as ag               # noqa: E402
from agroft_hidraulica.core import solver                        # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod         # noqa: E402
from agroft_hidraulica.core.catalogo import (                    # noqa: E402
    CatalogoEmisores,
    Emisor,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ModoEmisor, Nodo, Red, TipoNodo, TipoTramo, Tramo  # noqa: E402

H3 = 3 * 10.197
VYR = Emisor(nombre="VYR-802 AG 4 mm", tipo="aspersor", k=1030 / H3 ** 0.487, x=0.487,
             q_nom_lh=1030, p_nom_mca=round(H3, 2), p_min_mca=15.3, p_max_mca=40.79, radio_m=12.0,
             altura_m=1.3, tubo_largo_m=1.5, tubo_di_mm=13.0, tubo_k=2.0)


class TestMontaje(unittest.TestCase):

    def test_perdida(self):
        sin = VYR.perdida_montaje(0.0)
        self.assertAlmostEqual(sin, 1.3)                      # sin caudal, solo la altura
        p = VYR.perdida_montaje(1030)
        self.assertTrue(2.0 < p < 3.0, p)                     # 1.3 m + ~1.1 m de microtubo
        self.assertGreater(VYR.perdida_montaje(1180), p)

    def test_en_lateral(self):
        lat = VYR.en_lateral()
        self.assertTrue(lat.referido_lateral)
        self.assertIs(lat.en_lateral(), lat)                  # no se aplica dos veces
        self.assertAlmostEqual(lat.p_nom_mca, VYR.p_nom_mca + VYR.perdida_montaje(1030), places=3)
        self.assertGreater(lat.p_min_mca, VYR.p_min_mca + 1.3)
        # el caudal a la presión del lateral es el de la boquilla a su presión
        for hb in (15.3, H3, 40.0):
            q = VYR.caudal_lh(hb)
            self.assertAlmostEqual(lat.caudal_lh(hb + VYR.perdida_montaje(q)), q, delta=0.01 * q)
        self.assertEqual(lat.q_nom_lh, VYR.q_nom_lh)

    def test_sin_montaje_es_el_mismo(self):
        e = Emisor(nombre="a", tipo="aspersor", k=180.0, x=0.5, q_nom_lh=1000, p_nom_mca=30.0,
                   p_min_mca=15, p_max_mca=40)
        self.assertIs(e.en_lateral(), e)

    def test_json(self):
        c = CatalogoEmisores("x", [VYR])
        d = CatalogoEmisores.from_json(c.to_json()).emisores[0]
        self.assertEqual((d.altura_m, d.tubo_largo_m, d.tubo_di_mm, d.tubo_k), (1.3, 1.5, 13.0, 2.0))
        # un catálogo guardado antes de 0.82.30 (sin estos campos) sigue cargando
        viejo = c.to_json().replace('"altura_m": 1.3,', "")
        self.assertEqual(CatalogoEmisores.from_json(viejo).emisores[0].altura_m, 0.0)


def red_aspersion(emisor, n_lat=4, n_asp=6, carga=45.0):
    cat = catalogo_por_defecto()
    pvc = next(t for t in cat.tuberias if t.material == "PVC" and t.nominal == '3"' and t.clase == "C-7.5")
    pe = next(t for t in cat.tuberias if t.material == "PE 80" and t.nominal == "40 mm" and t.clase == "PN 6")
    r = Red()
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, -50, 100, carga_fija=100 + carga))
    r.add_nodo(Nodo("H", TipoNodo.UNION, 0, 0, 100))
    r.add_tramo(Tramo("M", TipoTramo.MATRIZ, "F", "H", 50, tuberia=pvc))
    prev = "H"
    for j in range(n_lat):
        p = f"P{j}"
        r.add_nodo(Nodo(p, TipoNodo.UNION, 0, 6 + 12 * j, 100))
        r.add_tramo(Tramo(f"TP{j}", TipoTramo.PORTALATERAL, prev, p, 6 if j == 0 else 12, tuberia=pvc))
        prev = anterior = p
        for i in range(n_asp):
            e = f"E{j}_{i}"
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, 6 + 12 * i, 6 + 12 * j, 100, emisor=emisor))
            r.add_tramo(Tramo(f"L{j}_{i}", TipoTramo.LATERAL, anterior, e, 6 if i == 0 else 12, tuberia=pe))
            anterior = e
    return r


class TestCalculoConEstaca(unittest.TestCase):

    def test_la_estaca_pide_mas_presion(self):
        sin = Emisor(**{**VYR.__dict__, "altura_m": 0.0, "tubo_largo_m": 0.0, "tubo_di_mm": 0.0,
                        "tubo_k": 0.0})
        r_sin, r_con = red_aspersion(sin), red_aspersion(VYR.en_lateral())
        solver.resolver(r_sin)
        solver.resolver(r_con)
        q = lambda r: sum(n.caudal_emitido_m3s for n in r.nodos.values() if n.tipo == TipoNodo.EMISOR)  # noqa: E731
        self.assertLess(q(r_con), q(r_sin))                   # misma carga, menos agua
        a_sin, a_con = adt_mod.calcular_adt(r_sin), adt_mod.calcular_adt(r_con)
        self.assertGreater(a_con.adt - a_sin.adt, 2.0)        # ~2.4 m de estaca y microtubo
        su = su_mod.evaluar(r_con)[0]
        self.assertAlmostEqual(su.dh_admisible, 0.10 / su.x * VYR.en_lateral().p_nom_mca, places=2)


class TestMarcoAspersion(unittest.TestCase):

    def datos(self, viento, marco=12.0):
        return ag.DatosAgronomicos(sistema=ag.Sistema.ASPERSION, eto=5.0, kc=1.0,
                                   marco_aspersores=marco, marco_lateral=marco, q_aspersor=1030,
                                   tiempo_cambio=0.0, diametro_aspersor=24.0, viento_ms=viento,
                                   area_total_ha=10, intervalo=3, jornada=20)

    def test_fracciones(self):
        self.assertEqual(ag.fraccion_por_viento(0.0), 0.60)
        self.assertEqual(ag.fraccion_por_viento(3.0), 0.50)
        self.assertEqual(ag.fraccion_por_viento(6.0), 0.40)

    def test_12x12_con_24_m(self):
        r = ag.calcular(self.datos(1.5))
        self.assertAlmostEqual(r.espaciamiento_max, 14.4)
        self.assertAlmostEqual(r.pluviometria, 1030 / 144.0)
        self.assertFalse(any("separación máxima" in a for a in r.alertas))
        r = ag.calcular(self.datos(5.0))
        self.assertAlmostEqual(r.espaciamiento_max, 9.6)
        self.assertTrue(any("separación máxima" in a for a in r.alertas))

    def test_sin_diametro_no_se_comprueba(self):
        d = self.datos(6.0)
        d.diametro_aspersor = 0.0
        r = ag.calcular(d)
        self.assertEqual(r.espaciamiento_max, 0.0)
        self.assertFalse(any("separación máxima" in a for a in r.alertas))


if __name__ == "__main__":
    unittest.main()
