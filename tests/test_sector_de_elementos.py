"""Cada elemento de la red con su sector, aunque no lo lleve escrito.

    python3 tests/test_sector_de_elementos.py

Lo dibujado antes de la 0.39.2 no llevaba el campo `subunidad` y el resumen
por sector salía entero «(sin sector)». Ahora lo que no lo lleva se ubica por
su posición, y lo que se dibuja dentro de un sector lo lleva escrito. Sobre
PyQt real con el entorno simulado de `test_ciclo_vida`; la ubicación con
geometrías de verdad está en `tests/qgis_real/comprobar_sectores.py`.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


class _Geom:
    def __init__(self, x, y, linea=False):
        self.x, self.y, self.linea = x, y, linea

    def isEmpty(self):
        return False

    def length(self):
        return 2.0

    def interpolate(self, _d):
        return _Geom(self.x + 1.0, self.y)

    def asPoint(self):
        geom = self

        class P:
            def x(self):
                return geom.x

            def y(self):
                return geom.y

        return P()


class _Campos:
    def __init__(self, nombres):
        self.nombres = nombres

    def indexOf(self, n):
        return self.nombres.index(n) if n in self.nombres else -1


class _F(dict):
    def __init__(self, ident, sub, geom):
        super().__init__(id=ident, subunidad=sub)
        self._g = geom

    def geometry(self):
        return self._g


class _Capa:
    def __init__(self, filas):
        self.filas = filas

    def fields(self):
        return _Campos(["id", "subunidad"])

    def getFeatures(self):
        return iter(self.filas)


class _Localizador:
    """El sector A va de x = 0 a 10; el B, de 10 a 20."""

    def __init__(self, capa, crs=None):
        pass

    vacio = False

    def sector(self, x, y):
        return "A" if 0 <= x < 10 else ("B" if 10 <= x < 20 else "")


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestSectorDeElementos(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()

    def tearDown(self):
        self.plugin.unload()

    def test_lo_que_no_lo_lleva_se_ubica_por_posicion(self):
        from agroft_hidraulica.gis import sectores as sectores_mod

        p = self.plugin
        p.capa_nodos = _Capa([
            _F("E1", None, _Geom(3, 0)),          # sin campo: cae en A
            _F("E2", "NULL", _Geom(15, 0)),       # «NULL» de QGIS: cae en B
            _F("E3", "Escrito", _Geom(15, 0)),    # el campo manda
            _F("E4", "", _Geom(50, 0)),           # fuera de todo sector
        ])
        p.capa_tramos = _Capa([_F("L1", None, _Geom(8.5, 0, linea=True))])  # mitad en 9.5
        p._buscar_capa_sectores = lambda: object()
        p._crs_red = lambda: None
        original = sectores_mod.LocalizadorSectores
        sectores_mod.LocalizadorSectores = _Localizador
        try:
            tramos, nodos = p._sectores_de_capas()
        finally:
            sectores_mod.LocalizadorSectores = original
            p.capa_nodos = p.capa_tramos = None
        self.assertEqual(nodos, {"E1": "A", "E2": "B", "E3": "Escrito"})
        self.assertEqual(tramos, {"L1": "A"})

    def test_sin_capa_de_sectores_queda_lo_escrito(self):
        p = self.plugin
        p.capa_nodos = _Capa([_F("E1", None, _Geom(3, 0)), _F("E3", "X", _Geom(3, 0))])
        p.capa_tramos = _Capa([])
        p._buscar_capa_sectores = lambda: None
        try:
            self.assertEqual(p._sectores_de_capas(), ({}, {"E3": "X"}))
        finally:
            p.capa_nodos = p.capa_tramos = None

    def test_dibujar_dentro_de_un_sector_lo_escribe(self):
        from agroft_hidraulica.core import geometria as geo

        p = self.plugin
        sector = geo.Poligono(exterior=[(0, 0), (10, 0), (10, 10), (0, 10)], nombre="Lote 3")
        p._sector_para = lambda coords: (sector, 0.0)
        cfg = p._con_sector(p.panel.config_portalateral(), [(1, 1), (5, 1)])
        self.assertEqual(cfg.subunidad, "Lote 3")
        self.assertEqual(cfg.config_lateral.subunidad, "Lote 3")
        lateral = p._con_sector(p.panel.config_lateral(), [(1, 1), (1, 5)])
        self.assertEqual(lateral.subunidad, "Lote 3")


if __name__ == "__main__":
    unittest.main(verbosity=2)
