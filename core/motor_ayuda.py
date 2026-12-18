"""Qué decirle al usuario sobre el motor EPANET (0.136.0).

El plugin funciona sin instalar nada: si no hay EPANET, calcula con su solver
interno. `epyt` es opcional y se instala aparte, porque el repositorio de QGIS
no admite un motor compilado dentro del plugin y el plugin no ejecuta `pip`
por su cuenta. Aquí está el texto de esa explicación, sin Qt, para poder
probarlo y traducirlo.
"""

from __future__ import annotations

import os
import sys
from typing import List

from .i18n import tr

PAQUETE = "epyt"


def comando(sistema: str = "") -> str:
    """La línea que hay que ejecutar para instalar epyt."""
    sistema = sistema or ("windows" if os.name == "nt" else "otro")
    if sistema == "windows":
        return "python -m pip install --user epyt"
    return f"{interprete()} -m pip install --user epyt"


def interprete() -> str:
    """El Python de QGIS (no el del sistema), donde tiene que ir epyt."""
    nombre = "python.exe" if os.name == "nt" else "python3"
    for base in (getattr(sys, "prefix", ""), getattr(sys, "base_prefix", "")):
        for c in (os.path.join(base, nombre), os.path.join(base, "bin", nombre)):
            if base and os.path.isfile(c):
                return c
    return nombre


def donde_ejecutar(sistema: str = "") -> str:
    sistema = sistema or ("windows" if os.name == "nt" else "otro")
    if sistema == "windows":
        return tr("En Windows: abra el «OSGeo4W Shell», que está en el menú de inicio dentro "
                  "del grupo de QGIS, pegue el comando y pulse Intro.")
    return tr("En Linux o macOS: abra una terminal, pegue el comando y pulse Intro.")


def cuando_conviene() -> List[str]:
    """Para qué sirve instalarlo: lo que el solver interno no hace."""
    return [
        tr("redes con mallas (el solver interno solo resuelve redes ramificadas)"),
        tr("válvulas sostenedoras de presión (PSV) o de control de caudal (FCV) actuando"),
        tr("comparar el cálculo por demanda (DDA) con el dependiente de la presión (PDA)"),
        tr("calcular con EPANET 2.3, el motor de referencia, para respaldar la memoria"),
    ]


def resumen_sin_motor() -> str:
    return tr("Sin motor EPANET: se calcula con el solver interno, que resuelve las redes "
              "ramificadas (casi todas las de riego). EPANET es opcional.")


def html(sistema: str = "") -> str:
    """El texto del diálogo, en HTML sencillo."""
    puntos = "".join(f"<li>{p}</li>" for p in cuando_conviene())
    return (
        "<p>" + tr("<b>El plugin funciona sin instalar nada.</b> Si no encuentra EPANET, "
                   "calcula con su solver interno, que resuelve las redes ramificadas: "
                   "casi todas las de riego.") + "</p>"
        + "<p>" + tr("Conviene instalar el motor EPANET (paquete <b>epyt</b>) para:") + "</p>"
        + f"<ul>{puntos}</ul>"
        + "<p>" + tr("<b>Cómo instalarlo.</b> {donde} Después reinicie QGIS y pulse "
                     "«Comprobar de nuevo».").format(donde=donde_ejecutar(sistema)) + "</p>"
    )
