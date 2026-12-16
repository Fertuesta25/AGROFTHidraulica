"""El panel Resultados: las tablas (sin Qt) y el panel con el plugin.

    python3 tests/test_resultados.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402

from agroft_hidraulica.core import bomba as bomba_mod        # noqa: E402
from agroft_hidraulica.core import bombas_pedrollo           # noqa: E402
from agroft_hidraulica.core import solver as solver_mod      # noqa: E402
from agroft_hidraulica.core import tablas as tb              # noqa: E402
from agroft_hidraulica.core.catalogo import (                # noqa: E402
    catalogo_emisores_por_defecto,
    catalogo_por_defecto,
)
from agroft_hidraulica.core.red import (                     # noqa: E402
    ModoEmisor,
    Nodo,
    ParametrosProyecto,
    Red,
    TipoNodo,
    TipoTramo,
    Tramo,
)

CAT = catalogo_emisores_por_defecto()
AC = CAT.buscar("Gotero AC 2 L/h")
LATERAL = min(catalogo_por_defecto().por_material("PE riego"), key=lambda t: abs(t.di_mm - 13.6))


def red_calculada(carga=109.0, n=30):
    """Dos laterales de autocompensantes; el B, 3 m más alto, no llega al mínimo."""
    r = Red(parametros=ParametrosProyecto())
    r.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    r.parametros.incluir_perdidas_locales = False
    r.add_nodo(Nodo("F", TipoNodo.RESERVORIO, 0, 0, 100, carga_fija=carga))
    for lado in ("A", "B"):
        ant = "F"
        for i in range(1, n + 1):
            nid = f"{lado}{i}"
            cota = 100 if lado == "A" else 103
            r.add_nodo(Nodo(nid, TipoNodo.EMISOR, i, 0 if lado == "A" else 5, cota, emisor=AC))
            r.add_tramo(Tramo("T" + nid, TipoTramo.LATERAL, ant, nid, 1.0, tuberia=LATERAL))
            ant = nid
    solver_mod.resolver(r)
    return r


SECTORES = {f"{l}{i}": f"S{l}" for l in "AB" for i in range(1, 31)}


class TestTablas(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.red = red_calculada()

    def test_emisores_ordenados_por_presion_y_con_problemas(self):
        filas = tb.filas_emisores(self.red, SECTORES)
        self.assertEqual(len(filas), 60)
        presiones = [f["presion"] for f in filas]
        self.assertEqual(presiones, sorted(presiones))
        malos = [f for f in filas if f["problema"]]
        self.assertEqual(len(malos), 30, "el lateral B queda a unos 6 m, bajo los 7 del mínimo")
        self.assertTrue(all(f["estado"] == "bajo mínimo" for f in malos))
        self.assertEqual(filas[0]["nodos"], (filas[0]["id"],))
        self.assertEqual(filas[0]["sector"][0], "S")

    def test_tramos_juzgan_la_velocidad(self):
        filas = tb.filas_tramos(self.red, v_max=0.05)
        self.assertTrue(any(f["estado"] == "velocidad alta" for f in filas))
        self.assertTrue(all(f["tramos"] == (f["id"],) for f in filas))
        # los laterales no se marcan por ir despacio
        lentas = tb.filas_tramos(self.red, v_max=9.0, v_min=5.0)
        self.assertFalse(any(f["estado"] == "velocidad baja" for f in lentas))

    def test_resumen_por_sector(self):
        filas = tb.resumen_sectores(self.red, SECTORES)
        self.assertEqual([f["sector"] for f in filas], ["SA", "SB"])
        for f in filas:
            self.assertEqual(f["emisores"], 30)
            self.assertLessEqual(f["p_min"], f["p_max"])
            self.assertIsNotNone(f["ue"])
        self.assertAlmostEqual(
            sum(f["q_ls"] for f in filas),
            sum(n.caudal_emitido_m3s or 0 for n in self.red.nodos.values()) * 1000,
        )

    def test_tarjetas(self):
        t = tb.tarjetas(self.red)
        self.assertEqual([x.titulo for x in t],
                         ["Presión mínima", "Uniformidad (UE)", "Emisores fuera de banda",
                          "Caudal total"])
        self.assertTrue(t[0].nodos)
        self.assertTrue(t[2].alerta)
        self.assertTrue(t[2].nodos)

    def test_filtrar(self):
        filas = tb.filas_emisores(self.red, SECTORES)
        self.assertTrue(all(f["problema"] for f in tb.filtrar(filas, solo_problemas=True)))
        self.assertEqual({f["sector"] for f in tb.filtrar(filas, sector="SB")}, {"SB"})
        self.assertEqual([f["id"] for f in tb.filtrar(filas, texto="a30")], ["A30"])

    def test_csv_para_excel_en_castellano(self):
        filas = tb.filas_emisores(self.red, SECTORES)[:2]
        texto = tb.a_csv(filas, tb.COLUMNAS_EMISORES)
        lineas = texto.strip().split("\r\n")
        self.assertEqual(lineas[0].split(";")[:3], ["Emisor", "Subunidad", "P (m)"])
        self.assertEqual(len(lineas), 3)
        self.assertRegex(lineas[1].split(";")[2], r"^-?\d+,\d{2}$")

    def test_turnos(self):
        class T:
            def __init__(self, n, sec):
                self.numero, self.sectores = n, sec
                self.caudal_ls, self.area_ha = 5.0 * n, 2.0
                self.inicio_h, self.fin_h = 6.0 + n, 7.5 + n

        class Plan:
            turnos = [T(1, ["S1"]), T(2, ["S2", "S3"])]

        class R:
            adt, potencia_eje_kw = 40.0, 5.5

        filas = tb.filas_turnos(Plan(), [(2, R())], 2)
        self.assertEqual(filas[1]["turno"], "T2 (diseño)")
        self.assertEqual(filas[1]["horario"], "08:00 a 09:30")
        self.assertEqual(filas[1]["adt"], 40.0)
        self.assertIsNone(filas[0]["adt"])
        self.assertEqual(tb.filas_turnos(None), [])

    def test_turnos_con_nombre_de_subunidad(self):
        """La tabla muestra «S21-V41», no el id interno «SU-N2399» (0.82.15)."""
        from agroft_hidraulica.core.turnos import Plan, SectorRiego, Turno
        plan = Plan(turnos=[Turno(numero=1, sectores=["SU-N2399", "SU-N2400"])],
                    sectores=[SectorRiego(id="SU-N2399", nombre="S21-V41"),
                              SectorRiego(id="SU-N2400")])
        fila = tb.filas_turnos(plan)[0]
        self.assertEqual(fila["sectores"], "S21-V41, SU-N2400")
        # la selección en el mapa sigue usando los ids
        self.assertEqual(fila["sectores_lista"], ("SU-N2399", "SU-N2400"))

    def test_candidatas_y_curva_de_sistema(self):
        sistemas = [bomba_mod.Sistema("T1", 40.0, 0.008, 25.0)]
        cand = bomba_mod.seleccionar_bombas(bombas_pedrollo.curvas(), sistemas)
        filas = tb.filas_candidatas(cand)
        self.assertEqual(len(filas), len(cand))
        self.assertEqual([f["indice"] for f in filas], list(range(len(cand))))
        self.assertIn("%", filas[0]["desvio"])
        pts = tb.curva_de_sistema(25.0, 40.0, 0.008)
        self.assertAlmostEqual(pts[0][1], 25.0)
        q_diseno = [h for q, h in pts if abs(q - 8.0) < 1e-6]
        self.assertTrue(q_diseno is not None)
        # pasa por el punto de diseño
        k = (40.0 - 25.0) / 0.008 ** 2
        self.assertAlmostEqual(25.0 + k * (pts[5][0] / 1000) ** 2, pts[5][1])


@unittest.skipIf(cv.QT is None, "Se necesita PyQt5 o PyQt6 para esta prueba")
class TestPanelResultados(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app, cls.Proyecto, cls.Iface = cv._preparar_entorno()
        from agroft_hidraulica.plugin import AgroftHidraulica

        cls.Plugin = AgroftHidraulica
        cls.red = red_calculada()

    def setUp(self):
        self.plugin = self.Plugin(self.Iface())
        self.plugin.initGui()
        self.dock = self.plugin.panel.dock_resultados

    def tearDown(self):
        self.plugin.unload()

    def llenar(self):
        self.plugin._sectores_de_capas = lambda: ({}, SECTORES)
        self.plugin._publicar_calculo(self.red, "interno")

    def test_empieza_oculto_y_vacio(self):
        self.assertTrue(self.dock.isHidden())
        self.assertEqual(self.dock.tabla_emisores.modelo.rowCount(), 0)

    def test_tras_calcular_se_llenan_las_tablas(self):
        self.llenar()
        self.assertEqual(self.dock.tabla_emisores.modelo.rowCount(), 60)
        self.assertEqual(self.dock.tabla_tramos.modelo.rowCount(), 60)
        self.assertEqual(self.dock.tabla_sectores.modelo.rowCount(), 2)
        self.assertIn("interno", self.dock.lbl_cabecera.text())
        self.assertEqual(self.dock.tarjetas[0].lbl_titulo.text(), "Presión mínima")

    def test_solo_problemas_y_sector(self):
        self.llenar()
        t = self.dock.tabla_emisores
        t.chk_problemas.setChecked(True)
        malos = sum(1 for f in tb.filas_emisores(self.red) if f["problema"])
        self.assertEqual(t.filtro.rowCount(), malos)
        self.assertIn(f"{malos} de 60", t.lbl_cuenta.text())
        t.chk_problemas.setChecked(False)
        t.cmb_sector.setCurrentIndex(t.cmb_sector.findData("SB"))
        self.assertEqual({f["sector"] for f in t.visibles()}, {"SB"})

    def test_ordena_por_numero_y_no_por_texto(self):
        self.llenar()
        t = self.dock.tabla_emisores
        col = [c.clave for c in tb.COLUMNAS_EMISORES].index("presion")
        t.vista.sortByColumn(col, cv._enum(cv.QtCore.Qt, "SortOrder", "DescendingOrder"))
        presiones = [f["presion"] for f in t.visibles()]
        self.assertEqual(presiones, sorted(presiones, reverse=True))

    def test_doble_clic_va_al_elemento(self):
        self.llenar()
        pedidos = []
        self.plugin.ir_a_elementos = lambda n=(), t=(): pedidos.append((tuple(n), tuple(t)))
        # la conexión se hizo con el método de antes: se prueba la señal
        t = self.dock.tabla_emisores
        recibidos = []
        t.irA.connect(lambda n, tr: recibidos.append((n, tr)))
        t._al_doble_clic(t.filtro.index(0, 0))
        self.assertEqual(recibidos, [((t.visibles()[0]["id"],), ())])

    def test_exporta_lo_que_se_ve(self):
        self.llenar()
        t = self.dock.tabla_emisores
        t.chk_problemas.setChecked(True)
        with tempfile.TemporaryDirectory() as tmp:
            ruta = t.exportar_csv(os.path.join(tmp, "e.csv"))
            with open(ruta, encoding="utf-8-sig") as fh:
                lineas = fh.read().strip().splitlines()
        self.assertEqual(len(lineas) - 1, t.filtro.rowCount())

    def test_los_informes_van_a_su_pestana(self):
        self.plugin.panel.mostrar_resumen("<p>clases</p>", "verificaciones")
        self.assertEqual(self.plugin.panel.pagina_actual(), "verificaciones")
        self.assertFalse(self.plugin.panel.isHidden(), "mostrar un informe abre el panel")

    def test_un_informe_de_dibujo_no_tapa_el_panel_diseno(self):
        """El dimensionado del portalateral llega mientras se dibuja."""
        self.plugin.panel.mostrar_resumen("<p>telescópico</p>", traer=False)
        self.assertTrue(self.dock.isHidden())
        self.assertIn("telescópico", self.dock.resumen.toPlainText())

    def test_las_pestanas_se_desplazan_y_el_panel_se_encoge(self):
        """Acoplado bajo otros paneles, el contenido no puede salirse por abajo."""
        from qgis.PyQt.QtWidgets import QScrollArea

        for nombre in ("resumen", "subunidades", "turnos", "valvulas", "bomba", "costos",
                       "verificaciones", "informes"):
            self.assertIsInstance(self.dock.paginas[nombre], QScrollArea, nombre)
        self.assertLess(self.plugin.panel.minimumSizeHint().height(), 400)

    def test_alternar_desde_la_barra(self):
        panel = self.plugin.panel
        self.plugin.despachar("panel_resultados")
        self.assertFalse(panel.isHidden())
        self.assertEqual(panel.pagina_actual(), "resumen")
        self.plugin.despachar("panel_resultados")
        self.assertTrue(panel.isHidden())

    def test_cerrar_el_proyecto_vacia_el_panel(self):
        self.llenar()
        self.Proyecto.instance().cleared.emit()
        self.assertEqual(self.dock.tabla_emisores.modelo.rowCount(), 0)

    def test_unload_quita_el_panel(self):
        dock = self.dock
        self.plugin.unload()
        self.plugin = self.Plugin(self.Iface())    # para el tearDown
        self.plugin.initGui()
        cv.TestCicloVida._procesar_borrados(self)
        from agroft_hidraulica.compat import vivo

        self.assertFalse(vivo(dock))

    def test_miles_de_filas_no_congelan_la_tabla(self):
        """Con 50 000 emisores, poner, ordenar y filtrar tienen que ser rápidos.

        En PyQt6 cada celda resolvía su rol recorriendo `dir(Qt)`, y el proxy
        ordenaba celda a celda: un clic en la cabecera tardaba minutos.
        """
        import time

        filas = [
            {"id": f"E{i}", "sector": f"S{i % 12}", "presion": (i * 37) % 1000 / 10.0,
             "q_lh": 2.0, "pct": 100.0, "banda": "7 a 40", "estado": "en rango",
             "problema": i % 50 == 0, "nodos": (f"E{i}",), "tramos": ()}
            for i in range(50000)
        ]
        t = self.dock.tabla_emisores
        inicio = time.perf_counter()
        t.poner(filas)
        col = [c.clave for c in tb.COLUMNAS_EMISORES].index("presion")
        t.vista.sortByColumn(col, cv._enum(cv.QtCore.Qt, "SortOrder", "AscendingOrder"))
        t.chk_problemas.setChecked(True)
        t.txt_buscar.setText("e1")
        self.app.processEvents()
        self.assertLess(time.perf_counter() - inicio, 5.0)
        self.assertEqual(t.filtro.rowCount(), len(tb.filtrar(filas, "e1", None, True)))

    def test_los_ids_se_ordenan_como_se_leen(self):
        self.llenar()
        t = self.dock.tabla_emisores
        t.vista.sortByColumn(0, cv._enum(cv.QtCore.Qt, "SortOrder", "AscendingOrder"))
        ids = [f["id"] for f in t.visibles()]
        self.assertLess(ids.index("A2"), ids.index("A10"))

    # --- bomba ---------------------------------------------------------

    def preparar_adt(self):
        from agroft_hidraulica.core import adt as adt_mod

        self.plugin.red = self.red
        self.plugin.res_adt = adt_mod.calcular_adt(self.red)
        self.plugin._bombas_sugeridas = bomba_mod.seleccionar_bombas(
            bombas_pedrollo.curvas(), self.plugin._sistemas_de_bombeo()
        ) or bomba_mod.seleccionar_bombas(
            bombas_pedrollo.curvas(), [bomba_mod.Sistema("x", 40.0, 0.008, 25.0)]
        )

    def test_pestana_bomba(self):
        self.preparar_adt()
        self.plugin._publicar_bomba()
        self.assertIn("ADT", self.dock.lbl_adt.text())
        filas = self.dock.tabla_adt.modelo.filas
        self.assertEqual(filas[-1]["concepto"], "ADT")
        self.assertEqual(len(self.dock.tabla_bombas.modelo.filas), len(self.plugin._bombas_sugeridas))
        self.assertTrue(self.dock.grafico.sistemas)

    def test_el_detalle_en_texto_sale_de_la_pestana(self):
        """0.87.4: el texto repetía la tabla, el gráfico y las candidatas; queda
        en una ventana aparte y lo único suyo (potencias, aviso) sube arriba."""
        self.preparar_adt()
        self.plugin._publicar_bomba()
        d = self.dock
        self.assertTrue(d.salida_adt.isHidden())
        self.assertIn("Potencia al eje", d.lbl_potencia.text())
        d.mostrar_texto_adt("ADT 40 m · informe")
        d.btn_informe_adt.click()
        self.assertFalse(d._ventana_informe.isModal())
        self.assertIn("informe", d._ventana_informe.texto.toPlainText())
        d._ventana_informe.close()

    def test_el_grafico_separa_diseno_y_funcionamiento(self):
        from agroft_hidraulica.gui import dock_resultados as dr
        from qgis.PyQt.QtGui import QImage, QPainter

        self.assertEqual(dr._paso_bonito(113.0), 25.0)
        self.assertEqual(dr._paso_bonito(118.0), 25.0)
        self.assertEqual(dr._paso_bonito(9.0), 2.0)
        g = self.dock.grafico
        g.resize(600, 260)
        g.poner([("F 100/250B", [(0, 76.0), (60, 64.0), (110, 20.0)])],
                [("T1", [(0, 32.0), (60, 59.5), (100, 100.0)]),
                 ("T3", [(0, 32.0), (60, 62.3), (100, 110.0)])],
                punto=(69.3, 71.0), diseno=(61.2, 62.3), destacado="T3",
                info_punto="η 76 % · 63.5 kW")
        self.assertIn("diseño 61.2 L/s", g.accessibleName())
        self.assertIn("funcionamiento 69.3 L/s", g.accessibleName())
        texto = g.texto_en(60.0)
        self.assertIn("F 100/250B: 64.0 m", texto)
        self.assertIn("Sistema T3: 62.3 m", texto)
        imagen = QImage(600, 260, cv._enum(QImage, "Format", "Format_ARGB32"))
        p = QPainter(imagen)
        try:
            g._pintar(p)
        finally:
            p.end()
        self.assertIsNotNone(g._escala)

    def test_el_grafico_se_pinta_sin_errores(self):
        """El error salía en paintEvent, donde Qt solo lo escribe en el registro.

        Una variable local llamada `estilo` tapaba al módulo `estilo`. Se pinta
        a mano sobre una imagen para que la excepción llegue a la prueba.
        """
        from qgis.PyQt.QtGui import QImage, QPainter

        g = self.dock.grafico
        g.resize(300, 180)
        for datos in ({}, {"bombas": [("b", [(0, 50), (5, 40), (9, 20)])],
                           "sistemas": [("s", [(0, 20), (5, 30), (9, 45)])],
                           "punto": (6.0, 35.0)}):
            g.poner(**datos)
            imagen = QImage(300, 180, cv._enum(QImage, "Format", "Format_ARGB32"))
            p = QPainter(imagen)
            try:
                g._pintar(p)
            finally:
                p.end()

    def test_usar_una_bomba_sin_bomba_dibujada(self):
        self.preparar_adt()
        self.plugin._publicar_bomba()
        rehecha = []
        self.plugin.calcular_adt = lambda: rehecha.append(1)
        self.plugin._asegurar_capas = lambda: False
        usadas = []
        self.dock.usarBomba.connect(usadas.append)
        self.dock.btn_usar.click()
        self.assertEqual(usadas, [0])
        curva = self.plugin._bombas_sugeridas[0].curva
        self.assertEqual(self.plugin.panel.txt_nombre_bomba.text(), curva.nombre)
        self.assertEqual(rehecha, [1])
        self.assertIn("no hay ninguna bomba", self.plugin.panel.log.toPlainText())

    # --- enlaces en los mensajes ---------------------------------------

    def test_los_ids_de_un_mensaje_son_enlaces(self):
        self.plugin._recordar_ids(self.red)
        html = self.plugin.enlazar_ids("Presión baja en A30 y en el tramo TB4; A300 no existe.")
        self.assertIn('href="agroft:n:A30"', html)
        self.assertIn('href="agroft:t:TB4"', html)
        self.assertNotIn("agroft:n:A300", html)
        # no se toca lo que ya está dentro de una etiqueta ni de un enlace
        ya = self.plugin.enlazar_ids('<a href="http://x/A30">A30</a> <b title="A30">x</b>')
        self.assertEqual(ya.count("agroft:"), 0)

    def test_pulsar_el_enlace_va_al_elemento(self):
        from qgis.PyQt.QtCore import QUrl

        pedidos = []
        self.plugin.panel.irA.connect(lambda n, t: pedidos.append((n, t)))
        self.plugin.panel._al_pulsar_enlace(QUrl("agroft:n:A30"))
        self.plugin.panel._al_pulsar_enlace(QUrl("agroft:t:TB4"))
        self.assertEqual(pedidos, [(("A30",), ()), ((), ("TB4",))])

    def test_el_mensaje_sale_enlazado(self):
        self.plugin._recordar_ids(self.red)
        self.plugin.panel.mensaje("Presión baja en A30.", "aviso")
        self.assertIn("agroft:n:A30", self.plugin.panel.log.toHtml())


if __name__ == "__main__":
    unittest.main(verbosity=2)
