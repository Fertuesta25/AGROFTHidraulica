"""AGROFT HIDRÁULICA — plugin de QGIS para diseño de riego presurizado."""


def classFactory(iface):  # noqa: N802  (nombre exigido por QGIS)
    from .plugin import AgroftHidraulica

    return AgroftHidraulica(iface)
