"""Rótulos de obra del plano: textos, posiciones y la hoja que hace falta.

    python3 tests/test_rotulos_plano.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import plano as plano_mod                       # noqa: E402
from agroft_hidraulica.core import rotulos_plano as rp                      # noqa: E402
from agroft_hidraulica.core.catalogo import Emisor, catalogo_por_defecto     # noqa: E402
from agroft_hidraulica.core.red import (                                     # noqa: E402
    Nodo, Red, TipoNodo, TipoTramo, TipoValvula, Tramo)

ASP = Emisor(nombre="VYR-802 AG", tipo="aspersor", k=180.0, x=0.5, q_nom_lh=1030,
             p_nom_mca=30.6, p_min_mca=15, p_max_mca=40, radio_m=12.0)


def tubo(material, nominal, clase):
    cat = catalogo_por_defecto()
    return next(t for t in cat.tuberias
                if t.material == material and t.nominal == nominal and t.clase == clase)


def red_de_prueba():
    """Fuente → matriz (2 tramos, 110) → válvula → portalateral (90 y 63) con
    laterales de 4 aspersores a cada lado, cada 12 m."""
    m110 = tubo("PE 100", "110 mm", "PN 6")
    p90, p63 = tubo("PE 100", "90 mm", "PN 6"), tubo("PE 100", "63 mm", "PN 6")
    lat = tubo("PE 80", "40 mm", "PN 6")
    r = Red()
    r.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, 0, carga_fija=50))
    r.add_nodo(Nodo("N1", TipoNodo.UNION, 100, 0, 0))
    r.add_nodo(Nodo("N2", TipoNodo.UNION, 160, 0, 0))
    r.add_tramo(Tramo("C1", TipoTramo.MATRIZ, "R", "N1", 100, tuberia=m110))
    r.add_tramo(Tramo("C2", TipoTramo.MATRIZ, "N1", "N2", 60, tuberia=m110))
    r.add_nodo(Nodo("P01", TipoNodo.HIDRANTE, 161, 0, 0))
    r.add_tramo(Tramo("VA1", TipoTramo.VALVULA, "N2", "P01", 1, valvula=TipoValvula.TCV,
                      subunidad="S1"))
    previo = "P01"
    for j in range(4):
        p = f"P{j + 1}"
        r.add_nodo(Nodo(p, TipoNodo.UNION, 161, 6 + 12 * j, 0))
        r.add_tramo(Tramo(f"M{j + 1}", TipoTramo.PORTALATERAL, previo, p, 6 if j == 0 else 12,
                          tuberia=p90 if j < 2 else p63, subunidad="S1"))
        previo = p
        for lado in (-1, 1):
            ant = p
            for i in range(4):
                e = f"E{j}{lado}{i}"
                r.add_nodo(Nodo(e, TipoNodo.EMISOR, 161 + lado * (6 + 12 * i), 6 + 12 * j, 0,
                                emisor=ASP))
                r.add_tramo(Tramo(f"L{j}{lado}{i}", TipoTramo.LATERAL, ant, e,
                                  6 if i == 0 else 12, tuberia=lat, subunidad="S1"))
                ant = e
    r.nodos["P01"].presion = 35.62
    r.tramos["VA1"].caudal_m3s = 0.0091
    return r


SU = rp.SubunidadPlano("S1", "1", 0.4502, (161.0, 24.0), [(110, 0), (210, 0), (210, 48), (110, 48)])


class TestTextos(unittest.TestCase):

    def test_tuberia(self):
        self.assertEqual(rp.texto_tuberia(tubo("PE 100", "110 mm", "PN 6"), 160.4), "110/6-160m")
        pvc = next(t for t in catalogo_por_defecto().tuberias if t.material == "PVC"
                   and t.clase == "C-7.5")
        self.assertEqual(rp.clase_corta(pvc), "7.5")

    def test_turno_y_valvula(self):
        self.assertEqual(rp.texto_turno("1"), "T-I")
        self.assertEqual(rp.texto_turno("T4"), "T-IV")
        self.assertEqual(rp.texto_turno("14"), "T-XIV")
        self.assertEqual(rp.texto_turno("A"), "T-A")
        self.assertEqual(rp.texto_turno(""), "")
        self.assertEqual(rp.nombre_valvula("VA12", 3), "V-12")
        self.assertEqual(rp.nombre_valvula("valv", 3), "V-3")

    def test_numeros(self):
        self.assertEqual(rp.texto_presion(15.0), "15")
        self.assertEqual(rp.texto_presion(15.46), "15.5")
        self.assertEqual(rp.texto_area(1.5), "1.5 has")
        self.assertEqual(rp.texto_caudal(7.6249), "7.62\nl/s")
        self.assertEqual(rp.texto_laterales(43), "43 laterales")
        self.assertEqual(rp.texto_laterales(1), "1 lateral")

    def test_detalle(self):
        t = rp.texto_detalle("VYR-802 AG", tubo("PE 80", "40 mm", "PN 6"), 1030, 12.0, 54.0)
        self.assertEqual(t, "VYR-802 AG\n40/6/1030/12.00 M\n54 M")
        self.assertEqual(rp.texto_detalle("HYDRO PC", None, 1.6, 0.5, 99.75),
                         "HYDRO PC\n1.6/0.50 M\n100 M")

    def test_lateral_agrupado(self):
        """Un nudo que representa 200 goteros: el caudal y la separación de cada uno."""
        gotero = Emisor(nombre="Hydro PC 1.6 L/h", tipo="gotero", k=320, x=0, q_nom_lh=320,
                        p_nom_mca=10.2, p_min_mca=7.6, p_max_mca=35)
        r = Red()
        r.add_nodo(Nodo("P", TipoNodo.UNION, 0, 0, 0))
        r.add_nodo(Nodo("E", TipoNodo.EMISOR, 99.75, 0, 0, emisor=gotero, n_emisores=200))
        r.add_tramo(Tramo("L", TipoTramo.LATERAL, "P", "E", 99.75,
                          tuberia=tubo("PE 80", "40 mm", "PN 6")))
        nombre, q, sep = rp.emisor_del_lateral(r, ["L"], 99.75)
        self.assertEqual(nombre, "Hydro PC 1.6 L/h")
        self.assertAlmostEqual(q, 1.6)
        self.assertAlmostEqual(sep, 0.49875)

    def test_derecho(self):
        for a in (-180, -135, -91, 91, 135, 180, 270):
            d = rp.derecho(a)
            self.assertTrue(-90 < d <= 90, (a, d))


class TestTramos(unittest.TestCase):
    """Un rótulo por tramo entre ramales; los muy cortos se suman al vecino."""

    def red(self):
        pvc4 = next(t for t in catalogo_por_defecto().tuberias
                    if t.material == "PVC" and t.clase == "C-5" and t.nominal == '4"')
        pvc3 = next(t for t in catalogo_por_defecto().tuberias
                    if t.material == "PVC" and t.clase == "C-5" and t.nominal == '3"')
        r = Red()
        r.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, 0, carga_fija=50))
        for nid, x in (("A", 100), ("B", 102), ("C", 200), ("D", 300)):
            r.add_nodo(Nodo(nid, TipoNodo.UNION, x, 0, 0))
        r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R", "A", 100, tuberia=pvc4))
        r.add_tramo(Tramo("T2", TipoTramo.MATRIZ, "A", "B", 2, tuberia=pvc4))     # corto
        r.add_tramo(Tramo("T3", TipoTramo.MATRIZ, "B", "C", 98, tuberia=pvc4))
        r.add_tramo(Tramo("T4", TipoTramo.MATRIZ, "C", "D", 100, tuberia=pvc3))
        # ramales: una válvula en A y otra en B parten la matriz ahí
        for n, h in (("A", "HA"), ("B", "HB")):
            r.add_nodo(Nodo(h, TipoNodo.HIDRANTE, r.nodos[n].x, -1, 0))
            r.add_tramo(Tramo(f"V{n}", TipoTramo.VALVULA, n, h, 1, valvula=TipoValvula.TCV))
        return r

    def test_en_mm_y_por_tramo(self):
        r = self.red()
        res = rp.construir(r, rp.traza_recta(r), [], 1.0)
        textos = sorted(x.texto for x in res.de_clase("tuberia"))
        # el de 2 m entre las dos válvulas no lleva rótulo: se suma al vecino
        # del mismo diámetro más largo (el de 100 m)
        self.assertEqual(textos, ["110/5-102m", "110/5-98m", "90/5-100m"])

    def test_texto(self):
        pvc4 = next(t for t in catalogo_por_defecto().tuberias
                    if t.material == "PVC" and t.clase == "C-5" and t.nominal == '4"')
        self.assertEqual(rp.texto_tuberia(pvc4, 151.4), "110/5-151m")
        self.assertEqual(rp.diametro_mm(pvc4), "110")


class TestConstruir(unittest.TestCase):

    def setUp(self):
        self.red = red_de_prueba()
        self.res = rp.construir(self.red, rp.traza_recta(self.red), [SU], 1.25,
                                {"VA1": 35.62}, {"S1": 9.1})

    def test_tuberias_por_tirada(self):
        textos = sorted(r.texto for r in self.res.de_clase("tuberia"))
        # matriz de dos tramos en una sola tirada; portalateral telescópico en dos
        self.assertEqual(textos, ["110/6-160m", "63/6-24m", "90/6-18m"])
        m = next(r for r in self.res.de_clase("tuberia") if r.texto == "110/6-160m")
        self.assertAlmostEqual(m.angulo, 0.0)
        self.assertGreater(m.y, 0.0)                     # encima de la tubería
        self.assertAlmostEqual(m.y, 1.9 * 1.25)

    def test_valvula(self):
        v = self.res.de_clase("valvula")
        p = self.res.de_clase("presion")
        self.assertEqual([r.texto for r in v], ["V-1"])
        self.assertEqual([r.texto for r in p], ["35.6"])
        # el número encima del triángulo
        self.assertAlmostEqual(v[0].x, p[0].x)
        self.assertGreater(v[0].y, p[0].y)
        # el triángulo en la esquina inferior derecha de la subunidad (210, 0):
        # 6 + 4.75 mm hacia la izquierda por el lado de abajo y 10 mm hacia dentro
        self.assertAlmostEqual(p[0].x, 210 - 10.75 * 1.25)
        self.assertAlmostEqual(p[0].y, 10.0 * 1.25)
        self.assertEqual(self.res.avisos, [])

    def test_bloque_de_la_subunidad(self):
        por = {r.clase: r for r in self.res.rotulos if r.subunidad == "S1"
               and r.clase in ("turno", "area", "caudal", "laterales")}
        self.assertEqual(por["turno"].texto, "T-I")
        self.assertEqual(por["area"].texto, "0.45 has")
        self.assertEqual(por["caudal"].texto, "9.10\nl/s")
        self.assertEqual(por["laterales"].texto, "8 laterales")
        ys = [por[c].y for c in ("turno", "area", "caudal", "laterales")]
        self.assertEqual(ys, sorted(ys, reverse=True))   # de arriba abajo
        self.assertTrue(all(por[c].x == 161.0 for c in por))

    def test_detalle_con_flecha(self):
        d = self.res.de_clase("detalle")
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0].texto, "VYR-802 AG\n40/6/1030/12.00 M\n42 M")
        self.assertEqual(len(self.res.guias), 1)
        (x0, y0), (x1, y1) = self.res.guias[0].puntos
        # sobre un lateral (a la altura de una fila de aspersores) y paralela a él
        self.assertTrue(any(abs(y0 - (6 + 12 * j)) < 1e-6 for j in range(4)), y0)
        self.assertAlmostEqual(y0, y1)
        # la punta hacia el final del lateral, lejos del portalateral (x = 161)
        self.assertGreater(abs(x1 - 161), abs(x0 - 161))
        self.assertTrue(-90 < d[0].angulo <= 90)
        # a la izquierda del bloque del centro (aquí, al norte: los laterales van
        # de este a oeste) y el texto a la izquierda de su lateral
        self.assertGreater(y0, 24.0)
        self.assertGreater(d[0].y, y0)

    def test_sin_presion_avisa(self):
        res = rp.construir(self.red, rp.traza_recta(self.red), [SU], 1.0, {}, {})
        self.assertFalse(res.de_clase("presion"))
        self.assertTrue(res.avisos)
        self.assertFalse(any(r.clase == "caudal" for r in res.rotulos))


class TestDiametros(unittest.TestCase):

    def test_grosor_y_color_por_diametro(self):
        clases = plano_mod.clases_de_diametro([
            ("PVC", "C-5", '4"', 105.0), ("PVC", "C-5", '10"', 260.0),
            ("PVC", "C-5", '2"', 54.0), ("PVC", "C-5", '4"', 105.0),
            ("PE 100", "PN 6", "110 mm", 103.6)])
        self.assertEqual([c.nominal for c in clases], ['10"', '4"', "110 mm", '2"'])
        anchos = [c.ancho_mm for c in clases]
        self.assertEqual(anchos, sorted(anchos, reverse=True))     # más grueso, más ancho
        self.assertAlmostEqual(anchos[0], plano_mod.ANCHO_MAX)
        self.assertAlmostEqual(anchos[-1], plano_mod.ANCHO_MIN)
        self.assertEqual(len({c.color for c in clases}), 4)          # cada uno su color
        self.assertEqual(clases[0].etiqueta, 'Ø 10" PVC C-5')
        con_mm = plano_mod.clases_de_diametro([("PVC", "C-5", '4"', 104.6)],
                                              {("PVC", "C-5", '4"'): 110.0})
        self.assertEqual(con_mm[0].etiqueta, "Ø 110 PVC C-5")
        self.assertIn("\"nominal\" = '10\"'", clases[0].filtro)
        self.assertIn("\"tipo\" <> 'lateral'", clases[0].filtro)

    def test_un_solo_diametro(self):
        (c,) = plano_mod.clases_de_diametro([("PE 100", "PN 6", "110 mm", 103.6)])
        self.assertAlmostEqual(c.ancho_mm, plano_mod.ANCHO_MAX)


class TestEsquina(unittest.TestCase):

    def test_esquina_de_un_rombo_girado(self):
        # una subunidad girada: la esquina sureste es (100, -10)
        anillo = [(0, 0), (100, -10), (110, 50), (10, 60), (0, 0)]
        x, y = rp.esquina_inferior_derecha(anillo, 1.0)
        self.assertLess(x, 100)              # hacia la izquierda por el lado de abajo
        self.assertGreater(y, -10)           # y hacia dentro
        self.assertTrue(rp._dentro(x, y, anillo))


class TestHoja(unittest.TestCase):

    def test_pastos_en_a4(self):
        self.assertEqual(plano_mod.elegir_papel(115, 205, 63), ("A4", 1250))

    def test_fundo_grande_pide_hoja_mayor(self):
        papel, escala = plano_mod.elegir_papel(800, 600, 122)
        self.assertIn(papel, ("A2", "A1"))
        self.assertGreaterEqual(122 * 1000 / escala, 45.0)

    def test_si_no_cabe_a0(self):
        papel, _e = plano_mod.elegir_papel(3000, 2000, 30)
        self.assertEqual(papel, "A0")

    def test_clave(self):
        h = plano_mod.cuadro_html([("PE 100 PN 6 110 mm", "matriz", 160.0)], con_clave=True)
        self.assertIn("160/5-160m", h)
        self.assertIn("Total", h)


if __name__ == "__main__":
    unittest.main()
