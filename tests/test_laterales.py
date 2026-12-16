"""Cambiar el diámetro de los laterales, y la línea Rivulis Hydro PC del catálogo.

    python3 tests/test_laterales.py

Los datos de la ficha y el cálculo, sin Qt; el diálogo y la herramienta, sobre
PyQt real con el entorno simulado de `test_ciclo_vida`.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
    from agroft_hidraulica.tests import test_subunidades_costos as tsc  # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402
    import test_subunidades_costos as tsc                     # noqa: E402

from agroft_hidraulica.core import laterales as lat           # noqa: E402
from agroft_hidraulica.core.catalogo import (                 # noqa: E402
    MATERIAL_HYDRO_PC,
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto     # noqa: E402

CAT = catalogo_por_defecto()
EMIS = catalogo_emisores_por_defecto()


def hydro(nominal, mil):
    return next(t for t in CAT.filtrar(MATERIAL_HYDRO_PC)
                if t.nominal == nominal and t.clase == f"{mil} mil")


class TestFichaRivulis(unittest.TestCase):
    """Lo que dice la ficha Hydro PC / PCND (Latinoamérica, 31-08-2022)."""

    def test_tuberias(self):
        tubos = CAT.filtrar(MATERIAL_HYDRO_PC)
        self.assertEqual(len(tubos), 11)
        self.assertEqual(sorted({t.nominal for t in tubos}), ["12 mm", "16 mm", "17 mm", "20 mm"])
        self.assertEqual(hydro("16 mm", 40).di_mm, 13.8)
        self.assertEqual(hydro("16 mm", 45).de_mm, 16.1)
        self.assertEqual(hydro("20 mm", 47).di_mm, 17.6)
        self.assertEqual(hydro("12 mm", 35).pn_bar, 3.0)        # 35 mil: hasta 3.0 bar
        self.assertEqual(hydro("12 mm", 40).pn_bar, 3.5)
        self.assertAlmostEqual(hydro("17 mm", 47).espesor_mm, 1.19)

    def test_goteros(self):
        pc = EMIS.buscar("Rivulis Hydro PC 1.6 L/h")
        self.assertTrue(pc.autocompensante)
        self.assertAlmostEqual(pc.p_min_mca, 0.75 * 10.1972, places=1)
        self.assertAlmostEqual(pc.p_max_mca, 3.5 * 10.1972, places=1)
        self.assertAlmostEqual(EMIS.buscar("Rivulis Hydro PCND 1.35 L/h").p_min_mca,
                               0.6 * 10.1972, places=1)
        self.assertEqual(len([e for e in EMIS.emisores
                              if e.nombre.startswith("Rivulis Hydro")]), 13)

    def test_largo_maximo_contra_la_ficha(self):
        """Terreno plano, pared de 40 mil: el largo del plugin cae a un 13 % del de
        la ficha con el reparto de 55 % del lateral y goteros integrados.

        Desde la 0.82.35 el F de Christiansen con Darcy-Weisbach se suma tramo a
        tramo, igual que en la red (antes, fórmula cerrada con m = 2): los largos
        bajan un 3 % y los más largos de la tabla quedan hasta un 12.6 % por
        debajo de la ficha, del lado seguro."""
        p = ParametrosProyecto()
        p.metodo_perdida = "DW"
        hoja = {
            ("16 mm", 1.6): {0.2: 104, 0.3: 148, 0.5: 226, 1.0: 385},
            ("20 mm", 2.2): {0.2: 138, 0.3: 195, 0.5: 293, 1.0: 492},
            ("17 mm", 3.6): {0.2: 77, 0.3: 108, 0.5: 165, 1.0: 279},
        }
        for (nominal, q), filas in hoja.items():
            emisor = EMIS.buscar(f"Rivulis Hydro PC {q:g} L/h")
            for sep, largo in filas.items():
                dib = lat.LateralDibujado("E", "SU", ["T"], 10, 10 * sep, 0.0, emisor,
                                          hydro(nominal, 40))
                calculado = lat._largo_maximo(dib, hydro(nominal, 40), p, "in_line")
                with self.subTest(nominal=nominal, q=q, sep=sep):
                    self.assertLess(abs(calculado / largo - 1.0), 0.13, (calculado, largo))


class TestLaterales(unittest.TestCase):

    def setUp(self):
        self.red = tsc.subunidad(n_lat=4, n_em=80)
        self.todos = lat.laterales_de(self.red)

    def test_laterales_de_la_red(self):
        self.assertEqual(len(self.todos), 4)
        l0 = self.todos[0]
        self.assertEqual(l0.n_emisores, 80)
        self.assertAlmostEqual(l0.longitud, 79.5)
        self.assertEqual(l0.emisor.nombre, tsc.NC.nombre)
        self.assertEqual(l0.tuberia, tsc.MANGUERA)
        self.assertEqual(len(l0.por_tramo), 80)

    def test_alcances(self):
        uno, _ = lat.alcance(self.red, "TE1_3", lat.LATERAL, self.todos)
        self.assertEqual([x.entrada for x in uno], ["P1"])
        sub, _ = lat.alcance(self.red, "TE1_3", lat.SUBUNIDAD, self.todos)
        self.assertEqual(len(sub), 4)
        iguales, _ = lat.alcance(self.red, "TE1_3", lat.IGUALES, self.todos)
        self.assertEqual(len(iguales), 4)
        nada, error = lat.alcance(self.red, "TPP0", lat.LATERAL, self.todos)
        self.assertEqual(nada, [])
        self.assertIn("no es de un lateral", error)

    def test_comparar_y_cambios(self):
        sub, _ = lat.alcance(self.red, "TE1_3", lat.SUBUNIDAD, self.todos)
        evs = lat.comparar(sub, CAT.filtrar(MATERIAL_HYDRO_PC), self.red.parametros, "in_line")
        chico = evs[0]                       # 12 mm
        grande = evs[-1]                     # 20 mm
        self.assertGreater(chico.peor.hf, grande.peor.hf)
        self.assertGreater(grande.largo_maximo, chico.largo_maximo)
        self.assertTrue(grande.todos_cumplen)
        cambios = lat.cambios(sub, grande.tuberia)
        self.assertEqual(len(cambios), 4 * 80)
        # un lateral que ya la tiene en todos sus tramos no se toca
        sub[0].por_tramo = {t: grande.tuberia for t in sub[0].tramos}
        self.assertEqual(len(lat.cambios(sub, grande.tuberia)), 3 * 80)


class TestRapidez(unittest.TestCase):
    """Lo que se pide a cada movimiento del ratón tiene que ser barato."""

    def test_terciaria_solo_camino_y_un_recorrido(self):
        import time

        from agroft_hidraulica.core import terciaria as ter

        red = tsc.subunidad(n_lat=100, n_em=150)
        padre = red.arbol()

        def mejor_de_tres(**kw):
            # el mejor de tres: con la batería entera corriendo, una pausa del
            # recolector de basura en la primera medida la hacía fallar sin que
            # el código fuera más lento (0.48 s el camino frente a 0.04 el todo)
            tiempos, salida = [], None
            for _ in range(3):
                t0 = time.perf_counter()
                salida, _ = ter.extraer(red, "TPP50", padre=padre, **kw)
                tiempos.append(time.perf_counter() - t0)
            return min(tiempos), salida

        rapido, camino = mejor_de_tres(solo_camino=True)
        self.assertEqual(len(camino.tramos), 100)
        self.assertEqual(camino.segmentos, [])
        completo, entera = mejor_de_tres()
        self.assertAlmostEqual(entera.caudal_m3s, 100 * 150 * tsc.NC.q_nom_m3s)
        self.assertAlmostEqual(entera.segmentos[-1].caudal_m3s, 150 * tsc.NC.q_nom_m3s)
        # antes, 0.37 s: se recorría lo de abajo una vez por tramo. Holgado,
        # porque con toda la batería corriendo la máquina va cargada
        self.assertLess(completo, 1.0)
        self.assertLess(rapido * 3, completo)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestInterfaz(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.Proyecto.instance().entradas.clear()
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()

    def tearDown(self):
        self.plugin.unload()

    def _dialogo(self):
        from agroft_hidraulica.gui.dialogo_laterales import DialogoLaterales

        red = tsc.subunidad(n_lat=4, n_em=80)
        return DialogoLaterales(None, red, "TE2_10", CAT, red.parametros)

    def test_abre_con_la_tubería_actual_y_sus_alcances(self):
        d = self._dialogo()
        self.assertEqual(d.cmb_alcance.count(), 3)
        self.assertEqual(d.cmb_material.currentText(), tsc.MANGUERA.material)
        self.assertEqual(d.tabla.rowCount(), len(d.candidatas()))
        self.assertTrue(any("(actual)" in d.tabla.item(i, 0).text()
                            for i in range(d.tabla.rowCount())))
        self.assertIsNotNone(d.elegida())

    def test_cambiar_a_hydro_pc_en_la_subunidad(self):
        d = self._dialogo()
        d.cmb_alcance.setCurrentIndex(d.cmb_alcance.findData(lat.SUBUNIDAD))
        d.cmb_material.setCurrentText(MATERIAL_HYDRO_PC)
        d.cmb_conexion.setCurrentIndex(d.cmb_conexion.findData("in_line"))
        self.assertEqual(len(d.laterales), 4)
        self.assertTrue(d.elegir(hydro("16 mm", 40)))
        self.assertEqual(len(d.cambios()), 4 * 80)
        self.assertTrue(d.btn_ok.isEnabled())
        self.assertIn("cumplen", d.lbl_elegida.text())

    def test_red_e_indice_guardados(self):
        from agroft_hidraulica.gis import topologia as topo

        p = self.plugin
        red = tsc.subunidad(n_lat=3, n_em=10)
        leidas = []
        p._construir_red_laxa = lambda: leidas.append(1) or red
        p._red_señalada = None
        self.assertIs(p._red_para_señalar(), red)
        self.assertIs(p._red_para_señalar(), red)
        self.assertEqual(len(leidas), 1)              # la segunda vez, la guardada
        nueva = hydro("20 mm", 45)
        p._poner_tuberias_en_cache(red, {"TE1_0": nueva})
        self.assertIs(p._red_señalada, red)            # no se tira
        self.assertIs(red.tramos["TE1_0"].tuberia, nueva)
        # el índice espacial se hace una vez por herramienta
        hechos = []
        original = topo.indice_de
        topo.indice_de = lambda capa: hechos.append(capa) or object()
        topo_tb = topo.tramo_bajo
        topo.tramo_bajo = lambda *a, **k: None
        try:
            p.capa_tramos = type("C", (), {})()
            p._indice_señalado = None
            p._tramo_bajo_cursor(0, 0)
            p._tramo_bajo_cursor(1, 1)
            self.assertEqual(len(hechos), 1)
        finally:
            topo.indice_de, topo.tramo_bajo = original, topo_tb
            p.capa_tramos = None
            p._red_señalada = p._indice_señalado = None

    def test_herramienta_y_aplicar(self):
        from agroft_hidraulica.acciones import edicion as ed_acc
        from agroft_hidraulica.gui.herramientas import HerramientaSenalar

        p = self.plugin
        self.assertEqual(p.DESPACHO["diametro_laterales"], "activar_diametro_laterales")
        p._asegurar_capas = lambda: True
        p.capa_nodos = p.capa_tramos = type("C", (), {})()
        p.despachar("diametro_laterales")
        self.assertIsInstance(p.herramienta, HerramientaSenalar)

        red = tsc.subunidad(n_lat=3, n_em=10)
        nueva = hydro("20 mm", 45)
        escritos = []

        class Falso:
            def __init__(self, _padre, red, tid, *_a, **_k):
                self.laterales, _ = lat.alcance(red, tid, lat.LATERAL)

            def exec(self):
                return True

            def cambios(self):
                return lat.cambios(self.laterales, nueva)

            def evaluacion(self):
                return lat.evaluar(self.laterales, nueva, ParametrosProyecto())

        p._construir_red_laxa = lambda: red
        p._tramo_en = lambda x, y: (None, "TE1_4")
        original_d, original_w = ed_acc.DialogoLaterales, ed_acc.res_mod.escribir_tuberias
        ed_acc.DialogoLaterales = Falso
        ed_acc.res_mod.escribir_tuberias = lambda capa, c: escritos.append(c) or len(c)
        try:
            p._al_señalar_laterales(0.0, 0.0)
        finally:
            ed_acc.DialogoLaterales = original_d
            ed_acc.res_mod.escribir_tuberias = original_w
            p.capa_nodos = p.capa_tramos = None
        self.assertEqual(sorted(escritos[0]), sorted(f"TE1_{j}" for j in range(10)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
