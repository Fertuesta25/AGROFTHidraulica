"""¿Los metros del mapa son metros del suelo?

    python3 tests/test_escala.py

Nace de un caso real: las capas de la red estaban en EPSG:3857 —Web Mercator,
el sistema del mapa base— y el proyecto en UTM 18S. Además de que ninguna
herramienta encontraba nada, el dibujo estaba **midiendo mal**: en Tarapoto,
Web Mercator alarga las distancias un 0.65 %, así que una conducción «de 2000 m»
mide 1987 m en el campo y las hectáreas de los sectores salen un 1.3 % de más.

La distancia geodésica se comprueba contra **pyproj**, que implementa las
fórmulas de Karney y no las de Vincenty: dos implementaciones distintas del
mismo problema, que es la única comparación que dice algo. Si pyproj no está
instalado las comparaciones se saltan —no es dependencia del plugin— y quedan
las identidades que se pueden comprobar sin él.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import escala as esc          # noqa: E402

try:
    from pyproj import Geod, Transformer

    HAY_PYPROJ = True
except ImportError:  # pragma: no cover - depende del entorno
    HAY_PYPROJ = False

#: Sitios repartidos, con el caso de Fernando el primero.
LUGARES = [
    ("Tarapoto", -76.37, -6.49),
    ("Neshuya (Ucayali)", -75.05, -8.85),
    ("Lima", -77.03, -12.05),
    ("Quito (casi el ecuador)", -78.47, -0.18),
    ("Madrid", -3.70, 40.42),
    ("Reikiavik", -21.94, 64.14),
]


class TestDistanciaGeodesica(unittest.TestCase):
    """Vincenty contra Karney: dos caminos al mismo número."""

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_coincide_con_pyproj_en_distancias_cortas(self):
        g = Geod(ellps="WGS84")
        for nombre, lon, lat in LUGARES:
            for dlon, dlat in ((0.01, 0.0), (0.0, 0.01), (0.02, -0.015)):
                _, _, esperado = g.inv(lon, lat, lon + dlon, lat + dlat)
                obtenido = esc.distancia_geodesica(lon, lat, lon + dlon, lat + dlat)
                self.assertIsNotNone(obtenido, nombre)
                self.assertAlmostEqual(obtenido, esperado, delta=0.001, msg=nombre)

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_coincide_tambien_a_mil_kilometros(self):
        g = Geod(ellps="WGS84")
        _, _, esperado = g.inv(-76.37, -6.49, -70.0, 2.0)
        obtenido = esc.distancia_geodesica(-76.37, -6.49, -70.0, 2.0)
        self.assertAlmostEqual(obtenido, esperado, delta=0.01)

    def test_el_mismo_punto_no_dista_nada(self):
        self.assertEqual(esc.distancia_geodesica(-76.37, -6.49, -76.37, -6.49), 0.0)

    def test_un_grado_de_meridiano_ronda_los_ciento_once_kilometros(self):
        """Identidad de bolsillo, para que la prueba no dependa solo de pyproj."""
        d = esc.distancia_geodesica(0.0, 0.0, 0.0, 1.0)
        self.assertAlmostEqual(d, 110_574.0, delta=5.0)


class TestFactorDeEscala(unittest.TestCase):
    """Lo que de verdad se pregunta: ¿cuánto alarga este sistema?"""

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_web_mercator_alarga_lo_que_dice_la_teoria(self):
        """Cuánto alarga Web Mercator, contra la fórmula cerrada del elipsoide."""
        t = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
        for nombre, lon, lat in LUGARES:
            ida = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
            x, y = ida.transform(lon, lat)
            p1 = t.transform(x, y)
            p2 = t.transform(x + 1000.0, y)
            factor = esc.factor_de_escala(1000.0, (p1, p2))
            # Fórmula cerrada del factor de escala de EPSG:3857 respecto al
            # elipsoide: sqrt(1 - e^2 sen^2 phi) / cos(phi). NO es 1/cos(phi),
            # que es la de la esfera y en Madrid ya se separa un 0.18 %: por eso
            # a «pseudo»-Mercator se le llama pseudo. Deducirla y comprobarla
            # aparte vale más que repetir la aproximación de memoria.
            e2 = 2 * esc.F - esc.F**2
            phi = math.radians(lat)
            teorico = math.sqrt(1 - e2 * math.sin(phi) ** 2) / math.cos(phi)
            self.assertAlmostEqual(factor, teorico, delta=1e-4, msg=nombre)

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_y_la_formula_de_la_esfera_se_separa_de_verdad(self):
        """Para que la prueba de arriba no parezca una precisión inventada."""
        lat = 40.42
        e2 = 2 * esc.F - esc.F**2
        phi = math.radians(lat)
        esfera = 1.0 / math.cos(phi)
        elipsoide = math.sqrt(1 - e2 * math.sin(phi) ** 2) / math.cos(phi)
        self.assertGreater(abs(esfera - elipsoide), 1e-3)

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_la_utm_que_toca_no_deforma_casi_nada(self):
        """El contraste: con la zona correcta el aviso no debe saltar."""
        for nombre, lon, lat in LUGARES:
            codigo = esc.zona_utm(lon, lat)
            ida = Transformer.from_crs("EPSG:4326", codigo, always_xy=True)
            vuelta = Transformer.from_crs(codigo, "EPSG:4326", always_xy=True)
            x, y = ida.transform(lon, lat)
            p1 = vuelta.transform(x, y)
            p2 = vuelta.transform(x + 1000.0, y)
            factor = esc.factor_de_escala(1000.0, (p1, p2))
            self.assertLess(abs(factor - 1.0), 0.0011, f"{nombre} en {codigo}")
            self.assertTrue(esc.aceptable(factor), nombre)

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_el_caso_de_tarapoto_en_3857_no_es_aceptable(self):
        """El proyecto real: 2000 m dibujados no son 2000 m de tubería."""
        t = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
        x, y = -8501998.0, -731504.0          # de la barra de estado de QGIS
        factor = esc.factor_de_escala(1000.0, (t.transform(x, y), t.transform(x + 1000.0, y)))
        self.assertAlmostEqual(factor, 1.00654, places=4)
        self.assertFalse(esc.aceptable(factor))
        self.assertAlmostEqual(2000.0 / factor, 1987.0, delta=0.5)

    def test_sin_distancia_real_no_se_inventa_un_factor(self):
        self.assertIsNone(esc.factor_de_escala(1000.0, ((0.0, 0.0), (0.0, 0.0))))
        self.assertIsNone(esc.factor_de_escala(0.0, ((0.0, 0.0), (0.01, 0.0))))

    def test_lo_desconocido_se_da_por_bueno(self):
        """Sin factor no hay motivo para molestar a nadie."""
        self.assertTrue(esc.aceptable(None))


class TestElAviso(unittest.TestCase):
    def test_dice_los_metros_y_los_metros_cuadrados(self):
        texto = esc.explicacion(1.00654, "EPSG:3857")
        self.assertIn("EPSG:3857", texto)
        self.assertIn("+0.65", texto)
        self.assertIn("993", texto)          # 1000 m dibujados
        self.assertIn("UTM", texto)

    def test_la_zona_utm_sale_del_punto(self):
        self.assertEqual(esc.zona_utm(-76.37, -6.49), "EPSG:32718")
        self.assertEqual(esc.zona_utm(-75.05, -8.85), "EPSG:32718")
        self.assertEqual(esc.zona_utm(-3.70, 40.42), "EPSG:32630")
        self.assertEqual(esc.zona_utm(-70.0, 2.0), "EPSG:32619")

    @unittest.skipUnless(HAY_PYPROJ, "sin pyproj para contrastar")
    def test_la_zona_coincide_con_la_que_calcula_pyproj(self):
        from pyproj.database import query_utm_crs_info
        from pyproj.aoi import AreaOfInterest

        for nombre, lon, lat in LUGARES:
            info = query_utm_crs_info(
                datum_name="WGS 84",
                area_of_interest=AreaOfInterest(lon, lat, lon, lat),
            )
            self.assertTrue(info, nombre)
            self.assertEqual(esc.zona_utm(lon, lat), f"EPSG:{info[0].code}", nombre)


if __name__ == "__main__":
    unittest.main(verbosity=2)
