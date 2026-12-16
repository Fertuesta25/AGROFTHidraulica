"""Válvulas a la entrada de las subunidades, y la presión que de verdad les llega.

    python3 tests/test_valvulas_subunidad.py

Caso real (uva, 48 ha). «Reguladoras» decía que a cada subunidad le sobraban
46 a 64 m, y eran 4 a 22. Dos fallos juntos:

* el solver interno, que calcula los turnos cuando la red es ramificada,
  tomaba como abierta la válvula GPV del cabezal: en los turnos los filtros no
  perdían nada (26 m menos);
* las redes de los turnos se quedaban como estaban al calcularlos: tras
  cambiar la bomba, la ADT y las reguladoras seguían con la vieja.

Y lo pedido: ubicar en la red la válvula de cada subunidad (reductora,
sostenedora…), una delante de cada portalateral cuando el hidrante sirve a dos.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                      # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
    Feature,
    Geometria,
    PuntoXY,
    instalar,
    instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.core import cabezal as cab              # noqa: E402
from agroft_hidraulica.core import epanet as ep_mod            # noqa: E402
from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core import solver                      # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod       # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba            # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto  # noqa: E402
from agroft_hidraulica.core.red import ModoEmisor, TipoNodo, TipoValvula  # noqa: E402
from agroft_hidraulica.gis import constructor                  # noqa: E402
from agroft_hidraulica.gis import insertar_bomba as ins_b      # noqa: E402
from agroft_hidraulica.gis import insertar_valvulas as iv      # noqa: E402

CATALOGO = catalogo_emisores_por_defecto()
GOTERO = CATALOGO.buscar("Gotero NC 2 L/h")
HAY_MOTOR = ep_mod.detectar_motor().disponible


def _nodo(capa, nid, x, y, tipo=TipoNodo.UNION, **extra):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"], f["tipo"], f["cota"] = nid, tipo.value, 100.0
    for k, v in extra.items():
        f[k] = v
    capa.dataProvider().addFeatures([f])


def _tubo(capa, tid, a, b, pts, tipo="matriz", di=100.0, subunidad=""):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"], f["tipo"], f["nodo_ini"], f["nodo_fin"] = tid, tipo, a, b
    f["longitud"] = round(geo.longitud(pts), 3)
    f["material"], f["di_mm"], f["c_hw"], f["rug_mm"], f["abierto"] = "PVC", di, 150.0, 0.0015, 1
    f["subunidad"] = subunidad
    capa.dataProvider().addFeatures([f])


def capas_hidrante(carga=100.0):
    """R1 → matriz → hidrante H; de H un portalateral a S05 (+y) y otro a S06 (-y),
    cada uno de 1.55 m hasta el nodo de su lateral, como en el proyecto."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "R1", 0.0, 0.0, TipoNodo.RESERVORIO, carga_fija=carga)
    _nodo(nodos, "H", 0.0, 100.0, TipoNodo.HIDRANTE)
    _tubo(tramos, "C1", "R1", "H", [(0.0, 0.0), (0.0, 100.0)])
    for lado, sub, s in (("A", "S05", 1), ("B", "S06", -1)):
        p, e = f"P{lado}", f"E{lado}"
        _nodo(nodos, p, 0.0, 100.0 + s * 1.55)
        _nodo(nodos, e, 50.0, 100.0 + s * 1.55, TipoNodo.EMISOR, emisor=GOTERO.nombre,
              q_nom_lh=GOTERO.q_nom_lh * 500, n_emis=500)
        _tubo(tramos, f"M{lado}", "H", p, [(0.0, 100.0), (0.0, 100.0 + s * 1.55)],
              tipo="portalateral", di=50.0, subunidad=sub)
        _tubo(tramos, f"L{lado}", p, e, [(0.0, 100.0 + s * 1.55), (50.0, 100.0 + s * 1.55)],
              tipo="lateral", di=16.0, subunidad=sub)
    return nodos, tramos


def red_de(nodos, tramos):
    red, _a = constructor.construir_red(nodos, tramos, CATALOGO)
    red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    return red


def por_id(capa):
    return {f["id"]: f for f in capa.features}


class TestGpvEnElSolverInterno(unittest.TestCase):

    def test_interpolacion(self):
        curva = [(0.0, 0.0), (10.0, 4.0), (20.0, 10.0)]
        self.assertAlmostEqual(solver.perdida_gpv(curva, 5.0), 2.0)
        self.assertAlmostEqual(solver.perdida_gpv(curva, 15.0), 7.0)
        self.assertAlmostEqual(solver.perdida_gpv(curva, 30.0), 16.0)   # sigue la pendiente
        self.assertEqual(solver.perdida_gpv([], 5.0), 0.0)

    def _con_bomba_y_cabezal(self):
        nodos, tramos = capas_hidrante()
        q = 1000 * GOTERO.q_nom_lh / 3600.0                  # L/s de los 1000 goteros
        equipos = [cab.Equipo("arena", "arena", True, 2.0, 0.0, 3.0)]  # 5 m fijos
        ins_b.insertar(nodos, tramos, red_de(nodos, tramos),
                       CurvaBomba.de_un_punto(q / 1000.0, 40.0, "Prueba"), 1.0, 0.7, "",
                       cab.curva_de_perdida(equipos, q, 20.0))
        return nodos, tramos

    def test_el_cabezal_pierde_lo_de_su_curva(self):
        red = red_de(*self._con_bomba_y_cabezal())
        self.assertTrue(red.es_ramificada())
        solver.resolver(red)
        self.assertAlmostEqual(red.tramos["CAB1"].hf, 5.0, delta=0.01)

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_igual_que_epanet(self):
        nodos, tramos = self._con_bomba_y_cabezal()
        interno, motor = red_de(nodos, tramos), red_de(nodos, tramos)
        solver.resolver(interno)
        self.assertTrue(ep_mod.simular(motor).ok)
        for nid in ("H", "EA", "EB"):
            self.assertAlmostEqual(interno.nodos[nid].presion, motor.nodos[nid].presion,
                                   delta=0.1, msg=nid)


class TestUbicar(unittest.TestCase):

    def _elecciones(self, red, tipo=TipoValvula.PRV, consigna=12.0):
        return [iv.Eleccion(s.id, s.cabecera, list(s.tramos), s.sector, tipo, consigna)
                for s in su_mod.identificar(red)]

    def test_una_valvula_delante_de_cada_portalateral(self):
        nodos, tramos = capas_hidrante()
        red = red_de(nodos, tramos)
        self.assertEqual([s.id for s in su_mod.identificar(red)], ["SU-H-S05", "SU-H-S06"])
        r = iv.ubicar(nodos, tramos, red, self._elecciones(red))
        self.assertTrue(r.ok, r.mensajes)
        self.assertEqual(r.puestas, ["V1", "V2"])
        t = por_id(tramos)
        for v, sub, porta in (("V1", "S05", "MA"), ("V2", "S06", "MB")):
            self.assertEqual((t[v]["tipo"], t[v]["valvula"], t[v]["consigna"]),
                             ("valvula", "PRV", 12.0))
            self.assertEqual(t[v]["nodo_ini"], "H")
            self.assertEqual(t[v]["nodo_fin"], f"H-{sub}")
            self.assertAlmostEqual(t[v]["longitud"], 0.5)
            self.assertEqual(t[v]["diam_val"], 50.0)
            # el portalateral conserva su id y sale de la válvula
            self.assertEqual(t[porta]["nodo_ini"], f"H-{sub}")
            self.assertAlmostEqual(t[porta]["longitud"], 1.05)
        red2 = red_de(nodos, tramos)
        self.assertEqual(red2.validar(), [])
        # cada subunidad cuelga ahora de la salida de su válvula, y se reconoce
        self.assertEqual(sorted(s.id for s in su_mod.identificar(red2)),
                         ["SU-H-S05", "SU-H-S06"])

    def test_dos_portalaterales_juntos_del_mismo_hidrante(self):
        """0.103, caso del «Proyecto_ejemplo»: los portalaterales de L1-S4 y L1-S5
        salen del hidrante P04 por la misma zanja (los dos hacia +x). El corte del
        segundo caía sobre la salida de la válvula del primero: se la reusaba y
        se le cambiaba el nombre, y V4 y su portalateral quedaban apuntando a un
        nodo que ya no existía."""
        nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
        _nodo(nodos, "R1", 0.0, 0.0, TipoNodo.RESERVORIO, carga_fija=100.0)
        _nodo(nodos, "H", 0.0, 100.0, TipoNodo.HIDRANTE)
        _tubo(tramos, "C1", "R1", "H", [(0.0, 0.0), (0.0, 100.0)])
        for lado, sub, s in (("A", "S04", 1), ("B", "S05", -1)):
            p, e = f"P{lado}", f"E{lado}"
            _nodo(nodos, p, 1.0, 100.0)
            _nodo(nodos, e, 1.0, 100.0 + s * 50.0, TipoNodo.EMISOR, emisor=GOTERO.nombre,
                  q_nom_lh=GOTERO.q_nom_lh * 500, n_emis=500)
            _tubo(tramos, f"M{lado}", "H", p, [(0.0, 100.0), (1.0, 100.0)],
                  tipo="portalateral", di=50.0, subunidad=sub)
            _tubo(tramos, f"L{lado}", p, e, [(1.0, 100.0), (1.0, 100.0 + s * 50.0)],
                  tipo="lateral", di=16.0, subunidad=sub)
        red = red_de(nodos, tramos)
        r = iv.ubicar(nodos, tramos, red, self._elecciones(red))
        self.assertTrue(r.ok, r.mensajes)
        n = por_id(nodos)
        t = por_id(tramos)
        for f in t.values():
            with self.subTest(tramo=f["id"]):
                self.assertIn(f["nodo_ini"], n)
                self.assertIn(f["nodo_fin"], n)
        self.assertIn("H-S04", n)
        self.assertIn("H-S05", n)
        self.assertEqual(red_de(nodos, tramos).validar(), [])

    def test_otra_vez_cambia_las_que_ya_estan(self):
        nodos, tramos = capas_hidrante()
        red = red_de(nodos, tramos)
        iv.ubicar(nodos, tramos, red, self._elecciones(red))
        n = len(tramos.features)
        red2 = red_de(nodos, tramos)
        r = iv.ubicar(nodos, tramos, red2, self._elecciones(red2, TipoValvula.PSV, 20.0))
        self.assertEqual((r.puestas, sorted(r.cambiadas)), ([], ["V1", "V2"]))
        self.assertEqual(len(tramos.features), n)
        self.assertEqual(por_id(tramos)["V1"]["valvula"], "PSV")
        self.assertEqual(por_id(tramos)["V1"]["consigna"], 20.0)

    @unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
    def test_la_reductora_actua(self):
        nodos, tramos = capas_hidrante(carga=160.0)          # 60 m sobre el hidrante
        red = red_de(nodos, tramos)
        iv.ubicar(nodos, tramos, red, self._elecciones(red, consigna=5.0)[:1])
        red2 = red_de(nodos, tramos)
        self.assertTrue(ep_mod.simular(red2).ok)
        self.assertAlmostEqual(red2.nodos["H-S05"].presion, 5.0, delta=0.05)
        self.assertGreater(red2.nodos["H"].presion, 50.0)        # el hidrante, sin tocar


class TestDialogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from qgis.PyQt.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_filas_marcadas_tipos_y_consignas(self):
        from agroft_hidraulica.gui.dialogo_valvulas import DialogoValvulas, FilaValvula

        filas = [FilaValvula("SU-P02-S05", "P02", "S05", 30.4, 9.3, 7.6, propuesta=10.0),
                 FilaValvula("SU-P02-S06", "P02", "S06", 30.4, 15.4, 7.6)]
        d = DialogoValvulas(None, filas)
        self.assertEqual(d.tabla.rowCount(), 2)
        self.assertEqual([c.isChecked() for c in d.casillas], [True, False])
        self.assertEqual(d.consignas[0].value(), 10.0)          # la propuesta
        # lo que necesita más 0.5 m, sin redondear (como «Reguladoras»):
        # con 15.4 justos el emisor crítico quedaba en su mínimo (caso real: 6.98 m)
        self.assertAlmostEqual(d.consignas[1].value(), 15.9)
        d.tipos[1].setCurrentIndex(d.tipos[1].findData(TipoValvula.PSV))
        self.assertAlmostEqual(d.consignas[1].value(), 15.9)
        d.tipos[1].setCurrentIndex(d.tipos[1].findData(TipoValvula.PBV))
        self.assertAlmostEqual(d.consignas[1].value(), 15.0)    # lo que sobra
        d.tipos[1].setCurrentIndex(d.tipos[1].findData(TipoValvula.FCV))
        self.assertAlmostEqual(d.consignas[1].value(), 7.6)     # su caudal
        d.casillas[1].setChecked(True)
        elegidas = d.elegidas()
        self.assertEqual([(f.subunidad, t) for f, t, _c in elegidas],
                         [("SU-P02-S05", TipoValvula.PRV), ("SU-P02-S06", TipoValvula.FCV)])
        d.deleteLater()


class TestTurnosAlDia(unittest.TestCase):
    """Las redes de los turnos se rehacen al recalcular la red."""

    def _plugin(self, mapa, redes=((1, "vieja"),)):
        from agroft_hidraulica.acciones.analisis import AccionesAnalisis

        class Panel:
            def __init__(self):
                self.log = []

            def mensaje(self, texto, nivel="info", **_k):
                self.log.append((nivel, texto))

            def mostrar_resumen(self, *_a, **_k):
                pass

        class Plan:
            turnos = [1]

        class Falso(AccionesAnalisis):
            def __init__(self):
                self.panel = Panel()
                self.plan_turnos = Plan()
                self._mapa_turnos = mapa
                self._redes_turnos = list(redes)
                self._adt_turnos = ["x"]
                self.llamadas = []

            def _calcular_por_turno(self, red, plan, mapa):
                self.llamadas.append(mapa)
                self._redes_turnos = [(1, red)]
                return ["nuevo"]

            def _publicar_turnos(self):
                pass

        return Falso()

    def test_se_rehacen_con_la_red_nueva(self):
        red = red_de(*capas_hidrante())
        p = self._plugin({"EA": "S05", "EB": "S06"})
        p._rehacer_turnos(red)
        self.assertEqual(p.llamadas, [{"EA": "S05", "EB": "S06"}])
        self.assertEqual(p._redes_turnos, [(1, red)])

    def test_si_la_red_cambio_de_forma_se_avisa(self):
        red = red_de(*capas_hidrante())
        p = self._plugin({"X1": "S1", "X2": "S2", "EA": "S05"})
        p._rehacer_turnos(red)
        self.assertEqual(p.llamadas, [])
        self.assertEqual(p._redes_turnos, [])
        self.assertTrue(any("vuelva a calcularlos" in t for _n, t in p.panel.log))

    def test_sin_turnos_calculados_no_hace_nada(self):
        p = self._plugin({"EA": "S05"}, redes=())
        p._rehacer_turnos(red_de(*capas_hidrante()))
        self.assertEqual(p.llamadas, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
