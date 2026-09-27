"""Etiquetas sobre el plano y flecha del sentido del flujo.

Lo que se comprueba aquí, en orden de importancia:

1. Que la expresión que se le pasa a QGIS diga lo que se cree. Se evalúa APARTE,
   con un intérprete escrito según la documentación de las funciones de QGIS
   —`format_number`, `concat`, `coalesce`, los arrays y la propagación de NULL—
   en vez de preguntarle al propio código qué texto sale.
2. Que un dato que falta no borre la etiqueta entera. Es el fallo que se lleva
   por delante media revisión: una tubería sin velocidad calculada dejaría de
   enseñar también su caudal.
3. Que los campos del catálogo EXISTAN en las capas. Un nombre mal escrito no da
   error en QGIS: da una etiqueta vacía, y eso se confunde con «no hay dato».
4. Que el cableado con QGIS ponga de verdad lo que se pide: tamaño 7, halo
   blanco, la colocación que toca y las etiquetas encendidas.
5. Que la flecha gire con la línea y dé media vuelta cuando el caudal es
   negativo.

    python3 tests/test_etiquetas.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dobles_qgis                                            # noqa: E402

dobles_qgis.instalar_pyqt()
dobles_qgis.instalar()

if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from dobles_qgis import (                                     # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
)

from agroft_hidraulica.core import etiquetas as et            # noqa: E402
from agroft_hidraulica.gis import etiquetas as gis_et         # noqa: E402
from agroft_hidraulica.gis import resultados as res_mod       # noqa: E402


# ---------------------------------------------------------------------------
# Un intérprete de expresiones de QGIS, escrito de su documentación
# ---------------------------------------------------------------------------


class Nulo:
    """El NULL de QGIS: cualquier operación aritmética con él sigue siendo NULL."""

    def __abs__(self):
        return self

    def __eq__(self, otro):
        return isinstance(otro, Nulo)

    def __hash__(self):
        return hash("NULO")

    def __repr__(self):
        return "NULL"


NULO = Nulo()


def evaluar(expresion: str, **campos):
    """Evalúa una expresión de QGIS en Python, con la semántica documentada.

    No se traduce lo que el código «quiso decir»: se toma la cadena que se le
    entrega a QGIS y se interpreta con funciones escritas aparte. Si la
    expresión cambia, estas cuentas cambian con ella.
    """

    def _si(condicion, si_verdad, si_falso):
        return si_verdad if condicion else si_falso

    def format_number(valor, decimales):
        if isinstance(valor, Nulo):
            return NULO
        # QGIS separa los millares según la configuración regional; con los
        # números de una red de riego no se llega a esa cifra, así que no
        # interviene en ninguna de estas comprobaciones
        return f"{float(valor):.{int(decimales)}f}"

    def concat(*partes):
        return "".join("" if isinstance(p, Nulo) else str(p) for p in partes)

    def coalesce(*valores):
        for v in valores:
            if not isinstance(v, Nulo):
                return v
        return NULO

    def array(*valores):
        return list(valores)

    def array_remove_all(lista, valor):
        return [x for x in lista if x != valor]

    def array_to_string(lista, separador):
        return separador.join("" if isinstance(x, Nulo) else str(x) for x in lista)

    fuente = expresion.replace(" IS NULL", " == NULO").replace("if(", "_si(")
    for campo in sorted(campos, key=len, reverse=True):
        fuente = fuente.replace(f'"{campo}"', f"__{campo}")
    entorno = {
        "_si": _si,
        "format_number": format_number,
        "concat": concat,
        "coalesce": coalesce,
        "array": array,
        "array_remove_all": array_remove_all,
        "array_to_string": array_to_string,
        "abs": abs,
        "NULO": NULO,
    }
    entorno.update({f"__{k}": v for k, v in campos.items()})
    return eval(fuente, entorno)                              # noqa: S307


class TestExpresionDeEtiqueta(unittest.TestCase):
    def test_un_solo_campo_sale_con_su_unidad(self):
        expresion = et.expresion_de_nodos(et.Opciones(nodos=("presion",)))
        self.assertEqual(evaluar(expresion, presion=23.456), "23.46 m")

    def test_el_caudal_se_etiqueta_en_magnitud(self):
        """El signo lo dice la flecha; un «-3.2 L/s» obliga a recordar el dibujo."""
        expresion = et.expresion_de_tramos(et.Opciones(tramos=("q_ls",)))
        self.assertEqual(evaluar(expresion, q_ls=-3.2), "3.200 L/s")
        self.assertEqual(evaluar(expresion, q_ls=3.2), "3.200 L/s")

    def test_dos_campos_van_en_dos_lineas(self):
        expresion = et.expresion_de_tramos(et.Opciones(tramos=("q_ls", "v_ms")))
        self.assertEqual(evaluar(expresion, q_ls=2.5, v_ms=1.12), "2.500 L/s\n1.12 m/s")

    def test_un_dato_que_falta_no_borra_el_otro(self):
        """El fallo que esto evita: `||` en QGIS devuelve NULL si un lado es NULL.

        Con `||`, una tubería sin velocidad calculada dejaría de enseñar también
        su caudal, y en pantalla eso se lee como «aquí no pasa agua».
        """
        expresion = et.expresion_de_tramos(et.Opciones(tramos=("q_ls", "v_ms")))
        self.assertEqual(evaluar(expresion, q_ls=2.5, v_ms=NULO), "2.500 L/s")
        self.assertEqual(evaluar(expresion, q_ls=NULO, v_ms=1.12), "1.12 m/s")

    def test_sin_ningun_dato_la_etiqueta_queda_vacia(self):
        """Antes de calcular no hay nada que escribir, y no se escribe nada."""
        expresion = et.expresion_de_tramos(et.Opciones(tramos=("q_ls", "v_ms")))
        self.assertEqual(evaluar(expresion, q_ls=NULO, v_ms=NULO), "")

    def test_no_queda_un_separador_suelto(self):
        """Tres campos con el de en medio vacío: sin doble salto de línea."""
        expresion = et.expresion_de_tramos(
            et.Opciones(tramos=("q_ls", "v_ms", "longitud"))
        )
        texto = evaluar(expresion, q_ls=1.0, v_ms=NULO, longitud=120.0)
        self.assertEqual(texto, "1.000 L/s\n120.0 m")
        self.assertNotIn("\n\n", texto)

    def test_el_texto_no_se_formatea_como_numero(self):
        expresion = et.expresion_de_tramos(et.Opciones(tramos=("id", "nominal")))
        self.assertEqual(evaluar(expresion, id="C-12", nominal="110 mm"), "C-12\nØ110 mm")

    def test_un_texto_vacio_tampoco_deja_separador(self):
        expresion = et.expresion_de_tramos(et.Opciones(tramos=("id", "nominal")))
        self.assertEqual(evaluar(expresion, id="C-12", nominal=NULO), "C-12")

    def test_sin_campos_no_hay_expresion(self):
        self.assertEqual(et.expresion_de_tramos(et.Opciones(tramos=())), "")
        self.assertEqual(et.expresion_de_nodos(et.Opciones(nodos=())), "")

    def test_el_orden_es_el_del_catalogo_y_no_el_de_los_clics(self):
        """Así la etiqueta se lee siempre igual y dos planos se pueden comparar."""
        uno = et.expresion_de_tramos(et.Opciones(tramos=("v_ms", "q_ls")))
        otro = et.expresion_de_tramos(et.Opciones(tramos=("q_ls", "v_ms")))
        self.assertEqual(uno, otro)

    def test_todos_los_campos_del_catalogo_se_evaluan(self):
        """Barrido: ninguna pieza del catálogo produce una expresión inválida."""
        for catalogo, expresor in (
            (et.CAMPOS_NODO, et.expresion_de_nodos),
            (et.CAMPOS_TRAMO, et.expresion_de_tramos),
        ):
            for campo in catalogo:
                claves = {campo.clave: "texto" if campo.texto else 12.5}
                if catalogo is et.CAMPOS_NODO:
                    expresion = expresor(et.Opciones(nodos=(campo.clave,)))
                else:
                    expresion = expresor(et.Opciones(tramos=(campo.clave,)))
                texto = evaluar(expresion, **claves)
                self.assertTrue(texto, campo.clave)
                # y con el dato ausente, cadena vacía en vez de «None»
                vacio = evaluar(expresion, **{campo.clave: NULO})
                self.assertEqual(vacio, "", campo.clave)


class TestCamposQueExisten(unittest.TestCase):
    """Un campo mal escrito no da error en QGIS: da una etiqueta vacía."""

    def test_los_campos_de_nodo_existen_en_la_capa(self):
        from agroft_hidraulica.gis.capas import CAMPOS_NODOS as esquema

        nombres = {n for n, *_ in esquema}
        for campo in et.CAMPOS_NODO:
            self.assertIn(campo.clave, nombres, campo.clave)

    def test_los_campos_de_tramo_existen_en_la_capa(self):
        from agroft_hidraulica.gis.capas import CAMPOS_TRAMOS as esquema

        nombres = {n for n, *_ in esquema}
        for campo in et.CAMPOS_TRAMO:
            self.assertIn(campo.clave, nombres, campo.clave)

    def test_el_filtro_de_las_flechas_usa_un_campo_que_existe(self):
        from agroft_hidraulica.gis.capas import CAMPOS_TRAMOS as esquema

        nombres = {n for n, *_ in esquema}
        self.assertIn("q_ls", nombres)
        self.assertIn("q_ls", et.FILTRO_FLECHAS)
        self.assertIn("q_ls", et.EXPR_GIRO_FLECHA)

    def test_lo_marcado_de_fabrica_es_lo_que_se_revisa_primero(self):
        base = et.Opciones()
        self.assertEqual(base.tramos, ("q_ls", "v_ms"))
        self.assertEqual(base.nodos, ("presion",))
        self.assertEqual(base.tamano, 7.0)
        self.assertTrue(base.halo)
        self.assertTrue(base.flechas)


class TestOpciones(unittest.TestCase):
    def test_un_tamano_imposible_se_rechaza(self):
        self.assertTrue(et.Opciones(tamano=1.0).problemas())
        self.assertTrue(et.Opciones(tamano=80.0).problemas())
        self.assertFalse(et.Opciones().problemas())

    def test_un_campo_inventado_se_rechaza(self):
        self.assertTrue(et.Opciones(tramos=("no_existe",)).problemas())
        self.assertTrue(et.Opciones(nodos=("q_ls",)).problemas())   # es de tramos

    def test_ida_y_vuelta_por_json(self):
        original = et.Opciones(
            nodos=("presion", "carga"), tramos=("id",), tamano=9.5,
            halo=False, flechas=False,
        )
        copia = et.desde_dict(json.loads(json.dumps(original.a_dict())))
        self.assertEqual(copia, original)

    def test_lo_guardado_de_una_version_futura_no_rompe_nada(self):
        """Si un campo desaparece del catálogo, el resto se sigue leyendo."""
        copia = et.desde_dict(
            {"nodos": ["presion", "campo_de_otra_version"], "tramos": ["v_ms"],
             "tamano": "no es un número", "halo": True}
        )
        self.assertEqual(copia.nodos, ("presion",))
        self.assertEqual(copia.tramos, ("v_ms",))
        self.assertEqual(copia.tamano, et.TAMANO)

    def test_un_archivo_que_no_es_un_diccionario_da_lo_de_fabrica(self):
        self.assertEqual(et.desde_dict([1, 2, 3]), et.Opciones())

    def test_sin_nada_marcado_no_hay_etiquetas(self):
        vacio = et.Opciones(nodos=(), tramos=(), flechas=False)
        self.assertFalse(vacio.hay_etiquetas)
        self.assertFalse(vacio.hay_algo)
        self.assertTrue(et.Opciones(nodos=(), tramos=(), flechas=True).hay_algo)

    def test_el_resumen_nombra_lo_puesto(self):
        texto = et.resumen(et.Opciones())
        self.assertIn("Caudal", texto)
        self.assertIn("Velocidad", texto)
        self.assertIn("Presión", texto)
        self.assertIn("flechas", texto)
        self.assertIn("sin etiquetas", et.resumen(et.Opciones(nodos=(), tramos=())))


class TestAplicarSobreLaCapa(unittest.TestCase):
    """El cableado con QGIS: lo que se pide es lo que queda puesto."""

    def setUp(self):
        self.tramos = Capa(CAMPOS_TRAMOS, "red_tramos", tipo_geom=1)
        self.nodos = Capa(CAMPOS_NODOS, "red_nodos", tipo_geom=0)

    def test_la_expresion_va_como_expresion_y_no_como_campo(self):
        """Con `isExpression` en falso, QGIS busca un CAMPO con ese nombre.

        No lo encuentra, y la capa se queda sin etiquetas sin decir nada.
        """
        expresion = et.expresion_de_tramos(et.Opciones())
        self.assertTrue(gis_et.aplicar(self.tramos, expresion))
        ajustes = self.tramos.labeling().settings()
        self.assertEqual(ajustes.fieldName, expresion)
        self.assertTrue(ajustes.isExpression)
        self.assertTrue(self.tramos.labelsEnabled())

    def test_tamano_siete_y_halo_blanco(self):
        """Es lo que se pidió: 7 puntos con halo blanco."""
        gis_et.aplicar(self.nodos, 'concat("presion")', tamano=7.0, halo=True)
        formato = self.nodos.labeling().settings().format()
        self.assertAlmostEqual(formato.size(), 7.0)
        self.assertEqual(formato.sizeUnit(), "pt")
        halo = formato.buffer()
        self.assertTrue(halo.enabled())
        self.assertEqual(halo.color().name().lower(), "#ffffff")
        self.assertEqual(halo.sizeUnit(), "mm")
        self.assertGreater(halo.size(), 0.0)

    def test_el_halo_se_puede_apagar(self):
        gis_et.aplicar(self.nodos, 'concat("presion")', halo=False)
        self.assertFalse(self.nodos.labeling().settings().format().buffer().enabled())

    def test_la_colocacion_depende_de_la_geometria(self):
        """Encima de la línea en los tramos, alrededor del punto en los nodos."""
        gis_et.aplicar(self.tramos, 'concat("q_ls")')
        gis_et.aplicar(self.nodos, 'concat("presion")')
        self.assertEqual(self.tramos.labeling().settings().placement, "linea")
        self.assertEqual(self.nodos.labeling().settings().placement, "alrededor")

    def test_la_etiqueta_del_tramo_va_encima_de_la_linea(self):
        gis_et.aplicar(self.tramos, 'concat("q_ls")')
        banderas = self.tramos.labeling().settings().lineSettings().placementFlags()
        self.assertIsNotNone(banderas)
        self.assertTrue(banderas & 2)          # AboveLine

    def test_sin_expresion_se_quitan_las_etiquetas(self):
        gis_et.aplicar(self.tramos, 'concat("q_ls")')
        self.assertTrue(gis_et.aplicar(self.tramos, ""))
        self.assertIsNone(self.tramos.labeling())
        self.assertFalse(self.tramos.labelsEnabled())

    def test_quitar_no_toca_la_simbologia(self):
        """Apagar las etiquetas no puede llevarse por delante los colores."""
        self.tramos.renderer = "el estilo de velocidades"
        gis_et.quitar(self.tramos)
        self.assertEqual(self.tramos.renderer, "el estilo de velocidades")

    def test_una_capa_que_no_esta_no_revienta(self):
        self.assertFalse(gis_et.aplicar(None, 'concat("q_ls")'))
        self.assertFalse(gis_et.quitar(None))

    def test_tambien_funciona_con_la_forma_de_qgis_3(self):
        """En QGIS 3 las unidades y la colocación viven en otro sitio.

        El plugin prueba primero ahí y se cae a `Qgis.*` si no están; los dobles
        imitan QGIS 4, así que este caso pone la forma antigua a mano para que
        las dos ramas queden ejercitadas.
        """
        core = sys.modules["qgis.core"]
        unidades, pal = core.QgsUnitTypes, core.QgsPalLayerSettings

        class UnidadesViejas:
            RenderPoints = "puntos-3"
            RenderMillimeters = "mm-3"

        class PalViejo(pal):
            Line = "linea-3"
            AroundPoint = "alrededor-3"

        core.QgsUnitTypes, core.QgsPalLayerSettings = UnidadesViejas, PalViejo
        try:
            gis_et.aplicar(self.tramos, 'concat("q_ls")')
            ajustes = self.tramos.labeling().settings()
            self.assertEqual(ajustes.placement, "linea-3")
            self.assertEqual(ajustes.format().sizeUnit(), "puntos-3")
            self.assertEqual(ajustes.format().buffer().sizeUnit(), "mm-3")
        finally:
            core.QgsUnitTypes, core.QgsPalLayerSettings = unidades, pal


class TestFlechaDelSentido(unittest.TestCase):
    """La flecha en el medio del tramo, como el «Flow arrow» de EPANET."""

    def setUp(self):
        self.tramos = Capa(CAMPOS_TRAMOS, "red_tramos", tipo_geom=1)
        res_mod.estilo_flechas(self.tramos)
        self.simbolo = self.tramos.renderer.symbol()
        self.capa_linea = self.simbolo.symbolLayer(0)

    def test_la_capa_se_queda_con_un_solo_marcador_y_sin_linea(self):
        """Va encima de la vista que se esté mirando: no puede repintar la línea."""
        self.assertEqual(self.simbolo.symbolLayerCount(), 1)
        self.assertEqual(self.capa_linea.placements(), "centro")

    def test_la_flecha_gira_con_la_linea(self):
        """Sin esto se ve un triángulo apuntando al norte en cada tramo."""
        self.assertTrue(self.capa_linea.rotateSymbols())

    def test_el_marcador_es_el_dardo_del_plugin(self):
        """El dardo propio, no la punta de fábrica de QGIS."""
        marcador = self.capa_linea.subSymbol().symbolLayer(0)
        self.assertTrue(marcador.path().endswith("flecha.svg"), marcador.path())
        self.assertGreaterEqual(marcador.size(), 2.5)
        self.assertEqual(marcador.fillColor().name().lower(), res_mod.COLOR_FLECHA.lower())
        self.assertIsNotNone(marcador.strokeColor(), "sin contorno se pierde en la copa")

    def test_sin_el_svg_queda_la_punta_de_fabrica(self):
        """La simbología nunca puede impedir ver el sentido del flujo."""
        original = res_mod.ruta_simbolo
        res_mod.ruta_simbolo = lambda _n: ""
        try:
            capa = Capa(CAMPOS_TRAMOS, "red_tramos", tipo_geom=1)
            res_mod.estilo_flechas(capa)
            marcador = capa.renderer.symbol().symbolLayer(0).subSymbol().symbolLayer(0)
            self.assertEqual(marcador.shape(), "flecha_rellena")
        finally:
            res_mod.ruta_simbolo = original

    def test_el_dardo_apunta_a_la_derecha_y_lleva_la_cola_entrante(self):
        """La forma, leída del SVG que se genera, no de la intención.

        APUNTA A LA DERECHA, y de eso depende que la flecha salga alineada con
        la tubería: una línea de marcadores le pasa al símbolo el ángulo del
        tramo medido DESDE EL ESTE, que es el motivo de que la punta de flecha
        de fábrica de QGIS también esté definida hacia +x. Dibujada hacia
        arriba, la flecha sale girada un cuarto de vuelta.

        La muesca de la cola es lo que la hace un dardo y no un triángulo.
        """
        import re

        ruta = res_mod.ruta_simbolo("flecha")
        self.assertTrue(ruta, "no está el SVG del dardo")
        texto = open(ruta, encoding="utf-8").read()
        numeros = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", re.search(
            r'd="M([^"]+)z"', texto).group(1))]
        puntos = list(zip(numeros[::2], numeros[1::2]))
        self.assertEqual(len(puntos), 4, "el dardo tiene cuatro vértices")
        punta, barba_baja, muesca, barba_alta = puntos
        # la punta es lo más a la derecha, y está en el eje horizontal
        self.assertEqual(punta[0], max(p[0] for p in puntos))
        self.assertAlmostEqual(punta[1], 50.0)
        self.assertAlmostEqual(muesca[1], 50.0)
        # las barbas, simétricas respecto de ese eje y a la misma altura
        self.assertAlmostEqual(barba_baja[1] - 50.0, 50.0 - barba_alta[1])
        self.assertAlmostEqual(barba_baja[0], barba_alta[0])
        # la cola entra hacia el centro: la muesca queda POR DELANTE de las barbas
        self.assertGreater(muesca[0], barba_baja[0])
        # y el dibujo queda centrado: lo que sobra a un lado y al otro es lo mismo
        self.assertAlmostEqual(punta[0], 100.0 - barba_baja[0])

    def test_con_caudal_negativo_la_flecha_da_media_vuelta(self):
        """Un caudal negativo significa que el agua va al revés del dibujo."""
        marcador = self.capa_linea.subSymbol().symbolLayer(0)
        propiedad = marcador.dataDefinedProperty(7)      # Qgis.Property.Angle
        self.assertIsNotNone(propiedad)
        expresion = propiedad.expression()
        self.assertEqual(evaluar(expresion, q_ls=-3.2), 180)
        self.assertEqual(evaluar(expresion, q_ls=3.2), 0)
        self.assertEqual(evaluar(expresion, q_ls=NULO), 0)

    def test_el_giro_base_se_puede_corregir_de_un_solo_numero(self):
        """Por si en alguna versión de QGIS el dardo saliera girado.

        La media vuelta del caudal negativo se conserva sea cual sea la base.
        """
        expresion = et.expresion_de_giro(90.0)
        self.assertEqual(evaluar(expresion, q_ls=3.2), 90)
        self.assertEqual(evaluar(expresion, q_ls=-3.2), 270)
        self.assertEqual(et.GIRO_BASE_FLECHA, 0.0)
        self.assertEqual(et.EXPR_GIRO_FLECHA, et.expresion_de_giro(0.0))

    def test_el_filtro_deja_fuera_los_tramos_sin_caudal(self):
        """Una flecha sobre un tramo cerrado diría que por ahí va agua."""
        self.assertIn("IS NOT NULL", et.FILTRO_FLECHAS)
        self.assertIn("<> 0", et.FILTRO_FLECHAS)


class TestFiltroDeLasFlechas(unittest.TestCase):
    """A qué tramos les toca flecha, comprobado ejecutando el filtro de verdad.

    El filtro no es una expresión de QGIS: es el `subsetString` de la capa, y lo
    resuelve el proveedor, que en un GeoPackage es SQLite. Así que aquí se
    ejecuta con SQLite en vez de mirar si la cadena «parece» correcta, que es lo
    que dejaría pasar el fallo clásico de SQL: `NULL NOT IN (…)` no es cierto,
    es NULL.
    """

    FILAS = [
        ("T1", "matriz", 12.5),
        ("T2", "lateral", 0.8),
        ("T3", "portalateral", -3.2),
        ("T4", "impulsion", 40.0),
        ("BB1", "bomba", 40.0),
        ("V1", "valvula", 12.5),
        ("T5", "matriz", 0.0),
        ("T6", "matriz", None),
        ("T7", None, 5.0),
        ("T8", "", 5.0),
    ]

    def _pasan(self, filtro):
        import sqlite3

        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE tramos (id TEXT, tipo TEXT, q_ls REAL)")
        con.executemany("INSERT INTO tramos VALUES (?, ?, ?)", self.FILAS)
        return {f[0] for f in con.execute(f"SELECT id FROM tramos WHERE {filtro}")}

    def test_la_flecha_va_en_las_tuberias_y_no_en_bombas_ni_valvulas(self):
        """Sobre una bomba, la flecha cae encima del círculo y lo tapa."""
        con_flecha = self._pasan(et.FILTRO_FLECHAS)
        self.assertIn("T1", con_flecha)
        self.assertIn("T4", con_flecha)
        self.assertNotIn("BB1", con_flecha)
        self.assertNotIn("V1", con_flecha)

    def test_el_caudal_negativo_tambien_lleva_flecha(self):
        """Es el caso en el que más falta hace: el agua va al revés del dibujo."""
        self.assertIn("T3", self._pasan(et.FILTRO_FLECHAS))

    def test_sin_caudal_no_hay_flecha(self):
        con_flecha = self._pasan(et.FILTRO_FLECHAS)
        self.assertNotIn("T5", con_flecha, "un tramo cerrado no lleva agua")
        self.assertNotIn("T6", con_flecha, "sin calcular no hay sentido que enseñar")

    def test_un_tramo_sin_tipo_no_se_queda_sin_flecha(self):
        """`NULL NOT IN (…)` no es cierto en SQL: es NULL, y filtraría la fila.

        Pasa de verdad con lo dibujado a mano y con proyectos de versiones
        anteriores, y el usuario no tendría forma de entender por qué a ese
        tramo le falta la flecha.
        """
        con_flecha = self._pasan(et.FILTRO_FLECHAS)
        self.assertIn("T7", con_flecha)
        self.assertIn("T8", con_flecha)

    def test_los_tipos_excluidos_son_los_del_modelo(self):
        """Guardia de deriva: si el enumerado cambia, esto se entera."""
        from agroft_hidraulica.core.red import TipoTramo

        self.assertEqual(
            set(et.TIPOS_SIN_FLECHA),
            {TipoTramo.BOMBA.value, TipoTramo.VALVULA.value},
        )

    def test_el_filtro_se_arma_con_la_lista_que_se_le_pase(self):
        filtro = et.filtro_de_flechas(("lateral",))
        pasan = self._pasan(filtro)
        self.assertNotIn("T2", pasan)
        self.assertIn("BB1", pasan)


class TestPreferenciasGuardadas(unittest.TestCase):
    """Las etiquetas se recuerdan entre proyectos: son una costumbre, no un dato."""

    def setUp(self):
        from agroft_hidraulica.gis import almacen as almacen_mod

        self.almacen = almacen_mod
        self.original = almacen_mod.carpeta_datos
        self.carpeta = tempfile.mkdtemp()
        almacen_mod.carpeta_datos = lambda: self.carpeta

    def tearDown(self):
        self.almacen.carpeta_datos = self.original

    def test_sin_archivo_se_usan_las_de_fabrica(self):
        self.assertEqual(self.almacen.cargar_etiquetas(), et.Opciones())

    def test_lo_guardado_se_vuelve_a_leer(self):
        opciones = et.Opciones(nodos=("carga",), tramos=("j_mkm",), tamano=8.0)
        ok, mensaje = self.almacen.guardar_etiquetas(opciones)
        self.assertTrue(ok, mensaje)
        self.assertEqual(self.almacen.cargar_etiquetas(), opciones)

    def test_un_archivo_corrupto_no_impide_trabajar(self):
        with open(self.almacen.ruta_etiquetas(), "w", encoding="utf-8") as fh:
            fh.write("{esto no es json")
        self.assertEqual(self.almacen.cargar_etiquetas(), et.Opciones())

    def test_sin_carpeta_donde_escribir_se_avisa_y_no_revienta(self):
        self.almacen.carpeta_datos = lambda: None
        ok, mensaje = self.almacen.guardar_etiquetas(et.Opciones())
        self.assertFalse(ok)
        self.assertIn("etiquetas", mensaje)


if __name__ == "__main__":
    unittest.main(verbosity=2)
