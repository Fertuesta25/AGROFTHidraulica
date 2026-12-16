"""Biblioteca de estaciones de CLIMWAT y comparación de fuentes de clima.

    python3 tests/test_estaciones.py
"""

from __future__ import annotations

import copy
import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import clima_importar as ci       # noqa: E402
from agroft_hidraulica.core import estaciones as est          # noqa: E402
from agroft_hidraulica.tests.test_clima_importar import (     # noqa: E402
    CE_TERRACLIMATE, CLI_LA_MOLINA, PEN_LA_MOLINA, _escribir,
)
from agroft_hidraulica.tests.test_nasa_power import RESPUESTA_LA_MOLINA  # noqa: E402

#: una segunda estación inventada, en Huancayo y a 3313 m
PEN_SIERRA = PEN_LA_MOLINA.replace('"LA-MOLINA",251,-12.08,"N.L.",-76.95',
                                   '"SIERRA",3313,-12.04,"N.L.",-75.32')
#: el centro del predio de prueba (Pachacamac)
SITIO = (-12.24, -76.8404, 93.0)


def _biblioteca(carpeta):
    _escribir(carpeta, "LA-MOLINA.pen", PEN_LA_MOLINA)
    _escribir(carpeta, "LA-MOLINA.cli", CLI_LA_MOLINA)
    os.makedirs(os.path.join(carpeta, "sierra"))
    _escribir(carpeta, os.path.join("sierra", "SIERRA.pem"), PEN_SIERRA)
    _escribir(carpeta, "ClimateEngine.csv", CE_TERRACLIMATE)      # no es una estación
    _escribir(carpeta, "LA-MOLINA-copia.cli", CLI_LA_MOLINA)      # solo lluvia: tampoco


class TestBiblioteca(unittest.TestCase):

    def test_buscar_y_ordenar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            _biblioteca(carpeta)
            estaciones = est.ordenar(est.buscar(carpeta), *SITIO)
        self.assertEqual([e.nombre for e in estaciones], ["LA-MOLINA", "SIERRA"])
        molina, sierra = estaciones
        self.assertAlmostEqual(molina.distancia_km, 21.4, delta=0.5)
        self.assertAlmostEqual(molina.desnivel_m, 251 - 93)
        self.assertTrue(molina.tiene_lluvia)
        self.assertFalse(sierra.tiene_lluvia)
        self.assertGreater(sierra.distancia_km, 150)

    def test_carpeta_que_no_existe(self):
        self.assertEqual(est.buscar("/no/existe"), [])
        self.assertEqual(est.buscar(""), [])

    def test_distancia(self):
        # un grado de latitud son unos 111 km
        self.assertAlmostEqual(est.distancia_km(0, 0, 1, 0), 111.2, delta=0.2)
        self.assertAlmostEqual(est.distancia_km(-12, -77, -12, -77), 0.0)


class TestLasDelPlugin(unittest.TestCase):

    def test_las_57_de_peru_se_leen_enteras(self):
        estaciones = est.buscar(est.CARPETA_DEL_PLUGIN)
        self.assertEqual(len(estaciones), 57)
        for e in estaciones:
            t = ci.leer_cropwat_archivo(e.ruta)
            self.assertEqual(t.meses, 12, e.nombre)
            self.assertIn(ci.LLUVIA, t.columnas, e.nombre)
            self.assertTrue(-19 < e.latitud < 0 and -82 < e.longitud < -68, e.nombre)
            self.assertTrue(e.tiene_lluvia, e.nombre)

    def test_cajamarca_con_separador_de_miles_y_viento_imposible(self):
        e = [x for x in est.buscar(est.CARPETA_DEL_PLUGIN) if x.nombre == "CAJAMARCA"][0]
        t = ci.leer_cropwat_archivo(e.ruta)
        self.assertAlmostEqual(t.valor(0, ci.VIENTO), 1296.0)      # «1.296.0»
        self.assertTrue(e.dudas)
        self.assertTrue(any("31 m/s" in a for a in t.avisos), t.avisos)
        sanas = [x for x in est.buscar(est.CARPETA_DEL_PLUGIN) if x.dudas]
        self.assertEqual([x.nombre for x in sanas], ["CAJAMARCA"])

    def test_la_suya_manda_sobre_la_del_plugin(self):
        with tempfile.TemporaryDirectory() as carpeta:
            _biblioteca(carpeta)
            todas = est.biblioteca(carpeta)
        nombres = [e.nombre for e in todas]
        self.assertEqual(nombres.count("LA-MOLINA"), 1)
        self.assertEqual([e for e in todas if e.nombre == "LA-MOLINA"][0].origen, "suya")
        self.assertIn("TARAPOTO", nombres)
        self.assertEqual(len(est.biblioteca("")), 57)
        self.assertEqual(len(est.biblioteca("", con_las_del_plugin=False)), 0)

    def test_la_mas_cercana_al_predio_de_prueba(self):
        cercanas = est.ordenar(est.biblioteca(""), *SITIO)
        self.assertEqual(cercanas[0].nombre, "LA-MOLINA")


class TestComparar(unittest.TestCase):

    def test_climwat_con_el_metodo_de_cropwat_cuadra_con_su_eto(self):
        """En las 56 estaciones sanas de Perú (672 meses), a 0.06 mm/d de media."""
        errores, fao = [], []
        for e in est.buscar(est.CARPETA_DEL_PLUGIN):
            if e.dudas:
                continue
            tabla = ci.leer_cropwat_archivo(e.ruta)
            f = est.fuente("x", tabla, "penman_cropwat", e.latitud, e.altitud)
            g = est.fuente("x", tabla, "penman", e.latitud, e.altitud)
            self.assertEqual(f.como, "Penman-Monteith como CROPWAT")
            for i in range(12):
                errores.append(abs(f.eto[i] - tabla.valor(i, ci.ETO)))
                fao.append(g.eto[i] - tabla.valor(i, ci.ETO))
        errores.sort()
        self.assertEqual(len(errores), 672)
        self.assertLess(sum(errores) / len(errores), 0.06)
        self.assertLess(errores[int(0.95 * len(errores))], 0.2)
        # FAO-56 da sistemáticamente más que CLIMWAT
        self.assertGreater(sum(fao) / len(fao), 0.1)

    def test_sin_temperaturas_usa_la_eto_del_archivo(self):
        tabla = ci.leer_climate_engine(CE_TERRACLIMATE)
        f = est.fuente("CE", tabla, "penman", -7.7, 2700)
        self.assertEqual(f.como, "la del archivo")
        self.assertEqual(f.eto[0], tabla.valor(0, ci.ETO))
        self.assertIsNotNone(f.lluvia_anual())

    def test_sin_radiacion_baja_a_hargreaves(self):
        tabla = copy.deepcopy(ci.leer_cropwat(PEN_LA_MOLINA))
        for clave in [k for k in tabla.valores if k[1] in (ci.SOL, ci.RAD)]:
            del tabla.valores[clave]
        tabla.columnas = [c for c in tabla.columnas if c not in (ci.SOL, ci.RAD)]
        self.assertEqual(est.fuente("x", tabla, "penman", -12.08, 251).como, "Hargreaves")

    def test_resumen(self):
        from agroft_hidraulica.core import nasa_power as nasa

        climwat = est.fuente("CLIMWAT", ci.leer_cropwat(PEN_LA_MOLINA), "penman", -12.24, 93)
        power = est.fuente("NASA", nasa.leer_respuesta(RESPUESTA_LA_MOLINA), "penman",
                           -12.24, 93)
        texto = " ".join(est.resumen([climwat, power]))
        self.assertIn("ETo media va de", texto)
        self.assertIn("(CLIMWAT)", texto)
        self.assertIn("más se separan", texto)
        self.assertEqual(est.resumen([climwat]), [])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestVentanas(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        _biblioteca(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ventana_de_estaciones(self):
        from agroft_hidraulica.gui.dialogo_estaciones import DialogoEstaciones

        vistas = []
        v = DialogoEstaciones(None, *SITIO, carpeta=self.tmp.name, ver_en_mapa=vistas.append)
        try:
            # las 2 de la carpeta y 56 del plugin (su LA-MOLINA queda tapada)
            self.assertEqual(v.tabla.rowCount(), 58)
            self.assertEqual(v.tabla.item(0, 0).text(), "LA-MOLINA")
            self.assertEqual(v.tabla.item(0, 6).text(), "su carpeta")
            self.assertEqual(v.tabla.item(0, 3).text(), "+158")
            self.assertEqual(v.estacion().nombre, "LA-MOLINA")
            textos = [v.tabla.item(f, 0).text() for f in range(v.tabla.rowCount())]
            self.assertIn("SIERRA  (sin .cli)", textos)
            self.assertIn("CAJAMARCA  (datos dudosos)", textos)
            self.assertIn("56 estaciones de Perú", v.lbl_carpeta.text())
            v.ver_en_mapa(v.estaciones)
            self.assertEqual(len(vistas[0]), 58)
        finally:
            v.deleteLater()

    def _agronomia(self):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        d = DialogoAgronomia(None, latitud=SITIO[0], altitud=SITIO[2])
        d.longitud_sugerida = SITIO[1]
        d.bajar_json = lambda url, tiempo_s=60: copy.deepcopy(RESPUESTA_LA_MOLINA)
        return d

    def test_elegir_estacion_lleva_el_clima_y_dice_la_distancia(self):
        d = self._agronomia()
        try:
            estacion = est.ordenar(est.buscar(self.tmp.name), *SITIO)[0]
            d._abrir_estaciones = lambda: estacion
            d.elegir_estacion()
            self.assertAlmostEqual(d._celda(0, "T máx (°C)"), 28.4)
            self.assertIn("Estación a 21", d.ultimo_aviso_importacion)
            self.assertIn("+158 m de desnivel", d.ultimo_aviso_importacion)
        finally:
            d.deleteLater()

    def test_comparar_y_usar_una_fuente(self):
        from agroft_hidraulica.gui import dialogo_estaciones as de

        d = self._agronomia()
        estacion = est.ordenar(est.buscar(self.tmp.name), *SITIO)[0]
        d._abrir_estaciones = lambda: estacion
        vistas = {}

        def ejecutar(ventana):
            con_estacion, con_nasa, _archivo = d.acciones_comparar
            con_estacion()
            con_nasa()
            vistas["fuentes"] = [f.nombre for f in ventana.fuentes]
            vistas["resumen"] = ventana.lbl_resumen.text()
            # se elige la columna de CLIMWAT
            k = [f.nombre for f in ventana.fuentes].index("CLIMWAT LA-MOLINA")
            ventana.tabla.setCurrentCell(0, 2 * k)
            return 1

        original = de.DialogoComparar.exec
        de.DialogoComparar.exec = ejecutar
        try:
            d.descargar_nasa(SITIO[0], SITIO[1])        # la tabla actual: NASA
            d.comparar_fuentes()
        finally:
            de.DialogoComparar.exec = original
        try:
            self.assertEqual(vistas["fuentes"][0], "Tabla actual")
            self.assertIn("CLIMWAT LA-MOLINA", vistas["fuentes"])
            self.assertTrue(any(n.startswith("NASA POWER") for n in vistas["fuentes"]))
            self.assertIn("ETo media va de", vistas["resumen"])
            # la elegida pasó a la tabla
            self.assertAlmostEqual(d._celda(0, "T máx (°C)"), 28.4)
        finally:
            d.deleteLater()

    def test_la_tabla_actual_se_lee_como_importada(self):
        d = self._agronomia()
        try:
            d.descargar_nasa(SITIO[0], SITIO[1])
            t = d.tabla_actual()
            self.assertAlmostEqual(t.valor(0, ci.T_MAX), 25.07)
            self.assertAlmostEqual(t.valor(0, ci.RAD), 21.23)
            self.assertEqual(t.unidad_viento, ci.VIENTO_MS)
        finally:
            d.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
