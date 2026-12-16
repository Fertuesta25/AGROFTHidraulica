# -*- coding: utf-8 -*-
"""Válvula de alivio: dónde, a cuánto y qué deja por subir de clase (0.129.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import alivio as al                     # noqa: E402
from agroft_hidraulica.core import clases as cl                     # noqa: E402
from agroft_hidraulica.core import presiones as pres                # noqa: E402
from agroft_hidraulica.core import revision                         # noqa: E402
from agroft_hidraulica.core import solver                           # noqa: E402
from agroft_hidraulica.tests.test_clases import CATALOGO, de_catalogo  # noqa: E402
from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo  # noqa: E402


def ladera(h=30.0, cm=90.0, ch=72.0, nominal='8"', clase="C-5"):
    """Bomba arriba y conducción que baja: W, B (100) → M (cm) → H (ch)."""
    r = red_bombeo(h=h)
    r.nodos["M"].cota, r.nodos["H"].cota = cm, ch
    for t in r.tuberias():
        t.tuberia = de_catalogo(clase, nominal)
    solver.resolver(r)
    return r


class TestParametro(unittest.TestCase):

    def test_se_lee_el_texto(self):
        r = ladera()
        r.parametros.valvulas_alivio = "M=30.5; H = 40 m ;B=45,5"
        self.assertEqual(pres.alivios_de(r), {"M": 30.5, "H": 40.0, "B": 45.5})
        self.assertEqual(pres.alivios_mal_escritos(r), [])

    def test_lo_que_no_se_entiende_se_deja_fuera_y_se_dice(self):
        r = ladera()
        r.parametros.valvulas_alivio = "M=30; NOEXISTE=20; H; B=cuarenta; M=-3"
        self.assertEqual(pres.alivios_de(r), {"M": 30.0})
        self.assertEqual(pres.alivios_mal_escritos(r),
                         ["NOEXISTE=20", "H", "B=cuarenta"])

    def test_vacio(self):
        r = ladera()
        self.assertEqual(pres.alivios_de(r), {})
        self.assertEqual(pres.texto_alivios({}), "")
        self.assertEqual(pres.texto_alivios({"M": 30.5, "B": 44.0}), "M=30.5; B=44")


class TestRedParada(unittest.TestCase):

    def test_el_nudo_no_pasa_del_tarado_y_aguas_abajo_tampoco(self):
        r = ladera()
        sin = pres.presiones_estaticas(r)
        r.parametros.valvulas_alivio = "M=30"
        con = pres.presiones_estaticas(r)
        self.assertAlmostEqual(con["M"], 30.0)
        self.assertAlmostEqual(con["H"], 30.0 + r.nodos["M"].cota - r.nodos["H"].cota)
        self.assertLess(con["H"], sin["H"])
        # aguas arriba, del lado seguro, sigue la de cierre de la bomba
        self.assertAlmostEqual(con["B"], sin["B"])

    def test_un_tarado_mas_alto_que_la_parada_no_cambia_nada(self):
        r = ladera()
        sin = pres.presiones_estaticas(r)
        r.parametros.valvulas_alivio = "M=500"
        self.assertEqual(pres.presiones_estaticas(r), sin)

    def test_verificar_pn_y_la_revision_la_cuentan(self):
        r = ladera()
        self.assertEqual(sum(f.excede_estatica for f in pres.verificar_pn(r)), 1)
        self.assertIn("pn_parada", {p.clave for p in revision.presion_nominal(r)})
        r.parametros.valvulas_alivio = "M=30.5"
        self.assertEqual(sum(f.excede_estatica for f in pres.verificar_pn(r)), 0)
        self.assertNotIn("pn_parada", {p.clave for p in revision.presion_nominal(r)})

    def test_la_clase_propuesta_tambien(self):
        r = ladera()
        self.assertTrue(cl.proponer([("", r)], CATALOGO, cl.PARADA, red_parada=r).cambios)
        r.parametros.valvulas_alivio = "M=30.5"
        self.assertEqual(cl.proponer([("", r)], CATALOGO, cl.PARADA, red_parada=r).cambios, [])


class TestProponer(unittest.TestCase):

    def test_el_tarado_queda_sobre_la_marcha(self):
        self.assertEqual(al.tarado_minimo(40.0), 44.0)        # 10 por ciento
        self.assertEqual(al.tarado_minimo(10.0), 13.0)        # el mínimo de 3 m
        self.assertEqual(al.tarado_minimo(27.2), 30.5)        # a medio metro, hacia arriba

    def test_la_pone_donde_la_marcha_llega_con_poca_presion(self):
        r = ladera()
        res = al.proponer(r)
        self.assertEqual((res.antes.tramos, res.antes.longitud), (1, 750.0))
        self.assertEqual([v.nodo for v in res.valvulas], ["M"])
        v = res.valvulas[0]
        self.assertGreaterEqual(v.tarado, v.p_marcha + al.MARGEN_MINIMO - 1e-9)
        self.assertLess(v.tarado, v.p_parada)
        self.assertTrue(res.resuelve_todo)
        self.assertEqual(res.texto, f"M={v.tarado:g}")
        # y puesta en los parámetros, la verificación lo confirma
        r.parametros.valvulas_alivio = res.texto
        self.assertEqual(sum(f.excede_estatica for f in pres.verificar_pn(r)), 0)

    def test_no_toca_los_parametros_ni_parte_de_lo_que_haya(self):
        r = ladera()
        r.parametros.valvulas_alivio = "M=30.5"
        res = al.proponer(r)
        self.assertEqual(r.parametros.valvulas_alivio, "M=30.5")
        self.assertEqual(res.antes.tramos, 1)                 # el balance es sin válvulas
        self.assertEqual([v.nodo for v in res.valvulas], ["M"])

    def test_dos_valvulas_si_una_no_alcanza(self):
        r = ladera(h=40.0, nominal='6"')
        una = al.proponer(r, max_valvulas=1)
        dos = al.proponer(r, max_valvulas=2)
        self.assertEqual(len(una.valvulas), 1)
        self.assertGreater(una.despues.tramos, 0)
        self.assertEqual(len(dos.valvulas), 2)
        self.assertLess(dos.despues.longitud, una.despues.longitud)
        self.assertEqual(len(dos.pasos), 2)

    def test_en_llano_no_hay_tarado_que_quepa(self):
        """Marcha de más de 50 m y clase de 51 m: el tarado mínimo ya pasa la clase."""
        r = ladera(h=58.0, cm=100.0, ch=100.0, nominal='10"')
        res = al.proponer(r)
        self.assertGreater(res.antes.tramos, 0)
        self.assertEqual(res.valvulas, [])
        self.assertIn("subir de clase", " ".join(res.mensajes))
        self.assertIn("subir de clase", al.tabla_html(res))

    def test_sin_problema_no_propone(self):
        r = ladera(clase="C-10")
        res = al.proponer(r)
        self.assertEqual(res.antes.tramos, 0)
        self.assertEqual(res.valvulas, [])
        self.assertIn("no hace falta", al.tabla_html(res))

    def test_con_variador_el_tarado_sale_de_los_turnos(self):
        entera, turno = ladera(), ladera()
        for b in turno.bombas():
            b.velocidad_bomba = 0.95
        a = al.balance(entera, None, {})
        b = al.balance(entera, [("T1", turno)], {})
        self.assertLess(b.peor, a.peor)

    def test_la_tabla(self):
        r = ladera()
        res = al.proponer(r)
        html = al.tabla_html(res, "S/", 1234.0)
        self.assertIn("Tarado", html)
        self.assertIn("1 → 0", html)
        self.assertIn("1 234 S/", html)
        self.assertNotIn("%", html)



class TestDelProyecto(unittest.TestCase):
    """0.130.0: lo que se dibuja en el mapa y en el perfil."""

    def test_los_datos_de_cada_valvula(self):
        r = ladera()
        self.assertEqual(al.del_proyecto(r), [])
        r.parametros.valvulas_alivio = "M=30.5"
        v, = al.del_proyecto(r)
        self.assertEqual((v.nodo, v.tarado, v.cota), ("M", 30.5, 90.0))
        self.assertEqual((v.x, v.y), (r.nodos["M"].x, r.nodos["M"].y))
        self.assertAlmostEqual(v.p_marcha, r.nodos["M"].presion)
        # la parada es la que habría SIN la válvula, no la ya limitada
        self.assertGreater(v.p_parada, 45.0)
        self.assertEqual(v.tramo, "I1")

    def test_avisa_si_se_abriria_regando(self):
        r = ladera()
        r.parametros.valvulas_alivio = "M=28"            # la marcha llega con 27.2 m
        self.assertTrue(al.se_abre_regando(al.del_proyecto(r)[0]))
        r.parametros.valvulas_alivio = "M=30.5"
        self.assertFalse(al.se_abre_regando(al.del_proyecto(r)[0]))

    def test_va_al_perfil_sobre_su_nudo(self):
        from agroft_hidraulica.core import perfil as pf
        r = ladera()
        tramos, inicio = pf.ruta_hasta_nodo(r, "H")
        p = pf.perfil_de_ruta(r, tramos, inicio)
        m = r.nodos["M"]
        pf.completar(p, r, [], None, None, [("I1", m.x, m.y, "alivio", "alivio 30.5 m")])
        a, = p.accesorios
        self.assertEqual((a.tipo, a.etiqueta), ("alivio", "alivio 30.5 m"))
        en_m = next(q.s for q in p.puntos if q.nodo == "M")
        self.assertAlmostEqual(a.s, en_m, delta=0.5)

    def test_el_simbolo_esta_en_el_paquete(self):
        ruta = os.path.join(os.path.dirname(__file__), "..", "resources", "simbolos",
                            "alivio.svg")
        self.assertTrue(os.path.exists(ruta))
        self.assertIn("param(fill)", open(ruta, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
