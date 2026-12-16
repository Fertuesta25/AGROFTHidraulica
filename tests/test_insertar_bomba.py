"""Elegir la bomba e insertarla en la red, con el cabezal como válvula GPV.

    python3 tests/test_insertar_bomba.py

El caso de partida es el del proyecto de uva de 48 ha: un reservorio con el
agua a ras del terreno y ninguna bomba dibujada. Después de la ADT, la bomba
elegida tiene que quedar en la red para que EPANET calcule las presiones con
ella, y con el cabezal delante, que si no EPANET no sabe que hay filtros.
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

from agroft_hidraulica.core import adt as adt_mod              # noqa: E402
from agroft_hidraulica.core import cabezal as cab              # noqa: E402
from agroft_hidraulica.core import epanet as ep_mod            # noqa: E402
from agroft_hidraulica.core import geometria as geo            # noqa: E402
from agroft_hidraulica.core.bomba import CurvaBomba            # noqa: E402
from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto  # noqa: E402
from agroft_hidraulica.core.red import (                       # noqa: E402
    ModoEmisor,
    TipoNodo,
    TipoTramo,
    TipoValvula,
)
from agroft_hidraulica.gis import constructor                  # noqa: E402
from agroft_hidraulica.gis import insertar_bomba as ins        # noqa: E402

CATALOGO = catalogo_emisores_por_defecto()
GOTERO = CATALOGO.buscar("Gotero NC 2 L/h")
N_EMIS = 1500                         # emisores que representa el nodo final
HAY_MOTOR = ep_mod.detectar_motor().disponible


def _nodo(capa, nid, x, y, tipo=TipoNodo.UNION, cota=100.0, **extra):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPointXY(PuntoXY(x, y)))
    f["id"], f["tipo"], f["cota"] = nid, tipo.value, cota
    for k, v in extra.items():
        f[k] = v
    capa.dataProvider().addFeatures([f])


def _tubo(capa, tid, a, b, pts, di=100.0):
    f = Feature(capa.fields())
    f.setGeometry(Geometria.fromPolylineXY([PuntoXY(*p) for p in pts]))
    f["id"], f["tipo"], f["nodo_ini"], f["nodo_fin"] = tid, "matriz", a, b
    f["longitud"] = round(geo.longitud(pts), 3)
    f["material"], f["di_mm"], f["c_hw"], f["rug_mm"], f["abierto"] = "PVC", di, 150.0, 0.0015, 1
    capa.dataProvider().addFeatures([f])


def red_capas(al_reves=False, dos_fuentes=False, dos_salidas=False):
    """Reservorio R1 con el agua a ras (cota 100), matriz C1 de 100 m y, al
    final, un nodo con 1500 goteros de 2 L/h (0.83 L/s)."""
    nodos, tramos = Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")
    _nodo(nodos, "R1", 0.0, 0.0, TipoNodo.RESERVORIO, carga_fija=100.0)
    _nodo(nodos, "E1", 0.0, 100.0, TipoNodo.EMISOR, emisor=GOTERO.nombre,
          q_nom_lh=GOTERO.q_nom_lh * N_EMIS, n_emis=N_EMIS)
    if al_reves:
        _tubo(tramos, "C1", "E1", "R1", [(0.0, 100.0), (0.0, 0.0)])
    else:
        _tubo(tramos, "C1", "R1", "E1", [(0.0, 0.0), (0.0, 100.0)])
    if dos_fuentes:
        _nodo(nodos, "R2", 50.0, 100.0, TipoNodo.RESERVORIO, carga_fija=100.0)
        _tubo(tramos, "C9", "R2", "E1", [(50.0, 100.0), (0.0, 100.0)])
    if dos_salidas:
        _nodo(nodos, "E2", 50.0, 0.0, TipoNodo.EMISOR, emisor=GOTERO.nombre,
              q_nom_lh=GOTERO.q_nom_lh)
        _tubo(tramos, "C2", "R1", "E2", [(0.0, 0.0), (50.0, 0.0)])
    return nodos, tramos


def red_de(nodos, tramos):
    red, _avisos = constructor.construir_red(nodos, tramos, CATALOGO)
    red.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    return red


def por_id(capa):
    return {f["id"]: f for f in capa.features}


def bomba_de_ejemplo():
    # pasa por 0.83 L/s a 30 m
    return CurvaBomba.de_un_punto(N_EMIS * GOTERO.q_nom_m3s, 30.0, nombre="Prueba 30 m")


CABEZAL = [cab.Equipo("arena", "arena", True, 2.0, 0.0, 3.0),
           cab.Equipo("malla", "malla", True, 1.0, 0.0, 2.0)]   # 8 m sucio, fijos


class TestCurvaDelCabezal(unittest.TestCase):

    def test_empieza_en_cero_y_sube(self):
        c = cab.curva_de_perdida(CABEZAL, 10.0, 20.0)
        self.assertEqual(c[0], (0.0, 0.0))
        qs = [q for q, _h in c]
        hs = [h for _q, h in c]
        self.assertEqual(qs, sorted(qs))
        self.assertEqual(hs, sorted(hs))
        self.assertAlmostEqual(c[4][0], 10.0)          # el punto de diseño
        self.assertAlmostEqual(c[4][1], 8.0)           # arena 5 + malla 3, sucios
        self.assertAlmostEqual(c[-1][0], 16.0)          # hasta 1.6 veces

    def test_con_succion(self):
        class Succion:
            def perdida(self, q_m3s):
                return 2.0 * (q_m3s / 0.010) ** 2
        c = cab.curva_de_perdida(CABEZAL, 10.0, 20.0, Succion())
        self.assertAlmostEqual(c[4][1], 10.0)

    def test_cuadratica(self):
        e = [cab.Equipo("f", "filtro", True, 4.0, 10.0, 0.0)]
        c = dict(cab.curva_de_perdida(e, 10.0, 0.0))
        self.assertAlmostEqual(c[5.0], 1.0)
        self.assertAlmostEqual(c[10.0], 4.0)

    def test_texto_ida_y_vuelta(self):
        c = cab.curva_de_perdida(CABEZAL, 10.0, 20.0)
        self.assertEqual(constructor._puntos_de_texto(cab.curva_a_texto(c)), c)


class TestLugar(unittest.TestCase):

    def test_sin_bomba(self):
        d = ins.lugar(red_de(*red_capas()))
        self.assertEqual((d.fuente, d.salida, d.bomba, d.error), ("R1", "C1", "", ""))

    def test_dos_fuentes(self):
        d = ins.lugar(red_de(*red_capas(dos_fuentes=True)))
        self.assertIn("2 fuentes", d.error)

    def test_dos_salidas(self):
        d = ins.lugar(red_de(*red_capas(dos_salidas=True)))
        self.assertIn("salen 2 tuberías", d.error)


class TestInsertar(unittest.TestCase):

    def _insertar(self, nodos, tramos, curva=None, con_cabezal=True):
        red = red_de(nodos, tramos)
        cc = cab.curva_de_perdida(CABEZAL, 0.83, 20.0) if con_cabezal else None
        return ins.insertar(nodos, tramos, red, curva or bomba_de_ejemplo(), 1.0, 0.7,
                            "", cc)

    def test_bomba_y_cabezal_en_la_red(self):
        nodos, tramos = red_capas()
        r = self._insertar(nodos, tramos)
        self.assertTrue(r.ok, r.mensajes)
        self.assertEqual((r.bomba, r.cabezal), ("BB1", "CAB1"))
        t = por_id(tramos)
        self.assertEqual(set(t), {"BB1", "CAB1", "C1"})
        b, c, m = t["BB1"], t["CAB1"], t["C1"]
        # fuente → bomba → cabezal → la matriz, que conserva su id
        self.assertEqual((b["nodo_ini"], b["tipo"]), ("R1", "bomba"))
        self.assertEqual(c["nodo_ini"], b["nodo_fin"])
        self.assertEqual(m["nodo_ini"], c["nodo_fin"])
        self.assertEqual(m["nodo_fin"], "E1")
        self.assertAlmostEqual(b["longitud"], 2.0)
        self.assertAlmostEqual(c["longitud"], 1.0)
        self.assertAlmostEqual(m["longitud"], 97.0)
        self.assertEqual((c["tipo"], c["valvula"]), ("valvula", "GPV"))
        self.assertTrue(c["curva_val"])
        self.assertEqual(c["diam_val"], 100.0)
        self.assertIsNone(b["material"])           # ya no es tubería
        self.assertEqual(m["material"], "PVC")

    def test_el_constructor_la_lee(self):
        nodos, tramos = red_capas()
        self._insertar(nodos, tramos)
        red = red_de(nodos, tramos)
        self.assertEqual(red.validar(), [])
        b, c = red.tramos["BB1"], red.tramos["CAB1"]
        self.assertTrue(b.es_bomba)
        self.assertFalse(b.bomba.vacia)
        self.assertEqual(c.valvula, TipoValvula.GPV)
        self.assertTrue(cab.es_tramo_cabezal(c))
        self.assertGreater(len(c.curva_valvula), 3)

    def test_tuberia_dibujada_al_reves(self):
        nodos, tramos = red_capas(al_reves=True)
        r = self._insertar(nodos, tramos)
        self.assertTrue(r.ok, r.mensajes)
        t = por_id(tramos)
        self.assertEqual(t["BB1"]["nodo_ini"], "R1")   # el agua sale de la fuente
        self.assertEqual(t["CAB1"]["nodo_ini"], t["BB1"]["nodo_fin"])
        self.assertIn(t["CAB1"]["nodo_fin"], (t["C1"]["nodo_ini"], t["C1"]["nodo_fin"]))
        self.assertEqual(red_de(nodos, tramos).validar(), [])

    def test_sin_cabezal(self):
        nodos, tramos = red_capas()
        r = self._insertar(nodos, tramos, con_cabezal=False)
        self.assertTrue(r.ok)
        self.assertEqual(r.cabezal, "")
        self.assertEqual(set(por_id(tramos)), {"BB1", "C1"})

    def test_otra_bomba_reemplaza_la_curva(self):
        nodos, tramos = red_capas()
        self._insertar(nodos, tramos)
        n_tramos, n_nodos = len(tramos.features), len(nodos.features)
        otra = CurvaBomba.de_un_punto(0.001, 40.0, nombre="Otra 40 m")
        r = self._insertar(nodos, tramos, curva=otra)
        self.assertTrue(r.ok, r.mensajes)
        self.assertTrue(r.reemplazo)
        self.assertEqual((r.bomba, r.cabezal), ("BB1", "CAB1"))
        self.assertEqual((len(tramos.features), len(nodos.features)), (n_tramos, n_nodos))
        self.assertEqual(por_id(tramos)["BB1"]["etiqueta"], "Otra 40 m")
        self.assertEqual(por_id(tramos)["BB1"]["curva"], otra.a_texto())

    def test_curva_vacia(self):
        nodos, tramos = red_capas()
        r = ins.insertar(nodos, tramos, red_de(nodos, tramos), CurvaBomba(), 1.0)
        self.assertFalse(r.ok)
        self.assertEqual(len(tramos.features), 1)


class TestDialogo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from qgis.PyQt.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_lista_elige_y_casillas(self):
        from agroft_hidraulica.gui.dialogo_insertar_bomba import (
            DialogoInsertarBomba, OpcionBomba)

        a = OpcionBomba("F 80/200B", bomba_de_ejemplo(), "Pedrollo F", 62.5, 31.3, 0.01, 30.0)
        b = OpcionBomba("A medida", bomba_de_ejemplo(), "a medida", 61.9, 31.1, 0.0)
        d = DialogoInsertarBomba(None, [a, b], 61.9, 31.1, hay_bomba="BB1")
        self.assertEqual(d.tabla.rowCount(), 2)
        self.assertEqual(d.tabla.item(0, 0).text(), "F 80/200B")
        self.assertEqual(d.tabla.item(0, 4).text(), "+1 %")
        self.assertIs(d.elegida(), a)
        d.tabla.selectRow(1)
        self.assertIs(d.elegida(), b)
        self.assertTrue(d.con_cabezal() and d.calcular())
        d.chk_cabezal.setChecked(False)
        self.assertFalse(d.con_cabezal())
        d.deleteLater()


class TestInpConRendimiento(unittest.TestCase):

    def test_el_rendimiento_va_como_curva(self):
        """EPANET pide el NOMBRE de una curva de rendimiento: con un número
        rechazaba el archivo entero (Error 206)."""
        import tempfile
        from agroft_hidraulica.core import inp as inp_mod

        nodos, tramos = red_capas()
        ins.insertar(nodos, tramos, red_de(nodos, tramos), bomba_de_ejemplo(), 1.0, 0.7)
        ruta = os.path.join(tempfile.mkdtemp(prefix="agroft_bomba_"), "r.inp")
        inp_mod.escribir_inp(red_de(nodos, tramos), ruta)
        texto = open(ruta, encoding="utf-8").read()
        bomba = [x.split() for x in texto.splitlines() if x.strip().startswith("Pump")]
        self.assertEqual(bomba, [["Pump", "BB1", "Efficiency", "E_BB1"]])
        self.assertIn("Global Efficiency  70.0", texto)      # la global sí es un número
        lineas = [x.split() for x in texto.splitlines() if x.strip().startswith("E_BB1")]
        self.assertEqual(len(lineas), 2)
        self.assertEqual({float(x[2]) for x in lineas}, {70.0})


@unittest.skipUnless(HAY_MOTOR, "sin motor EPANET")
class TestConEpanet(unittest.TestCase):

    def _calcular(self, con_cabezal):
        nodos, tramos = red_capas()
        q = N_EMIS * GOTERO.q_nom_m3s * 1000.0
        cc = cab.curva_de_perdida(CABEZAL, q, 20.0) if con_cabezal else None
        ins.insertar(nodos, tramos, red_de(nodos, tramos), bomba_de_ejemplo(), 1.0, 0.7,
                     "", cc)
        red = red_de(nodos, tramos)
        res = ep_mod.simular(red)
        self.assertTrue(res.ok, res.mensajes)
        return red

    def test_la_bomba_da_presion_y_el_cabezal_se_la_quita(self):
        sin = self._calcular(False)
        con = self._calcular(True)
        p_sin, p_con = sin.nodos["E1"].presion, con.nodos["E1"].presion
        # sin bomba la presión sería ~0 (agua a ras y mismo nivel): con ella, ~30 m
        self.assertGreater(p_sin, 25.0)
        # con caudal fijo, el cabezal quita justo su pérdida a ese caudal: 8 m
        self.assertAlmostEqual(p_sin - p_con, 8.0, delta=0.05)
        self.assertAlmostEqual(abs(con.tramos["CAB1"].hf), 8.0, delta=0.05)

    def test_la_adt_no_cuenta_el_cabezal_dos_veces(self):
        con = self._calcular(True)
        r = adt_mod.calcular_adt(con, cabezal=CABEZAL)
        conceptos = [c.concepto for c in r.componentes]
        self.assertNotIn("Cabezal de riego", conceptos)
        red_hf = [c.valor for c in r.componentes if c.concepto == "Pérdida en la red"][0]
        self.assertGreater(red_hf, 8.0)             # lleva dentro los 8 m del cabezal
        self.assertTrue(any("CAB1" in m for m in r.mensajes))
        # y sin cabezal en la red, se suma aparte como siempre
        sin = self._calcular(False)
        r2 = adt_mod.calcular_adt(sin, cabezal=CABEZAL)
        self.assertIn("Cabezal de riego", [c.concepto for c in r2.componentes])
        self.assertAlmostEqual(r.adt, r2.adt, delta=0.2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
