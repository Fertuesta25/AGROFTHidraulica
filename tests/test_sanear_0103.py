"""0.103: «Sanear topología» respeta lo que ya está bien y vuelve a poner los nodos
borrados con el nombre al que apuntan sus tramos."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dobles_qgis import (                                      # noqa: E402
    CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY, instalar, instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core.red import TipoNodo                # noqa: E402
from agroft_hidraulica.gis import constructor                  # noqa: E402


def _nodo(capa, nid, x, y, tipo=TipoNodo.UNION, cota=100.0):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"], f["tipo"], f["cota"] = nid, tipo.value, cota
    capa.dataProvider().addFeatures([f])


def _tubo(capa, tid, a, b, pts, tipo="portalateral"):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"], f["tipo"], f["nodo_ini"], f["nodo_fin"] = tid, tipo, a, b
    f["longitud"] = round(geo.longitud(pts), 3)
    capa.dataProvider().addFeatures([f])


def por_id(capa):
    return {f["id"]: f for f in capa.features}


def capas():
    """P04 con dos válvulas (V4, V5) cuyas salidas están en el mismo punto, y de
    cada una su portalateral; además el lateral vecino que acaba sobre la unión."""
    n, t = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(n, "P04", 0.0, 0.0, TipoNodo.HIDRANTE)
    _nodo(n, "P04-S4", 0.5, 0.0, cota=101.5)
    _nodo(n, "P04-S5", 0.5, 0.0, cota=101.5)
    _nodo(n, "P181", 1.5, 0.0)
    _nodo(n, "P241", 1.5, 0.0)
    _tubo(t, "V4", "P04", "P04-S4", [(0.0, 0.0), (0.5, 0.0)], "valvula")
    _tubo(t, "V5", "P04", "P04-S5", [(0.0, 0.0), (0.5, 0.0)], "valvula")
    _tubo(t, "M181", "P04-S4", "P181", [(0.5, 0.0), (1.5, 0.0)])
    _tubo(t, "M241", "P04-S5", "P241", [(0.5, 0.0), (1.5, 0.0)])
    return n, t


class Sanear(unittest.TestCase):

    def test_respeta_los_nodos_en_el_mismo_punto(self):
        n, t = capas()
        constructor.reconstruir_topologia(n, t)
        f = por_id(t)
        self.assertEqual((f["V4"]["nodo_fin"], f["M181"]["nodo_ini"]), ("P04-S4", "P04-S4"))
        self.assertEqual((f["V5"]["nodo_fin"], f["M241"]["nodo_ini"]), ("P04-S5", "P04-S5"))
        self.assertEqual((f["M181"]["nodo_fin"], f["M241"]["nodo_fin"]), ("P181", "P241"))

    def test_vuelve_a_poner_el_nodo_borrado(self):
        n, t = capas()
        borrar = [x.id() for x in n.features if x["id"] == "P04-S4"]
        n.dataProvider().deleteFeatures(borrar)
        stats = constructor.reconstruir_topologia(n, t)
        self.assertEqual(stats["nodos_recreados"], 1)
        nodos = por_id(n)
        self.assertIn("P04-S4", nodos)
        self.assertEqual(nodos["P04-S4"]["cota"], 101.5)        # la del vecino en el punto
        f = por_id(t)
        self.assertEqual((f["V4"]["nodo_fin"], f["M181"]["nodo_ini"]), ("P04-S4", "P04-S4"))
        self.assertEqual(f["V5"]["nodo_fin"], "P04-S5")
        # y una segunda vez no crea nada más
        self.assertEqual(constructor.reconstruir_topologia(n, t)["nodos_recreados"], 0)

    def test_sin_referencia_engancha_como_antes(self):
        n, t = capas()
        for f in t.features:
            if f["id"] == "M181":
                f["nodo_ini"] = None
        constructor.reconstruir_topologia(n, t)
        self.assertIn(por_id(t)["M181"]["nodo_ini"], ("P04-S4", "P04-S5"))


if __name__ == "__main__":
    unittest.main()
