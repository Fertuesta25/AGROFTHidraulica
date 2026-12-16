"""Elementos ▸ Catálogo de bombas (0.88): ver, añadir, editar, duplicar y quitar.

Las de fábrica (Pedrollo F, Hidrostal ISO 2858, motobombas) vienen con el plugin y no se guardan
ni se borran: para cambiar una se duplica como propia. Las del usuario van en
`bombas.json` de su perfil de QGIS (`gis.almacen`), las mismas que usa la
selección de bombas de la ADT y la ventana de la ficha técnica.
"""

from __future__ import annotations

from ..core.registro import silenciado

import dataclasses

from ..compat import vivo
from ..gis import almacen as almacen_mod
from ..core.i18n import tr


class AccionesCatalogoBombas:
    """Mixin del plugin."""

    def _pagina_catalogo_bombas(self):
        pag = getattr(self.panel, "catalogo_bombas_pagina", None) if vivo(self.panel) else None
        return pag if vivo(pag) else None

    def _catalogo_bombas_al_dia(self):
        """El catálogo completo (suyas + de fábrica), leído de nuevo del disco."""
        propias, avisos = almacen_mod.cargar_bombas()
        self.catalogo_bombas = almacen_mod.con_las_de_fabrica(propias)
        if avisos and vivo(self.panel):
            self.panel.mensajes(avisos, "aviso")
        return self.catalogo_bombas

    def _conectar_catalogo_bombas(self):
        pag = self._pagina_catalogo_bombas()
        if pag is None:
            return
        pag.pedirNueva.connect(self._cat_nueva)
        pag.pedirEditar.connect(self._cat_editar)
        pag.pedirDuplicar.connect(self._cat_duplicar)
        pag.pedirQuitar.connect(self._cat_quitar)
        pag.pedirUsar.connect(self._cat_usar)
        pag.pedirImportar.connect(self._cat_importar)
        pag.pedirExportar.connect(self._cat_exportar)
        try:
            self.refrescar_catalogo_bombas()
        except Exception:  # noqa: BLE001  sin catálogo, la página sale vacía
            silenciado()
            pass

    def refrescar_catalogo_bombas(self, elegir: str = ""):
        pag = self._pagina_catalogo_bombas()
        cat = self._catalogo_bombas_al_dia()
        if pag is not None:
            pag.poner(cat.bombas, elegir)

    # --- acciones ------------------------------------------------------

    def _nombre_libre(self, base: str) -> str:
        cat = self.catalogo_bombas or self._catalogo_bombas_al_dia()
        nombre, n = f"{base} (copia)", 2
        while cat.buscar(nombre) is not None:
            nombre = f"{base} (copia {n})"
            n += 1
        return nombre

    def _guardar_en_catalogo(self, curva, reemplaza: str = "") -> bool:
        cat = self.catalogo_bombas or self._catalogo_bombas_al_dia()
        if reemplaza and reemplaza.strip().lower() != (curva.nombre or "").strip().lower():
            viejo = cat.buscar(reemplaza)
            if viejo is not None and not viejo.de_fabrica:
                cat.bombas.remove(viejo)
        ok, msg = almacen_mod.anadir_bomba(cat, curva)
        self.panel.mensaje(msg, "ok" if ok else "error")
        self.refrescar_catalogo_bombas(elegir=curva.nombre if ok else reemplaza)
        return ok

    def _editar_en_ventana(self, curva):
        """La ventana de la ficha técnica con esa curva; la curva aceptada o None."""
        from ..gui.dialogo_bomba import DialogoBomba

        dialogo = DialogoBomba(self.panel, curva=curva, catalogo=self.catalogo_bombas)
        if not dialogo.exec():
            return None
        return dialogo.curva()

    def _cat_nueva(self):
        self._catalogo_bombas_al_dia()
        curva = self._editar_en_ventana(None)
        if curva is not None:
            self._guardar_en_catalogo(curva)

    def _cat_editar(self, nombre: str):
        cat = self._catalogo_bombas_al_dia()
        original = cat.buscar(nombre)
        if original is None:
            return
        if original.de_fabrica:
            # las de fábrica no se tocan: se edita una copia suya
            curva = dataclasses.replace(original, nombre=self._nombre_libre(original.nombre),
                                        fuente="")
            reemplaza = ""
        else:
            curva, reemplaza = original, original.nombre
        nueva = self._editar_en_ventana(curva)
        if nueva is None:
            return
        if nueva.de_fabrica:
            nueva = dataclasses.replace(nueva, fuente="")
        self._guardar_en_catalogo(nueva, reemplaza=reemplaza)

    def _cat_duplicar(self, nombre: str):
        cat = self._catalogo_bombas_al_dia()
        original = cat.buscar(nombre)
        if original is None:
            return
        copia = dataclasses.replace(original, nombre=self._nombre_libre(original.nombre),
                                    fuente="")
        self._guardar_en_catalogo(copia)

    def _cat_quitar(self, nombre: str):
        from qgis.PyQt.QtWidgets import QMessageBox

        cat = self._catalogo_bombas_al_dia()
        curva = cat.buscar(nombre)
        if curva is None or curva.de_fabrica:
            return
        si = QMessageBox.question(
            self.panel, tr("Quitar bomba"),
            tr("¿Quitar «{nombre}» de su catálogo de bombas? No se puede deshacer (si la tiene en un CSV, puede volver a importarla).").format(nombre=nombre))
        if si != getattr(QMessageBox, "Yes", None) and \
                si != getattr(getattr(QMessageBox, "StandardButton", object), "Yes", None):
            return
        ok, msg = almacen_mod.quitar_bomba(cat, nombre)
        self.panel.mensaje(msg, "ok" if ok else "error")
        self.refrescar_catalogo_bombas()

    def _cat_usar(self, nombre: str):
        cat = self.catalogo_bombas or self._catalogo_bombas_al_dia()
        curva = cat.buscar(nombre)
        if curva is None:
            return
        self.panel.poner_curva_bomba(curva)
        self.panel.mensaje(
            tr("«{nombre}» queda como curva de la bomba: la llevará la próxima bomba que dibuje. Para cambiar la de la red, use Elementos ▸ Elegir e insertar bomba.").format(nombre=nombre),
            "ok")

    def _cat_importar(self):
        self.importar_bombas_csv()
        self.refrescar_catalogo_bombas()

    def _cat_exportar(self, ruta: str = ""):
        """Sus bombas a CSV, en el formato que se importa (una fila por punto)."""
        cat = self._catalogo_bombas_al_dia()
        propias = [b for b in cat.bombas if not b.de_fabrica]
        if not propias:
            self.panel.mensaje(tr("No tiene bombas propias que exportar."), "info")
            return None
        if not ruta:
            from qgis.PyQt.QtWidgets import QFileDialog

            ruta, _f = QFileDialog.getSaveFileName(
                self.panel, tr("Exportar sus bombas"), "mis_bombas.csv", tr("CSV (*.csv)"))
        if not ruta:
            return None
        texto = texto_csv(propias)
        try:
            with open(ruta, "w", encoding="utf-8-sig") as fh:
                fh.write(texto)
        except OSError as exc:
            self.panel.mensaje(tr("No se pudo escribir {ruta}: {exc}").format(ruta=ruta, exc=exc), "error")
            return None
        self.panel.mensaje(f"{len(propias)} bomba(s) exportadas a {ruta}.", "ok")
        return ruta


def texto_csv(curvas) -> str:
    """modelo;q_ls;h_m;eficiencia;kw;marca con coma decimal: lo que abre Excel en
    español y lo que `bomba.curvas_desde_csv` vuelve a leer."""

    def num(x, dec):
        return f"{x:.{dec}f}".replace(".", ",")

    lineas = ["modelo;q_ls;h_m;eficiencia;kw;marca"]
    for c in curvas:
        for q, h in sorted(c.puntos):
            eta = ""
            if c.rendimientos:
                try:
                    e = c.rendimiento(q)
                    eta = num(e * 100.0, 1) if e > 0 else ""
                except Exception:  # noqa: BLE001
                    eta = ""
            kw = num(c.potencia_kw, 2) if c.potencia_kw else ""
            marca = (c.marca or "").replace(";", ",")
            lineas.append(f"{c.nombre};{num(q * 1000.0, 3)};{num(h, 2)};{eta};{kw};{marca}")
    return "\n".join(lineas) + "\n"
