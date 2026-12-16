"""El motor epyt, probado por su propio camino.

    python3 tests/test_motor_epyt.py

`detectar_motor()` prefiere owa-epanet a epyt, así que en una máquina con los
dos instalados el resto de la suite nunca pasa por epyt. Y epyt es justo el
motor que recomienda el propio plugin al instalar desde el OSGeo4W Shell. Aquí
se fuerza epyt en cada caso, tenga la máquina lo que tenga.

Lo que destaparon estas pruebas en la 0.20.1:

* epyt no lanza excepciones con los errores del toolkit: los emite como
  warnings de Python, y el plugin los tenía apagados. Un INP que EPANET rechaza
  con «Error 200» salía como cálculo correcto, sin un solo mensaje.
* Por la misma razón, ningún aviso de EPANET llegaba al panel.
* Pedirle a epyt la serie hidráulica completa lo obliga a traducir el estado de
  cada tramo a texto, y esa traducción revienta con una FCV que no alcanza a
  dar su caudal.
* El error que nombra al culpable («Error 219: illegal valve connection...»)
  epyt no lo emite como warning: lo imprime en la consola de QGIS, donde nadie
  lo busca. Ahora se recoge y va al panel junto al «Error 200».
* Al abrir el archivo, epyt lee de antemano las propiedades de toda la red, y
  esa lectura revienta cuando la red no tiene ningún nudo: dos depósitos unidos
  por una conducción.
"""

from __future__ import annotations

import os
import sys
import unittest
import warnings
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import epanet as ep_mod          # noqa: E402
from agroft_hidraulica.core.catalogo import Tuberia          # noqa: E402
from agroft_hidraulica.core.red import (                     # noqa: E402
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    TipoValvula,
    Tramo,
)

HAY_EPYT = ep_mod._instalado("epyt")

TUBO = Tuberia(
    material="PVC", clase="C-10", nominal='3"', de_mm=90.0, di_mm=81.4,
    pn_bar=10.0, c_hw=150.0, rug_mm=0.0015,
)
TUBO_MATRIZ = Tuberia(
    material="PVC", clase="C-10", nominal='6"', de_mm=160.0, di_mm=152.0,
    pn_bar=10.0, c_hw=150.0, rug_mm=0.0015,
)

COTA_ALTA, COTA_BAJA, LARGO = 100.0, 60.0, 1000.0


def _solo_epyt():
    """Obliga a `simular()` a usar epyt aunque haya otro motor instalado."""
    return mock.patch.object(
        ep_mod,
        "detectar_motor",
        return_value=ep_mod.MotorInfo(True, "epyt", "forzado por la prueba"),
    )


def red_con_valvula(tipo: TipoValvula, consigna: float) -> Red:
    """R → A → (V1) → B → C, con 5 L/s en la toma final."""
    red = Red(parametros=ParametrosProyecto())
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, 100.0, carga_fija=104.0))
    red.add_nodo(Nodo("A", TipoNodo.UNION, 100, 0, 60.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 200, 0, 55.0))
    red.add_nodo(Nodo("C", TipoNodo.HIDRANTE, 300, 0, 50.0, demanda_m3s=0.005))
    red.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R", "A", 100.0, tuberia=TUBO))
    red.add_tramo(Tramo("T2", TipoTramo.MATRIZ, "B", "C", 100.0, tuberia=TUBO))
    v = Tramo("V1", TipoTramo.VALVULA, "A", "B", 0.0)
    v.valvula = tipo
    v.consigna = consigna
    v.diametro_valvula = 80.0
    red.add_tramo(v)
    return red


def red_dos_depositos(prv_pegada: bool = False) -> Red:
    """Depósito alto → conducción → depósito bajo, sin ningún nudo en medio.

    Con `prv_pegada`, una reguladora colgada del depósito bajo: el archivo que
    EPANET rechaza entero con «Error 200».
    """
    r = Red()
    r.add_nodo(Nodo("R1", TipoNodo.RESERVORIO, 0, 0, cota=COTA_ALTA,
                    carga_fija=COTA_ALTA))
    r.add_nodo(Nodo("R2", TipoNodo.RESERVORIO, LARGO + 10, 0, cota=COTA_BAJA,
                    carga_fija=COTA_BAJA))
    if not prv_pegada:
        r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R1", "R2", LARGO,
                          tuberia=TUBO_MATRIZ))
        return r
    r.add_nodo(Nodo("N1", TipoNodo.UNION, LARGO, 0, cota=COTA_BAJA))
    r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R1", "N1", LARGO, tuberia=TUBO_MATRIZ))
    r.add_tramo(Tramo("V1", TipoTramo.VALVULA, "N1", "R2", 0.0,
                      valvula=TipoValvula.PRV, consigna=15.0, diametro_valvula=152.0))
    return r


def caudal_hazen_williams(hf: float, largo: float, di_m: float, c: float) -> float:
    """Q en m³/s despejado a mano de hf = 10.67·L·Q^1.852 / (C^1.852·D^4.8704)."""
    return (hf * c**1.852 * di_m**4.8704 / (10.67 * largo)) ** (1 / 1.852)


def _largo_en_inp(ruta_inp: str, tramo: str) -> float:
    with open(ruta_inp, encoding="utf-8") as fh:
        for linea in fh:
            partes = linea.split()
            if partes and partes[0] == tramo:
                return float(partes[3])
    raise AssertionError(f"{tramo} no está en el INP")


@unittest.skipUnless(HAY_EPYT, "epyt no está instalado")
class TestLosErroresDeEpytNoSeCallan(unittest.TestCase):

    def test_un_inp_que_epanet_rechaza_no_sale_como_correcto(self):
        with _solo_epyt():
            res = ep_mod.simular(red_dos_depositos(prv_pegada=True))
        self.assertEqual(res.motor, "epyt")
        self.assertFalse(res.ok, "un «Error 200» no puede dar el cálculo por bueno")
        self.assertTrue(any(m.startswith("Error 200") for m in res.mensajes),
                        res.mensajes)

    def test_y_el_error_llega_con_la_pista_del_culpable(self):
        with _solo_epyt():
            res = ep_mod.simular(red_dos_depositos(prv_pegada=True))
        texto = " ".join(res.mensajes).lower()
        self.assertIn("puede que sea esto", texto)
        self.assertIn("v1", texto)

    def test_el_error_concreto_de_epanet_tambien_llega(self):
        """El warning solo trae el «Error 200» genérico; el que nombra la
        válvula (219) epyt lo imprime en la consola, y de ahí se recoge."""
        with _solo_epyt():
            res = ep_mod.simular(red_dos_depositos(prv_pegada=True))
        concretos = [m for m in res.mensajes if m.startswith("Error 219")]
        self.assertEqual(len(concretos), 1, res.mensajes)
        self.assertIn("V1", concretos[0])

    def test_con_error_no_se_escriben_resultados(self):
        red = red_dos_depositos(prv_pegada=True)
        with _solo_epyt():
            ep_mod.simular(red)
        self.assertIsNone(red.tramos["T1"].caudal_m3s)


@unittest.skipUnless(HAY_EPYT, "epyt no está instalado")
class TestLosAvisosDeEpanetLleganAlPanel(unittest.TestCase):

    def test_la_fcv_que_no_da_su_caudal_avisa_y_no_revienta(self):
        red = red_con_valvula(TipoValvula.FCV, 20.0)   # pide 20 L/s, la toma usa 5
        with _solo_epyt():
            res = ep_mod.simular(red)
        self.assertTrue(res.ok, res.mensajes)
        self.assertTrue(
            any(m.startswith("WARNING") and ("valve" in m.lower() or "fcv" in m.lower())
                for m in res.mensajes),
            res.mensajes,
        )
        self.assertAlmostEqual(red.tramos["T2"].caudal_m3s, 0.005, places=6)

    def test_los_mensajes_tienen_la_forma_del_rpt(self):
        """Igual que con owa y el ejecutable: «WARNING: ...» o «Error NNN: ...»."""
        with _solo_epyt():
            res = ep_mod.simular(red_con_valvula(TipoValvula.FCV, 20.0))
        for m in res.mensajes:
            self.assertTrue(m.lower().startswith(("warning", "error")), m)

    def test_una_red_sana_no_trae_mensajes(self):
        with _solo_epyt():
            res = ep_mod.simular(red_con_valvula(TipoValvula.PRV, 20.0))
        self.assertTrue(res.ok, res.mensajes)
        self.assertEqual(res.mensajes, [])

    def test_no_se_toca_el_filtro_de_warnings_de_qgis(self):
        """epyt hace warnings.simplefilter('always') al abrir: eso no puede
        quedarse puesto para todo el proceso de QGIS."""
        antes = list(warnings.filters)
        with _solo_epyt():
            ep_mod.simular(red_con_valvula(TipoValvula.FCV, 20.0))
        self.assertEqual(list(warnings.filters), antes)


@unittest.skipUnless(HAY_EPYT, "epyt no está instalado")
class TestLaRedSinNudos(unittest.TestCase):

    def test_dos_depositos_unidos_dan_el_caudal_de_la_formula(self):
        red = red_dos_depositos()
        # la fórmula de comparación es Hazen-Williams, con la longitud mayorada
        red.parametros.metodo_perdida = "HW"
        red.parametros.incluir_perdidas_locales = True
        with _solo_epyt():
            res = ep_mod.simular(red)
        self.assertTrue(res.ok, res.mensajes)
        largo = _largo_en_inp(res.ruta_inp, "T1")   # lleva la mayoración local
        esperado = caudal_hazen_williams(
            COTA_ALTA - COTA_BAJA, largo, TUBO_MATRIZ.di_m, TUBO_MATRIZ.c_hw
        )
        self.assertAlmostEqual(
            abs(red.tramos["T1"].caudal_m3s), esperado, delta=esperado * 0.005
        )


@unittest.skipUnless(HAY_EPYT, "epyt no está instalado")
class TestEpytNoCierraQgis(unittest.TestCase):

    def test_un_sys_exit_de_epyt_se_convierte_en_fallo_del_calculo(self):
        """epyt llama a sys.exit() si no encuentra el archivo. SystemExit no
        es una Exception: sin atraparlo, se llevaría QGIS por delante."""
        import epyt

        def _sale(*_a, **_k):
            raise SystemExit(1)

        # por el camino de epyt de verdad, no el de su biblioteca directa
        with _solo_epyt(), mock.patch.object(epyt, "epanet", _sale), \
                mock.patch.object(ep_mod, "EPYT_DIRECTO", False):
            res = ep_mod.simular(red_con_valvula(TipoValvula.PRV, 20.0))
        self.assertFalse(res.ok)
        self.assertTrue(any("Fallo del motor epyt" in m for m in res.mensajes),
                        res.mensajes)


@unittest.skipUnless(HAY_EPYT and ep_mod.biblioteca_epyt(), "epyt no está instalado")
class TestBibliotecaDirecta(unittest.TestCase):
    """La biblioteca de epyt por ctypes da lo mismo que epyt, sin importarlo."""

    def _los_dos(self, hacer_red):
        with _solo_epyt():
            directo = hacer_red()
            r1 = ep_mod.simular(directo)
            with mock.patch.object(ep_mod, "EPYT_DIRECTO", False):
                con_epyt = hacer_red()
                r2 = ep_mod.simular(con_epyt)
        return directo, r1, con_epyt, r2

    def test_mismos_resultados(self):
        for hacer in (lambda: red_con_valvula(TipoValvula.PRV, 20.0), red_dos_depositos):
            a, r1, b, r2 = self._los_dos(hacer)
            self.assertTrue(r1.ok and r2.ok, (r1.mensajes, r2.mensajes))
            # epyt devuelve los valores en precisión simple; la biblioteca, en
            # doble: difieren en la sexta cifra (1e-6 m en 43 m)
            for nid, n in a.nodos.items():
                self.assertAlmostEqual(n.presion, b.nodos[nid].presion, places=4)
                self.assertAlmostEqual(n.carga, b.nodos[nid].carga, places=4)
            for tid, t in a.tramos.items():
                self.assertAlmostEqual(t.caudal_m3s, b.tramos[tid].caudal_m3s, places=8)
                if t.velocidad is not None:
                    self.assertAlmostEqual(t.velocidad, b.tramos[tid].velocidad, places=5)

    def test_el_error_llega_igual(self):
        a, r1, _b, r2 = self._los_dos(lambda: red_dos_depositos(prv_pegada=True))
        self.assertFalse(r1.ok)
        self.assertTrue(any("219" in m and "V1" in m for m in r1.mensajes), r1.mensajes)

    def test_no_importa_epyt(self):
        """Lo que se ahorra: importar epyt cuesta 11 s la primera vez en Windows."""
        import subprocess
        import textwrap

        codigo = textwrap.dedent(f"""
            import sys
            sys.path.insert(0, {os.path.dirname(RAIZ)!r})
            sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})
            from unittest import mock
            from agroft_hidraulica.core import epanet as ep
            import test_motor_epyt as t
            with t._solo_epyt():
                r = ep.simular(t.red_con_valvula(t.TipoValvula.PRV, 20.0))
            print(r.ok, "epyt" in sys.modules, "matplotlib" in sys.modules)
        """)
        salida = subprocess.run([sys.executable, "-c", codigo], capture_output=True,
                                text=True, timeout=120)
        self.assertEqual(salida.stdout.split(), ["True", "False", "False"], salida.stderr)


class TestCapturaPorHilo(unittest.TestCase):
    """Con el cálculo en segundo plano, capturar no puede robar lo ajeno."""

    def test_la_consola_de_otro_hilo_no_se_captura(self):
        import io
        import threading

        original = sys.stdout
        destino = io.StringIO()
        sys.stdout = destino
        try:
            with ep_mod._consola_de_este_hilo() as consola:
                print("mio")
                hilo = threading.Thread(target=lambda: print("ajeno"))
                hilo.start()
                hilo.join()
        finally:
            sys.stdout = original
        self.assertEqual("".join(consola.texto).strip(), "mio")
        self.assertIn("ajeno", destino.getvalue())

    def test_los_warnings_ajenos_se_vuelven_a_mostrar(self):
        import warnings

        with warnings.catch_warnings(record=True) as fuera:
            warnings.simplefilter("always")
            with ep_mod._warnings_de_epyt() as propios:
                warnings.warn("de otro complemento")
        self.assertEqual(propios, [])
        self.assertTrue(any("de otro complemento" in str(w.message) for w in fuera))

    @unittest.skipUnless(HAY_EPYT, "epyt no está instalado")
    def test_dos_calculos_a_la_vez_no_se_pisan(self):
        import threading

        resultados = []

        def correr():
            red = red_con_valvula(TipoValvula.PRV, 20.0)
            with _solo_epyt():
                r = ep_mod.simular(red)
            resultados.append((r.ok, red.tramos["T2"].caudal_m3s))

        hilos = [threading.Thread(target=correr) for _ in range(4)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(len(resultados), 4)
        for ok, q in resultados:
            self.assertTrue(ok)
            self.assertAlmostEqual(q, 0.005, places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
