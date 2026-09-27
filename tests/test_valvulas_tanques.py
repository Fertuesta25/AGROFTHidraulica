"""Tanques y válvulas: el modelo, el .INP y lo que el solver sabe y no sabe.

    python3 tests/test_valvulas_tanques.py

Las dos son incorporaciones que cambian el modelo de datos, así que lo que hay
que probar no es que «funcionen» sino tres cosas concretas:

1. **Que el .INP salga correcto.** Un tanque en dos secciones a la vez, o una
   válvula en [PIPES], hacen que EPANET no abra el archivo.
2. **Que el solver interno coincida con EPANET** donde dice que coincide. Las
   comparaciones son contra el motor real, no contra un número que yo haya
   apuntado.
3. **Que avise donde no coincide.** De los siete tipos de válvula, el solver
   resuelve tres. Los otros los calcula como abiertos, y ahí el resultado
   *parece* bueno: con una FCV por debajo del caudal de diseño, el solver da
   101.79 m y EPANET −3 229 053 m. El número creíble es el equivocado, y por eso
   el aviso se prueba igual que se prueba un cálculo.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import inp as inp_mod            # noqa: E402
from agroft_hidraulica.core import revision as rev_mod       # noqa: E402
from agroft_hidraulica.core import solver as solver_mod      # noqa: E402
from agroft_hidraulica.core.catalogo import Tuberia          # noqa: E402
from agroft_hidraulica.core.red import (                     # noqa: E402
    VALVULAS_RESUELTAS,
    Nodo,
    ParametrosProyecto,
    Red,
    Tanque,
    TipoNodo,
    TipoTramo,
    TipoValvula,
    Tramo,
)

TUBO = Tuberia(
    material="PVC", clase="C-10", nominal='3"', de_mm=90.0, di_mm=81.4,
    pn_bar=10.0, c_hw=150.0, rug_mm=0.0015,
)


def _red_base(origen: Nodo) -> Red:
    """origen → A → (V1) → B → C, con 5 L/s en la toma final."""
    red = Red(parametros=ParametrosProyecto())
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(origen)
    red.add_nodo(Nodo("A", TipoNodo.UNION, 100, 0, 60.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 200, 0, 55.0))
    red.add_nodo(Nodo("C", TipoNodo.HIDRANTE, 300, 0, 50.0, demanda_m3s=0.005))
    red.add_tramo(Tramo("T1", TipoTramo.MATRIZ, origen.id, "A", 100.0, tuberia=TUBO))
    red.add_tramo(Tramo("T2", TipoTramo.MATRIZ, "B", "C", 100.0, tuberia=TUBO))
    return red


def _reservorio() -> Nodo:
    return Nodo("R", TipoNodo.RESERVORIO, 0, 0, 100.0, carga_fija=104.0)


def _tanque(**cambios) -> Nodo:
    base = dict(nivel_inicial=4.0, nivel_min=0.5, nivel_max=6.0, diametro=8.0)
    base.update(cambios)
    return Nodo("TQ", TipoNodo.TANQUE, 0, 0, 100.0, tanque=Tanque(**base))


def con_valvula(origen: Nodo, tipo: TipoValvula, consigna: float,
                curva=None) -> Red:
    red = _red_base(origen)
    v = Tramo("V1", TipoTramo.VALVULA, "A", "B", 0.0)
    v.valvula = tipo
    v.consigna = consigna
    v.diametro_valvula = 80.0
    if curva:
        v.curva_valvula = list(curva)
    red.add_tramo(v)
    return red


#: Una curva de pérdida para la GPV: (caudal L/s, pérdida m).
CURVA_GPV = [(0.0, 0.0), (5.0, 3.5), (10.0, 14.0)]
#: Una característica para la PCV: (% de apertura, coeficiente K).
CURVA_PCV = [(0.0, 10000.0), (50.0, 10.0), (100.0, 0.2)]


def curva_de(tipo: TipoValvula):
    """La curva que necesita cada tipo, o None si no necesita ninguna."""
    if tipo == TipoValvula.GPV:
        return CURVA_GPV
    if tipo == TipoValvula.PCV:
        return CURVA_PCV
    return None


def consigna_de(tipo: TipoValvula) -> float:
    """Una consigna razonable para cada tipo, en su unidad."""
    return {
        TipoValvula.PRV: 20.0,     # m.c.a. aguas abajo
        TipoValvula.PSV: 10.0,     # m.c.a. aguas arriba
        TipoValvula.PBV: 8.0,      # m de pérdida fija
        TipoValvula.FCV: 20.0,     # L/s, holgada
        TipoValvula.TCV: 5.0,      # coeficiente K
        TipoValvula.GPV: 0.0,      # la manda la curva
        TipoValvula.PCV: 50.0,     # % de apertura
    }[tipo]


def sin_valvula(origen: Nodo) -> Red:
    red = _red_base(origen)
    red.add_tramo(Tramo("T_AB", TipoTramo.MATRIZ, "A", "B", 1.0, tuberia=TUBO))
    return red


# ---------------------------------------------------------------------------
# Tanque
# ---------------------------------------------------------------------------


class TestTanque(unittest.TestCase):
    def test_la_carga_es_el_fondo_mas_el_nivel(self):
        """El convenio de EPANET: la cota es la del fondo y el nivel va encima."""
        n = _tanque()
        self.assertAlmostEqual(n.carga_de_fuente, 104.0, places=9)

    def test_manda_el_nivel_y_no_la_carga_fija(self):
        """Un tanque con `carga_fija` escrita por error no la usa.

        Si la usara, un proyecto convertido de reservorio a tanque calcularía con
        la carga vieja sin que nada lo dijera.
        """
        n = _tanque()
        n.carga_fija = 999.0
        self.assertAlmostEqual(n.carga_de_fuente, 104.0, places=9)

    def test_es_fuente_pero_no_reservorio(self):
        red = _red_base(_tanque())
        self.assertEqual([n.id for n in red.fuentes()], ["TQ"])
        self.assertEqual(red.reservorios(), [])
        self.assertEqual([n.id for n in red.tanques()], ["TQ"])

    def test_el_reservorio_sigue_siendo_reservorio(self):
        red = _red_base(_reservorio())
        self.assertEqual([n.id for n in red.reservorios()], ["R"])
        self.assertEqual(red.tanques(), [])

    def test_volumen_util(self):
        # entre 0.5 y 6 m hay 5.5 m de agua sobre 50.265 m2
        t = Tanque(nivel_min=0.5, nivel_max=6.0, diametro=8.0)
        self.assertAlmostEqual(t.area_m2, 50.26548, places=4)
        self.assertAlmostEqual(t.volumen_util_m3(), 276.46, places=1)

    def test_avisa_de_los_niveles_imposibles(self):
        self.assertIn("máximo", " ".join(Tanque(nivel_min=6.0, nivel_max=2.0).problemas()))
        self.assertIn(
            "inicial",
            " ".join(Tanque(nivel_inicial=9.0, nivel_min=1.0, nivel_max=5.0).problemas()),
        )
        self.assertIn("diámetro", " ".join(Tanque(diametro=0.0).problemas()))
        self.assertEqual(Tanque().problemas(), [])

    def test_la_validacion_de_la_red_los_recoge(self):
        red = _red_base(_tanque(nivel_min=6.0, nivel_max=2.0))
        red.add_tramo(Tramo("T_AB", TipoTramo.MATRIZ, "A", "B", 1.0, tuberia=TUBO))
        errores = " ".join(red.validar())
        self.assertIn("TQ", errores)

    def test_un_tanque_sin_niveles_se_dice(self):
        red = _red_base(Nodo("TQ", TipoNodo.TANQUE, 0, 0, 100.0))
        red.add_tramo(Tramo("T_AB", TipoTramo.MATRIZ, "A", "B", 1.0, tuberia=TUBO))
        self.assertTrue(any("niveles" in e for e in red.validar()), red.validar())


class TestTanqueEnElInp(unittest.TestCase):
    def _secciones(self, red):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "red.inp")
            avisos = inp_mod.escribir_inp(red, ruta)
            texto = open(ruta, encoding="utf-8").read()
        actual, salida = None, {}
        for linea in texto.splitlines():
            if linea.startswith("["):
                actual = linea.strip()
                salida[actual] = []
            elif actual and linea.strip() and not linea.strip().startswith(";"):
                salida[actual].append(linea.strip())
        return salida, avisos, texto

    def test_va_a_tanks_con_sus_niveles(self):
        red = sin_valvula(_tanque())
        sec, avisos, _t = self._secciones(red)
        self.assertEqual(len(sec["[TANKS]"]), 1)
        campos = sec["[TANKS]"][0].split()
        self.assertEqual(campos[0], "TQ")
        self.assertAlmostEqual(float(campos[1]), 100.0)   # cota del fondo
        self.assertAlmostEqual(float(campos[2]), 4.0)     # nivel inicial
        self.assertAlmostEqual(float(campos[3]), 0.5)
        self.assertAlmostEqual(float(campos[4]), 6.0)
        self.assertAlmostEqual(float(campos[5]), 8.0)     # diámetro
        self.assertEqual(avisos, [])

    def test_no_se_repite_en_junctions_ni_en_reservoirs(self):
        """Un nodo en dos secciones hace que EPANET no abra el archivo."""
        red = sin_valvula(_tanque())
        sec, _a, _t = self._secciones(red)
        self.assertEqual(sec["[RESERVOIRS]"], [])
        self.assertNotIn("TQ", " ".join(sec["[JUNCTIONS]"]))

    def test_el_reservorio_no_va_a_tanks(self):
        red = sin_valvula(_reservorio())
        sec, _a, _t = self._secciones(red)
        self.assertEqual(sec["[TANKS]"], [])
        self.assertIn("R", sec["[RESERVOIRS]"][0])

    def test_un_tanque_sin_niveles_se_omite_y_se_avisa(self):
        red = sin_valvula(Nodo("TQ", TipoNodo.TANQUE, 0, 0, 100.0))
        sec, avisos, _t = self._secciones(red)
        self.assertEqual(sec["[TANKS]"], [])
        self.assertTrue(any("niveles" in a for a in avisos), avisos)


# ---------------------------------------------------------------------------
# Válvula: modelo e .INP
# ---------------------------------------------------------------------------


class TestLosTiposDeValvula(unittest.TestCase):
    """Que estén los siete de EPANET, ni uno menos.

    Faltaba la PCV, y el fallo no lo cazó ninguna prueba: las que recorren
    `TipoValvula` recorren lo que haya, así que con seis pasaban igual. La lista
    va escrita a mano aquí a propósito, contrastada con el desplegable «Valve
    Type» de la interfaz de EPANET 2.3.
    """

    ESPERADOS = ("PRV", "PSV", "PBV", "FCV", "TCV", "GPV", "PCV")

    def test_estan_los_siete(self):
        self.assertEqual(tuple(t.value for t in TipoValvula), self.ESPERADOS)

    def test_cada_uno_dice_en_qué_unidad_va_su_consigna(self):
        """La consigna significa una cosa distinta en cada tipo."""
        for t in TipoValvula:
            self.assertTrue(t.unidad_consigna, t.value)
            self.assertTrue(t.etiqueta, t.value)
        self.assertEqual(TipoValvula.FCV.unidad_consigna, "L/s")
        self.assertEqual(TipoValvula.TCV.unidad_consigna, "K")
        self.assertIn("apertura", TipoValvula.PCV.unidad_consigna)

    def test_el_motor_instalado_los_conoce(self):
        """Contraste contra EPANET: los siete nombres tienen que existir en él.

        Es lo que confirma que la PCV no me la he inventado y que ninguno de los
        otros seis se ha quedado con un nombre viejo.
        """
        try:
            import epanet.toolkit as tk
        except ImportError:
            self.skipTest("no está el motor owa-epanet")
        for t in TipoValvula:
            self.assertTrue(
                hasattr(tk, t.value), f"EPANET no conoce {t.value}"
            )


class TestValvulaModelo(unittest.TestCase):
    def test_no_es_tuberia(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        self.assertEqual([t.id for t in red.valvulas()], ["V1"])
        self.assertEqual(sorted(t.id for t in red.tuberias()), ["T1", "T2"])

    def test_no_le_hacen_falta_longitud_ni_diametro(self):
        """Exigírselos era lo que hacía imposible dibujar una válvula."""
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        self.assertEqual(red.validar(), [])

    def test_no_suma_metros_de_tuberia_ni_costo(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        self.assertAlmostEqual(sum(red.resumen_longitudes().values()), 200.0, places=6)

    def test_una_valvula_sin_tipo_se_rechaza(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        red.tramos["V1"].valvula = None
        self.assertTrue(any("sin tipo" in e for e in red.validar()), red.validar())

    def test_una_reguladora_pegada_al_reservorio_se_rechaza(self):
        """EPANET da «illegal valve connection to tank/reservoir»."""
        red = _red_base(_reservorio())
        v = Tramo("V1", TipoTramo.VALVULA, "R", "A", 0.0)
        v.valvula = TipoValvula.PRV
        v.consigna = 20.0
        red.tramos.pop("T1")
        red.add_tramo(v)
        red.add_tramo(Tramo("T_AB", TipoTramo.MATRIZ, "A", "B", 1.0, tuberia=TUBO))
        self.assertTrue(any("reservorio" in e for e in red.validar()), red.validar())

    def test_pegada_a_un_tanque_tambien(self):
        red = _red_base(_tanque())
        v = Tramo("V1", TipoTramo.VALVULA, "TQ", "A", 0.0)
        v.valvula = TipoValvula.PRV
        v.consigna = 20.0
        red.tramos.pop("T1")
        red.add_tramo(v)
        red.add_tramo(Tramo("T_AB", TipoTramo.MATRIZ, "A", "B", 1.0, tuberia=TUBO))
        self.assertTrue(any("tanque" in e for e in red.validar()), red.validar())

    def test_una_estranguladora_pegada_al_reservorio_si_vale(self):
        """La restricción de EPANET es solo para PRV, PSV y FCV."""
        red = _red_base(_reservorio())
        v = Tramo("V1", TipoTramo.VALVULA, "R", "A", 0.0)
        v.valvula = TipoValvula.TCV
        v.consigna = 5.0
        red.tramos.pop("T1")
        red.add_tramo(v)
        red.add_tramo(Tramo("T_AB", TipoTramo.MATRIZ, "A", "B", 1.0, tuberia=TUBO))
        self.assertEqual(red.validar(), [])

    def test_dos_reguladoras_al_mismo_nodo_se_rechazan(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        otra = Tramo("V2", TipoTramo.VALVULA, "A", "B", 0.0)
        otra.valvula = TipoValvula.PRV
        otra.consigna = 15.0
        red.add_tramo(otra)
        self.assertTrue(any("comparten" in e for e in red.validar()), red.validar())


class TestValvulaConCurva(unittest.TestCase):
    """La GPV y la PCV, que son las dos que necesitan curva."""

    def test_la_gpv_sin_curva_se_rechaza_antes_de_calcular(self):
        """Escribir un número en la consigna de una GPV rompe el .INP entero.

        EPANET responde «Error 200: one or more errors in input file» y el
        usuario solo ve que el motor no calcula. Es un fallo que llegó a la
        0.13.0 porque las pruebas de la GPV solo pasaban por el solver interno,
        nunca por el motor real.
        """
        red = con_valvula(_reservorio(), TipoValvula.GPV, 0.0)
        self.assertTrue(any("GPV" in e for e in red.validar()), red.validar())

    def test_con_curva_la_gpv_vale(self):
        red = con_valvula(_reservorio(), TipoValvula.GPV, 0.0, CURVA_GPV)
        self.assertEqual(red.validar(), [])

    def test_la_pcv_sin_curva_no_se_rechaza(self):
        """A diferencia de la GPV, EPANET la lee: solo que no estrangula."""
        red = con_valvula(_reservorio(), TipoValvula.PCV, 50.0)
        self.assertEqual(red.validar(), [])


class TestValvulaEnElInp(unittest.TestCase):
    def _secciones(self, red):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "red.inp")
            avisos = inp_mod.escribir_inp(red, ruta)
            texto = open(ruta, encoding="utf-8").read()
        actual, salida = None, {}
        for linea in texto.splitlines():
            if linea.startswith("["):
                actual = linea.strip()
                salida[actual] = []
            elif actual and linea.strip() and not linea.strip().startswith(";"):
                salida[actual].append(linea.strip())
        return salida, avisos

    def test_va_a_valves_y_no_a_pipes(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        sec, avisos = self._secciones(red)
        self.assertEqual(len(sec["[VALVES]"]), 1)
        campos = sec["[VALVES]"][0].split()
        self.assertEqual(campos[:3], ["V1", "A", "B"])
        self.assertAlmostEqual(float(campos[3]), 80.0)    # diámetro
        self.assertEqual(campos[4], "PRV")
        self.assertAlmostEqual(float(campos[5]), 20.0)    # consigna
        self.assertNotIn("V1", " ".join(sec["[PIPES]"]))
        self.assertEqual(avisos, [])

    def test_la_valvula_cerrada_va_a_status(self):
        """La tubería lleva su estado en su propia línea; la válvula, no."""
        red = con_valvula(_reservorio(), TipoValvula.TCV, 5.0)
        red.tramos["V1"].abierto = False
        sec, _a = self._secciones(red)
        self.assertEqual(sec["[STATUS]"], ["V1              Closed"])

    def test_una_valvula_abierta_no_ensucia_status(self):
        red = con_valvula(_reservorio(), TipoValvula.TCV, 5.0)
        sec, _a = self._secciones(red)
        self.assertEqual(sec["[STATUS]"], [])

    def test_la_gpv_lleva_el_nombre_de_su_curva_en_la_consigna(self):
        """No un número: en el .INP la consigna de una GPV es el id de la curva."""
        red = con_valvula(_reservorio(), TipoValvula.GPV, 0.0, CURVA_GPV)
        sec, avisos = self._secciones(red)
        campos = sec["[VALVES]"][0].split()
        self.assertEqual(campos[4], "GPV")
        self.assertEqual(campos[5], "CV_V1")
        self.assertEqual(avisos, [])
        # y la curva tiene que estar escrita
        curva = [l for l in sec["[CURVES]"] if l.startswith("CV_V1")]
        self.assertEqual(len(curva), 3)
        self.assertEqual(curva[1].split()[1:], ["5.0000", "3.5000"])

    def test_la_gpv_sin_curva_se_omite_en_vez_de_romper_el_archivo(self):
        red = con_valvula(_reservorio(), TipoValvula.GPV, 0.0)
        sec, avisos = self._secciones(red)
        self.assertEqual(sec["[VALVES]"], [])
        self.assertTrue(any("GPV" in a for a in avisos), avisos)

    def test_la_pcv_lleva_la_apertura_y_la_curva_en_una_columna_mas(self):
        red = con_valvula(_reservorio(), TipoValvula.PCV, 50.0, CURVA_PCV)
        sec, _a = self._secciones(red)
        campos = sec["[VALVES]"][0].split()
        self.assertEqual(campos[4], "PCV")
        self.assertAlmostEqual(float(campos[5]), 50.0)   # % de apertura
        self.assertEqual(campos[7], "CV_V1")             # la curva, aparte

    def test_sin_tipo_se_omite_y_se_avisa(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        red.tramos["V1"].valvula = None
        sec, avisos = self._secciones(red)
        self.assertEqual(sec["[VALVES]"], [])
        self.assertTrue(any("sin tipo" in a for a in avisos), avisos)


# ---------------------------------------------------------------------------
# Avisos: lo que el solver interno no sabe
# ---------------------------------------------------------------------------


class TestAvisosDeValvulas(unittest.TestCase):
    def test_sin_valvulas_no_dice_nada(self):
        self.assertEqual(rev_mod.valvulas(sin_valvula(_reservorio())), [])

    def test_las_tres_que_resuelve_no_se_avisan(self):
        for tipo in VALVULAS_RESUELTAS:
            red = con_valvula(_reservorio(), tipo, 5.0)
            solver_mod.resolver(red)
            claves = [p.clave for p in rev_mod.valvulas(red)]
            self.assertNotIn("valvula_no_resuelta", claves, tipo.value)

    def test_las_otras_tres_si(self):
        for tipo in (TipoValvula.PSV, TipoValvula.FCV, TipoValvula.GPV):
            red = con_valvula(_reservorio(), tipo, 100.0)
            solver_mod.resolver(red)
            claves = [p.clave for p in rev_mod.valvulas(red)]
            self.assertIn("valvula_no_resuelta", claves, tipo.value)

    def test_una_fcv_por_debajo_del_caudal_es_un_error(self):
        """El caso peligroso: el solver da un número creíble y equivocado."""
        red = con_valvula(_reservorio(), TipoValvula.FCV, 2.0)   # pasan 5 L/s
        solver_mod.resolver(red)
        problemas = {p.clave: p for p in rev_mod.valvulas(red)}
        self.assertIn("fcv_recorta", problemas)
        p = problemas["fcv_recorta"]
        self.assertTrue(p.bloquea, "debería ser error, no aviso")
        self.assertIn("5.00", p.detalle)
        self.assertIn("2.00", p.detalle)

    def test_una_fcv_holgada_no_avisa_de_recorte(self):
        red = con_valvula(_reservorio(), TipoValvula.FCV, 20.0)  # pasan 5
        solver_mod.resolver(red)
        claves = [p.clave for p in rev_mod.valvulas(red)]
        self.assertNotIn("fcv_recorta", claves)

    def test_una_psv_que_actuaria_se_avisa(self):
        # en A la presión sale ~42.9 m; con la consigna en 60 la PSV estrangula
        red = con_valvula(_reservorio(), TipoValvula.PSV, 60.0)
        solver_mod.resolver(red)
        claves = [p.clave for p in rev_mod.valvulas(red)]
        self.assertIn("psv_actuaria", claves)

    def test_una_psv_holgada_no(self):
        red = con_valvula(_reservorio(), TipoValvula.PSV, 10.0)
        solver_mod.resolver(red)
        claves = [p.clave for p in rev_mod.valvulas(red)]
        self.assertNotIn("psv_actuaria", claves)


# ---------------------------------------------------------------------------
# Contra EPANET
# ---------------------------------------------------------------------------


class TestContraEpanet(unittest.TestCase):
    """Lo que el solver dice que resuelve, resuelto igual que el motor real."""

    TOLERANCIA = 0.02   # m

    @classmethod
    def setUpClass(cls):
        from agroft_hidraulica.core import epanet as motor

        if not motor.detectar_motor().disponible:
            raise unittest.SkipTest("no hay motor EPANET instalado")
        cls.motor = motor

    def _comparar(self, construir, nodos=("A", "B", "C")):
        interno = construir()
        solver_mod.resolver(interno)
        externo = construir()
        sim = self.motor.simular(externo)
        self.assertTrue(sim.ok, f"EPANET no resolvió: {sim.mensajes[:2]}")
        for nid in nodos:
            i, e = interno.nodos[nid].carga, externo.nodos[nid].carga
            self.assertIsNotNone(i, nid)
            self.assertIsNotNone(e, nid)
            self.assertAlmostEqual(
                i, e, delta=self.TOLERANCIA,
                msg=f"{nid}: interno {i:.3f} m, EPANET {e:.3f} m",
            )
        return interno, externo

    def test_el_tanque_empuja_como_su_nivel(self):
        interno, _e = self._comparar(lambda: sin_valvula(_tanque()), ("TQ", "A", "C"))
        self.assertAlmostEqual(interno.nodos["TQ"].carga, 104.0, places=6)

    def test_prv_activa(self):
        """Con la consigna por debajo, la carga de aguas abajo queda en el techo."""
        interno, _e = self._comparar(
            lambda: con_valvula(_tanque(), TipoValvula.PRV, 20.0)
        )
        # B está a 55 m de cota: 55 + 20 = 75
        self.assertAlmostEqual(interno.nodos["B"].carga, 75.0, places=6)

    def test_prv_abierta(self):
        """Con la consigna por encima de lo que llega, no hace nada."""
        interno, _e = self._comparar(
            lambda: con_valvula(_tanque(), TipoValvula.PRV, 60.0)
        )
        self.assertAlmostEqual(
            interno.nodos["B"].carga, interno.nodos["A"].carga, places=6
        )

    def test_pbv(self):
        interno, _e = self._comparar(
            lambda: con_valvula(_reservorio(), TipoValvula.PBV, 8.0)
        )
        self.assertAlmostEqual(
            interno.nodos["A"].carga - interno.nodos["B"].carga, 8.0, places=6
        )

    def test_tcv(self):
        """La consigna es un K: la pérdida sale de la fórmula de siempre."""
        self._comparar(lambda: con_valvula(_reservorio(), TipoValvula.TCV, 5.0))

    def test_la_valvula_guarda_su_perdida_como_local(self):
        red = con_valvula(_reservorio(), TipoValvula.PRV, 20.0)
        solver_mod.resolver(red)
        v = red.tramos["V1"]
        self.assertGreater(v.hf, 0.0)
        self.assertAlmostEqual(v.hf_continua, 0.0, places=9)
        self.assertAlmostEqual(v.hf_local_m, v.hf, places=9)
        self.assertIsNone(v.grad_hidraulico, "una válvula no tiene gradiente")

    def test_los_siete_tipos_producen_un_inp_que_epanet_abre(self):
        """La prueba que faltaba, y por la que se coló el fallo de la GPV.

        Las pruebas de la GPV pasaban solo por el solver interno; nadie llevaba
        el archivo hasta el motor. Con la consigna escrita como número, EPANET
        lo rechazaba entero con «Error 200».
        """
        malos = []
        for tipo in TipoValvula:
            red = con_valvula(
                _reservorio(), tipo, consigna_de(tipo), curva_de(tipo)
            )
            self.assertEqual(red.validar(), [], f"{tipo.value}: no valida")
            sim = self.motor.simular(red)
            if not sim.ok:
                malos.append(f"{tipo.value}: {sim.mensajes[:1]}")
        self.assertEqual(malos, [])

    def test_la_gpv_pierde_lo_que_dice_su_curva(self):
        """A 5 L/s la curva da 3.5 m, y eso es lo que EPANET tiene que quitar."""
        red = con_valvula(_reservorio(), TipoValvula.GPV, 0.0, CURVA_GPV)
        sim = self.motor.simular(red)
        self.assertTrue(sim.ok, sim.mensajes[:1])
        caida = red.nodos["A"].carga - red.nodos["B"].carga
        self.assertAlmostEqual(caida, 3.5, delta=self.TOLERANCIA)

    def test_la_fcv_es_donde_los_dos_motores_se_separan(self):
        """La prueba que justifica el aviso, con los dos números delante.

        No se comprueba que coincidan —no coinciden— sino justo lo contrario:
        que se separan tanto que un resultado sin el aviso sería una trampa.
        """
        interno = con_valvula(_reservorio(), TipoValvula.FCV, 2.0)
        solver_mod.resolver(interno)
        externo = con_valvula(_reservorio(), TipoValvula.FCV, 2.0)
        self.motor.simular(externo)
        i, e = interno.nodos["C"].carga, externo.nodos["C"].carga
        self.assertGreater(
            abs(i - e), 100.0,
            "si los dos motores coincidieran, el aviso de la FCV sobraría",
        )
        self.assertTrue(
            any(p.clave == "fcv_recorta" for p in rev_mod.valvulas(interno))
        )


class TestNombresDeValvula(unittest.TestCase):
    """Los nombres de la traducción de epanet-js, en el orden de EPANET."""

    def test_etiqueta_con_sigla_y_nombre(self):
        self.assertEqual(TipoValvula.PRV.etiqueta, "PRV (Válvula Reductora de Presión)")
        self.assertEqual(TipoValvula.PSV.nombre, "Válvula de Mantenimiento de Presión")
        self.assertEqual(TipoValvula.PBV.nombre, "Válvula Rompedora de Presión")
        self.assertEqual(TipoValvula.TCV.nombre,
                         "Válvula de Regulación por Estrangulamiento")
        self.assertEqual(TipoValvula.PCV.nombre, "Válvula de Control Posicional")

    def test_el_orden_es_el_de_epanet_y_estan_todas(self):
        from agroft_hidraulica.core.red import ORDEN_VALVULAS

        self.assertEqual([t.value for t in ORDEN_VALVULAS],
                         ["PRV", "PSV", "FCV", "PBV", "TCV", "GPV", "PCV"])
        self.assertEqual(set(ORDEN_VALVULAS), set(TipoValvula))


if __name__ == "__main__":
    unittest.main(verbosity=2)
