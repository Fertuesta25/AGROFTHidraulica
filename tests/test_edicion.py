"""Ediciones masivas: emisores por sector, longitud de tramos y formularios.

Trabajan sobre dobles de las capas de QGIS que aplican de verdad los cambios,
así que lo que se comprueba es el resultado en los atributos y en la geometría,
no que se haya llamado a un método.

    python3 tests/test_edicion.py
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                       # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_SECTORES,
    CAMPOS_TRAMOS,
    Capa,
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
from agroft_hidraulica.core.catalogo import (                   # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import (                        # noqa: E402
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)
from agroft_hidraulica.gis import capas as capas_mod            # noqa: E402
from agroft_hidraulica.gis import constructor                   # noqa: E402
from agroft_hidraulica.gis import edicion as ed                 # noqa: E402
from agroft_hidraulica.gis import formularios as form_mod       # noqa: E402

CATALOGO = catalogo_emisores_por_defecto()
GOTERO = CATALOGO.buscar("Gotero AC 1.6 L/h")
MICRO = CATALOGO.buscar("Microaspersor 50 L/h")
TUBERIA = min(catalogo_por_defecto().por_material("PE riego"), key=lambda t: t.di_mm)


# ---------------------------------------------------------------------------
# Andamiaje: un lateral recto sobre las capas dobles
# ---------------------------------------------------------------------------


def _nodo(capa, nid, x, y, tipo=TipoNodo.EMISOR, emisor=GOTERO, q=None, **extra):
    from dobles_qgis import Feature

    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"] = nid
    f["tipo"] = tipo.value
    f["cota"] = 100.0
    if emisor is not None and tipo == TipoNodo.EMISOR:
        f["emisor"] = emisor.nombre
        f["q_nom_lh"] = q if q is not None else emisor.q_nom_lh
        f["p_req"] = emisor.p_nom_mca
    for k, v in extra.items():
        f[k] = v
    capa.dataProvider().addFeatures([f])
    return f


def _tramo(capa, tid, a, b, pts, tipo=TipoTramo.LATERAL):
    from dobles_qgis import Feature

    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"] = tid
    f["tipo"] = tipo.value
    f["nodo_ini"] = a
    f["nodo_fin"] = b
    f["longitud"] = round(geo.longitud(pts), 3)
    f["di_mm"] = TUBERIA.di_mm
    f["c_hw"] = TUBERIA.c_hw
    f["abierto"] = 1
    capa.dataProvider().addFeatures([f])
    return f


def lateral(n=5, sep=5.0, emisor=GOTERO, q=None):
    """Fuente en (0,0) y n emisores cada `sep` metros sobre el eje X."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "F1", 0.0, 0.0, TipoNodo.RESERVORIO, None, carga_fija=130.0)
    anterior, x = "F1", 0.0
    for i in range(1, n + 1):
        nuevo, x_nuevo = f"E{i}", x + sep
        _nodo(nodos, nuevo, x_nuevo, 0.0, emisor=emisor, q=q)
        _tramo(tramos, f"T{i}", anterior, nuevo, [(x, 0.0), (x_nuevo, 0.0)])
        anterior, x = nuevo, x_nuevo
    return nodos, tramos


def red_de(nodos, tramos):
    red, _avisos = constructor.construir_red(nodos, tramos, CATALOGO)
    return red


def punto(capa, nid):
    for f in capa.getFeatures():
        if f["id"] == nid:
            p = f.geometry().asPoint()
            return (p.x(), p.y())
    return None


# ---------------------------------------------------------------------------


class TestEmisorEscalado(unittest.TestCase):
    def test_escalar_mantiene_la_forma_de_la_curva(self):
        g = MICRO.escalado(250.0)
        self.assertAlmostEqual(g.q_nom_lh, 250.0)
        self.assertAlmostEqual(g.x, MICRO.x)
        for p in (4.0, 10.0, 20.0):
            self.assertAlmostEqual(g.caudal_lh(p) / MICRO.caudal_lh(p), 5.0, places=9)

    def test_escalar_a_lo_mismo_devuelve_el_mismo_emisor(self):
        self.assertIs(MICRO.escalado(MICRO.q_nom_lh), MICRO)
        self.assertIs(MICRO.escalado(0.0), MICRO)


class TestAgrupacionDeEmisores(unittest.TestCase):
    """El caudal del atributo manda sobre el del catálogo.

    Sin esto, «agrupar emisores cada N» dejaba cada nodo con el caudal de un
    solo emisor: la red se calculaba con N veces menos agua de la que consume.
    """

    def test_un_nodo_agrupado_lleva_el_caudal_del_atributo(self):
        nodos, tramos = lateral(n=3, q=GOTERO.q_nom_lh * 5)
        red = red_de(nodos, tramos)
        self.assertAlmostEqual(red.nodos["E1"].emisor.q_nom_lh, GOTERO.q_nom_lh * 5)
        self.assertAlmostEqual(
            red.caudal_total_m3s(), 3 * 5 * GOTERO.q_nom_m3s, places=12
        )

    def test_la_curva_del_nodo_agrupado_tambien_se_escala(self):
        nodos, tramos = lateral(n=1, emisor=MICRO, q=MICRO.q_nom_lh * 4)
        red = red_de(nodos, tramos)
        e = red.nodos["E1"].emisor
        self.assertAlmostEqual(e.caudal_lh(MICRO.p_nom_mca), MICRO.q_nom_lh * 4, places=6)

    def test_sin_agrupar_no_cambia_nada(self):
        nodos, tramos = lateral(n=3)
        red = red_de(nodos, tramos)
        self.assertAlmostEqual(red.nodos["E1"].emisor.q_nom_lh, GOTERO.q_nom_lh)

    def test_agrupar_no_es_cambiar_el_caudal(self):
        """Caso real: 688 laterales equivalentes de 200 goteros de 1.6 L/h (320 L/h
        cada nodo) daban el aviso en cada cálculo, sin haber cambiado nada."""
        nodos, tramos = lateral(n=2, q=GOTERO.q_nom_lh * 3)
        _red, avisos = constructor.construir_red(nodos, tramos, CATALOGO)
        self.assertFalse(any("escaló" in a for a in avisos))

    def test_avisa_si_cambia_el_caudal_de_cada_emisor(self):
        nodos, tramos = lateral(n=2, q=GOTERO.q_nom_lh * 1.25)   # un 25 % más por emisor
        red, avisos = constructor.construir_red(nodos, tramos, CATALOGO)
        self.assertTrue(any("2 emisor(es)" in a and "escaló" in a for a in avisos))
        self.assertAlmostEqual(red.nodos["E1"].emisor.q_nom_lh, GOTERO.q_nom_lh * 1.25)


class TestTopologia(unittest.TestCase):
    def _red(self):
        red = Red()
        red.add_nodo(Nodo("F1", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=130))
        anterior = "F1"
        for i in range(1, 6):
            red.add_nodo(Nodo(f"N{i}", TipoNodo.EMISOR, i * 5, 0, 100, emisor=GOTERO))
            red.add_tramo(Tramo(f"T{i}", TipoTramo.LATERAL, anterior, f"N{i}", 5.0))
            anterior = f"N{i}"
        red.add_nodo(Nodo("R1", TipoNodo.EMISOR, 10, 5, 100, emisor=GOTERO))
        red.add_tramo(Tramo("TR", TipoTramo.LATERAL, "N2", "R1", 5.0))
        return red

    def test_la_cadena_sale_ordenada_de_arriba_abajo(self):
        orden, inicio, fin = self._red().cadena(["T4", "T2", "T3"])
        self.assertEqual(orden, ["T2", "T3", "T4"])
        self.assertEqual((inicio, fin), ("N1", "N4"))

    def test_una_seleccion_con_huecos_no_es_cadena(self):
        self.assertIsNone(self._red().cadena(["T1", "T4"]))

    def test_una_bifurcacion_no_es_cadena(self):
        """T3 y TR salen los dos de N2 hacia lados distintos."""
        self.assertIsNone(self._red().cadena(["T3", "TR"]))

    def test_aguas_abajo(self):
        self.assertEqual(sorted(self._red().aguas_abajo("N2")), ["N3", "N4", "N5", "R1"])
        self.assertEqual(self._red().aguas_abajo("N5"), [])


class TestCambiarEmisores(unittest.TestCase):
    def test_cambiar_el_modelo_reescribe_nombre_caudal_y_presion(self):
        nodos, tramos = lateral(n=4)
        fids = ed.emisores_en(nodos, None)
        res = ed.cambiar_emisores(nodos, fids, CATALOGO, emisor=MICRO)
        self.assertTrue(res.ok)
        self.assertEqual(res.nodos_cambiados, 4)
        f = nodos.getFeatures()[1]
        self.assertEqual(f["emisor"], MICRO.nombre)
        self.assertAlmostEqual(f["q_nom_lh"], MICRO.q_nom_lh)
        self.assertAlmostEqual(f["p_req"], MICRO.p_nom_mca)

    def test_cambiar_el_modelo_respeta_la_agrupacion(self):
        """Un nodo que vale por 5 emisores debe seguir valiendo por 5."""
        nodos, tramos = lateral(n=2, q=GOTERO.q_nom_lh * 5)
        ed.cambiar_emisores(nodos, ed.emisores_en(nodos, None), CATALOGO, emisor=MICRO)
        f = nodos.getFeatures()[1]
        self.assertAlmostEqual(f["q_nom_lh"], MICRO.q_nom_lh * 5)
        self.assertEqual(f["emisor"], MICRO.nombre)

    def test_cambiar_solo_el_caudal_conserva_el_modelo(self):
        nodos, tramos = lateral(n=3)
        res = ed.cambiar_emisores(nodos, ed.emisores_en(nodos, None), CATALOGO, q_nom_lh=4.0)
        self.assertTrue(res.ok)
        f = nodos.getFeatures()[1]
        self.assertEqual(f["emisor"], GOTERO.nombre)
        self.assertAlmostEqual(f["q_nom_lh"], 4.0)
        # y el cálculo lo recoge escalando la curva
        red = red_de(nodos, tramos)
        self.assertAlmostEqual(red.nodos["E1"].emisor.q_nom_lh, 4.0)

    def test_solo_alcanza_a_los_emisores_del_sector(self):
        nodos, tramos = lateral(n=6, sep=5.0)          # emisores en x = 5..30
        sector = poligono([(0, -5), (17, -5), (17, 5), (0, 5)])
        fids = ed.emisores_en(nodos, sector)
        self.assertEqual(len(fids), 3)                 # x = 5, 10, 15
        ed.cambiar_emisores(nodos, fids, CATALOGO, emisor=MICRO)
        cambiados = [f["emisor"] for f in nodos.getFeatures() if f["tipo"] == "emisor"]
        self.assertEqual(cambiados.count(MICRO.nombre), 3)
        self.assertEqual(cambiados.count(GOTERO.nombre), 3)

    def test_la_fuente_no_se_toca(self):
        nodos, tramos = lateral(n=2)
        ed.cambiar_emisores(nodos, ed.emisores_en(nodos, None), CATALOGO, emisor=MICRO)
        fuente = nodos.getFeatures()[0]
        self.assertEqual(fuente["tipo"], "reservorio")
        self.assertIsNone(fuente["emisor"])

    def test_n_emis_manda_sobre_la_razon_de_caudales(self):
        """Un nodo de 1 emisor al que se le cambió el caudal (4 L/h con un
        modelo de 1.6) no es un grupo: el modelo nuevo va tal cual."""
        nodos, _t = lateral(n=2, q=4.0)
        for f in nodos.getFeatures():
            if f["tipo"] == "emisor":
                f["n_emis"] = 1
        ed.cambiar_emisores(nodos, ed.emisores_en(nodos, None), CATALOGO, emisor=MICRO)
        self.assertAlmostEqual(nodos.getFeatures()[1]["q_nom_lh"], MICRO.q_nom_lh)
        # y uno de 200 goteros (lateral equivalente) sigue valiendo por 200
        nodos, _t = lateral(n=1, q=GOTERO.q_nom_lh * 200)
        nodos.getFeatures()[1]["n_emis"] = 200
        ed.cambiar_emisores(nodos, ed.emisores_en(nodos, None), CATALOGO, emisor=MICRO)
        self.assertAlmostEqual(nodos.getFeatures()[1]["q_nom_lh"], MICRO.q_nom_lh * 200)

    def test_varias_subunidades_y_tipos(self):
        nodos, _t = lateral(n=6, sep=5.0)                  # emisores en x = 5..30
        a = poligono([(0, -5), (12, -5), (12, 5), (0, 5)])       # x = 5, 10
        b = poligono([(22, -5), (32, -5), (32, 5), (22, 5)])     # x = 25, 30
        fids = ed.emisores_en_varias(nodos, [a, b, a])
        self.assertEqual(len(fids), 4)                     # sin repetir
        self.assertEqual(ed.tipos_de(nodos, fids, CATALOGO), {"gotero": 4})
        ed.cambiar_emisores(nodos, fids[:2], CATALOGO, emisor=MICRO)
        self.assertEqual(ed.tipos_de(nodos, fids, CATALOGO), {"gotero": 2, "microaspersor": 2})

    def test_indice_de_emisores_da_lo_mismo(self):
        """El índice armado una vez da lo mismo que buscar cada vez."""
        nodos, _t = lateral(n=6, sep=5.0)
        indice = ed.IndiceEmisores(nodos)
        self.assertEqual(sorted(indice.todos), sorted(ed.emisores_en(nodos, None)))
        for caja in ([(0, -5), (12, -5), (12, 5), (0, 5)], [(14, -1), (31, -1), (31, 1), (14, 1)]):
            g = poligono(caja)
            self.assertEqual(sorted(indice.dentro(g)), sorted(ed.emisores_en(nodos, g)))
        a = poligono([(0, -5), (12, -5), (12, 5), (0, 5)])
        self.assertEqual(len(ed.emisores_en_varias(nodos, [a, a], indice)), 2)

    def test_sin_modelo_ni_caudal_no_hace_nada(self):
        nodos, _t = lateral(n=2)
        res = ed.cambiar_emisores(nodos, ed.emisores_en(nodos, None), CATALOGO)
        self.assertFalse(res.ok)
        self.assertIn("modelo", res.mensajes[0])


def _evaluar_expresion_qgis(expresion: str, valores: dict):
    """Evalúa el subconjunto de expresión de QGIS que usa el plugin.

    No es un intérprete de QGIS: traduce a Python las cuatro cosas que la
    expresión del diámetro interior usa —`map`, `map_get`, `coalesce`, el
    concatenador `||` y las referencias a campo— y las ejecuta. Sirve para
    comprobar que la cadena generada **da el número correcto**, que es distinto
    de comprobar que se ha escrito una cadena.
    """
    import re

    py = expresion
    for campo, valor in valores.items():
        py = py.replace(f'"{campo}"', repr(valor))
    py = py.replace("||", "+")
    py = re.sub(r"\bmap\(", "_map(", py)
    py = re.sub(r"\bmap_get\(", "_map_get(", py)
    py = re.sub(r"\bcoalesce\(", "_coalesce(", py)

    def _map(*args):
        return dict(zip(args[::2], args[1::2]))

    def _map_get(d, k):
        return d.get(k)

    def _coalesce(*args):
        for a in args:
            if a is not None:
                return a
        return None

    return eval(py, {"_map": _map, "_map_get": _map_get, "_coalesce": _coalesce})


class TestDiametroDesdeElCatalogo(unittest.TestCase):
    """El formulario rellena solo el diámetro interior.

    Material, clase y diámetro nominal salen de desplegables del catálogo, y de
    los tres sale el interior, que es el único que manda en la hidráulica. Antes
    había que teclearlo, y teclear 21.0 donde tocaba 20.4 no da ningún error:
    da un cálculo creíble y equivocado.
    """

    def setUp(self):
        self.cat = catalogo_por_defecto()
        self.expresion = form_mod.expresion_diametro_interno(self.cat)

    def test_la_expresion_da_el_diametro_de_cada_tuberia_del_catalogo(self):
        """Las 413. Evaluada, no solo escrita."""
        for t in self.cat.tuberias:
            with self.subTest(tuberia=t.etiqueta()):
                valor = _evaluar_expresion_qgis(
                    self.expresion,
                    {
                        "material": t.material,
                        "clase": t.clase,
                        "nominal": t.nominal,
                        "di_mm": -1.0,
                    },
                )
                self.assertAlmostEqual(valor, t.di_mm, places=4)

    def test_una_combinacion_que_no_existe_no_borra_lo_que_habia(self):
        """Una tubería que no es de catálogo tiene que sobrevivir a la edición."""
        valor = _evaluar_expresion_qgis(
            self.expresion,
            {"material": "PVC", "clase": "PN 25", "nominal": "500 mm", "di_mm": 33.3},
        )
        self.assertAlmostEqual(valor, 33.3)

    def test_con_los_campos_vacios_tampoco_borra(self):
        valor = _evaluar_expresion_qgis(
            self.expresion,
            {"material": None, "clase": None, "nominal": None, "di_mm": 12.5},
        )
        self.assertAlmostEqual(valor, 12.5)

    def test_las_comillas_de_las_pulgadas_no_rompen_la_expresion(self):
        """Las etiquetas del PVC llevan comilla doble: 4\", 1 1/2\"."""
        self.assertIn("4\"", self.expresion)
        valor = _evaluar_expresion_qgis(
            self.expresion,
            {"material": "PVC", "clase": "C-10", "nominal": '4"', "di_mm": 0.0},
        )
        self.assertAlmostEqual(valor, 99.4)

    def test_sin_catalogo_no_se_inventa_una_expresion(self):
        self.assertEqual(form_mod.expresion_diametro_interno(None), "")

    def test_el_formulario_deja_el_diametro_recalculandose_al_editar(self):
        """Si solo se aplicara al crear, cambiar de tubería no cambiaría nada."""
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        avisos = form_mod.configurar(capa, "tramos", catalogo=self.cat)
        self.assertEqual(avisos, [])
        i = capa.fields().indexOf("di_mm")
        definicion = capa.defaultValueDefinition(i)
        self.assertIsNotNone(definicion, "el diámetro no quedó ligado al catálogo")
        self.assertTrue(definicion.applyOnUpdate(), "solo se aplicaría al crear")
        self.assertIn("map_get", definicion.expression())

    def test_sin_catalogo_el_formulario_lo_dice_en_vez_de_callar(self):
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        avisos = form_mod.configurar(capa, "tramos", catalogo=None)
        self.assertTrue(any("no se rellenará solo" in a for a in avisos), avisos)

    def test_los_tres_campos_son_desplegables_del_catalogo(self):
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        form_mod.configurar(capa, "tramos", catalogo=self.cat)
        for campo, esperados in (
            ("material", self.cat.materiales()),
            ("clase", sorted({t.clase for t in self.cat.tuberias})),
            ("nominal", sorted({t.nominal for t in self.cat.tuberias})),
        ):
            with self.subTest(campo=campo):
                w = capa.widgets[campo]
                self.assertEqual(w.type(), "ValueMap")
                valores = sorted({v for par in w.config()["map"] for v in par.values()})
                self.assertEqual(valores, sorted(esperados))

    def test_los_diametros_nominales_van_por_tamano_y_no_por_texto(self):
        """Ordenados como texto, «10\"» caería entre «1\"» y «12\"»."""
        listas = form_mod.listas_de_tuberia(self.cat)
        nominales = [valor for _et, valor in listas["nominal"]]
        pulgadas = [n for n in nominales if '"' in n]
        self.assertEqual(pulgadas[:3], ['1/2"', '3/4"', '1"'])
        self.assertEqual(pulgadas[-1], '18"')
        milimetros = [n for n in nominales if '"' not in n]
        self.assertEqual(milimetros[0], "12 mm")
        self.assertEqual(milimetros[-1], "500 mm")
        self.assertEqual(nominales, pulgadas + milimetros, "se mezclaron las unidades")

    def test_las_clases_van_por_presion_creciente_con_el_pvc_delante(self):
        listas = form_mod.listas_de_tuberia(self.cat)
        clases = [valor for _et, valor in listas["clase"]]
        self.assertEqual(clases[:4], ["C-5", "C-7.5", "C-10", "C-15"])
        pn = [c for c in clases if c.startswith("PN")]
        self.assertEqual(pn[0], "PN 2.5")
        self.assertEqual(pn[-1], "PN 25")
        # las paredes de las cintas (0.96) van entre las de presión, por la suya
        self.assertLess(clases.index("4 mil"), clases.index("PN 2.5"))


class TestTablasDeCatalogo(unittest.TestCase):
    """El catálogo escrito como tablas del GeoPackage.

    Son tres y no una por una limitación de QGIS: el widget *Value Relation*
    lista una entrada por fila de la tabla a la que apunta y no sabe quitar
    repetidos, así que con una sola tabla de 413 filas el desplegable de
    material saldría con «PVC» repetido ciento y pico veces.
    """

    def setUp(self):
        from dobles_qgis import TABLAS_GPKG

        TABLAS_GPKG.clear()
        self.cat = catalogo_por_defecto()

    def test_escribe_las_tres_tablas_con_sus_filas(self):
        capas, mensajes = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        self.assertEqual(len(capas), 3, mensajes)
        por_nombre = {c.name(): c for c in capas}
        self.assertEqual(
            sorted(por_nombre), ["cat_clases", "cat_materiales", "cat_tuberias"]
        )
        self.assertEqual(por_nombre["cat_materiales"].featureCount(), len(self.cat.materiales()))
        self.assertEqual(
            por_nombre["cat_tuberias"].featureCount(), len(self.cat.tuberias)
        )

    def test_cada_material_aparece_una_sola_vez(self):
        """Es la razón de ser de la tabla de materiales."""
        capas, _m = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        tabla = {c.name(): c for c in capas}["cat_materiales"]
        valores = [f["material"] for f in tabla.getFeatures()]
        self.assertEqual(len(valores), len(set(valores)))
        self.assertEqual(sorted(valores), sorted(self.cat.materiales()))

    def test_las_clases_van_una_vez_por_material(self):
        capas, _m = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        tabla = {c.name(): c for c in capas}["cat_clases"]
        pares = [(f["material"], f["clase"]) for f in tabla.getFeatures()]
        self.assertEqual(len(pares), len(set(pares)))
        self.assertEqual(
            sorted(c for m, c in pares if m == "PVC"),
            ["C-10", "C-15", "C-5", "C-7.5"],
        )
        self.assertNotIn(("PE 100", "PN 3.2"), pares, "PE 100 no tiene PN 3.2")

    def test_la_tabla_de_tuberias_lleva_el_diametro_interior_del_catalogo(self):
        capas, _m = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        tabla = {c.name(): c for c in capas}["cat_tuberias"]
        escrito = {
            (f["material"], f["clase"], f["nominal"]): f["di_mm"]
            for f in tabla.getFeatures()
        }
        self.assertEqual(len(escrito), len(self.cat.tuberias))
        for t in self.cat.tuberias:
            with self.subTest(tuberia=t.etiqueta()):
                self.assertAlmostEqual(
                    escrito[(t.material, t.clase, t.nominal)], t.di_mm, places=4
                )

    def test_reescribirlas_no_las_duplica(self):
        """Se rehacen enteras: media tabla vieja mezclada con media nueva
        sería la forma de acabar eligiendo una tubería que ya no existe."""
        capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        capas, _m = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        tabla = {c.name(): c for c in capas}["cat_materiales"]
        self.assertEqual(tabla.featureCount(), len(self.cat.materiales()))

    def test_la_ruta_del_geopackage_sale_del_uri_de_la_capa(self):
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        self.assertEqual(capas_mod.ruta_del_geopackage(capa), "/tmp/red.gpkg")

    def test_una_capa_que_no_viene_de_un_geopackage_no_da_ruta(self):
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        capa.uri = "memory?geometry=LineString"
        self.assertEqual(capas_mod.ruta_del_geopackage(capa), "")

    def test_las_tablas_no_se_confunden_con_las_capas_del_diseno(self):
        """Viven en el mismo GeoPackage, así que toda búsqueda se las cruza."""
        for nombre in capas_mod.CAPAS_CATALOGO:
            with self.subTest(tabla=nombre):
                self.assertFalse(capas_mod._es_del_diseno(Capa([], nombre)))
        self.assertTrue(capas_mod._es_del_diseno(Capa(CAMPOS_TRAMOS, "red_tramos")))


class TestCatalogoCaducado(unittest.TestCase):
    """Las tablas se quedan escritas en el GeoPackage del usuario.

    Una versión nueva del plugin puede cambiar lo que va dentro sin cambiar los
    nombres ni el número de tablas, y entonces comprobar solo que «están» da
    por bueno un catálogo viejo. Pasó de verdad: al estrenar las etiquetas
    ordenables, un proyecto que ya tenía las tres tablas se quedó con las de la
    versión anterior, y el desplegable siguió enseñando la descripción larga
    ordenada alfabéticamente.
    """

    def setUp(self):
        from dobles_qgis import TABLAS_GPKG, Proyecto

        TABLAS_GPKG.clear()
        Proyecto.reiniciar()
        self.cat = catalogo_por_defecto()

    def _cargadas(self):
        capas, _m = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        capas_mod.registrar_catalogo(capas)
        return {c.name(): c for c in capas}

    def test_recien_escrito_esta_al_dia(self):
        self.assertTrue(capas_mod.catalogo_al_dia(self._cargadas(), self.cat))

    def test_una_etiqueta_de_otra_version_lo_delata(self):
        """Mismo número de tablas y de filas: solo cambian las etiquetas."""
        capas = self._cargadas()
        tabla = capas["cat_tuberias"]
        primera = next(iter(tabla.getFeatures()))
        tabla.dataProvider().changeAttributeValues(
            {primera.id(): {tabla.fields().indexOf("etiqueta"): "PE 100 PN 8 110 mm · DI 99.4 mm"}}
        )
        self.assertFalse(capas_mod.catalogo_al_dia(capas, self.cat))

    def test_faltando_una_tabla_no_esta_al_dia(self):
        capas = self._cargadas()
        del capas["cat_clases"]
        self.assertFalse(capas_mod.catalogo_al_dia(capas, self.cat))
        self.assertFalse(capas_mod.catalogo_al_dia({}, self.cat))

    def test_una_tabla_a_medias_no_esta_al_dia(self):
        capas = self._cargadas()
        tabla = capas["cat_tuberias"]
        primera = next(iter(tabla.getFeatures()))
        tabla.dataProvider().deleteFeatures([primera.id()])
        self.assertFalse(capas_mod.catalogo_al_dia(capas, self.cat))

    def test_asegurar_reescribe_lo_caducado_sin_que_se_lo_pidan(self):
        capas = self._cargadas()
        tabla = capas["cat_tuberias"]
        primera = next(iter(tabla.getFeatures()))
        vieja = "descripción de la versión anterior"
        tabla.dataProvider().changeAttributeValues(
            {primera.id(): {tabla.fields().indexOf("etiqueta"): vieja}}
        )
        referencia = Capa(CAMPOS_TRAMOS, "red_tramos")
        referencia.uri = "/tmp/x.gpkg|layername=red_tramos"
        nuevas, _m = capas_mod.asegurar_catalogo(referencia, self.cat)
        self.assertEqual(len(nuevas), 3)
        etiquetas = {
            f["etiqueta"]
            for c in nuevas
            if c.name() == "cat_tuberias"
            for f in c.getFeatures()
        }
        self.assertNotIn(vieja, etiquetas)
        self.assertTrue(capas_mod.catalogo_al_dia({c.name(): c for c in nuevas}, self.cat))

    def test_al_reescribir_el_proyecto_se_queda_con_las_nuevas(self):
        """No basta con contar capas: hay que mirar cuáles quedan.

        Sin limpiar antes, `registrar_catalogo` ve que ya hay una capa con ese
        nombre y no añade la nueva, así que la cuenta cuadra igual y en el
        proyecto siguen las viejas —que es justo lo que dejaba al desplegable
        leyendo el catálogo de la versión anterior—.
        """
        viejas = self._cargadas()
        ids_viejos = {c.id() for c in viejas.values()}
        referencia = Capa(CAMPOS_TRAMOS, "red_tramos")
        referencia.uri = "/tmp/x.gpkg|layername=red_tramos"
        nuevas, _m = capas_mod.asegurar_catalogo(referencia, self.cat, rehacer=True)

        ids_nuevos = {c.id() for c in nuevas}
        self.assertEqual(len(nuevas), 3)
        self.assertFalse(ids_nuevos & ids_viejos, "devolvió las capas de antes")
        en_el_proyecto = {c.id() for c in capas_mod.buscar_capas_catalogo().values()}
        self.assertEqual(en_el_proyecto, ids_nuevos, "en el proyecto quedaron las viejas")

    def test_si_esta_al_dia_no_se_reescribe(self):
        """Reescribir por costumbre cambiaría el id de las capas en cada paso."""
        capas = self._cargadas()
        ids = {c.id() for c in capas.values()}
        referencia = Capa(CAMPOS_TRAMOS, "red_tramos")
        referencia.uri = "/tmp/x.gpkg|layername=red_tramos"
        nuevas, _m = capas_mod.asegurar_catalogo(referencia, self.cat)
        self.assertEqual({c.id() for c in nuevas}, ids)


class TestDesplegablesEncadenados(unittest.TestCase):
    """Los desplegables que solo ofrecen lo que existe."""

    def setUp(self):
        from dobles_qgis import TABLAS_GPKG

        TABLAS_GPKG.clear()
        self.cat = catalogo_por_defecto()
        capas, _m = capas_mod.escribir_tablas_catalogo("/tmp/x.gpkg", self.cat)
        self.capas = {c.name(): c for c in capas}

    def test_cada_campo_apunta_a_su_tabla(self):
        setups = form_mod.desplegables_encadenados(self.capas)
        self.assertEqual(sorted(setups), ["clase", "material", "nominal"])
        for campo, tabla in (
            ("material", "cat_materiales"),
            ("clase", "cat_clases"),
            ("nominal", "cat_tuberias"),
        ):
            with self.subTest(campo=campo):
                cfg = setups[campo].config()
                self.assertEqual(setups[campo].type(), "ValueRelation")
                self.assertEqual(cfg["Layer"], self.capas[tabla].id())
                self.assertEqual(cfg["Key"], campo)

    def test_la_clase_se_filtra_por_el_material_elegido_en_el_formulario(self):
        """`current_value` lee lo que hay en el formulario abierto, no lo guardado."""
        cfg = form_mod.desplegables_encadenados(self.capas)["clase"].config()
        self.assertIn("current_value('material')", cfg["FilterExpression"])

    def test_el_nominal_se_filtra_por_material_y_por_clase(self):
        cfg = form_mod.desplegables_encadenados(self.capas)["nominal"].config()
        self.assertIn("current_value('material')", cfg["FilterExpression"])
        self.assertIn("current_value('clase')", cfg["FilterExpression"])

    def test_la_clase_y_el_diametro_se_ordenan_por_el_valor(self):
        """El widget de QGIS ordena siempre; la cuestión es por qué campo.

        Por la clave son las cadenas crudas —«110 mm» antes que «16 mm»— y por
        el valor son las etiquetas rellenas con ceros, que sí van de menor a
        mayor. No hay una tercera opción: «respetar el orden de las filas» no
        existe en el widget, y suponer que sí fue el error que dejó los
        diámetros en orden alfabético.
        """
        setups = form_mod.desplegables_encadenados(self.capas)
        self.assertTrue(setups["clase"].config()["OrderByValue"])
        self.assertTrue(setups["nominal"].config()["OrderByValue"])
        self.assertEqual(setups["nominal"].config()["Value"], "etiqueta")
        self.assertEqual(setups["clase"].config()["Value"], "etiqueta")

    def test_las_etiquetas_ordenan_los_diametros_de_menor_a_mayor(self):
        """Ordenadas como texto, que es lo único que hace el widget."""
        tabla = self.capas["cat_tuberias"]
        for material, clase in (("PE 80", "PN 7.5"), ("PVC", "C-10")):
            with self.subTest(material=material, clase=clase):
                filas = [
                    (f["etiqueta"], f["de_mm"])
                    for f in tabla.getFeatures()
                    if f["material"] == material and f["clase"] == clase
                ]
                self.assertGreater(len(filas), 5)
                por_etiqueta = [de for _e, de in sorted(filas)]
                self.assertEqual(
                    por_etiqueta, sorted(por_etiqueta),
                    f"el desplegable saldría desordenado: {sorted(filas)[:6]}",
                )

    def test_las_etiquetas_ordenan_las_clases_por_presion(self):
        tabla = self.capas["cat_clases"]
        for material in ("PE 80", "PVC"):
            with self.subTest(material=material):
                filas = [
                    (f["etiqueta"], f["pn_bar"])
                    for f in tabla.getFeatures()
                    if f["material"] == material
                ]
                por_etiqueta = [pn for _e, pn in sorted(filas)]
                self.assertEqual(por_etiqueta, sorted(por_etiqueta))

    def test_las_etiquetas_se_rellenan_con_ceros_y_no_con_espacios(self):
        """QGIS compara con `localeAwareCompare`, y ahí el espacio puede tener
        peso ignorable según la intercalación; el cero no depende de nada."""
        tabla = self.capas["cat_tuberias"]
        cortas = [
            f["etiqueta"] for f in tabla.getFeatures() if f["de_mm"] < 100
        ]
        self.assertTrue(cortas)
        for etiqueta in cortas:
            with self.subTest(etiqueta=etiqueta):
                self.assertTrue(etiqueta.startswith("0"), etiqueta)
                self.assertFalse(etiqueta.startswith(" "), etiqueta)

    def test_el_pvc_conserva_la_llamada_en_pulgadas(self):
        """El exterior en mm ordena; las pulgadas son como se pide en obra."""
        tabla = self.capas["cat_tuberias"]
        etiquetas = {
            f["nominal"]: f["etiqueta"]
            for f in tabla.getFeatures()
            if f["material"] == "PVC" and f["clase"] == "C-10"
        }
        self.assertEqual(etiquetas['4"'], '110 mm · 4"')
        self.assertEqual(etiquetas['1"'], '032 mm · 1"')

    def test_si_falta_una_tabla_no_se_encadena_nada(self):
        """Mejor la lista completa que un desplegable que apunta al vacío."""
        del self.capas["cat_clases"]
        self.assertEqual(form_mod.desplegables_encadenados(self.capas), {})
        self.assertEqual(form_mod.desplegables_encadenados({}), {})

    def test_el_formulario_usa_los_encadenados_cuando_estan(self):
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        form_mod.configurar(capa, "tramos", catalogo=self.cat, capas_catalogo=self.capas)
        self.assertEqual(capa.widgets["material"].type(), "ValueRelation")
        self.assertEqual(capa.widgets["clase"].type(), "ValueRelation")
        self.assertEqual(capa.widgets["nominal"].type(), "ValueRelation")

    def test_sin_tablas_el_formulario_cae_en_la_lista_fija(self):
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        form_mod.configurar(capa, "tramos", catalogo=self.cat)
        self.assertEqual(capa.widgets["material"].type(), "ValueMap")

    def test_el_diametro_interior_sigue_saliendo_de_la_expresion(self):
        """Los desplegables dan la comodidad; el número lo da la expresión.

        Se mantiene así a propósito: la expresión no mira ninguna capa, de modo
        que el diámetro se rellena aunque las tablas del catálogo no estén
        cargadas en el proyecto.
        """
        capa = Capa(CAMPOS_TRAMOS, "red_tramos")
        form_mod.configurar(capa, "tramos", catalogo=self.cat, capas_catalogo=self.capas)
        i = capa.fields().indexOf("di_mm")
        self.assertTrue(capa.defaultValueDefinition(i).applyOnUpdate())


class TestEsquemaDeLosDobles(unittest.TestCase):
    """Las capas falsas tienen que tener los mismos campos que las de verdad.

    Van escritas a mano —`capas.py` importa `qgis.core`, que aquí todavía no
    existe cuando se cargan los dobles—, así que pueden quedarse atrás. Y cuando
    se quedan atrás no fallan: `volcar_resultados` salta los campos que no
    encuentra, de modo que un campo nuevo se escribiría en el vacío y todas las
    pruebas seguirían en verde. Pasó con `hf_c_m` y `hf_l_m`.
    """

    def test_los_campos_de_los_dobles_son_los_del_esquema_real(self):
        for cual, dobles in (
            ("nodos", CAMPOS_NODOS),
            ("tramos", CAMPOS_TRAMOS),
            ("sectores", CAMPOS_SECTORES),
        ):
            with self.subTest(capa=cual):
                reales = ["fid"] + [n for n, *_ in capas_mod.ESQUEMAS[cual]]
                self.assertEqual(list(dobles), reales)


class TestVolcarResultados(unittest.TestCase):
    """Lo que el cálculo escribe en `red_tramos`."""

    def _con_resultados(self):
        from agroft_hidraulica.gis import resultados as res_mod

        nodos, tramos = lateral(n=2, sep=10.0)
        red = red_de(nodos, tramos)
        for i, t in enumerate(red.tramos.values(), start=1):
            t.caudal_m3s, t.velocidad = 0.0004288, 1.238
            t.hf_continua, t.hf_local_m = 6.5545, 0.6554
            t.hf = t.hf_continua + t.hf_local_m
            t.grad_hidraulico = 1000.0 * t.hf_continua / t.longitud
        res_mod.volcar_resultados(nodos, tramos, red)
        return nodos, tramos

    def _valor(self, capa, tid, campo):
        for f in capa.getFeatures():
            if f["id"] == tid:
                return f[campo]
        return None

    def test_la_perdida_se_guarda_separada_en_friccion_y_accesorios(self):
        """Sin esto, el desglose se calcularía y no llegaría a ninguna parte."""
        _nodos, tramos = self._con_resultados()
        self.assertAlmostEqual(self._valor(tramos, "T1", "hf_c_m"), 6.5545, places=4)
        self.assertAlmostEqual(self._valor(tramos, "T1", "hf_l_m"), 0.6554, places=4)
        self.assertAlmostEqual(self._valor(tramos, "T1", "hf_m"), 7.2099, places=4)

    def test_las_dos_partes_suman_el_total_en_la_capa(self):
        _nodos, tramos = self._con_resultados()
        c = self._valor(tramos, "T1", "hf_c_m")
        l = self._valor(tramos, "T1", "hf_l_m")
        self.assertAlmostEqual(c + l, self._valor(tramos, "T1", "hf_m"), places=3)

    def test_el_gradiente_guardado_es_el_de_friccion(self):
        _nodos, tramos = self._con_resultados()
        j = self._valor(tramos, "T1", "j_mkm")
        c = self._valor(tramos, "T1", "hf_c_m")
        largo = self._valor(tramos, "T1", "longitud")
        self.assertAlmostEqual(j, 1000.0 * c / largo, places=2)

    def test_un_proyecto_anterior_sin_esos_campos_calcula_igual(self):
        """Un GeoPackage de la 0.8 no los tiene y no por eso deja de funcionar."""
        from agroft_hidraulica.gis import resultados as res_mod
        from dobles_qgis import Capa

        campos = [c for c in CAMPOS_TRAMOS if c not in ("hf_c_m", "hf_l_m")]
        nodos, _t = lateral(n=2, sep=10.0)
        viejos = Capa(campos, "red_tramos")
        for f in _t.getFeatures():
            nuevo = type(f)(viejos.fields())
            nuevo.setGeometry(f.geometry())
            for c in campos:
                nuevo[c] = f[c]
            viejos.dataProvider().addFeatures([nuevo])
        red = red_de(nodos, viejos)
        for t in red.tramos.values():
            t.caudal_m3s, t.velocidad = 0.0004288, 1.238
            t.hf_continua, t.hf_local_m, t.hf = 6.5545, 0.6554, 7.2099
            t.grad_hidraulico = 91.0
        res_mod.volcar_resultados(nodos, viejos, red)
        self.assertAlmostEqual(self._valor(viejos, "T1", "hf_m"), 7.2099, places=4)
        self.assertEqual(viejos.fields().indexOf("hf_c_m"), -1)


class TestLectorDeGeometria(unittest.TestCase):
    """`_puntos` se llama con nodos y con tramos, y tiene que servir para los dos.

    Cuando solo leía polilíneas, «Ajustar longitud» reventaba en su primera
    línea útil —la que lee el nodo de arranque— con «Point geometry cannot be
    converted to a polyline. Only single line or curve types are permitted.».
    Las pruebas no lo veían porque el doble de geometría devolvía sus puntos
    fuese cual fuese el tipo, que es justo lo que PyQGIS no hace.
    """

    def test_lee_la_traza_de_un_tramo(self):
        from dobles_qgis import Geometria, PuntoXY

        g = Geometria.fromPolylineXY([PuntoXY(0, 0), PuntoXY(10, 0)])
        self.assertEqual(ed._puntos(g), [(0.0, 0.0), (10.0, 0.0)])

    def test_lee_tambien_la_posicion_de_un_nodo(self):
        from dobles_qgis import Geometria, PuntoXY

        g = Geometria.fromPointXY(PuntoXY(7.0, 3.0))
        self.assertEqual(ed._puntos(g), [(7.0, 3.0)])
        self.assertEqual(ed._punto(g), (7.0, 3.0))

    def test_sin_geometria_no_hay_punto(self):
        self.assertEqual(ed._puntos(None), [])
        self.assertIsNone(ed._punto(None))

    def test_el_doble_falla_como_pyqgis_ante_el_lector_equivocado(self):
        """Si dejara de fallar, el fallo del usuario volvería a pasar inadvertido."""
        from dobles_qgis import Geometria, PuntoXY

        punto_g = Geometria.fromPointXY(PuntoXY(1.0, 2.0))
        with self.assertRaises(TypeError):
            punto_g.asPolyline()
        linea_g = Geometria.fromPolylineXY([PuntoXY(0, 0), PuntoXY(1, 1)])
        with self.assertRaises(TypeError):
            linea_g.asPoint()


class TestAnclaje(unittest.TestCase):
    """Por qué extremo se ancla el tramo al estirarlo.

    Estirar es escalar por el propio eje: uno de los dos extremos se queda fijo
    y el otro se mueve. La red de referencia es un lateral recto sobre el eje X:

        F1(0) --T1-- E1(5) --T2-- E2(10) --T3-- E3(15)

    y siempre se ajusta T2 de 5 a 8 m, para poder comparar los tres modos sobre
    exactamente el mismo cambio.
    """

    def _lateral(self):
        nodos, tramos = lateral(n=3, sep=5.0)
        return nodos, tramos, red_de(nodos, tramos)

    def test_anclando_arriba_se_mueve_el_final_y_lo_que_cuelga(self):
        nodos, tramos, red = self._lateral()
        res = ed.ajustar_longitud(nodos, tramos, red, ["T2"], 8.0, ed.Anclaje.ARRIBA)
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(punto(nodos, "F1")[0], 0.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E1")[0], 5.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E2")[0], 13.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E3")[0], 18.0, places=6)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T3"]), 5.0, places=6)

    def test_anclando_abajo_en_bloque_se_mueve_la_red_hacia_la_fuente(self):
        """El reflejo exacto: ninguna tubería cambia de longitud sin pedirlo."""
        nodos, tramos, red = self._lateral()
        res = ed.ajustar_longitud(
            nodos, tramos, red, ["T2"], 8.0, ed.Anclaje.ABAJO_BLOQUE
        )
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(punto(nodos, "E2")[0], 10.0, places=6, msg="el ancla se movió")
        self.assertAlmostEqual(punto(nodos, "E3")[0], 15.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E1")[0], 2.0, places=6)
        self.assertAlmostEqual(punto(nodos, "F1")[0], -3.0, places=6)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T2"]), 8.0, places=6)
        self.assertAlmostEqual(
            ed.longitud_de(tramos, ["T1"]), 5.0, places=6,
            msg="T1 cambió de longitud sin que nadie se lo pidiera",
        )
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T3"]), 5.0, places=6)

    def test_anclando_abajo_la_tuberia_de_arriba_absorbe_y_nada_mas_se_mueve(self):
        nodos, tramos, red = self._lateral()
        res = ed.ajustar_longitud(
            nodos, tramos, red, ["T2"], 8.0, ed.Anclaje.ABAJO_ABSORBE
        )
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(punto(nodos, "F1")[0], 0.0, places=6, msg="se movió la fuente")
        self.assertAlmostEqual(punto(nodos, "E1")[0], 2.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E2")[0], 10.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E3")[0], 15.0, places=6)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T2"]), 8.0, places=6)
        self.assertAlmostEqual(
            ed.longitud_de(tramos, ["T1"]), 2.0, places=6, msg="T1 no absorbió"
        )
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T3"]), 5.0, places=6)

    def test_al_absorber_se_dice_que_tuberia_cambio_y_cuanto(self):
        """Cambia una tubería que el usuario no seleccionó: hay que decirlo."""
        nodos, tramos, red = self._lateral()
        res = ed.ajustar_longitud(
            nodos, tramos, red, ["T2"], 8.0, ed.Anclaje.ABAJO_ABSORBE
        )
        texto = " ".join(res.mensajes)
        self.assertIn("T1", texto)
        self.assertIn("5.00", texto)
        self.assertIn("2.00", texto)

    def test_absorber_no_vale_si_el_arranque_es_la_fuente(self):
        nodos, tramos, red = self._lateral()
        res = ed.ajustar_longitud(
            nodos, tramos, red, ["T1"], 8.0, ed.Anclaje.ABAJO_ABSORBE
        )
        self.assertFalse(res.ok)
        self.assertIn("fuente", " ".join(res.mensajes))
        self.assertAlmostEqual(punto(nodos, "F1")[0], 0.0, places=6, msg="tocó la red igual")
        self.assertAlmostEqual(punto(nodos, "E1")[0], 5.0, places=6)

    def test_absorber_se_niega_antes_de_dejar_la_tuberia_de_arriba_en_nada(self):
        """Estirar T2 hasta 15 dejaría T1 en −5 m: eso no es acortar, es romper."""
        nodos, tramos, red = self._lateral()
        res = ed.ajustar_longitud(
            nodos, tramos, red, ["T2"], 15.0, ed.Anclaje.ABAJO_ABSORBE
        )
        self.assertFalse(res.ok)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T2"]), 5.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E1")[0], 5.0, places=6)

    def test_los_tres_modos_dejan_la_misma_longitud_pedida(self):
        for modo in (ed.Anclaje.ARRIBA, ed.Anclaje.ABAJO_BLOQUE, ed.Anclaje.ABAJO_ABSORBE):
            with self.subTest(modo=modo):
                nodos, tramos, red = self._lateral()
                res = ed.ajustar_longitud(nodos, tramos, red, ["T2"], 8.0, modo)
                self.assertTrue(res.ok, res.mensajes)
                self.assertAlmostEqual(ed.longitud_de(tramos, ["T2"]), 8.0, places=6)

    def test_el_anclaje_por_omision_es_el_de_siempre(self):
        """Quien llame sin decir nada debe obtener lo que obtenía antes."""
        nodos, tramos, red = self._lateral()
        ed.ajustar_longitud(nodos, tramos, red, ["T2"], 8.0)
        self.assertAlmostEqual(punto(nodos, "E1")[0], 5.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E2")[0], 13.0, places=6)

    def test_absorber_funciona_con_la_tuberia_dibujada_al_reves(self):
        """`nodo_ini` no es siempre el primer vértice de la línea."""
        from dobles_qgis import Geometria, PuntoXY

        nodos, tramos, red = self._lateral()
        for f in tramos.getFeatures():
            if f["id"] == "T1":
                tramos.dataProvider().changeGeometryValues(
                    {f.id(): Geometria.fromPolylineXY([PuntoXY(5, 0), PuntoXY(0, 0)])}
                )
        res = ed.ajustar_longitud(
            nodos, tramos, red, ["T2"], 8.0, ed.Anclaje.ABAJO_ABSORBE
        )
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T1"]), 2.0, places=6)

    def test_mover_extremo_no_adivina_cuando_ningun_extremo_coincide(self):
        recta = [(0.0, 0.0), (10.0, 0.0)]
        self.assertIsNone(ed._mover_extremo(recta, (5.0, 0.0), (7.0, 0.0)))
        pts, se_paso = ed._mover_extremo(recta, (10.0, 0.0), (7.0, 0.0))
        self.assertEqual(pts, [(0.0, 0.0), (7.0, 0.0)])
        self.assertFalse(se_paso)

    def test_mover_extremo_avisa_cuando_el_extremo_cruza_al_otro_lado(self):
        """Una tubería de 0 a −5 mide 5 m igual que una de 0 a 5.

        Por eso el aviso no puede salir de la longitud: hay que mirar si la
        dirección se invirtió.
        """
        recta = [(0.0, 0.0), (10.0, 0.0)]
        pts, se_paso = ed._mover_extremo(recta, (10.0, 0.0), (-5.0, 0.0))
        self.assertTrue(se_paso)
        self.assertAlmostEqual(geo.longitud(pts), 5.0, places=6)


class TestAjustarLongitud(unittest.TestCase):
    def test_ajusta_un_tramo_leyendo_el_nodo_de_arranque(self):
        """Regresión: aquí es donde saltaba el TypeError del lector de líneas."""
        nodos, tramos = lateral(n=2, sep=5.0)
        red = red_de(nodos, tramos)
        res = ed.ajustar_longitud(nodos, tramos, red, ["T1"], 9.0)
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(punto(nodos, "F1")[0], 0.0, places=6)

    def test_estira_hasta_la_longitud_pedida(self):
        nodos, tramos = lateral(n=3, sep=5.0)          # 15 m en total
        red = red_de(nodos, tramos)
        res = ed.ajustar_longitud(nodos, tramos, red, ["T1"], 8.0)
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T1"]), 8.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E1")[0], 8.0, places=6)

    def test_arrastra_lo_que_cuelga_aguas_abajo(self):
        nodos, tramos = lateral(n=3, sep=5.0)
        red = red_de(nodos, tramos)
        ed.ajustar_longitud(nodos, tramos, red, ["T1"], 8.0)
        # E2 y E3 se desplazan los mismos 3 m, sin estirarse
        self.assertAlmostEqual(punto(nodos, "E2")[0], 13.0, places=6)
        self.assertAlmostEqual(punto(nodos, "E3")[0], 18.0, places=6)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T2"]), 5.0, places=6)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T3"]), 5.0, places=6)

    def test_acorta_una_cadena_de_varios_tramos(self):
        nodos, tramos = lateral(n=4, sep=5.0)
        red = red_de(nodos, tramos)
        res = ed.ajustar_longitud(nodos, tramos, red, ["T1", "T2", "T3"], 7.5)
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T1", "T2", "T3"]), 7.5, places=6)
        # el reparto interno se conserva en proporción
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T1"]), 2.5, places=6)
        self.assertAlmostEqual(punto(nodos, "E4")[0], 7.5 + 5.0, places=6)

    def test_actualiza_el_atributo_longitud(self):
        nodos, tramos = lateral(n=2, sep=5.0)
        red = red_de(nodos, tramos)
        ed.ajustar_longitud(nodos, tramos, red, ["T1"], 12.0)
        f = [x for x in tramos.getFeatures() if x["id"] == "T1"][0]
        self.assertAlmostEqual(f["longitud"], 12.0, places=3)

    def test_conserva_la_traza_de_un_tramo_quebrado(self):
        nodos = Capa(CAMPOS_NODOS, "red_nodos")
        tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        _nodo(nodos, "F1", 0.0, 0.0, TipoNodo.RESERVORIO, None, carga_fija=130.0)
        _nodo(nodos, "N1", 10.0, 10.0, TipoNodo.UNION, None)
        _tramo(tramos, "T1", "F1", "N1", [(0, 0), (10, 0), (10, 10)], TipoTramo.MATRIZ)
        red = red_de(nodos, tramos)
        ed.ajustar_longitud(nodos, tramos, red, ["T1"], 10.0)   # de 20 a 10 m
        f = [x for x in tramos.getFeatures() if x["id"] == "T1"][0]
        pts = [(p.x(), p.y()) for p in f.geometry().asPolyline()]
        self.assertEqual(len(pts), 3, "se perdió el quiebre")
        self.assertAlmostEqual(pts[1][0], 5.0, places=6)
        self.assertAlmostEqual(ed.longitud_de(tramos, ["T1"]), 10.0, places=6)

    def test_una_seleccion_que_no_es_cadena_se_rechaza(self):
        nodos, tramos = lateral(n=4)
        red = red_de(nodos, tramos)
        res = ed.ajustar_longitud(nodos, tramos, red, ["T1", "T3"], 9.0)
        self.assertFalse(res.ok)
        self.assertIn("continuo", res.mensajes[0])

    def test_longitud_negativa_se_rechaza(self):
        nodos, tramos = lateral(n=2)
        red = red_de(nodos, tramos)
        self.assertFalse(ed.ajustar_longitud(nodos, tramos, red, ["T1"], -3.0).ok)

    def test_la_misma_longitud_no_toca_nada(self):
        nodos, tramos = lateral(n=2, sep=5.0)
        red = red_de(nodos, tramos)
        antes = punto(nodos, "E2")
        res = ed.ajustar_longitud(nodos, tramos, red, ["T1"], 5.0)
        self.assertTrue(res.ok)
        self.assertEqual(punto(nodos, "E2"), antes)

    def test_devuelve_la_traza_nueva_para_rehacer_el_lateral(self):
        nodos, tramos = lateral(n=2, sep=5.0)
        red = red_de(nodos, tramos)
        res = ed.ajustar_longitud(nodos, tramos, red, ["T1", "T2"], 20.0)
        self.assertAlmostEqual(geo.longitud(res.polilinea), 20.0, places=6)
        self.assertEqual(res.polilinea[0], (0.0, 0.0))


class TestBorrarCadena(unittest.TestCase):
    def test_borra_los_tramos_y_los_nodos_interiores(self):
        nodos, tramos = lateral(n=3)
        red = red_de(nodos, tramos)
        n_borrados, t_borrados = ed.borrar_cadena(nodos, tramos, red, ["T1", "T2", "T3"])
        self.assertEqual((n_borrados, t_borrados), (3, 3))
        ids = [f["id"] for f in nodos.getFeatures()]
        self.assertEqual(ids, ["F1"], "se borró el nodo de arranque")
        self.assertEqual(tramos.getFeatures(), [])


class TestFormularios(unittest.TestCase):
    """El esquema del formulario tiene que cubrir el de las capas.

    Si mañana se añade un campo a `capas.py` y se olvida aquí, el formulario lo
    dejaría sin alias y sin pestaña. Estas comprobaciones lo detectan.
    """

    CASOS = (
        ("nodos", capas_mod.CAMPOS_NODOS),
        ("tramos", capas_mod.CAMPOS_TRAMOS),
        ("sectores", capas_mod.CAMPOS_SECTORES),
    )

    def test_todos_los_campos_tienen_alias(self):
        for cuales, definicion in self.CASOS:
            alias = form_mod.ESQUEMA[cuales][0]
            faltan = [n for n, *_ in definicion if n not in alias]
            self.assertEqual(faltan, [], f"sin alias en «{cuales}»: {faltan}")

    def test_todos_los_campos_estan_en_alguna_pestana(self):
        for cuales, definicion in self.CASOS:
            en_pestanas = set(form_mod.campos_de(form_mod.ESQUEMA[cuales][2]))
            faltan = [n for n, *_ in definicion if n not in en_pestanas]
            self.assertEqual(faltan, [], f"sin pestaña en «{cuales}»: {faltan}")

    def test_ningun_campo_se_repite_en_dos_sitios(self):
        for cuales, _definicion in self.CASOS:
            nombres = form_mod.campos_de(form_mod.ESQUEMA[cuales][2])
            repetidos = [n for n in set(nombres) if nombres.count(n) > 1]
            self.assertEqual(repetidos, [], f"repetidos en «{cuales}»: {repetidos}")

    def test_las_pestanas_de_primer_nivel_son_pestanas(self):
        """Desde QGIS 3.32 un contenedor nace como grupo: hay que pedir Tab."""
        for cuales, _definicion in self.CASOS:
            for pestana in form_mod.ESQUEMA[cuales][2]:
                self.assertEqual(pestana.tipo, "tab", f"«{pestana.titulo}» en {cuales}")

    def test_los_grupos_condicionales_miran_al_campo_tipo(self):
        """Si la expresión no habla de «tipo», el campo no está en el formulario."""
        def recorrer(nodos):
            for n in nodos:
                if n.visible:
                    self.assertIn('"tipo"', n.visible, f"en «{n.titulo}»")
                recorrer(n.hijos)

        for cuales, _definicion in self.CASOS:
            recorrer(form_mod.ESQUEMA[cuales][2])

    def test_la_tuberia_no_se_ve_ni_en_la_bomba_ni_en_la_valvula(self):
        """Ninguna de las dos es un tubo: enseñarles diámetro interior y
        rugosidad invita a rellenar campos que no se usan."""
        tramos = {c.titulo: c for c in form_mod.ESQUEMA["tramos"][2]}
        self.assertEqual(tramos["Bomba"].visible, form_mod.ES_BOMBA)
        self.assertEqual(tramos["Válvula"].visible, form_mod.ES_VALVULA)
        self.assertEqual(tramos["Tubería"].visible, form_mod.ES_TUBERIA)
        self.assertIn("bomba", form_mod.ES_TUBERIA)
        self.assertIn("valvula", form_mod.ES_TUBERIA)
        self.assertIn("curva", tramos["Bomba"].nombres())
        self.assertIn("consigna", tramos["Válvula"].nombres())
        self.assertIn("di_mm", tramos["Tubería"].nombres())
        self.assertNotIn("curva", tramos["Tubería"].nombres())
        self.assertNotIn("consigna", tramos["Tubería"].nombres())

    def test_el_tanque_ensena_sus_niveles_y_solo_el(self):
        nodos = {c.titulo: c for c in form_mod.ESQUEMA["nodos"][2]}
        grupos = {g.titulo: g for g in nodos["Terreno"].hijos}
        self.assertEqual(grupos["Tanque"].visible, form_mod.ES_TANQUE)
        self.assertEqual(
            set(grupos["Tanque"].nombres()),
            {"niv_ini", "niv_min", "niv_max", "diam_tq", "vol_min"},
        )
        self.assertNotIn("niv_ini", grupos["Origen del agua"].nombres())

    def test_el_emisor_solo_se_ve_en_los_nodos_de_consumo(self):
        nodos = {c.titulo: c for c in form_mod.ESQUEMA["nodos"][2]}
        self.assertEqual(nodos["Consumo"].visible, form_mod.ES_CONSUMO)
        grupo = nodos["Consumo"].hijos[0]
        self.assertEqual(grupo.visible, form_mod.ES_EMISOR)
        self.assertIn("q_nom_lh", grupo.nombres())

    def test_la_carga_fija_solo_en_los_nodos_de_origen(self):
        nodos = {c.titulo: c for c in form_mod.ESQUEMA["nodos"][2]}
        grupo = nodos["Terreno"].hijos[0]
        self.assertEqual(grupo.visible, form_mod.ES_FUENTE)
        self.assertEqual(grupo.campos, ["carga_fija"])
        self.assertIn("cota", nodos["Terreno"].campos)

    def test_las_expresiones_nombran_tipos_que_existen(self):
        import re

        valores_nodo = {v for _e, v in form_mod.TIPOS_NODO}
        valores_tramo = {v for _e, v in form_mod.TIPOS_TRAMO}
        for expresion, validos in (
            (form_mod.ES_FUENTE, valores_nodo),
            (form_mod.ES_CONSUMO, valores_nodo),
            (form_mod.ES_EMISOR, valores_nodo),
            (form_mod.ES_TANQUE, valores_nodo),
            (form_mod.ES_BOMBA, valores_tramo),
            (form_mod.ES_VALVULA, valores_tramo),
            (form_mod.ES_TUBERIA, valores_tramo),
        ):
            citados = set(re.findall(r"'([a-z_]+)'", expresion))
            self.assertTrue(citados)
            self.assertEqual(citados - validos, set(), f"en {expresion}")

    def test_el_esquema_no_nombra_campos_inexistentes(self):
        for cuales, definicion in self.CASOS:
            reales = {n for n, *_ in definicion}
            alias, rangos, pestanas = form_mod.ESQUEMA[cuales]
            sobran = (set(alias) | set(rangos) | set(form_mod.campos_de(pestanas))) - reales
            self.assertEqual(sobran, set(), f"campos inventados en «{cuales}»: {sobran}")

    def test_los_resultados_del_calculo_van_en_solo_lectura(self):
        for campo in ("presion", "carga", "q_emit_lh"):
            self.assertIn(campo, form_mod.SOLO_LECTURA["nodos"])
        for campo in ("q_ls", "v_ms", "hf_m", "j_mkm"):
            self.assertIn(campo, form_mod.SOLO_LECTURA["tramos"])

    def test_los_desplegables_cubren_los_tipos_del_modelo(self):
        valores_nodo = {v for _e, v in form_mod.TIPOS_NODO}
        self.assertEqual({t.value for t in TipoNodo} - valores_nodo, set())
        valores_tramo = {v for _e, v in form_mod.TIPOS_TRAMO}
        self.assertEqual({t.value for t in TipoTramo} - valores_tramo, set())


class TestFormularioConstruido(unittest.TestCase):
    """Lo que de verdad queda en la capa, no solo el esquema en Python.

    Es la prueba que faltaba: la primera versión creaba los contenedores sin
    fijarles el tipo y QGIS 3.32+ los dibuja como grupos apilados, no como
    pestañas. Aquí el doble nace como grupo igual que el original.
    """

    def _configurar(self, campos, cuales, nombre):
        capa = Capa(campos, nombre)
        avisos = form_mod.configurar(capa, cuales, catalogo=catalogo_por_defecto())
        return capa, avisos

    def test_las_pestanas_quedan_como_pestanas(self):
        capa, avisos = self._configurar(
            [n for n, *_ in capas_mod.CAMPOS_TRAMOS], "tramos", "red_tramos"
        )
        from dobles_qgis import TipoContenedor

        tabs = capa.editFormConfig().tabs()
        self.assertEqual(
            [t.name() for t in tabs],
            ["Identificación", "Tubería", "Bomba", "Válvula", "Resultados"],
        )
        for t in tabs:
            self.assertEqual(t.type(), TipoContenedor.Tab, f"«{t.name()}» no es pestaña")
        self.assertEqual(avisos, [])

    def test_la_disposicion_es_la_de_arrastrar_y_soltar(self):
        capa, _a = self._configurar(
            [n for n, *_ in capas_mod.CAMPOS_NODOS], "nodos", "red_nodos"
        )
        from dobles_qgis import ConfigFormulario

        self.assertEqual(capa.editFormConfig().layout(), ConfigFormulario.TabLayout)

    def test_la_pestana_de_bomba_lleva_su_condicion(self):
        capa, _a = self._configurar(
            [n for n, *_ in capas_mod.CAMPOS_TRAMOS], "tramos", "red_tramos"
        )
        por_nombre = {t.name(): t for t in capa.editFormConfig().tabs()}
        self.assertEqual(
            por_nombre["Bomba"].visibilityExpression().expression().expression(),
            form_mod.ES_BOMBA,
        )
        self.assertEqual(
            por_nombre["Tubería"].visibilityExpression().expression().expression(),
            form_mod.ES_TUBERIA,
        )
        self.assertEqual(
            por_nombre["Válvula"].visibilityExpression().expression().expression(),
            form_mod.ES_VALVULA,
        )
        self.assertEqual(
            por_nombre["Identificación"].visibilityExpression().expression().expression(),
            "",
            "la identificación se ve siempre",
        )

    def test_hay_filas_dentro_de_las_pestanas(self):
        from dobles_qgis import TipoContenedor

        capa, _a = self._configurar(
            [n for n, *_ in capas_mod.CAMPOS_TRAMOS], "tramos", "red_tramos"
        )
        por_nombre = {t.name(): t for t in capa.editFormConfig().tabs()}
        filas = [
            c for c in por_nombre["Tubería"].contenedores()
            if c.type() == TipoContenedor.Row
        ]
        self.assertGreaterEqual(len(filas), 3)
        self.assertIn("material", filas[0].campos())

    def test_los_campos_llegan_todos_a_alguna_pestana(self):
        capa, _a = self._configurar(
            [n for n, *_ in capas_mod.CAMPOS_TRAMOS], "tramos", "red_tramos"
        )
        colocados = set()
        for t in capa.editFormConfig().tabs():
            colocados.update(t.campos())
        self.assertEqual(
            {n for n, *_ in capas_mod.CAMPOS_TRAMOS} - colocados, set()
        )

    def test_fid_no_aparece_en_el_formulario(self):
        """Es la clave del GeoPackage, no un dato del proyecto."""
        campos = ["fid"] + [n for n, *_ in capas_mod.CAMPOS_TRAMOS]
        capa, _a = self._configurar(campos, "tramos", "red_tramos")
        colocados = set()
        for t in capa.editFormConfig().tabs():
            colocados.update(t.campos())
        self.assertNotIn("fid", colocados)
        self.assertNotIn("Otros", [t.name() for t in capa.editFormConfig().tabs()])

    def test_un_campo_desconocido_no_se_pierde(self):
        campos = [n for n, *_ in capas_mod.CAMPOS_TRAMOS] + ["observacion_propia"]
        capa, _a = self._configurar(campos, "tramos", "red_tramos")
        otros = [t for t in capa.editFormConfig().tabs() if t.name() == "Otros"]
        self.assertEqual(len(otros), 1)
        self.assertIn("observacion_propia", otros[0].campos())

    def test_los_resultados_quedan_en_solo_lectura(self):
        campos = [n for n, *_ in capas_mod.CAMPOS_TRAMOS]
        capa, _a = self._configurar(campos, "tramos", "red_tramos")
        config = capa.editFormConfig()
        for nombre in ("q_ls", "v_ms", "hf_m", "j_mkm"):
            self.assertTrue(config.readOnly(campos.index(nombre)), nombre)
        self.assertFalse(config.readOnly(campos.index("longitud")))

    def test_alias_unidades_y_desplegables(self):
        campos = [n for n, *_ in capas_mod.CAMPOS_TRAMOS]
        capa, _a = self._configurar(campos, "tramos", "red_tramos")
        self.assertEqual(capa.alias["c_hw"], "C de Hazen-Williams")
        self.assertEqual(capa.widgets["di_mm"].type(), "Range")
        self.assertEqual(capa.widgets["di_mm"].config()["Suffix"], " mm")
        self.assertEqual(capa.widgets["tipo"].type(), "ValueMap")
        self.assertEqual(capa.widgets["material"].type(), "ValueMap")
        self.assertEqual(capa.widgets["abierto"].type(), "CheckBox")
        self.assertEqual(capa.expresion_visualizacion, '"id"')

    def test_una_capa_a_la_que_le_faltan_campos_no_revienta(self):
        capa, avisos = self._configurar(["id", "tipo", "longitud"], "tramos", "red_tramos")
        nombres = [t.name() for t in capa.editFormConfig().tabs()]
        self.assertIn("Identificación", nombres)
        self.assertNotIn("Bomba", nombres, "no había ningún campo de bomba")
        self.assertEqual(avisos, [])

    def test_los_nodos_tambien_quedan_en_pestanas(self):
        from dobles_qgis import TipoContenedor

        capa, avisos = self._configurar(
            [n for n, *_ in capas_mod.CAMPOS_NODOS], "nodos", "red_nodos"
        )
        tabs = capa.editFormConfig().tabs()
        self.assertEqual(
            [t.name() for t in tabs],
            ["Identificación", "Terreno", "Consumo", "Resultados"],
        )
        self.assertTrue(all(t.type() == TipoContenedor.Tab for t in tabs))
        self.assertEqual(avisos, [])


class TestEstadoDeLosEmisoresEnLaCapa(unittest.TestCase):
    """`volcar_resultados` escribe q_pct y estado_em, y salta si no existen."""

    def test_se_escriben_los_dos_campos(self):
        from agroft_hidraulica.core import solver as solver_mod
        from agroft_hidraulica.gis import resultados as res_mod

        nodos, tramos = lateral(n=4)
        red = red_de(nodos, tramos)
        solver_mod.resolver(red)
        res_mod.volcar_resultados(nodos, tramos, red)
        emisores = [f for f in nodos.getFeatures() if f["tipo"] == "emisor"]
        self.assertTrue(emisores)
        for f in emisores:
            self.assertIn(f["estado_em"], ("bajo mínimo", "en rango", "sobre máximo"))
            self.assertIsNotNone(f["q_pct"])
        fuente = [f for f in nodos.getFeatures() if f["id"] == "F1"][0]
        self.assertIsNone(fuente["estado_em"])

    def test_una_capa_vieja_sin_los_campos_no_revienta(self):
        from agroft_hidraulica.core import solver as solver_mod
        from agroft_hidraulica.gis import resultados as res_mod

        nodos, tramos = lateral(n=2)
        nodos.campos = type(nodos.campos)(
            [c for c in nodos.campos.names() if c not in ("q_pct", "estado_em")]
        )
        red = red_de(nodos, tramos)
        solver_mod.resolver(red)
        res_mod.volcar_resultados(nodos, tramos, red)
        self.assertIsNotNone([f for f in nodos.getFeatures() if f["id"] == "E1"][0]["presion"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
