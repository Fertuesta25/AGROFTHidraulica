"""Clima de NASA POWER: la consulta, la respuesta, la ventana y el punto en el mapa.

    python3 tests/test_nasa_power.py

La respuesta de ejemplo es la que dio la API real (v2.10.1) para La Molina
(-12.08, -76.95) el 13 de octubre de 2026, pedida desde QGIS 4.2.2.
"""

from __future__ import annotations

import copy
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

from agroft_hidraulica.core import clima_importar as ci       # noqa: E402
from agroft_hidraulica.core import nasa_power as nasa         # noqa: E402

_M = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def _serie(valores, anual):
    d = dict(zip(_M, valores))
    d["ANN"] = anual
    return d


RESPUESTA_LA_MOLINA = {
    "type": "Feature",
    "geometry": {"type": "Point", "coordinates": [-76.95, -12.08, 1194.76]},
    "properties": {"parameter": {
        "ALLSKY_SFC_SW_DWN": _serie([21.23, 20.39, 20.21, 20.53, 18.85, 16.21, 16.57, 18.36,
                                     20.6, 23.02, 23.68, 21.73], 20.11),
        "PRECTOTCORR": _serie([0.09, 0.17, 0.14, 0.03, 0.03, 0.02, 0.03, 0.04, 0.02, 0.04,
                               0.06, 0.1], 0.06),
        "RH2M": _serie([75.16, 75.84, 74.24, 70.77, 66.9, 65.76, 63.74, 61.17, 61.3, 63.37,
                        66.85, 72.0], 68.05),
        # el promedio de las máximas y mínimas diarias (no T2M_MAX / T2M_MIN, que
        # son los extremos del mes)
        "T2M_MAX_AVG": _serie([25.07, 25.47, 25.58, 25.22, 24.47, 23.4, 23.11, 23.32, 23.34,
                               23.32, 23.68, 24.18], 25.95),
        "T2M_MIN_AVG": _serie([15.46, 16.35, 16.24, 14.7, 13.08, 11.95, 11.48, 11.72, 12.25,
                               12.56, 13.11, 14.27], 11.22),
        "WS2M": _serie([2.53, 2.32, 2.23, 2.28, 2.36, 2.48, 2.6, 2.67, 2.76, 2.7, 2.67,
                        2.57], 2.52),
    }},
    "header": {
        "title": "NASA/POWER Source Native Resolution Climatology Climatologies",
        "fill_value": -999.0,
        "range": "25-year Meteorological and Solar Monthly & Annual Climatologies "
                 "(January 2001 - December 2025)",
    },
    "messages": ["The requested parameters are retrieved from a pre-computed "
                 "climatological period (January 2001 - December 2025)"],
}


class TestConsulta(unittest.TestCase):

    def test_url(self):
        url = nasa.url_climatologia(-12.08, -76.95)
        self.assertTrue(url.startswith(nasa.URL_BASE + "?"))
        for trozo in ("parameters=T2M_MAX_AVG,T2M_MIN_AVG,RH2M,WS2M,ALLSKY_SFC_SW_DWN,"
                      "PRECTOTCORR",
                      "community=AG", "latitude=-12.0800", "longitude=-76.9500",
                      "format=JSON"):
            self.assertIn(trozo, url)

    def test_url_de_un_periodo(self):
        url = nasa.url(-12.08, -76.95, 2024, 2015)
        self.assertTrue(url.startswith(nasa.URL_MENSUAL + "?"))
        self.assertIn("start=2015", url)
        self.assertIn("end=2024", url)
        self.assertTrue(nasa.url(-12.08, -76.95).startswith(nasa.URL_BASE))
        with self.assertRaises(ValueError):
            nasa.url_mensual(-12.08, -76.95, 1970, 1990)

    def test_no_pide_los_extremos_del_mes(self):
        """T2M_MAX es la máxima absoluta del mes: inflaba la amplitud y la ETo."""
        url = nasa.url_climatologia(-12.08, -76.95)
        self.assertNotIn("T2M_MAX,", url)
        self.assertIn("T2M_MAX_AVG", url)

    def test_coordenadas_imposibles(self):
        with self.assertRaises(ValueError):
            nasa.url_climatologia(-95.0, 0.0)
        with self.assertRaises(ValueError):
            nasa.url_climatologia(0.0, 200.0)


class TestRespuesta(unittest.TestCase):

    def test_doce_meses_con_todo_lo_de_penman(self):
        t = nasa.leer_respuesta(RESPUESTA_LA_MOLINA)
        self.assertEqual(t.meses, 12)
        self.assertEqual(t.columnas, [ci.T_MAX, ci.T_MIN, ci.HR, ci.VIENTO, ci.RAD, ci.LLUVIA])
        self.assertEqual(t.metodo_sugerido(), "penman")
        self.assertEqual(t.unidad_viento, ci.VIENTO_MS)
        self.assertAlmostEqual(t.valor(0, ci.T_MAX), 25.07)
        self.assertAlmostEqual(t.valor(0, ci.T_MIN), 15.46)
        self.assertAlmostEqual(t.valor(6, ci.RAD), 16.57)
        self.assertAlmostEqual(t.valor(11, ci.VIENTO), 2.57)
        self.assertAlmostEqual(t.latitud, -12.08)
        self.assertAlmostEqual(t.longitud, -76.95)
        self.assertEqual(t.fuente, "NASA POWER (2001-2025)")

    def test_la_lluvia_pasa_a_mm_por_mes(self):
        t = nasa.leer_respuesta(RESPUESTA_LA_MOLINA)
        self.assertAlmostEqual(t.valor(0, ci.LLUVIA), round(0.09 * 31, 2))
        self.assertAlmostEqual(t.valor(1, ci.LLUVIA), round(0.17 * 28.25, 2))

    def test_avisa_si_la_celda_esta_mucho_mas_alta(self):
        t = nasa.leer_respuesta(RESPUESTA_LA_MOLINA, altitud_sitio=251)
        texto = " ".join(t.avisos)
        self.assertIn("1195 m", texto)
        self.assertIn("251 m", texto)
        t = nasa.leer_respuesta(RESPUESTA_LA_MOLINA, altitud_sitio=1100)
        self.assertNotIn("son las de la celda", " ".join(t.avisos))

    def test_valores_de_relleno(self):
        datos = copy.deepcopy(RESPUESTA_LA_MOLINA)
        datos["properties"]["parameter"]["WS2M"]["MAR"] = -999.0
        t = nasa.leer_respuesta(datos)
        self.assertIsNone(t.valor(2, ci.VIENTO))
        self.assertIsNotNone(t.valor(3, ci.VIENTO))

    def test_serie_mensual_se_promedia(self):
        """La respuesta de un periodo trae «AAAAMM» y el anual «AAAA13»."""
        datos = copy.deepcopy(RESPUESTA_LA_MOLINA)
        datos["header"] = {"fill_value": -999.0, "start": "20150101", "end": "20161231"}
        parametros = {}
        for variable in nasa.VARIABLES:
            serie = {}
            for anio, base in ((2015, 10.0), (2016, 20.0)):
                for mes in range(1, 13):
                    serie[f"{anio}{mes:02d}"] = base + mes
                serie[f"{anio}13"] = 999.0
            parametros[variable] = serie
        parametros["RH2M"]["201603"] = -999.0          # un mes sin dato
        datos["properties"]["parameter"] = parametros
        t = nasa.leer_respuesta(datos)
        self.assertEqual(t.meses, 12)
        self.assertAlmostEqual(t.valor(0, ci.T_MAX), 16.0)       # (11 + 21) / 2
        self.assertAlmostEqual(t.valor(2, ci.HR), 13.0)          # solo 2015
        self.assertAlmostEqual(t.valor(0, ci.LLUVIA), round(16.0 * 31, 2))
        self.assertEqual(t.fuente, "NASA POWER (2015-2016)")

    def test_respuesta_de_error(self):
        t = nasa.leer_respuesta({"messages": [], "errors": ["Latitude out of range"]})
        self.assertEqual(t.valores, {})
        self.assertIn("Latitude out of range", " ".join(t.avisos))
        self.assertTrue(nasa.leer_respuesta("no es un dict").avisos)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestVentana(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()

    def setUp(self):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        self.d = DialogoAgronomia(None, altitud=251.0)
        self.pedidas = []

        def bajar(url, tiempo_s=60):
            self.pedidas.append(url)
            return copy.deepcopy(RESPUESTA_LA_MOLINA)

        self.d.bajar_json = bajar

    def tearDown(self):
        self.d.deleteLater()

    def test_descargar_llena_la_tabla(self):
        d = self.d
        d.descargar_nasa(-12.08, -76.95)
        self.assertEqual(len(self.pedidas), 1)
        self.assertEqual(d._metodo(), "penman")
        self.assertAlmostEqual(d.spn_lat.value(), -12.08, places=2)
        self.assertAlmostEqual(d._celda(0, "T máx (°C)"), 25.07)
        self.assertAlmostEqual(d._celda(6, "Radiación (MJ/m²·d)"), 16.57)
        self.assertAlmostEqual(d.viento_ms(0), 2.53, places=3)
        self.assertEqual(d.punto_nasa, (-12.08, -76.95))
        aviso = d.ultimo_aviso_importacion
        self.assertIn("NASA POWER (2001-2025)", aviso)
        self.assertIn("1195 m", aviso)              # la celda está en los Andes
        # Penman-Monteith con la radiación de NASA: cifras de costa peruana
        self.assertTrue(all(2.0 < e < 6.5 for e in d._eto), d._eto)

    def test_la_altitud_del_mapa_entra_en_el_calculo(self):
        self.d.descargar_nasa(-12.08, -76.95, altitud=240.0)
        self.assertAlmostEqual(self.d.spn_alt.value(), 240.0)

    def test_sin_conexion(self):
        from agroft_hidraulica.gis import descargas

        def falla(url, tiempo_s=60):
            raise descargas.ErrorDescarga("Host not found")

        self.d.bajar_json = falla
        self.assertIsNone(self.d.descargar_nasa(-12.08, -76.95))
        self.assertIn("Host not found", self.d.ultimo_aviso_importacion)
        self.assertIn("proxy", self.d.ultimo_aviso_importacion)

    def test_periodo_elegido(self):
        self.d.periodo_nasa = (2005, 2024)
        self.d.descargar_nasa(-12.08, -76.95)
        self.assertIn("start=2005", self.pedidas[-1])
        self.assertIn("/monthly/", self.pedidas[-1])

    def test_el_punto_se_recuerda(self):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        self.d.descargar_nasa(-12.08, -76.95)
        otro = DialogoAgronomia(None, clima=self.d.estado_clima())
        try:
            self.assertEqual(otro.punto_nasa, (-12.08, -76.95))
            self.assertIsNone(otro.periodo_nasa)
        finally:
            otro.deleteLater()

    def test_la_radiacion_manda_sobre_la_insolacion(self):
        d = self.d
        d.descargar_nasa(-12.08, -76.95)
        serie = d.serie_clima()
        self.assertAlmostEqual(serie.meses[0].rs, 21.23)

    def test_los_titulos_caben_y_hay_barra(self):
        """Con las ocho columnas de Penman-Monteith los títulos se cortaban."""
        d = self.d
        d.descargar_nasa(-12.08, -76.95)
        d.resize(1020, 620)
        cab = d.tabla.horizontalHeader()
        metrica = cab.fontMetrics()
        for c in range(d.tabla.columnCount() - 1):      # la última se estira
            titulo = d.tabla.horizontalHeaderItem(c).text()
            self.assertGreaterEqual(d.tabla.columnWidth(c), metrica.horizontalAdvance(titulo),
                                    titulo)
        from agroft_hidraulica.compat import qt

        self.assertEqual(d.tabla.horizontalScrollBarPolicy(), qt("ScrollBarAsNeeded"))

    def test_ventanita_de_coordenadas(self):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoNasaPower

        v = DialogoNasaPower(None, -12.08, -76.95)
        try:
            self.assertEqual(v.punto(), (-12.08, -76.95))
            self.assertEqual(v.MAPA, 2)
            self.assertIsNone(v.periodo())
            v.chk_periodo.setChecked(True)
            v.spn_desde.setValue(2020)
            v.spn_hasta.setValue(2010)
            self.assertEqual(v.periodo(), (2010, 2020))
        finally:
            v.deleteLater()


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestPuntoEnElMapa(unittest.TestCase):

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

    def _dialogo(self, codigos):
        """Un diálogo de mentira que devuelve los códigos de `codigos` en orden."""

        class Falso:
            PUNTO = 3

            def __init__(self):
                self.descargas = []
                self.aperturas = 0

            def exec(self_):
                self_.aperturas += 1
                return codigos.pop(0)

            def descargar_nasa(self_, lat, lon, alt=None):
                self_.descargas.append((lat, lon, alt))

            def datos(self_):
                return None

            def estado_clima(self_):
                return {}

        return Falso()

    def test_clic_descarga_y_vuelve_a_abrir(self):
        p = self.plugin
        d = self._dialogo([3, 0])
        p._a_geograficas = lambda x, y: (-76.95, -12.08)
        p._cota_en_lienzo = lambda x, y: 251.0
        p._mostrar_agronomia(d)
        h = p.herramienta
        self.assertEqual(type(h).__name__, "HerramientaElegirPunto")
        h.colocado.emit(100.0, 200.0)
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(d.descargas, [(-12.08, -76.95, 251.0)])
        self.assertEqual(d.aperturas, 2)
        self.assertIsNone(p.herramienta)

    def test_esc_vuelve_sin_descargar(self):
        p = self.plugin
        d = self._dialogo([3, 0])
        p._mostrar_agronomia(d)
        p.herramienta.cancelada.emit()
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(d.descargas, [])
        self.assertEqual(d.aperturas, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
