"""El marco de plantación: el replanteo, y el recorte contra el lindero.

Dos mitades, como en sectorizar. La cuenta del replanteo es puro Python y se
comprueba con números; el recorte lo hace GEOS, y aquí se contrasta contra
shapely, que por dentro es el mismo GEOS que usa QGIS. Un doble escrito a mano
recortaría bien los polígonos convexos y se equivocaría en los cóncavos sin
avisar, que es justo la forma de un lote de riego.

    python3 tests/test_siembra.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dobles_qgis                                              # noqa: E402

dobles_qgis.instalar_pyqt()
dobles_qgis.instalar()

if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import siembra as sb                # noqa: E402
from agroft_hidraulica.core.sectorizar import Marco, a_mapa     # noqa: E402

try:
    from shapely.geometry import Point                          # noqa: E402

    HAY_SHAPELY = True
except ImportError:                                             # pragma: no cover
    HAY_SHAPELY = False


MARCO_100x60 = Marco(0.0, 100.0, 0.0, 60.0)


class TestPosiciones(unittest.TestCase):
    """El reparto de una fila: dónde cae cada planta."""

    def test_arranca_donde_se_pide_y_va_al_paso(self):
        us = sb.posiciones(0.0, 100.0, 4.5, 9.0)
        self.assertAlmostEqual(us[0], 4.5)
        self.assertAlmostEqual(us[1], 13.5)
        self.assertLessEqual(us[-1], 100.0)
        self.assertAlmostEqual(us[-1], 4.5 + 9.0 * (len(us) - 1))

    def test_no_se_pasa_del_marco(self):
        for largo in (10.0, 10.5, 12.999, 13.0, 13.001):
            us = sb.posiciones(0.0, largo, 4.0, 3.0)
            self.assertTrue(all(u <= largo + 1e-9 for u in us), largo)

    def test_la_ultima_planta_justo_en_el_borde_entra(self):
        """Con el marco a medida exacta no se puede perder la última.

        Es el caso del lote rectangular replanteado a conciencia, y perder ahí
        una fila entera se nota en el conteo.
        """
        us = sb.posiciones(0.0, 40.0, 4.0, 9.0)
        self.assertAlmostEqual(us[-1], 40.0)
        self.assertEqual(len(us), 5)

    def test_el_desfase_corre_el_arranque(self):
        rectas = sb.posiciones(0.0, 100.0, 4.5, 9.0)
        corridas = sb.posiciones(0.0, 100.0, 4.5, 9.0, desfase=4.5)
        self.assertAlmostEqual(corridas[0] - rectas[0], 4.5)

    def test_si_no_cabe_ni_la_primera_no_hay_nada(self):
        self.assertEqual(sb.posiciones(0.0, 10.0, 20.0, 3.0), [])

    def test_un_paso_imposible_no_cuelga(self):
        self.assertEqual(sb.posiciones(0.0, 100.0, 0.0, 0.0), [])
        self.assertEqual(sb.posiciones(0.0, 100.0, 0.0, -5.0), [])


class TestTrazado(unittest.TestCase):
    def test_el_rectangular_alinea_todas_las_filas(self):
        plan = sb.trazar(MARCO_100x60, sb.Opciones())
        primeras = {round(l.us[0], 6) for l in plan.lineas}
        self.assertEqual(len(primeras), 1, "en rectangular todas arrancan igual")

    def test_el_tresbolillo_corre_las_filas_impares_media_separacion(self):
        op = sb.Opciones(marco=sb.MARCO_TRESBOLILLO, sep_plantas=9.0)
        plan = sb.trazar(MARCO_100x60, op)
        pares = plan.lineas[0].us[0]
        impares = plan.lineas[1].us[0]
        self.assertAlmostEqual(impares - pares, 4.5)
        # y la siguiente vuelve al arranque de la primera
        self.assertAlmostEqual(plan.lineas[2].us[0], pares)

    def test_en_tresbolillo_la_planta_queda_en_el_hueco_de_las_vecinas(self):
        """La comprobación que de verdad define el marco.

        Cada planta de una fila impar tiene que quedar equidistante de las dos
        plantas de la fila anterior que la flanquean, que es lo que hace que el
        suelo se reparta mejor. Se mide sobre las coordenadas, no sobre el
        desfase que se acaba de escribir.
        """
        op = sb.Opciones(marco=sb.MARCO_TRESBOLILLO, sep_plantas=9.0, sep_lineas=7.79)
        plan = sb.trazar(MARCO_100x60, op)
        fila0, fila1 = plan.lineas[0], plan.lineas[1]
        u = fila1.us[2]
        izq = max(x for x in fila0.us if x < u)
        der = min(x for x in fila0.us if x > u)
        self.assertAlmostEqual(u - izq, der - u, places=9)
        d_izq = math.hypot(u - izq, fila1.v - fila0.v)
        d_der = math.hypot(der - u, fila1.v - fila0.v)
        self.assertAlmostEqual(d_izq, d_der, places=9)

    def test_el_equilatero_deja_todas_las_vecinas_a_la_misma_distancia(self):
        """Con filas a sen(60°) por la separación, el triángulo es equilátero."""
        op = sb.Opciones(marco=sb.MARCO_TRESBOLILLO, sep_plantas=9.0)
        op = sb.Opciones(
            marco=sb.MARCO_TRESBOLILLO, sep_plantas=9.0,
            sep_lineas=op.sep_lineas_equilatero,
        )
        plan = sb.trazar(MARCO_100x60, op)
        fila0, fila1 = plan.lineas[0], plan.lineas[1]
        u = fila1.us[2]
        izq = max(x for x in fila0.us if x < u)
        self.assertAlmostEqual(
            math.hypot(u - izq, fila1.v - fila0.v), op.sep_plantas, places=9
        )

    def test_la_densidad_no_cambia_por_el_marco(self):
        """El tresbolillo reparte mejor, no mete más plantas."""
        rect = sb.Opciones(sep_lineas=9.0, sep_plantas=9.0)
        tres = sb.Opciones(marco=sb.MARCO_TRESBOLILLO, sep_lineas=9.0, sep_plantas=9.0)
        self.assertAlmostEqual(rect.densidad_teorica, tres.densidad_teorica)
        self.assertAlmostEqual(rect.densidad_teorica, 10000.0 / 81.0)

    def test_las_distancias_de_arranque_se_respetan(self):
        op = sb.Opciones(primera_linea=3.0, primera_planta=1.5)
        plan = sb.trazar(MARCO_100x60, op)
        self.assertAlmostEqual(plan.lineas[0].v, 3.0)
        self.assertAlmostEqual(plan.lineas[0].us[0], 1.5)

    def test_las_lineas_van_numeradas_desde_el_borde(self):
        plan = sb.trazar(MARCO_100x60, sb.Opciones())
        self.assertEqual([l.indice for l in plan.lineas], list(range(1, len(plan.lineas) + 1)))
        self.assertEqual(plan.lineas[0].v, min(l.v for l in plan.lineas))

    def test_un_marco_imposible_no_dibuja_nada_y_lo_dice(self):
        plan = sb.trazar(MARCO_100x60, sb.Opciones(sep_plantas=0.0))
        self.assertEqual(plan.lineas, [])
        self.assertTrue(plan.avisos)

    def test_demasiadas_plantas_se_avisa_antes_de_dibujar(self):
        """Y se avisa SIN replantear: contar es una división, trazar son dos gigas.

        El marco de esta prueba da cincuenta millones de posiciones. Cuando el
        aviso salía después de construirlas, esto tardaba cinco segundos y
        reservaba casi dos gigas de memoria para tirarlos enteros; dentro de
        QGIS eso no es un aviso, es un cuelgue.
        """
        import time

        enorme = Marco(0.0, 5000.0, 0.0, 5000.0)
        op = sb.Opciones(sep_lineas=1.0, sep_plantas=0.5)
        self.assertGreater(sb.cabida(enorme, op)[1], sb.MAX_PLANTAS)

        reloj = time.perf_counter()
        plan = sb.trazar(enorme, op)
        tardanza = time.perf_counter() - reloj

        self.assertEqual(plan.lineas, [], "no se replantea lo que no cabe")
        self.assertTrue(any("aguanta" in a for a in plan.avisos))
        self.assertIn("49 920 032", plan.avisos[0])
        self.assertLess(tardanza, 1.0, "contar no puede costar lo que trazar")

    def test_contar_da_lo_mismo_que_replantear(self):
        """La cuenta rápida y el replanteo tienen que decir lo mismo.

        `cabida` es aritmética y `trazar` construye las listas: son dos caminos
        distintos al mismo número, y si se separan, la ventana prometería una
        cosa y el mapa daría otra.
        """
        import itertools

        marcos = [
            Marco(0.0, 100.0, 0.0, 60.0),
            Marco(-37.5, 62.5, 11.0, 71.0),      # marco girado, sin redondos
            Marco(0.0, 4.0, 0.0, 4.0),           # tan chico que casi no cabe nada
        ]
        combinaciones = itertools.product(
            marcos, (sb.MARCO_RECTANGULAR, sb.MARCO_TRESBOLILLO),
            (9.0, 7.8, 3.0), (0.0, 4.5, 12.0),
        )
        for marco, tipo, sep, primera in combinaciones:
            op = sb.Opciones(marco=tipo, sep_lineas=sep, sep_plantas=sep * 0.9,
                             primera_linea=primera, primera_planta=primera)
            plan = sb.trazar(marco, op)
            with self.subTest(marco=marco, tipo=tipo, sep=sep, primera=primera):
                self.assertEqual(
                    sb.cabida(marco, op), (len(plan.lineas), plan.plantas)
                )

    def test_contar_un_trozo_de_una_rejilla_mayor(self):
        """Lo que le toca a un sector de la rejilla del conjunto."""
        base = Marco(0.0, 100.0, 0.0, 100.0)
        trozo = Marco(0.0, 100.0, 50.0, 100.0)
        op = sb.Opciones(sep_lineas=10.0, sep_plantas=10.0,
                         primera_linea=5.0, primera_planta=5.0)
        self.assertEqual(sb.cabida(base, op), (10, 100))
        # las filas de la mitad de arriba: 55, 65, 75, 85 y 95
        self.assertEqual(sb.cabida(trozo, op, base), (5, 50))
        # y contada por su cuenta arrancaría en 55 también, pero midiendo
        # desde su propio borde: 55 es 50 + 5
        self.assertEqual(sb.cabida(trozo, op), (5, 50))

        # un trozo pequeño y descolocado enseña la diferencia: la rejilla del
        # conjunto no pone nada ahí, y la suya propia sí
        rincon = Marco(6.0, 12.0, 6.0, 12.0)
        self.assertEqual(sb.cabida(rincon, op, base), (0, 0))
        self.assertEqual(sb.cabida(rincon, op), (1, 1))

    def test_la_cuenta_previa_coincide_con_lo_trazado(self):
        op = sb.Opciones(sep_lineas=6.0, sep_plantas=3.0)
        lineas, plantas = sb.cuenta_aproximada(MARCO_100x60, op)
        plan = sb.trazar(MARCO_100x60, op)
        self.assertEqual((lineas, plantas), (len(plan.lineas), plan.plantas))


class TestVueltaAlMapa(unittest.TestCase):
    """Del sistema de la línea al mapa: lo que se dibuja de verdad."""

    def test_las_plantas_guardan_la_separacion_al_girar(self):
        """Girar el marco no puede cambiar las distancias del replanteo."""
        op = sb.Opciones(sep_lineas=9.0, sep_plantas=9.0)
        plan = sb.trazar(MARCO_100x60, op)
        origen, angulo = (812345.0, 9234567.0), math.radians(37.0)
        puntos = sb.plantas_en_mapa(plan.lineas[0], origen, angulo)
        for a, b in zip(puntos, puntos[1:]):
            # una micra de tolerancia: en coordenadas UTM, con valores de siete
            # cifras, el doble no da para más, y una micra sobra para replantear
            self.assertAlmostEqual(math.dist(a, b), 9.0, places=6)

    def test_la_linea_va_en_la_direccion_de_la_referencia(self):
        from agroft_hidraulica.core import geometria as geo

        plan = sb.trazar(MARCO_100x60, sb.Opciones())
        origen, azimut = (0.0, 0.0), 37.0
        angulo = geo.angulo_desde_azimut(azimut)
        a, b = sb.extremos_en_mapa(plan.lineas[0].v, plan.marco, origen, angulo)
        self.assertAlmostEqual(geo.azimut_norte(a, b), azimut, places=6)

    def test_dos_lineas_contiguas_quedan_a_la_separacion_pedida(self):
        op = sb.Opciones(sep_lineas=7.0)
        plan = sb.trazar(MARCO_100x60, op)
        origen, angulo = (100.0, 200.0), math.radians(-52.0)
        p0 = sb.plantas_en_mapa(plan.lineas[0], origen, angulo)[0]
        a, b = sb.extremos_en_mapa(plan.lineas[1].v, plan.marco, origen, angulo)
        # distancia del punto a la recta de la línea siguiente
        dx, dy = b[0] - a[0], b[1] - a[1]
        largo = math.hypot(dx, dy)
        dist = abs(dx * (a[1] - p0[1]) - (a[0] - p0[0]) * dy) / largo
        self.assertAlmostEqual(dist, 7.0, places=6)


class TestDensidad(unittest.TestCase):
    def test_la_real_sale_de_lo_contado(self):
        self.assertAlmostEqual(sb.densidad(1200, 10.0), 120.0)
        self.assertEqual(sb.densidad(1200, 0.0), 0.0)

    def test_el_resumen_enseña_las_dos_densidades(self):
        op = sb.Opciones(sep_lineas=9.0, sep_plantas=9.0)
        texto = sb.resumen(1100, 40, 10.0, op)
        self.assertIn("1 100 plantas", texto)
        self.assertIn("110 plantas/ha", texto)
        self.assertIn("123", texto, "también dice la teórica del marco")


# ---------------------------------------------------------------------------
# El recorte contra el lindero, con GEOS de verdad
# ---------------------------------------------------------------------------


def _saltar_sin_shapely(prueba):
    return unittest.skipUnless(HAY_SHAPELY, "shapely no está instalado")(prueba)


@unittest.skipUnless(HAY_SHAPELY, "shapely no está instalado")
class TestRecorte(unittest.TestCase):
    """Lo que de verdad queda dentro del sector.

    El doble de `QgsGeometry` es el de las pruebas de sectorizar, que por dentro
    es shapely, o sea el mismo GEOS que usa QGIS. Y la comprobación clave no
    compara contra lo que el código hizo, sino contra la pregunta directa:
    ¿está este punto dentro del polígono? Si el atajo de las plantas —mirar en
    qué trozo de línea cae, en vez de probar punto por punto— se equivocara,
    aquí se vería.
    """

    @classmethod
    def setUpClass(cls):
        from test_sectorizar_gis import FeatureFalsa, GeomGEOS

        cls.Geom = GeomGEOS
        cls.Feature = FeatureFalsa
        from agroft_hidraulica.gis import siembra as gis_sb

        cls.gis = gis_sb
        cls.original = gis_sb.QgsGeometry
        gis_sb.QgsGeometry = GeomGEOS

    @classmethod
    def tearDownClass(cls):
        cls.gis.QgsGeometry = cls.original

    # --- lotes de prueba
    @staticmethod
    def _rectangulo(ancho=100.0, alto=60.0):
        return [(0, 0), (ancho, 0), (ancho, alto), (0, alto), (0, 0)]

    @staticmethod
    def _ele():
        """Lote en L: cóncavo, que es donde un recorte a mano se equivoca."""
        return [(0, 0), (100, 0), (100, 30), (40, 30), (40, 60), (0, 60), (0, 0)]

    def _sembrar(self, anillo, opciones=None, retiro=0.0, linea=None, huecos=None,
                 atributos=None):
        from shapely.geometry import Polygon

        figura = Polygon(anillo, huecos or [])
        # sin retiro guardado en la capa: el de la ventana es el que se prueba
        datos = {"retiro_m": 0.0}
        datos.update(atributos or {})
        sector = self.Feature(self.Geom(figura), atributos=datos)
        return (
            self.gis.sembrar(
                sector,
                linea or [(0.0, 0.0), (1.0, 0.0)],
                opciones or sb.Opciones(sep_lineas=9.0, sep_plantas=9.0),
                retiro=retiro,
            ),
            figura,
        )

    def test_en_un_rectangulo_no_se_pierde_ninguna_planta(self):
        """El lote llena su marco, así que el recorte no puede quitar nada."""
        op = sb.Opciones(sep_lineas=10.0, sep_plantas=10.0,
                         primera_linea=5.0, primera_planta=5.0)
        res, _ = self._sembrar(self._rectangulo(), op)
        esperado = sb.trazar(Marco(0.0, 100.0, 0.0, 60.0), op)
        self.assertEqual(len(res.lineas), len(esperado.lineas))
        self.assertEqual(res.plantas, esperado.plantas)
        self.assertEqual(res.plantas, 6 * 10)

    def test_todas_las_plantas_caen_dentro_del_lindero(self):
        """La comprobación independiente: punto en polígono, una por una."""
        res, figura = self._sembrar(self._ele())
        self.assertGreater(res.plantas, 20, "el caso no prueba nada si hay pocas")
        fuera = [
            p for linea in res.lineas for p in linea.plantas
            if not figura.buffer(1e-9).contains(Point(*p))
        ]
        self.assertEqual(fuera, [], f"{len(fuera)} plantas fuera del lote")

    def test_y_no_se_queda_ninguna_dentro_sin_dibujar(self):
        """El atajo no puede perder plantas: lo que cae dentro, se siembra."""
        op = sb.Opciones(sep_lineas=9.0, sep_plantas=9.0)
        res, figura = self._sembrar(self._ele(), op)
        dibujadas = {(round(p[0], 6), round(p[1], 6))
                     for linea in res.lineas for p in linea.plantas}
        plan = sb.trazar(Marco(0.0, 100.0, 0.0, 60.0), op)
        dentro = set()
        for linea in plan.lineas:
            for u in linea.us:
                x, y = a_mapa((u, linea.v), (0.0, 0.0), 0.0)
                if figura.contains(Point(x, y)):
                    dentro.add((round(x, 6), round(y, 6)))
        self.assertEqual(dibujadas, dentro)

    def test_una_linea_que_cruza_un_hueco_se_parte_en_dos(self):
        """Y las plantas del hueco no se siembran: ahí no hay suelo."""
        hueco = [(30, 10), (70, 10), (70, 25), (30, 25), (30, 10)]
        op = sb.Opciones(sep_lineas=5.0, sep_plantas=5.0,
                         primera_linea=2.5, primera_planta=2.5)
        res, figura = self._sembrar(self._rectangulo(), op, huecos=[hueco])
        indices = [l.indice for l in res.lineas]
        repetidos = [i for i in set(indices) if indices.count(i) > 1]
        self.assertTrue(repetidos, "ninguna línea se partió: el hueco no estorba")
        for linea in res.lineas:
            for p in linea.plantas:
                self.assertTrue(figura.contains(Point(*p)), p)

    def test_un_lote_en_dos_partes_recibe_plantas_en_las_dos(self):
        """El fallo que ya se pagó en sectorizar: medir el marco solo en una.

        Una quebrada o una carretera parten el lote y la geometría pasa a ser
        multiparte; si el marco se midiera sobre la parte mayor, la otra se
        quedaría sin una sola planta y sin un solo aviso.
        """
        from shapely.geometry import MultiPolygon, Polygon

        izquierda = Polygon([(0, 0), (40, 0), (40, 60), (0, 60)])
        derecha = Polygon([(60, 0), (100, 0), (100, 60), (60, 60)])
        sector = self.Feature(self.Geom(MultiPolygon([izquierda, derecha])))
        res = self.gis.sembrar(
            sector, [(0.0, 0.0), (1.0, 0.0)],
            sb.Opciones(sep_lineas=10.0, sep_plantas=10.0),
        )
        xs = [p[0] for linea in res.lineas for p in linea.plantas]
        self.assertTrue(any(x < 40 for x in xs), "la parte izquierda se quedó vacía")
        self.assertTrue(any(x > 60 for x in xs), "la parte derecha se quedó vacía")

    def test_el_retiro_deja_la_franja_del_borde_sin_sembrar(self):
        op = sb.Opciones(sep_lineas=5.0, sep_plantas=5.0,
                         primera_linea=0.0, primera_planta=0.0)
        res, figura = self._sembrar(self._rectangulo(), op, retiro=6.0)
        self.assertGreater(res.plantas, 0)
        for linea in res.lineas:
            for p in linea.plantas:
                self.assertGreaterEqual(
                    figura.exterior.distance(Point(*p)), 6.0 - 0.01, p
                )

    def test_un_retiro_que_se_come_el_lote_lo_dice(self):
        res, _ = self._sembrar(self._rectangulo(20.0, 20.0), retiro=15.0)
        self.assertEqual(res.lineas, [])
        self.assertTrue(any("retiro" in m for m in res.mensajes))

    def test_la_direccion_de_la_linea_manda_sobre_el_marco(self):
        """Girando la referencia, las líneas giran con ella."""
        from agroft_hidraulica.core import geometria as geo

        destino = geo.punto_con_azimut((0.0, 0.0), 30.0, 100.0)
        res, _ = self._sembrar(self._rectangulo(), linea=[(0.0, 0.0), destino])
        self.assertTrue(res.lineas)
        for linea in res.lineas[:3]:
            puntos = linea.geometria.asPolyline()
            a = (puntos[0].x(), puntos[0].y())
            b = (puntos[-1].x(), puntos[-1].y())
            azimut = geo.azimut_norte(a, b) % 180.0
            self.assertAlmostEqual(azimut, 30.0, places=6)

    def test_el_area_es_la_del_lote_y_la_densidad_sale_de_ella(self):
        res, figura = self._sembrar(self._ele())
        self.assertAlmostEqual(res.area_ha, figura.area / 10000.0, places=9)
        self.assertAlmostEqual(res.densidad, res.plantas / res.area_ha, places=6)

    def test_sin_geometria_o_sin_linea_no_revienta(self):
        vacio = self.Feature(None)
        self.assertTrue(self.gis.sembrar(vacio, [(0, 0), (1, 0)], sb.Opciones()).mensajes)
        sector = self.Feature(self.Geom(__import__("shapely.geometry",
                                                   fromlist=["Polygon"]).Polygon(
            self._rectangulo())))
        self.assertTrue(self.gis.sembrar(sector, [(0, 0)], sb.Opciones()).mensajes)
        self.assertTrue(
            self.gis.sembrar(sector, [(0, 0), (1, 0)], sb.Opciones(sep_plantas=0)).mensajes
        )


@unittest.skipUnless(HAY_SHAPELY, "shapely no está instalado")
class TestVariosSectores(unittest.TestCase):
    """Uno, varios o todos: lo que cambia al sembrar más de un lote de una vez.

    La comprobación importante sigue siendo la misma de un solo lote —ninguna
    planta fuera de su lindero— pero ahora hay una segunda: ninguna planta en
    el sector equivocado, porque de la etiqueta del sector dependen el hidrante
    y el turno.
    """

    @classmethod
    def setUpClass(cls):
        from test_sectorizar_gis import FeatureFalsa, GeomGEOS

        cls.Geom, cls.Feature = GeomGEOS, FeatureFalsa
        from agroft_hidraulica.gis import siembra as gis_sb

        cls.gis = gis_sb
        cls.original = gis_sb.QgsGeometry
        gis_sb.QgsGeometry = GeomGEOS

    @classmethod
    def tearDownClass(cls):
        cls.gis.QgsGeometry = cls.original

    MARCO = dict(sep_lineas=10.0, sep_plantas=10.0,
                 primera_linea=5.0, primera_planta=5.0)

    def _lotes(self, cuantos=2, lado=100.0, hueco=0.0, retiros=(), cultivos=()):
        """Sectores cuadrados en fila hacia el norte, como en una finca partida."""
        from shapely.geometry import Polygon

        salida = []
        for i in range(cuantos):
            y0 = i * (lado + hueco)
            atributos = {
                "id": f"S{i + 1}",
                "nombre": f"Sector {i + 1}",
                "cultivo": cultivos[i] if i < len(cultivos) else "palma",
                "retiro_m": retiros[i] if i < len(retiros) else 0.0,
            }
            salida.append(
                self.Feature(
                    self.Geom(Polygon([
                        (0, y0), (lado, y0), (lado, y0 + lado), (0, y0 + lado),
                    ])),
                    fid=i + 1,
                    atributos=atributos,
                )
            )
        return salida

    def _sembrar(self, lotes, continua=True, retiro=0.0, opciones=None):
        return self.gis.sembrar(
            lotes,
            [(0.0, 0.0), (100.0, 0.0)],
            opciones or sb.Opciones(**self.MARCO),
            retiro=retiro,
            continua=continua,
        )

    def test_cada_planta_lleva_su_sector_y_su_cultivo(self):
        res = self._sembrar(self._lotes(3, cultivos=("palma", "cacao", "")))
        self.assertEqual(res.plantas, 300)
        self.assertEqual(res.por_sector,
                         {"Sector 1": 100, "Sector 2": 100, "Sector 3": 100})
        cultivos = {l.sector: l.cultivo for l in res.lineas}
        self.assertEqual(cultivos["Sector 1"], "palma")
        self.assertEqual(cultivos["Sector 2"], "cacao")
        self.assertEqual(cultivos["Sector 3"], "")

    def test_ninguna_planta_cae_en_el_sector_de_al_lado(self):
        """La pregunta directa: ¿está cada planta dentro del lindero que dice?"""
        from shapely.geometry import Point

        lotes = self._lotes(3)
        figuras = {
            f"Sector {i + 1}": lote.geometry().figura for i, lote in enumerate(lotes)
        }
        res = self._sembrar(lotes)
        fuera = [
            (linea.sector, p)
            for linea in res.lineas
            for p in linea.plantas
            if not figuras[linea.sector].buffer(1e-9).contains(Point(*p))
        ]
        self.assertEqual(fuera, [], f"{len(fuera)} plantas en otro sector")

    def test_el_area_y_la_densidad_son_las_del_conjunto(self):
        res = self._sembrar(self._lotes(2))
        self.assertAlmostEqual(res.area_ha, 2.0, places=6)
        self.assertAlmostEqual(res.densidad, 100.0, places=6)

    def test_el_area_no_descuenta_el_retiro(self):
        """El hidrante riega el sector entero, no solo la parte sembrada.

        Si el área fuera la sembrada, la densidad saldría la del marco y el
        retiro dejaría de verse en el caudal, que es justo donde tiene que
        verse: menos plantas sobre las mismas hectáreas.
        """
        con = self._sembrar(self._lotes(1, retiros=(20.0,)))
        sin = self._sembrar(self._lotes(1))
        self.assertAlmostEqual(con.area_ha, sin.area_ha, places=9)
        self.assertLess(con.plantas, sin.plantas)
        self.assertLess(con.densidad, sin.densidad)

    def test_cada_sector_usa_su_propio_retiro(self):
        res = self._sembrar(self._lotes(2, retiros=(0.0, 20.0)))
        self.assertEqual(res.por_sector["Sector 1"], 100)
        self.assertEqual(res.por_sector["Sector 2"], 36)

    def test_el_retiro_de_la_ventana_solo_vale_donde_no_hay_otro(self):
        res = self._sembrar(self._lotes(2, retiros=(0.0, 20.0)), retiro=10.0)
        self.assertEqual(res.por_sector["Sector 1"], 64)     # el de la ventana
        self.assertEqual(res.por_sector["Sector 2"], 36)     # el suyo, 20 m

    def test_la_rejilla_continua_prolonga_las_filas_del_lote_anterior(self):
        """Con un camino de 5 m, las filas siguen la cuadrícula del conjunto."""
        res = self._sembrar(self._lotes(2, hueco=5.0), continua=True)
        ys = sorted({round(p[1], 6) for l in res.lineas for p in l.plantas})
        self.assertTrue(all(abs((y - ys[0]) % 10.0) < 1e-6 for y in ys))
        self.assertIn(105.0, ys)
        self.assertNotIn(110.0, ys)

    def test_cada_sector_desde_su_lindero_reinicia_la_cuenta(self):
        res = self._sembrar(self._lotes(2, hueco=5.0), continua=False)
        ys = sorted({round(p[1], 6) for l in res.lineas for p in l.plantas})
        self.assertIn(110.0, ys)                # 105 del lindero + 5
        self.assertNotIn(105.0, ys)

    def test_un_sector_imposible_no_tumba_a_los_demas(self):
        """Un retiro que se come un lote se avisa, y los otros se siembran."""
        res = self._sembrar(self._lotes(2, lado=30.0, retiros=(0.0, 20.0)))
        self.assertEqual(sorted(res.por_sector), ["Sector 1"])
        self.assertTrue(any("Sector 2" in m for m in res.mensajes))
        self.assertGreater(res.plantas, 0)

    def test_sin_sectores_lo_dice_y_no_revienta(self):
        res = self._sembrar([])
        self.assertTrue(res.mensajes)
        self.assertEqual(res.plantas, 0)

    def test_un_solo_registro_sigue_valiendo(self):
        """La firma vieja —un sector suelto— tiene que seguir funcionando."""
        lote = self._lotes(1)[0]
        uno = self.gis.sembrar(lote, [(0.0, 0.0), (100.0, 0.0)],
                               sb.Opciones(**self.MARCO))
        lista = self._sembrar([lote])
        self.assertEqual(uno.plantas, lista.plantas)
        self.assertEqual(uno.por_sector, lista.por_sector)

    def test_dos_lotes_lejanos_no_disparan_el_tope(self):
        """Dos lotes chicos a un kilómetro no son un marco de un kilómetro.

        La rejilla continua los envuelve a los dos, camino incluido, pero de
        ella solo se construye lo que cae dentro de cada lindero. Contando el
        rectángulo entero, dos huertos de media hectárea con cinta de riego
        darían millones de plantas y el tope los rechazaría sin motivo.
        """
        op = sb.Opciones(sep_lineas=1.5, sep_plantas=0.3,
                         primera_linea=0.75, primera_planta=0.15)
        res = self._sembrar(self._lotes(2, lado=50.0, hueco=1000.0), opciones=op)
        self.assertEqual(sorted(res.por_sector), ["Sector 1", "Sector 2"])
        self.assertEqual(res.por_sector["Sector 1"], res.por_sector["Sector 2"])
        self.assertFalse([m for m in res.mensajes if "aguanta" in m])

    def test_el_tope_de_plantas_se_mira_sobre_el_total(self):
        """Veinte lotes de diez mil plantas pasan del tope aunque ninguno solo.

        Con rejilla por sector cada replanteo cabe de sobra; lo que no cabe es
        la suma, y el tope está para que el dibujo siga siendo manejable.
        """
        op = sb.Opciones(sep_lineas=0.5, sep_plantas=0.5,
                         primera_linea=0.25, primera_planta=0.25)
        res = self._sembrar(self._lotes(6, lado=100.0), continua=False, opciones=op)
        self.assertEqual(res.plantas, 0)
        self.assertTrue(any("subunidades" in m for m in res.mensajes))


@unittest.skipUnless(HAY_SHAPELY, "shapely no está instalado")
class TestEscritura(unittest.TestCase):
    """Lo que acaba en las dos capas."""

    @classmethod
    def setUpClass(cls):
        from test_sectorizar_gis import CapaFalsa, FeatureFalsa, GeomGEOS

        cls.Geom, cls.Feature, cls.Capa = GeomGEOS, FeatureFalsa, CapaFalsa
        from agroft_hidraulica.gis import siembra as gis_sb

        cls.gis = gis_sb
        cls.original = gis_sb.QgsGeometry
        gis_sb.QgsGeometry = GeomGEOS

    @classmethod
    def tearDownClass(cls):
        cls.gis.QgsGeometry = cls.original

    def _resultado(self):
        from shapely.geometry import Polygon

        sector = self.Feature(
            self.Geom(Polygon([(0, 0), (60, 0), (60, 40), (0, 40)])),
            atributos={"nombre": "S1", "retiro_m": 0.0},
        )
        return self.gis.sembrar(
            sector, [(0.0, 0.0), (1.0, 0.0)],
            sb.Opciones(sep_lineas=10.0, sep_plantas=10.0, cultivo="palma",
                        marco=sb.MARCO_TRESBOLILLO),
        )

    def test_escribe_las_dos_capas_con_sus_campos(self):
        from agroft_hidraulica.gis.capas import CAMPOS_LINEAS_SIEMBRA, CAMPOS_PLANTAS

        res = self._resultado()
        lineas = self.Capa([n for n, *_ in CAMPOS_LINEAS_SIEMBRA])
        plantas = self.Capa([n for n, *_ in CAMPOS_PLANTAS])
        self.gis.escribir(lineas, plantas, res, sb.Opciones(cultivo="palma"), sector="S1")

        self.assertEqual(res.lineas_escritas, len(res.lineas))
        self.assertEqual(res.plantas_escritas, res.plantas)
        f = lineas.escritos[0]
        self.assertEqual(f["sector"], "S1")
        self.assertEqual(f["cultivo"], "palma")
        self.assertGreater(f["largo_m"], 0)
        self.assertEqual(f["plantas"], len(res.lineas[0].plantas))
        p = plantas.escritos[0]
        self.assertEqual(p["linea"], "L1")
        self.assertEqual(p["orden"], 1)

    def test_cada_capa_puede_faltar(self):
        """Se pueden querer solo las plantas, o solo las líneas."""
        from agroft_hidraulica.gis.capas import CAMPOS_PLANTAS

        res = self._resultado()
        plantas = self.Capa([n for n, *_ in CAMPOS_PLANTAS])
        self.gis.escribir(None, plantas, res, sb.Opciones())
        self.assertEqual(res.lineas_escritas, 0)
        self.assertEqual(res.plantas_escritas, res.plantas)

    def test_los_identificadores_no_se_repiten(self):
        from agroft_hidraulica.gis.capas import CAMPOS_LINEAS_SIEMBRA, CAMPOS_PLANTAS

        res = self._resultado()
        lineas = self.Capa([n for n, *_ in CAMPOS_LINEAS_SIEMBRA])
        plantas = self.Capa([n for n, *_ in CAMPOS_PLANTAS])
        self.gis.escribir(lineas, plantas, res, sb.Opciones())
        ids_l = [f["id"] for f in lineas.escritos]
        ids_p = [f["id"] for f in plantas.escritos]
        self.assertEqual(len(set(ids_l)), len(ids_l))
        self.assertEqual(len(set(ids_p)), len(ids_p))


if __name__ == "__main__":
    unittest.main(verbosity=2)
