"""Turnos de riego por sectores.

Núcleo puro: no hace falta QGIS.

    python3 tests/test_turnos.py

Tres bloques. El reparto se comprueba contra propiedades que un reparto
correcto cumple siempre —ningún turno se pasa del caudal, no se pierde ni se
duplica un sector, el número de turnos no baja de la cota teórica— y no contra
la lista concreta que devuelve hoy, que cambiaría con cualquier mejora del
equilibrado sin que nada esté mal. El horario, contra relojes calculados a
mano. El recorte de la red, contra topologías dibujadas a propósito para que
la regla ingenua —«lo que cae dentro del polígono»— dé mal.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import turnos as T                # noqa: E402
from agroft_hidraulica.core.catalogo import Emisor, Tuberia   # noqa: E402
from agroft_hidraulica.core.red import (                      # noqa: E402
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)


def sector(id_, q, t=2.0, area=1.0, nombre=""):
    return T.SectorRiego(
        id=id_, nombre=nombre or id_, caudal_ls=q, tiempo_h=t, area_ha=area
    )


# ---------------------------------------------------------------------------
# Reparto
# ---------------------------------------------------------------------------


class TestCotaDeTurnos(unittest.TestCase):
    """`turnos_minimos` es una cota inferior: ningún reparto puede bajar de ahí."""

    def test_por_caudal_total(self):
        # 30 L/s en turnos de 10 -> tres turnos como mínimo
        self.assertEqual(T.turnos_minimos([10.0, 10.0, 10.0], 10.0), 3)

    def test_no_redondea_por_coma_flotante(self):
        """Tres de 3.3333 suman 9.9999 y caben en 10: la cota es 1, no 2.

        Con `ceil(9.999999/10)` sin holgura, un total que en decimal exacto
        cabría justo daría un turno de más.
        """
        tercio = 10.0 / 3.0
        self.assertEqual(T.turnos_minimos([tercio] * 3, 10.0), 1)

    def test_un_sector_que_no_cabe_pide_su_turno(self):
        """Dos de 15 con 10 disponibles son dos turnos, no tres.

        Dividir 30 entre 10 daría tres, pero juntarlos no es una opción: cada
        uno se lleva su turno y el sobrante no lo rellena nadie. La cota tiene
        que apartar los sectores grandes antes de dividir.
        """
        self.assertEqual(T.turnos_minimos([15.0, 15.0], 10.0), 2)

    def test_grande_y_pequenos_suman_las_dos_cotas(self):
        # el de 15 va solo; 6+6+6 = 18 en turnos de 10 son otros dos
        self.assertEqual(T.turnos_minimos([15.0, 6.0, 6.0, 6.0], 10.0), 3)

    def test_sin_caudal_maximo_no_hay_cota(self):
        self.assertEqual(T.turnos_minimos([100.0, 100.0], 0.0), 1)


class TestReparto(unittest.TestCase):
    def _propiedades(self, sectores, reparto, caudal_max):
        """Lo que todo reparto válido cumple, sea cual sea el algoritmo."""
        ids = sorted(s.id for s in sectores)
        colocados = sorted(s for grupo in reparto for s in grupo)
        self.assertEqual(colocados, ids, "se perdió o se duplicó algún sector")
        self.assertTrue(all(grupo for grupo in reparto), "quedó un turno vacío")
        if caudal_max > 0:
            q = {s.id: s.caudal_ls for s in sectores}
            cabe = all(s.caudal_ls <= caudal_max for s in sectores)
            if cabe:
                for grupo in reparto:
                    carga = sum(q[s] for s in grupo)
                    self.assertLessEqual(
                        carga, caudal_max + 1e-6, f"el turno {grupo} se pasa"
                    )

    def test_caso_que_cabe_justo(self):
        """Seis de 5 L/s con 10 disponibles: tres turnos de dos, sin desperdicio."""
        sectores = [sector(f"S{i}", 5.0) for i in range(1, 7)]
        reparto = T.repartir(sectores, caudal_max=10.0)
        self._propiedades(sectores, reparto, 10.0)
        self.assertEqual(len(reparto), 3)
        for grupo in reparto:
            self.assertEqual(len(grupo), 2)

    def test_no_usa_mas_turnos_que_la_cota_cuando_la_cota_basta(self):
        """El reparto es bueno, no solo válido: aquí el óptimo es alcanzable.

        4+4+3+3+3+3 = 20 con capacidad 10 -> 2 turnos (4+3+3 y 4+3+3). Un
        primer ajuste sin equilibrado daría 4+4 / 3+3+3 / 3, que son tres.
        """
        caudales = [4.0, 4.0, 3.0, 3.0, 3.0, 3.0]
        sectores = [sector(f"S{i}", q) for i, q in enumerate(caudales, 1)]
        reparto = T.repartir(sectores, caudal_max=10.0)
        self._propiedades(sectores, reparto, 10.0)
        self.assertEqual(len(reparto), T.turnos_minimos(caudales, 10.0))

    def test_sector_mas_grande_que_el_caudal_va_solo(self):
        sectores = [sector("GRANDE", 25.0), sector("A", 4.0), sector("B", 4.0)]
        reparto = T.repartir(sectores, caudal_max=10.0)
        self._propiedades(sectores, reparto, 10.0)
        grande = [g for g in reparto if "GRANDE" in g]
        self.assertEqual(len(grande), 1)
        self.assertEqual(grande[0], ["GRANDE"], "arrastró a otro sector consigo")

    def test_numero_fijo_de_turnos_equilibra(self):
        """Con N fijo no hay tope de caudal: lo que se pide es que se parezcan."""
        caudales = [9.0, 7.0, 5.0, 5.0, 4.0, 2.0]   # suman 32 -> 8 por turno
        sectores = [sector(f"S{i}", q) for i, q in enumerate(caudales, 1)]
        reparto = T.repartir(sectores, turnos_fijos=4)
        self._propiedades(sectores, reparto, 0.0)
        self.assertEqual(len(reparto), 4)
        cargas = [sum(s.caudal_ls for s in sectores if s.id in g) for g in reparto]
        self.assertAlmostEqual(max(cargas), 9.0, places=6)
        self.assertGreaterEqual(min(cargas), 7.0)

    def test_el_equilibrado_baja_el_pico(self):
        """Sin equilibrado el primer ajuste deja un turno muy por encima.

        9,7,5,5,4,2 en cuatro bolsas por primer ajuste decreciente da
        9 / 7+2 / 5+4 / 5 -> pico 9 con un turno de 5. El equilibrado tiene
        que dejar el peor turno lo más bajo que permita el mayor sector.
        """
        caudales = [9.0, 7.0, 5.0, 5.0, 4.0, 2.0]
        sectores = [sector(f"S{i}", q) for i, q in enumerate(caudales, 1)]
        reparto = T.repartir(sectores, turnos_fijos=4)
        cargas = [sum(s.caudal_ls for s in sectores if s.id in g) for g in reparto]
        # 32 en 4 turnos son 8 de media; con un sector de 9 el pico no baja de 9
        self.assertLessEqual(max(cargas), 9.0 + 1e-9)
        self.assertLessEqual(max(cargas) - min(cargas), 2.0 + 1e-9)

    def test_es_reproducible(self):
        """Mismos datos, mismo reparto: un proyecto tiene que poder revisarse."""
        caudales = [6.3, 2.1, 4.4, 4.4, 1.2, 8.8, 3.0, 5.5]
        a = [sector(f"S{i}", q) for i, q in enumerate(caudales, 1)]
        b = [sector(f"S{i}", q) for i, q in enumerate(caudales, 1)]
        self.assertEqual(T.repartir(a, 10.0), T.repartir(b, 10.0))

    def test_no_depende_del_orden_de_entrada(self):
        """Renombrar el orden de la capa no puede cambiar el proyecto."""
        caudales = [6.0, 2.0, 4.0, 4.0, 1.0, 8.0, 3.0, 5.0]
        directo = [sector(f"S{i}", q) for i, q in enumerate(caudales, 1)]
        revuelto = list(reversed(directo))
        self.assertEqual(T.repartir(directo, 10.0), T.repartir(revuelto, 10.0))

    def test_un_solo_sector(self):
        reparto = T.repartir([sector("S1", 3.0)], caudal_max=10.0)
        self.assertEqual(reparto, [["S1"]])

    def test_sin_sectores(self):
        self.assertEqual(T.repartir([], caudal_max=10.0), [])

    def test_sectores_sin_caudal_no_multiplican_turnos(self):
        """Un sector dibujado y todavía sin emisores no obliga a otro turno."""
        sectores = [sector("A", 5.0), sector("B", 5.0), sector("VACIO", 0.0)]
        reparto = T.repartir(sectores, caudal_max=10.0)
        self._propiedades(sectores, reparto, 10.0)
        self.assertEqual(len(reparto), 1)


# ---------------------------------------------------------------------------
# Horario
# ---------------------------------------------------------------------------


class TestObjetivo(unittest.TestCase):
    """Cuántos turnos dar según lo que se busque."""

    def setUp(self):
        self.seis = [sector(f"S{i}", 5.0, t=3.0) for i in range(1, 7)]

    def test_por_caudal_es_lo_de_siempre(self):
        self.assertEqual(T.elegir_turnos(self.seis, T.OBJETIVO_CAUDAL, caudal_max=10.0), (0, []))

    def test_menor_caudal_llena_la_jornada(self):
        # 3 h por turno en 20 h: caben 6 turnos, uno por sector, 5 L/s
        n, textos = T.elegir_turnos(self.seis, T.OBJETIVO_MENOR_CAUDAL, caudal_max=10.0,
                                    jornada=20.0)
        self.assertEqual(n, 6)
        self.assertIn("5.00 L/s", textos[0])
        # en 12 h caben 4 turnos, pero con 4 la punta sigue en 10 L/s (dos turnos
        # de dos sectores): a igual punta, menos turnos, que riegan menos horas
        n, _t = T.elegir_turnos(self.seis, T.OBJETIVO_MENOR_CAUDAL, caudal_max=10.0,
                                jornada=12.0)
        self.assertEqual(n, 3)

    def test_aviso_de_bomba_lejana_por_rendimiento_perdido(self):
        from agroft_hidraulica.core.bomba import CurvaBomba

        # curva plana cerca del mejor punto: alejarse en caudal cuesta poco
        plana = CurvaBomba(puntos=[(0.0, 40.0), (0.010, 35.0), (0.030, 20.0)],
                           rendimientos=[(0.005, 0.70), (0.013, 0.72), (0.025, 0.70)])
        n, textos = T.elegir_turnos(self.seis, T.OBJETIVO_BOMBA, plana, jornada=20.0)
        self.assertNotIn("Ningún reparto", textos[0])
        # bomba muy grande: el mejor punto está muy por encima de toda la red
        grande = CurvaBomba(puntos=[(0.0, 40.0), (0.2, 35.0), (0.4, 20.0)],
                            rendimientos=[(0.05, 0.30), (0.2, 0.75), (0.35, 0.60)])
        n, textos = T.elegir_turnos(self.seis, T.OBJETIVO_BOMBA, grande, jornada=20.0)
        self.assertIn("la bomba parece grande", textos[0])

    def test_mejor_rendimiento_de_la_bomba(self):
        from agroft_hidraulica.core.bomba import CurvaBomba

        curva = CurvaBomba(puntos=[(0.0, 40.0), (0.010, 35.0), (0.020, 25.0)],
                           rendimientos=[(0.004, 0.55), (0.010, 0.72), (0.016, 0.60)])
        n, textos = T.elegir_turnos(self.seis, T.OBJETIVO_BOMBA, curva, caudal_max=0.0,
                                    jornada=20.0)
        # el mejor punto está en 10 L/s: tres turnos de dos sectores
        self.assertEqual(n, 3)
        self.assertIn("mejor rendimiento", textos[0])
        sin = CurvaBomba(puntos=[(0.0, 40.0), (0.020, 25.0)])
        n, textos = T.elegir_turnos(self.seis, T.OBJETIVO_BOMBA, sin, jornada=20.0)
        self.assertEqual(n, 0)
        self.assertIn("rendimientos", textos[0])

    def test_si_nada_cabe_se_reparte_como_siempre(self):
        largos = [sector(f"S{i}", 5.0, t=15.0) for i in range(1, 4)]
        n, textos = T.elegir_turnos(largos, T.OBJETIVO_MENOR_CAUDAL, caudal_max=4.0,
                                    jornada=10.0)
        self.assertEqual(n, 0)
        self.assertIn("Ningún número de turnos", textos[0])


class TestReloj(unittest.TestCase):
    def test_formato(self):
        self.assertEqual(T.formato_hora(5.0), "05:00")
        self.assertEqual(T.formato_hora(5.5), "05:30")
        self.assertEqual(T.formato_hora(0.0), "00:00")

    def test_redondea_al_minuto(self):
        """7.999 h no es «07:59»: al minuto más próximo son las ocho."""
        self.assertEqual(T.formato_hora(7.999), "08:00")

    def test_pasada_la_medianoche(self):
        self.assertEqual(T.formato_hora(25.5), "01:30 +1 d")

    def test_programar_encadena_los_turnos(self):
        turnos = [
            T.Turno(numero=1, duracion_h=3.0),
            T.Turno(numero=2, duracion_h=2.0),
            T.Turno(numero=3, duracion_h=4.0),
        ]
        ocupadas = T.programar(turnos, hora_inicio=6.0, tiempo_cambio=0.5)
        self.assertAlmostEqual(turnos[0].inicio_h, 6.0)
        self.assertAlmostEqual(turnos[0].fin_h, 9.0)
        self.assertAlmostEqual(turnos[1].inicio_h, 9.5)    # 0.5 h de cambio
        self.assertAlmostEqual(turnos[1].fin_h, 11.5)
        self.assertAlmostEqual(turnos[2].inicio_h, 12.0)
        self.assertAlmostEqual(turnos[2].fin_h, 16.0)
        # 3+2+4 de riego y DOS cambios, no tres: tras el último no hay cambio
        self.assertAlmostEqual(ocupadas, 10.0)

    def test_sin_tiempo_de_cambio_van_pegados(self):
        turnos = [T.Turno(numero=i, duracion_h=2.0) for i in (1, 2)]
        ocupadas = T.programar(turnos, hora_inicio=5.0, tiempo_cambio=0.0)
        self.assertAlmostEqual(turnos[1].inicio_h, 7.0)
        self.assertAlmostEqual(ocupadas, 4.0)


# ---------------------------------------------------------------------------
# El plan
# ---------------------------------------------------------------------------


class TestPlan(unittest.TestCase):
    def test_caudal_de_diseno_es_el_del_peor_turno(self):
        sectores = [sector(f"S{i}", 5.0) for i in range(1, 7)]
        plan = T.planificar(sectores, caudal_max=10.0, jornada=20.0)
        self.assertAlmostEqual(plan.caudal_de_diseno, 10.0)
        self.assertAlmostEqual(plan.caudal_sin_turnos, 30.0)

    def test_duracion_del_turno_es_la_del_sector_mas_lento(self):
        """Riegan a la vez: el turno no acaba hasta que acaba el último."""
        sectores = [sector("A", 4.0, t=2.0), sector("B", 4.0, t=3.5)]
        plan = T.planificar(sectores, caudal_max=10.0)
        self.assertEqual(len(plan.turnos), 1)
        self.assertAlmostEqual(plan.turnos[0].duracion_h, 3.5)

    def test_avisa_si_no_cabe_en_la_jornada(self):
        # cuatro turnos de 3 h son 12 h; la jornada, 8
        sectores = [sector(f"S{i}", 9.0, t=3.0) for i in range(1, 5)]
        plan = T.planificar(sectores, caudal_max=10.0, jornada=8.0)
        self.assertEqual(len(plan.turnos), 4)
        self.assertFalse(plan.ok)
        self.assertTrue(
            any("jornada" in a for a in plan.alertas), plan.alertas
        )

    def test_no_avisa_si_cabe_justo(self):
        sectores = [sector(f"S{i}", 9.0, t=2.0) for i in range(1, 5)]
        plan = T.planificar(sectores, caudal_max=10.0, jornada=8.0)
        self.assertAlmostEqual(plan.horas_ocupadas, 8.0)
        self.assertTrue(plan.ok, plan.alertas)

    def test_avisa_del_sector_que_no_cabe_en_ningun_turno(self):
        plan = T.planificar(
            [sector("GRANDE", 25.0), sector("A", 4.0)], caudal_max=10.0, jornada=20.0
        )
        self.assertFalse(plan.ok)
        self.assertTrue(any("GRANDE" in a for a in plan.alertas), plan.alertas)

    def test_asignacion_manual_se_respeta(self):
        """Si el usuario mueve un sector en la tabla, manda él."""
        sectores = [sector("A", 5.0), sector("B", 5.0), sector("C", 5.0)]
        plan = T.planificar(
            sectores,
            caudal_max=10.0,
            jornada=20.0,
            asignacion={"A": 1, "B": 2, "C": 1},
        )
        self.assertEqual(len(plan.turnos), 2)
        self.assertEqual(plan.turnos[0].sectores, ["A", "C"])
        self.assertEqual(plan.turnos[1].sectores, ["B"])

    def test_asignacion_manual_que_se_pasa_de_caudal_avisa(self):
        """El plugin no corrige al usuario a escondidas: se lo dice."""
        sectores = [sector("A", 6.0), sector("B", 6.0)]
        plan = T.planificar(
            sectores, caudal_max=10.0, jornada=20.0, asignacion={"A": 1, "B": 1}
        )
        self.assertFalse(plan.ok)
        self.assertTrue(
            any("caudal" in a.lower() for a in plan.alertas), plan.alertas
        )

    def test_asignacion_manual_con_un_sector_fuera_avisa(self):
        sectores = [sector("A", 5.0), sector("OLVIDADO", 5.0)]
        plan = T.planificar(
            sectores, caudal_max=10.0, jornada=20.0, asignacion={"A": 1}
        )
        self.assertFalse(plan.ok)
        self.assertTrue(any("OLVIDADO" in a for a in plan.alertas), plan.alertas)
        self.assertEqual(len(plan.turnos), 1)

    def test_asignacion_devuelve_lo_que_se_escribe_en_la_capa(self):
        sectores = [sector("A", 5.0), sector("B", 5.0), sector("C", 5.0)]
        plan = T.planificar(sectores, caudal_max=10.0)
        asignacion = plan.asignacion()
        self.assertEqual(sorted(asignacion), ["A", "B", "C"])
        self.assertTrue(all(1 <= n <= len(plan.turnos) for n in asignacion.values()))
        for s, n in asignacion.items():
            self.assertIn(s, plan.turnos[n - 1].sectores)

    def test_sin_sectores(self):
        plan = T.planificar([], caudal_max=10.0)
        self.assertFalse(plan.ok)
        self.assertEqual(plan.turnos, [])


# ---------------------------------------------------------------------------
# Recortar la red al turno
# ---------------------------------------------------------------------------


TUBO = Tuberia(
    material="PE 100", clase="PN 8", nominal="50 mm", de_mm=50.0, di_mm=44.0,
    pn_bar=8.0, c_hw=150.0, rug_mm=0.007,
)
GOTERO = Emisor(
    nombre="gotero 4 L/h", tipo="gotero", k=1.265, x=0.5, q_nom_lh=4.0,
    p_nom_mca=10.0, p_min_mca=5.0, p_max_mca=25.0,
)


def _red_dos_sectores():
    """La matriz cruza el sector A camino del B.

        F --- M1 --- M2 --- M3
                     |       |
                     A1      B1
                     |       |
                     A2      B2

    A1/A2 son del sector A; B1/B2, del B. **M2 cae geométricamente dentro del
    polígono de A** —la matriz lo atraviesa para llegar al B—, y es justo el
    nodo con el que la regla ingenua se equivoca: cerrarlo por estar dentro de
    A dejaría al sector B sin agua.

    M3, en cambio, sí es de B: es la cola de la matriz y aguas abajo no hay
    más que emisores de B, así que cuando B no riega esa tubería no lleva nada
    y se puede quitar.
    """
    red = Red()
    red.add_nodo(Nodo(id="F", tipo=TipoNodo.RESERVORIO, x=0, y=0, cota=100.0,
                      carga_fija=100.0))
    for nid, x, y in (("M1", 100, 0), ("M2", 200, 0), ("M3", 300, 0)):
        red.add_nodo(Nodo(id=nid, tipo=TipoNodo.UNION, x=x, y=y, cota=90.0))
    for nid, x, y in (("A1", 200, -50), ("A2", 200, -100),
                      ("B1", 300, -50), ("B2", 300, -100)):
        red.add_nodo(
            Nodo(id=nid, tipo=TipoNodo.EMISOR, x=x, y=y, cota=90.0,
                 emisor=GOTERO, demanda_m3s=4.0 / 3_600_000.0)
        )
    enlaces = [
        ("t_F_M1", "F", "M1"), ("t_M1_M2", "M1", "M2"), ("t_M2_M3", "M2", "M3"),
        ("t_M2_A1", "M2", "A1"), ("t_A1_A2", "A1", "A2"),
        ("t_M3_B1", "M3", "B1"), ("t_B1_B2", "B1", "B2"),
    ]
    for tid, a, b in enlaces:
        red.add_tramo(
            Tramo(id=tid, tipo=TipoTramo.LATERAL, nodo_ini=a, nodo_fin=b,
                  longitud=50.0, tuberia=TUBO)
        )
    return red


SECTOR_DE_NODO = {"A1": "A", "A2": "A", "B1": "B", "B2": "B"}


class TestExclusividad(unittest.TestCase):
    def test_los_nodos_del_sector_son_suyos(self):
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        self.assertEqual(ex["A"], ["A1", "A2"])
        # M3 entra con B: es la cola de la matriz y solo alimenta a B
        self.assertEqual(ex["B"], ["B1", "B2", "M3"])

    def test_la_matriz_compartida_no_es_de_nadie(self):
        """M1 y M2 sirven a los dos sectores: cerrarlos deja a alguien sin agua."""
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        for sector_id, nodos in ex.items():
            self.assertNotIn("M1", nodos, f"M1 acabó en {sector_id}")
            self.assertNotIn("M2", nodos, f"M2 acabó en {sector_id}")
            self.assertNotIn("F", nodos)

    def test_una_matriz_que_cruza_el_sector_no_se_cierra(self):
        """El caso que la regla geométrica hace mal.

        M2 cae dentro del polígono del sector A, así que «lo que está dentro
        es del sector» lo cerraría al no regar A, y con él la matriz que va al
        B. La regla topológica no mira dónde está el nodo, sino qué cuelga de
        él: de M2 cuelgan emisores de A y de B, luego no es de nadie.
        """
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        recorte = T.podar(red, ["B"], ex)   # riega B, A está cerrado
        self.assertIn("M2", recorte.nodos, "se cerró la matriz que alimenta a B")
        self.assertIn("t_M2_M3", recorte.tramos)
        self.assertIn("B2", recorte.nodos)
        self.assertEqual(recorte.nodos_huerfanos(), [], "B se quedó sin camino al agua")

    def test_ningun_turno_deja_a_nadie_sin_camino_al_agua(self):
        """La propiedad que de verdad importa, sobre todos los turnos posibles.

        Sea cual sea el subconjunto de sectores que riegue, los emisores que
        quedan tienen que seguir conectados a la fuente. Es la comprobación
        que habría cazado la regla geométrica sin tener que adivinar qué nodo
        concreto se cierra de más.
        """
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        for activos in ([], ["A"], ["B"], ["A", "B"]):
            recorte = T.podar(red, activos, ex)
            self.assertTrue(recorte.fuentes(), f"turno {activos} sin fuente")
            self.assertEqual(
                recorte.nodos_huerfanos(), [], f"turno {activos} deja nodos aislados"
            )
            for s in activos:
                for nid in ex[s]:
                    self.assertIn(nid, recorte.nodos, f"{nid} falta en {activos}")

    def test_emisor_sin_sector_bloquea_a_sus_ascendientes(self):
        """Un emisor suelto impide cerrar la tubería que lo alimenta.

        Es lo correcto: si esa tubería se cerrara, el emisor se quedaría sin
        agua en todos los turnos menos uno, y nadie lo habría pedido.
        """
        red = _red_dos_sectores()
        sin_a2 = dict(SECTOR_DE_NODO)
        sin_a2.pop("A2")            # A2 se queda fuera de todo polígono
        ex = T.nodos_exclusivos(red, sin_a2)
        self.assertNotIn("A1", ex.get("A", []), "A1 se cerraría y A2 con él")
        self.assertEqual(ex.get("A", []), [])

    def test_sector_alimentado_por_dos_ramales(self):
        """Nada supone que el sector tenga una sola entrada."""
        red = _red_dos_sectores()
        # B2 pasa a ser del sector A: A queda con dos trozos desconectados
        mezcla = dict(SECTOR_DE_NODO)
        mezcla["B2"] = "A"
        ex = T.nodos_exclusivos(red, mezcla)
        self.assertEqual(ex["A"], ["A1", "A2", "B2"])
        cab = T.cabeceras(red, ex)
        self.assertEqual(
            sorted(cab["A"]), [("t_B1_B2", "B2"), ("t_M2_A1", "A1")]
        )


class TestCabeceras(unittest.TestCase):
    def test_la_entrada_es_el_tramo_que_viene_de_fuera(self):
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        cab = T.cabeceras(red, ex)
        self.assertEqual(cab["A"], [("t_M2_A1", "A1")])
        self.assertEqual(cab["B"], [("t_M2_M3", "M3")])


class TestPodar(unittest.TestCase):
    def test_quita_el_sector_que_no_riega(self):
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        recorte = T.podar(red, ["A"], ex)
        self.assertEqual(sorted(recorte.nodos), ["A1", "A2", "F", "M1", "M2"])
        self.assertNotIn("t_M2_M3", recorte.tramos)
        self.assertNotIn("t_B1_B2", recorte.tramos)
        self.assertIn("t_M1_M2", recorte.tramos)

    def test_no_deja_tramos_colgando(self):
        """Un tramo con un extremo quitado haría fallar a EPANET."""
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        for activos in (["A"], ["B"], ["A", "B"]):
            recorte = T.podar(red, activos, ex)
            for t in recorte.tramos.values():
                self.assertIn(t.nodo_ini, recorte.nodos, f"{t.id} cuelga")
                self.assertIn(t.nodo_fin, recorte.nodos, f"{t.id} cuelga")

    def test_la_red_recortada_sigue_teniendo_fuente_y_es_conexa(self):
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        recorte = T.podar(red, ["B"], ex)
        self.assertTrue(recorte.fuentes())
        self.assertEqual(recorte.nodos_huerfanos(), [])

    def test_no_toca_la_red_original(self):
        """Se calculan varios turnos seguidos: el original tiene que aguantar."""
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        antes_n, antes_t = sorted(red.nodos), sorted(red.tramos)
        T.podar(red, ["A"], ex)
        T.podar(red, ["B"], ex)
        self.assertEqual(sorted(red.nodos), antes_n)
        self.assertEqual(sorted(red.tramos), antes_t)

    def test_el_recorte_no_comparte_objetos_con_el_original(self):
        """Si compartiera nodos, el turno 2 sobreescribiría los resultados del 1."""
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        recorte = T.podar(red, ["A"], ex)
        recorte.nodos["A1"].presion = 12.34
        self.assertIsNone(red.nodos["A1"].presion)

    def test_el_caudal_del_recorte_es_el_del_turno(self):
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        entero = red.caudal_total_m3s()
        recorte = T.podar(red, ["A"], ex)
        self.assertAlmostEqual(recorte.caudal_total_m3s(), entero / 2.0, places=12)

    def test_todos_los_sectores_activos_es_la_red_entera(self):
        red = _red_dos_sectores()
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        recorte = T.podar(red, ["A", "B"], ex)
        self.assertEqual(sorted(recorte.nodos), sorted(red.nodos))
        self.assertEqual(sorted(recorte.tramos), sorted(red.tramos))

    def test_la_punta_de_matriz_sin_sectores_no_queda_suelta(self):
        """La matriz sigue más allá de la última subunidad (proyecto de 50 ha).

        M3 -> M4 es la cola de la matriz y no tiene nada delante. Cuando B no
        riega, M3 se va con B y M4 quedaba suelto: «4 de 437 nodos no están
        conectados a la fuente» y ningún turno se calculaba.
        """
        red = _red_dos_sectores()
        red.add_nodo(Nodo(id="M4", tipo=TipoNodo.UNION, x=400, y=0, cota=90.0))
        red.add_tramo(Tramo(id="t_M3_M4", tipo=TipoTramo.LATERAL, nodo_ini="M3",
                            nodo_fin="M4", longitud=50.0, tuberia=TUBO))
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        recorte = T.podar(red, ["A"], ex)
        self.assertEqual(recorte.nodos_huerfanos(), [])
        self.assertNotIn("M4", recorte.nodos)
        self.assertNotIn("t_M3_M4", recorte.tramos)
        # con B regando la cola sigue ahí: la poda no se lleva lo que sí está unido
        self.assertIn("M4", T.podar(red, ["B"], ex).nodos)

    def test_un_emisor_suelto_no_se_esconde(self):
        """La poda de puntas no quita consumos: un emisor sin camino es un error."""
        red = _red_dos_sectores()
        red.add_nodo(Nodo(id="X1", tipo=TipoNodo.EMISOR, x=500, y=0, cota=90.0,
                          emisor=GOTERO, demanda_m3s=4.0 / 3_600_000.0))
        ex = T.nodos_exclusivos(red, SECTOR_DE_NODO)
        self.assertIn("X1", T.podar(red, ["A"], ex).nodos)

    def test_red_del_turno(self):
        red = _red_dos_sectores()
        turno = T.Turno(numero=1, sectores=["A"])
        recorte = T.red_del_turno(red, turno, SECTOR_DE_NODO)
        self.assertNotIn("B1", recorte.nodos)
        self.assertIn("A1", recorte.nodos)


class TestInforme(unittest.TestCase):
    def test_sin_hidraulica_no_pone_columnas_vacias(self):
        plan = T.planificar(
            [sector("A", 5.0), sector("B", 5.0)], caudal_max=6.0, jornada=20.0
        )
        html = T.informe_html(plan)
        self.assertIn("<th>Turno</th>", html)
        self.assertNotIn("P mín", html)

    def test_con_hidraulica_senala_el_turno_mas_desfavorable(self):
        plan = T.planificar(
            [sector("A", 5.0), sector("B", 5.0)], caudal_max=6.0, jornada=20.0
        )
        resultados = [
            T.ResultadoTurno(numero=1, presion_min=18.4, nodo_critico="E12",
                             velocidad_max=1.1),
            T.ResultadoTurno(numero=2, presion_min=6.2, nodo_critico="E48",
                             velocidad_max=0.9),
        ]
        html = T.informe_html(plan, resultados)
        self.assertIn("P mín (m)", html)
        self.assertIn("18.40", html)
        self.assertIn("6.20", html)
        self.assertIn("Turno crítico: T2", html)
        self.assertIn("★ T2", html)          # la fila del turno crítico, resaltada
        self.assertNotIn("★ T1", html)

    def test_un_turno_que_no_se_pudo_calcular_sale_con_raya(self):
        """Se enseña el turno igualmente: esconderlo haría perder el horario."""
        plan = T.planificar([sector("A", 5.0), sector("B", 5.0)], caudal_max=6.0)
        html = T.informe_html(plan, [T.ResultadoTurno(numero=1, presion_min=10.0)])
        self.assertIn("—", html)

    def test_escapa_el_nombre_del_sector(self):
        """El nombre lo escribe el usuario y va dentro de una tabla HTML."""
        plan = T.planificar(
            [sector("A", 5.0, nombre="Lote <b>7</b> & anexo")], caudal_max=10.0
        )
        html = T.informe_html(plan)
        self.assertIn("Lote &lt;b&gt;7&lt;/b&gt; &amp; anexo", html)
        self.assertNotIn("<b>7</b>", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
