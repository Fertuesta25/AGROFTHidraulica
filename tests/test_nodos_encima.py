"""Nodos dibujados encima de una tubería sin partirla: detectar y partir.

    python3 tests/test_nodos_encima.py

Es lo que pasaba en un proyecto real (uva, 48 ha): la matriz C3 se dibujó de
un tirón y después se colgaron de ella tres hidrantes en N4, N5 y N6, que
quedaron encima de la línea sin partirla. En el mapa se veía conectado; en
EPANET, seis subunidades sin agua.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                      # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
    Feature,
    Geometria,
    PuntoXY,
    instalar,
    instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core import revision as revision_mod    # noqa: E402
from agroft_hidraulica.core.red import TipoNodo                # noqa: E402
from agroft_hidraulica.gis import topologia as topo            # noqa: E402


def _nodo(capa, nid, x, y, tipo=TipoNodo.UNION):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"], f["tipo"], f["cota"] = nid, tipo.value, 100.0
    capa.dataProvider().addFeatures([f])


def _tramo(capa, tid, a, b, pts, tipo="matriz"):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"], f["tipo"], f["nodo_ini"], f["nodo_fin"] = tid, tipo, a, b
    f["longitud"] = round(geo.longitud(pts), 3)
    f["di_mm"], f["c_hw"], f["abierto"] = 80.0, 150.0, 1
    capa.dataProvider().addFeatures([f])


def _por_id(capa):
    return {f["id"]: f for f in capa.features}


def red_uva():
    """Como la del proyecto: C3 de N2 a N3 (356 m) con N6, N5, N4 encima,
    y de cada uno un tramito de 0.5 m a su hidrante."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "N2", 0.0, 0.0)
    _nodo(nodos, "N3", 0.0, 355.8)
    _tramo(tramos, "C3", "N2", "N3", [(0.0, 0.0), (0.0, 355.8)])
    for nid, hid, y, c in (("N6", "P01", 49.8, "C7"), ("N5", "P03", 149.8, "C6"),
                           ("N4", "P06", 255.8, "C5")):
        _nodo(nodos, nid, 0.0, y)
        _nodo(nodos, hid, 0.5, y, TipoNodo.HIDRANTE)
        _tramo(tramos, c, nid, hid, [(0.0, y), (0.5, y)])
    return nodos, tramos


class TestDetectar(unittest.TestCase):

    def test_encuentra_los_tres_en_orden(self):
        nodos, tramos = red_uva()
        encima = topo.nodos_sobre_tramos(nodos, tramos, 0.05)
        self.assertEqual([(e.nodo, e.tramo) for e in encima],
                         [("N6", "C3"), ("N5", "C3"), ("N4", "C3")])
        self.assertAlmostEqual(encima[0].abscisa, 49.8, places=6)

    def test_los_extremos_no_cuentan(self):
        nodos, tramos = red_uva()
        encima = topo.nodos_sobre_tramos(nodos, tramos, 0.05)
        self.assertNotIn("N2", [e.nodo for e in encima])
        self.assertNotIn("N3", [e.nodo for e in encima])
        # los tramitos de 0.5 m tienen sus nodos en los extremos: nada
        self.assertEqual({e.tramo for e in encima}, {"C3"})

    def test_un_nodo_a_un_lado_no_cuenta(self):
        nodos, tramos = red_uva()
        _nodo(nodos, "X", 0.3, 100.0)          # a 30 cm de la línea
        self.assertNotIn("X", [e.nodo for e in topo.nodos_sobre_tramos(nodos, tramos, 0.05)])

    def test_bombas_y_valvulas_no_se_revisan(self):
        nodos, tramos = Capa(CAMPOS_NODOS, "n"), Capa(CAMPOS_TRAMOS, "t")
        _nodo(nodos, "A", 0.0, 0.0)
        _nodo(nodos, "B", 0.0, 10.0)
        _nodo(nodos, "M", 0.0, 5.0)
        _tramo(tramos, "B1", "A", "B", [(0.0, 0.0), (0.0, 10.0)], tipo="bomba")
        self.assertEqual(topo.nodos_sobre_tramos(nodos, tramos), [])


def red_zanja():
    """La del «Proyecto_ejemplo» (0.99): la matriz C9 corre por la línea del
    portalateral de L1-S1, con sus uniones P1 y P2 encima; los laterales de la
    subunidad vecina (L1-S2) acaban en esa misma línea, con E61 y E62 encima.
    Además, dos conexiones que sí faltan: la cabecera K de otro portalateral
    que sale de través, y un hidrante H dejado sobre la matriz."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "P01", 0.0, 0.0, TipoNodo.HIDRANTE)
    _nodo(nodos, "P06", 100.0, 0.0, TipoNodo.HIDRANTE)
    _tramo(tramos, "C9", "P01", "P06", [(0.0, 0.0), (100.0, 0.0)])
    previo = "P01"
    for i, x in ((1, 10.0), (2, 20.0)):
        _nodo(nodos, f"P{i}", x, 0.0)
        _tramo(tramos, f"M{i}", previo, f"P{i}", [(x - 10.0, 0.0), (x, 0.0)], "portalateral")
        _nodo(nodos, f"E{i}", x, 60.0, TipoNodo.EMISOR)
        _tramo(tramos, f"L{i}", f"P{i}", f"E{i}", [(x, 0.0), (x, 60.0)], "lateral")
        previo = f"P{i}"
        # el lateral de la vecina, que acaba en la línea del portalateral
        _nodo(nodos, f"Q{60 + i}", x, -60.0)
        _nodo(nodos, f"E{60 + i}", x, 0.0, TipoNodo.EMISOR)
        _tramo(tramos, f"L{60 + i}", f"Q{60 + i}", f"E{60 + i}", [(x, -60.0), (x, 0.0)],
               "lateral")
    _nodo(nodos, "K", 50.0, 0.0)
    _nodo(nodos, "K2", 50.0, -40.0)
    _tramo(tramos, "MK", "K", "K2", [(50.0, 0.0), (50.0, -40.0)], "portalateral")
    _nodo(nodos, "H", 80.0, 0.0, TipoNodo.HIDRANTE)
    return nodos, tramos


class TestMismaZanja(unittest.TestCase):

    def test_solo_las_conexiones_que_faltan(self):
        nodos, tramos = red_zanja()
        paralelos = []
        encima = topo.nodos_sobre_tramos(nodos, tramos, 0.05, paralelos=paralelos)
        self.assertEqual([(e.nodo, e.tramo) for e in encima], [("K", "C9"), ("H", "C9")])
        self.assertEqual(sorted(e.nodo for e in paralelos), ["E61", "E62", "P1", "P2"])

    def test_sin_filtro_salen_todos(self):
        nodos, tramos = red_zanja()
        todos = topo.nodos_sobre_tramos(nodos, tramos, 0.05, solo_conexiones=False)
        self.assertEqual(len(todos), 6)

    def test_sanear_no_une_la_matriz_al_portalateral(self):
        nodos, tramos = red_zanja()
        r = topo.partir_en_nodos_encima(nodos, tramos, 0.05)
        self.assertTrue(r.ok, r.mensajes)
        unidos = {f["nodo_fin"] for f in tramos.features if f["tipo"] == "matriz"}
        self.assertIn("K", unidos)
        self.assertIn("H", unidos)
        self.assertFalse(unidos & {"P1", "P2", "E61", "E62"})


class TestPartir(unittest.TestCase):

    def test_parte_en_los_nodos_que_ya_estaban(self):
        nodos, tramos = red_uva()
        antes = len(nodos.features)
        r = topo.partir_en_nodos_encima(nodos, tramos, 0.05)
        self.assertTrue(r.ok, r.mensajes)
        self.assertEqual(r.ids, ["C3"])
        self.assertEqual(r.tramos_creados, 3)
        # no se crea ningún nodo: se usan N6, N5 y N4
        self.assertEqual(len(nodos.features), antes)
        # la cadena queda N2 - N6 - N5 - N4 - N3, con las longitudes del dibujo
        t = [f for f in tramos.features if f["tipo"] == "matriz" and f["id"].startswith("C")
             and f["id"] not in ("C5", "C6", "C7")]
        cadena = {f["nodo_ini"]: (f["nodo_fin"], f["longitud"]) for f in t}
        self.assertEqual(cadena["N2"], ("N6", 49.8))
        self.assertEqual(cadena["N6"][0], "N5")
        self.assertAlmostEqual(cadena["N6"][1], 100.0, places=3)
        self.assertEqual(cadena["N5"][0], "N4")
        self.assertAlmostEqual(cadena["N5"][1], 106.0, places=3)
        self.assertEqual(cadena["N4"][0], "N3")
        self.assertAlmostEqual(cadena["N4"][1], 100.0, places=3)
        self.assertAlmostEqual(sum(v[1] for v in cadena.values()), 355.8, places=3)
        # ya no queda nada encima
        self.assertEqual(topo.nodos_sobre_tramos(nodos, tramos, 0.05), [])
        self.assertIn("N6, N5, N4", r.mensajes[-1])

    def test_sin_nada_encima_no_toca_nada(self):
        nodos, tramos = red_uva()
        topo.partir_en_nodos_encima(nodos, tramos, 0.05)
        n = len(tramos.features)
        r = topo.partir_en_nodos_encima(nodos, tramos, 0.05)
        self.assertTrue(r.ok)
        self.assertEqual(r.ids, [])
        self.assertEqual(len(tramos.features), n)

    def test_partir_a_mano_sobre_un_nodo_usa_ese_nodo(self):
        nodos, tramos = red_uva()
        antes = len(nodos.features)
        r = topo.partir_tramo(nodos, tramos, "C3", (0.0, 149.8))
        self.assertTrue(r.ok, r.mensajes)
        self.assertEqual(r.ids[0], "N5")
        self.assertEqual(len(nodos.features), antes)
        self.assertEqual(_por_id(tramos)["C3"]["nodo_fin"], "N5")
        self.assertIn("el que ya estaba encima", r.mensajes[-1])

    def test_partir_con_el_nodo_indicado(self):
        nodos, tramos = red_uva()
        # el clic cae a 2 cm del nodo; la herramienta pasa el nodo del enganche
        r = topo.partir_tramo(nodos, tramos, "C3", (0.0, 255.78), nodo_existente="N4")
        self.assertTrue(r.ok, r.mensajes)
        self.assertEqual(r.ids[0], "N4")
        segunda = [f for f in tramos.features if f["nodo_ini"] == "N4" and f["nodo_fin"] == "N3"]
        self.assertEqual(len(segunda), 1)
        # la tubería termina exactamente en el nodo
        self.assertEqual(segunda[0].geometry().asPolyline()[0].y(), 255.8)

    def test_partir_lejos_de_un_nodo_crea_uno(self):
        nodos, tramos = red_uva()
        antes = len(nodos.features)
        r = topo.partir_tramo(nodos, tramos, "C3", (0.0, 200.0))
        self.assertTrue(r.ok, r.mensajes)
        self.assertEqual(len(nodos.features), antes + 1)

    def test_no_se_parte_en_un_extremo_propio(self):
        nodos, tramos = red_uva()
        r = topo.partir_tramo(nodos, tramos, "C3", (0.0, 100.0), nodo_existente="N2")
        self.assertFalse(r.ok)


class TestPredimensionarConLaRedPartida(unittest.TestCase):

    def test_un_solo_aviso_y_la_lista_de_los_que_quedaron(self):
        from agroft_hidraulica.core.catalogo import (
            catalogo_emisores_por_defecto, catalogo_por_defecto)
        from agroft_hidraulica.core.dimensionado import dimensionar_red_por_velocidad
        from agroft_hidraulica.core.red import Nodo, Red, TipoTramo, Tramo

        cat = catalogo_por_defecto()
        tubo = cat.filtrar("PVC", 10.0)[0]
        nc = catalogo_emisores_por_defecto().buscar("Gotero NC 2 L/h")
        r = Red()
        r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=120))
        r.add_nodo(Nodo("E1", TipoNodo.EMISOR, 0, 10, 100, emisor=nc))
        r.add_tramo(Tramo("C1", TipoTramo.MATRIZ, "F", "E1", 10, tuberia=tubo))
        # una segunda red flotando aparte, como las seis subunidades del proyecto
        for i in range(12):
            r.add_nodo(Nodo(f"S{i}", TipoNodo.UNION, 50, i * 10, 100))
            r.add_nodo(Nodo(f"X{i}", TipoNodo.EMISOR, 51, i * 10, 100, emisor=nc))
            r.add_tramo(Tramo(f"M{i}", TipoTramo.MATRIZ, f"S{i}", f"X{i}", 1, tuberia=tubo))
        sin = []
        avisos = dimensionar_red_por_velocidad(r, cat, sin_caudal=sin)
        self.assertEqual(sorted(sin), sorted(f"M{i}" for i in range(12)))
        sueltos = [a for a in avisos if "no les llega agua" in a]
        self.assertEqual(len(sueltos), 1)          # uno, no doce
        self.assertIn("12 tramo(s)", sueltos[0])
        self.assertIn("y 4 más", sueltos[0])
        self.assertIn("Sanear topología", sueltos[0])


class TestRevision(unittest.TestCase):

    def test_el_problema_se_dice_con_nombre(self):
        p = revision_mod.nodos_encima([("N6", "C3"), ("N5", "C3"), ("N4", "C3")])
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0].bloquea)
        self.assertEqual(p[0].nodos, ["N6", "N5", "N4"])
        self.assertEqual(p[0].tramos, ["C3"])
        self.assertIn("N4 sobre C3", p[0].detalle)
        self.assertIn("Sanear topología", p[0].detalle)
        self.assertEqual(revision_mod.nodos_encima([]), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
