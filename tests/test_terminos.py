"""Fundo, subunidades de riego y turnos: los nombres nuevos de las capas.

    python3 tests/test_terminos.py

Desde la 0.59 el polígono que el plugin llamaba «sector» es la subunidad de
riego y el «predio o lote» es el fundo. Las tablas del GeoPackage no cambian:
un proyecto anterior (con las capas «riego_sectores» y «riego_lotes» en la
leyenda) tiene que abrir igual que uno nuevo («Subunidades de riego» y
«Fundo»), y una capa que el usuario renombró se reconoce por su tabla.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                      # noqa: E402
    CAMPOS_SECTORES,
    Capa,
    Proyecto,
    instalar,
    instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.gis import capas as capas_mod           # noqa: E402

POLIGONO = 2


def _poligonos(nombre, tabla=None):
    capa = Capa(CAMPOS_SECTORES, nombre, tipo_geom=POLIGONO)
    if tabla:
        capa.uri = f"/tmp/red.gpkg|layername={tabla}"
    return capa


class TestNombres(unittest.TestCase):

    def test_nombres_en_la_leyenda(self):
        self.assertEqual(capas_mod.nombre_visible(capas_mod.CAPA_SECTORES),
                         "Subunidades de riego")
        self.assertEqual(capas_mod.nombre_visible(capas_mod.CAPA_LOTES), "Fundo")
        self.assertEqual(capas_mod.nombre_visible(capas_mod.CAPA_SUBUNIDADES),
                         "Área regada por portalateral")
        # las demás conservan el suyo
        self.assertEqual(capas_mod.nombre_visible(capas_mod.CAPA_NODOS), "red_nodos")

    def test_las_tablas_no_cambian(self):
        self.assertEqual(capas_mod.CAPA_SECTORES, "riego_sectores")
        self.assertEqual(capas_mod.CAPA_LOTES, "riego_lotes")
        self.assertEqual(capas_mod.CAPA_SUBUNIDADES, "riego_subunidades")

    def test_tabla_de(self):
        c = _poligonos("Lo que sea", "riego_sectores")
        self.assertEqual(capas_mod.tabla_de(c), "riego_sectores")
        m = Capa("Polygon?crs=EPSG:32718", "memoria")
        m.uri = "Polygon?crs=EPSG:32718"          # así la da QGIS para una capa en memoria
        self.assertEqual(capas_mod.tabla_de(m), "")

    def test_es_capa_por_los_tres_caminos(self):
        S = capas_mod.CAPA_SECTORES
        self.assertTrue(capas_mod.es_capa(_poligonos("riego_sectores"), S))      # anterior
        self.assertTrue(capas_mod.es_capa(_poligonos("Subunidades de riego", S), S))  # nueva
        self.assertTrue(capas_mod.es_capa(_poligonos("Bloques uva", S), S))      # renombrada
        self.assertFalse(capas_mod.es_capa(_poligonos("Fundo", capas_mod.CAPA_LOTES), S))

    def test_capa_en_memoria_con_el_nombre_nuevo(self):
        c = capas_mod.crear_capa_memoria(capas_mod.CAPA_LOTES, "Polygon", 32718)
        self.assertEqual(c.name(), "Fundo")


class TestBuscar(unittest.TestCase):

    def setUp(self):
        self.proyecto = Proyecto.reiniciar()

    def test_proyecto_anterior(self):
        sub = self.proyecto.addMapLayer(_poligonos("riego_sectores"))
        self.proyecto.addMapLayer(_poligonos("riego_lotes"))
        self.assertIs(capas_mod.buscar_capa_sectores(), sub)

    def test_proyecto_nuevo(self):
        self.proyecto.addMapLayer(_poligonos("Fundo", "riego_lotes"))
        self.proyecto.addMapLayer(_poligonos("Área regada por portalateral", "riego_subunidades"))
        sub = self.proyecto.addMapLayer(_poligonos("Subunidades de riego", "riego_sectores"))
        self.assertIs(capas_mod.buscar_capa_sectores(), sub)

    def test_el_fundo_y_el_area_regada_no_pasan_por_subunidades(self):
        self.proyecto.addMapLayer(_poligonos("Fundo", "riego_lotes"))
        self.proyecto.addMapLayer(_poligonos("Área regada por portalateral", "riego_subunidades"))
        self.assertIsNone(capas_mod.buscar_capa_sectores())

    def test_renombrada_por_el_usuario(self):
        sub = self.proyecto.addMapLayer(_poligonos("Bloques de uva", "riego_sectores"))
        self.assertIs(capas_mod.buscar_capa_sectores(), sub)

    def test_una_capa_fundo_propia_no_es_la_del_plugin(self):
        """Caso real (uva, 48 ha): el proyecto tiene su propia capa «Fundo», de
        otro GeoPackage, con el lindero del terreno. Tomarla por la del plugin
        sería escribir en ella."""
        propia = _poligonos("Fundo", "Fundo")              # Data.gpkg|layername=Fundo
        propia.uri = "/datos/Data.gpkg|layername=Fundo"
        self.proyecto.addMapLayer(propia)
        self.assertFalse(capas_mod.es_capa(propia, capas_mod.CAPA_LOTES))
        self.assertIsNone(capas_mod.buscar_capa_por_nombre(capas_mod.CAPA_LOTES))
        # un shapefile llamado igual tampoco
        shp = _poligonos("Subunidades de riego")
        shp.uri = "/datos/bloques.shp"
        self.assertFalse(capas_mod.es_capa(shp, capas_mod.CAPA_SECTORES))
        # la del plugin sí, aunque esté en el mismo proyecto
        del_plugin = self.proyecto.addMapLayer(_poligonos("Fundo", "riego_lotes"))
        self.assertIs(capas_mod.buscar_capa_por_nombre(capas_mod.CAPA_LOTES), del_plugin)

    def test_en_memoria_vale_el_nombre_nuevo_con_los_campos(self):
        m = Capa(CAMPOS_SECTORES, "Subunidades de riego", tipo_geom=POLIGONO)
        m.uri = "Polygon?crs=EPSG:32718"
        self.assertTrue(capas_mod.es_capa(m, capas_mod.CAPA_SECTORES))
        sin_campos = Capa(["id"], "Subunidades de riego", tipo_geom=POLIGONO)
        sin_campos.uri = "Polygon?crs=EPSG:32718"
        self.assertFalse(capas_mod.es_capa(sin_campos, capas_mod.CAPA_SECTORES))

    def test_buscar_por_nombre_prefiere_el_exacto(self):
        renombrada = self.proyecto.addMapLayer(_poligonos("Mis fundos", "riego_lotes"))
        self.assertIs(capas_mod.buscar_capa_por_nombre(capas_mod.CAPA_LOTES), renombrada)
        exacta = self.proyecto.addMapLayer(_poligonos("Fundo", "riego_lotes"))
        self.assertIs(capas_mod.buscar_capa_por_nombre(capas_mod.CAPA_LOTES), exacta)


if __name__ == "__main__":
    unittest.main(verbosity=2)
