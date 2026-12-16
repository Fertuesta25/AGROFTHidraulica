"""Panel Presentación: turnos de cada tramo de la matriz, caudal por demanda y rótulos."""

import unittest

from agroft_hidraulica.core import presentacion as pres


def _red():
    """Fuente R, bomba R-A, matriz A-B, B-C (ramal 1), B-D (ramal 2); válvulas a S1..S3."""
    d = pres.Datos()
    T = pres.TramoP
    for t in (
        T("BB1", "bomba", "R", "A"),
        T("A-B", "matriz", "A", "B", di_mm=152),
        T("B-C", "matriz", "B", "C", di_mm=104.6),
        T("B-D", "matriz", "D", "B", di_mm=85.6),       # dibujado al revés: da igual
        T("X-Y", "matriz", "X", "Y"),                     # suelto, sin subunidades
        T("VA1", "valvula", "C", "C1", subunidad="S1"),
        T("VA2", "valvula", "C", "C2", subunidad="S2"),
        T("VA3", "valvula", "D", "D1", subunidad="S3"),
        T("P1", "portalateral", "C1", "C1a", subunidad="S1"),
        T("L1", "lateral", "C1a", "e1", subunidad="S1"),
    ):
        d.tramos[t.id] = t
    d.fuentes = ["R"]
    d.turno_de = {"S1": 1, "S2": 2, "S3": 2}
    d.demanda_ls = {"S1": 7.6, "S2": 7.6, "S3": 5.0}
    return d


class TurnosDeCadaTramo(unittest.TestCase):
    def test_camino_de_la_fuente_a_cada_valvula(self):
        u = pres.turnos_por_tramo(_red())
        self.assertEqual(u["BB1"], {1, 2})
        self.assertEqual(u["A-B"], {1, 2})
        self.assertEqual(u["B-C"], {1, 2})
        self.assertEqual(u["B-D"], {2})
        self.assertEqual(u["VA1"], {1})
        self.assertNotIn("X-Y", u)
        self.assertNotIn("L1", u)

    def test_caudal_por_demanda_suma_lo_que_alimenta_cada_turno(self):
        q = pres.caudal_por_demanda(_red())
        self.assertAlmostEqual(q[("A-B", 1)], 7.6)
        self.assertAlmostEqual(q[("A-B", 2)], 12.6)
        self.assertAlmostEqual(q[("B-C", 2)], 7.6)
        self.assertAlmostEqual(q[("B-D", 2)], 5.0)
        self.assertNotIn(("B-D", 1), q)
        self.assertAlmostEqual(q[("VA3", 2)], 5.0)

    def test_numero_de_turno(self):
        for v, n in (("T3", 3), ("Turno 4", 4), (2, 2), ("1", 1), ("", None), (None, None), (0, None)):
            self.assertEqual(pres.numero_turno(v), n, v)

    def test_filtro_y_texto_de_turnos(self):
        self.assertEqual(pres.texto_turnos({3, 1}), ",1,3,")
        self.assertEqual(pres.texto_turnos(()), "")
        self.assertEqual(pres.filtro_turno(0), "")
        self.assertEqual(pres.filtro_turno(3), "\"turnos\" LIKE '%,3,%'")
        # ',1,13,' no debe pasar por el turno 3
        self.assertNotIn(",3,", ",1,13,")


class Valores(unittest.TestCase):
    def test_envolvente(self):
        V = pres.ValoresTramo
        e = pres.envolvente_tramos([
            {"A": V(10, 1.2, 9.0, 1.0), "B": V(0.0, 0.0, 0.0, 0.0)},
            {"A": V(12, 1.4, 8.0, 1.1), "B": V(5, 0.9, 4.0, 0.4)},
        ])
        self.assertEqual((e["A"].q_ls, e["A"].v_ms, e["A"].j_mkm, e["A"].hf_m), (12, 1.4, 9.0, 1.1))
        self.assertEqual(e["B"].q_ls, 5)
        N = pres.ValoresNodo
        n = pres.envolvente_nodos([{"n": N(400, 30.0, 430.0)}, {"n": N(400, 25.0, 425.0)}])
        self.assertEqual((n["n"].cota, n["n"].presion, n["n"].carga), (400, 25.0, 425.0))

    def test_velocidad(self):
        self.assertAlmostEqual(pres.velocidad(61.156, 237.6), 1.3793, places=3)
        self.assertIsNone(pres.velocidad(None, 100))

    def test_valores_de_red(self):
        class T:
            caudal_m3s, velocidad, grad_hidraulico, hf = -0.0076, -1.33, 18.5, 6.07

        class N:
            cota, presion, carga = 425.2, 29.4, 454.6

        class Red:
            tramos = {"T-U": T()}
            nodos = {"U": N()}

        vt, vn = pres.valores_de_red(Red(), ["T-U", "no"], ["U"])
        self.assertAlmostEqual(vt["T-U"].q_ls, 7.6)
        self.assertAlmostEqual(vt["T-U"].v_ms, 1.33)
        self.assertNotIn("no", vt)
        self.assertEqual(vn["U"].presion, 29.4)


class Rotulos(unittest.TestCase):
    def test_expresiones(self):
        m = pres.magnitud("velocidad")
        self.assertEqual(pres.expresion_rotulo(m),
                         "if(\"v_ms\" IS NULL, '', format_number(\"v_ms\", 2) || ' m/s')")
        self.assertEqual(pres.expresion_rotulo(m, False),
                         "if(\"v_ms\" IS NULL, '', format_number(\"v_ms\", 2))")
        self.assertEqual(pres.expresion_rotulo(pres.magnitud("ninguno")), "")
        self.assertEqual(pres.expresion_rotulo(pres.magnitud("diametro")), "coalesce(\"dn\", '')")
        self.assertEqual(pres.magnitud("presion", nodo=True).campo, "presion")
        self.assertEqual(pres.magnitud("desconocida").clave, "ninguno")

    def test_colores_distintos(self):
        cs = [pres.color_turno(n) for n in range(1, 10)]
        self.assertEqual(len(set(cs)), 9)
        self.assertNotIn(pres.GRIS_MATRIZ, cs)

    def test_resumen_avisa_sin_calculo(self):
        self.assertIn("Calcular turnos", pres.resumen(pres.MODO_MATRIZ, 0, False))
        self.assertNotIn("Calcular turnos", pres.resumen(pres.MODO_MATRIZ, 3, True))
        self.assertIn("turno 2", pres.resumen(pres.MODO_TURNOS, 2, False))


if __name__ == "__main__":
    unittest.main()
