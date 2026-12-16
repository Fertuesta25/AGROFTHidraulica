"""Resultados por turnos: la red entera no es la condición de operación.

    python3 tests/test_resultados_por_turnos.py

Caso real (uva, 48 ha, 32 subunidades en 4 turnos): el cálculo con todas las
subunidades abiertas a la vez pedía 244.6 L/s, cuatro veces el caudal de un
turno, y daba −398 m de presión mínima; las tablas, el golpe de ariete y la
revisión de subunidades salían de esa red imposible. Los turnos, calculados
aparte, daban 7.5 m. Ahora cada subunidad lleva los resultados de su turno, la
conducción los del turno que más caudal le hace pasar, y se resalta el turno
crítico.
"""

from __future__ import annotations

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agroft_hidraulica.core import solver                     # noqa: E402
from agroft_hidraulica.core import subunidades as su_mod      # noqa: E402
from agroft_hidraulica.core import turnos as T                # noqa: E402
from agroft_hidraulica.core.red import ModoEmisor, TipoNodo   # noqa: E402

from test_hidrante_compartido import MANGUERA, red_hidrante    # noqa: E402


def red_y_turnos():
    """Un hidrante con dos subunidades (S05 y S06), cada una en su turno, y una
    matriz que da para una pero no para las dos a la vez."""
    red = red_hidrante(n_lat=6, n_em=40, carga=125.0)
    red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    red.tramos["M"].tuberia = MANGUERA
    subs = su_mod.identificar(red)
    mapa = {n: s.id for s in subs for n in s.nodos if red.nodos[n].es_consumo}
    plan = T.planificar([T.SectorRiego(id=s.id, caudal_ls=0.6) for s in subs],
                        asignacion={subs[0].id: 1, subs[1].id: 2})
    return red, plan, mapa, subs


def calcular_turnos(red, plan, mapa):
    exclusivos = T.nodos_exclusivos(red, mapa)
    redes, resultados = [], []
    for turno in plan.turnos:
        recorte = T.podar(red, turno.sectores, exclusivos)
        res = solver.resolver(recorte)
        redes.append((turno.numero, recorte))
        resultados.append(T.ResultadoTurno(numero=turno.numero, presion_min=res.presion_min,
                                           nodo_critico=res.nodo_critico))
    return redes, resultados


class TestComponer(unittest.TestCase):

    def setUp(self):
        self.red, self.plan, self.mapa, self.subs = red_y_turnos()
        solver.resolver(self.red)                       # todo abierto a la vez
        self.simultanea = copy.deepcopy(self.red)
        self.redes, self.resultados = calcular_turnos(self.red, self.plan, self.mapa)

    def test_la_red_entera_es_peor_que_cualquier_turno(self):
        p_todo = min(n.presion for n in self.simultanea.nodos.values() if n.es_consumo)
        self.assertLess(p_todo, min(r.presion_min for r in self.resultados) - 1.0)

    def test_cada_subunidad_con_su_turno(self):
        comp = T.componer(self.red, self.redes, self.resultados, self.plan, 1.2)
        por_turno = dict(self.redes)
        for su, numero in zip(self.subs, (1, 2)):
            for n in su.nodos:
                if self.red.nodos[n].es_consumo:
                    self.assertAlmostEqual(self.red.nodos[n].presion,
                                           por_turno[numero].nodos[n].presion)
        # la matriz: el caudal de un turno, no el de los dos
        q_turno = max(abs(r.tramos["M"].caudal_m3s) for _n, r in self.redes)
        self.assertAlmostEqual(abs(self.red.tramos["M"].caudal_m3s), q_turno)
        # (con todo abierto pasa más, aunque no el doble: sin presión, los
        # goteros entregan menos)
        self.assertLess(abs(self.red.tramos["M"].caudal_m3s),
                        abs(self.simultanea.tramos["M"].caudal_m3s))
        # el turno crítico y los caudales
        peor = min(self.resultados, key=lambda r: r.presion_min)
        self.assertEqual(comp.turno_critico, peor.numero)
        self.assertAlmostEqual(comp.presion_min, peor.presion_min)
        self.assertEqual(comp.turnos, 2)
        self.assertAlmostEqual(comp.caudal_max_turno_ls, 0.6)
        self.assertAlmostEqual(comp.caudal_simultaneo_ls, 1.2)
        self.assertEqual(comp.sin_turno, 0)
        # y las métricas de la red compuesta dicen lo de los turnos
        m = solver.calcular_metricas(self.red)
        self.assertAlmostEqual(m.presion_min, peor.presion_min, places=6)

    def test_lo_que_no_riega_queda_sin_resultado(self):
        plan = T.planificar([T.SectorRiego(id=s.id, caudal_ls=0.6) for s in self.subs],
                            asignacion={self.subs[0].id: 1})
        redes, resultados = calcular_turnos(self.red, plan, self.mapa)
        comp = T.componer(self.red, redes, resultados, plan)
        sueltos = [n for n in self.subs[1].nodos[1:] if self.red.nodos[n].es_consumo]
        self.assertEqual(comp.sin_turno, len(sueltos))
        self.assertTrue(all(self.red.nodos[n].presion is None for n in sueltos))


class TestCaudalDeDisenoPorTurnos(unittest.TestCase):
    """Predimensionar: la matriz con el caudal de un turno, no el de todos."""

    def test_la_matriz_lleva_un_turno(self):
        from agroft_hidraulica.core import dimensionado as dim

        red, plan, mapa, _subs = red_y_turnos()
        todo = dim.caudales_de_diseno(red)
        q = T.caudales_por_turnos(red, plan, mapa)
        self.assertEqual(set(q.por_turno_ls), {1, 2})
        self.assertAlmostEqual(q.simultaneo_ls, sum(q.por_turno_ls.values()), places=6)
        self.assertAlmostEqual(q.caudal_max_ls, max(q.por_turno_ls.values()))
        self.assertAlmostEqual(q.caudales["M"] * 1000.0, q.caudal_max_ls, places=6)
        self.assertLess(q.caudales["M"], todo["M"] * 0.75)
        # dentro de cada subunidad no cambia nada: riega entera en su turno
        for tid, valor in todo.items():
            if tid != "M" and red.tramos[tid].tipo.value != "matriz":
                self.assertAlmostEqual(q.caudales[tid], valor)

    def test_dimensionar_con_los_turnos_da_un_tubo_menor(self):
        from agroft_hidraulica.core import dimensionado as dim
        from agroft_hidraulica.core.catalogo import catalogo_por_defecto

        cat = catalogo_por_defecto()
        red, plan, mapa, _subs = red_y_turnos()
        a, b = copy.deepcopy(red), copy.deepcopy(red)
        dim.dimensionar_red_por_velocidad(a, cat, tipos=["matriz"])
        q = T.caudales_por_turnos(red, plan, mapa)
        dim.dimensionar_red_por_velocidad(b, cat, tipos=["matriz"], caudales=q.caudales)
        self.assertLessEqual(b.tramos["M"].tuberia.di_mm, a.tramos["M"].tuberia.di_mm)
        self.assertAlmostEqual(b.tramos["M"].caudal_m3s, q.caudales["M"])

    def test_lo_que_no_esta_en_ningun_turno_conserva_su_caudal(self):
        from agroft_hidraulica.core import dimensionado as dim

        red, _plan, mapa, subs = red_y_turnos()
        plan = T.planificar([T.SectorRiego(id=s.id, caudal_ls=0.6) for s in subs],
                            asignacion={subs[0].id: 1})
        q = T.caudales_por_turnos(red, plan, mapa)
        todo = dim.caudales_de_diseno(red)
        self.assertEqual(set(q.caudales), set(todo))


class TestTurnoCritico(unittest.TestCase):
    """El crítico es el que más le pide al cabezal, no el de menor presión.

    Caso real: cuatro turnos de 61.2 L/s; la presión más baja salía en T4
    (7.52 m) pero el que pedía más altura era T2 (78.61 m de ADT, por un
    emisor de mayor presión requerida).
    """

    def r(self, n, p, q=None, h=None, m=None):
        return T.ResultadoTurno(numero=n, presion_min=p, nodo_critico=f"E{n}",
                                caudal_ls=q, adt=h, nodo_adt=f"A{n}" if h else "",
                                margen_min=m, nodo_margen=f"M{n}" if m is not None else "")

    def test_con_adt_manda_la_potencia(self):
        res = [self.r(1, 8.11, 61.2, 73.01, 1.0), self.r(2, 7.54, 61.2, 78.61, -0.5),
               self.r(3, 7.60, 61.2, 78.55, -0.4), self.r(4, 7.52, 61.2, 78.57, -0.45)]
        self.assertEqual(T.criterio_critico(res), "potencia")
        self.assertEqual(T.turno_critico(res).numero, 2)
        texto = T.texto_critico(T.turno_critico(res), res)
        self.assertIn("Turno crítico: T2", texto)
        self.assertIn("78.61 m de ADT", texto)
        self.assertIn("La presión más baja sale en T4", texto)

    def test_mas_caudal_a_igual_altura(self):
        res = [self.r(1, 9.0, 50.0, 70.0), self.r(2, 9.5, 60.0, 70.0)]
        self.assertEqual(T.turno_critico(res).numero, 2)

    def test_mas_altura_a_igual_caudal(self):
        res = [self.r(1, 9.0, 60.0, 70.0), self.r(2, 9.5, 60.0, 75.0)]
        self.assertEqual(T.turno_critico(res).numero, 2)

    def test_sin_adt_el_menor_margen(self):
        # T1 tiene la presión más baja, pero sus emisores piden menos
        res = [self.r(1, 7.0, m=2.0), self.r(2, 9.0, m=-1.0)]
        self.assertEqual(T.criterio_critico(res), "margen")
        self.assertEqual(T.turno_critico(res).numero, 2)

    def test_sin_nada_la_menor_presion(self):
        res = [self.r(1, 7.0), self.r(2, 9.0)]
        self.assertEqual(T.criterio_critico(res), "presion")
        self.assertEqual(T.turno_critico(res).numero, 1)
        self.assertNotIn("La presión más baja", T.texto_critico(res[0], res))

    def test_componer_separa_critico_y_presion_minima(self):
        red, plan, mapa, _subs = red_y_turnos()
        redes, resultados = calcular_turnos(red, plan, mapa)
        a, b = resultados
        a.caudal_ls, a.adt, b.caudal_ls, b.adt = 0.6, 50.0, 0.6, 60.0
        comp = T.componer(red, redes, resultados, plan)
        self.assertEqual(comp.turno_critico, b.numero)
        self.assertEqual(comp.criterio, "potencia")
        peor = min(resultados, key=lambda r: r.presion_min)
        self.assertEqual(comp.turno_presion_min, peor.numero)
        html = T.informe_html(plan, resultados)
        self.assertIn(f"★ T{b.numero}", html)
        self.assertIn("ADT (m)", html)


class TestColoresDelTema(unittest.TestCase):
    """El resaltado del crítico se lee también con el tema oscuro de QGIS."""

    def test_claro_no_cambia_y_oscuro_si(self):
        from agroft_hidraulica.gui import estilo

        html = ('<td style="background-color:#fde2e1;color:#7f1d1d">★ T2</td>'
                '<span style="color:#B91C1C">x</span>')
        self.assertEqual(estilo.html_para_tema(html, False), html)
        oscuro = estilo.html_para_tema(html, True)
        # una sola pasada: el fondo pasa a #7f1d1d y no vuelve a cambiarse
        self.assertIn("background-color:#7f1d1d;color:#fee2e2", oscuro)
        self.assertIn("color:#f87171", oscuro)
        self.assertNotIn("#fde2e1", oscuro)


class TestRapidez(unittest.TestCase):
    """Mejora 4: lo que se ahorra no cambia ningún resultado."""

    def test_podar_copia_solo_lo_que_queda_y_no_toca_la_red(self):
        red, plan, mapa, subs = red_y_turnos()
        exc = T.nodos_exclusivos(red, mapa)
        recorte = T.podar(red, plan.turnos[0].sectores, exc)
        self.assertLess(len(recorte.nodos), len(red.nodos))
        self.assertTrue(all(n in red.nodos for n in recorte.nodos))
        self.assertTrue(all(t.nodo_ini in recorte.nodos and t.nodo_fin in recorte.nodos
                            for t in recorte.tramos.values()))
        # copias de verdad: lo que se le haga al turno no llega a la red
        nid = next(iter(recorte.nodos))
        recorte.nodos[nid].presion = 123.0
        recorte.parametros.v_max = 9.9
        self.assertNotEqual(red.nodos[nid].presion, 123.0)
        self.assertNotEqual(red.parametros.v_max, 9.9)
        # los objetos compartidos siguen compartidos dentro del recorte
        emis = [n.emisor for n in recorte.nodos.values() if n.emisor is not None]
        self.assertTrue(all(e is emis[0] for e in emis))

    def test_la_forma_guardada_es_la_misma(self):
        from agroft_hidraulica.core import emisores as em

        red, _plan, _mapa, _subs = red_y_turnos()
        solver.resolver(red)
        t = next(t for t in red.tramos.values() if t.tuberia is not None and t.caudal_m3s)
        em._FORMAS.clear()
        a = em._forma_darcy(t, 10)
        b = em._forma_darcy(t, 10)                  # de la memoria
        self.assertEqual(a, b)
        directa = em._forma_darcy_calculo(float(f"{abs(t.caudal_m3s):.4g}"),
                                          t.tuberia.di_m, t.tuberia.rug_mm, 10)
        self.assertEqual(tuple(a), directa)
        self.assertEqual(len(em._FORMAS), 1)


class TestInformeResaltaElCritico(unittest.TestCase):

    def test_estrella_y_fondo(self):
        red, plan, mapa, _subs = red_y_turnos()
        _redes, resultados = calcular_turnos(red, plan, mapa)
        html = T.informe_html(plan, resultados)
        peor = min(resultados, key=lambda r: r.presion_min)
        self.assertIn(f"★ T{peor.numero}", html)
        self.assertIn("background-color:#fde2e1", html)
        filas = [f for f in html.split("<tr") if "background-color:#fde2e1" in f]
        self.assertEqual(len(filas), 1)               # una sola fila, la del crítico
        self.assertIn(f"★ T{peor.numero}", filas[0])
        self.assertIn(f"Turno crítico: T{peor.numero}", html)


class TestPlugin(unittest.TestCase):
    """El cierre del análisis publica los resultados por turnos."""

    @classmethod
    def setUpClass(cls):
        try:
            # el mismo módulo que las demás pruebas: importarlo con otro nombre
            # arma un segundo entorno (otro QgsProject) y rompe a las que siguen
            from agroft_hidraulica.tests import test_ciclo_vida as cv
        except ImportError:                                   # pragma: no cover
            import test_ciclo_vida as cv

        if cv.QT is None:
            raise unittest.SkipTest("Se necesita PyQt5 o PyQt6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica

    def test_componer_y_avisar(self):
        from agroft_hidraulica.acciones import analisis as modulo

        p = self.Plugin(self.Iface())
        p.initGui()
        original = modulo.grupo_mod.publicar_turnos
        modulo.grupo_mod.publicar_turnos = lambda *a, **k: (0, [])
        try:
            red, plan, mapa, _subs = red_y_turnos()
            solver.resolver(red)
            p.plan_turnos, p._mapa_turnos = plan, mapa
            self.assertIsNotNone(p._turnos_vigentes(red))
            comp = p._componer_por_turnos(red)
            self.assertIsNotNone(comp)
            log = p.panel.log.toPlainText()
            self.assertIn("Resultados por turnos (2)", log)
            self.assertIn(f"Turno crítico: T{comp.turno_critico}", log)
            self.assertEqual(log.count("Turno crítico:"), 1)   # una sola vez
            self.assertIn("que no se riega nunca", log)
            self.assertAlmostEqual(p.res_solver.presion_min, comp.presion_min, places=6)
            self.assertAlmostEqual(p.res_solver.caudal_total_m3s * 1000.0, 0.6)
            self.assertIn("★", p._cabecera_turnos(comp))
            # cada turno lleva su caudal y su margen para elegir el crítico
            for r in p.resultados_turnos:
                self.assertGreater(r.caudal_ls, 0.0)   # el entregado, con su presión
                self.assertIsNotNone(r.margen_min)
            self.assertEqual(comp.turno_critico,
                             T.turno_critico(p.resultados_turnos).numero)
            q = p._caudales_de_diseno_por_turnos(red)
            self.assertIsNotNone(q)
            self.assertAlmostEqual(q.caudal_max_ls, max(q.por_turno_ls.values()))
            # sin turnos (o uno solo) no cambia nada
            p.plan_turnos = T.planificar([T.SectorRiego(id="a", caudal_ls=1.0)])
            self.assertIsNone(p._turnos_vigentes(red))
            self.assertIsNone(p._caudales_de_diseno_por_turnos(red))
        finally:
            modulo.grupo_mod.publicar_turnos = original
            p.unload()

    def test_reajusta_las_consignas_y_recalcula_una_vez(self):
        from agroft_hidraulica.core import reguladoras as reg
        from agroft_hidraulica.gis import insertar_bomba as ib

        p = self.Plugin(self.Iface())
        p.initGui()
        escritos, calculos = [], []
        orig_reaj, orig_cambiar = reg.reajustar, ib._cambiar
        cambio = reg.Reajuste("V7", "SU-P04-S07", 8.0, 9.5, p_llega=30.0, p_emisor=7.5)
        reg.reajustar = lambda *a, **k: [cambio]
        ib._cambiar = lambda capa, tid, valores: escritos.append((tid, valores)) or True
        p.correr_analisis = lambda motor: calculos.append(motor)
        try:
            self.assertTrue(p.panel.chk_reajustar_consignas.isChecked())   # por omisión
            self.assertTrue(p._reajustar_consignas(object(), [object()], "epanet"))
            self.app.processEvents()
            self.assertEqual(escritos, [("V7", {"consigna": 9.5})])
            self.assertEqual(calculos, ["epanet"])
            self.assertIn("V7 8→9.5 m", p.panel.log.toPlainText())
            # tras dos vueltas sin asentarse, avisa y no recalcula más
            self.assertTrue(p._reajustar_consignas(object(), [object()], "epanet"))
            self.assertFalse(p._reajustar_consignas(object(), [object()], "epanet"))
            self.assertIn("siguen sin asentarse", p.panel.log.toPlainText())
            # desmarcado, no toca nada
            p.panel.chk_reajustar_consignas.setChecked(False)
            escritos.clear()
            self.assertFalse(p._reajustar_consignas(object(), [object()], "epanet"))
            self.assertEqual(escritos, [])
        finally:
            reg.reajustar, ib._cambiar = orig_reaj, orig_cambiar
            p.panel.chk_reajustar_consignas.setChecked(True)
            p.unload()

    def test_con_turnos_no_se_simula_la_red_entera(self):
        """Mejora 4: con turnos se calculan solo los turnos (la mitad del tiempo)."""
        from agroft_hidraulica.acciones import analisis as modulo

        p = self.Plugin(self.Iface())
        p.initGui()
        red, plan, mapa, _subs = red_y_turnos()
        simuladas, cerrados = [], []
        orig_pub, orig_sim = modulo.grupo_mod.publicar_turnos, modulo.epanet_mod.simular
        orig_gestor = modulo.tareas_mod.hay_gestor
        modulo.grupo_mod.publicar_turnos = lambda *a, **k: (0, [])
        modulo.epanet_mod.simular = lambda r, *a, **k: simuladas.append(r) or orig_sim(r)
        p._guardar_ediciones_pendientes = lambda *a: None
        p._construir_red = lambda: red
        p._cerrar_analisis = lambda r, etiqueta, comp=None: cerrados.append((etiqueta, comp))
        try:
            p.plan_turnos, p._mapa_turnos = plan, mapa
            p.correr_analisis("epanet")
            self.assertNotIn(red, simuladas)          # la red entera no se simuló
            self.assertEqual(len(cerrados), 1)
            etiqueta, comp = cerrados[0]
            self.assertIsNotNone(comp)
            self.assertIn("EPANET", etiqueta)
            self.assertIn("turnos: interno", etiqueta)  # los turnos ramificados, interno
            self.assertAlmostEqual(comp.caudal_simultaneo_ls, 1.2)
            self.assertIn("ya no se simula", p.panel.log.toPlainText())
            # sin turnos, se simula la red entera como siempre
            p.plan_turnos, p._mapa_turnos = None, None
            p._hay_turnos_en_la_capa = lambda: False
            p._turnos_guardados = None
            p._tarea_calculo = None
            modulo.tareas_mod.hay_gestor = lambda: False
            p.correr_analisis("interno")
            self.assertEqual(len(cerrados), 2)
            self.assertIsNone(cerrados[1][1])
        finally:
            modulo.grupo_mod.publicar_turnos = orig_pub
            modulo.epanet_mod.simular = orig_sim
            modulo.tareas_mod.hay_gestor = orig_gestor
            p.unload()

    def test_sin_turnos_en_la_sesion_los_lee_de_la_capa(self):
        """Tras reiniciar QGIS o reinstalar, los turnos salen del campo «turno»."""
        p = self.Plugin(self.Iface())
        p.initGui()
        try:
            red, _plan, mapa, subs = red_y_turnos()
            unidades = [T.SectorRiego(id=s.id, caudal_ls=0.6, turno=i + 1)
                        for i, s in enumerate(subs)]
            p.plan_turnos, p._mapa_turnos = None, None
            p._hay_turnos_en_la_capa = lambda: True
            p._buscar_capa_sectores = lambda: object()
            p._leer_unidades_de_riego = lambda _red, _capa: (
                [], {}, [], unidades, mapa, [], {})
            vigentes = p._turnos_vigentes(red)
            self.assertIsNotNone(vigentes)
            plan, mapa_leido = vigentes
            self.assertEqual(sorted(t.numero for t in plan.turnos), [1, 2])
            self.assertEqual(mapa_leido, mapa)
            self.assertIs(p.plan_turnos, plan)
            self.assertIn("Turnos del campo «turno» de la capa",
                          p.panel.log.toPlainText())
            # sin turno en la capa (o uno solo), sigue con la red entera
            p.plan_turnos, p._mapa_turnos = None, None
            for u in unidades:
                u.turno = 1
            self.assertIsNone(p._turnos_vigentes(red))
            p._hay_turnos_en_la_capa = lambda: False
            self.assertIsNone(p._turnos_vigentes(red))
        finally:
            p.unload()


class TestTurnosGuardados(unittest.TestCase):
    """Los turnos repartidos viajan en el proyecto (.qgz) y se rehacen al calcular."""

    @classmethod
    def setUpClass(cls):
        TestPlugin.setUpClass.__func__(cls)

    def plugin(self, turnos_capa, guardados):
        p = self.Plugin(self.Iface())
        p.initGui()
        red, _plan, mapa, subs = red_y_turnos()
        unidades = [T.SectorRiego(id=s.id, caudal_ls=0.6, turno=n)
                    for s, n in zip(subs, turnos_capa)]
        p.plan_turnos, p._mapa_turnos = None, None
        p._turnos_guardados = guardados
        p._hay_turnos_en_la_capa = lambda: any(turnos_capa)
        p._buscar_capa_sectores = lambda: object()
        p._leer_unidades_de_riego = lambda _red, _capa: ([], {}, [], unidades, mapa, [], {})
        return p, red, subs

    def test_a_guardar_y_de_vuelta(self):
        _red, plan, _mapa, subs = red_y_turnos()
        g = T.a_guardar(plan)
        self.assertEqual(g["asignacion"], {subs[0].id: 1, subs[1].id: 2})
        import json
        self.assertEqual(json.loads(json.dumps(g)), g)          # tipos de JSON

    def test_sin_nada_en_la_capa_usa_lo_guardado_con_su_horario(self):
        a, b = [s.id for s in red_y_turnos()[3]]
        p, red, subs = self.plugin((0, 0), {
            "unidad": "subunidad", "asignacion": {a: 2, b: 1},
            "hora_inicio": 6.5, "jornada": 10.0, "dias": 1, "caudal_max": 0.0,
            "tiempo_cambio": 0.0, "por_lote": False})
        try:
            plan, _m = p._turnos_vigentes(red)
            self.assertEqual(plan.asignacion(), {subs[0].id: 2, subs[1].id: 1})
            self.assertAlmostEqual(plan.hora_inicio, 6.5)
            self.assertIn("guardados en el proyecto", p.panel.log.toPlainText())
            # y queda para guardar en el proyecto
            self.assertEqual(p.estado_del_diseno()["turnos"]["asignacion"],
                             {subs[0].id: 2, subs[1].id: 1})
        finally:
            p.unload()

    def test_lo_editado_a_mano_en_la_capa_manda(self):
        a, b = [s.id for s in red_y_turnos()[3]]
        p, red, subs = self.plugin((1, 3), {
            "unidad": "subunidad", "asignacion": {a: 1, b: 2}})
        try:
            plan, _m = p._turnos_vigentes(red)
            self.assertEqual(plan.asignacion(), {subs[0].id: 1, subs[1].id: 3})
            self.assertIn("1 cambiados a mano", p.panel.log.toPlainText())
        finally:
            p.unload()

    def test_guardados_de_otras_subunidades_no_se_usan(self):
        p, red, subs = self.plugin((1, 2), {"unidad": "subunidad",
                                            "asignacion": {"X1": 1, "X2": 2}})
        try:
            plan, _m = p._turnos_vigentes(red)
            self.assertEqual(plan.asignacion(), {subs[0].id: 1, subs[1].id: 2})
            self.assertIn("son de otras subunidades", p.panel.log.toPlainText())
        finally:
            p.unload()

    def test_se_leen_del_estado_del_proyecto(self):
        p = self.Plugin(self.Iface())
        p.initGui()
        try:
            g = {"unidad": "sector", "asignacion": {"S01": 1, "S02": 2}}
            p._aplicar_estado_del_plugin({"turnos": g})
            self.assertEqual(p._turnos_guardados, g)
            p._aplicar_estado_del_plugin({})                  # proyecto nuevo
            self.assertIsNone(p._turnos_guardados)
            p._aplicar_estado_del_plugin({"turnos": {"asignacion": {}}})
            self.assertIsNone(p._turnos_guardados)
        finally:
            p.unload()


if __name__ == "__main__":
    unittest.main(verbosity=2)
