"""Autoensamblado: se activa al dibujar y se devuelve el proyecto como estaba.

Sustituye `QgsSnappingConfig`, `QgsTolerance` y `QgsProject` por dobles que
imitan la parte de la API que usa el plugin, incluidas las dos trampas que ya
costaron una versión:

* `QgsSnappingConfig` **no expone constructor de copia a Python**. Intentar
  `QgsSnappingConfig(otra)` lanza TypeError, y si esa excepción se traga, el
  autoensamblado no se activa y no se entera nadie. `snappingConfig()` ya
  devuelve por valor, así que la copia se pide llamándolo otra vez.
* `IndividualLayerSettings` tiene un constructor de cuatro argumentos obsoleto
  que toma el enumerado antiguo: pedir vértice+segmento (1|2 = 3) por esa vía
  se interpreta como «solo segmento» y los nodos dejan de engancharse.

    python3 tests/test_enganche.py
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                       # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
    Feature,
    Geometria,
    PuntoXY,
    instalar,
    instalar_pyqt,
    poligono,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo             # noqa: E402
from agroft_hidraulica.gis import enganche as enganche_mod      # noqa: E402


# ---------------------------------------------------------------------------
# Dobles de la API de autoensamblado de QGIS
# ---------------------------------------------------------------------------


class AjusteCapa:
    """`QgsSnappingConfig.IndividualLayerSettings` con sus dos constructores.

    El de cuatro argumentos está obsoleto y toma el enumerado antiguo, donde 3
    significa «solo segmento»: pedirlo por error deja los nodos sin enganche.
    """

    def __init__(self, *args):
        self.obsoleto = False
        if len(args) == 6:
            self.habilitado, self.tipos, self.tolerancia, self.unidades = args[:4]
        elif len(args) == 4:
            self.habilitado, self.tipos, self.tolerancia, self.unidades = args
            self.obsoleto = True
        elif not args:
            self.habilitado, self.tipos, self.tolerancia, self.unidades = False, 0, 0.0, None
        else:
            raise TypeError("IndividualLayerSettings(): firma no válida")

    def enabled(self):
        return self.habilitado

    def setEnabled(self, v):
        self.habilitado = v

    def __repr__(self):
        return f"Ajuste({self.habilitado}, tipos={self.tipos}, tol={self.tolerancia})"


class ConfigFalsa:
    """`QgsSnappingConfig`. Como el original, **sin constructor de copia**."""

    AdvancedConfiguration = "avanzado"
    AllLayers = "todas"
    ActiveLayer = "activa"
    VertexFlag = 1
    SegmentFlag = 2
    VertexAndSegment = 2
    IndividualLayerSettings = AjusteCapa

    def __init__(self, proyecto=None):
        if isinstance(proyecto, ConfigFalsa):
            raise TypeError(
                "QgsSnappingConfig(): argument 1 has unexpected type 'QgsSnappingConfig'"
            )
        self.habilitado = False
        self.modo = ConfigFalsa.AllLayers
        self.tolerancia = 0.0
        self.unidades = None
        self.tipos = None
        self.por_capa = {}

    def copia(self):
        """Lo que hace QGIS al devolver la configuración por valor."""
        otra = type(self)()
        otra.habilitado = self.habilitado
        otra.modo = self.modo
        otra.tolerancia = self.tolerancia
        otra.unidades = self.unidades
        otra.tipos = self.tipos
        otra.por_capa = dict(self.por_capa)
        return otra

    # -- setters
    def setEnabled(self, v):
        self.habilitado = v

    def setMode(self, v):
        self.modo = v

    def setTolerance(self, v):
        self.tolerancia = v

    def setUnits(self, v):
        self.unidades = v

    def setTypeFlag(self, v):
        self.tipos = v

    def setIndividualLayerSettings(self, capa, ajuste):
        self.por_capa[capa.id()] = ajuste

    # -- getters
    def enabled(self):
        return self.habilitado

    def mode(self):
        return self.modo

    def tolerance(self):
        return self.tolerancia

    def units(self):
        return self.unidades

    def typeFlag(self):
        return self.tipos

    def individualLayerSettings(self, capa=None):
        if capa is None:
            return {c: a for c, a in _CAPAS_POR_AJUSTE(self)}
        return self.por_capa.get(capa.id())


def _CAPAS_POR_AJUSTE(config):
    # como QGIS: el puntero a la capa del proyecto si sigue en él
    capas = ProyectoFalso.instance().capas
    for cid, ajuste in config.por_capa.items():
        yield capas.get(cid) or CapaFalsa(cid), ajuste


class ToleranciaFalsa:
    Pixels = "px"


class CrsFalso:
    def __init__(self, valido=True):
        self._valido = valido

    def isValid(self):
        return self._valido


class CapaFalsa:
    """Como una capa de QGIS en lo que el enganche mira: id, validez y CRS."""

    def __init__(self, nombre, valida=True, crs_valido=True):
        self._nombre = nombre
        self._valida = valida
        self._crs = CrsFalso(crs_valido)

    def id(self):
        return self._nombre

    def name(self):
        return self._nombre

    def isValid(self):
        return self._valida

    def crs(self):
        return self._crs


class ProyectoFalso:
    _inst = None

    def __init__(self):
        self.config = ConfigFalsa()
        self.capas = {}
        self.escrituras = 0

    @classmethod
    def instance(cls):
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    @classmethod
    def reiniciar(cls):
        cls._inst = cls()
        return cls._inst

    def snappingConfig(self):
        return self.config.copia()      # QGIS la devuelve por valor

    def setSnappingConfig(self, config):
        self.config = config.copia()
        self.escrituras += 1

    def mapLayers(self):
        return dict(self.capas)

    def mapLayer(self, identificador):
        """Como QgsProject: None si la capa ya no está registrada."""
        return self.capas.get(identificador)


def _punto(capa, nid, x, y):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"] = nid
    capa.dataProvider().addFeatures([f])
    return f


def _linea(capa, tid, pts):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"] = tid
    capa.dataProvider().addFeatures([f])
    return f


class TestGeometriaDelEnganche(unittest.TestCase):
    def test_proyeccion_dentro_del_segmento(self):
        q, d = geo.proyectar_en_segmento((5.0, 3.0), (0.0, 0.0), (10.0, 0.0))
        self.assertEqual(q, (5.0, 0.0))
        self.assertAlmostEqual(d, 3.0)

    def test_proyeccion_se_queda_en_el_extremo(self):
        q, d = geo.proyectar_en_segmento((-4.0, 0.0), (0.0, 0.0), (10.0, 0.0))
        self.assertEqual(q, (0.0, 0.0))
        self.assertAlmostEqual(d, 4.0)

    def test_vertice_y_segmento_se_calculan_por_separado(self):
        """Un vértice está sobre el segmento: por distancia el segmento gana.

        Por eso van en funciones distintas y la preferencia la decide quien
        llama. Comparándolas por distancia, el enganche a nodo no se aplicaría
        nunca.
        """
        linea = [(0.0, 0.0), (10.0, 0.0)]
        v, dv = geo.vertice_mas_cercano(linea, (0.2, 0.1))
        s, ds = geo.punto_mas_cercano_en(linea, (0.2, 0.1))
        self.assertEqual(v, (0.0, 0.0))
        self.assertEqual(s, (0.2, 0.0))
        self.assertLess(ds, dv)

    def test_el_punto_mas_cercano_cae_sobre_el_segmento(self):
        q, d = geo.punto_mas_cercano_en([(0.0, 0.0), (10.0, 0.0)], (5.0, 0.4))
        self.assertEqual(q, (5.0, 0.0))
        self.assertAlmostEqual(d, 0.4)


class TestEngancheLocal(unittest.TestCase):
    """El enganche propio del plugin, el que no depende de la configuración."""

    def setUp(self):
        self.nodos = Capa(CAMPOS_NODOS, "red_nodos")
        self.tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        _punto(self.nodos, "N1", 0.0, 0.0)
        _punto(self.nodos, "N2", 10.0, 0.0)
        _linea(self.tramos, "T1", [(0.0, 0.0), (10.0, 0.0)])
        self.local = enganche_mod.EngancheLocal()
        self.local.refrescar([self.nodos, self.tramos])

    def test_lee_puntos_y_lineas(self):
        self.assertEqual(len(self.local.puntos), 2)
        self.assertEqual(len(self.local.lineas), 1)
        self.assertFalse(self.local.vacio)

    def test_engancha_al_nodo_mas_cercano(self):
        c = self.local.enganchar(0.3, 0.2, 1.0)
        self.assertIsNotNone(c)
        self.assertEqual(c.punto, (0.0, 0.0))
        self.assertTrue(c.vertice)
        self.assertEqual(c.capa, "red_nodos")

    def test_fuera_de_tolerancia_no_engancha(self):
        self.assertIsNone(self.local.enganchar(0.3, 0.2, 0.1))
        self.assertIsNone(self.local.enganchar(50.0, 50.0, 5.0))

    def test_el_vertice_gana_al_segmento_aunque_este_mas_lejos(self):
        """Pegarse al nodo conecta la red; pegarse al segmento solo la toca."""
        c = self.local.enganchar(0.8, 0.05, 2.0)
        self.assertEqual(c.punto, (0.0, 0.0))
        self.assertTrue(c.vertice)

    def test_en_medio_del_tramo_engancha_al_segmento(self):
        c = self.local.enganchar(5.0, 0.3, 1.0)
        self.assertFalse(c.vertice)
        self.assertEqual(c.punto, (5.0, 0.0))
        self.assertEqual(c.capa, "red_tramos")

    # --- cruces --------------------------------------------------------

    def _cruzado(self):
        """Un segundo tramo que cruza al primero en (6, 0)."""
        _linea(self.tramos, "T2", [(6.0, -5.0), (6.0, 5.0)])
        local = enganche_mod.EngancheLocal()
        local.refrescar([self.nodos, self.tramos])
        return local

    def test_engancha_al_cruce_de_dos_tuberias(self):
        """Donde dos líneas se pisan hace falta un nodo, y ahí no hay ninguno."""
        c = self._cruzado().enganchar(6.3, 0.4, 1.0)
        self.assertEqual(c.clase, "cruce")
        self.assertAlmostEqual(c.punto[0], 6.0, places=9)
        self.assertAlmostEqual(c.punto[1], 0.0, places=9)

    def test_el_cruce_gana_al_segmento(self):
        """Sobre el segmento cae cualquier punto; el cruce es uno concreto."""
        c = self._cruzado().enganchar(6.4, 0.1, 1.0)
        self.assertEqual(c.clase, "cruce")

    def test_el_vertice_gana_al_cruce(self):
        """Un vértice lo dibujó alguien; un cruce solo es donde se pisan."""
        _linea(self.tramos, "T3", [(0.4, -5.0), (0.4, 5.0)])
        local = enganche_mod.EngancheLocal()
        local.refrescar([self.nodos, self.tramos])
        c = local.enganchar(0.45, 0.1, 2.0)
        self.assertEqual(c.clase, "vertice")
        self.assertEqual(c.punto, (0.0, 0.0))

    def test_un_cruce_lejano_no_se_ofrece(self):
        """A cuatro metros del cruce manda la línea que hay bajo el cursor."""
        c = self._cruzado().enganchar(6.0, 4.0, 0.5)
        self.assertEqual(c.clase, "segmento")
        self.assertAlmostEqual(c.punto[1], 4.0, places=9)

    def test_solo_se_cruzan_las_lineas_proximas_al_cursor(self):
        """Cruzarlas todas con todas sería cuadrático y el mapa se atascaría.

        No hace falta: si el cruce ha de caer dentro de la tolerancia, las dos
        líneas pasan por él y por tanto las dos están dentro de la tolerancia.
        """
        local = self._cruzado()
        cerca = [(n, l) for n, l in local.lineas if l[0][1] > -100]
        self.assertEqual(len(local._cruces(cerca, (6.0, 0.0), 1.0)), 1)
        self.assertEqual(local._cruces([], (6.0, 0.0), 1.0), [])

    def test_dos_tuberias_paralelas_no_inventan_un_cruce(self):
        _linea(self.tramos, "T2", [(0.0, 0.5), (10.0, 0.5)])
        local = enganche_mod.EngancheLocal()
        local.refrescar([self.tramos])
        c = local.enganchar(5.0, 0.25, 1.0)
        self.assertNotEqual(c.clase, "cruce")

    def test_engancha_al_lindero_de_un_sector(self):
        sectores = Capa(["id"], "riego_sectores")
        f = Feature(sectores.fields())
        f.setGeometry(poligono([(0, 0), (100, 0), (100, 100), (0, 100)]))
        f["id"] = "S1"
        sectores.dataProvider().addFeatures([f])
        local = enganche_mod.EngancheLocal()
        local.refrescar([sectores])
        c = local.enganchar(50.0, 0.4, 1.0)
        self.assertIsNotNone(c)
        self.assertEqual(c.punto, (50.0, 0.0))
        self.assertEqual(c.capa, "riego_sectores")
        esquina = local.enganchar(99.6, 0.3, 1.0)
        self.assertEqual(esquina.punto, (100.0, 0.0))
        self.assertTrue(esquina.vertice)

    def test_sin_capas_no_engancha_pero_no_falla(self):
        vacio = enganche_mod.EngancheLocal()
        self.assertTrue(vacio.vacio)
        self.assertIsNone(vacio.enganchar(0.0, 0.0, 10.0))

    def test_refrescar_recoge_lo_dibujado_despues(self):
        _punto(self.nodos, "N3", 40.0, 40.0)
        self.assertIsNone(self.local.enganchar(40.1, 40.0, 1.0))
        self.local.refrescar([self.nodos, self.tramos])
        self.assertIsNotNone(self.local.enganchar(40.1, 40.0, 1.0))


class TestEnganche(unittest.TestCase):
    def setUp(self):
        self.originales = (
            enganche_mod.QgsSnappingConfig,
            enganche_mod.QgsTolerance,
            enganche_mod.QgsProject,
            enganche_mod.QgsVectorLayer,
        )
        enganche_mod.QgsSnappingConfig = ConfigFalsa
        enganche_mod.QgsTolerance = ToleranciaFalsa
        enganche_mod.QgsProject = ProyectoFalso
        enganche_mod.QgsVectorLayer = CapaFalsa
        self.proyecto = ProyectoFalso.reiniciar()
        self.nodos = CapaFalsa("red_nodos")
        self.tramos = CapaFalsa("red_tramos")
        self.ajena = CapaFalsa("catastro")
        self.proyecto.capas = {
            c.id(): c for c in (self.nodos, self.tramos, self.ajena)
        }
        self.enganche = enganche_mod.Enganche()

    def tearDown(self):
        (
            enganche_mod.QgsSnappingConfig,
            enganche_mod.QgsTolerance,
            enganche_mod.QgsProject,
            enganche_mod.QgsVectorLayer,
        ) = self.originales

    # ------------------------------------------------------------------

    def test_activa_el_enganche_sobre_las_capas_del_plugin(self):
        avisos = self.enganche.activar([self.nodos, self.tramos], tolerancia=15.0)
        self.assertEqual(avisos, [])
        cfg = self.proyecto.config
        self.assertTrue(cfg.habilitado)
        self.assertEqual(cfg.modo, ConfigFalsa.AdvancedConfiguration)
        self.assertEqual(cfg.tolerancia, 15.0)
        self.assertEqual(cfg.unidades, ToleranciaFalsa.Pixels)
        self.assertEqual(cfg.tipos, ConfigFalsa.VertexFlag | ConfigFalsa.SegmentFlag)
        for capa in (self.nodos, self.tramos):
            self.assertTrue(cfg.por_capa[capa.id()].habilitado)
            self.assertEqual(cfg.por_capa[capa.id()].tolerancia, 15.0)

    def test_no_engancha_a_las_capas_ajenas(self):
        """Quedarse pegado a las curvas de nivel es peor que no tener enganche."""
        self.enganche.activar([self.nodos, self.tramos])
        self.assertFalse(self.proyecto.config.por_capa["catastro"].habilitado)

    def test_puede_pedirse_el_enganche_a_todo_el_proyecto(self):
        self.enganche.activar([self.nodos, self.tramos], todas_las_capas=True)
        self.assertTrue(self.proyecto.config.por_capa["catastro"].habilitado)

    # --- capas que ya no están: el fallo que cerraba QGIS ----------------

    def test_no_registra_una_capa_que_no_esta_en_el_proyecto(self):
        """Registrarla deja al proyecto con un puntero suelto y QGIS se cierra.

        La traza del cierre era QgsSnappingUtils::prepareIndex →
        QgsPointLocator → QgsCoordinateTransform → operator== sobre un CRS que
        ya no existía.
        """
        fantasma = CapaFalsa("borrada")          # no está en proyecto.capas
        avisos = self.enganche.activar([self.nodos, fantasma])
        self.assertNotIn("borrada", self.proyecto.config.por_capa)
        self.assertIn("red_nodos", self.proyecto.config.por_capa)
        self.assertEqual(avisos, [])

    def test_no_registra_una_capa_invalida(self):
        rota = CapaFalsa("rota", valida=False)
        self.proyecto.capas[rota.id()] = rota
        self.enganche.activar([self.nodos, rota])
        self.assertNotIn("rota", self.proyecto.config.por_capa)

    def test_no_registra_una_capa_sin_crs(self):
        """El índice se construye transformando la extensión: sin CRS, se cae."""
        sin_crs = CapaFalsa("sin_crs", crs_valido=False)
        self.proyecto.capas[sin_crs.id()] = sin_crs
        self.enganche.activar([self.nodos, sin_crs])
        self.assertNotIn("sin_crs", self.proyecto.config.por_capa)

    def test_tampoco_toca_las_capas_ajenas_que_ya_no_estan(self):
        """El barrido de «apagar las demás» tiene el mismo peligro."""
        self.proyecto.capas["fantasma"] = CapaFalsa("fantasma", valida=False)
        self.enganche.activar([self.nodos, self.tramos])
        self.assertNotIn("fantasma", self.proyecto.config.por_capa)

    def test_si_ninguna_capa_sirve_lo_dice_y_no_escribe(self):
        antes = self.proyecto.escrituras
        avisos = self.enganche.activar([CapaFalsa("a"), CapaFalsa("b")])
        self.assertEqual(self.proyecto.escrituras, antes)
        self.assertTrue(any("propio enganche" in a for a in avisos), avisos)

    def test_restaurar_apaga_las_capas_que_desaparecieron(self):
        """La configuración guardada puede llevar capas que ya no existen."""
        self.enganche.activar([self.nodos, self.tramos])
        del self.proyecto.capas["red_tramos"]
        self.enganche.restaurar()
        ajuste = self.proyecto.config.por_capa.get("red_tramos")
        if ajuste is not None:
            self.assertFalse(ajuste.habilitado, "se devolvió una capa fantasma activa")

    def test_utilizable_rechaza_lo_que_no_sirve(self):
        self.assertTrue(enganche_mod.utilizable(self.nodos))
        self.assertFalse(enganche_mod.utilizable(None))
        self.assertFalse(enganche_mod.utilizable(CapaFalsa("suelta")))
        rota = CapaFalsa("rota", valida=False)
        self.proyecto.capas[rota.id()] = rota
        self.assertFalse(enganche_mod.utilizable(rota))

    def test_no_usa_el_constructor_de_copia(self):
        """`QgsSnappingConfig(otra)` no existe en Python: era el fallo de 0.3.1.

        El doble lo rechaza igual que PyQGIS. Si el código volviera a copiar así,
        la excepción se convertiría en un aviso y el enganche no se activaría.
        """
        with self.assertRaises(TypeError):
            ConfigFalsa(ConfigFalsa())
        avisos = self.enganche.activar([self.nodos, self.tramos])
        self.assertEqual(avisos, [], "el enganche no llegó a aplicarse")
        self.assertTrue(self.proyecto.config.habilitado)

    def test_no_modifica_la_configuracion_que_guardo_para_restaurar(self):
        antes = self.proyecto.config
        self.enganche.activar([self.nodos])
        self.assertIsNot(self.proyecto.config, antes)
        self.assertFalse(antes.habilitado, "se modificó la configuración original")

    def test_usa_la_firma_vigente_de_seis_argumentos(self):
        """Con la firma obsoleta, 1|2 se leería como «solo segmento»."""
        self.enganche.activar([self.nodos])
        ajuste = self.proyecto.config.por_capa["red_nodos"]
        self.assertFalse(ajuste.obsoleto, "se usó el constructor obsoleto")
        self.assertEqual(ajuste.tipos, ConfigFalsa.VertexFlag | ConfigFalsa.SegmentFlag)

    def test_si_el_modo_por_capa_no_surte_efecto_recurre_a_todas_las_capas(self):
        class SinModoPorCapa(ConfigFalsa):
            def setMode(self, v):        # se queda donde estaba
                if v != ConfigFalsa.AdvancedConfiguration:
                    self.modo = v

        enganche_mod.QgsSnappingConfig = SinModoPorCapa
        self.proyecto.config = SinModoPorCapa()
        avisos = self.enganche.activar([self.nodos])
        self.assertTrue(self.proyecto.config.habilitado)
        self.assertEqual(self.proyecto.config.modo, ConfigFalsa.AllLayers)
        self.assertTrue(avisos)
        self.assertIn("todas las capas", avisos[0])

    def test_estado_describe_lo_que_hay_en_el_proyecto(self):
        self.enganche.activar([self.nodos, self.tramos])
        texto = self.enganche.estado()
        self.assertIn("activado", texto)
        self.assertIn("AdvancedConfiguration", texto)
        self.assertIn("red_nodos", texto)

    def test_restaurar_devuelve_exactamente_lo_que_habia(self):
        self.proyecto.config.habilitado = False
        self.proyecto.config.tolerancia = 3.0
        self.proyecto.config.por_capa["catastro"] = AjusteCapa(True, 1, 3.0, "px")

        self.enganche.activar([self.nodos, self.tramos])
        self.assertTrue(self.proyecto.config.habilitado)

        self.enganche.restaurar()
        cfg = self.proyecto.config
        self.assertFalse(cfg.habilitado)
        self.assertEqual(cfg.tolerancia, 3.0)
        self.assertTrue(cfg.por_capa["catastro"].habilitado)

    def test_restaurar_no_toca_la_copia_guardada_tras_cerrar_capas(self):
        """El cierre de 0.48.2 al pulsar «Cerrar capas de resultados».

        La copia de la configuración que se guardaba al activar se quedaba con
        punteros a las capas que se cerraban después; pedirle sus capas al
        restaurar tocaba memoria liberada (access violation en _purgar). Aquí
        toda copia hecha durante `activar` revienta si se le piden sus capas
        después: restaurar solo puede usar la configuración vigente.
        """
        copias = []

        class Vigilada(ConfigFalsa):
            envenenada = False

            def copia(self):
                otra = super().copia()
                copias.append(otra)
                return otra

            def individualLayerSettings(self, capa=None):
                if self.envenenada:
                    raise SystemExit("se leyeron las capas de una copia vieja")
                return super().individualLayerSettings(capa)

        enganche_mod.QgsSnappingConfig = Vigilada
        self.proyecto.config = Vigilada()
        self.proyecto.config.por_capa["catastro"] = AjusteCapa(True, 1, 3.0, "px")
        self.proyecto.config.tolerancia = 3.0
        self.enganche.activar([self.nodos, self.tramos], tolerancia=15.0)
        for c in copias:
            c.envenenada = True
        copias.clear()
        # se cierran capas mientras la herramienta sigue activa
        del self.proyecto.capas["catastro"]
        self.proyecto.config = self.proyecto.config.copia()
        self.proyecto.config.envenenada = False
        self.proyecto.config.por_capa.pop("catastro", None)
        self.enganche.restaurar()
        cfg = self.proyecto.config
        self.assertEqual(cfg.tolerancia, 3.0)
        self.assertNotIn("catastro", cfg.por_capa)
        self.assertFalse(cfg.por_capa["red_nodos"].habilitado)

    def test_activar_dos_veces_recuerda_el_estado_original(self):
        """Cambiar de herramienta no debe guardar el estado que puso el plugin."""
        self.proyecto.config.tolerancia = 3.0
        self.enganche.activar([self.nodos], tolerancia=20.0)
        self.enganche.activar([self.nodos, self.tramos], tolerancia=8.0)
        self.enganche.restaurar()
        self.assertFalse(self.proyecto.config.habilitado)
        self.assertEqual(self.proyecto.config.tolerancia, 3.0)

    def test_restaurar_sin_haber_activado_no_toca_nada(self):
        self.enganche.restaurar()
        self.assertEqual(self.proyecto.escrituras, 0)

    def test_restaurar_dos_veces_no_falla(self):
        self.enganche.activar([self.nodos])
        self.enganche.restaurar()
        self.enganche.restaurar()
        self.assertFalse(self.enganche.activo)

    def test_sin_capas_no_hace_nada(self):
        self.assertEqual(self.enganche.activar([]), [])
        self.assertEqual(self.enganche.activar([None, None]), [])
        self.assertEqual(self.proyecto.escrituras, 0)

    def test_una_version_de_qgis_desconocida_avisa_en_vez_de_reventar(self):
        class SinEnumerados(ConfigFalsa):
            AdvancedConfiguration = None
            VertexFlag = None
            SegmentFlag = None

        enganche_mod.QgsSnappingConfig = SinEnumerados
        avisos = self.enganche.activar([self.nodos])
        self.assertTrue(avisos)
        self.assertIn("autoensamblado", avisos[0].lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
