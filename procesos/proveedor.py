"""El proveedor que registra los algoritmos en la caja de Procesos."""

from __future__ import annotations

import os

from qgis.core import QgsProcessingProvider

from .algoritmos import ALGORITMOS, DIR_ICONOS


class ProveedorHidraulica(QgsProcessingProvider):

    def id(self):
        return "agroft_hidraulica"

    def name(self):
        return "AGROFT Hidráulica"

    def longName(self):
        return "AGROFT Hidráulica: redes de riego presurizado"

    def icon(self):
        try:
            from qgis.PyQt.QtGui import QIcon

            return QIcon(os.path.join(os.path.dirname(DIR_ICONOS), "icono.svg"))
        except Exception:  # noqa: BLE001
            return super().icon()

    def loadAlgorithms(self):
        for clase in ALGORITMOS:
            self.addAlgorithm(clase())


def registrar():
    """Crea y registra el proveedor. Devuelve el proveedor o None si no se pudo."""
    try:
        from qgis.core import QgsApplication

        proveedor = ProveedorHidraulica()
        if QgsApplication.processingRegistry().addProvider(proveedor):
            return proveedor
    except Exception:  # noqa: BLE001  QGIS sin Procesos, o un doble
        return None
    return None


def quitar(proveedor) -> None:
    if proveedor is None:
        return
    try:
        from qgis.core import QgsApplication

        QgsApplication.processingRegistry().removeProvider(proveedor)
    except Exception:  # noqa: BLE001
        pass
