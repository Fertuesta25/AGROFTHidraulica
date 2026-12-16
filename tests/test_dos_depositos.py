"""El caso del manual: flujo por gravedad entre dos depósitos.

    python3 tests/test_dos_depositos.py

Es el ejemplo más viejo de la hidráulica de redes —dos láminas de agua a distinta
cota unidas por una conducción— y es también el que destapa lo que el plugin
daba por supuesto sin decirlo:

* El solver interno **no lo resuelve**, y no por un fallo: acumula consumos de
  las hojas a la fuente, y aquí no hay consumos, el caudal lo impone la
  diferencia de nivel. Devolvía cero en silencio, que es la peor forma de no
  resolver algo. Ahora lo dice.
* Una válvula estaba entrando en las comprobaciones de tubería, así que pedía
  diámetro de catálogo y longitud —dos errores *bloqueantes*— a un elemento que
  en EPANET no tiene ni lo uno ni lo otro. Cualquier red con válvula no se podía
  calcular.
* Una reguladora pegada al depósito hace que EPANET rechace el archivo entero
  con un «Error 200» que no nombra al culpable. Ahora lo nombramos nosotros.

El caudal se comprueba **contra una fórmula escrita aquí a mano**, no contra el
módulo de hidráulica del plugin: si los dos estuvieran equivocados igual, la
prueba no lo notaría.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

# Los dobles se importan por su nombre suelto y NO como
# `agroft_hidraulica.tests.dobles_qgis`: por los dos caminos Python crea dos
# módulos distintos, cada uno con su propio TABLAS_GPKG, y las pruebas del
# catálogo —que lo vacían entre casos— vaciarían una copia mientras las capas
# usan la otra. Falla solo al correr la suite entera, y solo según el orden.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dobles_qgis as D                                      # noqa: E402

D.instalar()
D.instalar_pyqt()

from agroft_hidraulica.core import epanet as ep_mod          # noqa: E402
from agroft_hidraulica.core import revision as rev_mod       # noqa: E402
from agroft_hidraulica.core import solver as solver_mod      # noqa: E402
from agroft_hidraulica.core.catalogo import Tuberia          # noqa: E402
from agroft_hidraulica.core.red import (                     # noqa: E402
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    TipoValvula,
    Tramo,
)

TUB = Tuberia("PVC", "C-10", '6"', 160.0, 152.0, 10.0, 150.0, 0.0015)

#: Los datos del enunciado clásico: 40 m de desnivel y un kilómetro de tubería.
COTA_ALTA = 100.0
COTA_BAJA = 60.0
LARGO = 1000.0


def hazen_williams_caudal(hf: float, largo: float, di_m: float, c: float) -> float:
    """Caudal en m³/s que produce una pérdida `hf`, por Hazen-Williams en SI.

    Escrita aquí a propósito, con la constante 10.67 de la literatura y no la
    del plugin: es la única forma de que la comprobación diga algo. Se despeja Q
    de  hf = 10.67·L·Q^1.852 / (C^1.852·D^4.8704).
    """
    return (hf * c**1.852 * di_m**4.8704 / (10.67 * largo)) ** (1 / 1.852)


def red_dos_depositos(valvula: TipoValvula = None, pegada: bool = False) -> Red:
    """Depósito alto → tubería → (válvula) → depósito bajo.

    Con Hazen-Williams y pérdidas locales, explícitos: las comprobaciones son
    contra la fórmula de Hazen-Williams a mano y la longitud mayorada.
    """
    r = Red()
    r.parametros.metodo_perdida = "HW"
    r.parametros.incluir_perdidas_locales = True
    r.add_nodo(Nodo("R1", TipoNodo.RESERVORIO, 0, 0, cota=COTA_ALTA, carga_fija=COTA_ALTA))
    r.add_nodo(Nodo("R2", TipoNodo.RESERVORIO, LARGO + 10, 0, cota=COTA_BAJA,
                    carga_fija=COTA_BAJA))
    if valvula is None:
        r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R1", "R2", LARGO, tuberia=TUB))
        return r
    if pegada:
        # la válvula toca el depósito: es lo que EPANET no admite
        r.add_nodo(Nodo("N1", TipoNodo.UNION, LARGO, 0, cota=COTA_BAJA))
        r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R1", "N1", LARGO, tuberia=TUB))
        r.add_tramo(Tramo("V1", TipoTramo.VALVULA, "N1", "R2", 0.0, valvula=valvula,
                          consigna=15.0, diametro_valvula=152.0))
        return r
    # con el tramo corto de tubería intercalado, que es la forma correcta
    r.add_nodo(Nodo("N1", TipoNodo.UNION, LARGO - 10, 0, cota=COTA_BAJA))
    r.add_nodo(Nodo("N2", TipoNodo.UNION, LARGO, 0, cota=COTA_BAJA))
    r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R1", "N1", LARGO - 10, tuberia=TUB))
    r.add_tramo(Tramo("V1", TipoTramo.VALVULA, "N1", "N2", 0.0, valvula=valvula,
                      consigna=15.0, diametro_valvula=152.0))
    r.add_tramo(Tramo("T2", TipoTramo.MATRIZ, "N2", "R2", 10.0, tuberia=TUB))
    return r


def hay_motor() -> bool:
    return ep_mod.detectar_motor().disponible


def _fuente_del_plugin() -> str:
    """plugin.py y las acciones de `acciones/`, como un solo texto.

    Las guardias de deriva buscan una línea dentro de un método; desde la 0.21
    el método puede estar en cualquiera de los archivos de `acciones/`.
    """
    import glob

    rutas = [os.path.join(RAIZ, "plugin.py")]
    rutas += sorted(glob.glob(os.path.join(RAIZ, "acciones", "*.py")))
    partes = []
    for ruta in rutas:
        with open(ruta, encoding="utf-8") as fh:
            partes.append(fh.read())
    return "\n".join(partes)


class TestElCaudalPorGravedad(unittest.TestCase):
    """Lo que sí sale, y con qué número se compara."""

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_epanet_da_el_caudal_de_la_formula_a_mano(self):
        red = red_dos_depositos()
        res = ep_mod.simular(red)
        self.assertTrue(res.ok, res.mensajes)

        # el INP lleva la longitud mayorada por accesorios, así que la
        # comprobación tiene que usar esa misma longitud: comparar contra los
        # 1000 m dibujados daría un 5% de diferencia que no es un error
        largo_inp = 0.0
        with open(res.ruta_inp, encoding="utf-8") as fh:
            for linea in fh:
                if linea.strip().startswith("T1 "):
                    largo_inp = float(linea.split()[3])
                    break
        self.assertAlmostEqual(largo_inp, LARGO * 1.10, places=3)

        esperado = hazen_williams_caudal(
            COTA_ALTA - COTA_BAJA, largo_inp, TUB.di_m, TUB.c_hw
        )
        obtenido = abs(red.tramos["T1"].caudal_m3s)
        self.assertAlmostEqual(obtenido, esperado, delta=esperado * 0.005)

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_una_tcv_frena_el_caudal_sin_impedir_el_calculo(self):
        libre = red_dos_depositos()
        ep_mod.simular(libre)
        q_libre = abs(libre.tramos["T1"].caudal_m3s)

        con_valvula = red_dos_depositos(TipoValvula.TCV)
        res = ep_mod.simular(con_valvula)
        self.assertTrue(res.ok, res.mensajes)
        q_frenado = abs(con_valvula.tramos["V1"].caudal_m3s)
        self.assertLess(q_frenado, q_libre)
        self.assertGreater(q_frenado, 0.0)


class TestLoQueElSolverInternoNoResuelve(unittest.TestCase):
    """Devolver cero está bien; devolverlo callado, no."""

    def test_avisa_de_que_dos_fuentes_unidas_no_son_lo_suyo(self):
        red = red_dos_depositos()
        res = solver_mod.resolver(red)
        texto = " ".join(res.mensajes).lower()
        self.assertIn("epanet", texto)
        self.assertIn("fuente", texto)
        self.assertEqual(red.tramos["T1"].caudal_m3s, 0.0)

    def test_avisa_de_que_nadie_consume(self):
        red = red_dos_depositos()
        res = solver_mod.resolver(red)
        self.assertTrue(
            any("consume" in m.lower() for m in res.mensajes), res.mensajes
        )

    def test_la_revision_lo_dice_antes_de_calcular(self):
        claves = {p.clave for p in rev_mod.revisar(red_dos_depositos())}
        self.assertIn("fuentes_unidas", claves)
        self.assertIn("sin_consumo", claves)

    def test_dos_fuentes_separadas_no_son_dos_fuentes_unidas(self):
        """La distinción es el motivo de que el aviso exista: son casos distintos."""
        r = Red()
        for i, cota in enumerate((100.0, 90.0)):
            r.add_nodo(Nodo(f"R{i}", TipoNodo.RESERVORIO, i * 500, 0, cota=cota,
                            carga_fija=cota))
            r.add_nodo(Nodo(f"H{i}", TipoNodo.HIDRANTE, i * 500, 100, cota=cota - 10,
                            demanda_m3s=0.005))
            r.add_tramo(Tramo(f"T{i}", TipoTramo.MATRIZ, f"R{i}", f"H{i}", 100.0,
                              tuberia=TUB))
        claves = {p.clave for p in rev_mod.revisar(r)}
        self.assertIn("varias_fuentes", claves)
        self.assertNotIn("fuentes_unidas", claves)
        self.assertNotIn("sin_consumo", claves)

    def test_una_red_normal_no_recibe_ninguno_de_los_dos_avisos(self):
        r = Red()
        r.add_nodo(Nodo("R1", TipoNodo.RESERVORIO, 0, 0, cota=100.0, carga_fija=100.0))
        r.add_nodo(Nodo("H1", TipoNodo.HIDRANTE, 100, 0, cota=90.0, demanda_m3s=0.01))
        r.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "R1", "H1", 100.0, tuberia=TUB))
        claves = {p.clave for p in rev_mod.revisar(r)}
        self.assertNotIn("fuentes_unidas", claves)
        self.assertNotIn("sin_consumo", claves)
        self.assertNotIn("varias_fuentes", claves)


class TestLaValvulaNoEsUnaTuberia(unittest.TestCase):
    """La regresión de los dos errores inventados.

    Con la válvula entrando en las comprobaciones de tubería, `revisar()`
    devolvía «sin diámetro interior» y «sin longitud» —los dos bloqueantes— para
    una red perfectamente correcta, y el cálculo no arrancaba.
    """

    def test_no_se_le_pide_diametro_de_catalogo_ni_longitud(self):
        red = red_dos_depositos(TipoValvula.TCV)
        problemas = rev_mod.revisar(red)
        culpables = [
            p for p in problemas
            if p.clave in ("sin_diametro", "sin_longitud") and "V1" in p.tramos
        ]
        self.assertEqual(culpables, [], [p.titulo for p in culpables])

    def test_pero_a_la_tuberia_si_se_le_siguen_pidiendo(self):
        """El arreglo no puede haber apagado la comprobación entera."""
        red = red_dos_depositos(TipoValvula.TCV)
        red.tramos["T1"].tuberia = None
        red.tramos["T1"].longitud = 0.0
        claves = {p.clave for p in rev_mod.revisar(red)}
        self.assertIn("sin_diametro", claves)
        self.assertIn("sin_longitud", claves)


class TestLaReguladoraPegadaAlDeposito(unittest.TestCase):
    """El «Error 200» que no dice de quién es."""

    def test_la_revision_la_senala_y_deja_ir_al_tramo(self):
        red = red_dos_depositos(TipoValvula.PRV, pegada=True)
        pegadas = [p for p in rev_mod.revisar(red) if p.clave == "valvula_pegada"]
        self.assertEqual(len(pegadas), 1)
        self.assertTrue(pegadas[0].bloquea)
        self.assertEqual(pegadas[0].tramos, ["V1"])

    def test_con_el_tramo_intercalado_ya_no_se_queja(self):
        red = red_dos_depositos(TipoValvula.PRV, pegada=False)
        claves = {p.clave for p in rev_mod.revisar(red)}
        self.assertNotIn("valvula_pegada", claves)

    def test_la_tcv_pegada_no_se_senala_porque_epanet_si_la_admite(self):
        """La prohibición es solo de las reguladoras, y se comprueba contra el motor."""
        red = red_dos_depositos(TipoValvula.TCV, pegada=True)
        claves = {p.clave for p in rev_mod.revisar(red)}
        self.assertNotIn("valvula_pegada", claves)

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_epanet_rechaza_la_prv_pegada_y_acepta_la_tcv_pegada(self):
        mala = ep_mod.simular(red_dos_depositos(TipoValvula.PRV, pegada=True))
        self.assertFalse(mala.ok)
        buena = ep_mod.simular(red_dos_depositos(TipoValvula.TCV, pegada=True))
        self.assertTrue(buena.ok, buena.mensajes)

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_el_error_del_motor_llega_acompanado_de_la_pista(self):
        res = ep_mod.simular(red_dos_depositos(TipoValvula.PRV, pegada=True))
        self.assertFalse(res.ok)
        texto = " ".join(res.mensajes).lower()
        self.assertIn("puede que sea esto", texto)
        self.assertIn("v1", texto)

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_una_red_que_corre_bien_no_recibe_pistas(self):
        res = ep_mod.simular(red_dos_depositos())
        self.assertTrue(res.ok, res.mensajes)
        self.assertFalse(any("puede que sea esto" in m.lower() for m in res.mensajes))


class TestLaLongitudMayoradaSeExplicaEnElArchivo(unittest.TestCase):
    """Que el INP no lleve la longitud del dibujo tiene que estar escrito en él."""

    def test_el_inp_dice_que_la_longitud_va_mayorada(self):
        from agroft_hidraulica.core import inp as inp_mod
        import tempfile

        ruta = os.path.join(tempfile.mkdtemp(prefix="agroft_dos_dep_"), "red.inp")
        inp_mod.escribir_inp(red_dos_depositos(), ruta)
        with open(ruta, encoding="utf-8") as fh:
            texto = fh.read()
        self.assertIn("longitud equivalente por accesorios", texto)
        self.assertIn("10%", texto)

    def test_sin_mayoracion_no_lo_dice_y_la_longitud_es_la_del_dibujo(self):
        from agroft_hidraulica.core import inp as inp_mod
        import tempfile

        red = red_dos_depositos()
        red.parametros.incluir_perdidas_locales = False
        ruta = os.path.join(tempfile.mkdtemp(prefix="agroft_dos_dep_"), "red.inp")
        inp_mod.escribir_inp(red, ruta)
        with open(ruta, encoding="utf-8") as fh:
            texto = fh.read()
        self.assertNotIn("longitud equivalente por accesorios", texto)
        linea = [x for x in texto.splitlines() if x.strip().startswith("T1 ")][0]
        self.assertAlmostEqual(float(linea.split()[3]), LARGO, places=3)


class TestLaPresionMinimaDelPerfil(unittest.TestCase):
    """El reservorio no puede ser el punto de menor presión.

    En una fuente la presión es cero por definición —el agua está en su
    superficie libre—, no porque falte carga. Poniéndola en el saco, el pie del
    perfil decía siempre «presión mínima 0.00 m en R1» y tapaba el dato que se
    va a mirar: cuánta presión queda en el punto peor servido de la ruta.
    """

    def ruta_con_presiones(self):
        red = red_dos_depositos()
        red.nodos["R1"].carga, red.nodos["R1"].presion = 140.0, 0.0
        red.add_nodo(Nodo("H1", TipoNodo.HIDRANTE, 500, 0, cota=90.0, demanda_m3s=0.01))
        red.add_tramo(Tramo("T2", TipoTramo.MATRIZ, "R1", "H1", 500.0, tuberia=TUB))
        red.nodos["H1"].carga, red.nodos["H1"].presion = 128.0, 38.0
        from agroft_hidraulica.core import perfil as perfil_mod

        return perfil_mod.perfil_de_ruta(red, ["T2"], "R1")

    def test_el_minimo_es_el_hidrante_y_no_el_reservorio(self):
        p = self.ruta_con_presiones()
        self.assertEqual(p.presion_minima.nodo, "H1")
        self.assertAlmostEqual(p.presion_minima.presion, 38.0, places=6)

    def test_la_fuente_queda_marcada_como_tal(self):
        p = self.ruta_con_presiones()
        marcas = {punto.nodo: punto.fuente for punto in p.puntos}
        self.assertTrue(marcas["R1"])
        self.assertFalse(marcas["H1"])

    def test_si_solo_hay_fuentes_se_dice_lo_que_hay(self):
        """Callar del todo sería peor que dar el cero de la fuente."""
        from agroft_hidraulica.core import perfil as perfil_mod

        red = red_dos_depositos()
        for nid, carga in (("R1", 100.0), ("R2", 60.0)):
            red.nodos[nid].carga = carga
            red.nodos[nid].presion = 0.0
        p = perfil_mod.perfil_de_ruta(red, ["T1"], "R1")
        self.assertIsNotNone(p.presion_minima)
        self.assertEqual(p.presion_minima.presion, 0.0)


class TestLaValvulaNoSumaMetros(unittest.TestCase):
    """La válvula se dibuja con dos clics, y de ahí le queda una longitud.

    Es geometría, no tubería: en EPANET la válvula es un punto y en el metrado
    no existe. El resumen la sumaba en «Longitud total» y el metrado no, así que
    los dos números del mismo panel no cuadraban y ninguno de los dos estaba
    claramente mal — que es la peor forma de estar mal.
    """

    def red_con_valvula_larga(self) -> Red:
        red = red_dos_depositos(TipoValvula.TCV, pegada=True)
        red.tramos["V1"].longitud = 169.2      # lo que mide el trazo en pantalla
        return red

    def test_el_resumen_no_cuenta_los_metros_de_la_valvula(self):
        from agroft_hidraulica.gis import resultados as res_mod

        red = self.red_con_valvula_larga()
        html = res_mod.resumen_html(red)
        self.assertIn("Longitud de tuberías", html)
        self.assertIn(f"{LARGO:.1f} m", html)
        self.assertNotIn("2169.2 m", html)

    def test_el_resumen_dice_cuantas_hay_para_que_no_parezca_un_olvido(self):
        from agroft_hidraulica.gis import resultados as res_mod

        html = res_mod.resumen_html(self.red_con_valvula_larga())
        self.assertIn("Bombas y válvulas", html)

    def test_la_longitud_del_resumen_cuadra_con_el_metrado(self):
        red = self.red_con_valvula_larga()
        self.assertAlmostEqual(
            sum(t.longitud for t in red.tuberias()),
            sum(red.resumen_longitudes().values()),
            places=6,
        )

    def test_el_perfil_no_avanza_a_lo_largo_de_la_valvula(self):
        from agroft_hidraulica.core import perfil as perfil_mod

        red = self.red_con_valvula_larga()
        for nodo in red.nodos.values():
            nodo.carga = nodo.cota + 10.0
        p = perfil_mod.perfil_de_ruta(red, ["T1", "V1"], "R1")
        tramo_valvula = [t for t in p.tramos if t.id == "V1"][0]
        self.assertAlmostEqual(tramo_valvula.s_fin - tramo_valvula.s_ini, 0.0, places=6)


class TestElPerfilEncuentraLosResultados(unittest.TestCase):
    """«La red todavía no tiene resultados» después de calcular con EPANET.

    El perfil reconstruye la red desde las capas, y `construir_red` lee el
    *modelo* —cotas, diámetros, emisores— pero no los resultados, que los
    escribe el cálculo. Así que el perfil salía siempre sin línea piezométrica,
    con un aviso que además culpaba al usuario de no haber calculado.
    """

    def capas_con(self, red: Red):
        from dobles_qgis import CAMPOS_NODOS, CAMPOS_TRAMOS, Capa, Feature, Geometria, PuntoXY

        capa_n = Capa(CAMPOS_NODOS, "red_nodos")
        for n in red.nodos.values():
            f = Feature(capa_n.fields())
            f["id"] = n.id
            f.setGeometry(Geometria.fromPointXY(PuntoXY(n.x, n.y)))
            capa_n.dataProvider().addFeatures([f])
        capa_t = Capa(CAMPOS_TRAMOS, "red_tramos")
        for t in red.tramos.values():
            f = Feature(capa_t.fields())
            f["id"] = t.id
            f.setGeometry(Geometria.fromPolylineXY([PuntoXY(0, 0), PuntoXY(1, 0)]))
            capa_t.dataProvider().addFeatures([f])
        return capa_n, capa_t

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_los_resultados_vuelven_de_la_capa_al_modelo(self):
        from agroft_hidraulica.gis import resultados as res_mod

        calculada = red_dos_depositos()
        self.assertTrue(ep_mod.simular(calculada).ok)
        capa_n, capa_t = self.capas_con(calculada)
        res_mod.volcar_resultados(capa_n, capa_t, calculada)

        # el modelo recién leído de las capas, tal como lo devuelve el
        # constructor: sin un solo resultado dentro
        limpia = red_dos_depositos()
        self.assertTrue(all(n.carga is None for n in limpia.nodos.values()))

        cuantos = res_mod.leer_resultados(capa_n, capa_t, limpia)
        self.assertEqual(cuantos, len(limpia.nodos))
        for nid, n in limpia.nodos.items():
            self.assertAlmostEqual(n.carga, calculada.nodos[nid].carga, places=2)
        self.assertAlmostEqual(
            limpia.tramos["T1"].caudal_m3s, calculada.tramos["T1"].caudal_m3s, places=6
        )

    @unittest.skipUnless(hay_motor(), "sin motor EPANET instalado")
    def test_y_entonces_el_perfil_si_dibuja_la_piezometrica(self):
        from agroft_hidraulica.core import perfil as perfil_mod
        from agroft_hidraulica.gis import resultados as res_mod

        calculada = red_dos_depositos()
        ep_mod.simular(calculada)
        capa_n, capa_t = self.capas_con(calculada)
        res_mod.volcar_resultados(capa_n, capa_t, calculada)

        limpia = red_dos_depositos()
        sin_leer = perfil_mod.perfil_de_ruta(limpia, ["T1"], "R1")
        self.assertFalse(sin_leer.con_resultados)

        res_mod.leer_resultados(capa_n, capa_t, limpia)
        con_leer = perfil_mod.perfil_de_ruta(limpia, ["T1"], "R1")
        self.assertTrue(con_leer.con_resultados)
        self.assertFalse(
            any("todavía no tiene resultados" in a for a in con_leer.avisos)
        )

    def test_un_nodo_sin_calcular_no_se_inventa_un_cero(self):
        """Un campo vacío tiene que quedar en None, no en 0.0: 0 m es una presión."""
        from agroft_hidraulica.gis import resultados as res_mod

        red = red_dos_depositos()
        capa_n, capa_t = self.capas_con(red)
        limpia = red_dos_depositos()
        self.assertEqual(res_mod.leer_resultados(capa_n, capa_t, limpia), 0)
        self.assertTrue(all(n.carga is None for n in limpia.nodos.values()))
        self.assertTrue(all(n.presion is None for n in limpia.nodos.values()))

    def test_el_perfil_del_plugin_los_pide(self):
        """Guardia de deriva: el arreglo vive en plugin.py, que aquí no se ejecuta.

        La función que atiende el clic reconstruye la red y tiene que traerse
        los resultados antes de armar el perfil. Si alguien quita esa línea, las
        pruebas de arriba siguen pasando y el usuario vuelve a ver el aviso.
        """
        texto = _fuente_del_plugin()
        cuerpo = texto.split("def _al_señalar_perfil")[1].split("\n    def ")[0]
        self.assertIn("leer_resultados", cuerpo)


if __name__ == "__main__":
    unittest.main(verbosity=2)
