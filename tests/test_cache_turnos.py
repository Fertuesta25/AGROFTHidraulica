"""Resultados por turno guardados junto al GeoPackage, y la tarjeta del caudal."""

import os
import tempfile
import unittest
from dataclasses import dataclass

from agroft_hidraulica.core import cache_turnos as cache
from agroft_hidraulica.core import tablas as tb
from agroft_hidraulica.core.catalogo import Tuberia
from agroft_hidraulica.core.red import Nodo, Red, TipoNodo, TipoTramo, Tramo


def _red():
    red = Red()
    red.add_nodo(Nodo("R", TipoNodo.RESERVORIO, 0, 0, cota=400.0, carga_fija=410.0))
    red.add_nodo(Nodo("A", TipoNodo.UNION, 100, 0, cota=402.0))
    red.add_nodo(Nodo("B", TipoNodo.UNION, 200, 0, cota=404.0))
    tub = Tuberia("PVC", "C-5", "110 mm", 110.0, 104.6, 5.0, 150.0, 0.0015)
    red.add_tramo(Tramo("RA", TipoTramo.MATRIZ, "R", "A", 100.0, tuberia=tub))
    red.add_tramo(Tramo("AB", TipoTramo.MATRIZ, "A", "B", 100.0, tuberia=tub))
    return red


@dataclass
class _Res:
    numero: int
    presion_min: float = 0.0
    nodo_critico: str = ""
    motor: str = ""


class Huella(unittest.TestCase):
    def test_no_cambia_con_los_resultados(self):
        red = _red()
        h = cache.huella(red)
        red.nodos["A"].presion = 25.0
        red.tramos["AB"].caudal_m3s = 0.01
        self.assertEqual(cache.huella(red), h)

    def test_cambia_con_la_red(self):
        red = _red()
        h = cache.huella(red)
        red.tramos["AB"].longitud = 120.0
        self.assertNotEqual(cache.huella(red), h)
        red = _red()
        red.nodos["B"].cota = 405.0
        self.assertNotEqual(cache.huella(red), h)
        red = _red()
        red.tramos["AB"].tuberia = Tuberia("PVC", "C-5", "90 mm", 90.0, 85.6, 5.0, 150.0, 0.0015)
        self.assertNotEqual(cache.huella(red), h)


class IdaYVuelta(unittest.TestCase):
    def test_guardar_cargar_y_aplicar(self):
        red = _red()
        red.nodos["B"].presion, red.nodos["B"].carga = 21.5, 425.5
        red.tramos["AB"].caudal_m3s, red.tramos["AB"].velocidad = 0.0076, 0.88
        red.tramos["AB"].hf, red.tramos["AB"].grad_hidraulico = 0.75, 6.8
        asig = {"S01": 1, "S02": 2}
        datos = cache.a_dict(cache.huella(red), asig, "EPANET · epyt", [(1, red)],
                             [_Res(1, 21.5, "B", "epyt")])
        with tempfile.TemporaryDirectory() as d:
            ruta = cache.ruta_para(os.path.join(d, "red_uva.gpkg"))
            self.assertTrue(ruta.endswith("red_uva_turnos.json"))
            cache.guardar(ruta, datos)
            leidos = cache.cargar(ruta)
        self.assertIsNotNone(leidos)
        limpia = _red()
        self.assertEqual(cache.vale_para(leidos, cache.huella(limpia), asig), (True, ""))
        ok, motivo = cache.vale_para(leidos, cache.huella(limpia), {"S01": 2, "S02": 1})
        self.assertFalse(ok)
        self.assertIn("reparto", motivo)
        n = cache.aplicar(limpia, leidos["turnos"][0])
        self.assertEqual(n, 5)
        self.assertEqual(limpia.nodos["B"].presion, 21.5)
        self.assertEqual(limpia.tramos["AB"].velocidad, 0.88)
        self.assertTrue(cache.completo(leidos, [(1, limpia)]))
        self.assertFalse(cache.completo(leidos, [(2, limpia)]))
        res = cache.resultado_de(leidos["turnos"][0], _Res)
        self.assertEqual((res.numero, res.nodo_critico, res.motor), (1, "B", "epyt"))

    def test_archivo_roto_o_de_otra_version(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x_turnos.json")
            with open(ruta, "w") as f:
                f.write("{no es json")
            self.assertIsNone(cache.cargar(ruta))
            with open(ruta, "w") as f:
                f.write('{"version": 99, "turnos": []}')
            self.assertIsNone(cache.cargar(ruta))
            self.assertIsNone(cache.cargar(os.path.join(d, "no_existe.json")))


class TarjetaCaudal(unittest.TestCase):
    def test_con_turnos_da_el_caudal_del_turno(self):
        @dataclass
        class Comp:
            caudal_max_turno_ls: float = 61.16
            turno_caudal_max: int = 3
            caudal_simultaneo_ls: float = 244.6

        red = _red()
        t = tb.tarjetas(red, Comp())
        caudal = t[-1]
        self.assertEqual(caudal.titulo, "Caudal del turno")
        self.assertEqual(caudal.valor, "61.2 L/s")
        self.assertIn("T3", caudal.detalle)
        self.assertIn("244.6", caudal.detalle)

    def test_sin_turnos_sigue_siendo_el_total(self):
        self.assertEqual(tb.tarjetas(_red())[-1].titulo, "Caudal total")


if __name__ == "__main__":
    unittest.main()
