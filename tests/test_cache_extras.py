# -*- coding: utf-8 -*-
"""Ventosas y golpe de ariete guardados junto al GeoPackage, y la estimación
del ariete que ya no da presiones imposibles (0.121.0)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import ariete as ar                    # noqa: E402
from agroft_hidraulica.core import cache_extras as ce              # noqa: E402
from agroft_hidraulica.core import transitorio as tr               # noqa: E402
from agroft_hidraulica.core import ventosas as ven                 # noqa: E402
from agroft_hidraulica.tests.test_transitorio import caso          # noqa: E402


class TestExtras(unittest.TestCase):

    def _ventosas(self):
        return ven.ResultadoVentosas(
            accesorios=[
                ven.Accesorio(ven.VENTOSA, "punto alto", 10.0, 20.0, 105.0, "M1", 400.0,
                              dn="DN 50", antigolpe=True, clase=ven.COMBINADA),
                ven.Accesorio(ven.PURGA, "punto bajo", 30.0, 40.0, 95.0, "M1", 900.0),
            ], recorridos=1, longitud_m=2000.0, mensajes=["una nota"])

    def test_ida_y_vuelta(self):
        red, e = caso()
        sim = tr.simular(red, e)
        info = {"turnos": [("T1", e.largo, sim.p_min.p_min, sim.p_max.p_max, 3, None)],
                "peor": "T1", "pn_min": e.pn_min, "calderin_l": 4223.0}
        datos = ce.a_dict("abc", self._ventosas(), {"T1": sim}, info)
        with tempfile.TemporaryDirectory() as d:
            ruta = ce.ruta_para(os.path.join(d, "red.gpkg"))
            self.assertTrue(ruta.endswith("red_extras.json"))
            ce.guardar(ruta, datos)
            self.assertIsNone(ce.cargar(ruta, "otra huella"))       # de otra red
            leido = ce.cargar(ruta, "abc")
        v = ce.ventosas_de(leido)
        self.assertEqual(len(v.accesorios), 2)
        self.assertEqual(v.accesorios[0].clase, ven.COMBINADA)
        self.assertEqual(v.accesorios[0].simbolo, "◐")
        self.assertTrue(v.accesorios[0].antigolpe)
        self.assertEqual(v.cuantas(ven.PURGA), 1)
        t = ce.transitorios_de(leido)["T1"]
        self.assertEqual(len(t.puntos), len(sim.puntos))
        self.assertAlmostEqual(t.p_min.p_min, sim.p_min.p_min)
        self.assertAlmostEqual(t.p_max.p_max, sim.p_max.p_max)
        self.assertEqual(t.separacion, sim.separacion)
        self.assertEqual(t.modelo_bomba, sim.modelo_bomba)
        self.assertIn("Golpe de ariete", tr.texto(t))
        i = ce.info_de(leido)
        self.assertEqual(i["peor"], "T1")
        self.assertEqual(i["calderin_l"], 4223.0)
        self.assertIsInstance(i["turnos"][0], tuple)

    def test_lo_revisado_va_y_vuelve(self):
        """Verificación, presión nominal y ariete, programa y memoria (0.121.1)."""
        from datetime import datetime

        ahora = datetime(2026, 12, 11, 8, 16, 30)
        estado = {"verificacion": (ahora, 3), "presiones": (ahora, 16),
                  "tiempo_cierre": 12.5, "programa": ahora, "memoria": None}
        datos = ce.a_dict("abc", estado=estado)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "red_extras.json")
            ce.guardar(ruta, datos)
            e = ce.estado_de(ce.cargar(ruta, "abc"))
        self.assertEqual(e["verificacion"], (ahora, 3))
        self.assertEqual(e["presiones"], (ahora, 16))
        self.assertEqual(e["tiempo_cierre"], 12.5)
        self.assertEqual(e["programa"], ahora)
        self.assertNotIn("memoria", e)
        # sin estado, o con uno roto, nada
        self.assertEqual(ce.estado_de(ce.a_dict("abc")), {})
        self.assertEqual(ce.estado_de({"estado": {"verificacion": ["ayer", "x"],
                                                  "programa": "no es fecha"}}), {})

    def test_la_hora_lleva_fecha_si_no_es_de_hoy(self):
        from datetime import datetime, timedelta
        try:
            from agroft_hidraulica.acciones import tablero
        except Exception:  # noqa: BLE001  sin QGIS ni sus dobles
            self.skipTest("sin la interfaz")
        hoy = datetime.now().replace(hour=8, minute=16)
        self.assertEqual(tablero._cuando(hoy), "a las 08:16")
        ayer = hoy - timedelta(days=1)
        self.assertEqual(tablero._cuando(ayer), f"el {ayer:%d/%m} a las 08:16")
        self.assertEqual(tablero._cuando(None), "")

    def test_sin_nada_que_guardar(self):
        datos = ce.a_dict("abc")
        self.assertIsNone(ce.ventosas_de(datos))
        self.assertEqual(ce.transitorios_de(datos), {})
        self.assertIsNone(ce.info_de(datos))
        self.assertIsNone(ce.cargar("/no/existe.json"))

    def test_archivo_roto_no_rompe(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x_extras.json")
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("{no es json")
            self.assertIsNone(ce.cargar(ruta))
        self.assertIsNone(ce.ventosas_de({"ventosas": {"accesorios": [{"tipo": "ventosa"}]}}))
        self.assertEqual(ce.transitorios_de({"transitorios": {"T1": {"puntos": [{"s": 1}]}}}), {})


class TestEstimacionSinPresionesImposibles(unittest.TestCase):

    def test_no_baja_de_la_presion_de_vapor(self):
        red, e = caso()
        # la fórmula pide mucho menos de lo que el agua aguanta líquida
        self.assertLess(e.p_min_teorica, e.p_vapor)
        self.assertTrue(e.separa_columna)
        self.assertAlmostEqual(e.p_min_sin_proteccion, e.p_vapor)
        self.assertGreaterEqual(e.p_min, e.p_vapor)
        self.assertIn("separación de columna", e.texto_p_min())
        html = ar.tabla_html([e])
        self.assertIn("(vapor)", html)
        self.assertNotIn(f"{e.p_min_teorica:.1f}", html)

    def test_la_presion_de_vapor_es_la_del_sitio(self):
        red, e = caso()
        self.assertAlmostEqual(e.p_vapor, -9.97, delta=0.05)      # cota 100 m
        for n in red.nodos.values():
            n.cota = (n.cota or 0.0) + 3000.0
        alto = next(x for x in ar.analizar(red) if x.es_parada)
        self.assertAlmostEqual(alto.p_vapor, -6.9, delta=0.15)

    def test_si_no_llega_al_vapor_se_da_la_de_la_formula(self):
        red, e = caso(h=150.0)
        e.sobrepresion = 5.0
        self.assertFalse(e.separa_columna)
        self.assertAlmostEqual(e.p_min_sin_proteccion, e.p_min_teorica)
        self.assertNotIn("vapor", e.texto_p_min())

    def test_la_ventosa_de_la_estimacion_es_la_de_la_simulacion(self):
        from agroft_hidraulica.core import proteccion_ariete as pa
        self.assertEqual(ar.P_VENTOSA, pa.P_MIN_VENTOSAS)
        self.assertEqual(ar.P_VENTOSA, tr.P_VENTOSA)


if __name__ == "__main__":
    unittest.main()
