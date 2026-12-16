"""Turnos de riego, la mitad que toca QGIS.

    python3 tests/test_turnos_gis.py

Con los dobles de `tests/dobles_qgis.py`. Lo que se prueba aquí es lo que el
núcleo no puede: qué emisor cae en qué sector cuando los polígonos no son
rectángulos cómodos, y que el turno se escriba de verdad en la capa.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.tests import dobles_qgis as D    # noqa: E402

D.instalar()
D.instalar_pyqt()      # compat importa qgis.PyQt: sin esto, sola no corría

from agroft_hidraulica.core import turnos as nucleo             # noqa: E402
from agroft_hidraulica.core.catalogo import Emisor, Tuberia     # noqa: E402
from agroft_hidraulica.core.red import (                        # noqa: E402
    Nodo,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)
from agroft_hidraulica.gis import turnos as G                   # noqa: E402

GOTERO = Emisor(
    nombre="gotero 4 L/h", tipo="gotero", k=1.265, x=0.5, q_nom_lh=4.0,
    p_nom_mca=10.0, p_min_mca=5.0, p_max_mca=25.0,
)
TUBO = Tuberia(
    material="PE 100", clase="PN 8", nominal="50 mm", de_mm=50.0, di_mm=44.0,
    pn_bar=8.0, c_hw=150.0, rug_mm=0.007,
)


class CRS:
    """Un CRS que siempre es igual a otro: aquí no se transforma nada."""

    def __eq__(self, otro):
        return isinstance(otro, CRS)

    def __hash__(self):
        return 0


def capa_sectores(filas):
    """filas: [(id, nombre, anillo, turno)]"""
    capa = D.Capa(D.CAMPOS_SECTORES, "riego_sectores")
    fs = []
    for sid, nombre, anillo, turno in filas:
        f = D.Feature(capa.campos)
        f["id"] = sid
        f["nombre"] = nombre
        f["turno"] = turno
        f.setGeometry(D.poligono(anillo))
        fs.append(f)
    capa.dataProvider().addFeatures(fs)
    capa.crs_valor = CRS()
    return capa


def red_con_emisores(puntos):
    """puntos: {id de nodo: (x, y)}. Todos emisores de 4 L/h colgados de F."""
    red = Red()
    red.add_nodo(
        Nodo(id="F", tipo=TipoNodo.RESERVORIO, x=-100.0, y=-100.0,
             cota=100.0, carga_fija=100.0)
    )
    anterior = "F"
    for nid, (x, y) in puntos.items():
        red.add_nodo(
            Nodo(id=nid, tipo=TipoNodo.EMISOR, x=x, y=y, cota=90.0, emisor=GOTERO)
        )
        red.add_tramo(
            Tramo(id=f"t_{anterior}_{nid}", tipo=TipoTramo.LATERAL,
                  nodo_ini=anterior, nodo_fin=nid, longitud=10.0, tuberia=TUBO)
        )
        anterior = nid
    return red


CUADRADO_A = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
CUADRADO_B = [(20, 0), (30, 0), (30, 10), (20, 10), (20, 0)]

# Una L: el rectángulo envolvente llega hasta (20, 20), pero el polígono no
# ocupa la esquina de arriba a la derecha.
ELE = [(0, 0), (20, 0), (20, 10), (10, 10), (10, 20), (0, 20), (0, 0)]


class TestSectorDeNodo(unittest.TestCase):
    def test_reparte_los_emisores_por_poligono(self):
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, ""),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        red = red_con_emisores({"E1": (5, 5), "E2": (25, 5), "E3": (2, 8)})
        mapa, fuera = G.sector_de_nodo(red, capa, CRS())
        self.assertEqual(mapa, {"E1": "S1", "E3": "S1", "E2": "S2"})
        self.assertEqual(fuera, [])

    def test_el_indice_no_decide_por_el_rectangulo(self):
        """Un sector en L no contiene lo que su rectángulo envolvente sí.

        El índice espacial descarta por caja, y la caja de la L llega a
        (20, 20). Un emisor en (15, 15) está dentro de la caja y fuera del
        polígono: si se aceptara el candidato del índice sin comprobarlo, ese
        emisor entraría en un sector donde no está.
        """
        capa = capa_sectores([("L", "En ele", ELE, "")])
        red = red_con_emisores({"DENTRO": (5, 5), "EN_LA_CAJA": (15, 15)})
        mapa, fuera = G.sector_de_nodo(red, capa, CRS())
        self.assertEqual(mapa, {"DENTRO": "L"})
        self.assertEqual(fuera, ["EN_LA_CAJA"])

    def test_los_nodos_sin_consumo_no_cuentan(self):
        """Una unión dentro del sector no es un emisor y no aporta caudal."""
        capa = capa_sectores([("S1", "Norte", CUADRADO_A, "")])
        red = red_con_emisores({"E1": (5, 5)})
        red.add_nodo(Nodo(id="U1", tipo=TipoNodo.UNION, x=6.0, y=6.0, cota=90.0))
        mapa, fuera = G.sector_de_nodo(red, capa, CRS())
        self.assertEqual(mapa, {"E1": "S1"})
        self.assertNotIn("U1", fuera)

    def test_el_hidrante_si_cuenta(self):
        """Un hidrante es un consumo: cierra y abre con su sector."""
        capa = capa_sectores([("S1", "Norte", CUADRADO_A, "")])
        red = red_con_emisores({"E1": (5, 5)})
        red.add_nodo(
            Nodo(id="H1", tipo=TipoNodo.HIDRANTE, x=7.0, y=7.0, cota=90.0,
                 demanda_m3s=0.002)
        )
        mapa, _fuera = G.sector_de_nodo(red, capa, CRS())
        self.assertEqual(mapa.get("H1"), "S1")

    def test_sin_capa_de_sectores(self):
        red = red_con_emisores({"E1": (5, 5)})
        self.assertEqual(G.sector_de_nodo(red, None, CRS()), ({}, []))


class TestLeerSectores(unittest.TestCase):
    def test_caudal_del_sector_es_el_de_sus_emisores(self):
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, ""),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        red = red_con_emisores({"E1": (5, 5), "E2": (2, 2), "E3": (25, 5)})
        sectores, mapa, fuera = G.leer_sectores(capa, red, CRS(), tiempo_h=2.5)
        por_id = {s.id: s for s in sectores}
        # dos goteros de 4 L/h = 8 L/h = 0.002222 L/s
        self.assertAlmostEqual(por_id["S1"].caudal_ls, 2 * 4.0 / 3600.0, places=9)
        self.assertAlmostEqual(por_id["S2"].caudal_ls, 4.0 / 3600.0, places=9)
        self.assertEqual(por_id["S1"].emisores, ["E1", "E2"])
        self.assertEqual(por_id["S1"].tiempo_h, 2.5)
        self.assertEqual(fuera, [])
        self.assertEqual(len(mapa), 3)

    def test_la_suma_de_los_sectores_es_el_caudal_de_la_red(self):
        """Ningún emisor se cuenta dos veces ni se pierde por el camino."""
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, ""),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        red = red_con_emisores(
            {"E1": (5, 5), "E2": (2, 2), "E3": (25, 5), "E4": (28, 8)}
        )
        sectores, _mapa, fuera = G.leer_sectores(capa, red, CRS())
        self.assertEqual(fuera, [])
        self.assertAlmostEqual(
            sum(s.caudal_ls for s in sectores),
            red.caudal_total_m3s() * 1000.0,
            places=9,
        )

    def test_sector_vacio_tiene_area_pero_no_caudal(self):
        capa = capa_sectores([("S1", "Norte", CUADRADO_A, "")])
        red = red_con_emisores({"E1": (100, 100)})   # fuera del sector
        sectores, _mapa, fuera = G.leer_sectores(capa, red, CRS())
        self.assertEqual(sectores[0].caudal_ls, 0.0)
        self.assertAlmostEqual(sectores[0].area_ha, 100.0 / 10000.0, places=9)
        self.assertEqual(fuera, ["E1"])

    def test_area_del_poligono_cuando_el_campo_esta_vacio(self):
        capa = capa_sectores([("S1", "Norte", CUADRADO_A, "")])
        red = red_con_emisores({"E1": (5, 5)})
        sectores, _m, _f = G.leer_sectores(capa, red, CRS())
        self.assertAlmostEqual(sectores[0].area_ha, 0.01, places=9)  # 100 m2

    def test_lee_el_turno_que_ya_tenia(self):
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, "T3"),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        red = red_con_emisores({"E1": (5, 5)})
        sectores, _m, _f = G.leer_sectores(capa, red, CRS())
        por_id = {s.id: s for s in sectores}
        self.assertEqual(por_id["S1"].turno, 3)
        self.assertEqual(por_id["S2"].turno, 0)


class TestEscribirTurnos(unittest.TestCase):
    def test_escribe_el_campo(self):
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, ""),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        cuantos, mensajes = G.escribir_turnos(capa, {"S1": 1, "S2": 2})
        self.assertEqual(cuantos, 2, mensajes)
        valores = {f["id"]: f["turno"] for f in capa.getFeatures()}
        self.assertEqual(valores, {"S1": "T1", "S2": "T2"})

    def test_borra_el_turno_del_sector_que_ya_no_tiene(self):
        capa = capa_sectores([("S1", "Norte", CUADRADO_A, "T7")])
        cuantos, _m = G.escribir_turnos(capa, {})
        self.assertEqual(cuantos, 1)
        self.assertEqual([f["turno"] for f in capa.getFeatures()], [""])

    def test_no_escribe_si_no_cambia_nada(self):
        """Escribir por escribir marca el proyecto como modificado sin motivo."""
        capa = capa_sectores([("S1", "Norte", CUADRADO_A, "T1")])
        cuantos, mensajes = G.escribir_turnos(capa, {"S1": 1})
        self.assertEqual(cuantos, 0)
        self.assertTrue(any("ya eran" in m for m in mensajes), mensajes)

    def test_ida_y_vuelta(self):
        """Lo escrito se vuelve a leer igual: el plan sobrevive a cerrar QGIS."""
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, ""),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        red = red_con_emisores({"E1": (5, 5), "E2": (25, 5)})
        sectores, _m, _f = G.leer_sectores(capa, red, CRS())
        plan = nucleo.planificar(sectores, caudal_max=0.005, jornada=20.0)
        G.escribir_turnos(capa, plan.asignacion())
        de_vuelta, _m, _f = G.leer_sectores(capa, red, CRS())
        self.assertEqual(
            {s.id: s.turno for s in de_vuelta}, plan.asignacion()
        )


class TestPlanCompleto(unittest.TestCase):
    """De la capa al recorte de la red, sin saltarse ningún paso."""

    def test_el_turno_recorta_la_red_al_sector_que_riega(self):
        capa = capa_sectores([
            ("S1", "Norte", CUADRADO_A, ""),
            ("S2", "Sur", CUADRADO_B, ""),
        ])
        red = red_con_emisores({"E1": (5, 5), "E2": (25, 5)})
        sectores, mapa, _f = G.leer_sectores(capa, red, CRS())
        # un caudal que solo deja regar un sector por turno
        plan = nucleo.planificar(sectores, caudal_max=4.0 / 3600.0, jornada=20.0)
        self.assertEqual(len(plan.turnos), 2)

        recorte = nucleo.red_del_turno(red, plan.turnos[0], mapa)
        del_turno = set(plan.turnos[0].sectores)
        for nid, sid in mapa.items():
            if sid in del_turno:
                self.assertIn(nid, recorte.nodos)
            else:
                self.assertNotIn(nid, recorte.nodos)
        self.assertAlmostEqual(
            recorte.caudal_total_m3s() * 1000.0, plan.turnos[0].caudal_ls, places=9
        )


class TestLeerTurnosDeLaCapa(unittest.TestCase):
    """Los turnos editados a mano en QGIS se leen al abrir «Turnos de riego»."""

    def _unidades(self):
        return [nucleo.SectorRiego(id="SU-P01-S01", sector="S01", caudal_ls=5.0),
                nucleo.SectorRiego(id="SU-P01-S02", sector="S02", caudal_ls=5.0),
                nucleo.SectorRiego(id="SU-P02-S03", sector="S03", caudal_ls=5.0),
                nucleo.SectorRiego(id="SU-P02-S04", sector="S04", caudal_ls=5.0)]

    def test_de_area_regada_y_de_la_subunidad(self):
        from agroft_hidraulica.gis import capas as capas_mod

        area = D.Capa([c[0] for c in capas_mod.CAMPOS_SUBUNIDADES], "riego_subunidades")
        fs = []
        for uid, turno in (("SU-P01-S01", "T2"), ("SU-P01-S02", "")):
            f = D.Feature(area.campos)
            f["id"], f["turno"] = uid, turno
            fs.append(f)
        area.dataProvider().addFeatures(fs)
        cuadro = [(0, 0), (1, 0), (1, 1), (0, 1)]
        sectores = capa_sectores([(1, "S02", cuadro, "T3"), (2, "S03", cuadro, "T1, T3"),
                                  (3, "S04", cuadro, "Turno 4")])
        unidades = self._unidades()
        n = G.leer_turnos_de_unidades(unidades, area, sectores)
        por_id = {u.id: u.turno for u in unidades}
        self.assertEqual(por_id["SU-P01-S01"], 2)      # del área regada
        self.assertEqual(por_id["SU-P01-S02"], 3)      # sin turno ahí: el de su subunidad
        self.assertEqual(por_id["SU-P02-S03"], 0)      # «T1, T3»: no se sabe cuál
        self.assertEqual(por_id["SU-P02-S04"], 4)
        self.assertEqual(n, 3)

    def test_sin_capas_no_pasa_nada(self):
        unidades = self._unidades()
        self.assertEqual(G.leer_turnos_de_unidades(unidades, None, None), 0)
        self.assertTrue(all(u.turno == 0 for u in unidades))

    def test_el_plan_respeta_los_numeros(self):
        """T1, T2 y T4 escritos en la capa siguen siendo T1, T2 y T4."""
        unidades = self._unidades()
        plan = nucleo.planificar(unidades, asignacion={"SU-P01-S01": 1, "SU-P01-S02": 2,
                                                       "SU-P02-S03": 4, "SU-P02-S04": 4})
        self.assertEqual([t.numero for t in plan.turnos], [1, 2, 4])
        self.assertEqual(plan.asignacion()["SU-P02-S03"], 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
