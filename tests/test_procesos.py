"""Algoritmos de Procesos: el núcleo con los dobles de capa, y el recorrido
completo de cada algoritmo con un doble mínimo de la API de Procesos.

    python3 tests/test_procesos.py

El doble de Procesos solo guarda parámetros y entrega lo que se le pasa: lo
que se prueba es que cada algoritmo lea sus entradas, calcule y deje las
salidas donde dice, sin tocar las capas de entrada.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dobles_qgis as D                                          # noqa: E402

D.instalar()
D.instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

import test_edicion as te                                        # noqa: E402

# --- doble mínimo de la API de Procesos -----------------------------------

core = sys.modules["qgis.core"]


class _Parametro:
    def __init__(self, nombre, *args, **kwargs):
        self.nombre = nombre
        self.args = args
        self.kwargs = kwargs


class _Sumidero:
    def __init__(self, campos):
        self.campos = campos
        self.features = []

    def addFeature(self, f, *_a):
        self.features.append(f)
        return True


class _Algoritmo:
    def __init__(self):
        self.parametros = {}
        self.sumideros = {}

    def addParameter(self, p):
        self.parametros[p.nombre] = p

    def flags(self):
        return 0

    def parameterAsVectorLayer(self, parameters, nombre, _ctx):
        return parameters.get(nombre)

    def parameterAsEnum(self, parameters, nombre, _ctx):
        return int(parameters.get(nombre, 0))

    def parameterAsDouble(self, parameters, nombre, _ctx):
        if nombre in parameters:
            return float(parameters[nombre])
        p = self.parametros[nombre]
        return float(p.args[1])          # (tipo, valor por omisión, ...)

    def parameterAsFileOutput(self, parameters, nombre, _ctx):
        return parameters.get(nombre, "")

    def parameterAsSink(self, parameters, nombre, _ctx, campos, _wkb, _crs):
        s = _Sumidero(campos)
        self.sumideros[nombre] = s
        return s, f"memory:{nombre}"


class _Excepcion(Exception):
    pass


class _Proveedor:
    def __init__(self):
        self.algoritmos = []

    def addAlgorithm(self, a):
        self.algoritmos.append(a)


FALSOS = {
    "QgsProcessingAlgorithm": _Algoritmo,
    "QgsProcessingProvider": _Proveedor,
    "QgsProcessingException": _Excepcion,
    "QgsProcessingParameterEnum": _Parametro,
    "QgsProcessingParameterFeatureSink": _Parametro,
    "QgsProcessingParameterFileDestination": _Parametro,
    "QgsProcessingParameterNumber": _Parametro,
    "QgsProcessingParameterVectorLayer": _Parametro,
    "QgsProcessing": type("QgsProcessing", (), {"TypeVectorPoint": 0, "TypeVectorLine": 1}),
    "QgsFeatureSink": type("QgsFeatureSink", (), {"FastInsert": 2}),
}


def instalar_procesos():
    """Pone el doble de Procesos en el `qgis.core` vigente.

    Otras pruebas cambian `sys.modules["qgis.core"]` por el suyo; las
    constantes se buscan en el vigente al correr, así que hay que volver a
    ponerlas antes de cada prueba.
    """
    vigente = sys.modules["qgis.core"]
    for nombre, valor in FALSOS.items():
        setattr(vigente, nombre, valor)
    vigente.QgsProcessingParameterNumber.Double = 1


instalar_procesos()

from agroft_hidraulica.procesos import algoritmos as alg         # noqa: E402
from agroft_hidraulica.procesos import nucleo                    # noqa: E402
from agroft_hidraulica.procesos import proveedor as prov_mod     # noqa: E402


class _Avisos:
    def __init__(self):
        self.textos = []
        self.progreso = 0

    def pushInfo(self, t):
        self.textos.append(t)

    def pushWarning(self, t):
        self.textos.append("AVISO " + t)

    def setProgress(self, p):
        self.progreso = p

    def isCanceled(self):
        return False


def _red_de_prueba():
    nodos, tramos = te.lateral(n=4)
    return nodos, tramos


def _foto(capa):
    return [(f.id(), dict(f.attrs)) for f in capa.getFeatures()]


class TestNucleo(unittest.TestCase):

    def test_parametros(self):
        p = nucleo.parametros(metodo=1, modelo=2, emisor=0, v_max=2.0)
        self.assertEqual((p.metodo_perdida, p.modelo_demanda, p.v_max), ("DW", "PDA", 2.0))
        self.assertEqual(nucleo.parametros().modelo_demanda, "auto")

    def test_red_y_calculo_interno(self):
        nodos, tramos = _red_de_prueba()
        red, _avisos, errores = nucleo.red_de_capas(nodos, tramos, nucleo.parametros())
        self.assertEqual(errores, [])
        ok, _m, etiqueta = nucleo.calcular(red, motor=1)
        self.assertTrue(ok)
        self.assertEqual(etiqueta, "solver interno")
        v = nucleo.valores_nodos(red)
        self.assertIsNotNone(v["E4"]["presion"])
        self.assertIn("p_parada", v["E4"])

    def test_sin_fuente_es_un_error(self):
        nodos, tramos = _red_de_prueba()
        nodos.features = [f for f in nodos.features if f["id"] != "F1"]
        red, _a, errores = nucleo.red_de_capas(nodos, tramos, nucleo.parametros())
        self.assertIsNone(red)
        self.assertTrue(any("fuente" in e for e in errores))

    def test_campos_que_faltan_ignora_mayusculas(self):
        self.assertEqual(
            nucleo.campos_que_faltan(["ID", "Presion"], [("presion", "double"),
                                                         ("pn_m", "double")]),
            [("pn_m", "double")],
        )


class TestAlgoritmos(unittest.TestCase):

    def setUp(self):
        instalar_procesos()
        self.nodos, self.tramos = _red_de_prueba()
        self.antes = (_foto(self.nodos), _foto(self.tramos))
        self.dir = tempfile.mkdtemp()
        self.fb = _Avisos()

    def tearDown(self):
        self.assertEqual((_foto(self.nodos), _foto(self.tramos)), self.antes,
                         "un algoritmo de Procesos no debe tocar sus entradas")

    def _correr(self, clase, **extra):
        a = clase()
        a.initAlgorithm()
        params = {"NODOS": self.nodos, "TRAMOS": self.tramos, "MOTOR": 1, **extra}
        self.assertTrue(a.prepareAlgorithm(params, None, self.fb))
        return a, a.processAlgorithm(params, None, self.fb)

    def test_el_proveedor_carga_los_cinco(self):
        p = prov_mod.ProveedorHidraulica()
        p.loadAlgorithms()
        ids = sorted(a.name() for a in p.algoritmos)
        self.assertEqual(ids, sorted(c.ID for c in alg.ALGORITMOS))
        self.assertEqual(len(ids), 5)
        self.assertEqual(p.id(), "agroft_hidraulica")

    def test_cada_algoritmo_tiene_titulo_ayuda_e_icono(self):
        for clase in alg.ALGORITMOS:
            a = clase()
            with self.subTest(algoritmo=a.name()):
                self.assertTrue(a.displayName())
                self.assertTrue(a.shortHelpString())
                self.assertTrue(os.path.isfile(os.path.join(alg.DIR_ICONOS, f"{a.ICONO}.svg")))
                self.assertIsInstance(a.createInstance(), clase)

    def test_calcular_red(self):
        a, salida = self._correr(alg.CalcularRed)
        self.assertEqual(salida["SALIDA_NODOS"], "memory:SALIDA_NODOS")
        nodos = a.sumideros["SALIDA_NODOS"]
        self.assertEqual(len(nodos.features), len(self.nodos.features))
        i = nodos.campos.names().index("presion")
        presiones = [f.attributes()[i] for f in nodos.features]
        self.assertTrue(all(p is not None for p in presiones))
        self.assertIn("p_parada", nodos.campos.names(), "campo añadido a la salida")
        ie = nodos.campos.names().index("estado_em")
        estados = {f.attributes()[ie] for f in nodos.features}
        self.assertIn("en rango", estados)
        tramos = a.sumideros["SALIDA_TRAMOS"]
        iv = tramos.campos.names().index("v_ms")
        self.assertTrue(all(f.attributes()[iv] for f in tramos.features))

    def test_predimensionar(self):
        a, _salida = self._correr(alg.Predimensionar, VMAX=1.5)
        tramos = a.sumideros["SALIDA_TRAMOS"]
        idi = tramos.campos.names().index("di_mm")
        self.assertTrue(all(f.attributes()[idi] for f in tramos.features))

    def test_presion_y_ariete_con_informe(self):
        ruta = os.path.join(self.dir, "inf.html")
        a, salida = self._correr(alg.PresionYAriete, TIEMPO_CIERRE=5.0, INFORME=ruta)
        self.assertEqual(salida["INFORME"], ruta)
        with open(ruta, encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("Presión nominal", html)
        self.assertIn("pn_m", a.sumideros["SALIDA_TRAMOS"].campos.names())

    def test_metrado(self):
        ruta = os.path.join(self.dir, "met.xlsx")
        _a, salida = self._correr(alg.Metrado, DESPERDICIO=5.0, SALIDA=ruta)
        with zipfile.ZipFile(salida["SALIDA"]) as z:
            self.assertIsNone(z.testzip())

    def test_metrado_csv_y_extension_por_omision(self):
        _a, s1 = self._correr(alg.Metrado, SALIDA=os.path.join(self.dir, "m.csv"))
        self.assertTrue(s1["SALIDA"].endswith(".csv"))
        _a, s2 = self._correr(alg.Metrado, SALIDA=os.path.join(self.dir, "m"))
        self.assertTrue(s2["SALIDA"].endswith(".xlsx"))

    @unittest.skipIf("PyQt6" not in sys.modules and "PyQt5" not in sys.modules,
                     "se necesita PyQt")
    def test_memoria_en_html(self):
        ruta = os.path.join(self.dir, "mem.html")
        _a, salida = self._correr(alg.Memoria, SALIDA=ruta)
        with open(salida["SALIDA"], encoding="utf-8") as fh:
            self.assertIn("Memoria de cálculo", fh.read())

    def test_process_no_toca_las_capas_solo_la_copia(self):
        """Lo que se lee en el otro hilo es la instantánea, no la capa."""
        a = alg.CalcularRed()
        a.initAlgorithm()
        params = {"NODOS": self.nodos, "TRAMOS": self.tramos, "MOTOR": 1}
        a.prepareAlgorithm(params, None, self.fb)
        leidas = []
        for capa in (self.nodos, self.tramos):
            original = capa.getFeatures
            capa.getFeatures = lambda *x, o=original: leidas.append(1) or o(*x)
        try:
            a.processAlgorithm(params, None, self.fb)
        finally:
            del self.nodos.getFeatures, self.tramos.getFeatures
        self.assertEqual(leidas, [])

    def test_una_red_sin_fuente_se_rechaza(self):
        self.nodos.features = [f for f in self.nodos.features if f["id"] != "F1"]
        self.antes = (_foto(self.nodos), _foto(self.tramos))
        with self.assertRaises(_Excepcion):
            self._correr(alg.CalcularRed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
