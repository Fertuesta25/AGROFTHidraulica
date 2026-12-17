"""Modo básico y avanzado del panel (0.126.0).

El plugin fue sumando ajustes y verificaciones de especialista: el transitorio
del golpe de ariete, la inercia del grupo de bombeo, el reparto de la carga en
la subunidad. Para diseñar una red corriente estorban. En modo básico el panel
y «Parámetros del proyecto» enseñan lo esencial; «Avanzado» lo enseña todo.

Ocultar no es desactivar: un ajuste avanzado sigue valiendo lo que valga. Por
eso el diálogo avisa cuando hay alguno oculto con un valor distinto del de
fábrica. El menú y el buscador llevan siempre todas las acciones.
"""

from __future__ import annotations

import contextlib
from ..core.i18n import tr

CLAVE = "agroft_hidraulica/modo_avanzado"

#: controles del panel que solo se ven en modo avanzado (sus atributos)
CONTROLES_AVANZADOS = (
    # modelo hidráulico
    "spn_temp_agua", "spn_locales_lat",
    # criterios de diseño
    "spn_reparto", "spn_margen_pc", "chk_reajustar_consignas",
    # golpe de ariete
    "spn_p_min_transitorio", "chk_subunidades_cierran", "spn_p_cierre_subunidad",
    "spn_inercia_grupo",
    # ventosas
    "spn_ven_tolerancia", "spn_ven_pendiente", "spn_ven_separacion",
    # bomba
    "cmb_frecuencia",
)

#: botones de Verificaciones que solo se ven en modo avanzado (su acción)
ACCIONES_AVANZADAS = ("simular_ariete", "protecciones", "clases", "alivio", "reguladoras",
                      "comparar")


def leer(ajustes) -> bool:
    """True si el usuario dejó el modo avanzado. Por omisión, básico."""
    try:
        return bool(ajustes.value(CLAVE, False, type=bool))
    except Exception:  # noqa: BLE001  sin ajustes, lo esencial
        return False


def guardar(ajustes, avanzado: bool) -> None:
    with contextlib.suppress(Exception):
        ajustes.setValue(CLAVE, bool(avanzado))


def etiqueta_de(control):
    """El rótulo que acompaña al control en su formulario, o None."""
    padre = control.parentWidget() if hasattr(control, "parentWidget") else None
    while padre is not None:
        formulario = padre.layout() if hasattr(padre, "layout") else None
        buscar = getattr(formulario, "labelForField", None)
        if buscar is not None:
            try:
                rotulo = buscar(control)
            except (TypeError, RuntimeError):
                rotulo = None
            if rotulo is not None:
                return rotulo
        padre = padre.parentWidget()
    return None


def mostrar(control, visible: bool) -> None:
    """Enseña u oculta el control con su rótulo."""
    control.setVisible(visible)
    rotulo = etiqueta_de(control)
    if rotulo is not None:
        rotulo.setVisible(visible)


def texto_ocultos(n: int) -> str:
    if n <= 0:
        return ""
    if n == 1:
        return ("Hay 1 ajuste avanzado oculto con un valor distinto del de fábrica: "
                "sigue aplicándose. Marque «Avanzado» para verlo.")
    return (tr("Hay {n} ajustes avanzados ocultos con un valor distinto del de fábrica: siguen aplicándose. Marque «Avanzado» para verlos.").format(n=n))
