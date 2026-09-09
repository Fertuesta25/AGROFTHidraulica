"""Piezas comunes de los gráficos del plugin: paleta, ejes y marcas.

El perfil longitudinal y la curva de la bomba se pintan con QPainter, y si cada
uno llevara su propia paleta acabarían siendo dos productos distintos dentro de
la misma ventana. Aquí están los colores, la regla de las marcas de eje y los
envoltorios de los enumerados de Qt que cambiaron de sitio en Qt6.

La paleta está comprobada para daltonismo: las series que conviven en un mismo
gráfico se separan más de ΔE 13 en protanopia y deuteranopia. Las que no lo
harían —el verde del rendimiento y el naranja de la curva del sistema— nunca
comparten panel.
"""

from __future__ import annotations

import math
from typing import List

from qgis.PyQt.QtCore import QRectF, Qt
from qgis.PyQt.QtGui import QColor, QPainter

from ..compat import buscar_enum

# --- superficie -------------------------------------------------------------
FONDO = QColor(255, 255, 255)
REJILLA = QColor(226, 232, 240)
EJE = QColor(100, 116, 139)
TEXTO = QColor(51, 65, 85)
TENUE = QColor(148, 163, 184)

# --- series -----------------------------------------------------------------
AZUL = QColor(30, 111, 217)          # curva de la bomba, línea piezométrica
NARANJA = QColor(224, 138, 30)       # curva del sistema
ROJO = QColor(217, 43, 43)           # punto de funcionamiento, alertas
VERDE = QColor(31, 157, 85)          # rendimiento, emisores
MORADO = QColor(139, 52, 176)        # NPSH requerido, bombas
TERRENO = QColor(180, 130, 70)

# --- rellenos ---------------------------------------------------------------
AZUL_SUAVE = QColor(30, 111, 217, 38)
VERDE_SUAVE = QColor(31, 157, 85, 40)
TERRENO_SUAVE = QColor(214, 175, 122, 90)
ROJO_SUAVE = QColor(217, 43, 43, 30)
MORADO_SUAVE = QColor(139, 52, 176, 45)


def antialias():
    valor = buscar_enum(QPainter, "Antialiasing")
    return valor if valor is not None else 1


def alineacion(nombre: str):
    valor = buscar_enum(Qt, nombre)
    return valor if valor is not None else 0


def sin_pluma():
    """`Qt.NoPen` con el nombre que tenga en esta versión de Qt."""
    valor = buscar_enum(Qt, "NoPen")
    return valor if valor is not None else 0


def pasos(lo: float, hi: float, n: int) -> List[float]:
    """Marcas de eje redondeadas a 1, 2 o 5 por década.

    Un eje con marcas en 3.7, 7.4, 11.1 es ilegible aunque esté bien repartido:
    lo que se busca es que el usuario pueda leer un valor intermedio de un
    vistazo, y para eso los saltos tienen que ser redondos.
    """
    if hi <= lo:
        return [lo]
    crudo = (hi - lo) / max(1, n)
    magnitud = 10 ** _piso_log10(crudo)
    paso = magnitud
    for factor in (1.0, 2.0, 5.0, 10.0):
        paso = magnitud * factor
        if crudo <= paso:
            break
    inicio = paso * math.ceil(lo / paso)
    salida, valor = [], inicio
    while valor <= hi + 1e-9 and len(salida) < 40:
        salida.append(round(valor, 6))
        valor += paso
    return salida or [lo, hi]


def _piso_log10(valor: float) -> int:
    if valor <= 0:
        return 0
    return int(math.floor(math.log10(valor)))


def formatear(valor: float) -> str:
    """Número de eje: sin decimales de más y con espacio de millares."""
    if abs(valor) >= 1000:
        return f"{valor:,.0f}".replace(",", " ")
    if abs(valor) >= 100 or float(valor).is_integer():
        return f"{valor:.0f}"
    if abs(valor) >= 10:
        return f"{valor:.1f}"
    return f"{valor:.2f}".rstrip("0").rstrip(".")


def texto_en(pintor, x: float, y: float, ancho: float, texto: str, donde="AlignLeft"):
    pintor.drawText(QRectF(x, y, ancho, 14), alineacion(donde), texto)
