"""Presión nominal, golpe de ariete, metrado y memoria de cálculo."""

from __future__ import annotations

import os
from typing import Dict, Tuple

from qgis.core import QgsProject
from qgis.PyQt.QtWidgets import QFileDialog, QInputDialog

from ..core import ariete as ariete_mod
from ..core import memoria as memoria_mod
from ..core import metrado as metrado_mod
from ..core import presiones as pres_mod
from ..core import revision as revision_mod


class AccionesInformes:
    """Mixin del plugin. Usa `self.panel`, `self.red`, las capas y los resultados."""

    #: Tiempo de cierre de válvula que se propone la primera vez, s.
    TIEMPO_CIERRE_INICIAL = 10.0

    # ------------------------------------------------------------------
    # avisos tras calcular
    # ------------------------------------------------------------------

    def _avisar_presiones(self, red):
        """Presión nominal y golpe de ariete, dicho solo si hay algo que decir."""
        for problema in revision_mod.presion_nominal(red):
            self.panel.mensaje(f"{problema.titulo}. {problema.detalle}", "aviso")
        try:
            escenarios = ariete_mod.analizar(red, self._tiempo_cierre())
        except Exception as exc:  # noqa: BLE001  un aviso no puede tumbar el cálculo
            self.panel.mensaje(f"No se pudo estimar el golpe de ariete: {exc}", "aviso")
            return
        for texto in ariete_mod.mensajes(escenarios):
            self.panel.mensaje(texto, "aviso")

    def _tiempo_cierre(self) -> float:
        return getattr(self, "_tiempo_cierre_valvula", None) or self.TIEMPO_CIERRE_INICIAL

    # ------------------------------------------------------------------
    # presión nominal y golpe de ariete
    # ------------------------------------------------------------------

    def verificar_presiones(self):
        red = self.red
        if red is None or not any(n.presion is not None for n in red.nodos.values()):
            self.panel.mensaje(
                "Calcule primero la red: el golpe de ariete necesita las velocidades y "
                "las presiones de trabajo.",
                "error",
            )
            return
        valor, ok = QInputDialog.getDouble(
            self.panel,
            "Golpe de ariete",
            "Tiempo de cierre de las válvulas (s).\n"
            "La parada de la bomba no se pregunta: sale de Mendiluce.",
            self._tiempo_cierre(),
            0.1,
            3600.0,
            1,
        )
        if not ok:
            return
        self._tiempo_cierre_valvula = valor

        filas = pres_mod.verificar_pn(red)
        escenarios = ariete_mod.analizar(red, valor)
        self._escenarios_ariete = escenarios

        malas = [f for f in filas if f.excede_trabajo or f.excede_estatica]
        partes = ["<h3>Presión nominal</h3>"]
        if not filas:
            partes.append("<p>Ninguna tubería tiene clase conocida.</p>")
        elif malas:
            partes.append(f"<p><b>{len(malas)} de {len(filas)} tuberías pasan su "
                          "presión nominal.</b></p>")
            partes.append(pres_mod.tabla_html(filas, solo_problemas=True))
        else:
            partes.append(f"<p>Las {len(filas)} tuberías con clase conocida trabajan "
                          "dentro de su presión nominal. Las más cargadas:</p>")
            partes.append(pres_mod.tabla_html(sorted(filas, key=lambda f: -f.uso_pct)[:10]))
        partes.append("<h3>Golpe de ariete</h3>")
        partes.append(ariete_mod.tabla_html(escenarios))
        self.panel.mostrar_resumen("".join(partes))

        for problema in revision_mod.presion_nominal(red):
            self.panel.mensaje(f"{problema.titulo}. {problema.detalle}", "aviso")
        textos = ariete_mod.mensajes(escenarios)
        for t in textos:
            self.panel.mensaje(t, "aviso")
        if not malas and not textos:
            self.panel.mensaje(
                "Presiones y golpe de ariete dentro de la clase de las tuberías.", "ok"
            )

    # ------------------------------------------------------------------
    # metrado
    # ------------------------------------------------------------------

    def _sectores_de_capas(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        """{id: subunidad} de tramos y de nodos, leído de las capas."""

        def leer(capa):
            try:
                pares = [(f["id"], f["subunidad"]) for f in capa.getFeatures()]
            except Exception:  # noqa: BLE001  capa sin el campo, o que no es capa
                return {}
            return metrado_mod.sectores_desde_atributos(pares)

        return leer(self.capa_tramos), leer(self.capa_nodos)

    def _red_para_informe(self):
        """La red calculada si la hay; si no, la del dibujo sin calcular."""
        if self.red is not None:
            return self.red
        return self._construir_red_laxa()

    def _calcular_metrado(self, red, desperdicio: float = 0.0):
        sector_tramo, sector_nodo = self._sectores_de_capas()
        return metrado_mod.calcular(red, sector_tramo, sector_nodo, desperdicio)

    def exportar_metrado(self):
        red = self._red_para_informe()
        if red is None:
            return
        desperdicio, ok = QInputDialog.getDouble(
            self.panel,
            "Metrado de materiales",
            "Porcentaje que se suma a la tubería por empalmes, cortes y desperdicio:",
            getattr(self, "_desperdicio_metrado", 0.0),
            0.0,
            50.0,
            1,
        )
        if not ok:
            return
        self._desperdicio_metrado = desperdicio
        m = self._calcular_metrado(red, desperdicio)
        self._metrado = m
        self.panel.mostrar_resumen("<h3>Metrado</h3>" + metrado_mod.tabla_html(m))

        ruta, filtro = QFileDialog.getSaveFileName(
            self.panel,
            "Guardar el metrado",
            self._nombre_sugerido("metrado", ".xlsx"),
            "Libro de Excel (*.xlsx);;CSV para Excel en español (*.csv)",
        )
        if not ruta:
            return
        if not os.path.splitext(ruta)[1]:
            ruta += ".csv" if "csv" in (filtro or "").lower() else ".xlsx"
        try:
            if ruta.lower().endswith(".csv"):
                metrado_mod.escribir_csv(m, ruta)
            else:
                metrado_mod.escribir_xlsx(m, ruta)
        except OSError as exc:
            self.panel.mensaje(f"No se pudo guardar el metrado: {exc}", "error")
            return
        self.panel.mensaje(f"Metrado guardado en {ruta}", "ok")

    # ------------------------------------------------------------------
    # memoria de cálculo
    # ------------------------------------------------------------------

    def _datos_del_proyecto(self) -> Tuple[str, str]:
        """Título y autor tal como están en Proyecto › Propiedades › Metadatos."""
        titulo = autor = ""
        try:
            proyecto = QgsProject.instance()
            titulo = proyecto.title() or ""
            if not titulo:
                titulo = proyecto.baseName() or ""
            autor = proyecto.metadata().author() or ""
        except Exception:  # noqa: BLE001  QGIS sin proyecto abierto, o un doble
            pass
        return titulo, autor

    def _nombre_sugerido(self, prefijo: str, extension: str) -> str:
        titulo, _autor = self._datos_del_proyecto()
        base = f"{prefijo}_{titulo}" if titulo else prefijo
        base = "".join(c if c.isalnum() or c in "-_ " else "_" for c in base).strip()
        carpeta = ""
        try:
            carpeta = QgsProject.instance().homePath() or ""
        except Exception:  # noqa: BLE001
            pass
        return os.path.join(carpeta, base + extension) if carpeta else base + extension

    def componer_memoria(self) -> str:
        """El HTML de la memoria con todo lo que el plugin tiene a mano."""
        red = self._red_para_informe()
        if red is None:
            return ""
        titulo, autor = self._datos_del_proyecto()
        avisos = []
        try:
            avisos = [
                f"{p.titulo}." for p in revision_mod.revisar(red) if not p.bloquea
            ]
        except Exception:  # noqa: BLE001
            pass
        datos = memoria_mod.DatosMemoria(
            red=red,
            proyecto=titulo,
            autor=autor,
            motor=getattr(self, "_etiqueta_motor", "") or "",
            res_solver=self.res_solver if red is self.red else None,
            res_adt=self.res_adt if red is self.red else None,
            res_agronomia=self.res_agronomia,
            plan_turnos=self.plan_turnos,
            resultados_turnos=getattr(self, "resultados_turnos", None) or (),
            tiempo_cierre=self._tiempo_cierre(),
            comparacion=getattr(self, "_comparacion", None),
            metrado=self._calcular_metrado(red, getattr(self, "_desperdicio_metrado", 0.0)),
            avisos=avisos,
        )
        return memoria_mod.componer(datos)

    def exportar_memoria(self):
        from ..gui import exportar as exportar_mod

        if self.red is None:
            self.panel.mensaje(
                "La red no está calculada: la memoria saldrá sin resultados hidráulicos, "
                "golpe de ariete ni ADT. Calcule antes para tenerla completa.",
                "aviso",
            )
        html = self.componer_memoria()
        if not html:
            return
        ruta, _filtro = QFileDialog.getSaveFileName(
            self.panel,
            "Guardar la memoria de cálculo",
            self._nombre_sugerido("memoria", ".pdf"),
            exportar_mod.filtro_dialogo(),
        )
        if not ruta:
            return
        try:
            with self._espera("Escribiendo la memoria de cálculo…"):
                final = exportar_mod.exportar(html, ruta)
        except OSError as exc:
            self.panel.mensaje(f"No se pudo guardar la memoria: {exc}", "error")
            return
        self.panel.mensaje(f"Memoria de cálculo guardada en {final}", "ok")
