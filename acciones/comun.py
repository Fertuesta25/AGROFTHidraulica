"""Lo que comparten las acciones: el paso de deshacer y dos ayudas de texto."""

from __future__ import annotations

import functools

from qgis.PyQt.QtWidgets import QMessageBox

from ..gis import deshacer as deshacer_mod
from ..core.i18n import tr


def _confirmar(padre, titulo: str, texto: str) -> bool:
    """Pregunta sí/no. En Qt6 el enumerado se mudó dentro de StandardButton."""
    si = getattr(QMessageBox, "Yes", None)
    if si is None:
        si = QMessageBox.StandardButton.Yes
    return QMessageBox.question(padre, titulo, texto) == si


def paso_deshacible(titulo: str):
    """Hace de la acción un solo Ctrl+Z, toque las capas que toque.

    Ver `gis.deshacer`: las capas entran en edición solo si la acción llega a
    escribir, así que cancelar a medio camino no deja rastro.
    """

    def decorador(metodo):
        @functools.wraps(metodo)
        def envuelto(self, *args, **kwargs):
            with deshacer_mod.paso(tr(titulo), getattr(self, "_enlace_deshacer", None)):
                return metodo(self, *args, **kwargs)

        return envuelto

    return decorador


def _tabla_telescopica(informe) -> str:
    filas = [
        tr("<h3>Portalateral telescópico</h3>"),
        tr("<p>hf = {informe_hf_total:.2f} m + desnivel {informe_dz_total:.2f} m = <b>{informe_dh_total:.2f} m</b> de {informe_dh_admisib:.2f} m admisibles</p>").format(informe_hf_total=informe.hf_total, informe_dz_total=informe.dz_total, informe_dh_total=informe.dh_total, informe_dh_admisib=informe.dh_admisible),
        "<table border='1' cellspacing='0' cellpadding='3'>",
        tr("<tr><th>Tramo</th><th>L (m)</th><th>Q (L/s)</th><th>Diámetro</th>"
        "<th>v (m/s)</th><th>hf (m)</th><th>hf acum.</th></tr>"),
    ]
    for f in informe.tabla():
        filas.append(
            f"<tr><td>{f['tramo']}</td><td>{f['longitud']:.1f}</td>"
            f"<td>{f['caudal_ls']:.2f}</td><td>{f['diametro']}</td>"
            f"<td>{f['v']:.2f}</td><td>{f['hf']:.3f}</td><td>{f['hf_acum']:.3f}</td></tr>"
        )
    filas.append("</table>")
    if informe.costo:
        filas.append(tr("<p>Costo de tubería: <b>{informe_costo:,.2f}</b></p>").format(informe_costo=informe.costo))
    return "".join(filas)

