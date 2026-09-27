"""Sectorizar de verdad: recortar contra el lindero, fundir y escribir.

    python3 tests/test_sectorizar_gis.py

`core.sectorizar` decide el reparto y se prueba aparte, sin geometría. Lo que
falta por probar es la otra mitad: que al recortar la rejilla contra un lindero
irregular no se pierda ni se duplique un metro cuadrado, y que lo que se escriba
en la capa sea lo que se decidió.

Para eso hace falta un motor de geometría de verdad, y aquí se usa **shapely**,
que por dentro es GEOS: la misma biblioteca que usa QGIS para
`QgsGeometry.intersection`. No es una imitación del comportamiento, es el mismo
comportamiento con otra envoltura — que es la única clase de doble que sirve
para esto. Un recorte escrito a mano pasaría estas pruebas y fallaría en el
primer lote cóncavo de verdad.

Si shapely no está instalado —no es dependencia del plugin— las pruebas se
saltan y queda lo que se puede comprobar sin él.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

import dobles_qgis as D                                      # noqa: E402

D.instalar()
D.instalar_pyqt()

from agroft_hidraulica.core import sectorizar as sec         # noqa: E402
from agroft_hidraulica.gis import sectorizar as gis_sec      # noqa: E402

try:
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.ops import unary_union
    from shapely.validation import make_valid

    HAY_SHAPELY = True
except ImportError:  # pragma: no cover - depende del entorno
    HAY_SHAPELY = False


# ---------------------------------------------------------------------------
# QgsGeometry sobre GEOS, con la misma interfaz que usa el módulo
# ---------------------------------------------------------------------------


class GeomGEOS:
    """Lo que `gis.sectorizar` le pide a `QgsGeometry`, resuelto con shapely.

    Cada método está aquí porque el código lo llama; ninguno hace de más. Si el
    módulo empezara a usar otra cosa, esto fallaría con AttributeError en vez de
    devolver algo plausible, que es como tiene que fallar un doble.
    """

    def __init__(self, figura):
        # `QgsGeometry(otra)` es un constructor de copia, y el módulo lo usa
        # para no tocar la geometría del registro original
        self.figura = figura.figura if isinstance(figura, GeomGEOS) else figura

    # --- construcción
    @staticmethod
    def fromPolygonXY(anillos):
        exterior = [(p.x(), p.y()) for p in anillos[0]]
        huecos = [[(p.x(), p.y()) for p in a] for a in anillos[1:]]
        return GeomGEOS(Polygon(exterior, huecos))

    @staticmethod
    def unaryUnion(trozos):
        return GeomGEOS(unary_union([g.figura for g in trozos]))

    # --- consulta
    def isEmpty(self):
        return self.figura is None or self.figura.is_empty

    def isGeosValid(self):
        return bool(self.figura.is_valid)

    def makeValid(self):
        return GeomGEOS(make_valid(self.figura))

    def area(self):
        return float(self.figura.area)

    def type(self):
        """2 = superficie, como en QGIS."""
        if isinstance(self.figura, (Polygon, MultiPolygon)):
            return 2
        return 1 if self.figura.geom_type in ("LineString", "MultiLineString") else 0

    def isMultipart(self):
        return self.figura.geom_type.startswith("Multi")

    def boundingBox(self):
        x0, y0, x1, y1 = self.figura.bounds
        return D.Caja(x0, y0, x1, y1)

    def intersects(self, otra):
        return bool(self.figura.intersects(otra.figura))

    def intersection(self, otra):
        return GeomGEOS(self.figura.intersection(otra.figura))

    def difference(self, otra):
        return GeomGEOS(self.figura.difference(otra.figura))

    def buffer(self, distancia, segmentos, extremo=None, junta=None, inglete=None):
        """`QgsGeometry.buffer` con estilo: extremo plano y junta a inglete.

        Los números de QGIS y los nombres de shapely son distintos —2 = plano en
        QGIS, "flat" en shapely— y traducirlos aquí es parte de que el doble
        haga lo mismo que el original, no algo parecido.
        """
        estilo = {2: "flat", 3: "square"}.get(extremo, "round")
        union = {2: "mitre", 3: "bevel"}.get(junta, "round")
        return GeomGEOS(
            self.figura.buffer(
                distancia, quad_segs=segmentos, cap_style=estilo, join_style=union,
                mitre_limit=inglete or 5.0,
            )
        )

    @staticmethod
    def fromPolylineXY(puntos):
        from shapely.geometry import LineString

        return GeomGEOS(LineString([(p.x(), p.y()) for p in puntos]))

    def asGeometryCollection(self):
        partes = getattr(self.figura, "geoms", None)
        if partes is None:
            return [GeomGEOS(self.figura)]
        return [GeomGEOS(g) for g in partes]

    def asPolygon(self):
        anillos = [list(self.figura.exterior.coords)]
        anillos += [list(h.coords) for h in self.figura.interiors]
        return [[D.PuntoXY(x, y) for x, y in anillo] for anillo in anillos]

    def asMultiPolygon(self):
        return [GeomGEOS(g).asPolygon() for g in self.figura.geoms]

    # --- lo que hace falta para las líneas de siembra
    @staticmethod
    def fromPointXY(p):
        from shapely.geometry import Point

        return GeomGEOS(Point(p.x(), p.y()))

    def length(self):
        return float(self.figura.length)

    def asPoint(self):
        return D.PuntoXY(self.figura.x, self.figura.y)

    def distance(self, otra):
        return float(self.figura.distance(otra.figura))

    def asPolyline(self):
        return [D.PuntoXY(x, y) for x, y in self.figura.coords]

    def asMultiPolyline(self):
        return [GeomGEOS(g).asPolyline() for g in self.figura.geoms]


def geom_de(anillo):
    return GeomGEOS(Polygon(anillo))


class FeatureFalsa:
    """Un registro de la capa de sectores, con lo que el módulo le pide."""

    def __init__(self, geometria, fid=1, atributos=None):
        self._geom = geometria
        self._fid = fid
        self.attrs = {"id": "S1", "nombre": "Lote", "cultivo": "palma", "retiro_m": 3.0}
        self.attrs.update(atributos or {})

    def geometry(self):
        return self._geom

    def fields(self):
        return D.Campos(D.CAMPOS_SECTORES)

    def id(self):
        return self._fid

    def __getitem__(self, clave):
        return self.attrs[clave]


class CapaFalsa:
    """Capa de sectores mínima: campos, alta y baja de registros."""

    def __init__(self, campos=None):
        self.campos = D.Campos(campos or D.CAMPOS_SECTORES)
        self.escritos = []
        self.borrados = []

    def fields(self):
        return self.campos

    def dataProvider(self):
        return self

    def addFeatures(self, features):
        self.escritos.extend(features)
        return True, features

    def deleteFeatures(self, fids):
        self.borrados.extend(fids)
        return True

    def getFeatures(self):
        return iter([])

    def updateExtents(self):
        pass

    def triggerRepaint(self):
        pass


class Base(unittest.TestCase):
    """Enchufa el motor de geometría en el módulo y lo desenchufa al salir."""

    def setUp(self):
        self._originales = {
            "QgsGeometry": gis_sec.QgsGeometry,
            "QgsFeature": gis_sec.QgsFeature,
        }
        gis_sec.QgsGeometry = GeomGEOS
        gis_sec.QgsFeature = _FeatureNueva
        self.capa = CapaFalsa()

    def tearDown(self):
        for nombre, valor in self._originales.items():
            setattr(gis_sec, nombre, valor)

    def partir(self, anillo, linea, **kw):
        opciones = kw.pop("opciones", None) or sec.Opciones(numero=8)
        feature = FeatureFalsa(geom_de(anillo))
        return feature, gis_sec.sectorizar(
            self.capa, feature, linea, opciones, ct=None, **kw
        )

    def superficie_escrita(self) -> float:
        """Suma de las áreas REALES de lo escrito, en ha.

        No la de `area_ha`: ese campo va redondeado a 0.0001 ha —un metro
        cuadrado— y con doce sectores el redondeo solo ya mueve la suma unos
        metros. Para comprobar que no se pierde superficie hay que mirar la
        geometría, que es lo que de verdad se guarda.
        """
        return sum(f.geometry().area() for f in self.capa.escritos) / 10_000.0


class _FeatureNueva:
    """`QgsFeature(capa.fields())`: guarda geometría y atributos, y ya."""

    def __init__(self, campos=None):
        self.campos = campos
        self.attrs = {}
        self.geom = None

    def setGeometry(self, g):
        self.geom = g

    def geometry(self):
        return self.geom

    def __setitem__(self, clave, valor):
        self.attrs[clave] = valor

    def __getitem__(self, clave):
        return self.attrs.get(clave)


CUADRADO = [(0.0, 0.0), (400.0, 0.0), (400.0, 200.0), (0.0, 200.0)]
#: Un lote en L: la mordida obliga a que haya retales de verdad.
EN_L = [(0.0, 0.0), (400.0, 0.0), (400.0, 100.0), (150.0, 100.0), (150.0, 200.0), (0.0, 200.0)]
HORIZONTAL = [(0.0, 0.0), (100.0, 0.0)]

#: Cortes cada 150 m sobre el lote de 400x200: la última columna mide 100 y la
#: última fila 50, así que la celda de la esquina sale de 100x50 = 5 000 m2
#: contra los 22 500 de una entera. Un retal de verdad, de los que deja
#: cualquier separación que no divida al lote de forma exacta.
POR_PASO = dict(criterio=sec.POR_SEPARACION, separacion_u=150.0, separacion_v=150.0)


@unittest.skipUnless(HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestElRepartoNoPierdeSuperficie(Base):
    """La invariante que lo resume todo: la suma de los sectores es el lote."""

    def test_un_lote_rectangular_se_reparte_entero(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL)
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(self.superficie_escrita(), 8.0, places=9)

    def test_y_en_partes_iguales(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8))
        self.assertEqual(len(res.ids), 8)
        for area in res.areas_ha:
            self.assertAlmostEqual(area, 1.0, places=6)

    def test_un_lote_en_ele_tambien_se_reparte_entero(self):
        """Aquí el recorte deja retales, y sumar sigue teniendo que dar el lote."""
        area_lote = geom_de(EN_L).area() / 10_000.0
        _f, res = self.partir(EN_L, HORIZONTAL, opciones=sec.Opciones(numero=12))
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(self.superficie_escrita(), area_lote, places=9)

    def test_con_la_linea_girada_tampoco_se_pierde_nada(self):
        area_lote = geom_de(EN_L).area() / 10_000.0
        linea = [(0.0, 0.0), (math.cos(math.radians(37.0)), math.sin(math.radians(37.0)))]
        _f, res = self.partir(EN_L, linea, opciones=sec.Opciones(numero=9))
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(self.superficie_escrita(), area_lote, places=8)

    def test_ningun_sector_sale_vacio(self):
        _f, res = self.partir(EN_L, HORIZONTAL, opciones=sec.Opciones(numero=12))
        self.assertTrue(all(a > 0 for a in res.areas_ha), res.areas_ha)


@unittest.skipUnless(HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestLosRetales(Base):
    """Lo que el lindero deja cortado."""

    def test_sin_fusion_salen_sectores_diminutos(self):
        """El contraste: si no se probara esto, la fusión podría no hacer nada."""
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(fraccion_retal=0.0, **POR_PASO)
        )
        self.assertEqual(res.fundidos, 0)
        mayor = max(res.areas_ha)
        self.assertTrue(
            any(a < mayor * 0.25 for a in res.areas_ha),
            "el lote en L no dejó ningún retal: la prueba no prueba nada",
        )

    def test_con_fusion_ya_no_los_hay(self):
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(fraccion_retal=0.25, **POR_PASO)
        )
        self.assertGreater(res.fundidos, 0)
        mayor = max(res.areas_ha)
        self.assertFalse([a for a in res.areas_ha if a < mayor * 0.25])

    def test_fundir_no_cambia_la_superficie_total(self):
        for fraccion in (0.0, 0.25, 0.5):
            self.capa = CapaFalsa()
            _f, res = self.partir(
                CUADRADO, HORIZONTAL,
                opciones=sec.Opciones(fraccion_retal=fraccion, **POR_PASO),
            )
            self.assertTrue(res.ok, res.mensajes)
            self.assertAlmostEqual(self.superficie_escrita(), 8.0, places=9)

    def test_al_fundir_hay_menos_sectores(self):
        sin = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(fraccion_retal=0.0, **POR_PASO)
        )[1]
        self.capa = CapaFalsa()
        con = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(fraccion_retal=0.25, **POR_PASO)
        )[1]
        self.assertLess(len(con.ids), len(sin.ids))


@unittest.skipUnless(HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestLasCalles(Base):
    """La calle se descuenta del sector y se puede medir aparte."""

    CON_CALLES = dict(numero=12, calle_paralela=8.0, calle_perpendicular=8.0)

    def test_los_sectores_mas_las_calles_dan_el_lote(self):
        """La invariante de siempre, ahora con las calles en la cuenta."""
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(**self.CON_CALLES))
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(
            self.superficie_escrita() + res.area_calles_ha, 8.0, places=6
        )

    def test_con_calles_se_siembra_menos(self):
        sin = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=12))[1]
        sembrado_sin = self.superficie_escrita()
        self.capa = CapaFalsa()
        con = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(**self.CON_CALLES))[1]
        self.assertLess(self.superficie_escrita(), sembrado_sin)
        self.assertGreater(con.area_calles_ha, 0.0)
        self.assertEqual(sin.area_calles_ha, 0.0)

    def test_el_cruce_de_dos_calles_se_cuenta_una_vez(self):
        """Sumar los corredores contaría el cuadrado del cruce dos veces."""
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(**self.CON_CALLES))
        suma = sum(c.geometria.area() for c in res.calles) / 10_000.0
        self.assertGreater(suma, res.area_calles_ha, "no hay cruces: la prueba no prueba")
        self.assertAlmostEqual(
            self.superficie_escrita() + res.area_calles_ha, 8.0, places=6
        )

    def test_cada_calle_sale_como_un_elemento_con_su_ancho(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(**self.CON_CALLES))
        self.assertTrue(res.calles)
        for calle in res.calles:
            self.assertAlmostEqual(calle.ancho, 8.0)
            self.assertEqual(calle.tipo, "rejilla")
            self.assertIn(calle.direccion, ("paralela", "perpendicular"))

    def test_las_calles_se_escriben_con_su_metrado(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(**self.CON_CALLES))
        capa_calles = CapaFalsa(D.CAMPOS_CALLES)
        cuantas, msgs = gis_sec.escribir_calles(capa_calles, res.calles, lote="S1")
        self.assertEqual(cuantas, len(res.calles))
        self.assertEqual(msgs, [])
        for f in capa_calles.escritos:
            self.assertAlmostEqual(
                f.attrs["largo_m"] * f.attrs["ancho_m"] / 10_000.0,
                f.attrs["area_ha"], places=3,
            )
            self.assertEqual(f.attrs["lote"], "S1")

    def test_sin_calles_no_se_escribe_nada(self):
        capa_calles = CapaFalsa(D.CAMPOS_CALLES)
        self.assertEqual(gis_sec.escribir_calles(capa_calles, [])[0], 0)
        self.assertEqual(capa_calles.escritos, [])


@unittest.skipUnless(HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestLaCarreteraPrincipal(Base):
    """Una vía que cruza el lote: se resta antes de repartir."""

    #: cruza el cuadrado de lado a lado por la mitad
    TRAZA = [(-50.0, 100.0), (450.0, 100.0)]

    def test_la_carretera_se_descuenta_del_lote(self):
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8),
            carretera=self.TRAZA, ancho_carretera=10.0,
        )
        self.assertTrue(res.ok, res.mensajes)
        # 400 m de largo x 10 de ancho dentro del lote = 0.4 ha
        self.assertAlmostEqual(res.area_calles_ha, 0.4, places=3)
        self.assertAlmostEqual(self.superficie_escrita(), 8.0 - 0.4, places=4)

    def test_ningun_sector_pisa_la_carretera(self):
        from shapely.geometry import LineString

        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8),
            carretera=self.TRAZA, ancho_carretera=10.0,
        )
        corredor = LineString(self.TRAZA).buffer(5.0, cap_style="flat")
        for f in self.capa.escritos:
            solape = f.geometry().figura.intersection(corredor).area
            self.assertLess(solape, 1.0, "un sector se metió en la carretera")

    def test_la_carretera_sale_como_calle_con_su_tipo(self):
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8),
            carretera=self.TRAZA, ancho_carretera=10.0,
        )
        carreteras = [c for c in res.calles if c.tipo == "carretera"]
        self.assertEqual(len(carreteras), 1)
        self.assertAlmostEqual(carreteras[0].ancho, 10.0)

    def test_una_carretera_que_parte_el_lote_da_sectores_a_los_dos_lados(self):
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8),
            carretera=self.TRAZA, ancho_carretera=10.0,
        )
        centros_y = [f.geometry().figura.centroid.y for f in self.capa.escritos]
        self.assertTrue(any(y < 100 for y in centros_y))
        self.assertTrue(any(y > 100 for y in centros_y))

    def test_una_carretera_absurda_lo_dice_en_vez_de_dejar_la_capa_vacia(self):
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8),
            carretera=self.TRAZA, ancho_carretera=500.0,
        )
        self.assertFalse(res.ok)
        self.assertTrue(any("carretera" in m for m in res.mensajes), res.mensajes)

    def test_sin_carretera_todo_sigue_igual(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=8))
        self.assertTrue(res.ok)
        self.assertEqual(res.calles, [])


@unittest.skipUnless(HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestLoQueSeEscribe(Base):
    def test_los_sectores_heredan_cultivo_y_retiro(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL)
        self.assertTrue(res.ok)
        for f in self.capa.escritos:
            self.assertEqual(f.attrs["cultivo"], "palma")
            self.assertAlmostEqual(f.attrs["retiro_m"], 3.0)

    def test_se_numeran_en_orden_y_sin_repetir(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=6))
        self.assertEqual(res.ids, [f"S{i}" for i in range(1, len(res.ids) + 1)])
        self.assertEqual(len(set(res.ids)), len(res.ids))

    def test_s1_cae_siempre_en_el_mismo_sitio(self):
        """El número no puede depender del orden en que salgan del recorte.

        Con la línea horizontal, los sectores se numeran por filas de abajo
        arriba y, dentro de cada fila, de izquierda a derecha. Si el mismo lote
        diera S1 en una esquina hoy y en otra mañana, ningún plano serviría.
        """
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=6))
        centros = [
            (f.geometry().figura.centroid.x, f.geometry().figura.centroid.y)
            for f in self.capa.escritos
        ]
        self.assertEqual(len(centros), 6)
        esperado = sorted(centros, key=lambda c: (round(c[1], 6), round(c[0], 6)))
        self.assertEqual(centros, esperado, "no se numeraron por filas")
        self.assertLess(centros[0][0], centros[1][0], "S1 no está a la izquierda")
        self.assertLess(centros[0][1], centros[-1][1], "S1 no está en la fila de abajo")

    def test_el_prefijo_se_respeta(self):
        _f, res = self.partir(
            CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=4, prefijo="T")
        )
        self.assertTrue(all(i.startswith("T") for i in res.ids), res.ids)

    def test_el_lote_original_se_borra(self):
        feature, res = self.partir(CUADRADO, HORIZONTAL)
        self.assertTrue(res.ok)
        self.assertEqual(self.capa.borrados, [feature.id()])

    def test_si_se_pide_conservarlo_no_se_borra(self):
        _f, res = self.partir(CUADRADO, HORIZONTAL, borrar_original=False)
        self.assertTrue(res.ok)
        self.assertEqual(self.capa.borrados, [])

    def test_el_area_escrita_es_la_de_la_geometria(self):
        """Escribir un área que no case con el polígono es un clásico."""
        _f, res = self.partir(CUADRADO, HORIZONTAL, opciones=sec.Opciones(numero=4))
        for f in self.capa.escritos:
            self.assertAlmostEqual(
                f.attrs["area_ha"], f.geometry().area() / 10_000.0, places=4
            )


@unittest.skipUnless(HAY_SHAPELY, "sin shapely (GEOS) para recortar de verdad")
class TestLoQueNoSePuedePartir(Base):
    def test_una_linea_lejana_sirve_igual_porque_solo_da_direccion(self):
        """La rejilla se construye sobre el marco del LOTE, no sobre la línea.

        Quien la dibuje a un kilómetro obtiene el mismo reparto: la línea pone
        la dirección y el anclaje, no dice dónde está el lote. Que el primer
        clic caiga dentro se exige antes, al elegir qué lote se parte, y eso es
        cosa del plugin.
        """
        _f, res = self.partir(CUADRADO, [(5000.0, 5000.0), (5100.0, 5000.0)])
        self.assertTrue(res.ok, res.mensajes)
        self.assertAlmostEqual(self.superficie_escrita(), 8.0, places=9)

    def test_un_lindero_que_se_cruza_se_corrige_y_se_avisa(self):
        lazo = [(0.0, 0.0), (400.0, 200.0), (400.0, 0.0), (0.0, 200.0)]
        _f, res = self.partir(lazo, HORIZONTAL, opciones=sec.Opciones(numero=4))
        self.assertTrue(any("cruzaba" in m for m in res.mensajes), res.mensajes)


class TestGuardas(unittest.TestCase):
    """Estas no necesitan geometría: son las salidas de emergencia."""

    def test_sin_capa_no_revienta(self):
        res = gis_sec.sectorizar(None, None, [(0, 0), (1, 0)], sec.Opciones())
        self.assertFalse(res.ok)
        self.assertTrue(res.mensajes)

    def test_una_linea_de_un_solo_punto_se_rechaza(self):
        res = gis_sec.sectorizar(CapaFalsa(), FeatureFalsa(None), [(0, 0)], sec.Opciones())
        self.assertFalse(res.ok)
        self.assertTrue(any("dos puntos" in m for m in res.mensajes), res.mensajes)

    def test_unas_opciones_imposibles_se_dicen_antes_de_tocar_nada(self):
        capa = CapaFalsa()
        res = gis_sec.sectorizar(
            capa, FeatureFalsa(None), [(0, 0), (1, 0)], sec.Opciones(numero=0)
        )
        self.assertFalse(res.ok)
        self.assertEqual(capa.escritos, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
