# -*- coding: utf-8 -*-
"""Con turnos, presión nominal y golpe de ariete salen de los turnos (0.124.0)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from agroft_hidraulica.core import ariete                           # noqa: E402
from agroft_hidraulica.core import presiones as pres                # noqa: E402
from agroft_hidraulica.core import revision                         # noqa: E402
from agroft_hidraulica.tests.test_clases import red_en              # noqa: E402


class TestPresionDeTrabajoPorTurnos(unittest.TestCase):

    def test_manda_el_turno_que_mas_carga(self):
        alta, baja = red_en("C-5", h=60.0), red_en("C-5", h=30.0)
        # la red entera se quedó con el último turno calculado, el flojo
        solo = {f.tramo: f.p_trabajo for f in pres.verificar_pn(baja)}
        con = {f.tramo: f.p_trabajo
               for f in pres.verificar_pn(baja, turnos=[("T1", alta), ("T2", baja)])}
        de_alta = {f.tramo: f.p_trabajo for f in pres.verificar_pn(alta)}
        self.assertEqual(con, de_alta)
        self.assertTrue(all(con[t] > solo[t] for t in con))

    def test_sin_turnos_como_siempre(self):
        red = red_en("C-5", h=60.0)
        self.assertEqual([f.p_trabajo for f in pres.verificar_pn(red)],
                         [f.p_trabajo for f in pres.verificar_pn(red, turnos=None)])

    def test_el_aviso_de_la_revision_lo_usa(self):
        alta, baja = red_en("C-5", h=60.0), red_en("C-5", h=30.0)
        claves = lambda ps: {p.clave for p in ps}                    # noqa: E731
        con = revision.presion_nominal(baja, [("T1", alta), ("T2", baja)])
        self.assertEqual("pn_trabajo" in claves(con),
                         "pn_trabajo" in claves(revision.presion_nominal(alta)))


class TestArietePeorTurno(unittest.TestCase):

    def test_la_parada_es_la_del_calderin_mayor(self):
        alta, baja = red_en("C-10", h=60.0), red_en("C-10", h=30.0)
        por_turno = [("T1", ariete.analizar(baja, 10.0)), ("T2", ariete.analizar(alta, 10.0))]
        paradas = [(et, e) for et, es in por_turno for e in es if e.es_parada]
        self.assertEqual(len(paradas), 2)
        peor = ariete.peor_de_los_turnos(por_turno)
        parada = next(e for e in peor if e.es_parada)
        mayor = max(paradas, key=lambda p: p[1].calderin.litros if p[1].calderin else -1)
        self.assertIn(f"({mayor[0]})", parada.maniobra)
        self.assertTrue(parada.es_parada)
        self.assertEqual(sum(1 for e in peor if e.es_parada), 1)

    def test_un_turno_sin_calderin_no_tapa_al_que_si(self):
        import dataclasses
        red = red_en("C-10", h=60.0)
        es = ariete.analizar(red, 10.0)
        sin = [dataclasses.replace(e, calderin=None) if e.es_parada else e for e in es]
        peor = ariete.peor_de_los_turnos([("T1", es), ("T2", sin)])
        parada = next(e for e in peor if e.es_parada)
        self.assertIsNotNone(parada.calderin)
        self.assertIn("(T1)", parada.maniobra)

    def test_el_cierre_es_el_que_mas_sube(self):
        alta, baja = red_en("C-10", h=60.0), red_en("C-10", h=30.0)
        por_turno = [("T1", ariete.analizar(baja, 10.0)), ("T2", ariete.analizar(alta, 10.0))]
        cierres = [e for _et, es in por_turno for e in es if not e.es_parada]
        peor = [e for e in ariete.peor_de_los_turnos(por_turno) if not e.es_parada]
        if cierres:
            self.assertAlmostEqual(max(e.p_max for e in peor), max(e.p_max for e in cierres))

    def test_un_solo_turno_no_rotula(self):
        red = red_en("C-10", h=60.0)
        es = ariete.analizar(red, 10.0)
        peor = ariete.peor_de_los_turnos([("", es)])
        self.assertEqual(sorted(e.maniobra for e in peor), sorted(e.maniobra for e in es))

    def test_vacio(self):
        self.assertEqual(ariete.peor_de_los_turnos([]), [])


class TestTramoMasAjustado(unittest.TestCase):
    """Cada tramo contra su clase, no la mayor presión contra la clase más baja."""

    def _cierre(self, red, t=10.0):
        return next(e for e in ariete.analizar(red, t) if not e.es_parada)

    def test_el_ajustado_es_el_de_menos_holgura(self):
        red = red_en("C-10", h=60.0)
        e = self._cierre(red)
        holguras = {}
        for tid in e.tramos:
            t = red.tramos[tid]
            ps = [red.nodos[n].presion for n in (t.nodo_ini, t.nodo_fin)]
            holguras[tid] = pres.pn_mca(t) - max(ps)
        self.assertEqual(e.tramo_ajustado, min(holguras, key=holguras.get))
        self.assertAlmostEqual(e.holgura, min(holguras.values()))

    def test_clase_alta_donde_hay_presion_no_dispara(self):
        """Arriba C-15 con mucha presión, abajo C-5 con poca: la mayor presión
        frente a la clase más baja no es un tramo que exista."""
        red = red_en("C-15", h=60.0)
        e = self._cierre(red, t=3600.0)        # cierre lentísimo: casi sin golpe
        self.assertFalse(e.excede_pn)
        ultimo = red.tramos[e.tramos[-1]]
        from agroft_hidraulica.tests.test_clases import de_catalogo
        ultimo.tuberia = de_catalogo("C-5")
        e2 = self._cierre(red, t=3600.0)
        p_ultimo = max(red.nodos[n].presion for n in (ultimo.nodo_ini, ultimo.nodo_fin))
        if p_ultimo < 51.0 - 1.0 and e2.p_max > 51.0:
            self.assertFalse(e2.excede_pn)
            self.assertEqual(e2.pn_min, 51.0)

    def test_tiempo_para_cumplir(self):
        red = red_en("C-10", h=60.0)
        e = self._cierre(red, t=0.5)
        if e.excede_pn and e.holgura > 0.05:
            t = e.tiempo_para_cumplir
            self.assertIsNotNone(t)
            lento = self._cierre(red, t=t * 1.01)
            self.assertFalse(lento.excede_pn)
            self.assertIn("s o más cabe en la clase", " ".join(ariete.mensajes([e])))
        else:
            self.assertIsNone(e.tiempo_para_cumplir)

    def test_sin_exceso_no_hay_tiempo(self):
        red = red_en("C-15", h=30.0)
        e = self._cierre(red, t=3600.0)
        self.assertFalse(e.excede_pn)
        self.assertIsNone(e.tiempo_para_cumplir)

    def test_la_tabla_dice_el_tramo(self):
        red = red_en("C-10", h=60.0)
        html = ariete.tabla_html(ariete.analizar(red, 10.0))
        self.assertIn("Tramo más ajustado", html)


class TestRedParadaConVariador(unittest.TestCase):
    """0.128.0: con variador la bomba en cierre da H0·n², no H0."""

    def _redes(self, n=0.9):
        entera, turno = red_en("C-5", h=60.0), red_en("C-5", h=60.0)
        for b in turno.bombas():
            b.velocidad_bomba = n
        return entera, turno

    def test_la_velocidad_es_la_del_turno_que_mas_exige(self):
        entera, t1 = self._redes(0.9)
        _e, t2 = self._redes(0.75)
        vel = pres.velocidades_de_cierre([("T1", t1), ("T2", t2)])
        self.assertEqual(set(vel.values()), {0.9})
        self.assertEqual(pres.velocidades_de_cierre([]), {})
        self.assertEqual(set(pres.velocidades_de_cierre([("", entera)]).values()), {1.0})

    def test_el_cierre_baja_con_el_cuadrado(self):
        entera, turno = self._redes(0.9)
        b = entera.bombas()[0]
        self.assertAlmostEqual(pres._carga_de_cierre(b, 0.9), pres._carga_de_cierre(b) * 0.81)
        llena = pres.presiones_estaticas(entera)
        lenta = pres.presiones_estaticas(entera, pres.velocidades_de_cierre([("T1", turno)]))
        fin = entera.tramos[b.id].nodo_fin
        self.assertAlmostEqual(llena[fin] - lenta[fin], pres._carga_de_cierre(b) * 0.19, places=6)

    def test_verificar_pn_lo_usa_solo_con_turnos(self):
        entera, turno = self._redes(0.8)
        sin = max(f.p_estatica for f in pres.verificar_pn(entera))
        con = max(f.p_estatica for f in pres.verificar_pn(entera, turnos=[("T1", turno)]))
        self.assertLess(con, sin - 5.0)

    def test_sin_variador_no_cambia_nada(self):
        entera, turno = self._redes(1.0)
        self.assertEqual([f.p_estatica for f in pres.verificar_pn(entera)],
                         [f.p_estatica for f in pres.verificar_pn(entera, turnos=[("T1", turno)])])
        self.assertEqual(pres.nota_variador(entera, [("T1", turno)]), "")

    def test_la_nota_dice_las_dos_cuentas(self):
        entera, turno = self._redes(0.8)
        nota = pres.nota_variador(entera, [("T1", turno)])
        self.assertIn("80 por ciento", nota)
        self.assertIn("by-pass", nota)
        self.assertNotIn("%", nota)

    def test_la_clase_propuesta_tambien(self):
        from agroft_hidraulica.core import clases as cl
        from agroft_hidraulica.tests.test_clases import CATALOGO
        entera, turno = self._redes(0.8)
        a = cl.proponer([("T1", entera)], CATALOGO, cl.PARADA, red_parada=entera)
        b = cl.proponer([("T1", turno)], CATALOGO, cl.PARADA, red_parada=entera)
        pide = lambda r: max((c.p_pedida for c in r.cambios), default=0.0)   # noqa: E731
        self.assertLess(pide(b), pide(a))


class TestCierreElDeMenosHolgura(unittest.TestCase):

    def test_gana_el_que_mas_se_pasa_no_el_de_mas_presion(self):
        import dataclasses
        red = red_en("C-10", h=60.0)
        base = next(e for e in ariete.analizar(red, 10.0) if not e.es_parada)
        # T1: mucha presión pero con clase de sobra; T2: menos presión y sin holgura
        alto = dataclasses.replace(base, p_trabajo_max=90.0, sobrepresion=10.0,
                                   pn_ajustado=153.0, p_trabajo_ajustado=90.0)
        justo = dataclasses.replace(base, p_trabajo_max=45.0, sobrepresion=10.0,
                                    pn_ajustado=51.0, p_trabajo_ajustado=45.0)
        self.assertGreater(alto.p_max, justo.p_max)
        self.assertFalse(alto.excede_pn)
        self.assertTrue(justo.excede_pn)
        peor = ariete.peor_de_los_turnos([("T1", [alto]), ("T2", [justo])])
        self.assertEqual(len(peor), 1)
        self.assertIn("(T2)", peor[0].maniobra)
        self.assertTrue(peor[0].excede_pn)


class TestPreciosAlDia(unittest.TestCase):

    def test_la_red_calculada_toma_los_precios_nuevos(self):
        import dataclasses
        from agroft_hidraulica.core import precios_referencia as ref
        from agroft_hidraulica.core.catalogo import CatalogoTuberias, precios_al_dia
        from agroft_hidraulica.tests.test_clases import CATALOGO
        red = red_en("C-5", h=60.0)
        self.assertTrue(all((t.tuberia.costo or 0) == 0 for t in red.tuberias()))
        antes = [(t.id, t.tuberia.di_mm, t.caudal_m3s, t.hf) for t in red.tuberias()]
        puestos = ref.precios(CATALOGO)
        con = CatalogoTuberias(nombre="x", tuberias=[
            dataclasses.replace(t, costo=puestos.get(i, t.costo))
            for i, t in enumerate(CATALOGO.tuberias)])
        self.assertEqual(precios_al_dia(red, con), len(list(red.tuberias())))
        self.assertTrue(all(t.tuberia.costo > 0 for t in red.tuberias()))
        # nada hidráulico se mueve, y la segunda pasada ya no cambia nada
        self.assertEqual(antes, [(t.id, t.tuberia.di_mm, t.caudal_m3s, t.hf)
                                 for t in red.tuberias()])
        self.assertEqual(precios_al_dia(red, con), 0)

    def test_el_metrado_sale_con_costo(self):
        import dataclasses
        from agroft_hidraulica.core import metrado, precios_referencia as ref
        from agroft_hidraulica.core.catalogo import CatalogoTuberias, precios_al_dia
        from agroft_hidraulica.tests.test_clases import CATALOGO
        red = red_en("C-5", h=60.0)

        def total(r):
            m = metrado.calcular(r, {}, {}, 0.0)
            return sum(p.subtotal for p in m.partidas if p.categoria == "Tubería")
        self.assertEqual(total(red), 0.0)
        puestos = ref.precios(CATALOGO)
        con = CatalogoTuberias(nombre="x", tuberias=[
            dataclasses.replace(t, costo=puestos.get(i, t.costo))
            for i, t in enumerate(CATALOGO.tuberias)])
        precios_al_dia(red, con)
        self.assertGreater(total(red), 1000.0)

    def test_una_tuberia_que_ya_no_esta_en_el_catalogo_se_deja(self):
        from agroft_hidraulica.core.catalogo import CatalogoTuberias, precios_al_dia
        red = red_en("C-5", h=60.0)
        self.assertEqual(precios_al_dia(red, CatalogoTuberias(nombre="vacío", tuberias=[])), 0)


if __name__ == "__main__":
    unittest.main()
