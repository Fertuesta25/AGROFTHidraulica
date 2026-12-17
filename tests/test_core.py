"""Pruebas del núcleo puro (sin QGIS).

    python3 -m pytest tests/test_core.py -q
    python3 tests/test_core.py          # sin pytest, corre con unittest
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import geometria as geo  # noqa: E402
from core import hidraulica as hyd  # noqa: E402
from core import inp as inp_mod  # noqa: E402
from core import solver as solver_mod  # noqa: E402
from core.adt import calcular_adt  # noqa: E402
from core.catalogo import (  # noqa: E402
    Emisor,
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from core.dimensionado import (  # noqa: E402
    SegmentoPortalateral,
    diametro_necesario_mm,
    dimensionar_lateral,
    dimensionar_portalateral,
    dimensionar_red_por_velocidad,
    factor_recuperacion_capital,
    longitud_maxima_lateral,
    por_diametro_economico,
    por_velocidad,
    verificar_lateral,
)
from core.red import (  # noqa: E402
    ModoEmisor,
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)


class TestPorOmision(unittest.TestCase):
    def test_darcy_weisbach_y_sin_perdidas_locales(self):
        from core.red import ParametrosProyecto

        p = ParametrosProyecto()
        self.assertEqual(p.metodo_perdida, "DW")
        self.assertFalse(p.incluir_perdidas_locales)

    def test_f_de_christiansen_con_la_formula_del_proyecto(self):
        pos = [0.5 + i for i in range(100)]
        q, d = 100 * 2.0 / 3.6e6, 0.0136
        # con Hazen-Williams es el de siempre, con m = 1.852
        self.assertAlmostEqual(hyd.factor_salidas_metodo(pos, pos[-1], q, d, "HW"),
                               hyd.factor_salidas(pos, pos[-1], 1.852))
        # con Darcy-Weisbach, la suma tramo a tramo con la fórmula real
        f_dw = hyd.factor_salidas_metodo(pos, pos[-1], q, d, "DW", rug_mm=0.0015)
        n, total, ant = len(pos), 0.0, 0.0
        for k, x in enumerate(pos):
            total += hyd.hf_darcy_weisbach(q * (n - k) / n, x - ant, d, 0.0015)
            ant = x
        self.assertAlmostEqual(f_dw, total / hyd.hf_darcy_weisbach(q, pos[-1], d, 0.0015))
        # en este lateral el exponente efectivo ronda 1.98, no el 1.75 de Blasius:
        # un m fijo daría un F un 8 % más alto
        self.assertLess(f_dw, 0.95 * hyd.factor_salidas(pos, pos[-1], 1.75))


class TestHidraulica(unittest.TestCase):
    def test_hazen_williams_valor_conocido(self):
        # Q = 50 L/s, D = 200 mm, L = 1000 m, C = 150
        h = hyd.hf_hazen_williams(0.050, 1000.0, 0.200, 150.0)
        # v = 1.59 m/s, J ~ 9.8 m/km segun tablas de Hazen-Williams
        self.assertAlmostEqual(h, 9.85, delta=0.15)
        # y el gradiente por km es el mismo que la perdida en 1 km
        self.assertAlmostEqual(
            hyd.hf_hazen_williams(0.050, 100.0, 0.200, 150.0), h / 10.0, places=9
        )

    def test_hf_crece_con_caudal(self):
        a = hyd.hf_hazen_williams(0.01, 100, 0.1)
        b = hyd.hf_hazen_williams(0.02, 100, 0.1)
        self.assertGreater(b, a)
        # exponente 1.852
        self.assertAlmostEqual(b / a, 2**1.852, delta=0.01)

    def test_darcy_similar_a_hw_en_turbulento(self):
        q, l, d = 0.05, 1000.0, 0.2
        hw = hyd.hf_hazen_williams(q, l, d, 150.0)
        dw = hyd.hf_darcy_weisbach(q, l, d, 0.0015)
        self.assertLess(abs(hw - dw) / hw, 0.25)

    def test_factor_friccion_laminar(self):
        self.assertAlmostEqual(hyd.factor_friccion(1000, 0.05, 1.5e-6), 0.064, places=3)

    def test_christiansen_valores_tabulados(self):
        # Tabla de Christiansen (m = 1.852):
        #   N=5 -> 0.457 ; N=10 -> 0.402 ; N=20 -> 0.376 ; N=100 -> 0.356
        for n, esperado in ((5, 0.457), (10, 0.402), (20, 0.376), (100, 0.356)):
            self.assertAlmostEqual(
                hyd.factor_christiansen(n, 1.852, primera_a_mitad=False),
                esperado,
                delta=0.004,
                msg=f"N={n}",
            )
        # con primera salida a media distancia, F baja
        self.assertLess(
            hyd.factor_christiansen(10, 1.852, True),
            hyd.factor_christiansen(10, 1.852, False),
        )

    def test_christiansen_tiende_a_1_sobre_m_mas_1(self):
        f = hyd.factor_christiansen(10000, 1.852, primera_a_mitad=False)
        self.assertAlmostEqual(f, 1 / 2.852, delta=0.001)

    def test_uniformidad_perfecta(self):
        u = hyd.uniformidad_caudales([4.0] * 20)
        self.assertAlmostEqual(u["cu"], 100.0)
        self.assertAlmostEqual(u["du"], 100.0)

    def test_uniformidad_variable(self):
        u = hyd.uniformidad_caudales([3.6, 3.8, 4.0, 4.2, 4.4])
        self.assertLess(u["cu"], 100.0)
        self.assertGreater(u["cu"], 90.0)
        self.assertLess(u["du"], u["cu"] + 1)

    def test_regla_del_20_por_ciento(self):
        # emisor con x = 0.5 y 10% de variación de caudal -> 20% de la presión
        self.assertAlmostEqual(hyd.presion_admisible_20pct(10.0, 0.5, 0.10), 2.0)

    def test_autocompensante_usa_su_banda_de_regulacion(self):
        """Con x ~ 0 el caudal no depende de la presión: manda la banda."""
        self.assertAlmostEqual(
            hyd.presion_admisible_20pct(15.0, 0.0, 0.10, 7.0, 40.0), 33.0
        )
        # sin banda conocida, valor conservador
        self.assertAlmostEqual(hyd.presion_admisible_20pct(15.0, 0.0, 0.10), 15.0)

    def test_potencia(self):
        # 50 L/s a 40 m con 70% de eficiencia
        kw = hyd.potencia_kw(0.050, 40.0, 0.70)
        self.assertAlmostEqual(kw, 28.0, delta=0.5)
        self.assertAlmostEqual(hyd.potencia_hp(0.050, 40.0, 0.70), kw / 0.7457, places=6)


class TestCatalogoDeNorma(unittest.TestCase):
    """Las tablas de norma, comprobadas contra sí mismas.

    Son datos transcritos de una tabla impresa, y un dígito mal en un diámetro
    interior no da error: da un cálculo hidráulico creíble y equivocado. Por eso
    la transcripción se verifica con controles que no dependen de haberla leído
    bien, sino de relaciones que la propia norma obliga a cumplir.
    """

    def setUp(self):
        self.cat = catalogo_por_defecto()

    def test_en_pvc_el_diametro_interior_cuadra_con_el_espesor(self):
        """DE - 2e = DI. Es una igualdad, no una aproximación.

        La tabla del fabricante publica las tres cosas, así que cualquier error
        de dígito en cualquiera de ellas rompe esta cuenta.
        """
        pvc = self.cat.por_material("PVC")
        self.assertEqual(len(pvc), 58)
        for t in pvc:
            with self.subTest(tuberia=t.etiqueta()):
                self.assertAlmostEqual(t.de_mm - 2 * t.espesor_mm, t.di_mm, places=6)

    def test_las_dos_resinas_de_pe_comparten_espesor_a_igual_sdr(self):
        """El espesor sale del DN y la SDR; la resina solo cambia la presión.

        Es lo que permite escribir la tabla una vez, y es también el control
        cruzado: la tabla publicada de PE 100 tiene que dar exactamente los
        mismos espesores que la de PE 80 en las SDR que comparten.
        """
        pe80 = {(t.nominal, t.sdr): t.espesor_mm for t in self.cat.por_material("PE 80")}
        pe100 = {(t.nominal, t.sdr): t.espesor_mm for t in self.cat.por_material("PE 100")}
        comunes = set(pe80) & set(pe100)
        self.assertGreater(len(comunes), 150, "apenas se solapan: algo se perdió")
        for clave in sorted(comunes):
            with self.subTest(dn_sdr=clave):
                self.assertAlmostEqual(pe80[clave], pe100[clave], places=6)

    def test_en_pe_el_espesor_es_coherente_con_la_sdr(self):
        """e >= DN/SDR, que es la definición de la relación de dimensiones.

        La norma redondea al alza sobre una escala de espesores preferentes, así
        que se admite holgura por arriba; lo que no cabe es un espesor **menor**
        que el que la SDR exige, porque eso sería una tubería que no aguanta su
        propia presión nominal.
        """
        for t in self.cat.por_material("PE 80") + self.cat.por_material("PE 100"):
            with self.subTest(tuberia=t.etiqueta()):
                self.assertGreater(t.sdr, 0)
                minimo = max(2.0, t.de_mm / t.sdr)
                self.assertGreaterEqual(t.espesor_mm, minimo - 0.65)
                self.assertLessEqual(t.espesor_mm, minimo + 0.75)

    def test_ninguna_tuberia_se_etiqueta_por_encima_de_lo_que_aguanta(self):
        """PN = 2·(MRS/C)/(SDR−1), con MRS 8 MPa en PE 80 y 10 en PE 100.

        La cuenta casi nunca cae justo en un valor de la serie de presiones, así
        que la norma **etiqueta hacia abajo**: una SDR 21 en PE 80 da 6.4 bar y
        se vende como PN 6. Lo que no puede pasar nunca es lo contrario —una
        etiqueta por encima de lo que la pared aguanta—, y eso es lo que se
        comprueba. El margen por arriba se acota también, porque una etiqueta
        muy por debajo de la cuenta delataría una columna mal leída.
        """
        for material, mrs in (("PE 80", 8.0), ("PE 100", 10.0)):
            sigma = mrs / 1.25
            for t in self.cat.por_material(material):
                with self.subTest(tuberia=t.etiqueta()):
                    calculada = 20.0 * sigma / (t.sdr - 1.0)
                    self.assertGreaterEqual(
                        calculada, t.pn_bar - 1e-9,
                        f"SDR {t.sdr:g} solo da {calculada:.2f} bar y se etiqueta "
                        f"PN {t.pn_bar:g}",
                    )
                    self.assertLess(
                        (calculada - t.pn_bar) / t.pn_bar, 0.12,
                        f"SDR {t.sdr:g} da {calculada:.2f} bar: PN {t.pn_bar:g} "
                        "queda demasiado por debajo",
                    )

    def test_el_pe_de_riego_no_se_mezcla_con_el_de_norma(self):
        """Un lateral de goteo de 16 mm no es una ISO 4427 de 16 mm.

        La 4427 es tubería de presión: su DN 16 más fino lleva 2 mm de pared y
        deja 12 mm de paso, mientras que el lateral de riego ronda 13.8. Usar
        uno por el otro cambia la pérdida de un lateral de 100 m de forma nada
        despreciable, así que van en materiales distintos.
        """
        riego = {t.nominal: t.di_mm for t in self.cat.por_material("PE riego")}
        norma = {t.nominal: t.di_mm for t in self.cat.por_material("PE 80")}
        self.assertAlmostEqual(riego["16 mm"], 13.8, places=3)
        self.assertLess(max(norma.get("16 mm", 0), 0), riego["16 mm"])

    def test_hay_las_cinco_familias_y_sus_presiones(self):
        self.assertEqual(
            self.cat.materiales(), ["PE riego", "Rivulis Hydro PC", "Rivulis Ro-Drip",
                                    "Rivulis T-Tape", "PVC", "PE 80", "PE 100"]
        )
        self.assertEqual(self.cat.presiones("Rivulis Ro-Drip"), [0.56, 0.7, 1.05])
        self.assertEqual(self.cat.presiones("Rivulis Hydro PC"), [3.0, 3.5])
        self.assertEqual(self.cat.presiones("PVC"), [5.0, 7.5, 10.0, 15.0])
        self.assertEqual(self.cat.presiones("PE riego"), [2.5, 4.0])
        self.assertIn(20.0, self.cat.presiones("PE 100"))
        self.assertNotIn(3.2, self.cat.presiones("PE 100"))
        self.assertIn(3.2, self.cat.presiones("PE 80"))

    def test_filtrar_por_presion_da_solo_esa_clase(self):
        for t in self.cat.filtrar("PVC", 10.0):
            self.assertEqual(t.clase, "C-10")
        self.assertEqual(len(self.cat.filtrar("PVC", 10.0)), 15)
        self.assertEqual(self.cat.filtrar("PVC", 99.0), [])

    def test_el_mismo_tubo_sube_de_clase_al_pasar_a_pe_100(self):
        """Misma pared, más presión: es la ventaja de la resina, no otra tubería."""
        def busca(material, dn, sdr):
            return next(
                t for t in self.cat.por_material(material)
                if t.nominal == dn and t.sdr == sdr
            )

        a, b = busca("PE 80", "63 mm", 11), busca("PE 100", "63 mm", 11)
        self.assertAlmostEqual(a.di_mm, b.di_mm, places=6)
        self.assertAlmostEqual(a.pn_bar, 12.5)
        self.assertAlmostEqual(b.pn_bar, 16.0)

    def test_ningun_diametro_interior_es_absurdo(self):
        for t in self.cat.tuberias:
            with self.subTest(tuberia=t.etiqueta()):
                self.assertGreater(t.di_mm, 0)
                self.assertLess(t.di_mm, t.de_mm)
                self.assertGreater(t.di_mm, t.de_mm * 0.35, "pared imposible de gruesa")


class TestGeometria(unittest.TestCase):
    def setUp(self):
        self.linea = [(0.0, 0.0), (100.0, 0.0)]

    def test_longitud(self):
        self.assertAlmostEqual(geo.longitud(self.linea), 100.0)
        self.assertAlmostEqual(geo.longitud([(0, 0), (3, 4)]), 5.0)

    def test_interpolar(self):
        self.assertEqual(geo.interpolar(self.linea, 25.0), (25.0, 0.0))
        self.assertEqual(geo.interpolar([(0, 0), (0, 10), (10, 10)], 15.0), (5.0, 10.0))

    def test_puntos_espaciados_primero_a_mitad(self):
        pts = geo.puntos_espaciados(self.linea, 10.0, primero_a_mitad=True)
        self.assertEqual(len(pts), 10)
        self.assertAlmostEqual(pts[0][0], 5.0)
        self.assertAlmostEqual(pts[-1][0], 95.0)

    # --- cruces --------------------------------------------------------

    def test_corte_de_dos_segmentos_que_se_cruzan(self):
        q = geo.corte_segmentos((0, 0), (10, 10), (0, 10), (10, 0))
        self.assertIsNotNone(q)
        self.assertAlmostEqual(q[0], 5.0)
        self.assertAlmostEqual(q[1], 5.0)

    def test_los_paralelos_no_se_cruzan(self):
        self.assertIsNone(geo.corte_segmentos((0, 0), (10, 0), (0, 5), (10, 5)))

    def test_los_colineales_solapados_no_dan_punto(self):
        """Su intersección es un tramo entero: elegir un punto sería inventarlo."""
        self.assertIsNone(geo.corte_segmentos((0, 0), (10, 0), (4, 0), (20, 0)))

    def test_los_que_no_llegan_a_tocarse_no_se_cruzan(self):
        """Dos tuberías que se quedan a un palmo no están conectadas."""
        self.assertIsNone(geo.corte_segmentos((0, 0), (10, 0), (5, 1), (5, 20)))

    def test_tocarse_cuenta_como_cruzarse(self):
        """Un lateral que muere sobre el portalateral: en el mapa se ven unidos.

        Es el caso que más falta hace, porque sin nodo en ese punto la red no
        está conectada aunque el dibujo diga que sí.
        """
        q = geo.corte_segmentos((0, 0), (100, 0), (40, 0), (40, 50))
        self.assertIsNotNone(q)
        self.assertAlmostEqual(q[0], 40.0)
        self.assertAlmostEqual(q[1], 0.0)

    def test_una_polilinea_puede_cruzar_a_otra_dos_veces(self):
        zigzag = [(0, -5), (0, 5), (50, 5), (50, -5)]
        recta = [(-10, 0), (60, 0)]
        puntos = sorted(geo.intersecciones(recta, zigzag))
        self.assertEqual(len(puntos), 2)
        self.assertAlmostEqual(puntos[0][0], 0.0)
        self.assertAlmostEqual(puntos[1][0], 50.0)

    def test_el_mismo_cruce_no_se_devuelve_dos_veces(self):
        """Cruzar justo en un vértice lo encuentran los dos segmentos vecinos."""
        codo = [(0, -10), (0, 0), (10, 0)]
        recta = [(-5, -5), (5, 5)]
        self.assertEqual(len(geo.intersecciones(codo, recta)), 1)

    def test_puntos_espaciados_desde_separacion(self):
        pts = geo.puntos_espaciados(self.linea, 10.0, primero_a_mitad=False)
        self.assertEqual(len(pts), 10)
        self.assertAlmostEqual(pts[0][0], 10.0)
        self.assertAlmostEqual(pts[-1][0], 100.0)

    def test_n_puntos_coincide_con_generacion(self):
        for largo in (7.0, 50.0, 100.0, 103.3):
            for sep in (2.0, 5.0, 9.0):
                for mitad in (True, False):
                    n = geo.n_puntos_espaciados(largo, sep, mitad)
                    pts = geo.puntos_espaciados([(0, 0), (largo, 0)], sep, mitad)
                    self.assertEqual(n, len(pts), f"largo={largo} sep={sep} mitad={mitad}")

    def test_perpendicular(self):
        p = geo.perpendicular((0.0, 0.0), 0.0, 10.0, "izq")
        self.assertAlmostEqual(p[0], 0.0, places=6)
        self.assertAlmostEqual(p[1], 10.0, places=6)
        p = geo.perpendicular((0.0, 0.0), 0.0, 10.0, "der")
        self.assertAlmostEqual(p[1], -10.0, places=6)

    def test_area(self):
        self.assertAlmostEqual(geo.area_poligono([(0, 0), (10, 0), (10, 10), (0, 10)]), 100.0)


class TestConexionDelEmisor(unittest.TestCase):
    """La pérdida del emisor se calcula con el método del proyecto.

    Hasta la 0.17.3 iba siempre con Hazen-Williams aunque el lateral estuviera
    en Darcy-Weisbach. Además de dar un número distinto, mezclaba dos leyes de
    fricción dentro de la misma suma.
    """

    #: cinta de 16 mm, emisores integrados cada 10 cm
    D = 0.0138
    Q = 545.5 / 3_600_000.0          # m3/s

    def test_con_darcy_usa_darcy(self):
        le = hyd.longitud_equivalente_emisor("in_line")
        esperado = hyd.hf_darcy_weisbach(self.Q, le, self.D, 0.0015)
        self.assertAlmostEqual(
            hyd.hf_conexion_emisor(self.Q, self.D, "in_line", "DW"), esperado, places=12
        )

    def test_con_hazen_williams_usa_hazen_williams(self):
        le = hyd.longitud_equivalente_emisor("in_line")
        esperado = hyd.hf_hazen_williams(self.Q, le, self.D, 150.0)
        self.assertAlmostEqual(
            hyd.hf_conexion_emisor(self.Q, self.D, "in_line", "HW"), esperado, places=12
        )

    def test_los_dos_metodos_no_dan_lo_mismo_en_una_cinta(self):
        """Si coincidieran, la prueba anterior no probaría nada."""
        hw = hyd.hf_conexion_emisor(self.Q, self.D, "in_line", "HW")
        dw = hyd.hf_conexion_emisor(self.Q, self.D, "in_line", "DW")
        self.assertLess(hw, dw, "Hazen-Williams se queda corta en régimen de cinta")
        self.assertGreater(abs(hw / dw - 1), 0.05)

    def test_la_longitud_equivalente_del_fabricante_manda_sobre_la_tabla(self):
        propia = hyd.hf_conexion_emisor(self.Q, self.D, "in_line", "DW", le_m=0.06)
        tabla = hyd.hf_conexion_emisor(self.Q, self.D, "in_line", "DW")
        self.assertAlmostEqual(propia / tabla, 0.06 / 0.10, places=9)
        self.assertAlmostEqual(hyd.longitud_equivalente_emisor("in_line", 0.06), 0.06)
        self.assertAlmostEqual(hyd.longitud_equivalente_emisor("in_line", 0.0), 0.10)

    def test_un_tipo_desconocido_cae_en_el_valor_por_defecto(self):
        self.assertAlmostEqual(
            hyd.longitud_equivalente_emisor("lo_que_sea"), hyd.LE_CONEXION_POR_DEFECTO
        )


class TestRangoDeHazenWilliams(unittest.TestCase):
    """Dónde deja de valer Hazen-Williams, y hacia qué lado se equivoca."""

    def test_reynolds(self):
        q, d = 0.5 / 1000.0, 0.05
        v = q / (math.pi * d * d / 4.0)
        self.assertAlmostEqual(hyd.reynolds(q, d), v * d / hyd.NU_AGUA_20C, places=6)
        self.assertEqual(hyd.reynolds(q, 0.0), 0.0)

    def test_en_una_matriz_las_dos_formulas_se_parecen(self):
        """Es el terreno para el que se ajustó Hazen-Williams."""
        desvio = hyd.desvio_hazen_williams(0.020, 0.1054)
        self.assertLess(abs(desvio), 0.10)
        self.assertEqual(hyd.motivos_fuera_de_rango_hw(0.020, 0.1054), [])

    def test_en_un_lateral_se_queda_corta_y_eso_es_lo_peligroso(self):
        """El signo importa: menos pérdida calculada es menos presión prevista."""
        desvio = hyd.desvio_hazen_williams(545.5 / 3_600_000.0, 0.0138)
        self.assertLess(desvio, -0.10)

    def test_el_desvio_no_es_monotono_con_el_reynolds(self):
        """Y conviene saberlo: el peor caso no está en el caudal más pequeño.

        El máximo desvío cae en la banda de transición, entre Re 2300 y 4000,
        donde el plugin interpola entre laminar y turbulento. Por encima de
        Re 4000 el desvío afloja, y más abajo, ya en laminar franco, se dispara
        otra vez. Una prueba que exigiera monotonía estaría inventando una
        propiedad que el modelo no tiene.
        """
        caudales = [2000, 1000, 545, 300, 150, 60, 20]     # L/h en la misma cinta
        desvios = [
            hyd.desvio_hazen_williams(q / 3_600_000.0, 0.0138) for q in caudales
        ]
        self.assertTrue(all(d < 0 for d in desvios), "HW siempre se queda corta aquí")
        self.assertGreater(desvios[0], -0.05, "a Re alto las dos fórmulas coinciden")
        self.assertLess(desvios[-1], -0.50, "en laminar franco el error es enorme")
        # el tramo no monótono, que es el que sorprende: a 150 L/h (Re 3 800,
        # dentro de la banda de transición) el desvío es PEOR que a 60 L/h
        i150, i60 = caudales.index(150), caudales.index(60)
        self.assertLess(desvios[i150], desvios[i60])
        self.assertTrue(2300 <= hyd.reynolds(150 / 3_600_000.0, 0.0138) <= 4000)

    def test_el_desvio_no_depende_de_la_longitud(self):
        """Las dos fórmulas son lineales en L, así que el cociente es el mismo."""
        q, d = 545.5 / 3_600_000.0, 0.0138
        largo = hyd.hf_hazen_williams(q, 137.0, d) / hyd.hf_darcy_weisbach(q, 137.0, d)
        self.assertAlmostEqual(hyd.desvio_hazen_williams(q, d), largo - 1.0, places=12)

    def test_los_motivos_nombran_el_reynolds_y_el_diametro(self):
        motivos = hyd.motivos_fuera_de_rango_hw(60.0 / 3_600_000.0, 0.0138)
        self.assertEqual(len(motivos), 2)
        self.assertIn("Reynolds", motivos[0])
        self.assertIn("13.8 mm", motivos[1])

    def test_sin_caudal_no_se_inventa_un_motivo_de_reynolds(self):
        motivos = hyd.motivos_fuera_de_rango_hw(0.0, 0.0138)
        self.assertTrue(all("Reynolds" not in m for m in motivos))


class TestAvisoDelMetodo(unittest.TestCase):
    """El aviso que se le enseña al usuario, con su signo y su motivo."""

    def setUp(self):
        from core.catalogo import Tuberia

        self.cinta = Tuberia(
            material="PE cinta", clase="6 mil", nominal="16 mm", de_mm=16.0,
            di_mm=13.8, pn_bar=1.0, c_hw=150.0, rug_mm=0.0015,
        )
        self.matriz = Tuberia(
            material="PVC", clase="C-10", nominal="110 mm", de_mm=110.0,
            di_mm=105.4, pn_bar=10.0, c_hw=150.0, rug_mm=0.0015,
        )
        self.q_cinta = 545.5 / 3_600_000.0

    def _aviso(self, q, tuberia, metodo):
        from core.dimensionado import aviso_metodo_perdida

        return aviso_metodo_perdida(q, tuberia, metodo)

    def test_con_darcy_no_se_avisa_de_nada(self):
        self.assertEqual(self._aviso(self.q_cinta, self.cinta, "DW"), "")

    def test_en_una_matriz_tampoco(self):
        self.assertEqual(self._aviso(0.020, self.matriz, "HW"), "")

    def test_en_una_cinta_avisa_y_dice_hacia_donde_falla(self):
        texto = self._aviso(self.q_cinta, self.cinta, "HW")
        self.assertIn("MENOS", texto)
        self.assertIn("13.8 mm", texto)
        self.assertIn("Darcy-Weisbach", texto)

    def test_sin_caudal_no_hay_nada_que_comparar(self):
        self.assertEqual(self._aviso(0.0, self.cinta, "HW"), "")

    def test_el_lateral_lo_lleva_entre_sus_mensajes(self):
        from core.catalogo import Emisor
        from core.dimensionado import verificar_lateral

        emisor = Emisor(
            nombre="cinta 1 L/h", tipo="gotero", k=1.0 / 10 ** 0.5, x=0.5,
            q_nom_lh=1.0, p_nom_mca=10.0, p_min_mca=4.0, p_max_mca=15.0,
        )
        con_hw = verificar_lateral(
            emisor, 400, 0.10, self.cinta, 0.0,
            ParametrosProyecto(metodo_perdida="HW"), conexion="in_line",
        )
        con_dw = verificar_lateral(
            emisor, 400, 0.10, self.cinta, 0.0,
            ParametrosProyecto(metodo_perdida="DW"), conexion="in_line",
        )
        self.assertTrue(any("Hazen-Williams" in m for m in con_hw.mensajes))
        self.assertFalse(any("Hazen-Williams" in m for m in con_dw.mensajes))

        # Y la parte de las conexiones sigue ahora al método. Se comprueba por
        # una propiedad y no repitiendo la fórmula: con el mismo caudal y el
        # mismo diámetro, el tramo recto y las conexiones se multiplican por
        # EXACTAMENTE el mismo factor al pasar de una fórmula a la otra, porque
        # las dos son lineales en la longitud. Así que la pérdida total con
        # Darcy tiene que ser la de Hazen-Williams por ese factor, corregida por
        # el F de Christiansen, que sí cambia de exponente. Si las conexiones se
        # quedaran en Hazen-Williams, el cociente saldría menor.
        q = 400 * emisor.q_nom_m3s
        factor = 1.0 / (1.0 + hyd.desvio_hazen_williams(q, self.cinta.di_m))
        # el F de Darcy-Weisbach va tramo a tramo, como el lateral de la red
        f_dw = hyd.factor_christiansen_metodo(400, 400 * 0.10, q, self.cinta.di_m, "DW",
                                              self.cinta.c_hw, self.cinta.rug_mm)
        factor *= f_dw / hyd.factor_christiansen(400, 1.852)
        self.assertAlmostEqual(con_dw.hf / con_hw.hf, factor, places=9)


class TestExponenteUnico(unittest.TestCase):
    """El F rápido de Christiansen usa el mismo exponente que el resto (1.75 en DW)."""

    def test_hf_multiple_salidas_dw_igual_que_la_red(self):
        """El F rápido con Darcy-Weisbach es el mismo que usa el lateral de la red."""
        q, l_m, d, n = 320 / 3.6e6, 99.75, 0.0138, 200
        s = l_m / n
        pos = [s / 2 + i * s for i in range(n)]
        f_red = hyd.factor_salidas_metodo(pos, pos[-1], q, d, "DW", 150, 0.0015)
        self.assertAlmostEqual(hyd.factor_christiansen_metodo(n, l_m, q, d, "DW", 150, 0.0015),
                               f_red, places=12)
        h = hyd.hf_darcy_weisbach(q, l_m, d, 0.0015)
        self.assertAlmostEqual(hyd.hf_multiple_salidas(q, l_m, d, n, "DW", rug_mm=0.0015),
                               h * f_red, places=12)

    def test_hazen_williams_sigue_siendo_la_cerrada(self):
        self.assertEqual(hyd.factor_christiansen_metodo(30, 30, 0.001, 0.016, "HW"),
                         hyd.factor_christiansen(30, 1.852, True))


class TestMetodoFueraDeRangoEnLaRed(unittest.TestCase):
    """«Verificar red» avisa de las tuberías donde Hazen-Williams no aplica."""

    def _red(self, metodo="HW", di_mm=17.0, con_caudal=True):
        from core import revision as rev

        red = red_lineal(6, sep=5.0, di_mm=di_mm)
        red.parametros.metodo_perdida = metodo
        if con_caudal:
            # caudales como los dejaría el solver: el lateral se va vaciando
            for i, t in enumerate(red.tramos.values()):
                t.caudal_m3s = (6 - i) * 4.0 / 3_600_000.0
        return red, rev

    def test_avisa_en_un_lateral_calculado_con_hazen_williams(self):
        red, rev = self._red("HW")
        problemas = {p.clave: p for p in rev.revisar(red)}
        self.assertIn("metodo_fuera_de_rango", problemas)
        aviso = problemas["metodo_fuera_de_rango"]
        self.assertFalse(aviso.bloquea, "es un aviso, no impide calcular")
        self.assertTrue(aviso.tramos)
        self.assertIn("Darcy-Weisbach", aviso.detalle)
        self.assertIn("INSEGURO", aviso.detalle)

    def test_con_darcy_weisbach_no_dice_nada(self):
        red, rev = self._red("DW")
        self.assertNotIn(
            "metodo_fuera_de_rango", {p.clave for p in rev.revisar(red)}
        )

    def test_antes_de_calcular_no_hay_nada_que_mirar(self):
        """Sin caudal no se sabe en qué régimen va la tubería."""
        red, rev = self._red("HW", con_caudal=False)
        self.assertNotIn(
            "metodo_fuera_de_rango", {p.clave for p in rev.revisar(red)}
        )

    def test_una_red_de_conduccion_no_se_queja(self):
        """En el terreno de Hazen-Williams no puede salir ruido."""
        from core import revision as rev
        from core.catalogo import catalogo_por_defecto

        cat = catalogo_por_defecto()
        tub = min(cat.por_material("PVC"), key=lambda t: abs(t.di_mm - 105.0))
        red = Red(parametros=ParametrosProyecto(metodo_perdida="HW"))
        red.add_nodo(Nodo("F1", TipoNodo.FUENTE, 0, 0, 100.0, carga_fija=130.0))
        red.add_nodo(Nodo("N1", TipoNodo.UNION, 100, 0, 100.0, demanda_m3s=0.020))
        t = Tramo("T1", TipoTramo.MATRIZ, "F1", "N1", 100.0, tuberia=tub)
        t.caudal_m3s = 0.020
        red.add_tramo(t)
        self.assertNotIn(
            "metodo_fuera_de_rango", {p.clave for p in rev.revisar(red)}
        )

    def test_las_bombas_y_las_valvulas_no_entran(self):
        """No son tuberías: no tienen diámetro interior que juzgar."""
        from core import revision as rev

        red, _ = self._red("HW")
        for t in red.tramos.values():
            t.tipo = TipoTramo.VALVULA
        self.assertNotIn(
            "metodo_fuera_de_rango", {p.clave for p in rev.revisar(red)}
        )


class TestTrazadoRestringido(unittest.TestCase):
    """El vértice que sale al dibujar con longitud fija o ángulo ajustado.

    Es lo que permite replantear sobre el plano: la dirección se apunta con el
    ratón, que es lo que el ratón sabe hacer, y la medida la pone el número.
    """

    def test_sin_restricciones_devuelve_el_cursor(self):
        p = geo.punto_restringido((0.0, 0.0), (37.0, 12.0))
        self.assertAlmostEqual(p[0], 37.0)
        self.assertAlmostEqual(p[1], 12.0)

    def test_la_longitud_se_respeta_al_milimetro(self):
        for destino in ((1.0, 0.0), (0.3, 0.4), (-120.0, 55.0), (0.0, -3.0)):
            p = geo.punto_restringido((10.0, -5.0), destino, longitud_fija=100.0)
            self.assertAlmostEqual(geo.distancia((10.0, -5.0), p), 100.0, places=9)

    def test_la_direccion_es_la_del_cursor(self):
        """Estirar hasta la longitud pedida no puede torcer el trazo."""
        origen, destino = (0.0, 0.0), (30.0, 40.0)
        p = geo.punto_restringido(origen, destino, longitud_fija=100.0)
        self.assertAlmostEqual(
            geo.azimut_norte(origen, p), geo.azimut_norte(origen, destino), places=9
        )
        self.assertAlmostEqual(p[0], 60.0, places=6)
        self.assertAlmostEqual(p[1], 80.0, places=6)

    def test_el_cursor_lejos_tambien_se_recorta(self):
        """No es solo estirar: si el cursor se pasa, el vértice se queda corto."""
        p = geo.punto_restringido((0.0, 0.0), (0.0, 500.0), longitud_fija=100.0)
        self.assertAlmostEqual(p[1], 100.0, places=6)

    def test_el_ajuste_de_angulo_va_sobre_el_azimut(self):
        """Lo que se ajusta es lo que se lee en campo, no el ángulo interno."""
        p = geo.punto_restringido((0.0, 0.0), (100.0, 100.0), paso_azimut=15.0)
        self.assertAlmostEqual(geo.azimut_norte((0.0, 0.0), p), 45.0, places=6)
        p = geo.punto_restringido((0.0, 0.0), (10.0, 74.0), paso_azimut=15.0)
        self.assertAlmostEqual(geo.azimut_norte((0.0, 0.0), p), 15.0, places=6)
        p = geo.punto_restringido((0.0, 0.0), (5.0, 100.0), paso_azimut=15.0)
        self.assertAlmostEqual(geo.azimut_norte((0.0, 0.0), p), 0.0, places=6)

    def test_el_ajuste_solo_conserva_la_longitud_libre(self):
        """Sin longitud fija, ajustar el ángulo no cambia cuánto mide el trazo."""
        origen, destino = (5.0, 5.0), (60.0, 33.0)
        libre = geo.distancia(origen, destino)
        p = geo.punto_restringido(origen, destino, paso_azimut=15.0)
        self.assertAlmostEqual(geo.distancia(origen, p), libre, places=9)

    def test_las_dos_restricciones_a_la_vez(self):
        p = geo.punto_restringido(
            (0.0, 0.0), (4.0, 120.0), longitud_fija=250.0, paso_azimut=15.0
        )
        self.assertAlmostEqual(geo.distancia((0.0, 0.0), p), 250.0, places=9)
        self.assertAlmostEqual(geo.azimut_norte((0.0, 0.0), p), 0.0, places=6)

    def test_con_el_cursor_en_el_origen_no_se_inventa_direccion(self):
        """Devolver el origen dejaría un tramo de longitud cero.

        Pasa de verdad: el primer clic del segundo vértice suele caer encima del
        primero mientras el usuario se orienta.
        """
        p = geo.punto_restringido((7.0, 7.0), (7.0, 7.0), longitud_fija=100.0)
        self.assertEqual(tuple(p), (7.0, 7.0))

    def test_una_longitud_negativa_no_da_la_vuelta_al_trazo(self):
        p = geo.punto_restringido((0.0, 0.0), (0.0, 50.0), longitud_fija=-100.0)
        self.assertAlmostEqual(p[1], 50.0, places=6)

    def test_sigue_valiendo_para_la_linea_de_referencia(self):
        """La sectorización usa estas mismas cuentas por otro nombre."""
        from core import sectorizar as sec

        self.assertIs(sec.azimut_de, geo.azimut_norte)
        self.assertIs(sec.punto_con_azimut, geo.punto_con_azimut)
        self.assertEqual(sec.PASO_ANGULO, geo.PASO_AZIMUT)


class TestCatalogo(unittest.TestCase):
    def test_por_defecto_no_vacio(self):
        c = catalogo_por_defecto()
        self.assertGreater(len(c.tuberias), 20)
        self.assertTrue(c.por_material("PVC"))
        self.assertTrue(c.por_material("PE riego"))

    def test_orden_por_diametro(self):
        c = catalogo_por_defecto()
        dis = [t.di_mm for t in c.ordenado()]
        self.assertEqual(dis, sorted(dis))

    def test_seleccion_por_velocidad(self):
        c = catalogo_por_defecto()
        t = c.menor_que_cumpla_velocidad(0.020, 1.5, "PVC")
        self.assertIsNotNone(t)
        self.assertLessEqual(t.velocidad(0.020), 1.5)
        # el inmediato anterior debe incumplir
        menores = [x for x in c.por_material("PVC") if x.di_mm < t.di_mm]
        if menores:
            self.assertGreater(menores[-1].velocidad(0.020), 1.5)

    def test_emisor_autocompensante(self):
        e = Emisor("AC 4", "gotero", 4.0, 0.0, 4.0, 15.0, 7.0, 40.0)
        self.assertTrue(e.autocompensante)
        self.assertAlmostEqual(e.caudal_lh(20.0), 4.0)
        self.assertAlmostEqual(e.caudal_lh(10.0), 4.0)
        self.assertAlmostEqual(e.caudal_lh(7.0), 4.0)      # justo en el mínimo

    def test_autocompensante_deja_de_regular_bajo_su_minimo(self):
        """Con x = 0 la fórmula general daría el nominal a presión casi nula."""
        e = Emisor("AC 4", "gotero", 4.0, 0.0, 4.0, 15.0, 7.0, 40.0)
        self.assertAlmostEqual(e.caudal_lh(0.0), 0.0)
        q2 = e.caudal_lh(2.0)
        self.assertGreater(q2, 0.0)
        self.assertLess(q2, 4.0)
        # por debajo de la banda se comporta como turbulento: q ~ sqrt(P)
        self.assertAlmostEqual(e.caudal_lh(1.75) / e.caudal_lh(7.0), 0.5, places=6)
        # y crece monótonamente hasta el mínimo
        anterior = 0.0
        for pr in (0.5, 1.0, 2.0, 4.0, 6.0, 7.0):
            q = e.caudal_lh(pr)
            self.assertGreaterEqual(q, anterior)
            anterior = q

    def test_emisor_no_compensante(self):
        e = Emisor("NC 4", "gotero", 4.0 / math.sqrt(10), 0.5, 4.0, 10.0, 5.0, 25.0)
        self.assertAlmostEqual(e.caudal_lh(10.0), 4.0, places=6)
        self.assertAlmostEqual(e.caudal_lh(40.0), 8.0, places=6)   # x4 presión -> x2 caudal
        self.assertAlmostEqual(e.presion_para(4.0), 10.0, places=5)

    def test_serializacion(self):
        c = catalogo_por_defecto()
        from core.catalogo import CatalogoTuberias

        c2 = CatalogoTuberias.from_json(c.to_json())
        self.assertEqual(len(c.tuberias), len(c2.tuberias))
        self.assertEqual(c.ordenado()[0].di_mm, c2.ordenado()[0].di_mm)


class TestDimensionado(unittest.TestCase):
    def setUp(self):
        self.cat = catalogo_por_defecto()
        self.emisores = catalogo_emisores_por_defecto()
        self.gotero = self.emisores.buscar("Gotero NC 4 L/h")
        self.par = ParametrosProyecto()

    def test_velocidad(self):
        t = por_velocidad(0.030, self.cat, 1.8, "PVC")
        self.assertIsNotNone(t)
        self.assertLessEqual(t.velocidad(0.030), 1.8)

    def test_lateral_corto_cumple(self):
        r = verificar_lateral(self.gotero, 20, 1.0, self.cat.por_material("PE riego")[2])
        self.assertTrue(r.cumple)
        self.assertGreater(r.hf, 0)

    def test_lateral_muy_largo_no_cumple(self):
        r = verificar_lateral(self.gotero, 500, 1.0, self.cat.por_material("PE riego")[1])
        self.assertFalse(r.cumple)

    def test_dimensionar_lateral_elige_el_menor_que_cumple(self):
        r = dimensionar_lateral(self.gotero, 80, 1.0, self.cat, 0.0, self.par, "PE")
        self.assertTrue(r.cumple)
        menores = [t for t in self.cat.por_material("PE riego") if t.di_mm < r.tuberia.di_mm]
        for t in menores:
            self.assertFalse(
                verificar_lateral(self.gotero, 80, 1.0, t, 0.0, self.par).cumple
            )

    def test_longitud_maxima_es_frontera(self):
        tub = self.cat.por_material("PE riego")[2]
        n, largo = longitud_maxima_lateral(self.gotero, 1.0, tub, 0.0, self.par)
        self.assertGreater(n, 0)
        self.assertTrue(verificar_lateral(self.gotero, n, 1.0, tub, 0.0, self.par).cumple)
        self.assertFalse(
            verificar_lateral(self.gotero, n + 1, 1.0, tub, 0.0, self.par).cumple
        )
        self.assertAlmostEqual(largo, n * 1.0)

    def test_pendiente_favorable_permite_mas_emisores(self):
        tub = self.cat.por_material("PE riego")[2]
        n_plano, _ = longitud_maxima_lateral(self.gotero, 1.0, tub, 0.0, self.par)
        n_bajada, _ = longitud_maxima_lateral(self.gotero, 1.0, tub, -1.0, self.par)
        n_subida, _ = longitud_maxima_lateral(self.gotero, 1.0, tub, +1.0, self.par)
        self.assertGreater(n_bajada, n_plano)
        self.assertLess(n_subida, n_plano)

    def test_crf(self):
        self.assertAlmostEqual(factor_recuperacion_capital(0.10, 20), 0.11746, places=4)
        self.assertAlmostEqual(factor_recuperacion_capital(0.0, 20), 0.05, places=6)

    def test_diametro_economico_necesita_costos(self):
        t, ops = por_diametro_economico(0.030, 500.0, self.cat, self.par, "PVC")
        self.assertIsNone(t)
        self.assertEqual(ops, [])

    def test_diametro_economico_con_costos(self):
        # costo creciente con el diámetro: el óptimo debe quedar en el medio
        cat = catalogo_por_defecto()
        for t in cat.tuberias:
            object.__setattr__(t, "costo", (t.di_mm / 100.0) ** 2 * 12.0)
        par = ParametrosProyecto(tarifa_energia=0.30, horas_riego_dia=10, dias_riego_anio=300)
        elegida, opciones = por_diametro_economico(0.040, 1000.0, cat, par, "PVC")
        self.assertIsNotNone(elegida)
        self.assertEqual(elegida, opciones[0].tuberia)
        for o in opciones[1:]:
            self.assertGreaterEqual(o.costo_anual_total, opciones[0].costo_anual_total)

    # -- telescópico ------------------------------------------------------

    def _segmentos(self, n=8, q_por_salida=0.002, largo=12.0):
        return [
            SegmentoPortalateral(f"s{i+1}", largo, q_por_salida * (n - i))
            for i in range(n)
        ]

    def test_telescopico_respeta_presupuesto(self):
        segs = self._segmentos()
        r = dimensionar_portalateral(segs, self.cat, 3.0, self.par, "PVC", True, 3)
        self.assertTrue(r.ok, r.mensajes)
        self.assertLessEqual(r.dh_total, 3.0 + 1e-9)

    def test_telescopico_no_crece_hacia_aguas_abajo(self):
        segs = self._segmentos()
        r = dimensionar_portalateral(segs, self.cat, 3.0, self.par, "PVC", True, 4)
        self.assertTrue(r.ok)
        dis = [t.di_mm for _s, t in r.asignacion]
        self.assertEqual(dis, sorted(dis, reverse=True))

    def test_telescopico_limita_numero_de_diametros(self):
        segs = self._segmentos(n=12)
        r = dimensionar_portalateral(segs, self.cat, 4.0, self.par, "PVC", True, 2)
        self.assertTrue(r.ok, r.mensajes)
        self.assertLessEqual(len({t.di_mm for _s, t in r.asignacion}), 2)

    def test_telescopico_mas_barato_que_diametro_unico(self):
        cat = catalogo_por_defecto()
        for t in cat.tuberias:
            object.__setattr__(t, "costo", (t.di_mm / 100.0) ** 2 * 12.0)
        segs = self._segmentos(n=10)
        uni = dimensionar_portalateral(segs, cat, 4.0, self.par, "PVC", False)
        tel = dimensionar_portalateral(segs, cat, 4.0, self.par, "PVC", True, 4)
        self.assertTrue(uni.ok and tel.ok)
        self.assertLessEqual(tel.costo, uni.costo + 1e-6)
        self.assertLessEqual(tel.dh_total, 4.0 + 1e-9)

    def test_telescopico_optimo_coincide_con_fuerza_bruta(self):
        """Contrasta la programación dinámica contra la enumeración exhaustiva."""
        import itertools

        cat = catalogo_por_defecto()
        # catálogo reducido para que la fuerza bruta sea viable
        from core.catalogo import CatalogoTuberias

        chicas = [t for t in cat.por_material("PVC") if 30 <= t.di_mm <= 90][:5]
        mini = CatalogoTuberias("mini", chicas)
        for t in mini.tuberias:
            object.__setattr__(t, "costo", (t.di_mm / 50.0) ** 2 * 10.0)

        segs = self._segmentos(n=5, q_por_salida=0.0004, largo=15.0)
        par = ParametrosProyecto(v_max=3.0)
        # presupuesto holgado respecto al minimo alcanzable (todo al diametro mayor)
        mayor = mini.ordenado()[-1]
        hf_min = sum(
            hyd.hf(s.caudal_m3s, s.longitud, mayor.di_m, "HW", mayor.c_hw) for s in segs
        )
        presupuesto = hf_min * 3.0

        r = dimensionar_portalateral(segs, mini, presupuesto, par, "PVC", True, 5)

        ordenadas = mini.ordenado()
        mejor = None
        for combo in itertools.product(range(len(ordenadas)), repeat=len(segs)):
            if any(combo[i] < combo[i + 1] for i in range(len(combo) - 1)):
                continue  # debe ser no creciente
            tubs = [ordenadas[i] for i in combo]
            if any(t.velocidad(s.caudal_m3s) > par.v_max for s, t in zip(segs, tubs)):
                continue
            hf = sum(
                hyd.hf(s.caudal_m3s, s.longitud, t.di_m, "HW", t.c_hw)
                for s, t in zip(segs, tubs)
            )
            if hf > presupuesto:
                continue
            costo = sum(t.costo * s.longitud for s, t in zip(segs, tubs))
            if mejor is None or costo < mejor:
                mejor = costo

        self.assertIsNotNone(mejor, "la fuerza bruta no encontró solución factible")
        self.assertTrue(r.ok, r.mensajes)
        self.assertAlmostEqual(r.costo, mejor, places=4)

    def test_diametro_necesario_coincide_con_la_velocidad(self):
        q, v_max = 0.050, 1.8
        d_mm = diametro_necesario_mm(q, v_max)
        area = math.pi * (d_mm / 1000.0) ** 2 / 4.0
        self.assertAlmostEqual(q / area, v_max, places=9)

    def test_diagnostico_identifica_falta_de_diametro(self):
        """Caudal por encima de lo que el catálogo puede llevar a v_max."""
        mayor = max(self.cat.por_material("PVC"), key=lambda t: t.di_mm)
        q = mayor.area_m2 * self.par.v_max * 1.5      # 50% por encima del límite
        segs = [SegmentoPortalateral("s1", 100.0, q)]
        r = dimensionar_portalateral(segs, self.cat, 50.0, self.par, "PVC", True, 3)
        self.assertFalse(r.ok)
        texto = " ".join(r.mensajes)
        self.assertIn("Falta diámetro", texto)
        self.assertIn(f"{mayor.di_mm:.1f} mm", texto)
        self.assertIn("por el centro", texto)
        # no debe culpar a la carga, que aquí sobra
        self.assertNotIn("Aumente la carga disponible", texto)

    def test_diagnostico_identifica_el_desnivel(self):
        segs = [
            SegmentoPortalateral(f"s{i+1}", 10.0, 0.001 * (5 - i), dz=1.0)
            for i in range(5)
        ]
        r = dimensionar_portalateral(segs, self.cat, 3.0, self.par, "PVC", True, 3)
        self.assertFalse(r.ok)
        texto = " ".join(r.mensajes)
        self.assertIn("sube 5.00 m", texto)
        self.assertIn("curva de nivel", texto)

    def test_diagnostico_cuando_solo_falta_carga(self):
        """Velocidad holgada, pero el presupuesto de carga no alcanza."""
        segs = [
            SegmentoPortalateral(f"s{i+1}", 50.0, 0.004 * (10 - i)) for i in range(10)
        ]
        r = dimensionar_portalateral(segs, self.cat, 0.02, self.par, "PVC", True, 3)
        self.assertFalse(r.ok)
        texto = " ".join(r.mensajes)
        self.assertIn("Ni con el mayor diámetro", texto)
        self.assertIn("admisibles", texto)

    def test_telescopico_presupuesto_imposible(self):
        segs = self._segmentos(n=30, q_por_salida=0.004, largo=20.0)
        r = dimensionar_portalateral(segs, self.cat, 0.05, self.par, "PVC", True, 3)
        self.assertFalse(r.ok)
        self.assertTrue(r.mensajes)


# ---------------------------------------------------------------------------
# Red y solver
# ---------------------------------------------------------------------------


#: Un emisor de mucho caudal, para redes de prueba con pérdidas de decenas de
#: metros. Con goteros la pérdida total sale en centésimas de metro y cualquier
#: diferencia entre motores se esconde dentro de la tolerancia.
MICRO_GORDO = catalogo_emisores_por_defecto().buscar("Microaspersor 50 L/h")


def red_lineal(n_emisores=10, sep=5.0, di_mm=17.0, cota=100.0, carga=130.0, emisor=None):
    """Fuente -> lateral recto con n emisores equidistantes."""
    cat = catalogo_por_defecto()
    tub = min(cat.por_material("PE riego"), key=lambda t: abs(t.di_mm - di_mm))
    emisor = emisor or catalogo_emisores_por_defecto().buscar("Gotero NC 4 L/h")

    red = Red(parametros=ParametrosProyecto())
    red.add_nodo(Nodo("F1", TipoNodo.FUENTE, 0.0, 0.0, cota, carga_fija=carga))
    anterior = "F1"
    for i in range(1, n_emisores + 1):
        nid = f"E{i}"
        red.add_nodo(Nodo(nid, TipoNodo.EMISOR, i * sep, 0.0, cota, emisor=emisor))
        red.add_tramo(
            Tramo(f"T{i}", TipoTramo.LATERAL, anterior, nid, sep, tuberia=tub)
        )
        anterior = nid
    return red


class TestRed(unittest.TestCase):
    def test_validacion_detecta_falta_de_fuente(self):
        red = Red()
        red.add_nodo(Nodo("N1", TipoNodo.UNION, 0, 0, 0))
        errores = red.validar()
        self.assertTrue(any("fuente" in e.lower() for e in errores))

    def test_detecta_nodos_huerfanos(self):
        red = red_lineal(3)
        red.add_nodo(Nodo("X1", TipoNodo.UNION, 999, 999, 100))
        self.assertIn("X1", red.nodos_huerfanos())
        errores = red.validar()
        self.assertTrue(
            any("no están conectados a la fuente" in e for e in errores), errores
        )
        self.assertTrue(any("X1" in e for e in errores), errores)

    def test_fuente_suelta_da_un_mensaje_accionable(self):
        """El caso real: se coloca la fuente pero nada la une a la red."""
        red = red_lineal(8)
        # quitar el tramo que une la fuente con el primer emisor
        del red.tramos["T1"]
        errores = red.validar()
        texto = " ".join(errores)
        self.assertIn("F1", texto)
        self.assertIn("no está conectada a ningún tramo", texto)
        # debe decir qué hacer, no solo qué pasa
        self.assertIn("Tubería de conducción", texto)
        # y no debe volcar los 8 nodos uno por uno
        self.assertLessEqual(len(errores), 2, errores)

    def test_validar_resume_en_lugar_de_volcar(self):
        """Con muchos elementos rotos, los mensajes siguen siendo cortos."""
        red = red_lineal(300)
        for t in red.tramos.values():
            t.tuberia = None
        errores = red.validar()
        sin_diam = [e for e in errores if "sin diámetro" in e]
        self.assertEqual(len(sin_diam), 1)
        self.assertIn("300 tramo(s)", sin_diam[0])
        self.assertIn("+295 más", sin_diam[0])
        self.assertLess(len(sin_diam[0]), 300)

    def test_detecta_tramos_sin_extremos(self):
        red = red_lineal(3)
        red.tramos["T2"].nodo_ini = ""
        errores = red.validar()
        texto = " ".join(errores)
        self.assertIn("sin nodo inicial o final", texto)
        self.assertIn("Sanear topología", texto)

    def test_red_sana_no_reporta_nada(self):
        red = red_lineal(10)
        self.assertEqual(red.validar(), [])

    def test_es_ramificada(self):
        red = red_lineal(5)
        self.assertTrue(red.es_ramificada())
        cat = catalogo_por_defecto()
        red.add_tramo(
            Tramo("CICLO", TipoTramo.LATERAL, "E1", "E5", 20.0, tuberia=cat.ordenado()[3])
        )
        self.assertFalse(red.es_ramificada())

    def test_caudal_total(self):
        red = red_lineal(10)
        q = red.caudal_total_m3s()
        self.assertAlmostEqual(q * 3_600_000, 40.0, places=3)   # 10 x 4 L/h

    def test_resumen_longitudes(self):
        red = red_lineal(10, sep=5.0)
        total = sum(red.resumen_longitudes().values())
        self.assertAlmostEqual(total, 50.0)


class TestSolver(unittest.TestCase):
    def test_demanda_fija_pierde_carga_monotonamente(self):
        red = red_lineal(10)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        red.parametros.incluir_perdidas_locales = False
        res = solver_mod.resolver(red)
        self.assertTrue(res.convergio)
        presiones = [red.nodos[f"E{i}"].presion for i in range(1, 11)]
        for a, b in zip(presiones, presiones[1:]):
            self.assertLess(b, a)

    def test_caudal_acumulado_correcto(self):
        red = red_lineal(10)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        solver_mod.resolver(red)
        q1 = red.tramos["T1"].caudal_m3s
        q10 = red.tramos["T10"].caudal_m3s
        self.assertAlmostEqual(q1, red.caudal_total_m3s(), places=12)
        self.assertAlmostEqual(q10 * 3_600_000, 4.0, places=6)

    def test_emisor_dependiente_de_presion_converge(self):
        red = red_lineal(20)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        res = solver_mod.resolver(red)
        self.assertTrue(res.convergio, res.mensajes)
        # el emisor más lejano tiene menos presión y menos caudal
        self.assertLess(red.nodos["E20"].presion, red.nodos["E1"].presion)
        self.assertLess(
            red.nodos["E20"].caudal_emitido_lh, red.nodos["E1"].caudal_emitido_lh
        )
        self.assertLess(res.qvar, 100.0)
        self.assertGreater(res.cu, 0.0)

    def test_emisor_dependiente_respeta_la_curva(self):
        red = red_lineal(5)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver_mod.resolver(red)
        for i in range(1, 6):
            n = red.nodos[f"E{i}"]
            esperado = n.emisor.caudal_lh(n.presion)
            self.assertAlmostEqual(n.caudal_emitido_lh, esperado, delta=0.02)

    def test_balance_de_masa(self):
        red = red_lineal(15)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        solver_mod.resolver(red)
        entrada = red.tramos["T1"].caudal_m3s
        salida = sum(red.nodos[f"E{i}"].caudal_emitido_m3s for i in range(1, 16))
        self.assertAlmostEqual(entrada, salida, places=10)

    def test_balance_de_energia(self):
        """Carga en la fuente - suma de hf del camino = carga en el nodo final."""
        red = red_lineal(8)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        red.parametros.incluir_perdidas_locales = False
        solver_mod.resolver(red)
        hf_camino = sum(red.tramos[f"T{i}"].hf for i in range(1, 9))
        self.assertAlmostEqual(
            red.nodos["F1"].carga_fija - hf_camino, red.nodos["E8"].carga, places=9
        )

    def test_red_mallada_es_rechazada(self):
        red = red_lineal(5)
        cat = catalogo_por_defecto()
        red.add_tramo(
            Tramo("CICLO", TipoTramo.LATERAL, "E1", "E5", 20.0, tuberia=cat.ordenado()[3])
        )
        with self.assertRaises(solver_mod.RedNoRamificada):
            solver_mod.resolver(red)

    def test_avisa_presion_negativa(self):
        red = red_lineal(10, carga=100.5)   # carga apenas por encima de la cota
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        res = solver_mod.resolver(red)
        self.assertTrue(any("negativa" in m or "mínimo" in m for m in res.mensajes))

    def test_solver_contra_christiansen(self):
        """El hf tramo a tramo debe coincidir con la fórmula de Christiansen."""
        n, sep = 30, 1.0
        red = red_lineal(n, sep=sep)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        red.parametros.incluir_perdidas_locales = False
        red.parametros.metodo_perdida = "HW"       # Christiansen con m = 1.852
        solver_mod.resolver(red)
        hf_solver = sum(red.tramos[f"T{i}"].hf for i in range(1, n + 1))

        tub = red.tramos["T1"].tuberia
        q_total = red.caudal_total_m3s()
        hf_christiansen = hyd.hf_multiple_salidas(
            q_total, n * sep, tub.di_m, n, "HW", tub.c_hw, primera_a_mitad=False
        )
        self.assertLess(abs(hf_solver - hf_christiansen) / hf_christiansen, 0.03)


class TestINP(unittest.TestCase):
    def test_escribe_secciones(self):
        red = red_lineal(5)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "r.inp")
            inp_mod.escribir_inp(red, ruta)
            texto = open(ruta, encoding="utf-8").read()
        for sec in ("[JUNCTIONS]", "[RESERVOIRS]", "[PIPES]", "[OPTIONS]", "[COORDINATES]", "[END]"):
            self.assertIn(sec, texto)
        self.assertIn("E1", texto)
        self.assertIn("T1", texto)
        self.assertIn("Units              LPS", texto)

    def test_emisores_en_modo_presion(self):
        red = red_lineal(3)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "r.inp")
            inp_mod.escribir_inp(red, ruta)
            texto = open(ruta, encoding="utf-8").read()
        bloque = texto.split("[EMITTERS]")[1].split("[OPTIONS]")[0]
        self.assertIn("E1", bloque)
        # coeficiente convertido de L/h a L/s
        k_lh = red.nodos["E1"].emisor.k
        self.assertIn(f"{k_lh / 3600.0:.6f}", bloque)

    def test_autocompensante_avisa(self):
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 4 L/h")
        red = red_lineal(3, emisor=emisor)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        with tempfile.TemporaryDirectory() as d:
            avisos = inp_mod.escribir_inp(red, os.path.join(d, "r.inp"))
        self.assertTrue(any("autocompensante" in a for a in avisos))

    def test_opciones_pda_en_el_inp(self):
        red = red_lineal(3)
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        red.parametros.modelo_demanda = "PDA"
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "r.inp")
            inp_mod.escribir_inp(red, ruta)
            with open(ruta, encoding="utf-8") as fh:
                texto = fh.read()
        self.assertIn("Demand Model       PDA", texto)
        self.assertIn("Required Pressure", texto)
        self.assertIn("Pressure Exponent", texto)

    def test_sin_pda_el_inp_no_lleva_esas_opciones(self):
        red = red_lineal(3)
        red.parametros.modelo_demanda = "DDA"
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "r.inp")
            inp_mod.escribir_inp(red, ruta)
            with open(ruta, encoding="utf-8") as fh:
                texto = fh.read()
        self.assertNotIn("Demand Model", texto)

    def test_modelo_de_demanda_automatico(self):
        red = red_lineal(3)
        red.parametros.modelo_demanda = "auto"
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        self.assertEqual(red.modelo_demanda_efectivo(), "DDA")
        red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        self.assertEqual(red.modelo_demanda_efectivo(), "PDA")
        red.parametros.modelo_demanda = "DDA"
        self.assertEqual(red.modelo_demanda_efectivo(), "DDA")

    def test_presion_requerida_toma_el_minimo_mayor(self):
        red = red_lineal(3)
        self.assertAlmostEqual(
            red.presion_requerida_pda(), red.nodos["E1"].emisor.p_min_mca
        )
        red.parametros.presion_servicio_req = 12.0
        self.assertAlmostEqual(red.presion_requerida_pda(), 12.0)

    def test_demanda_en_modo_fijo(self):
        red = red_lineal(3)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "r.inp")
            inp_mod.escribir_inp(red, ruta)
            texto = open(ruta, encoding="utf-8").read()
        bloque = texto.split("[JUNCTIONS]")[1].split("[RESERVOIRS]")[0]
        # 4 L/h = 0.00111 L/s
        self.assertIn("0.00111", bloque)


class TestADT(unittest.TestCase):
    def test_componentes_suman_la_adt(self):
        red = red_lineal(10, cota=100.0, carga=140.0)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        solver_mod.resolver(red)
        r = calcular_adt(red, nivel_dinamico=8.0, hf_succion=0.5)
        self.assertAlmostEqual(sum(c.valor for c in r.componentes), r.adt, places=9)
        self.assertGreater(r.adt, 0)

    def test_incluye_desnivel_y_presion_del_emisor(self):
        red = red_lineal(5, cota=110.0, carga=150.0)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        # la fuente está a 100 y los emisores a 110
        red.nodos["F1"].cota = 100.0
        solver_mod.resolver(red)
        r = calcular_adt(red)
        conceptos = {c.concepto: c.valor for c in r.componentes}
        self.assertAlmostEqual(conceptos["Desnivel geométrico"], 10.0, places=6)
        self.assertAlmostEqual(
            conceptos["Presión de operación"], red.nodos["E1"].emisor.p_nom_mca, places=6
        )

    def test_potencia_coherente(self):
        red = red_lineal(10)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        solver_mod.resolver(red)
        r = calcular_adt(red)
        esperada = hyd.potencia_kw(r.caudal_m3s, r.adt, red.parametros.eficiencia_bomba)
        self.assertAlmostEqual(r.potencia_eje_kw, esperada, places=9)
        self.assertGreater(r.potencia_motor_kw, r.potencia_eje_kw)

    def test_nodo_critico_es_el_mas_desfavorable(self):
        red = red_lineal(12)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        solver_mod.resolver(red)
        r = calcular_adt(red)
        self.assertEqual(r.nodo_critico, "E12")
        self.assertIn("F1", r.ruta_critica)


class TestGravedad(unittest.TestCase):
    """La fuente arriba: ¿llega sin bomba, o cuánto falta y por qué?"""

    def _adt(self, cota_fuente, emisores=10):
        red = red_lineal(emisores, cota=100.0, carga=150.0)
        red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
        red.nodos["F1"].cota = cota_fuente
        solver_mod.resolver(red)
        return calcular_adt(red)

    def test_sobra(self):
        r = self._adt(160.0)
        self.assertLess(r.adt, 0)
        texto = " ".join(r.mensajes)
        self.assertIn("Alcanza sin bomba y sobran", texto)
        self.assertNotIn("nula o negativa", texto)

    def test_falta_menos_que_las_perdidas(self):
        from core.adt import diagnostico_gravedad

        r = self._adt(110.0, emisores=40)
        conceptos = {c.concepto: c.valor for c in r.componentes}
        falta, hf = r.adt, conceptos["Pérdida en la red"]
        if not 0 < falta <= hf:
            # se ajusta la fuente para caer justo en el caso
            r = self._adt(100.0 + conceptos["Presión de operación"]
                          + conceptos.get("Cabezal de riego", 0)
                          + conceptos.get("Margen de seguridad", 0) + 0.01, emisores=40)
        texto = " ".join(diagnostico_gravedad(r))
        self.assertIn("tuberías más grandes", texto)

    def test_falta_mas_que_las_perdidas(self):
        r = self._adt(101.0)
        texto = " ".join(r.mensajes)
        self.assertIn("Hace falta bomba", texto)
        self.assertIn("POR GRAVEDAD", texto)

    def test_falta_menos_que_cabezal_y_margen(self):
        # el caso del proyecto de prueba: 17.3 m arriba, red 1.9, cabezal 13, margen 5
        from core.adt import ComponenteADT, ResultadoADT, diagnostico_gravedad

        comp = [ComponenteADT("Desnivel geométrico", -17.3),
                ComponenteADT("Pérdida en la red", 1.9),
                ComponenteADT("Cabezal de riego", 13.0),
                ComponenteADT("Presión de operación", 15.0),
                ComponenteADT("Margen de seguridad", 5.0)]
        r = ResultadoADT(adt=17.6, caudal_m3s=0.0004, componentes=comp, nodo_critico="E260")
        texto = " ".join(diagnostico_gravedad(r))
        self.assertIn("13.0 son del cabezal", texto)
        self.assertIn("bomba pequeña, de 17.6 m", texto)
        self.assertNotIn("Hace falta bomba", texto)

    def test_con_la_fuente_abajo_no_se_dice_nada(self):
        r = self._adt(90.0)
        self.assertFalse(any("GRAVEDAD" in m for m in r.mensajes))


class TestMetadatos(unittest.TestCase):
    """metadata.txt es lo que QGIS lee para decidir si el plugin es compatible.

    Si no se declara `qgisMaximumVersion`, QGIS lo deduce como <mayor>.99 a
    partir del mínimo: con qgisMinimumVersion=3.28 asume 3.99 y marca el plugin
    como incompatible en QGIS 4.
    """

    @classmethod
    def setUpClass(cls):
        import configparser

        ruta = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "metadata.txt"
        )
        cls.ruta = ruta
        parser = configparser.ConfigParser()
        parser.read(ruta, encoding="utf-8")
        cls.meta = parser["general"]

    def test_declara_version_maxima_que_cubre_qgis_4(self):
        maxima = self.meta.get("qgisMaximumVersion", "")
        self.assertTrue(maxima, "falta qgisMaximumVersion: QGIS asumiría 3.99")
        mayor = int(maxima.split(".")[0])
        self.assertGreaterEqual(
            mayor, 4, f"qgisMaximumVersion={maxima} deja fuera a QGIS 4"
        )

    def test_el_rango_de_versiones_es_coherente(self):
        minima = self.meta["qgisMinimumVersion"]
        maxima = self.meta["qgisMaximumVersion"]

        def tupla(v):
            return tuple(int(x) for x in v.split("."))

        self.assertLess(tupla(minima), tupla(maxima))

    def test_sale_en_la_lista_de_qgis_4(self):
        """El repositorio pone en la lista de QGIS 4 lo que llega a 4.99; la
        marca supportsQt6 ya no la reconoce y pide quitarla (0.134.0)."""
        maxima = tuple(int(x) for x in self.meta["qgisMaximumVersion"].split("."))
        self.assertGreaterEqual(maxima, (4, 99))
        self.assertNotIn("supportsQt6", self.meta)

    def test_lo_que_pide_el_repositorio_oficial(self):
        for campo in ("repository", "tracker", "homepage"):
            self.assertTrue(self.meta.get(campo, "").startswith("https://"), campo)
        self.assertTrue(self.meta["tracker"].endswith("/issues"))
        carpeta = os.path.dirname(self.ruta)
        self.assertTrue(os.path.isfile(os.path.join(carpeta, "LICENSE")))
        # sin HTML en la ficha
        for campo in ("description", "about"):
            self.assertNotRegex(self.meta[campo], r"<[a-zA-Z/]", campo)
        self.assertIn("epyt", self.meta["about"])

    def test_campos_obligatorios(self):
        for campo in ("name", "description", "version", "author", "email", "about"):
            self.assertTrue(self.meta.get(campo), f"falta el campo '{campo}'")

    def test_sin_enlaces_de_ejemplo(self):
        with open(self.ruta, encoding="utf-8") as fh:
            texto = fh.read()
        self.assertNotIn("example.org", texto)
        self.assertNotIn("example.com", texto)

    def test_el_icono_existe(self):
        icono = self.meta.get("icon", "")
        self.assertTrue(icono)
        ruta = os.path.join(os.path.dirname(self.ruta), icono)
        self.assertTrue(os.path.isfile(ruta), f"no existe el icono {icono}")

    def test_todos_los_campos_se_leen_como_los_lee_qgis(self):
        """QGIS lee metadata.txt con ConfigParser, que interpola: un «%» suelto
        en el historial de cambios hace fallar la lectura de ese campo."""
        for clave in self.meta:
            with self.subTest(campo=clave):
                self.meta[clave]

    def test_la_version_tiene_formato_valido(self):
        self.assertRegex(self.meta["version"], r"^\d+\.\d+\.\d+$")

    def test_nada_que_el_escaneo_del_repositorio_bloquee(self):
        """El repositorio de QGIS bloqueó la 0.135.0 por hallazgos de Bandit:
        XML con ElementTree, urlopen, subprocess y try/except vacíos (0.135.1)."""
        import ast
        raiz = os.path.dirname(self.ruta)
        prohibidos = ("subprocess", "xml.etree", "xml.sax", "xml.dom", "urllib.request", "pickle")
        for carpeta, dirs, archivos in os.walk(raiz):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__") and not d.startswith(".")]
            for nombre in archivos:
                if not nombre.endswith(".py"):
                    continue
                ruta = os.path.join(carpeta, nombre)
                arbol = ast.parse(open(ruta, encoding="utf-8").read())
                for n in ast.walk(arbol):
                    if isinstance(n, ast.Import):
                        modulos = [a.name for a in n.names]
                    elif isinstance(n, ast.ImportFrom):
                        modulos = [n.module or ""]
                    else:
                        modulos = []
                    for m in modulos:
                        self.assertFalse(any(m == p or m.startswith(p + ".") for p in prohibidos),
                                         f"{ruta}: import {m}")
                    # Bandit B110/B112: solo los except amplios (sin tipo o Exception)
                    amplio = isinstance(n, ast.ExceptHandler) and (
                        n.type is None or getattr(n.type, "id", "") in ("Exception", "BaseException"))
                    if amplio and len(n.body) == 1 \
                            and isinstance(n.body[0], (ast.Pass, ast.Continue)):
                        self.fail(f"{ruta}:{n.lineno}: except con solo pass/continue")


class TestDeteccionDeMotor(unittest.TestCase):
    """La detección del motor debe ser barata.

    Importar wntr arrastra pandas, scipy y matplotlib: segundos o decenas de
    segundos. Si eso ocurre al abrir el panel, se ejecuta en el hilo de la
    interfaz y QGIS aparece congelado ("QGIS Desktop no responde").
    """

    RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _en_proceso_limpio(self, codigo: str) -> str:
        import subprocess

        completo = f"import sys; sys.path.insert(0, {self.RAIZ!r})\n" + codigo
        salida = subprocess.run(
            [sys.executable, "-c", completo],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(salida.returncode, 0, salida.stderr)
        return salida.stdout.strip()

    def test_detectar_motor_no_importa_el_motor(self):
        salida = self._en_proceso_limpio(
            "from core.epanet import detectar_motor\n"
            "info = detectar_motor()\n"
            "pesados = [m for m in ('wntr', 'epyt', 'pandas', 'scipy', 'matplotlib')\n"
            "           if m in sys.modules]\n"
            "print(info.clase, '|', ','.join(pesados) or 'ninguno')"
        )
        clase, pesados = [x.strip() for x in salida.split("|")]
        self.assertEqual(
            pesados,
            "ninguno",
            f"detectar_motor() importó módulos pesados: {pesados}. "
            "Eso congela QGIS al abrir el panel.",
        )
        self.assertIn(clase, ("wntr", "epyt", "owa", "cli", "interno"))

    def test_detectar_motor_es_rapido(self):
        salida = self._en_proceso_limpio(
            "import time\n"
            "from core.epanet import detectar_motor\n"
            "t = time.perf_counter(); detectar_motor()\n"
            "print(f'{(time.perf_counter() - t) * 1000:.1f}')"
        )
        ms = float(salida)
        self.assertLess(ms, 500.0, f"detectar_motor() tardó {ms:.0f} ms")

    def test_segunda_llamada_usa_cache(self):
        from core.epanet import detectar_motor, limpiar_cache_motor

        limpiar_cache_motor()
        primero = detectar_motor()
        segundo = detectar_motor()
        self.assertIs(primero, segundo)


class TestDimensionarRed(unittest.TestCase):
    def test_asigna_diametros_crecientes_hacia_la_fuente(self):
        red = red_lineal(20)
        for t in red.tramos.values():
            t.tuberia = None
        cat = catalogo_por_defecto()
        avisos = dimensionar_red_por_velocidad(red, cat, {"lateral": "PE"})
        self.assertEqual(avisos, [], avisos)
        dis = [red.tramos[f"T{i}"].tuberia.di_mm for i in range(1, 21)]
        self.assertEqual(dis, sorted(dis, reverse=True))
        for t in red.tramos.values():
            self.assertLessEqual(t.tuberia.velocidad(t.caudal_m3s), red.parametros.v_max)


# ---------------------------------------------------------------------------
# Contraste contra el motor EPANET real (se omite si no hay motor instalado)
# ---------------------------------------------------------------------------


class TestContraEpanet(unittest.TestCase):
    """Compara el solver interno con EPANET usando el .INP que escribe el plugin.

    Verifica dos cosas a la vez: que el .INP esté bien formado (EPANET lo lee y
    lo resuelve) y que el solver interno dé el mismo resultado.
    """

    @classmethod
    def setUpClass(cls):
        from core import epanet as ep

        cls.ep = ep
        info = ep.detectar_motor()
        if not info.disponible:
            raise unittest.SkipTest(f"Sin motor EPANET: {info.detalle}")
        cls.motor = info.clase

    def _comparar(
        self, n, sep, di, carga, modo, metodo="HW", tol_p=0.05, tol_q_pct=1.0,
        emisor=None, locales=False,
    ):
        def construir():
            r = red_lineal(n, sep=sep, di_mm=di, carga=carga, emisor=emisor)
            r.parametros.modo_emisor = modo
            r.parametros.metodo_perdida = metodo
            r.parametros.incluir_perdidas_locales = locales
            # DDA explícito: estas comparaciones contrastan el solver contra el
            # análisis por demanda clásico
            r.parametros.modelo_demanda = "DDA"
            return r

        interna = construir()
        solver_mod.resolver(interna)

        externa = construir()
        resultado = self.ep.simular(externa, carpeta=tempfile.mkdtemp())
        self.assertTrue(resultado.ok, resultado.mensajes)

        # el nodo fuente no se compara: EPANET informa presión 0 en el embalse
        for nid, nodo in interna.nodos.items():
            if nodo.tipo == TipoNodo.FUENTE:
                continue
            self.assertAlmostEqual(
                nodo.presion, externa.nodos[nid].presion, delta=tol_p, msg=f"presión en {nid}"
            )

        q_ref = interna.tramos["T1"].caudal_m3s
        self.assertGreater(
            q_ref, 0.0, "el solver interno no dio caudal: la red de prueba está mal"
        )
        self.assertGreater(
            externa.tramos["T1"].caudal_m3s or 0.0,
            0.0,
            "EPANET resolvió la red sin consumo: revise cómo se escriben los emisores "
            "en el .INP",
        )
        for tid, tramo in interna.tramos.items():
            self.assertAlmostEqual(
                tramo.caudal_m3s,
                externa.tramos[tid].caudal_m3s,
                delta=q_ref * tol_q_pct / 100.0,
                msg=f"caudal en {tid}",
            )

    def test_demanda_fija_hw(self):
        self._comparar(15, 2.0, 13.8, 125.0, ModoEmisor.DEMANDA_FIJA, "HW")

    def test_demanda_fija_dw(self):
        self._comparar(15, 2.0, 13.8, 125.0, ModoEmisor.DEMANDA_FIJA, "DW")

    def test_emisor_presion_hw(self):
        self._comparar(60, 1.0, 13.8, 118.0, ModoEmisor.EMISOR_PRESION, "HW")

    def test_emisor_presion_dw(self):
        self._comparar(60, 1.0, 13.8, 118.0, ModoEmisor.EMISOR_PRESION, "DW")

    def test_las_perdidas_locales_a_tanto_alzado_llegan_al_inp(self):
        """El .INP no llevaba el porcentaje de accesorios, y nadie lo veía.

        Todas las comparaciones contra EPANET apagaban `incluir_perdidas_locales`,
        así que la única parte del cálculo que los dos motores no compartían era
        justo la que no se probaba: el solver interno recargaba la pérdida un 10%
        y el .INP salía sin nada. La misma red daba dos resultados según el motor.

        La red es de microaspersores para que la pérdida sea de decenas de
        metros: con la de goteo de las demás comparaciones el total son 0.02 m,
        y el 10% de eso cabe de sobra dentro de cualquier tolerancia razonable.
        Fue lo primero que escribí y pasaba sin arreglar nada. Con esta red la
        pérdida total son 11 m, el 10% es más de un metro y la tolerancia son 5
        centímetros: ahí ya no se esconde.
        """
        self._comparar(
            30, 4.0, 17.0, 155.0, ModoEmisor.DEMANDA_FIJA, "HW",
            emisor=MICRO_GORDO, locales=True,
        )

    def test_las_perdidas_locales_tambien_cuadran_en_darcy_weisbach(self):
        self._comparar(
            30, 4.0, 17.0, 155.0, ModoEmisor.DEMANDA_FIJA, "DW",
            emisor=MICRO_GORDO, locales=True,
        )

    def test_los_dos_motores_reparten_igual_la_perdida_continua_y_la_local(self):
        """`hf` es el total, `j_mkm` sale solo de la fricción, y con los dos igual."""
        def construir():
            r = red_lineal(30, sep=4.0, di_mm=17.0, carga=155.0, emisor=MICRO_GORDO)
            r.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
            r.parametros.metodo_perdida = "HW"
            r.parametros.modelo_demanda = "DDA"
            r.parametros.incluir_perdidas_locales = True
            return r

        interna = construir()
        solver_mod.resolver(interna)
        externa = construir()
        self.assertTrue(self.ep.simular(externa, carpeta=tempfile.mkdtemp()).ok)

        for tid, t in interna.tramos.items():
            e = externa.tramos[tid]
            with self.subTest(tramo=tid):
                # las partes suman el total, en los dos motores
                self.assertAlmostEqual(t.hf_continua + t.hf_local_m, t.hf, places=9)
                self.assertAlmostEqual(e.hf_continua + e.hf_local_m, e.hf, places=9)
                # la local es el 10% de la continua, en los dos
                self.assertAlmostEqual(t.hf_local_m, 0.10 * t.hf_continua, places=9)
                self.assertAlmostEqual(e.hf_local_m, 0.10 * e.hf_continua, places=9)
                # y el gradiente es el de fricción, no el del total
                self.assertAlmostEqual(
                    t.grad_hidraulico, 1000.0 * t.hf_continua / t.longitud, places=6
                )
                self.assertAlmostEqual(
                    t.grad_hidraulico, e.grad_hidraulico, delta=0.5,
                    msg="los dos motores no dan el mismo gradiente",
                )

    def test_autocompensantes_no_dejan_la_red_sin_consumo(self):
        """El fallo real: con emisores AC el .INP salía con demanda 0 y sin

        emitters, así que EPANET devolvía caudal y pérdidas nulas en toda la
        red mientras el solver interno daba resultados normales.
        """
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")
        self._comparar(
            30, 2.0, 13.8, 120.0, ModoEmisor.EMISOR_PRESION, "HW", emisor=emisor
        )

    def test_divergencia_solo_fuera_de_la_banda_de_regulacion(self):
        """Mientras los autocompensantes regulan, los dos motores coinciden.

        En cuanto quedan por debajo de su presión mínima se separan, y en una
        dirección predecible: EPANET (por demanda) entrega el caudal nominal
        igualmente, así que baja más la presión y da un CU del 100% impuesto;
        el solver interno recorta el caudal y da presiones algo más altas con
        un CU realista.
        """
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")

        def resolver_ambos(n, di, carga, sep):
            def construir():
                r = red_lineal(n, sep=sep, di_mm=di, carga=carga, emisor=emisor)
                r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
                r.parametros.incluir_perdidas_locales = False
                r.parametros.modelo_demanda = "DDA"
                return r

            interna = construir()
            solver_mod.resolver(interna)
            externa = construir()
            self.ep.simular(externa, carpeta=tempfile.mkdtemp())
            return (
                solver_mod.calcular_metricas(interna),
                solver_mod.calcular_metricas(externa),
            )

        # --- dentro de la banda: deben coincidir --------------------------
        m_int, m_ext = resolver_ambos(60, 13.8, 125.0, 1.0)
        self.assertEqual(m_int.emisores_bajo_minimo, 0)
        self.assertAlmostEqual(m_int.presion_min, m_ext.presion_min, delta=0.05)
        self.assertAlmostEqual(m_int.cu, m_ext.cu, delta=0.5)

        # --- fuera de la banda: divergen, y de forma predecible -----------
        m_int, m_ext = resolver_ambos(400, 10.0, 118.0, 0.5)
        self.assertGreater(m_ext.emisores_bajo_minimo, 0)
        # EPANET fuerza el caudal nominal -> más caudal y menos presión
        self.assertGreater(m_ext.caudal_total_m3s, m_int.caudal_total_m3s)
        self.assertGreater(m_int.presion_min, m_ext.presion_min)
        # y su uniformidad es impuesta, no calculada
        self.assertTrue(m_ext.uniformidad_impuesta)
        self.assertAlmostEqual(m_ext.cu, 100.0, places=6)
        self.assertFalse(m_int.uniformidad_impuesta)
        self.assertLess(m_int.cu, 100.0)

    def test_pda_hace_coincidir_los_dos_motores_fuera_de_banda(self):
        """Con PDA, EPANET usa la misma física que el solver interno.

        La fórmula de Wagner de EPANET 2.2 con presión mínima 0, presión
        requerida = p_min del emisor y exponente 0.5 es exactamente el modelo
        del solver interno para un autocompensante fuera de su banda.
        """
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")

        def construir(modelo):
            r = red_lineal(400, sep=0.5, di_mm=10.0, carga=118.0, emisor=emisor)
            r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
            r.parametros.incluir_perdidas_locales = False
            r.parametros.modelo_demanda = modelo
            return r

        interna = construir("auto")
        res = solver_mod.resolver(interna)
        self.assertTrue(res.convergio, f"el solver no convergió: {res.mensajes}")

        externa = construir("PDA")
        self.assertEqual(externa.modelo_demanda_efectivo(), "PDA")
        salida = self.ep.simular(externa, carpeta=tempfile.mkdtemp())
        self.assertTrue(salida.ok, salida.mensajes)

        m_int = solver_mod.calcular_metricas(interna)
        m_ext = solver_mod.calcular_metricas(externa)
        self.assertGreater(m_ext.emisores_bajo_minimo, 0, "el caso debe quedar fuera de banda")
        self.assertAlmostEqual(m_int.presion_min, m_ext.presion_min, delta=0.10)
        self.assertAlmostEqual(
            m_int.caudal_total_m3s, m_ext.caudal_total_m3s, delta=1e-6
        )
        self.assertAlmostEqual(m_int.cu, m_ext.cu, delta=1.0)
        # y ya no es una uniformidad impuesta
        self.assertFalse(m_ext.uniformidad_impuesta)

    def test_dda_y_pda_dan_resultados_distintos(self):
        """Los dos modelos existen porque responden a preguntas distintas."""
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")

        def correr(modelo):
            r = red_lineal(400, sep=0.5, di_mm=10.0, carga=118.0, emisor=emisor)
            r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
            r.parametros.incluir_perdidas_locales = False
            r.parametros.modelo_demanda = modelo
            self.ep.simular(r, carpeta=tempfile.mkdtemp())
            return solver_mod.calcular_metricas(r)

        dda, pda = correr("DDA"), correr("PDA")
        # DDA entrega el caudal nominal cueste lo que cueste
        self.assertGreater(dda.caudal_total_m3s, pda.caudal_total_m3s)
        self.assertLess(dda.presion_min, pda.presion_min)
        self.assertTrue(dda.uniformidad_impuesta)
        self.assertFalse(pda.uniformidad_impuesta)

    def test_precision_suficiente_para_caudales_de_riego(self):
        """El Accuracy por defecto de EPANET (0.001) no basta con goteros.

        Medido: un gotero a 1 m de presión devolvía 0.956 L/h en vez de los
        0.605 que exige Wagner, un 58% de error, por pararse antes de tiempo.
        """
        from core.red import ParametrosProyecto

        self.assertLessEqual(
            ParametrosProyecto().precision_epanet,
            1e-5,
            "el criterio de convergencia por defecto es demasiado holgado",
        )

        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")
        r = red_lineal(1, sep=1.0, di_mm=28.0, carga=101.0, emisor=emisor)
        r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        r.parametros.modelo_demanda = "PDA"
        r.parametros.incluir_perdidas_locales = False
        self.ep.simular(r, carpeta=tempfile.mkdtemp())
        n = r.nodos["E1"]
        teorico = emisor.q_nom_lh * math.sqrt(n.presion / emisor.p_min_mca)
        self.assertAlmostEqual(
            n.caudal_emitido_lh, teorico, delta=teorico * 0.001,
            msg=f"a {n.presion:.2f} m EPANET no reprodujo Wagner",
        )

    def test_version_de_todos_los_motores_instalados(self):
        """Leer la versión no debe abortar al topar con un binario de otra

        plataforma: los paquetes traen los de Windows, Linux y macOS juntos.
        """
        from core.epanet import _instalado

        alguno = False
        for clase, paquete in (("owa", "epanet"), ("epyt", "epyt"), ("wntr", "wntr")):
            if not _instalado(paquete):
                continue
            alguno = True
            version = self.ep.version_del_motor(clase)
            self.assertTrue(
                version, f"no se pudo leer la versión del motor {clase}"
            )
            partes = [int(x) for x in version.split(".")]
            self.assertEqual(len(partes), 3)
            self.assertGreaterEqual(tuple(partes), (2, 0, 0))
        if not alguno:
            self.skipTest("no hay ningún motor instalado")

    def test_leer_la_version_no_importa_el_paquete(self):
        """Se lee del binario, sin cargar el paquete: debe costar milisegundos."""
        import subprocess

        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        salida = subprocess.run(
            [
                sys.executable,
                "-c",
                f"import sys; sys.path.insert(0, {raiz!r})\n"
                "from core.epanet import version_del_motor\n"
                "v = version_del_motor('epyt')\n"
                "print(v, '|', 'epyt' in sys.modules, '|', 'wntr' in sys.modules)",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(salida.returncode, 0, salida.stderr)
        version, epyt_cargado, wntr_cargado = [
            x.strip() for x in salida.stdout.strip().split("|")
        ]
        self.assertEqual(epyt_cargado, "False", "leer la versión importó epyt")
        self.assertEqual(wntr_cargado, "False")

    def test_version_del_motor_detectada(self):
        info = self.ep.detectar_motor()
        version = self.ep.version_del_motor(info.clase)
        if not version:
            self.skipTest(f"el motor {info.clase} no expone su versión")
        partes = [int(x) for x in version.split(".")]
        self.assertEqual(len(partes), 3)
        self.assertGreaterEqual(partes[0], 2)

    def test_pendiente_pda_segun_la_version(self):
        from core.inp import PENDIENTE_PDA_22, PENDIENTE_PDA_23, pendiente_pda

        self.assertAlmostEqual(pendiente_pda("2.2.0"), PENDIENTE_PDA_22)
        self.assertAlmostEqual(pendiente_pda("2.3.5"), PENDIENTE_PDA_23)
        self.assertAlmostEqual(pendiente_pda("2.4.0"), PENDIENTE_PDA_23)
        # sin versión conocida, la hipótesis prudente es la peor
        self.assertAlmostEqual(pendiente_pda(""), PENDIENTE_PDA_22)
        # la 2.3 reduce el sesgo diez veces
        self.assertAlmostEqual(PENDIENTE_PDA_22 / PENDIENTE_PDA_23, 10.0, places=6)

    def test_wagner_exacto_por_debajo_de_la_presion_requerida(self):
        """Donde el modelo importa, EPANET reproduce Wagner sin error."""
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")
        p_req = emisor.p_min_mca
        for carga in (101.0, 103.0, 105.0):
            r = red_lineal(1, sep=1.0, di_mm=28.0, carga=carga, emisor=emisor)
            r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
            r.parametros.modelo_demanda = "PDA"
            r.parametros.incluir_perdidas_locales = False
            self.ep.simular(r, carpeta=tempfile.mkdtemp())
            n = r.nodos["E1"]
            teorico = emisor.q_nom_lh * math.sqrt(max(n.presion, 0.0) / p_req)
            self.assertAlmostEqual(
                n.caudal_emitido_lh, teorico, delta=teorico * 0.002,
                msg=f"a {n.presion:.2f} m",
            )

    def test_sesgo_del_modo_pda_esta_caracterizado(self):
        """EPANET 2.2 no recorta el caudal en la presión requerida.

        Por encima de ella sigue sumando un caudal proporcional a la presión con
        una pendiente interna fija (1/CBIG). Es despreciable con caudales de
        abastecimiento y apreciable con emisores de riego, así que conviene que
        el plugin sepa predecirlo.
        """
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")

        def caudal_medido(carga):
            r = red_lineal(1, sep=1.0, di_mm=28.0, carga=carga, emisor=emisor)
            r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
            r.parametros.modelo_demanda = "PDA"
            r.parametros.incluir_perdidas_locales = False
            self.ep.simular(r, carpeta=tempfile.mkdtemp())
            n = r.nodos["E1"]
            return n.presion, n.caudal_emitido_m3s

        p_req = 7.0
        for carga in (110.0, 120.0, 150.0):
            presion, q = caudal_medido(carga)
            version = self.ep.version_del_motor(self.motor)
            previsto = emisor.q_nom_m3s * (
                1 + inp_mod.sesgo_pda(emisor.q_nom_m3s, presion, p_req, version)
            )
            self.assertAlmostEqual(
                q, previsto, delta=emisor.q_nom_m3s * 0.002,
                msg=f"el sesgo previsto no coincide con el medido a {presion:.1f} m",
            )

        # despreciable para caudales grandes, apreciable para un gotero
        self.assertLess(inp_mod.sesgo_pda(1000.0 / 3.6e6, 50.0, 7.0, "2.2.0"), 0.001)
        self.assertGreater(inp_mod.sesgo_pda(1.6 / 3.6e6, 50.0, 7.0, "2.2.0"), 0.05)
        # nulo por debajo de la presión requerida, sea cual sea la versión
        self.assertEqual(inp_mod.sesgo_pda(1.6 / 3.6e6, 5.0, 7.0, "2.3.5"), 0.0)

    def test_precision_del_caudal_en_el_inp(self):
        """1.6 L/h son 0.000444 L/s: con pocos decimales se pierde ~1%."""
        emisor = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")
        r = red_lineal(10, sep=2.0, di_mm=28.0, carga=130.0, emisor=emisor)
        r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
        r.parametros.modelo_demanda = "DDA"
        r.parametros.incluir_perdidas_locales = False
        self.ep.simular(r, carpeta=tempfile.mkdtemp())
        for n in r.emisores():
            self.assertAlmostEqual(
                n.caudal_emitido_lh, emisor.q_nom_lh, delta=emisor.q_nom_lh * 0.0005
            )

    def test_lateral_largo_con_perdida_apreciable(self):
        """Caso exigente: 120 emisores y ~8 m de pérdida."""
        self._comparar(120, 0.5, 10.0, 116.0, ModoEmisor.EMISOR_PRESION, "HW", tol_p=0.05)



if __name__ == "__main__":
    unittest.main(verbosity=2)
