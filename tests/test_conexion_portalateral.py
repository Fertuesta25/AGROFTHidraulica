"""Un portalateral que arranca sobre la red queda conectado a ella.

    python3 tests/test_conexion_portalateral.py

Al trazar el portalateral con el autoensamblado al centro de un segmento, el
primer clic cae a media tubería. En EPANET no hay conexiones a media línea:
la tubería se parte allí y el portalateral cuelga del nodo nuevo. Si el primer
clic cae sobre un nodo, se usa ese. Lejos de la red, el portalateral lleva su
propio hidrante de cabecera, como siempre.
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
from agroft_hidraulica.core.catalogo import (                  # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import ParametrosProyecto, TipoNodo  # noqa: E402
from agroft_hidraulica.gis import enganche as enganche_mod     # noqa: E402
from agroft_hidraulica.gis import topologia as topo            # noqa: E402
from agroft_hidraulica.gui.generadores import (                # noqa: E402
    ConfigLateral,
    ConfigPortalateral,
    generar_portalateral,
)

CUADRADO = geo.Poligono(
    exterior=[(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)], nombre="S1"
)


def _nodo(capa, nid, x, y, tipo=TipoNodo.UNION):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"], f["tipo"], f["cota"] = nid, tipo.value, 100.0
    capa.dataProvider().addFeatures([f])


def _tramo(capa, tid, a, b, pts):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"], f["tipo"], f["nodo_ini"], f["nodo_fin"] = tid, "tuberia", a, b
    f["longitud"] = round(geo.longitud(pts), 3)
    f["di_mm"], f["c_hw"], f["abierto"] = 50.0, 150.0, 1
    capa.dataProvider().addFeatures([f])


def _red():
    """Una matriz por el lindero oeste del sector, de (0, -20) a (0, 120)."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "A", 0.0, -20.0, TipoNodo.RESERVORIO)
    _nodo(nodos, "B", 0.0, 120.0)
    _tramo(tramos, "T1", "A", "B", [(0.0, -20.0), (0.0, 120.0)])
    return nodos, tramos


def _cfg():
    cl = ConfigLateral(
        emisor=catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h"),
        separacion=2.0,
        primero_a_mitad=True,
    )
    return ConfigPortalateral(
        separacion_laterales=10.0, lados="auto", largo_lateral=200.0,
        config_lateral=cl, material="PVC", telescopico=False, sector=CUADRADO,
    )


def _generar(nodos, tramos, trazo, cabecera):
    return generar_portalateral(
        nodos, tramos, trazo, _cfg(), catalogo_por_defecto(), ParametrosProyecto(),
        nodo_cabecera=cabecera,
    )


def _por_id(capa):
    return {f["id"]: f for f in capa.features}


class TestNodoParaConectar(unittest.TestCase):

    def test_a_media_tuberia_la_parte(self):
        nodos, tramos = _red()
        r = topo.nodo_para_conectar(nodos, tramos, (0.0, 50.0), 0.5)
        self.assertTrue(r.ok, r.mensajes)
        nid = r.ids[0]
        t = _por_id(tramos)
        self.assertEqual(t["T1"]["nodo_fin"], nid)
        segunda = [f for f in tramos.features if f["nodo_ini"] == nid]
        self.assertEqual(len(segunda), 1)
        self.assertEqual(segunda[0]["nodo_fin"], "B")
        self.assertEqual(_por_id(nodos)[nid]["tipo"], TipoNodo.HIDRANTE.value)

    def test_sobre_un_nodo_lo_usa(self):
        nodos, tramos = _red()
        r = topo.nodo_para_conectar(nodos, tramos, (0.02, 119.98), 0.5)
        self.assertTrue(r.ok)
        self.assertEqual(r.ids, ["B"])
        self.assertEqual(len(tramos.features), 1)
        # una unión pasa a ser la cabecera
        self.assertEqual(_por_id(nodos)["B"]["tipo"], TipoNodo.HIDRANTE.value)

    def test_un_reservorio_no_cambia_de_tipo(self):
        nodos, tramos = _red()
        r = topo.nodo_para_conectar(nodos, tramos, (0.0, -20.0), 0.5)
        self.assertEqual(r.ids, ["A"])
        self.assertEqual(_por_id(nodos)["A"]["tipo"], TipoNodo.RESERVORIO.value)

    def test_lejos_de_la_red_no_hace_nada(self):
        nodos, tramos = _red()
        r = topo.nodo_para_conectar(nodos, tramos, (30.0, 50.0), 0.5)
        self.assertFalse(r.ok)
        self.assertEqual(r.mensajes, [])
        self.assertEqual(len(tramos.features), 1)
        self.assertEqual(len(nodos.features), 2)


class TestPortalateralConectado(unittest.TestCase):

    def test_cuelga_del_nodo_partido(self):
        nodos, tramos = _red()
        nid = topo.nodo_para_conectar(nodos, tramos, (0.0, 50.0), 0.5).ids[0]
        antes = len(nodos.features)
        res = _generar(nodos, tramos, [(0.0, 50.0), (100.0, 50.0)], nid)
        porta = [f for f in tramos.features if f["tipo"] == "portalateral"]
        self.assertTrue(porta)
        self.assertEqual(sum(1 for f in porta if f["nodo_ini"] == nid), 1)
        # no se creó un hidrante de cabecera aparte
        hidrantes = [f for f in nodos.features if f["tipo"] == TipoNodo.HIDRANTE.value]
        self.assertEqual([f["id"] for f in hidrantes], [nid])
        self.assertNotIn(nid, res.ids_nodos)
        self.assertGreater(len(nodos.features), antes)
        self.assertIn(f"conectado a la red en el nodo {nid}", " ".join(res.mensajes))

    def test_sin_nodo_lleva_su_cabecera(self):
        nodos, tramos = _red()
        res = _generar(nodos, tramos, [(0.0, 50.0), (100.0, 50.0)], None)
        hidrantes = [f for f in nodos.features if f["tipo"] == TipoNodo.HIDRANTE.value]
        self.assertEqual(len(hidrantes), 1)
        self.assertIn(hidrantes[0]["id"], res.ids_nodos)

    def test_arranca_fuera_del_sector_y_sigue_conectado(self):
        """La matriz va por fuera del lindero: el trazo se deja como se dibujó."""
        nodos, tramos = _red()
        nid = topo.nodo_para_conectar(nodos, tramos, (0.0, -10.0), 0.5).ids[0]
        _generar(nodos, tramos, [(0.0, -10.0), (0.0, 0.0), (100.0, 0.0)], nid)
        porta = [f for f in tramos.features if f["tipo"] == "portalateral"]
        self.assertEqual(sum(1 for f in porta if f["nodo_ini"] == nid), 1)


class TestEngancheAlCentro(unittest.TestCase):

    def setUp(self):
        self.nodos, self.tramos = _red()

    def _local(self, centros=True):
        local = enganche_mod.EngancheLocal()
        local.centros = centros
        local.refrescar([self.nodos, self.tramos])
        return local

    def test_engancha_al_centro_del_segmento(self):
        c = self._local().enganchar(0.4, 49.0, 2.0)
        self.assertEqual(c.clase, "centro")
        self.assertEqual(c.punto, (0.0, 50.0))
        self.assertEqual(c.capa, "red_tramos")

    def test_sin_la_opcion_engancha_al_segmento(self):
        c = self._local(centros=False).enganchar(0.4, 49.0, 2.0)
        self.assertEqual(c.clase, "segmento")
        self.assertEqual(c.punto, (0.0, 49.0))

    def test_lejos_del_centro_sigue_siendo_segmento(self):
        c = self._local().enganchar(0.4, 30.0, 2.0)
        self.assertEqual(c.clase, "segmento")

    def test_el_vertice_gana_al_centro(self):
        _tramo(self.tramos, "T2", "X", "Y", [(0.0, 50.0), (1.0, 51.0), (2.0, 50.5)])
        c = self._local().enganchar(0.3, 50.3, 2.0)
        self.assertEqual(c.clase, "vertice")


if __name__ == "__main__":
    unittest.main(verbosity=2)
