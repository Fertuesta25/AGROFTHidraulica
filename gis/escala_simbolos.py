"""Símbolos que acompañan al zoom (0.126.0).

Ventosas, purgas, válvulas y bombas se dibujaban siempre con los mismos
milímetros en pantalla. De lejos tapaban la red, que a 1:40 000 mide unos pocos
centímetros; de cerca quedaban chicos frente a las tuberías. Ahora crecen y se
achican con la escala del mapa, pero suavemente y entre un mínimo y un máximo:
a la escala de referencia miden lo de siempre.
"""

from __future__ import annotations

#: escala a la que el símbolo mide su tamaño nominal (la de revisar una finca)
ESCALA_REFERENCIA = 10000.0
#: cuánto se nota el zoom: 1 sería tamaño fijo en el terreno, 0 fijo en pantalla
EXPONENTE = 0.35
FACTOR_MIN, FACTOR_MAX = 0.55, 1.5

#: el mismo factor, como expresión de QGIS. En la leyenda no hay escala de
#: mapa: `coalesce` deja ahí el tamaño nominal en vez de un símbolo invisible.
EXPRESION_FACTOR = (
    f"min({FACTOR_MAX}, max({FACTOR_MIN}, "
    f"({ESCALA_REFERENCIA:.0f} / max(coalesce(@map_scale, {ESCALA_REFERENCIA:.0f}), 1))"
    f" ^ {EXPONENTE}))"
)


def factor(escala) -> float:
    """Por cuánto se multiplica el tamaño nominal a la escala 1:`escala`."""
    try:
        escala = float(escala)
    except (TypeError, ValueError):
        return 1.0
    if not escala > 0:
        return 1.0
    return min(FACTOR_MAX, max(FACTOR_MIN, (ESCALA_REFERENCIA / max(escala, 1.0)) ** EXPONENTE))


def expresion_tamano(tamano_mm: float) -> str:
    return f"{float(tamano_mm):.3f} * {EXPRESION_FACTOR}"


def segun_zoom(marcador):
    """Hace que el marcador (y los desplazamientos de sus capas) siga al zoom.

    Devuelve el mismo marcador. Si este QGIS no lo permite, lo deja como estaba:
    la simbología nunca bloquea.
    """
    if marcador is None:
        return marcador
    try:
        from qgis.core import QgsProperty

        tamano = float(marcador.size())
        if tamano > 0:
            marcador.setDataDefinedSize(QgsProperty.fromExpression(expresion_tamano(tamano)))
    except Exception:  # noqa: BLE001
        from ..core.registro import silenciado

        silenciado()
    return marcador
