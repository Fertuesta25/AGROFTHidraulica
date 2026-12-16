"""Escribir miles de valores sin congelar QGIS.

    python3 tests/test_escritura_rapida.py

Los resultados del cálculo van directo al proveedor salvo lo que el búfer de
edición tenga pendiente; las escrituras grandes en el búfer se hacen con las
señales de la capa calladas y un solo aviso al final; y no se reescribe lo que
no cambia.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.gis import deshacer as dh            # noqa: E402


class Proveedor:
    def __init__(self):
        self.llamadas = []

    def changeAttributeValues(self, cambios):
        self.llamadas.append(cambios)
        return True


class Bufer:
    def __init__(self, cambiados=None, nuevos=None):
        self._c = cambiados or {}
        self._n = nuevos or {}

    def changedAttributeValues(self):
        return self._c

    def addedFeatures(self):
        return self._n


class Senal:
    def __init__(self):
        self.veces = 0

    def emit(self, *_a):
        self.veces += 1


class CapaFalsa:
    def __init__(self, editable=True, bufer=None):
        self.editable = editable
        self.bufer = bufer or Bufer()
        self.prov = Proveedor()
        self.en_bufer = []
        self.bloqueada = False
        self.bloqueos = []
        self.layerModified = Senal()
        self.dataChanged = Senal()
        self.repintados = 0

    # lo que miran `en_edicion` y `Escritura`
    def isEditable(self):
        return self.editable

    def dataProvider(self):
        return self.prov

    def editBuffer(self):
        return self.bufer

    def beginEditCommand(self, _t):
        pass

    def endEditCommand(self):
        pass

    def destroyEditCommand(self):
        pass

    def changeAttributeValue(self, fid, i, v, *_a):
        self.en_bufer.append((fid, i, v, self.bloqueada))
        return True

    def addFeature(self, f):
        self.en_bufer.append(("alta", f, None, self.bloqueada))
        return True

    def blockSignals(self, b):
        antes, self.bloqueada = self.bloqueada, b
        self.bloqueos.append(b)
        return antes

    def triggerRepaint(self):
        self.repintados += 1


class TestResultados(unittest.TestCase):

    def test_sin_edicion_todo_al_proveedor_de_una_vez(self):
        capa = CapaFalsa(editable=False)
        dh.EscrituraResultados(capa).changeAttributeValues({1: {0: 1.0}, 2: {0: 2.0}})
        self.assertEqual(capa.prov.llamadas, [{1: {0: 1.0}, 2: {0: 2.0}}])
        self.assertEqual(capa.en_bufer, [])

    def test_en_edicion_solo_lo_pendiente_va_al_bufer(self):
        capa = CapaFalsa(bufer=Bufer(cambiados={5: {2: 9.0}}, nuevos={-1: object()}))
        dh.EscrituraResultados(capa).changeAttributeValues({
            5: {2: 1.0, 3: 1.0},        # el 2 lo editó el usuario: búfer; el 3 no
            7: {2: 1.0},                # nada pendiente: proveedor
            -1: {2: 1.0},               # recién dibujado: solo existe en el búfer
        })
        self.assertEqual(capa.prov.llamadas, [{5: {3: 1.0}, 7: {2: 1.0}}])
        self.assertEqual(sorted((f, i) for f, i, _v, _b in capa.en_bufer), [(-1, 2), (5, 2)])

    def test_sin_poder_mirar_el_bufer_se_escribe_como_antes(self):
        capa = CapaFalsa()
        capa.editBuffer = lambda: None
        dh.EscrituraResultados(capa).changeAttributeValues({1: {0: 1.0}})
        self.assertEqual(capa.prov.llamadas, [])
        self.assertEqual(len(capa.en_bufer), 1)


class TestSenalesCalladas(unittest.TestCase):

    def test_muchos_valores_se_escriben_en_silencio_y_se_avisa_una_vez(self):
        capa = CapaFalsa()
        cambios = {fid: {0: 1.0, 1: 2.0} for fid in range(400)}
        dh.Escritura(capa).changeAttributeValues(cambios)
        self.assertEqual(len(capa.en_bufer), 800)
        self.assertTrue(all(bloq for *_x, bloq in capa.en_bufer))
        self.assertFalse(capa.bloqueada, "la capa tiene que quedar con sus señales")
        self.assertEqual(capa.layerModified.veces, 1)
        self.assertEqual(capa.dataChanged.veces, 1)

    def test_pocos_valores_no_se_callan(self):
        capa = CapaFalsa()
        dh.Escritura(capa).changeAttributeValues({1: {0: 1.0}})
        self.assertEqual(capa.bloqueos, [])
        self.assertEqual(capa.dataChanged.veces, 0)

    def test_muchas_altas_tambien(self):
        capa = CapaFalsa()
        dh.Escritura(capa).addFeatures([object() for _ in range(dh.Escritura.MUCHOS)])
        self.assertTrue(all(bloq for *_x, bloq in capa.en_bufer))
        self.assertEqual(capa.dataChanged.veces, 1)
        self.assertFalse(capa.bloqueada)

    def test_un_error_no_deja_la_capa_muda(self):
        capa = CapaFalsa()

        def falla(*_a):
            raise RuntimeError("capa rota")

        capa.changeAttributeValue = falla
        with self.assertRaises(RuntimeError):
            dh.Escritura(capa).changeAttributeValues({i: {0: 1} for i in range(400)})
        self.assertFalse(capa.bloqueada)


class TestSoloLoQueCambia(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import dobles_qgis

        dobles_qgis.instalar()
        dobles_qgis.instalar_pyqt()

    def test_volcar_dos_veces_no_escribe_la_segunda(self):
        from agroft_hidraulica.gis import resultados as res_mod
        from agroft_hidraulica.tests.test_resultados import red_calculada
        from agroft_hidraulica.tests.test_generadores import _capas

        red = red_calculada()
        nodos, tramos = _capas()
        from dobles_qgis import Feature, PuntoXY, Geometria

        for n in red.nodos.values():
            f = Feature(nodos.fields())
            f.setGeometry(Geometria.fromPointXY(PuntoXY(n.x, n.y)))
            f["id"] = n.id
            nodos.dataProvider().addFeatures([f])
        for t in red.tramos.values():
            f = Feature(tramos.fields())
            f["id"] = t.id
            tramos.dataProvider().addFeatures([f])
        primero = res_mod.volcar_resultados(nodos, tramos, red)
        self.assertGreater(primero[0], 0)
        self.assertGreater(primero[1], 0)
        self.assertEqual(res_mod.volcar_resultados(nodos, tramos, red), (0, 0))

    def test_igual_trata_null_y_numeros(self):
        from agroft_hidraulica.gis import resultados as res_mod

        class Nulo:
            def isNull(self):
                return True

        self.assertTrue(res_mod._igual(Nulo(), None))
        self.assertTrue(res_mod._igual(1, 1.0))
        self.assertFalse(res_mod._igual(1.0, 1.001))
        self.assertFalse(res_mod._igual(None, 0.0))
        self.assertTrue(res_mod._igual("PVC", "PVC"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
