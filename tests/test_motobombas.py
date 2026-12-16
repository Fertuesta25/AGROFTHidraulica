"""Motobombas: catálogo, selección con el acelerador y la carga del motor.

    python3 tests/test_motobombas.py

Caso: riego por aspersión de pastos en 4 turnos (VYR-802 AG, 12 × 12 m), con
la MAPH-13/3G (Honda GX390, 13 HP) de Coronel Import.
"""

from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from agroft_hidraulica.core import bomba as b                     # noqa: E402
from agroft_hidraulica.core import motobombas as mb               # noqa: E402

H_ESTATICA = 3.0 + 33.02 + 2.15        # desnivel + presión de operación + margen


def turnos(*filas):
    return [b.Sistema(f"T{i}", adt, q / 3600.0, H_ESTATICA) for i, (q, adt) in enumerate(filas, 1)]


CUATRO = turnos((32.96, 44.67), (29.87, 44.52), (25.75, 44.78), (26.78, 45.22))
TRES = turnos((39.1, 45.48), (41.2, 46.69), (36.0, 46.5))


class TestCatalogo(unittest.TestCase):

    def test_maph(self):
        c = next(c for c in mb.curvas() if c.nombre == "Honda MAPH-13/3G")
        self.assertEqual(c.problemas(), [])
        self.assertTrue(c.de_fabrica and c.regulable)
        self.assertEqual((c.combustible, c.rpm, c.consumo_lh), ("gasolina", 3600.0, 3.7))
        self.assertAlmostEqual(c.h0(), 69.0)                    # «descarga máx. 69 m»
        self.assertAlmostEqual(c.q_max() * 3600, 58.0, delta=0.1)   # «58 m³/h»
        self.assertAlmostEqual(c.potencia_kw, 9.69, places=2)   # 13 HP
        self.assertIn("acelerador", c.ficha)

    def test_json(self):
        c = mb.curvas()[0]
        d = b.CurvaBomba.from_dict(c.to_dict())
        self.assertEqual((d.combustible, d.rpm, d.consumo_lh), (c.combustible, c.rpm, c.consumo_lh))
        # una curva guardada antes (sin estos campos) sigue siendo eléctrica
        viejo = c.to_dict()
        for k in ("combustible", "rpm", "consumo_lh"):
            viejo.pop(k)
        self.assertFalse(b.CurvaBomba.from_dict(viejo).regulable)

    def test_en_el_almacen(self):
        try:
            from agroft_hidraulica.gis import almacen
        except ImportError:                # sin QGIS: el almacén importa qgis.core
            self.skipTest("sin QGIS")
        nombres = {c.nombre for c in almacen.catalogos_de_fabrica()}
        self.assertIn("Honda MAPH-13/3G", nombres)
        self.assertIn("F 50/250C", nombres)


class TestSeleccion(unittest.TestCase):

    def maph(self):
        return mb.curvas()[0]

    def test_cuatro_turnos_con_acelerador(self):
        cand = b.seleccionar_bombas([self.maph()], CUATRO)
        self.assertEqual(len(cand), 1)
        c = cand[0]
        # el turno más exigente (T1) queda justo: el resto, algo más holgado
        self.assertTrue(0.88 < c.velocidad < 0.93, c.velocidad)
        self.assertAlmostEqual(c.peor_desvio, 0.0, delta=0.005)
        self.assertLess(c.mayor_desvio, b.TOLERANCIA_HOLGADA)
        self.assertAlmostEqual(c.rpm, 3600 * c.velocidad)
        nota = b.nota_motobomba(c)
        self.assertIn("acelerador", nota)
        self.assertIn("rpm", nota)
        self.assertNotIn("plena carga", nota)    # unos 4 kW de 9.7: va holgado

    def test_a_plena_marcha_sobraria(self):
        """La misma curva sin acelerador (una electrobomba) se descarta: sobra."""
        electrica = replace(self.maph(), combustible="")
        self.assertEqual(b.seleccionar_bombas([electrica], CUATRO), [])

    def test_tres_turnos_motor_cargado(self):
        cand = b.seleccionar_bombas([self.maph()], TRES)
        self.assertEqual(len(cand), 1)
        c = cand[0]
        self.assertGreater(c.velocidad, 0.97)        # casi a plena marcha
        self.assertIn("plena carga", b.nota_motobomba(c))   # 5.3 kW de 9.7
        texto = b.texto_seleccion(cand, "motobombas")
        self.assertIn("MAPH-13/3G", texto)
        self.assertIn("Motobomba", texto)

    def test_velocidad_justa_no_baja_del_minimo(self):
        poco = [b.Sistema("T1", 20.0, 5.0 / 3600.0, 10.0)]
        self.assertEqual(b.velocidad_justa(self.maph(), poco), b.VELOCIDAD_MIN_MOTOBOMBA)

    def test_no_llega(self):
        mucho = turnos((70.0, 50.0))
        self.assertEqual(b.velocidad_justa(self.maph(), mucho), 1.0)
        self.assertEqual(b.seleccionar_bombas([self.maph()], mucho), [])

    def test_carga_del_motor(self):
        c = self.maph()
        self.assertAlmostEqual(b.carga_del_motor(c, 33.0 / 3600, 44.7), 0.4146, places=3)
        self.assertEqual(b.carga_del_motor(replace(c, potencia_kw=0.0), 0.01, 40), 0.0)


class TestVelocidadHeredada(unittest.TestCase):
    """Cambiar de bomba sin tocar el giro: la de antes iba al 90 %."""

    def test_avisa(self):
        from agroft_hidraulica.core import bombas_pedrollo as bp
        c = next(x for x in bp.curvas() if x.nombre == "F 100/250B")
        aviso = b.aviso_velocidad_reducida(c, 0.8995, 63.76, 0.06116, 31.9)
        self.assertIn("90 %", aviso)
        self.assertIn("vel_bomba", aviso)
        self.assertEqual(b.aviso_velocidad_reducida(c, 1.0, 63.76, 0.06116, 31.9), "")
        # al 97 % todavía llega: no hay aviso
        self.assertEqual(b.aviso_velocidad_reducida(c, 0.985, 63.76, 0.06116, 31.9), "")


if __name__ == "__main__":
    unittest.main()
