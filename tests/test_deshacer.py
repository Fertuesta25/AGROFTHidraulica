"""Ediciones que se deshacen con Ctrl+Z, en una capa y en las dos a la vez.

    python3 tests/test_deshacer.py

El doble de capa lleva una pila de deshacer con la aritmética de QUndoStack y
exige `startEditing()` antes de escribir por el búfer, como QGIS: escribir en
una capa que no está en edición falla en vez de pasar en silencio.
"""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dobles_qgis import (                                       # noqa: E402
    CAMPOS_NODOS,
    CAMPOS_TRAMOS,
    Capa,
    Feature,
    instalar,
    instalar_pyqt,
)

instalar()
instalar_pyqt()
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from agroft_hidraulica.gis import deshacer as dh                # noqa: E402
from agroft_hidraulica.gis import edicion as ed                 # noqa: E402

import test_edicion as te                                       # noqa: E402


def nodo(capa, nid):
    f = Feature(capa.campos)
    f["id"] = nid
    return f


def ids(capa):
    return sorted(f["id"] for f in capa.getFeatures())


class TestEscritura(unittest.TestCase):

    def setUp(self):
        self.capa = Capa(CAMPOS_NODOS, "red_nodos")

    def test_fuera_de_un_paso_escribe_el_proveedor(self):
        self.assertIs(dh.escritura(self.capa), self.capa.dataProvider())
        dh.escritura(self.capa).addFeatures([nodo(self.capa, "A")])
        self.assertFalse(self.capa.isEditable())
        self.assertEqual(self.capa.pila.count(), 0)

    def test_dentro_de_un_paso_escribe_el_bufer(self):
        with dh.paso("Dibujar"):
            esc = dh.escritura(self.capa)
            self.assertIsInstance(esc, dh.Escritura)
            ok, nuevos = esc.addFeatures([nodo(self.capa, "A"), nodo(self.capa, "B")])
        self.assertTrue(ok)
        self.assertEqual(len(nuevos), 2)
        self.assertTrue(self.capa.isEditable(), "queda en edición, como en QGIS")
        self.assertEqual(self.capa.pila.count(), 1)
        self.assertEqual(self.capa.pila.text(0), "Dibujar")

    def test_un_paso_se_deshace_entero_y_se_rehace(self):
        with dh.paso("Dibujar"):
            dh.escritura(self.capa).addFeatures([nodo(self.capa, "A")])
            fid = self.capa.features[0].id()
            dh.escritura(self.capa).changeAttributeValues(
                {fid: {self.capa.campos.names().index("cota"): 12.5}}
            )
        self.capa.pila.undo()
        self.assertEqual(ids(self.capa), [])
        self.capa.pila.redo()
        self.assertEqual(ids(self.capa), ["A"])
        self.assertEqual(self.capa.features[0]["cota"], 12.5)

    def test_si_no_se_escribe_nada_no_queda_rastro(self):
        with dh.paso("Cancelado"):
            pass
        self.assertFalse(self.capa.isEditable())
        self.assertEqual(self.capa.pila.count(), 0)

    def test_los_pasos_anidados_son_uno(self):
        with dh.paso("Fuera"):
            dh.escritura(self.capa).addFeatures([nodo(self.capa, "A")])
            with dh.paso("Dentro"):
                dh.escritura(self.capa).addFeatures([nodo(self.capa, "B")])
        self.assertEqual(self.capa.pila.count(), 1)
        self.assertEqual(self.capa.pila.text(0), "Fuera")
        self.assertEqual(self.capa.comandos_anidados, 0)

    def test_un_error_deshace_lo_escrito_y_se_propaga(self):
        with self.assertRaises(ValueError):
            with dh.paso("Roto"):
                dh.escritura(self.capa).addFeatures([nodo(self.capa, "A")])
                raise ValueError("a medio camino")
        self.assertEqual(ids(self.capa), [])
        self.assertEqual(self.capa.pila.count(), 0)
        self.assertIsNone(dh.paso_activo())

    def test_deshacible_false_fuerza_el_proveedor(self):
        with dh.paso("Sembrar"):
            self.assertIs(dh.escritura(self.capa, deshacible=False),
                          self.capa.dataProvider())
        self.assertFalse(self.capa.isEditable())

    def test_una_capa_de_solo_lectura_escribe_el_proveedor(self):
        self.capa.solo_lectura = True
        with dh.paso("Dibujar"):
            self.assertIs(dh.escritura(self.capa), self.capa.dataProvider())

    def test_lo_que_no_es_capa_no_revienta(self):
        with dh.paso("Nada"):
            self.assertIsNone(dh.paso_activo().unir(object()) or None)

    def test_fuera_de_paso_con_la_capa_en_edicion_cada_llamada_es_un_paso(self):
        """Sin esto QGIS apilaría un Ctrl+Z por atributo."""
        self.capa.startEditing()
        dh.escritura(self.capa).addFeatures([nodo(self.capa, "A"), nodo(self.capa, "B")])
        indice = self.capa.campos.names().index("cota")
        dh.escritura(self.capa).changeAttributeValues(
            {f.id(): {indice: 1.0} for f in self.capa.features}
        )
        self.assertEqual(self.capa.pila.count(), 2)

    def test_la_escritura_delega_lo_demas_en_el_proveedor(self):
        self.capa.startEditing()
        self.assertEqual(dh.escritura(self.capa).name(), "ogr")


class TestEnlace(unittest.TestCase):
    """Ctrl+Z actúa sobre la capa activa; el enlace arrastra a la otra."""

    def setUp(self):
        self.nodos = Capa(CAMPOS_NODOS, "red_nodos")
        self.tramos = Capa(CAMPOS_TRAMOS, "red_tramos")
        self.enlace = dh.EnlaceDeshacer()

    def tearDown(self):
        self.enlace.olvidar()

    def _dibujar(self, sufijo):
        with dh.paso(f"Dibujar {sufijo}", self.enlace):
            dh.escritura(self.nodos).addFeatures([nodo(self.nodos, f"N{sufijo}")])
            t = Feature(self.tramos.campos)
            t["id"] = f"T{sufijo}"
            dh.escritura(self.tramos).addFeatures([t])

    def test_deshacer_en_una_capa_deshace_en_la_otra(self):
        self._dibujar(1)
        self.nodos.pila.undo()
        self.assertEqual(ids(self.nodos), [])
        self.assertEqual(ids(self.tramos), [], "el tramo no puede quedar colgando")

    def test_rehacer_tambien_va_junto(self):
        self._dibujar(1)
        self.tramos.pila.undo()
        self.assertEqual(ids(self.nodos), [])
        self.tramos.pila.redo()
        self.assertEqual(ids(self.nodos), ["N1"])
        self.assertEqual(ids(self.tramos), ["T1"])

    def test_varios_pasos_se_deshacen_de_a_uno(self):
        self._dibujar(1)
        self._dibujar(2)
        self.nodos.pila.undo()
        self.assertEqual(ids(self.nodos), ["N1"])
        self.assertEqual(ids(self.tramos), ["T1"])
        self.tramos.pila.undo()
        self.assertEqual(ids(self.nodos), [])

    def test_guardar_una_capa_no_deshace_la_otra(self):
        """QGIS vacía la pila al guardar: eso no es un Ctrl+Z."""
        self._dibujar(1)
        self.nodos.commitChanges()
        self.assertEqual(ids(self.tramos), ["T1"])
        self.assertEqual(self.tramos.pila.index(), 1)

    def test_olvidar_desconecta(self):
        self._dibujar(1)
        self.enlace.olvidar()
        self.nodos.pila.undo()
        self.assertEqual(ids(self.tramos), ["T1"])

    def test_salir_de_qgis_con_la_capa_ya_borrada(self):
        """QGIS borra las capas antes de descargar el plugin.

        Desconectar entonces una señal de la capa muerta tumbaba QGIS con un
        access violation. Al avisar la capa de que se borra, el enlace la
        suelta, y al descargar ya no la toca.
        """
        from dobles_qgis import SenalSimple

        tocadas = []
        for capa in (self.nodos, self.tramos):
            capa.willBeDeleted = SenalSimple()
        self._dibujar(1)
        for capa in (self.nodos, self.tramos):
            # a partir de aquí, cualquier señal de la capa «revienta»
            capa.willBeDeleted.emit()

            class Muerta:
                def __getattr__(self, nombre, capa=capa):
                    tocadas.append(capa.name())
                    raise AssertionError("se tocó una capa borrada")

            capa.beforeRollBack = capa.afterRollBack = Muerta()
        self.assertEqual(self.enlace._grupos, [])
        self.enlace.olvidar()
        self.assertEqual(tocadas, [])

    def test_una_capa_borrada_no_estorba_a_las_demas(self):
        self.nodos.willBeDeleted = __import__('dobles_qgis').SenalSimple()
        self._dibujar(1)
        self.nodos.willBeDeleted.emit()
        self.assertEqual(self.enlace._grupos, [])
        self.assertNotIn(id(self.nodos.pila), self.enlace._conectadas)
        self.assertIn(id(self.tramos.pila), self.enlace._conectadas)

    def test_editar_encima_de_un_paso_deshecho_lo_olvida(self):
        """La pila descarta el paso deshecho; su índice vuelve con otro comando.

        Sin comparar el comando, una edición nueva que devolviera la pila de
        nodos al mismo índice haría rehacer el tramo del paso viejo.
        """
        self._dibujar(1)
        self.nodos.pila.undo()                       # se deshace en las dos
        self.assertEqual(ids(self.tramos), [])
        with dh.paso("Otro nodo", self.enlace):
            dh.escritura(self.nodos).addFeatures([nodo(self.nodos, "Z")])
        self.assertEqual(ids(self.tramos), [], "resucitó el tramo del paso viejo")
        self.assertEqual(ids(self.nodos), ["Z"])

    def test_no_arrastra_ediciones_posteriores_de_la_otra_capa(self):
        self._dibujar(1)
        with dh.paso("Solo un tramo", self.enlace):
            t = Feature(self.tramos.campos)
            t["id"] = "TX"
            dh.escritura(self.tramos).addFeatures([t])
        self.nodos.pila.undo()
        self.assertEqual(ids(self.nodos), [])
        self.assertEqual(ids(self.tramos), ["T1", "TX"],
                         "deshizo en tramos una edición que no era de este paso")

    def test_descartar_ediciones_no_arrastra_a_la_otra_capa(self):
        self._dibujar(1)
        self.nodos.rollBack()
        self.assertEqual(ids(self.nodos), [])
        self.assertEqual(ids(self.tramos), ["T1"])

    def test_un_paso_en_una_sola_capa_no_se_enlaza(self):
        with dh.paso("Solo nodos", self.enlace):
            dh.escritura(self.nodos).addFeatures([nodo(self.nodos, "X")])
        self.assertEqual(self.enlace._grupos, [])


class TestBorrarUnLateral(unittest.TestCase):
    """El caso de uso: borrar un lateral y recuperarlo con un Ctrl+Z."""

    def test_se_recupera_entero(self):
        nodos, tramos = te.lateral(n=3)
        red = te.red_de(nodos, tramos)
        antes_n, antes_t = ids(nodos), ids(tramos)
        enlace = dh.EnlaceDeshacer()
        with dh.paso("Borrar el lateral", enlace):
            ed.borrar_cadena(nodos, tramos, red, ["T1", "T2", "T3"])
        self.assertEqual(ids(nodos), ["F1"])
        nodos.pila.undo()                    # Ctrl+Z con la capa de nodos activa
        self.assertEqual(ids(nodos), antes_n)
        self.assertEqual(ids(tramos), antes_t)
        enlace.olvidar()


if __name__ == "__main__":
    unittest.main(verbosity=2)
