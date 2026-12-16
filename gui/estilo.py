"""Colores de la interfaz que funcionan con el tema claro y con el oscuro.

Los colores fijos (#475569 para el texto secundario, #334155 para los
mensajes) estaban pensados para fondo blanco. Con el tema oscuro de QGIS, que
es el que mucha gente usa, ese gris sobre gris casi no se leía. Aquí cada
color tiene su versión para cada tema, y el tema se deduce de la paleta de la
aplicación.
"""

from __future__ import annotations

from ..core.registro import silenciado

CLARO = {
    "secundario": "#475569",
    "tenue": "#64748b",
    "texto": "#334155",
    "ok": "#15803d",
    "aviso": "#b45309",
    "error": "#b91c1c",
    "alerta": "#9a3412",
    "enlace": "#1d5fa8",
    "bomba": "#b4480f",
    "sistema": "#1d5fa8",
    "fondo_grafico": "#ffffff",
    "ejes": "#94a3b8",
    "punto": "#1f2328",
    "npsh_d": "#15803d",
    "npsh_r": "#7e22ce",
}

OSCURO = {
    "secundario": "#b8c2ce",
    "tenue": "#9aa6b2",
    "texto": "#e2e8f0",
    "ok": "#4ade80",
    "aviso": "#fbbf24",
    "error": "#f87171",
    "alerta": "#fdba74",
    "enlace": "#8cc0f5",
    "bomba": "#fb923c",
    "sistema": "#8cc0f5",
    "fondo_grafico": "#1f2328",
    "ejes": "#64748b",
    "punto": "#f1f5f9",
    "npsh_d": "#4ade80",
    "npsh_r": "#c084fc",
}


def oscuro() -> bool:
    """¿El fondo de las ventanas es oscuro? Sin aplicación, se supone claro."""
    try:
        from qgis.PyQt.QtGui import QPalette
        from qgis.PyQt.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return False
        rol = getattr(QPalette, "Window", None)
        if rol is None:
            rol = QPalette.ColorRole.Window
        return app.palette().color(rol).lightness() < 128
    except Exception:  # noqa: BLE001  el color nunca puede tumbar la interfaz
        silenciado()
        return False


def color(nombre: str) -> str:
    return (OSCURO if oscuro() else CLARO)[nombre]


def css(nombre: str, extra: str = "") -> str:
    """Hoja de estilo con el color de texto `nombre`: «color:#…; extra»."""
    return f"color:{color(nombre)}" + (f"; {extra}" if extra else "")


#: Colores fijos de los informes HTML (pensados para fondo blanco) y su
#: equivalente para el tema oscuro. Los fondos claros con texto blanco encima
#: (el resaltado del turno crítico) no se leían.
HTML_OSCURO = {
    "#b91c1c": "#f87171",     # error / crítico
    "#15803d": "#4ade80",     # ok
    "#b45309": "#fbbf24",     # aviso
    "#9a3412": "#fdba74",
    "#fde2e1": "#7f1d1d",     # fondo de la fila resaltada
    "#7f1d1d": "#fee2e2",     # su texto
    "#fef2f2": "#2a1414",     # fondo del recuadro de turnos
    "#fca5a5": "#ef4444",     # su borde
    "#1f2937": "#f1f5f9",     # texto oscuro sobre fondo claro
}


def html_para_tema(html: str, es_oscuro=None) -> str:
    """El HTML con los colores cambiados al tema oscuro, si lo es.

    Una sola pasada: un color ya cambiado no se vuelve a cambiar.
    """
    if not html:
        return html
    if es_oscuro is None:
        es_oscuro = oscuro()
    if not es_oscuro:
        return html
    import re

    patron = re.compile("|".join(re.escape(k) for k in HTML_OSCURO), re.IGNORECASE)
    return patron.sub(lambda m: HTML_OSCURO[m.group(0).lower()], html)


def filas_alternas(vista) -> None:
    """Filas alternas con un color que se lea en cualquier tema (0.116.0).

    Con Windows en modo oscuro, Qt 6 deja el color de las filas alternas en un
    azul marino saturado (#001a68) que parece una selección y tapa el texto. Aquí
    se pone el del fondo aclarado u oscurecido un poco, que es lo que se espera
    de una fila alterna.
    """
    try:
        from qgis.PyQt.QtGui import QColor, QPalette

        rol = getattr(QPalette, "ColorRole", QPalette)
        vista.setAlternatingRowColors(True)
        pal = vista.palette()
        base = pal.color(rol.Base)
        texto = pal.color(rol.Text)
        peso = 0.07
        mezcla = QColor(
            int(base.red() + (texto.red() - base.red()) * peso),
            int(base.green() + (texto.green() - base.green()) * peso),
            int(base.blue() + (texto.blue() - base.blue()) * peso))
        pal.setColor(rol.AlternateBase, mezcla)
        vista.setPalette(pal)
    except Exception:  # noqa: BLE001  el color no puede impedir que se abra la tabla
        silenciado()
