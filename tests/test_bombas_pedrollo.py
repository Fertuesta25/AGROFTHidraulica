"""Catálogo Pedrollo serie F: que lo transcrito sea lo impreso.

    python3 tests/test_bombas_pedrollo.py

Una transcripción de 63 curvas no se puede comprobar «leyéndola otra vez»: hay
que contrastarla contra algo que no sea ella misma. Aquí se usan tres cosas
independientes.

1. **La tabla resumen de la página 2.** El catálogo imprime dos veces los mismos
   datos: la tabla de detalle de cada familia, con la curva punto a punto, y una
   tabla resumen con el rango de caudal y de altura de los 63 modelos. Están en
   páginas distintas y se han tecleado por separado. Que concuerden es una
   comprobación real: para pasarla habría que haberse equivocado dos veces en el
   mismo sitio y del mismo modo.

2. **El eje de caudales, en dos unidades.** El catálogo da cada columna en m³/h
   y en l/min. Un tecleo mal en cualquiera de las dos filas rompe la igualdad
   m³/h · 1000/60 = l/min.

3. **EPANET.** Las 63 curvas se escriben y se resuelven con el motor real. Es lo
   que destapó que EPANET rechaza con «Error 227» cualquier curva con un tramo
   plano, y una tabla de catálogo redondeada a media unidad los tiene a montones:
   43 de las 63 fallaban.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import bombas_pedrollo as P     # noqa: E402
from agroft_hidraulica.core.bomba import (                  # noqa: E402
    PASO_MONOTONO,
    CatalogoBombas,
    CurvaBomba,
)

# ---------------------------------------------------------------------------
# La tabla resumen, página 2: «DATOS DE PRESTACIONES – n = 3450 min⁻¹»
#
# modelo -> (kW, HP, Q mín l/min, Q máx l/min, H a Q mín, H a Q máx)
#
# Tecleada aparte de la de detalle y desde otra página, que es lo que la hace
# valer como comprobación. No la usa el plugin: vive solo aquí.
# ---------------------------------------------------------------------------

RESUMEN = {
    "F 32/160C": (1.5, 2, 100, 350, 24, 14),
    "F 32/160B": (2.2, 3, 100, 400, 30, 17),
    "F 32/160A": (3, 4, 100, 450, 37, 24),
    "F 32/200C": (4, 5.5, 100, 450, 44, 31.5),
    "F 32/200B": (5.5, 7.5, 100, 500, 51, 36),
    "F 32/200A": (7.5, 10, 100, 500, 57, 44),
    "F 32/200BH": (3, 4, 100, 300, 45, 37),
    "F 32/200AH": (4, 5.5, 100, 320, 55, 44),
    "F 32/250C": (9.2, 12.5, 100, 450, 75, 60),
    "F 32/250B": (11, 15, 100, 500, 87, 70),
    "F 32/250A": (15, 20, 100, 550, 97, 80),
    "F 40/125C": (1.1, 1.5, 100, 550, 16, 6),
    "F 40/125B": (1.5, 2, 100, 600, 20.5, 9),
    "F 40/125A": (2.2, 3, 100, 700, 26, 10),
    "F 40/160C": (2.2, 3, 100, 600, 27, 14),
    "F 40/160B": (3, 4, 100, 600, 32, 20),
    "F 40/160A": (4, 5.5, 100, 700, 38, 20),
    "F 40/200B": (5.5, 7.5, 100, 700, 47, 28),
    "F 40/200A": (7.5, 10, 100, 700, 55, 41),
    "F 40/250C": (9.2, 12.5, 100, 700, 64, 47),
    "F 40/250B": (11, 15, 100, 700, 71, 55),
    "F 40/250A": (15, 20, 100, 700, 88, 72),
    "F 50/125C": (2.2, 3, 300, 1100, 17.5, 6),
    "F 50/125B": (3, 4, 300, 1200, 20.7, 9),
    "F 50/125A": (4, 5.5, 300, 1200, 23.5, 13),
    "F 50/160C": (4, 5.5, 300, 1000, 27, 16),
    "F 50/160B": (5.5, 7.5, 300, 1200, 32, 18),
    "F 50/160A": (7.5, 10, 300, 1350, 37.5, 20),
    "F 50/200C": (11, 15, 400, 1700, 44, 30),
    "F 50/200B": (15, 20, 400, 1700, 52, 38),
    "F 50/200A": (18.5, 25, 400, 1800, 61, 45),
    "F 50/200AR": (22, 30, 400, 1800, 69, 53),
    "F 50/250D": (9.2, 12.5, 300, 900, 50.5, 37),
    "F 50/250C": (11, 15, 300, 1000, 59, 43),
    "F 50/250B": (15, 20, 300, 1000, 72, 59),
    "F 50/250A": (18.5, 25, 300, 1000, 85, 73),
    "F 50/250AR": (22, 30, 300, 1000, 95, 83),
    "F 65/125C": (4, 5.5, 600, 1800, 16, 11),
    "F 65/125B": (5.5, 7.5, 600, 2000, 18, 13),
    "F 65/125A": (7.5, 10, 600, 2200, 23, 18),
    "F 65/160C": (9.2, 12.5, 600, 2200, 32, 22),
    "F 65/160B": (11, 15, 600, 2400, 36.5, 23),
    "F 65/160A": (15, 20, 600, 2400, 40.5, 28),
    "F 65/200B": (15, 20, 200, 2400, 44, 30.5),
    "F 65/200A": (18.5, 25, 200, 2600, 50, 36.5),
    "F 65/200AR": (22, 30, 200, 2600, 57, 42),
    "F 65/250C": (30, 40, 400, 2350, 76, 53),
    "F 65/250B": (37, 50, 400, 2500, 87, 62),
    "F 65/250A": (45, 60, 400, 2600, 95, 68),
    "F 80/160D": (11, 15, 500, 4000, 25, 10),
    "F 80/160C": (15, 20, 500, 4000, 30, 15),
    "F 80/160B": (18.5, 25, 500, 4000, 35, 20),
    "F 80/160A": (22, 30, 500, 4000, 40, 25),
    "F 80/200B": (30, 40, 500, 3650, 56, 34.5),
    "F 80/200A": (37, 50, 500, 3900, 62, 40),
    "F 80/250B": (45, 60, 600, 3600, 77, 54),
    "F 80/250A": (55, 75, 600, 3900, 88.5, 60),
    "F 100/160A": (22, 30, 1000, 5500, 38, 17.5),
    "F 100/200C": (30, 40, 833, 4650, 51, 28),
    "F 100/200B": (37, 50, 833, 4900, 57, 33),
    "F 100/200A": (45, 60, 833, 5250, 63, 38),
    "F 100/250B": (55, 75, 800, 5150, 75, 48),
    "F 100/250A": (75, 100, 800, 5750, 89, 58),
}

#: Los dos modelos donde el catálogo se contradice: la tabla resumen les da más
#: caudal máximo que la de detalle, con la misma altura. Manda la de detalle,
#: que es la que trae la curva.
DISCREPANCIAS_Q_MAX = {"F 32/250A": (550, 500), "F 65/200A": (2600, 2500)}


def _detalle():
    """modelo -> (familia, kW, HP, Q mín, Q máx, H a Q mín, H a Q máx)."""
    salida = {}
    for fam in P.FAMILIAS:
        for m in fam.modelos:
            # el resumen no cuenta la columna de caudal cero
            i0 = 1 if fam.q_lmin[0] == 0 else 0
            i1 = len(m.alturas) - 1
            salida[m.nombre] = (
                fam, m.kw, m.hp,
                fam.q_lmin[i0], fam.q_lmin[i1],
                m.alturas[i0], m.alturas[i1],
            )
    return salida


class TestContraLaTablaResumen(unittest.TestCase):
    """La página 2 contra las páginas 3 a 14."""

    def setUp(self):
        self.detalle = _detalle()

    def test_estan_los_mismos_modelos(self):
        self.assertEqual(sorted(self.detalle), sorted(RESUMEN))

    def test_son_sesenta_y_tres(self):
        """El catálogo lista 63 modelos: 11+11+15+12+8+6."""
        self.assertEqual(len(self.detalle), 63)
        self.assertEqual(len(RESUMEN), 63)

    def test_la_potencia_coincide(self):
        for nombre, (_f, kw, hp, *_r) in self.detalle.items():
            esperado = RESUMEN[nombre]
            self.assertAlmostEqual(kw, esperado[0], places=6, msg=f"{nombre}: kW")
            self.assertAlmostEqual(hp, esperado[1], places=6, msg=f"{nombre}: HP")

    def test_las_alturas_de_los_extremos_coinciden(self):
        for nombre, (_f, _kw, _hp, _q0, _q1, h0, h1) in self.detalle.items():
            _kw_r, _hp_r, _q0_r, _q1_r, r_h0, r_h1 = RESUMEN[nombre]
            self.assertAlmostEqual(h0, r_h0, places=6, msg=f"{nombre}: H a Q mín")
            self.assertAlmostEqual(h1, r_h1, places=6, msg=f"{nombre}: H a Q máx")

    def test_los_caudales_de_los_extremos_coinciden(self):
        for nombre, (_f, _kw, _hp, q0, q1, *_h) in self.detalle.items():
            _kw_r, _hp_r, r_q0, r_q1, *_h = RESUMEN[nombre]
            self.assertEqual(q0, r_q0, f"{nombre}: caudal mínimo")
            if nombre in DISCREPANCIAS_Q_MAX:
                resumen_q, detalle_q = DISCREPANCIAS_Q_MAX[nombre]
                self.assertEqual(r_q1, resumen_q, f"{nombre}: cambió el resumen")
                self.assertEqual(q1, detalle_q, f"{nombre}: cambió el detalle")
            else:
                self.assertEqual(q1, r_q1, f"{nombre}: caudal máximo")

    def test_las_dos_discrepancias_siguen_siendo_dos(self):
        """Si aparece una tercera, es que se coló un error de tecleo.

        Las dos conocidas están documentadas en el módulo; cualquier otra
        diferencia de caudal máximo entre las dos tablas es un fallo.
        """
        distintas = {
            n for n, (_f, _kw, _hp, _q0, q1, *_h) in self.detalle.items()
            if q1 != RESUMEN[n][3]
        }
        self.assertEqual(distintas, set(DISCREPANCIAS_Q_MAX))


class TestEjeDeCaudales(unittest.TestCase):
    def test_m3h_y_lmin_dicen_lo_mismo(self):
        """El catálogo da cada columna en las dos unidades: tienen que cuadrar.

        Se admite un litro por minuto de diferencia porque el catálogo redondea
        el l/min al entero: 50 m³/h son 833.33 l/min y se imprimen como 833.
        """
        for fam in P.FAMILIAS:
            self.assertEqual(
                len(fam.q_m3h), len(fam.q_lmin),
                f"{fam.nombre}: las dos filas de caudal no tienen igual longitud",
            )
            for m3h, lmin in zip(fam.q_m3h, fam.q_lmin):
                self.assertLessEqual(
                    abs(m3h * 1000.0 / 60.0 - lmin), 1.0,
                    f"{fam.nombre}: {m3h} m³/h no son {lmin} l/min",
                )

    def test_los_caudales_van_de_menor_a_mayor(self):
        for fam in P.FAMILIAS:
            self.assertEqual(
                list(fam.q_lmin), sorted(fam.q_lmin), f"{fam.nombre}: desordenados"
            )
            self.assertEqual(
                len(set(fam.q_lmin)), len(fam.q_lmin), f"{fam.nombre}: repetidos"
            )

    def test_ningun_modelo_tiene_mas_alturas_que_caudales(self):
        for fam in P.FAMILIAS:
            for m in fam.modelos:
                self.assertLessEqual(
                    len(m.alturas), len(fam.q_lmin),
                    f"{m.nombre}: {len(m.alturas)} alturas para "
                    f"{len(fam.q_lmin)} caudales",
                )
                self.assertGreaterEqual(len(m.alturas), 2, m.nombre)


class TestFormaDeLasCurvas(unittest.TestCase):
    def test_cada_curva_sube_y_luego_baja(self):
        """Una curva de bomba tiene un máximo y a partir de ahí solo baja.

        Que vuelva a subir después de haber bajado no lo hace ninguna bomba: si
        pasara, sería un número mal copiado.
        """
        for c in P.curvas():
            self.assertEqual(c.problemas(), [], f"{c.nombre}: {c.problemas()}")

    def test_el_maximo_esta_al_principio(self):
        """El máximo cae en el primer tercio de la curva, no en medio."""
        for fam in P.FAMILIAS:
            for m in fam.modelos:
                i = max(range(len(m.alturas)), key=lambda k: m.alturas[k])
                self.assertLess(
                    i, max(2, len(m.alturas) // 3),
                    f"{m.nombre}: el máximo está en la posición {i}",
                )

    def test_la_altura_cae_de_verdad(self):
        """Del máximo al último punto tiene que haber caída apreciable."""
        for fam in P.FAMILIAS:
            for m in fam.modelos:
                self.assertGreater(
                    max(m.alturas) - m.alturas[-1], 1.0,
                    f"{m.nombre}: la curva es casi plana de punta a punta",
                )

    def test_dentro_de_una_familia_las_letras_van_de_menor_a_mayor(self):
        """C rinde menos que B y B menos que A: es el diámetro del rodete.

        Se compara a caudal cero, que es donde las tres curvas existen.
        """
        for fam in P.FAMILIAS:
            alturas = [m.alturas[0] for m in fam.modelos]
            self.assertEqual(
                alturas, sorted(alturas),
                f"{fam.nombre}: las variantes no van de menor a mayor altura",
            )


class TestCurvasConstruidas(unittest.TestCase):
    def test_hay_sesenta_y_tres(self):
        self.assertEqual(len(P.curvas()), 63)
        self.assertEqual(len(P.catalogo().bombas), 63)

    def test_los_nombres_no_se_repiten(self):
        nombres = [c.nombre for c in P.curvas()]
        self.assertEqual(len(set(nombres)), len(nombres))

    def test_el_caudal_pasa_de_litros_por_minuto_a_metros_cubicos(self):
        c = P.catalogo().buscar("F 32/160C")
        self.assertIsNotNone(c)
        # la tabla empieza en 0 y sigue en 100 l/min = 1.6667 L/s
        self.assertAlmostEqual(c.ordenada()[0][0], 0.0, places=9)
        self.assertAlmostEqual(c.ordenada()[1][0], 100.0 / 60000.0, places=12)
        self.assertAlmostEqual(c.ordenada()[1][1], 24.0, places=6)

    def test_lleva_potencia_rendimiento_y_fuente(self):
        c = P.catalogo().buscar("F 50/200A")
        self.assertAlmostEqual(c.potencia_kw, 18.5)
        self.assertAlmostEqual(c.rendimiento_max, 0.70)
        self.assertTrue(c.de_fabrica)
        self.assertIn("Pedrollo", c.fuente)

    def test_la_ficha_dice_lo_que_hace_falta_para_comprarla(self):
        c = P.catalogo().buscar("F 32/160C")
        self.assertIn("F 32/160C", c.ficha)
        self.assertIn("1.5 kW", c.ficha)
        self.assertIn("2 HP", c.ficha)
        self.assertIn("3450", c.ficha)
        self.assertIn("DN 50/32", c.ficha)
        self.assertIn("monofásica", c.ficha)   # la Fm 32/160C existe

    def test_las_que_no_tienen_version_monofasica_no_lo_dicen(self):
        c = P.catalogo().buscar("F 32/250A")
        self.assertNotIn("monofásica", c.ficha)

    def test_no_trae_rendimiento_ni_npsh_como_curva(self):
        """Pedrollo solo los publica como gráfico: inventarlos sería peor."""
        for c in P.curvas():
            self.assertEqual(c.rendimientos, [], c.nombre)
            self.assertEqual(c.npshr, [], c.nombre)
            self.assertIsNone(c.bep(), c.nombre)

    def test_por_potencia(self):
        hasta_4 = P.por_potencia(4.0)
        self.assertTrue(hasta_4)
        self.assertTrue(all(c.potencia_kw <= 4.0 for c in hasta_4))
        self.assertIn("F 32/160C", [c.nombre for c in hasta_4])
        self.assertNotIn("F 32/250A", [c.nombre for c in hasta_4])


class TestCurvaMonotona(unittest.TestCase):
    """La reparación que hace falta para que EPANET las acepte."""

    def test_los_tramos_planos_se_hacen_decrecientes(self):
        c = P.catalogo().buscar("F 50/200C")   # 44, 44, 44, 42, …
        alturas = [h for _q, h in c.ordenada()]
        self.assertEqual(alturas[:3], [44.0, 44.0, 44.0], "cambió la tabla")
        arreglada = [h for _q, h in c.estrictamente_decreciente().ordenada()]
        for a, b in zip(arreglada, arreglada[1:]):
            self.assertLess(b, a, "quedó un tramo no decreciente")

    def test_la_subida_inicial_tambien(self):
        c = P.catalogo().buscar("F 80/250A")   # 88.5 -> 89.5 -> 89 …
        alturas = [h for _q, h in c.ordenada()]
        self.assertGreater(alturas[1], alturas[0], "cambió la tabla")
        arreglada = [h for _q, h in c.estrictamente_decreciente().ordenada()]
        for a, b in zip(arreglada, arreglada[1:]):
            self.assertLess(b, a)

    def test_se_mueve_lo_menos_posible(self):
        """Ni un solo punto que sobrevive cambia más de unos milímetros.

        Se comparan por caudal y no por posición: la reparación puede quitar
        puntos —los anteriores al máximo— y entonces los índices no casan.
        """
        for c in P.curvas():
            original = dict(c.ordenada())
            arreglada = c.estrictamente_decreciente().ordenada()
            tope = len(arreglada) * PASO_MONOTONO + 1e-9
            for q, h in arreglada:
                self.assertIn(
                    round(q, 12), [round(k, 12) for k in original],
                    f"{c.nombre}: la reparación inventó un caudal",
                )
                antes = original[q]
                self.assertLessEqual(antes - h, tope, f"{c.nombre} a {q * 1000:.1f} L/s")
                self.assertGreaterEqual(antes - h, -1e-12, c.nombre)

    def test_del_pico_solo_se_quitan_los_puntos_de_antes(self):
        """Bajar el pico contaría una bomba que no es: se quitan, no se bajan.

        El F 80/250A da 89.5 m a 833 l/min y 88.5 a 600. Forzar el descenso
        desde el primer punto obligaría a decirle a EPANET que a 833 da 88.499,
        un metro menos de lo que el fabricante garantiza. Se prefiere empezar la
        curva en el máximo y perder el punto de 600 l/min, que está en la rama
        ascendente, donde ninguna bomba se hace trabajar.
        """
        c = P.catalogo().buscar("F 80/250A")
        original = c.ordenada()
        arreglada = c.estrictamente_decreciente().ordenada()
        self.assertEqual(len(arreglada), len(original) - 1, "no quitó el punto")
        self.assertAlmostEqual(arreglada[0][1], 89.5, places=9, msg="bajó el pico")
        self.assertAlmostEqual(arreglada[0][0], 833.0 / 60000.0, places=12)

    def test_nunca_deja_menos_de_dos_puntos(self):
        creciente = CurvaBomba(puntos=[(0.0, 10.0), (0.01, 20.0), (0.02, 30.0)])
        arreglada = creciente.estrictamente_decreciente()
        self.assertGreaterEqual(len(arreglada.ordenada()), 2)

    def test_no_toca_la_curva_del_catalogo(self):
        c = P.catalogo().buscar("F 50/200C")
        antes = list(c.ordenada())
        c.estrictamente_decreciente()
        self.assertEqual(c.ordenada(), antes)

    def test_una_curva_ya_decreciente_no_se_toca(self):
        c = CurvaBomba(puntos=[(0.0, 40.0), (0.01, 30.0), (0.02, 15.0)])
        self.assertEqual(c.estrictamente_decreciente().ordenada(), c.ordenada())

    def test_avisa_de_los_tramos_planos(self):
        c = P.catalogo().buscar("F 50/200C")
        self.assertTrue(any("plano" in a or "misma altura" in a for a in c.avisos()))
        sin_planos = P.catalogo().buscar("F 32/160C")
        self.assertEqual(sin_planos.avisos(), [])


class TestPotenciaDelMotor(unittest.TestCase):
    """La comprobación de un solo sentido que permite el rendimiento máximo."""

    def setUp(self):
        from agroft_hidraulica.core import bomba as B

        self.B = B
        # F 32/160C: 1.5 kW, η máx 62 %, da 25 m a caudal cero y 14 a 350 l/min
        self.c = P.catalogo().buscar("F 32/160C")

    def test_un_punto_normal_cabe_en_su_motor(self):
        # 250 l/min a 20.5 m con η = 62 %:
        #   1000 · 9.80665 · (250/60000) · 20.5 / 0.62 = 1351.05 W
        q = 250.0 / 60000.0
        self.assertAlmostEqual(
            self.B.potencia_minima_kw(self.c, q, 20.5), 1.35105, places=4
        )
        self.assertIsNone(self.B.motor_suficiente(self.c, q, 20.5))

    def test_un_punto_imposible_se_avisa(self):
        """Doble caudal y doble altura: cuatro veces la potencia."""
        q = 500.0 / 60000.0
        aviso = self.B.motor_suficiente(self.c, q, 41.0)
        self.assertIsNotNone(aviso)
        self.assertIn("1.5 kW", aviso)
        self.assertIn("62 %", aviso)

    def test_es_una_cota_inferior_de_la_potencia(self):
        """Con el rendimiento real, siempre peor que con el máximo."""
        q, h = 250.0 / 60000.0, 20.5
        con_maximo = self.B.potencia_minima_kw(self.c, q, h)
        con_real = self.B.potencia_kw(q, h, self.c.rendimiento_max * 0.85)
        self.assertLess(con_maximo, con_real)

    def test_sin_datos_no_dice_nada(self):
        """Una curva tecleada a mano no trae potencia: no se inventa un aviso."""
        suya = CurvaBomba(puntos=[(0.0, 40.0), (0.01, 30.0), (0.02, 15.0)])
        self.assertEqual(self.B.potencia_minima_kw(suya, 0.01, 30.0), 0.0)
        self.assertIsNone(self.B.motor_suficiente(suya, 0.01, 30.0))

    def test_las_sesenta_y_tres_caben_en_su_motor(self):
        """Contraste cruzado: altura, caudal, rendimiento y potencia a la vez.

        Se toma el punto medio de cada curva —cerca del de mejor rendimiento— y
        se comprueba que la potencia que pide cabe en el motor que le pone el
        fabricante. Es un contraste flojo a propósito: entran cuatro números de
        cuatro tablas distintas y ninguno tiene más de tres cifras, así que solo
        cazaría un error gordo —una coma decimal fuera de sitio en los kW o en
        una altura—. Pero eso es justo lo que puede colarse al teclear 63 filas.
        """
        pasadas = []
        for c in P.curvas():
            pts = c.ordenada()
            q, h = pts[len(pts) // 2]
            if self.B.motor_suficiente(c, q, h) is not None:
                minima = self.B.potencia_minima_kw(c, q, h)
                pasadas.append(f"{c.nombre}: {minima:.2f} > {c.potencia_kw} kW")
        self.assertEqual(pasadas, [])

    def test_el_margen_es_lo_que_permite_pasar_a_la_f_40_125b(self):
        """El caso que obligó a poner margen, anotado para que no se olvide.

        Su punto medio pide un rendimiento del 69.74 % y la familia tiene un
        máximo impreso del 69 %. Sin margen el aviso salta; con él, no. No es un
        error del catálogo: es que «69 %» son dos cifras.
        """
        c = P.catalogo().buscar("F 40/125B")
        q, h = 400.0 / 60000.0, 16.0
        minima = self.B.potencia_minima_kw(c, q, h)
        self.assertGreater(minima, c.potencia_kw)
        self.assertLess(minima, c.potencia_kw * (1.0 + self.B.MARGEN_MOTOR))
        self.assertIsNone(self.B.motor_suficiente(c, q, h))
        self.assertIsNotNone(self.B.motor_suficiente(c, q, h, margen=0.0))


class TestSerializacion(unittest.TestCase):
    def test_ida_y_vuelta_conserva_los_campos_nuevos(self):
        original = P.catalogo().buscar("F 65/250A")
        copia = CurvaBomba.from_dict(original.to_dict())
        self.assertEqual(copia.nombre, original.nombre)
        self.assertEqual(copia.ordenada(), original.ordenada())
        self.assertAlmostEqual(copia.potencia_kw, original.potencia_kw)
        self.assertAlmostEqual(copia.rendimiento_max, original.rendimiento_max)
        self.assertEqual(copia.fuente, original.fuente)
        self.assertEqual(copia.ficha, original.ficha)

    def test_un_json_anterior_sigue_leyendose(self):
        """Los campos nuevos son opcionales: el archivo del usuario no cambia."""
        viejo = {"nombre": "mía", "puntos_ls_m": [[0, 40], [10, 30], [20, 15]]}
        c = CurvaBomba.from_dict(viejo)
        self.assertEqual(c.nombre, "mía")
        self.assertEqual(c.potencia_kw, 0.0)
        self.assertEqual(c.fuente, "")
        self.assertFalse(c.de_fabrica)

    def test_el_catalogo_entero_va_y_vuelve(self):
        texto = P.catalogo().to_json()
        de_vuelta = CatalogoBombas.from_json(texto)
        self.assertEqual(len(de_vuelta.bombas), 63)
        self.assertEqual(
            [b.nombre for b in de_vuelta.bombas],
            [b.nombre for b in P.catalogo().bombas],
        )


class TestContraEpanet(unittest.TestCase):
    """Las 63, resueltas con el motor de verdad."""

    @classmethod
    def setUpClass(cls):
        from agroft_hidraulica.core import epanet as motor

        if not motor.detectar_motor().disponible:
            raise unittest.SkipTest("no hay motor EPANET instalado")
        cls.motor = motor

    def _red(self, curva, q_ls):
        from agroft_hidraulica.core.catalogo import Tuberia
        from agroft_hidraulica.core.red import (
            Nodo,
            ParametrosProyecto,
            Red,
            TipoNodo,
            TipoTramo,
            Tramo,
        )

        tubo = Tuberia(material="PVC", clase="C-10", nominal='4"', de_mm=110.0,
                       di_mm=99.4, pn_bar=10.0, c_hw=150.0, rug_mm=0.0015)
        red = Red(parametros=ParametrosProyecto())
        red.add_nodo(Nodo("POZO", TipoNodo.BOMBEO, 0, 0, 100.0, carga_fija=100.0))
        red.add_nodo(Nodo("SAL", TipoNodo.UNION, 10, 0, 100.0))
        red.add_nodo(
            Nodo("TOMA", TipoNodo.HIDRANTE, 200, 0, 100.0, demanda_m3s=q_ls / 1000.0)
        )
        bomba = Tramo("B1", TipoTramo.BOMBA, "POZO", "SAL", 0.0)
        bomba.bomba = curva
        red.add_tramo(bomba)
        red.add_tramo(Tramo("T1", TipoTramo.MATRIZ, "SAL", "TOMA", 200.0, tuberia=tubo))
        return red

    def test_las_sesenta_y_tres_se_resuelven(self):
        fallan = []
        for c in P.curvas():
            pts = c.ordenada()
            q_ls = pts[len(pts) // 2][0] * 1000.0
            res = self.motor.simular(self._red(c, q_ls))
            if not res.ok:
                fallan.append((c.nombre, res.mensajes[:1]))
        self.assertEqual(fallan, [], f"{len(fallan)} curvas rechazadas por EPANET")

    def test_la_altura_que_da_epanet_es_la_de_la_tabla(self):
        """Con la bomba en un punto tabulado, el motor tiene que dar esa altura.

        Comprueba de una vez la transcripción, la conversión de unidades y la
        reparación monótona: si la reparación moviera la curva de verdad, o si
        el caudal estuviera mal convertido, aquí se vería.
        """
        for nombre in ("F 32/160A", "F 50/200A", "F 65/250B", "F 100/250A"):
            c = P.catalogo().buscar(nombre)
            pts = c.ordenada()
            q_m3s, h_tabla = pts[len(pts) // 2]
            red = self._red(c, q_m3s * 1000.0)
            res = self.motor.simular(red)
            self.assertTrue(res.ok, f"{nombre}: {res.mensajes[:1]}")
            bomba = red.tramos["B1"]
            carga = red.nodos["SAL"].carga - red.nodos["POZO"].carga
            self.assertAlmostEqual(
                carga, h_tabla, delta=0.05,
                msg=f"{nombre}: EPANET da {carga:.3f} m y la tabla {h_tabla} m",
            )
            self.assertAlmostEqual(
                bomba.caudal_ls, q_m3s * 1000.0, delta=0.01, msg=nombre
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
