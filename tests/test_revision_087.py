"""Revisión de la red (0.87.1): el hidrante compartido no es un nodo pisado, y
la clase de las tuberías se compara también con la presión de trabajo."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import revision as rv  # noqa: E402
from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, TipoTramo, TipoValvula, Tramo  # noqa: E402


def red_hidrante(pisado_de_verdad=False):
    red = Red()
    red.add_nodo(Nodo("V", TipoNodo.UNION, 0, 0))
    red.add_nodo(Nodo("N58", TipoNodo.UNION, 5, 0))
    red.add_nodo(Nodo("N59", TipoNodo.UNION, 5, 0))
    red.add_tramo(Tramo("VA25", TipoTramo.VALVULA, "V", "N58", 5.0, valvula=TipoValvula.PRV))
    if pisado_de_verdad:
        # N59 cuelga de otra parte: el mismo punto digitalizado dos veces
        red.add_nodo(Nodo("Z", TipoNodo.UNION, 9, 9))
        red.add_tramo(Tramo("Z-N59", TipoTramo.MATRIZ, "Z", "N59", 5.0))
    else:
        red.add_tramo(Tramo("VA26", TipoTramo.VALVULA, "V", "N59", 5.0, valvula=TipoValvula.PRV))
    pos = {n.id: (n.x, n.y) for n in red.nodos.values()}
    return red, pos


class HidranteCompartido(unittest.TestCase):
    def test_dos_valvulas_del_mismo_hidrante_no_son_nodos_pisados(self):
        red, pos = red_hidrante()
        self.assertEqual(rv._geometria(red, pos, 0.01), [])

    def test_un_punto_digitalizado_dos_veces_sigue_saliendo(self):
        red, pos = red_hidrante(pisado_de_verdad=True)
        p = rv._geometria(red, pos, 0.01)
        self.assertEqual(len(p), 1)
        self.assertEqual(sorted(p[0].nodos), ["N58", "N59"])


def red_clase(presiones=None):
    from agroft_hidraulica.core.catalogo import Tuberia

    tub = Tuberia("PVC", "C-5", "110 mm", 110.0, 104.6, 5.0, 150.0, 0.0015)
    red = Red()
    red.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, cota=400.0, carga_fija=400.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 100, 0, cota=400.0))
    red.add_tramo(Tramo("R-B", TipoTramo.MATRIZ, "R", "B", 100.0, tuberia=tub))
    for nid, p in (presiones or {}).items():
        red.nodos[nid].presion = p
    return red


class PresionDeTrabajo(unittest.TestCase):
    """Caso real: la uva, con C-5 (51 m) a 62-66 m junto a la bomba. La revisión
    no traía las presiones del cálculo y solo avisaba «con la red parada»."""

    def test_trae_la_mayor_de_los_turnos(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:  # pragma: no cover
            self.skipTest("sin el entorno de pruebas")
        if cv.QT is None:
            self.skipTest("sin Qt")
        cv._preparar_entorno()
        from agroft_hidraulica.acciones.analisis import AccionesAnalisis

        class Plugin(AccionesAnalisis):
            pass

        p = Plugin()
        p._redes_turnos = [(1, red_clase({"B": 58.0})), (2, red_clase({"B": 63.0}))]
        nueva = red_clase()
        self.assertEqual(p._traer_presiones(nueva, red_clase({"B": 40.0})), 1)
        self.assertEqual(nueva.nodos["B"].presion, 63.0)
        titulos = [x.titulo for x in rv.presion_nominal(nueva)]
        self.assertTrue(any("en marcha" in t for t in titulos), titulos)

    def test_sin_turnos_la_del_ultimo_calculo_y_no_si_cambio_la_cota(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:  # pragma: no cover
            self.skipTest("sin el entorno de pruebas")
        if cv.QT is None:
            self.skipTest("sin Qt")
        cv._preparar_entorno()
        from agroft_hidraulica.acciones.analisis import AccionesAnalisis

        p = type("P", (AccionesAnalisis,), {})()
        p._redes_turnos = []
        nueva = red_clase()
        p._traer_presiones(nueva, red_clase({"B": 55.0}))
        self.assertEqual(nueva.nodos["B"].presion, 55.0)
        movida = red_clase()
        movida.nodos["B"].cota = 395.0
        p._traer_presiones(movida, red_clase({"B": 55.0}))
        self.assertIsNone(movida.nodos["B"].presion)


if __name__ == "__main__":
    unittest.main()
