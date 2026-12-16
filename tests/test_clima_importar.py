"""Traer el clima de CROPWAT o de Excel, y el viento en la unidad que se quiera.

    python3 tests/test_clima_importar.py

El lector es Python puro; la ventana, PyQt real con el entorno simulado de
`test_ciclo_vida`.
"""

from __future__ import annotations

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

try:
    import openpyxl
except ImportError:                                           # pragma: no cover
    openpyxl = None

#: Como sale de CROPWAT, «Monthly ETo Penman-Monteith», copiado con Ctrl+C.
CROPWAT = """Country  Peru\tStation  Chiclayo
Altitude  251 m.\tLatitude  12.08 °S\tLongitude  76.95 °W
Month\tMin Temp\tMax Temp\tHumidity\tWind\tSun\tRad\tETo
\t°C\t°C\t%\tkm/day\thours\tMJ/m²/day\tmm/day
January\t20.6\t28.9\t78\t173\t6.2\t21.4\t4.36
February\t21.2\t29.6\t77\t164\t6.4\t21.6\t4.40
March\t20.8\t29.3\t78\t156\t6.6\t21.0\t4.17
April\t18.9\t27.1\t80\t147\t6.8\t19.0\t3.47
May\t17.0\t24.5\t83\t130\t4.9\t14.7\t2.47
June\t15.9\t22.0\t85\t121\t2.8\t11.4\t1.81
July\t15.3\t21.1\t86\t130\t2.2\t11.0\t1.72
August\t15.1\t21.3\t86\t147\t2.7\t12.8\t2.03
September\t15.5\t22.2\t85\t164\t3.6\t15.6\t2.48
October\t16.4\t23.6\t83\t173\t4.4\t17.9\t2.96
November\t17.6\t25.1\t81\t182\t5.2\t19.8\t3.39
December\t19.3\t27.1\t79\t182\t5.9\t21.0\t3.94
Average\t17.8\t25.2\t82\t156\t4.8\t17.3\t2.93"""

LLUVIA = """Station Chiclayo\tEff. rain method USDA S.C.
\tRain\tEff rain
\tmm\tmm
January\t2.0\t2.0
February\t5.0\t5.0
March\t4.0\t4.0
April\t1.0\t1.0
May\t0.0\t0.0
June\t0.0\t0.0
July\t0.0\t0.0
August\t0.0\t0.0
September\t0.0\t0.0
October\t1.0\t1.0
November\t1.0\t1.0
December\t2.0\t2.0
Total\t16.0\t16.0"""


def solo_numeros(texto):
    return "\n".join(linea.split("\t", 1)[1] for linea in texto.splitlines()[4:16])


class TestLector(unittest.TestCase):

    def test_tabla_de_cropwat(self):
        t = ci.leer_texto(CROPWAT)
        self.assertEqual(t.meses, 12)
        self.assertEqual(t.unidad_viento, ci.VIENTO_KMDIA)
        self.assertAlmostEqual(t.latitud, -12.08)
        self.assertAlmostEqual(t.altitud, 251)
        self.assertEqual(t.metodo_sugerido(), "penman")
        self.assertAlmostEqual(t.valor(0, ci.T_MIN), 20.6)
        self.assertAlmostEqual(t.valor(0, ci.T_MAX), 28.9)
        self.assertAlmostEqual(t.valor(6, ci.VIENTO), 130)
        self.assertAlmostEqual(t.valor(11, ci.ETO), 3.94)
        # el promedio no es un mes
        self.assertNotIn((12, ci.T_MIN), t.valores)

    def test_solo_los_numeros_toma_el_orden_de_cropwat(self):
        t = ci.leer_texto(solo_numeros(CROPWAT))
        self.assertEqual(t.meses, 12)
        self.assertAlmostEqual(t.valor(0, ci.T_MIN), 20.6)
        self.assertAlmostEqual(t.valor(0, ci.HR), 78)
        self.assertEqual(t.unidad_viento, ci.VIENTO_KMDIA)   # 173 no son m/s
        self.assertTrue(any("CROPWAT" in a for a in t.avisos))

    def test_titulos_en_castellano_coma_decimal_y_punto_y_coma(self):
        filas = ["Mes;T máx (°C);T mín (°C);HR (%);Viento (m/s);Insolación (h)"]
        for i, mes in enumerate(("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago",
                                 "Set", "Oct", "Nov", "Dic")):
            filas.append(f"{mes};30,{i};18,5;75;2,1;6,5")
        t = ci.leer_texto("\n".join(filas))
        self.assertEqual(t.meses, 12)
        self.assertEqual(t.unidad_viento, ci.VIENTO_MS)
        self.assertAlmostEqual(t.valor(8, ci.T_MAX), 30.8)
        self.assertAlmostEqual(t.valor(8, ci.VIENTO), 2.1)

    def test_lluvia_de_cropwat(self):
        t = ci.leer_texto(LLUVIA)
        self.assertEqual(set(t.columnas), {ci.LLUVIA, ci.LLUVIA_EF})
        self.assertAlmostEqual(t.valor(1, ci.LLUVIA), 5.0)
        self.assertEqual(t.meses, 12)

    def test_insolacion_en_porcentaje(self):
        texto = CROPWAT.replace("hours", "%").replace("\t6.2\t", "\t50\t", 1)
        t = ci.leer_texto(texto)
        self.assertTrue(t.sol_en_porcentaje)
        ci.sol_en_horas(t, -12.08)
        self.assertGreater(t.valor(0, ci.SOL), 6.0)    # la mitad de unas 12.8 h
        self.assertLess(t.valor(0, ci.SOL), 7.0)

    def test_nombres_de_columnas(self):
        self.assertEqual(ci.columna_de("Min Temp"), ci.T_MIN)
        self.assertEqual(ci.columna_de("T máx (°C)"), ci.T_MAX)
        self.assertEqual(ci.columna_de("Eff rain"), ci.LLUVIA_EF)
        self.assertEqual(ci.columna_de("Precipitación (mm)"), ci.LLUVIA)
        self.assertEqual(ci.columna_de("Viento (km/día)"), ci.VIENTO)
        self.assertIsNone(ci.columna_de("Month"))
        self.assertEqual(ci.mes_de("September"), 8)
        self.assertEqual(ci.mes_de("Setiembre"), 8)
        self.assertEqual(ci.mes_de("12"), 11)

    def test_sin_datos(self):
        t = ci.leer_texto("hola\nnada")
        self.assertEqual(t.meses, 0)
        self.assertTrue(t.avisos)

    def test_csv(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                         encoding="cp1252") as fh:
            fh.write(CROPWAT.replace("\t", ";"))
        try:
            t = ci.leer_archivo(fh.name)
        finally:
            os.unlink(fh.name)
        self.assertEqual(t.meses, 12)
        self.assertAlmostEqual(t.valor(3, ci.SOL), 6.8)

    def test_xls_antiguo(self):
        with self.assertRaises(ValueError):
            ci.leer_archivo("clima.xls")

    @unittest.skipIf(openpyxl is None, "openpyxl no está instalado")
    def test_xlsx(self):
        libro = openpyxl.Workbook()
        libro.active.title = "Notas"
        libro.active["A1"] = "Datos de la estación"
        hoja = libro.create_sheet("Clima")
        for linea in CROPWAT.splitlines():
            fila = []
            for celda in linea.split("\t"):
                try:
                    fila.append(float(celda))
                except ValueError:
                    fila.append(celda)
            hoja.append(fila)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "clima.xlsx")
            libro.save(ruta)
            t = ci.leer_archivo(ruta)
        self.assertEqual(t.meses, 12)
        self.assertEqual(t.unidad_viento, ci.VIENTO_KMDIA)
        self.assertAlmostEqual(t.valor(11, ci.T_MAX), 27.1)
        self.assertIn("Clima", t.avisos[0])


# Archivos reales: CLIMWAT 2.0 (estación La Molina) y Climate Engine
# (TerraClimate), tal como los exportan, con CRLF y tabuladores.
PEN_LA_MOLINA = '"Location 9","LA-MOLINA",251,-12.08,"N.L.",-76.95," 01"\r\n      28.4      17.3      83.7     172.8      5.12     18.17      3.40\r\n      30.5      18.4      83.0     172.8      7.04     21.13      3.92\r\n      29.3      16.7      83.8     146.9      6.35     19.21      3.60\r\n      27.5      15.4      85.1      86.4      6.57     17.95      3.13\r\n      23.7      13.5      87.0      86.4      4.34     13.27      2.21\r\n      20.3      12.7      88.0      86.4      2.31      9.94      1.66\r\n      19.4      12.3      87.9      86.4      1.80      9.55      1.57\r\n      19.4      12.1      87.9     112.3      1.95     10.71      1.75\r\n      20.5      12.4      88.0     112.3      2.68     12.95      2.08\r\n      22.1      12.9      85.8     112.3      4.08     16.03      2.58\r\n      23.7      13.7      84.9     146.9      4.64     17.28      2.86\r\n      25.8      15.2      85.0     146.9      5.26     18.31      3.16\r\n'
CLI_LA_MOLINA = '"LA-MOLINA",""," 4",0,0,0,0,0,0,0\r\n      3.40\t      1.00\t      1.00\r\n      3.92\t      1.00\t      1.00\r\n      3.60\t      1.00\t      1.00\r\n      3.13\t      1.00\t      1.00\r\n      2.21\t      2.00\t      1.99\r\n      1.66\t      3.00\t      2.99\r\n      1.57\t      3.00\t      2.99\r\n      1.75\t      3.00\t      2.99\r\n      2.08\t      2.00\t      1.99\r\n      2.58\t      1.00\t      1.00\r\n      2.86\t      1.00\t      1.00\r\n      3.16\t      1.00\t      1.00\r\n'
# los tres primeros años de la serie (1958-1960), con el ; y la coma decimal
CE_TERRACLIMATE = "\ufeff" + ';"(mm) Precipitation (TerraClimate), -79.2135E,-7.6989N ,Jan 1958 to Dec 1958";"(mm) Grass Reference ET (TerraClimate), -79.2135E,-7.6989N ,Jan 1958 to Dec 1958"\n"1958-01-01";13;117,4\n"1958-02-01";2;115,3\n"1958-03-01";10;114,7\n"1958-04-01";2;110\n"1958-05-01";0;98,7\n"1958-06-01";0;78,4\n"1958-07-01";0;76\n"1958-08-01";0;84,3\n"1958-09-01";0;97,7\n"1958-10-01";0;107,6\n"1958-11-01";0;115,6\n"1958-12-01";0;115,2\n"1959-01-01";1;119,8\n"1959-02-01";2;110,3\n"1959-03-01";9;111,6\n"1959-04-01";3;107,9\n"1959-05-01";0;95,5\n"1959-06-01";0;78,5\n"1959-07-01";0;75,3\n"1959-08-01";0;77,5\n"1959-09-01";0;92\n"1959-10-01";0;109,7\n"1959-11-01";0;106,4\n"1959-12-01";0;113,4\n"1960-01-01";3;102\n"1960-02-01";5;100,3\n"1960-03-01";4;102,6\n"1960-04-01";1;109,9\n"1960-05-01";0;92,2\n"1960-06-01";0;74,2\n"1960-07-01";0;71\n"1960-08-01";0;72,7\n"1960-09-01";0;92,7\n"1960-10-01";0;106,8\n"1960-11-01";0;102,7\n"1960-12-01";0;109,3'


def _escribir(carpeta, nombre, texto, codificacion="utf-8"):
    ruta = os.path.join(carpeta, nombre)
    with open(ruta, "w", encoding=codificacion, newline="") as fh:
        fh.write(texto)
    return ruta


class TestClimwat(unittest.TestCase):

    def test_archivo_de_clima(self):
        t = ci.leer_cropwat(PEN_LA_MOLINA)
        self.assertEqual(t.meses, 12)
        self.assertEqual(t.fuente, "CLIMWAT · LA-MOLINA")
        self.assertAlmostEqual(t.altitud, 251)
        self.assertAlmostEqual(t.latitud, -12.08)
        self.assertAlmostEqual(t.longitud, -76.95)
        self.assertEqual(t.unidad_viento, ci.VIENTO_KMDIA)
        # el archivo trae primero la máxima, al revés que la pantalla de CROPWAT
        self.assertAlmostEqual(t.valor(0, ci.T_MAX), 28.4)
        self.assertAlmostEqual(t.valor(0, ci.T_MIN), 17.3)
        self.assertAlmostEqual(t.valor(6, ci.SOL), 1.80)
        self.assertAlmostEqual(t.valor(11, ci.ETO), 3.16)
        self.assertEqual(t.metodo_sugerido(), "penman")

    def test_archivo_de_lluvia(self):
        t = ci.leer_cropwat(CLI_LA_MOLINA)
        self.assertEqual(t.columnas, [ci.ETO, ci.LLUVIA, ci.LLUVIA_EF])
        self.assertAlmostEqual(t.valor(6, ci.LLUVIA), 3.0)
        self.assertAlmostEqual(t.valor(6, ci.LLUVIA_EF), 2.99)
        self.assertAlmostEqual(t.valor(0, ci.ETO), 3.40)

    def test_se_reconoce_por_el_contenido(self):
        self.assertTrue(ci.es_cropwat(PEN_LA_MOLINA))
        self.assertTrue(ci.es_cropwat(CLI_LA_MOLINA))
        self.assertFalse(ci.es_cropwat(CE_TERRACLIMATE))

    def test_abrir_uno_trae_la_pareja(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta_pen = _escribir(carpeta, "LA-MOLINA.pen", PEN_LA_MOLINA)
            _escribir(carpeta, "la-molina.CLI", CLI_LA_MOLINA)
            for ruta in (ruta_pen, os.path.join(carpeta, "la-molina.CLI")):
                t = ci.leer_archivo(ruta)
                self.assertIn(ci.T_MAX, t.columnas)
                self.assertIn(ci.LLUVIA, t.columnas)
                self.assertAlmostEqual(t.valor(7, ci.LLUVIA), 3.0)
                self.assertAlmostEqual(t.latitud, -12.08)
                self.assertTrue(any("Se juntó" in a for a in t.avisos), t.avisos)

    def test_sin_pareja_lo_dice(self):
        with tempfile.TemporaryDirectory() as carpeta:
            t = ci.leer_archivo(_escribir(carpeta, "X.pem", PEN_LA_MOLINA))
            self.assertNotIn(ci.LLUVIA, t.columnas)
            self.assertTrue(any(".cli" in a for a in t.avisos))

    def test_separador_de_miles_de_climwat(self):
        texto = PEN_LA_MOLINA.replace("     172.8", "   1.296.0", 1)
        t = ci.leer_cropwat(texto)
        self.assertEqual(t.meses, 12)
        self.assertAlmostEqual(t.valor(0, ci.VIENTO), 1296.0)
        self.assertTrue(any("m/s" in a and "Ojo" in a for a in t.avisos))

    def test_la_molina_no_tiene_dudas(self):
        self.assertEqual(ci.dudas(ci.leer_cropwat(PEN_LA_MOLINA)), [])

    def test_latitud_sin_signo_con_rotulo_sur(self):
        texto = PEN_LA_MOLINA.replace("-12.08,\"N.L.\"", "12.08,\"S.L.\"")
        self.assertAlmostEqual(ci.leer_cropwat(texto).latitud, -12.08)


class TestClimateEngine(unittest.TestCase):

    def test_se_reconoce(self):
        self.assertTrue(ci.es_climate_engine(CE_TERRACLIMATE))
        self.assertFalse(ci.es_climate_engine(PEN_LA_MOLINA))

    def test_promedios_mensuales(self):
        t = ci.leer_climate_engine(CE_TERRACLIMATE)
        self.assertEqual(t.fuente, "Climate Engine · TerraClimate")
        self.assertEqual(t.meses, 12)
        self.assertAlmostEqual(t.latitud, -7.6989)
        self.assertAlmostEqual(t.longitud, -79.2135)
        # enero de 1958, 1959 y 1960: lluvia 13, 1 y la del 60; ETo total / 31 días
        enero = [l.split(";") for l in CE_TERRACLIMATE.splitlines()[1:] if "-01-01" in l]
        lluvia = sum(float(f[1].replace(",", ".")) for f in enero) / len(enero)
        eto = sum(float(f[2].replace(",", ".")) for f in enero) / len(enero) / 31
        self.assertAlmostEqual(t.valor(0, ci.LLUVIA), round(lluvia, 2))
        self.assertAlmostEqual(t.valor(0, ci.ETO), round(eto, 2))
        self.assertTrue(any("1958 a 1960 (3 años)" in a for a in t.avisos), t.avisos)
        self.assertEqual(t.metodo_sugerido(), "manual")

    def test_serie_diaria_y_con_comas(self):
        filas = [",\"(mm) Precipitation (CHIRPS), -76.95E,-12.08N ,Jan 2020 to Dec 2021\""]
        for anio in (2020, 2021):
            for mes in range(1, 13):
                for dia in (1, 2):
                    filas.append(f"{anio}-{mes:02d}-{dia:02d},{mes / 2}")
        t = ci.leer_climate_engine("\n".join(filas))
        # dos días por mes con mes/2 cada uno: el mes suma «mes»
        self.assertAlmostEqual(t.valor(0, ci.LLUVIA), 1.0)
        self.assertAlmostEqual(t.valor(11, ci.LLUVIA), 12.0)
        self.assertEqual(t.fuente, "Climate Engine · CHIRPS")

    def test_por_archivo(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = _escribir(carpeta, "ClimateEngine.csv", CE_TERRACLIMATE)
            t = ci.leer_archivo(ruta)
            self.assertEqual(t.columnas, [ci.ETO, ci.LLUVIA])

    def test_sin_variables_conocidas(self):
        texto = ";\"(W/m2) Downward shortwave (TerraClimate), -79.2E,-7.7N ,x\"\n\"2000-01-01\";200"
        t = ci.leer_climate_engine(texto)
        self.assertEqual(t.columnas, [])
        self.assertTrue(t.avisos)


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestVentana(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()

    def setUp(self):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        self.d = DialogoAgronomia(None)

    def tearDown(self):
        self.d.deleteLater()

    def titulos(self):
        return [self.d.tabla.horizontalHeaderItem(c).text()
                for c in range(self.d.tabla.columnCount())]

    def test_pegar_cropwat(self):
        d = self.d
        d.pegar_clima(CROPWAT)
        self.assertEqual(d._metodo(), "penman")
        self.assertIn("Viento (km/día)", self.titulos())
        self.assertAlmostEqual(d.spn_lat.value(), -12.08, places=2)
        self.assertAlmostEqual(d.spn_alt.value(), 251)
        self.assertAlmostEqual(d._celda(0, "T mín (°C)"), 20.6)
        self.assertAlmostEqual(d.viento_ms(0), 173 / 86.4, places=3)
        serie = d.serie_clima()
        self.assertAlmostEqual(serie.meses[0].viento, 173 / 86.4, places=3)
        # la ETo de Penman-Monteith sale cerca de la de CROPWAT
        self.assertAlmostEqual(d._eto[0], 4.36, delta=0.35)
        self.assertAlmostEqual(d._eto[6], 1.72, delta=0.35)
        self.assertIn("12 meses", d.ultimo_aviso_importacion)
        self.assertEqual(d._aviso_viento(), "")

    def test_la_eto_de_cropwat_queda_para_el_metodo_manual(self):
        d = self.d
        d.pegar_clima(CROPWAT)
        d.cmb_metodo.setCurrentIndex(d.cmb_metodo.findData("manual"))
        self.assertAlmostEqual(d._celda(11, "ETo (mm/d)"), 3.94)

    def test_pegar_la_lluvia_no_cambia_el_metodo(self):
        d = self.d
        d.pegar_clima(CROPWAT)
        d.pegar_clima(LLUVIA)
        self.assertEqual(d._metodo(), "penman")
        self.assertAlmostEqual(d._celda(1, "Lluvia (mm/mes)"), 5.0)
        self.assertAlmostEqual(d._celda(0, "T máx (°C)"), 28.9)

    def test_cambiar_la_unidad_convierte(self):
        d = self.d
        d.pegar_clima(CROPWAT)
        d.cmb_viento.setCurrentIndex(d.cmb_viento.findData("m/s"))
        self.assertIn("Viento (m/s)", self.titulos())
        self.assertAlmostEqual(d._celda(0, "Viento"), 2.0, places=2)
        self.assertAlmostEqual(d.viento_ms(0), 173 / 86.4, places=2)

    def test_viento_imposible_avisa(self):
        d = self.d
        d.cmb_metodo.setCurrentIndex(d.cmb_metodo.findData("penman"))
        c = d._columna("Viento")
        d.tabla.item(0, c).setText("173")
        self.assertIn("km/día", d._aviso_viento())

    def test_la_unidad_se_recuerda(self):
        from agroft_hidraulica.core import estado as est
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        self.d.pegar_clima(CROPWAT)
        estado = est.clima_de_dict(est.clima_a_dict(self.d.estado_clima()))
        otra = DialogoAgronomia(None, clima=estado)
        try:
            self.assertEqual(otra.cmb_viento.currentData(), "km/día")
            self.assertAlmostEqual(otra._celda(6, "Viento"), 130)
        finally:
            otra.deleteLater()

    def test_estado_antiguo_en_ms(self):
        from agroft_hidraulica.gui.dialogo_agronomia import DialogoAgronomia

        estado = {"metodo": "penman", "celdas": {(0, "Viento (m/s)"): "2.5"}}
        otra = DialogoAgronomia(None, clima=estado)
        try:
            self.assertEqual(otra.cmb_viento.currentData(), "m/s")
            self.assertAlmostEqual(otra.viento_ms(0), 2.5)
        finally:
            otra.deleteLater()

    def test_portapapeles_vacio(self):
        self.assertIsNone(self.d.pegar_clima("   "))
        self.assertIn("vacío", self.d.ultimo_aviso_importacion)

    def test_importar_climwat(self):
        d = self.d
        with tempfile.TemporaryDirectory() as carpeta:
            _escribir(carpeta, "LA-MOLINA.cli", CLI_LA_MOLINA)
            d.importar_clima(_escribir(carpeta, "LA-MOLINA.pen", PEN_LA_MOLINA))
        self.assertEqual(d._metodo(), "penman")
        self.assertAlmostEqual(d.spn_lat.value(), -12.08, places=2)
        self.assertAlmostEqual(d.spn_alt.value(), 251)
        self.assertAlmostEqual(d._celda(0, "T máx (°C)"), 28.4)
        self.assertAlmostEqual(d._celda(6, "Lluvia (mm/mes)"), 3.0)
        self.assertAlmostEqual(d.viento_ms(0), 172.8 / 86.4, places=3)
        aviso = d.ultimo_aviso_importacion
        self.assertIn("CLIMWAT · LA-MOLINA", aviso)
        self.assertIn("ETo media del archivo 2.66 mm/d", aviso)
        # la de Penman-Monteith del plugin sale cerca de la de CLIMWAT
        self.assertAlmostEqual(sum(d._eto) / 12, 2.66, delta=0.25)

    def test_la_eto_de_climwat_se_acerca_como_cropwat(self):
        """El aviso da las dos cifras; la variante de CROPWAT se acerca a CLIMWAT.

        La comprobación con las 57 estaciones está en test_estaciones.
        """
        d = self.d
        with tempfile.TemporaryDirectory() as carpeta:
            d.importar_clima(_escribir(carpeta, "LA-MOLINA.pen", PEN_LA_MOLINA))
        self.assertIn("calculada aquí (Penman-Monteith FAO-56) 2.79 mm/d", d.ultimo_aviso_importacion)
        self.assertIn("como CROPWAT 2.75 mm/d", d.ultimo_aviso_importacion)
        d.cmb_metodo.setCurrentIndex(d.cmb_metodo.findData("penman_cropwat"))
        d.recalcular()
        climwat = ci.leer_cropwat(PEN_LA_MOLINA)
        for mes in range(12):
            self.assertAlmostEqual(d._eto[mes], climwat.valor(mes, ci.ETO), delta=0.25,
                                   msg=f"mes {mes + 1}")
        # importar otra vez no la devuelve a FAO-56
        with tempfile.TemporaryDirectory() as carpeta:
            d.importar_clima(_escribir(carpeta, "LA-MOLINA.pen", PEN_LA_MOLINA))
        self.assertEqual(d._metodo(), "penman_cropwat")

    def test_importar_climate_engine(self):
        d = self.d
        with tempfile.TemporaryDirectory() as carpeta:
            d.importar_clima(_escribir(carpeta, "ClimateEngine.csv", CE_TERRACLIMATE))
        self.assertEqual(d._metodo(), "manual")
        self.assertIn("Climate Engine · TerraClimate", d.ultimo_aviso_importacion)
        self.assertGreater(d._celda(0, "ETo (mm/d)"), 3.0)
        self.assertAlmostEqual(d.spn_lat.value(), -7.70, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
