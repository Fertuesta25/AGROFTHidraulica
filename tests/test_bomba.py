"""Curvas de bomba: ajuste, leyes de semejanza y punto de funcionamiento.

La referencia no es un libro sino el propio EPANET: la mitad de estas pruebas
contrastan el solver interno contra el motor real sobre una red con bomba, y si
la altura no coincide hasta el milímetro es que el ajuste de la curva difiere
del que hace el motor. Así se cazó, por ejemplo, un despiste en las leyes de
semejanza que solo se notaba con variador de frecuencia.

    python3 tests/test_bomba.py
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
# y también el directorio que contiene al paquete: una de las pruebas importa
# por el nombre completo `agroft_hidraulica.core...` para comprobar que es el
# mismo módulo y no una copia, y sin esto no se encuentra al correr el archivo
# suelto
if os.path.dirname(RAIZ) not in sys.path:
    sys.path.insert(0, os.path.dirname(RAIZ))

from core import epanet as epanet_mod          # noqa: E402
from core import inp as inp_mod                # noqa: E402
from core import solver as solver_mod          # noqa: E402
from core.adt import analizar_bomba, calcular_adt   # noqa: E402
from core.bomba import (                       # noqa: E402
    CatalogoBombas,
    CurvaBomba,
    curva_sistema,
    grafico_ascii,
    k_sistema,
    potencia_kw,
    punto_de_funcionamiento,
)
from core.catalogo import (                    # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from core.red import (                         # noqa: E402
    ModoEmisor,
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)


def red_con_bomba(curva, velocidad=1.0, n_emisores=10, cota_agua=90.0):
    """Pozo → bomba → lateral de microaspersores."""
    emisor = catalogo_emisores_por_defecto().buscar("Microaspersor 50 L/h")
    tuberia = min(
        catalogo_por_defecto().por_material("PVC"), key=lambda t: abs(t.di_mm - 50.0)
    )
    red = Red(parametros=ParametrosProyecto())
    red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    red.parametros.modelo_demanda = "PDA"
    red.parametros.incluir_perdidas_locales = False
    red.add_nodo(Nodo("W1", TipoNodo.BOMBEO, 0.0, 0.0, 100.0, carga_fija=cota_agua))
    red.add_nodo(Nodo("B1", TipoNodo.UNION, 2.0, 0.0, 100.0))
    red.add_tramo(
        Tramo(
            "P1", TipoTramo.BOMBA, "W1", "B1", 2.0,
            bomba=curva, velocidad_bomba=velocidad,
        )
    )
    anterior = "B1"
    for i in range(1, n_emisores + 1):
        nid = f"E{i}"
        red.add_nodo(Nodo(nid, TipoNodo.EMISOR, 2 + i * 5.0, 0.0, 100.0, emisor=emisor))
        red.add_tramo(
            Tramo(f"T{i}", TipoTramo.LATERAL, anterior, nid, 5.0, tuberia=tuberia)
        )
        anterior = nid
    return red


class TestCurva(unittest.TestCase):
    def test_regla_de_un_punto_de_epanet(self):
        """Cierre al 133% de la altura de diseño y caudal máximo al doble."""
        c = CurvaBomba.de_un_punto(0.020, 45.0)
        self.assertAlmostEqual(c.carga(0.0), 1.33 * 45.0, places=9)
        self.assertAlmostEqual(c.carga(0.020), 45.0, places=9)
        self.assertAlmostEqual(c.carga(0.040), 0.0, places=9)
        self.assertAlmostEqual(c.q_max(), 0.040, places=9)

    def test_exponente_de_la_curva_de_un_punto(self):
        """Los tres puntos implícitos dan c = ln(1.33/0.33)/ln2 ≈ 2.011."""
        _h0, _b, c = CurvaBomba.de_un_punto(0.020, 45.0).coeficientes()
        self.assertAlmostEqual(c, math.log(1.33 / 0.33) / math.log(2.0), places=9)

    def test_ajuste_de_tres_puntos_pasa_por_los_tres(self):
        c = CurvaBomba.desde_texto("0,52; 5,45; 12,20")
        for q_ls, h in ((0.0, 52.0), (5.0, 45.0), (12.0, 20.0)):
            self.assertAlmostEqual(c.carga(q_ls / 1000.0), h, places=6)

    def test_con_mas_de_tres_puntos_se_interpola(self):
        c = CurvaBomba.desde_texto("0,55; 1,50; 2,42; 3,30; 4,12")
        self.assertIsNone(c.coeficientes())
        for q_ls, h in ((0.0, 55.0), (2.0, 42.0), (4.0, 12.0)):
            self.assertAlmostEqual(c.carga(q_ls / 1000.0), h, places=9)
        # punto intermedio: media de sus vecinos
        self.assertAlmostEqual(c.carga(0.0025), 36.0, places=9)

    def test_leyes_de_semejanza(self):
        """H(Q, n) = n²·H₁(Q/n). Es la forma que usa EPANET en pumpcoeff.

        Con la variante equivocada —n²·h0 − b·(Q/n)^c— la altura se desviaba
        unos centímetros y el caudal dejaba de coincidir con el motor.
        """
        c = CurvaBomba.de_un_punto(0.020, 45.0)
        for n in (0.7, 0.85, 1.0, 1.15):
            for q in (0.0, 0.005, 0.012, 0.020):
                self.assertAlmostEqual(
                    c.carga(q, n), n * n * c.carga(q / n, 1.0), places=9
                )

    def test_caudal_para_una_altura_invierte_la_curva(self):
        c = CurvaBomba.de_un_punto(0.020, 45.0)
        for h in (10.0, 30.0, 45.0, 55.0):
            q = c.caudal_para(h)
            self.assertAlmostEqual(c.carga(q), h, places=6)
        self.assertEqual(c.caudal_para(1000.0), 0.0)

    def test_ida_y_vuelta_por_texto(self):
        c = CurvaBomba.desde_texto("0, 52 ; 5,45; 12 , 20", "B-1")
        self.assertEqual(len(c.puntos), 3)
        d = CurvaBomba.desde_texto(c.a_texto())
        self.assertAlmostEqual(d.carga(0.005), c.carga(0.005), places=6)

    def test_curva_creciente_se_rechaza(self):
        problemas = CurvaBomba.desde_texto("0,20; 5,45").problemas()
        self.assertTrue(problemas)
        self.assertIn("decreciente", problemas[0])

    def test_dos_puntos_con_el_mismo_caudal_se_rechazan(self):
        self.assertTrue(CurvaBomba.desde_texto("0,50; 5,40; 5,30").problemas())

    def test_catalogo_va_y_vuelve(self):
        cat = CatalogoBombas(bombas=[CurvaBomba.de_un_punto(0.02, 45.0, "A")])
        otro = CatalogoBombas.from_json(cat.to_json())
        self.assertEqual(otro.buscar("A").a_texto(), cat.bombas[0].a_texto())


class TestPuntoDeFuncionamiento(unittest.TestCase):
    def test_corta_donde_las_dos_curvas_valen_lo_mismo(self):
        c = CurvaBomba.de_un_punto(0.020, 45.0)
        pf = punto_de_funcionamiento(c, adt=45.0, q_diseno_m3s=0.020, h_estatica=25.0)
        sistema = curva_sistema(25.0, k_sistema(45.0, 25.0, 0.020))
        self.assertAlmostEqual(c.carga(pf.caudal_m3s), sistema(pf.caudal_m3s), places=6)

    def test_la_bomba_de_diseno_da_justo_el_punto_de_diseno(self):
        c = CurvaBomba.de_un_punto(0.020, 45.0)
        pf = punto_de_funcionamiento(c, adt=45.0, q_diseno_m3s=0.020, h_estatica=25.0)
        self.assertAlmostEqual(pf.caudal_m3s, 0.020, places=6)
        self.assertAlmostEqual(pf.altura_m, 45.0, places=5)
        self.assertEqual(pf.mensajes, [])

    def test_avisa_de_la_bomba_sobrada(self):
        pf = punto_de_funcionamiento(
            CurvaBomba.de_un_punto(0.030, 55.0), 45.0, 0.020, 25.0
        )
        self.assertGreater(pf.caudal_m3s, 0.022)
        self.assertIn("holgada", " ".join(pf.mensajes))

    def test_avisa_de_la_bomba_corta(self):
        pf = punto_de_funcionamiento(
            CurvaBomba.de_un_punto(0.012, 35.0), 45.0, 0.020, 25.0
        )
        self.assertIn("corta", " ".join(pf.mensajes))

    def test_bomba_que_no_arranca(self):
        """Si a caudal cero no supera la altura estática, no mueve nada."""
        pf = punto_de_funcionamiento(
            CurvaBomba.de_un_punto(0.020, 10.0), 45.0, 0.020, 40.0
        )
        self.assertEqual(pf.caudal_m3s, 0.0)
        self.assertIn("no arranca", " ".join(pf.mensajes))

    def test_potencia(self):
        """La gravedad es la del módulo hidráulico, no una copia local."""
        from agroft_hidraulica.core.hidraulica import G, RHO

        self.assertAlmostEqual(
            potencia_kw(0.020, 45.0, 0.70), RHO * G * 0.020 * 45.0 / 700.0, places=9
        )

    def test_el_grafico_no_revienta_con_una_curva_cualquiera(self):
        c = CurvaBomba.de_un_punto(0.020, 45.0)
        texto = grafico_ascii(c, curva_sistema(25.0, k_sistema(45.0, 25.0, 0.020)))
        self.assertIn("bomba", texto)
        self.assertIn("sistema", texto)
        self.assertEqual(grafico_ascii(CurvaBomba()), "")


class TestBombaEnLaRed(unittest.TestCase):
    def test_la_bomba_sube_la_carga(self):
        curva = CurvaBomba.de_un_punto(0.002, 40.0)
        red = red_con_bomba(curva)
        solver_mod.resolver(red)
        w, b = red.nodos["W1"], red.nodos["B1"]
        q = red.tramos["P1"].caudal_m3s
        self.assertGreater(b.carga, w.carga)
        self.assertAlmostEqual(b.carga - w.carga, curva.carga(q), places=9)

    def test_la_bomba_guarda_su_ganancia_en_negativo(self):
        """Como EPANET: en una bomba el «hf» es la carga que aporta, con signo."""
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0))
        solver_mod.resolver(red)
        t = red.tramos["P1"]
        self.assertLess(t.hf, 0)
        self.assertIsNone(t.velocidad)

    def test_la_presion_de_los_nodos_de_carga_fija_es_nula(self):
        """En un pozo, cota del terreno y nivel del agua no se restan."""
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0), cota_agua=90.0)
        solver_mod.resolver(red)
        self.assertEqual(red.nodos["W1"].presion, 0.0)

    def test_una_bomba_sin_curva_se_detecta_al_validar(self):
        red = red_con_bomba(CurvaBomba())
        problemas = " ".join(red.validar())
        self.assertIn("sin curva", problemas)

    def test_la_bomba_no_pide_diametro(self):
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0))
        self.assertEqual(red.validar(), [])

    def test_la_adt_no_descuenta_la_carga_de_la_bomba(self):
        """La ADT es lo que hay que pedirle a la bomba, no lo que ya da."""
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0), cota_agua=98.0)
        solver_mod.resolver(red)
        res = calcular_adt(red)
        self.assertGreater(res.adt, 0.0)
        perdida = {c.concepto: c.valor for c in res.componentes}["Pérdida en la red"]
        self.assertGreaterEqual(perdida, 0.0)

    def test_la_adt_se_reparte_en_estatica_y_perdidas(self):
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0), cota_agua=98.0)
        solver_mod.resolver(red)
        res = calcular_adt(red)
        self.assertAlmostEqual(res.h_estatica + res.h_dinamica, res.adt, places=9)
        self.assertGreater(res.h_estatica, 0.0)

    def test_analizar_bomba_usa_la_adt_calculada(self):
        curva = CurvaBomba.de_un_punto(0.002, 40.0)
        red = red_con_bomba(curva, cota_agua=98.0)
        solver_mod.resolver(red)
        res = calcular_adt(red)
        pf = analizar_bomba(res, curva, 1.0, 0.70)
        self.assertAlmostEqual(pf.h_estatica_m, res.h_estatica, places=9)
        self.assertGreater(pf.caudal_m3s, 0.0)


class TestInp(unittest.TestCase):
    def _inp(self, red):
        ruta = os.path.join(tempfile.mkdtemp(), "r.inp")
        avisos = inp_mod.escribir_inp(red, ruta)
        with open(ruta, encoding="utf-8") as fh:
            return fh.read(), avisos

    def test_la_bomba_va_en_pumps_y_no_en_pipes(self):
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0))
        texto, _ = self._inp(red)
        pumps = texto.split("[PUMPS]")[1].split("[VALVES]")[0]
        pipes = texto.split("[PIPES]")[1].split("[PUMPS]")[0]
        self.assertIn("P1", pumps)
        self.assertIn("HEAD C_P1", pumps)
        self.assertNotIn(" P1 ", pipes)

    def test_la_curva_se_escribe_completa(self):
        red = red_con_bomba(CurvaBomba.desde_texto("0,52; 5,45; 12,20", "B-1"))
        texto, _ = self._inp(red)
        curvas = texto.split("[CURVES]")[1].split("[CONTROLS]")[0]
        self.assertIn(";PUMP: B-1", curvas)
        self.assertEqual(curvas.count("C_P1"), 3)
        self.assertIn("52.000", curvas)

    def test_la_velocidad_se_escribe_solo_si_no_es_la_nominal(self):
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0))
        self.assertNotIn("SPEED", self._inp(red)[0])
        red.tramos["P1"].velocidad_bomba = 0.85
        self.assertIn("SPEED 0.85", self._inp(red)[0])

    def test_energia_con_la_eficiencia_del_proyecto(self):
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0))
        red.parametros.eficiencia_bomba = 0.72
        energia = self._inp(red)[0].split("[ENERGY]")[1].split("[EMITTERS]")[0]
        self.assertIn("Global Efficiency  72.0", energia)

    def test_bomba_sin_curva_avisa(self):
        red = red_con_bomba(CurvaBomba())
        _texto, avisos = self._inp(red)
        self.assertTrue(any("sin curva" in a for a in avisos))


@unittest.skipUnless(
    epanet_mod.detectar_motor().disponible, "no hay motor EPANET instalado"
)
class TestContraEpanet(unittest.TestCase):
    """La prueba que de verdad valida el módulo: comparar con el motor real."""

    def _comparar(self, curva, velocidad=1.0, tol_h=0.001):
        a = red_con_bomba(curva, velocidad)
        b = red_con_bomba(curva, velocidad)
        solver_mod.resolver(a)
        resultado = epanet_mod.simular(b)
        self.assertTrue(resultado.ok, f"EPANET falló: {resultado.mensajes}")
        h_interno = -a.tramos["P1"].hf
        h_epanet = -b.tramos["P1"].hf
        self.assertAlmostEqual(
            h_interno,
            h_epanet,
            delta=tol_h,
            msg=f"altura de la bomba: interno {h_interno:.4f} vs EPANET {h_epanet:.4f}",
        )
        for nid, n in a.nodos.items():
            if n.presion is None or b.nodos[nid].presion is None:
                continue
            self.assertAlmostEqual(n.presion, b.nodos[nid].presion, delta=0.01)

    def test_curva_de_un_punto(self):
        self._comparar(CurvaBomba.de_un_punto(0.002, 40.0))

    def test_curva_de_tres_puntos(self):
        self._comparar(CurvaBomba.desde_texto("0,52; 2,40; 4.5,10"))

    def test_curva_de_varios_puntos(self):
        self._comparar(CurvaBomba.desde_texto("0,55; 1,50; 2,42; 3,30; 4,12"))

    def test_con_variador_de_frecuencia(self):
        for n in (0.70, 0.85, 1.10):
            with self.subTest(velocidad=n):
                self._comparar(CurvaBomba.de_un_punto(0.002, 40.0), velocidad=n)

    def test_el_signo_de_la_ganancia_coincide(self):
        red = red_con_bomba(CurvaBomba.de_un_punto(0.002, 40.0))
        self.assertTrue(epanet_mod.simular(red).ok)
        self.assertLess(red.tramos["P1"].hf, 0, "EPANET: la bomba aporta carga")


if __name__ == "__main__":
    unittest.main(verbosity=2)
