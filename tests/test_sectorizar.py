"""Partir un lote en sectores: la rejilla, el reparto y los retales.

    python3 tests/test_sectorizar.py

Lo que se puede comprobar sin QGIS es casi todo lo que puede salir mal:

* que el giro sea un giro de verdad —ida y vuelta, y sin cambiar distancias—,
  porque toda la rejilla se construye en el sistema de la línea dibujada;
* que «ocho sectores» den ocho tramos exactos y no siete ni nueve;
* que la rejilla no salga alargadísima cuando cabe hacerla cuadrada;
* y que la fusión de retales sea **reproducible**: el mismo lote tiene que dar
  siempre el mismo reparto, o el sectorizado no se puede defender ante nadie.

El recorte contra el lindero no está aquí: lo hace GEOS. Lo que sí está es todo
lo que se decide antes y después de recortar.
"""

from __future__ import annotations

import math
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import geometria as geo        # noqa: E402
from agroft_hidraulica.core import sectorizar as sec       # noqa: E402

#: Un lote de 400 x 200 m = 8 ha, con una esquina mordida.
LOTE = [(0.0, 0.0), (400.0, 0.0), (400.0, 200.0), (100.0, 200.0), (0.0, 120.0)]
CUADRADO = [(0.0, 0.0), (400.0, 0.0), (400.0, 200.0), (0.0, 200.0)]


class TestElSistemaDeLaLinea(unittest.TestCase):
    """Todo se construye girado; si el giro miente, miente la rejilla entera."""

    def test_ida_y_vuelta_devuelve_el_mismo_punto(self):
        origen, angulo = (12.0, -5.0), math.radians(37.0)
        for p in LOTE + [(1234.5, -987.6)]:
            ida = sec.a_local(p, origen, angulo)
            vuelta = sec.a_mapa(ida, origen, angulo)
            self.assertAlmostEqual(vuelta[0], p[0], places=9)
            self.assertAlmostEqual(vuelta[1], p[1], places=9)

    def test_el_giro_no_cambia_las_distancias(self):
        origen, angulo = (12.0, -5.0), math.radians(37.0)
        a, b = (0.0, 0.0), (300.0, 400.0)
        d = geo.distancia(a, b)
        la, lb = sec.a_local(a, origen, angulo), sec.a_local(b, origen, angulo)
        self.assertAlmostEqual(geo.distancia(la, lb), d, places=9)

    def test_la_linea_dibujada_queda_sobre_el_eje_u(self):
        """Es la definición del sistema: v = 0 a lo largo de la línea."""
        a, b = (10.0, 10.0), (110.0, 60.0)
        angulo = sec.angulo_de(a, b)
        for t in (0.0, 0.25, 1.0, 2.5):
            p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            u, v = sec.a_local(p, a, angulo)
            self.assertAlmostEqual(v, 0.0, places=9)
            self.assertAlmostEqual(u, t * geo.distancia(a, b), places=9)

    def test_el_marco_envuelve_el_lote(self):
        m = sec.marco_de(CUADRADO, (0.0, 0.0), 0.0)
        self.assertAlmostEqual(m.u_min, 0.0)
        self.assertAlmostEqual(m.u_max, 400.0)
        self.assertAlmostEqual(m.largo, 400.0)
        self.assertAlmostEqual(m.ancho, 200.0)

    def test_girado_cuarenta_y_cinco_grados_el_marco_crece(self):
        """Comprobación de bolsillo: la diagonal de un cuadrado es lado*raiz(2)."""
        lado = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
        m = sec.marco_de(lado, (0.0, 0.0), math.radians(45.0))
        self.assertAlmostEqual(m.largo, 100.0 * math.sqrt(2), places=6)
        self.assertAlmostEqual(m.ancho, 100.0 * math.sqrt(2), places=6)


class TestElAzimut(unittest.TestCase):
    """Lo que el usuario lee y puede teclear: grados desde el norte."""

    def test_el_norte_es_cero_y_el_este_noventa(self):
        self.assertAlmostEqual(sec.azimut_de((0.0, 0.0), (0.0, 10.0)), 0.0, places=9)
        self.assertAlmostEqual(sec.azimut_de((0.0, 0.0), (10.0, 0.0)), 90.0, places=9)
        self.assertAlmostEqual(sec.azimut_de((0.0, 0.0), (0.0, -10.0)), 180.0, places=9)
        self.assertAlmostEqual(sec.azimut_de((0.0, 0.0), (-10.0, 0.0)), 270.0, places=9)

    def test_ida_y_vuelta_entre_azimut_y_angulo(self):
        for az in (0.0, 17.3, 90.0, 123.4, 271.9, 359.5):
            ang = sec.angulo_desde_azimut(az)
            p = sec.punto_con_azimut((5.0, -3.0), az, 100.0)
            self.assertAlmostEqual(sec.azimut_de((5.0, -3.0), p) % 360.0, az % 360.0, places=6)
            self.assertAlmostEqual(sec.angulo_de((5.0, -3.0), p), ang, places=9)

    def test_el_punto_ajustado_conserva_la_distancia(self):
        """Ajustar el ángulo no puede alargar ni acortar el trazo."""
        origen = (10.0, 20.0)
        p = sec.punto_con_azimut(origen, 37.0, 250.0)
        self.assertAlmostEqual(geo.distancia(origen, p), 250.0, places=9)

    def test_el_ajuste_va_al_multiplo_mas_cercano(self):
        self.assertAlmostEqual(sec.ajustar_azimut(37.0, 15.0), 30.0)
        self.assertAlmostEqual(sec.ajustar_azimut(38.0, 15.0), 45.0)
        self.assertAlmostEqual(sec.ajustar_azimut(359.0, 15.0), 0.0)
        self.assertAlmostEqual(sec.ajustar_azimut(-1.0, 15.0), 0.0)

    def test_con_paso_cero_no_se_ajusta_nada(self):
        self.assertAlmostEqual(sec.ajustar_azimut(37.3, 0.0), 37.3)

    def test_el_ajuste_nunca_mueve_mas_de_medio_paso(self):
        for az in range(0, 360):
            desvio = abs(sec.ajustar_azimut(float(az), 15.0) - az)
            self.assertLessEqual(min(desvio, 360.0 - desvio), 7.5 + 1e-9, az)


class TestLaLineaCorregidaAMano(unittest.TestCase):
    """El azimut se puede teclear; el arranque no se mueve."""

    def test_conserva_el_arranque_y_el_largo(self):
        coords = [(10.0, 20.0), (110.0, 25.0)]
        largo = geo.distancia(*coords)
        nueva = sec.linea_con_azimut(coords, 37.0)
        self.assertEqual(nueva[0], coords[0])
        self.assertAlmostEqual(geo.distancia(*nueva), largo, places=9)

    def test_la_direccion_es_la_que_se_pidio(self):
        nueva = sec.linea_con_azimut([(0.0, 0.0), (100.0, 3.0)], 137.5)
        self.assertAlmostEqual(sec.azimut_de(nueva[0], nueva[1]), 137.5, places=6)

    def test_un_trazo_degenerado_no_revienta(self):
        self.assertEqual(sec.linea_con_azimut([(1.0, 2.0)], 30.0), [(1.0, 2.0)])
        nueva = sec.linea_con_azimut([(1.0, 2.0), (1.0, 2.0)], 30.0)
        self.assertAlmostEqual(geo.distancia(nueva[0], nueva[1]), 1.0, places=9)


class TestDondeCaenLosCortes(unittest.TestCase):
    def test_ocho_sectores_son_ocho_tramos_exactos(self):
        cortes = sec.cortes_repartidos(0.0, 400.0, 8)
        self.assertEqual(len(cortes), 9)
        self.assertAlmostEqual(cortes[0], 0.0)
        self.assertAlmostEqual(cortes[-1], 400.0)
        anchos = [b - a for a, b in zip(cortes, cortes[1:])]
        for w in anchos:
            self.assertAlmostEqual(w, 50.0, places=9)

    def test_por_separacion_la_linea_dibujada_es_un_corte(self):
        """Si el usuario pone la línea en el camino, el camino queda de borde."""
        cortes = sec.cortes_por_paso(-130.0, 260.0, 100.0, anclaje=0.0)
        self.assertIn(0.0, [round(c, 9) for c in cortes])
        self.assertLessEqual(cortes[0], -130.0)
        self.assertGreaterEqual(cortes[-1], 260.0)

    def test_por_separacion_los_cortes_cubren_todo_el_marco(self):
        cortes = sec.cortes_por_paso(3.0, 517.0, 120.0)
        self.assertLessEqual(cortes[0], 3.0)
        self.assertGreaterEqual(cortes[-1], 517.0)
        for a, b in zip(cortes, cortes[1:]):
            self.assertAlmostEqual(b - a, 120.0, places=9)

    def test_un_paso_absurdo_no_cuelga_el_programa(self):
        self.assertEqual(sec.cortes_por_paso(0.0, 100.0, 0.0), [0.0, 100.0])


class TestElRepartoDeLaRejilla(unittest.TestCase):
    """Se pide la superficie del sector, no un número de celdas.

    El reparto se busca directamente sobre esa superficie. Iterar «cuántas
    celdas» hasta acertar el área NO converge con una rejilla de números
    enteros: oscila entre 8x5, 7x6 y 13x3 y devuelve la que toque al agotar las
    vueltas. Preguntar por el área acierta a la primera.
    """

    #: El marco de referencia de casi todas: 400 x 200 = 8 ha.
    LARGO, ANCHO = 400.0, 200.0

    def para(self, cuantos, largo=None, ancho=None, **kw):
        """El reparto que corresponde a partir el marco en `cuantos` sectores."""
        largo = self.LARGO if largo is None else largo
        ancho = self.ANCHO if ancho is None else ancho
        return sec.reparto_de_rejilla(largo * ancho / cuantos, largo, ancho, **kw)

    def test_prefiere_sectores_cuadrados(self):
        nu, nv = self.para(12)
        self.assertEqual(nu * nv, 12)
        lado_u, lado_v = self.LARGO / nu, self.ANCHO / nv
        self.assertLess(max(lado_u, lado_v) / min(lado_u, lado_v), 2.0)

    def test_el_empate_lo_gana_el_lateral_mas_corto(self):
        """4x3 y 6x2 dan celdas igual de cuadradas; se elige por hidráulica.

        La línea de referencia marca la dirección de los laterales, así que más
        columnas significa laterales más cortos, y un lateral más corto reparte
        la presión mejor. Sin esta regla lo decidía el último bit de un
        logaritmo: reproducible, pero por ninguna razón.
        """
        self.assertEqual(self.para(12), (6, 2))

    def test_en_un_lote_cuadrado_reparte_parejo(self):
        self.assertEqual(self.para(9, largo=300.0, ancho=300.0), (3, 3))

    def test_el_numero_pedido_se_respeta_cuando_la_forma_lo_permite(self):
        """Ocho en un lote de 400x200 son 4x2: ocho, y sectores de 100x100."""
        for n in (1, 2, 4, 6, 8, 9, 12, 16, 20, 24):
            nu, nv = self.para(n)
            self.assertEqual(nu * nv, n, f"con {n} salieron {nu * nv}")

    def test_un_numero_casi_primo_cede_ante_la_forma(self):
        """Siete solo se factoriza como 7x1: eso son tiras, y las tiras no valen.

        Es el cambio de contrato de la 0.14.2, y va escrito aquí porque una
        versión anterior prometía lo contrario. Respetar el número a toda costa
        producía sectores de veinte metros de ancho en cuanto la cuenta caía en
        un número sin divisores cómodos. Un 5 % de diferencia en la cuenta se
        absorbe en los turnos; una tira de veinte metros no se riega.
        """
        self.assertEqual(self.para(7), (4, 2))

    def test_el_caso_que_lo_destapo_ya_no_da_un_peine(self):
        """69 ha de marco en sectores de 1.5 son 46 celdas, y 46 es 2x23.

        Con el reparto exacto salían 23x2: sectores de 50 x 300 m. Sobre la
        ortofoto se veía un peine, no una cuadrícula.
        """
        nu, nv = sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0)
        lado_u, lado_v = 1150.0 / nu, 600.0 / nv
        self.assertLessEqual(max(lado_u, lado_v) / min(lado_u, lado_v), sec.RELACION_MAX)
        self.assertGreater(min(lado_u, lado_v), 100.0, "sigue saliendo una tira")

    def test_nunca_salen_tiras_en_un_marco_razonable(self):
        """La invariante que de verdad importa sobre el plano."""
        for largo, ancho in ((400.0, 200.0), (1150.0, 600.0), (900.0, 850.0), (2000.0, 900.0)):
            for cuantos in list(range(1, 60)) + [46.3, 101.7, 233.0]:
                nu, nv = self.para(cuantos, largo, ancho)
                lado_u, lado_v = largo / nu, ancho / nv
                relacion = max(lado_u, lado_v) / min(lado_u, lado_v)
                self.assertLessEqual(
                    relacion, sec.RELACION_MAX + 1e-9,
                    f"{cuantos} sectores en {largo}x{ancho} dio {nu}x{nv}",
                )

    def test_la_superficie_no_se_va_lejos_de_la_pedida(self):
        """Ceder en la forma no puede ser excusa para cualquier tamaño."""
        for cuantos in range(4, 60):
            objetivo = 1150.0 * 600.0 / cuantos
            nu, nv = self.para(cuantos, 1150.0, 600.0)
            salida = (1150.0 / nu) * (600.0 / nv)
            self.assertLessEqual(
                abs(salida - objetivo) / objetivo, 0.30,
                f"pedidas {objetivo:.0f} m2 y salieron {salida:.0f}",
            )

    def test_uno_es_uno(self):
        self.assertEqual(self.para(1), (1, 1))

    def test_en_un_marco_mas_alargado_que_el_limite_se_hace_lo_que_se_puede(self):
        """Un lote de 2000x100 no admite ningún sector dentro de 1:2.5."""
        nu, nv = self.para(3, largo=2000.0, ancho=100.0)
        self.assertGreaterEqual(nu, 1)
        self.assertGreaterEqual(nv, 1)


class TestElRepartoConCalles(unittest.TestCase):
    """Con calles, lo que tiene que medir lo pedido es el sector SEMBRADO."""

    def test_la_calle_se_descuenta_al_elegir_el_reparto(self):
        """El sembrado mide lo pedido, con calles estrechas y con calles anchas.

        Con calles de 8 m, buscar el reparto sin descontarlas se queda a un 5 %
        y casi cuela; con calles de 20 o de 30 el error se va al 18 %, que sobre
        el plano son sectores de 1.2 ha donde se pidieron 1.5. Por eso la prueba
        recorre varios anchos: uno solo, y estrecho, dejaría pasar el fallo.
        """
        objetivo = 15_000.0
        for resta_u, resta_v in ((0.0, 0.0), (8.0, 8.0), (20.0, 20.0), (30.0, 10.0)):
            nu, nv = sec.reparto_de_rejilla(objetivo, 1150.0, 600.0, resta_u, resta_v)
            neto = (1150.0 / nu - resta_u) * (600.0 / nv - resta_v)
            self.assertLessEqual(
                abs(neto - objetivo) / objetivo, 0.04,
                f"con calles de {resta_u}/{resta_v} el sembrado sale {neto:.0f} m2",
            )

    def test_la_forma_se_juzga_sobre_el_sembrado(self):
        """88x200 en bruto parece pasable; 80x192 de sembrado ya no lo es."""
        nu, nv = sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0, 8.0, 8.0)
        neto_u, neto_v = 1150.0 / nu - 8.0, 600.0 / nv - 8.0
        self.assertLessEqual(max(neto_u, neto_v) / min(neto_u, neto_v), sec.RELACION_MAX)

    def test_con_calles_hacen_falta_celdas_mas_grandes(self):
        """La celda bruta crece justo lo que se lleva la calle."""
        sin = sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0)
        con = sec.reparto_de_rejilla(15_000.0, 1150.0, 600.0, 10.0, 10.0)
        bruta_sin = (1150.0 / sin[0]) * (600.0 / sin[1])
        bruta_con = (1150.0 / con[0]) * (600.0 / con[1])
        self.assertGreater(bruta_con, bruta_sin)

    def test_una_calle_mas_ancha_que_el_sector_no_cuelga_la_busqueda(self):
        nu, nv = sec.reparto_de_rejilla(1_000.0, 400.0, 200.0, 300.0, 300.0)
        self.assertGreaterEqual(nu, 1)
        self.assertGreaterEqual(nv, 1)


class TestConstruirLaRejilla(unittest.TestCase):
    def opciones(self, **kw):
        base = dict(criterio=sec.POR_NUMERO, modo=sec.REJILLA, numero=8)
        base.update(kw)
        return sec.Opciones(**base)

    def test_las_celdas_cubren_el_marco_sin_solaparse(self):
        r = sec.construir(CUADRADO, (0.0, 0.0), 0.0, self.opciones())
        self.assertEqual(len(r.celdas), r.columnas * r.filas)
        suma = sum(geo.area_poligono(c) for c in r.celdas.values())
        self.assertAlmostEqual(suma, 400.0 * 200.0, places=4)

    def test_cada_celda_es_un_rectangulo_del_mismo_tamano(self):
        r = sec.construir(CUADRADO, (0.0, 0.0), 0.0, self.opciones(numero=8))
        areas = [round(geo.area_poligono(c), 6) for c in r.celdas.values()]
        self.assertEqual(len(set(areas)), 1, "la rejilla regular no es regular")

    def test_franjas_paralelas_no_cortan_a_lo_largo(self):
        r = sec.construir(
            CUADRADO, (0.0, 0.0), 0.0, self.opciones(modo=sec.FRANJAS_PARALELAS, numero=5)
        )
        self.assertEqual(r.columnas, 1)
        self.assertEqual(r.filas, 5)

    def test_franjas_perpendiculares_cortan_al_reves(self):
        r = sec.construir(
            CUADRADO, (0.0, 0.0), 0.0,
            self.opciones(modo=sec.FRANJAS_PERPENDICULARES, numero=5),
        )
        self.assertEqual(r.columnas, 5)
        self.assertEqual(r.filas, 1)

    def test_la_rejilla_gira_con_la_linea(self):
        """Girando el lote y la línea lo mismo, las celdas giran igual."""
        angulo = math.radians(30.0)
        recto = sec.construir(CUADRADO, (0.0, 0.0), 0.0, self.opciones())
        girado_lote = [sec.a_mapa(p, (0.0, 0.0), angulo) for p in CUADRADO]
        girado = sec.construir(girado_lote, (0.0, 0.0), angulo, self.opciones())
        self.assertEqual(sorted(recto.celdas), sorted(girado.celdas))
        for clave, celda in recto.celdas.items():
            for p, q in zip(celda, girado.celdas[clave]):
                esperado = sec.a_mapa(p, (0.0, 0.0), angulo)
                self.assertAlmostEqual(q[0], esperado[0], places=6)
                self.assertAlmostEqual(q[1], esperado[1], places=6)

    #: Un rombo inscrito en un marco de 400x200: llena exactamente la mitad.
    #: Es el caso que destapó el fallo, con la cuenta redonda para poder verla.
    ROMBO = [(200.0, 0.0), (400.0, 100.0), (200.0, 200.0), (0.0, 100.0)]

    def test_por_superficie_la_celda_mide_lo_que_se_pidio(self):
        """La superficie pedida es la del SECTOR, no el promedio del lote.

        Con el rombo llenando media caja, la versión anterior partía el marco en
        «área del lote / superficie pedida» celdas, y cada celda salía al doble
        de lo pedido: sobre el plano se leían 2 ha donde se habían pedido 1. Para
        dimensionar un hidrante ese error va por exceso, que es el peligroso.
        """
        area = geo.area_poligono(self.ROMBO)
        self.assertAlmostEqual(area, 400.0 * 200.0 / 2, places=6)
        r = sec.construir(
            self.ROMBO, (0.0, 0.0), 0.0,
            self.opciones(criterio=sec.POR_SUPERFICIE, superficie_ha=1.0),
            area_lote=area,
        )
        celda = geo.area_poligono(next(iter(r.celdas.values())))
        self.assertAlmostEqual(celda / 10_000.0, 1.0, delta=0.15)
        self.assertLess(celda / 10_000.0, 1.5, "la celda volvió a salir al doble")

    def test_por_numero_la_celda_es_el_lote_entre_los_sectores(self):
        """«Ocho sectores» de un lote de 4 ha son sectores de 0.5 ha."""
        area = geo.area_poligono(self.ROMBO)
        r = sec.construir(
            self.ROMBO, (0.0, 0.0), 0.0, self.opciones(numero=8), area_lote=area,
        )
        celda = geo.area_poligono(next(iter(r.celdas.values())))
        self.assertAlmostEqual(celda, area / 8, delta=area / 8 * 0.25)

    def test_en_un_lote_que_llena_su_marco_no_cambia_nada(self):
        """La corrección no puede mover el caso que ya estaba bien."""
        r = sec.construir(
            CUADRADO, (0.0, 0.0), 0.0, self.opciones(numero=8),
            area_lote=geo.area_poligono(CUADRADO),
        )
        self.assertEqual(len(r.celdas), 8)
        self.assertAlmostEqual(
            geo.area_poligono(next(iter(r.celdas.values()))), 400.0 * 200.0 / 8, places=6
        )

    def test_por_superficie_sale_el_numero_que_toca(self):
        """8 ha en sectores de 2 ha son cuatro sectores."""
        r = sec.construir(
            CUADRADO, (0.0, 0.0), 0.0,
            self.opciones(criterio=sec.POR_SUPERFICIE, superficie_ha=2.0),
        )
        self.assertEqual(r.columnas * r.filas, 4)

    def test_una_separacion_absurda_se_rechaza_con_su_motivo(self):
        r = sec.construir(
            CUADRADO, (0.0, 0.0), 0.0,
            self.opciones(criterio=sec.POR_SEPARACION, separacion_u=1.0, separacion_v=1.0),
        )
        self.assertEqual(r.celdas, {})
        self.assertTrue(any("celdas" in a for a in r.avisos), r.avisos)

    def test_un_lote_degenerado_no_revienta(self):
        r = sec.construir([(0.0, 0.0), (1.0, 0.0)], (0.0, 0.0), 0.0, self.opciones())
        self.assertEqual(r.celdas, {})
        self.assertTrue(r.avisos)


class TestLasCallesDeLaRejilla(unittest.TestCase):
    """El corredor que se descuenta, y que después se puede medir."""

    def opciones(self, **kw):
        base = dict(criterio=sec.POR_NUMERO, modo=sec.REJILLA, numero=12)
        base.update(kw)
        return sec.Opciones(**base)

    def rejilla(self, **kw):
        return sec.construir(
            CUADRADO, (0.0, 0.0), 0.0, self.opciones(**kw),
            area_lote=geo.area_poligono(CUADRADO),
        )

    def test_sin_calles_no_hay_corredores(self):
        self.assertEqual(self.rejilla().calles, [])

    def test_hay_una_calle_por_corte_interior_y_ninguna_en_el_borde(self):
        """El borde del marco no es una calle: es el lindero."""
        r = self.rejilla(calle_paralela=6.0, calle_perpendicular=6.0)
        self.assertEqual(
            sum(1 for c in r.calles if not c.paralela), r.columnas - 1
        )
        self.assertEqual(sum(1 for c in r.calles if c.paralela), r.filas - 1)

    def test_la_calle_mide_el_ancho_que_se_pidio(self):
        r = self.rejilla(calle_paralela=8.0, calle_perpendicular=5.0)
        for calle in r.calles:
            ancho = 8.0 if calle.paralela else 5.0
            self.assertAlmostEqual(calle.ancho, ancho)
            # el rectángulo tiene que medir ancho x largo del marco
            area = geo.area_poligono(calle.anillo)
            largo = 400.0 if calle.paralela else 200.0
            self.assertAlmostEqual(area, ancho * largo, places=6)

    def test_los_sectores_se_encogen_media_calle_por_cada_lado_interior(self):
        r = self.rejilla(calle_paralela=10.0, calle_perpendicular=10.0)
        interiores = [
            c for (i, j), c in r.celdas.items()
            if 0 < i < r.columnas - 1 and 0 < j < r.filas - 1
        ]
        if interiores:
            area = geo.area_poligono(interiores[0])
            esperada = (r.paso_u - 10.0) * (r.paso_v - 10.0)
            self.assertAlmostEqual(area, esperada, places=6)

    def test_el_sector_del_borde_no_pierde_por_el_lado_de_fuera(self):
        r = self.rejilla(calle_paralela=10.0, calle_perpendicular=10.0)
        esquina = r.celdas.get((0, 0))
        self.assertIsNotNone(esquina)
        esperada = (r.paso_u - 5.0) * (r.paso_v - 5.0)
        self.assertAlmostEqual(geo.area_poligono(esquina), esperada, places=6)

    def test_las_calles_giran_con_la_linea(self):
        angulo = math.radians(25.0)
        girado = [sec.a_mapa(p, (0.0, 0.0), angulo) for p in CUADRADO]
        r = sec.construir(
            girado, (0.0, 0.0), angulo, self.opciones(calle_paralela=6.0),
            area_lote=geo.area_poligono(girado),
        )
        for calle in r.calles:
            self.assertAlmostEqual(
                geo.area_poligono(calle.anillo), 6.0 * 400.0, places=4
            )

    def test_una_calle_que_se_come_el_sector_lo_dice(self):
        r = sec.construir(
            CUADRADO, (0.0, 0.0), 0.0,
            self.opciones(numero=200, calle_paralela=80.0, calle_perpendicular=80.0),
            area_lote=geo.area_poligono(CUADRADO),
        )
        self.assertTrue(r.avisos or r.celdas, "ni sectores ni explicación")

    def test_un_ancho_negativo_se_rechaza(self):
        self.assertTrue(sec.Opciones(calle_paralela=-1.0).problemas())


class TestLosRetales(unittest.TestCase):
    """La parte con criterio: qué recorte se une a qué sector."""

    def test_el_sector_lleno_es_el_mayor(self):
        """Recortar solo quita superficie: la mayor es la que el lindero no tocó."""
        areas = {(0, 0): 100.0, (1, 0): 100.0, (2, 0): 100.0, (3, 0): 5.0}
        self.assertAlmostEqual(sec.sector_lleno(areas), 100.0)

    def test_un_retal_se_va_con_la_vecina_que_queda_menor(self):
        """0.90.2: la que queda menor, no la mayor: así se igualan los tamaños."""
        areas = {(0, 0): 1000.0, (1, 0): 40.0, (2, 0): 600.0}
        plan = sec.plan_de_fusion(areas, 0.25)
        self.assertEqual(plan, {(1, 0): (2, 0)})

    def test_ninguna_pasa_de_la_entera_mas_el_tope(self):
        """El error de la 0.90.1: con la fusión al 50 % una subunidad salía un 40 %
        mayor que la entera."""
        areas = {(0, 0): 1000.0, (1, 0): 400.0, (2, 0): 1000.0}
        plan = sec.plan_de_fusion(areas, 0.5, tope=0.15)
        self.assertEqual(plan, {})
        self.assertEqual(sec.retales_sueltos(areas, plan, 0.5), [(1, 0)])
        for grupo, miembros in sec.agrupar(areas, plan).items():
            self.assertLessEqual(sum(areas[m] for m in miembros), 1150.0)

    def test_con_tope_mayor_si_se_funde(self):
        areas = {(0, 0): 1000.0, (1, 0): 400.0, (2, 0): 1000.0}
        plan = sec.plan_de_fusion(areas, 0.5, tope=0.5)
        self.assertEqual(plan, {(1, 0): (0, 0)})
        self.assertEqual(sec.retales_sueltos(areas, plan, 0.5), [])

    def test_el_tope_se_mide_sobre_lo_ya_unido(self):
        """Dos retales no pueden caer en la misma vecina si juntos pasan del tope."""
        areas = {(0, 0): 100.0, (1, 0): 1000.0, (2, 0): 100.0}
        plan = sec.plan_de_fusion(areas, 0.25, tope=0.15)
        self.assertEqual(len(plan), 1)
        self.assertEqual(len(sec.retales_sueltos(areas, plan, 0.25)), 1)

    def test_nunca_se_va_con_otro_retal_habiendo_un_vecino_sano(self):
        """Sale solo de elegir la mayor: un retal no puede superar a un sano."""
        areas = {(0, 0): 30.0, (1, 0): 20.0, (2, 0): 900.0}
        plan = sec.plan_de_fusion(areas, 0.25)
        self.assertEqual(plan[(1, 0)], (2, 0))
        self.assertEqual(plan[(0, 0)], (2, 0))

    def test_dos_retales_seguidos_acaban_en_el_mismo_sector_bueno(self):
        areas = {(0, 0): 10.0, (1, 0): 12.0, (2, 0): 900.0, (3, 0): 900.0}
        plan = sec.plan_de_fusion(areas, 0.25)
        self.assertEqual(plan[(0, 0)], (2, 0))
        self.assertEqual(plan[(1, 0)], (2, 0))

    def test_lo_que_no_es_retal_no_se_toca(self):
        areas = {(i, 0): 500.0 for i in range(4)}
        self.assertEqual(sec.plan_de_fusion(areas, 0.25), {})

    def test_si_todo_es_igual_no_hay_retales(self):
        """El umbral es relativo al mayor, así que el mayor nunca es retal."""
        areas = {(i, 0): 1.0 for i in range(4)}
        self.assertEqual(sec.plan_de_fusion(areas, 0.25), {})

    def test_con_fraccion_cero_no_se_funde_nada(self):
        areas = {(0, 0): 1000.0, (1, 0): 1.0}
        self.assertEqual(sec.plan_de_fusion(areas, 0.0), {})

    def test_el_reparto_es_el_mismo_pase_lo_que_pase_con_el_orden(self):
        """Un sectorizado que cambie al repetirlo no se puede defender."""
        base = {(0, 0): 900.0, (1, 0): 20.0, (0, 1): 880.0, (1, 1): 30.0, (2, 0): 910.0}
        primero = sec.plan_de_fusion(base, 0.25)
        for _ in range(20):
            revuelto = dict(sorted(base.items(), key=lambda kv: (-kv[1], kv[0])))
            self.assertEqual(sec.plan_de_fusion(revuelto, 0.25), primero)

    def test_no_se_pierde_ni_se_duplica_ninguna_celda(self):
        areas = {(0, 0): 900.0, (1, 0): 20.0, (2, 0): 880.0, (3, 0): 15.0}
        plan = sec.plan_de_fusion(areas, 0.25)
        grupos = sec.agrupar(areas, plan)
        vistas = [c for miembros in grupos.values() for c in miembros]
        self.assertEqual(sorted(vistas), sorted(areas))
        self.assertEqual(len(vistas), len(set(vistas)))

    def test_las_celdas_vacias_no_entran_en_ningun_grupo(self):
        """Una celda que el lindero deja fuera no es un sector de cero hectáreas."""
        areas = {(0, 0): 900.0, (1, 0): 0.0}
        grupos = sec.agrupar(areas, sec.plan_de_fusion(areas, 0.25))
        self.assertEqual(sorted(grupos), [(0, 0)])

    def test_una_cadena_circular_no_cuelga(self):
        """Defensa contra un plan imposible: A->B y B->A."""
        resuelto = sec._resolver_cadenas({(0, 0): (1, 0), (1, 0): (0, 0)})
        self.assertLessEqual(len(resuelto), 1)


class TestElOrdenDeLosNombres(unittest.TestCase):
    def test_se_numera_por_filas_y_luego_a_lo_largo_de_la_linea(self):
        celdas = [(1, 1), (0, 0), (1, 0), (0, 1)]
        self.assertEqual(sec.orden_de_lectura(celdas), [(0, 0), (1, 0), (0, 1), (1, 1)])


class TestLasOpciones(unittest.TestCase):
    def test_las_opciones_de_fabrica_valen(self):
        self.assertEqual(sec.Opciones().problemas(), [])

    def test_un_numero_de_sectores_imposible_se_dice(self):
        self.assertTrue(sec.Opciones(numero=0).problemas())

    def test_una_superficie_negativa_se_dice(self):
        malas = sec.Opciones(criterio=sec.POR_SUPERFICIE, superficie_ha=-1.0)
        self.assertTrue(malas.problemas())

    def test_una_separacion_cero_se_dice(self):
        malas = sec.Opciones(criterio=sec.POR_SEPARACION, separacion_u=0.0)
        self.assertTrue(malas.problemas())


if __name__ == "__main__":
    unittest.main(verbosity=2)
