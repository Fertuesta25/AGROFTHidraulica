"""Catálogo Hidrostal ISO 2858 (0.89) y la marca de cada bomba."""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import bomba as b  # noqa: E402
from agroft_hidraulica.core import bombas_hidrostal as bh  # noqa: E402


def _una(nombre):
    for c in bh.curvas():
        if c.nombre == nombre:
            return c
    raise AssertionError(f"{nombre} no está en el catálogo")


class Datos(unittest.TestCase):

    def test_cuantas_y_sin_nombres_repetidos(self):
        cs = bh.curvas()
        self.assertEqual(len(cs), 406)
        self.assertEqual(len({c.nombre for c in cs}), 406)
        self.assertEqual(len(bh.curvas("fierro")) + len(bh.curvas("inox")), 406)
        modelos = {m for m, *_ in bh.PLANOS}
        self.assertEqual(len(modelos), 25)

    def test_todas_se_pueden_usar(self):
        for c in bh.curvas():
            self.assertEqual(c.problemas(), [], c.nombre)
            self.assertTrue(c.de_fabrica)
            self.assertEqual(c.marca, "Hidrostal")
            self.assertGreater(c.rpm, 800)
            self.assertEqual(c.potencia_kw, 0.0, "son de eje libre")

    def test_el_rendimiento_es_una_colina(self):
        for c in bh.curvas():
            eta = sorted(c.rendimientos)
            self.assertGreaterEqual(len(eta), 3, c.nombre)
            valores = [e for _q, e in eta]
            cima = valores.index(max(valores))
            self.assertEqual(valores[:cima + 1], sorted(valores[:cima + 1]), c.nombre)
            self.assertEqual(valores[cima:], sorted(valores[cima:], reverse=True), c.nombre)
            self.assertTrue(0.3 <= c.rendimiento_max <= 0.9, c.nombre)
            self.assertLessEqual(eta[-1][0], c.ordenada()[-1][0] * 1.011, c.nombre)

    def test_npsh_creciente_donde_lo_hay(self):
        con = [c for c in bh.curvas() if c.npshr]
        self.assertGreater(len(con), 350)
        for c in con:
            self.assertLessEqual(c.npshr[0][1], c.npshr[-1][1] + 1e-9, c.nombre)

    def test_valores_leidos_del_grafico(self):
        # contrastados a ojo con las páginas 5, 17 y 30 del catálogo
        c = _una("Hidrostal 32-125 Ø146 3430 rpm")
        self.assertAlmostEqual(c.h0(), 41.1, delta=0.5)
        self.assertAlmostEqual(c.ordenada()[-1][0] * 1000, 9.4, delta=0.2)
        self.assertAlmostEqual(c.rendimiento_max, 0.62, delta=0.011)
        c = _una("Hidrostal 65-200 Ø224 3540 rpm")
        self.assertAlmostEqual(c.h0(), 106, delta=1.5)
        c = _una("Hidrostal 200-400 Ø448 1790 rpm")
        self.assertAlmostEqual(c.h0(), 104, delta=1.5)
        self.assertAlmostEqual(c.rendimiento_max, 0.875, delta=0.011)
        self.assertEqual(c.npshr, [], "ese gráfico no trae NPSH")

    def test_leyes_de_semejanza_entre_velocidades(self):
        """Mismo modelo e impulsor a dos velocidades: H0 escala con n²."""
        por = {}
        for m, rpm, mat, _pag, _n, imp in bh.PLANOS:
            for d, hq, _eta in imp:
                por.setdefault((m, mat, d), []).append((rpm, hq[0][1]))
        comparadas = 0
        for clave, lista in por.items():
            if len(lista) < 2:
                continue
            (n1, h1), (n2, h2) = sorted(lista)[:2]
            esperado = h1 * (n2 / n1) ** 2
            self.assertAlmostEqual(h2 / esperado, 1.0, delta=0.12, msg=str(clave))
            comparadas += 1
        self.assertGreater(comparadas, 150)

    def test_la_caja_inox_rinde_menos(self):
        f = _una("Hidrostal 100-200 Ø224 1745 rpm")
        i = _una("Hidrostal 100-200 Ø224 1745 rpm inox")
        self.assertLess(i.rendimiento_max, f.rendimiento_max)
        self.assertIn("inoxidable", i.ficha)


class Marca(unittest.TestCase):

    def test_marca_de_cada_origen(self):
        from agroft_hidraulica.core import bombas_pedrollo, motobombas

        self.assertEqual(b.marca_de(bombas_pedrollo.curvas()[0]), "Pedrollo")
        self.assertEqual(b.marca_de(motobombas.curvas()[0]), "Honda")
        self.assertEqual(b.marca_de(bh.curvas()[0]), "Hidrostal")
        self.assertEqual(b.marca_de(b.CurvaBomba(nombre="MIA 1")), b.SIN_MARCA)
        self.assertEqual(b.marca_de(b.CurvaBomba(nombre="X", marca="Grundfos")), "Grundfos")

    def test_la_marca_se_guarda(self):
        c = b.CurvaBomba(puntos=[(0, 30), (0.01, 20)], nombre="X", marca="Grundfos")
        self.assertEqual(b.CurvaBomba.from_dict(c.to_dict()).marca, "Grundfos")
        self.assertNotIn("marca", b.CurvaBomba(puntos=[(0, 1)], nombre="Y").to_dict())

    def test_el_csv_trae_la_marca(self):
        cs, _avisos = b.curvas_desde_csv("modelo;q_ls;h_m;marca\nA;0;30;KSB\nA;10;20;KSB\n")
        self.assertEqual(cs[0].marca, "KSB")

    def test_estan_en_el_catalogo_de_fabrica(self):
        from agroft_hidraulica.gis import almacen

        marcas = {b.marca_de(c) for c in almacen.catalogos_de_fabrica()}
        self.assertEqual(marcas, {"Pedrollo", "Hidrostal", "Honda"})


class Seleccion(unittest.TestCase):

    def test_las_de_eje_libre_se_ordenan_por_la_potencia_al_eje(self):
        from agroft_hidraulica.gis import almacen

        s = [b.Sistema("T1", 71.0, 0.0693, 20.0)]
        cand = b.seleccionar_bombas(almacen.catalogos_de_fabrica(), s)
        self.assertTrue(cand)
        claves = [b.potencia_para_ordenar(c) for c in cand]
        self.assertEqual(claves, sorted(claves))
        self.assertTrue(any(c.curva.marca == "Hidrostal" for c in cand))
        texto = b.texto_seleccion(cand, "x")
        self.assertIn("eje", texto)

    def test_potencia_al_eje(self):
        c = _una("Hidrostal 65-200 Ø224 3540 rpm")
        q = 0.04
        h = c.carga(q)
        p = b.potencia_eje_kw(c, q, h)
        self.assertAlmostEqual(p, b.G * q * h / c.rendimiento(q), places=6)
        self.assertEqual(b.potencia_eje_kw(b.CurvaBomba(nombre="x"), q, h), 0.0)


class FilasDelDialogo(unittest.TestCase):

    def test_los_caudales_del_rendimiento_entran_como_filas(self):
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:  # pragma: no cover
            import test_ciclo_vida as cv
        if cv.QT is None:
            self.skipTest("sin Qt")
        cv._preparar_entorno()
        from agroft_hidraulica.gui.dialogo_bomba import filas_de
        c = _una("Hidrostal 32-125 Ø146 3430 rpm")
        filas = filas_de(c)
        qs = [q for q, _h in filas]
        self.assertEqual(qs, sorted(qs))
        for q, _e in c.rendimientos:
            self.assertTrue(any(abs(q - x) < 1e-9 for x in qs))
        # la H de las filas añadidas cae sobre la curva
        for q, h in filas:
            self.assertAlmostEqual(h, b._interpolar(c.ordenada(), q), places=9)
        self.assertEqual(b.CurvaBomba(puntos=filas).problemas(), [])


if __name__ == "__main__":
    unittest.main()
