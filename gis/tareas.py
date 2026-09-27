"""Cálculos largos en segundo plano, con el gestor de tareas de QGIS.

Una red de dos mil emisores tarda unos segundos en EPANET, y wntr puede tardar
medio minuto la primera vez solo en importarse. Hecho en el hilo de la
interfaz, QGIS se queda en blanco ese tiempo y Windows ofrece cerrarlo. Con un
`QgsTask` el cálculo corre en otro hilo, aparece en la barra de tareas de QGIS
con su nombre y el mapa sigue respondiendo.

Lo que corre en el otro hilo tiene que ser Python puro: el motor recibe el
objeto `Red`, que no es de QGIS, y devuelve un resultado. Las capas se tocan
después, en `al_terminar`, que QGIS llama ya en el hilo principal.

Si no hay gestor de tareas (las pruebas, o un QGIS sin interfaz) el trabajo se
hace en el acto y `al_terminar` se llama igual, así que quien lanza no tiene
que distinguir los dos casos.
"""

from __future__ import annotations

import traceback
from typing import Callable, Optional


def _registrar(texto: str) -> None:
    """Al registro de mensajes de QGIS, pestaña «AGROFT Hidráulica»."""
    try:
        from qgis.core import Qgis, QgsMessageLog

        nivel = getattr(Qgis, "Critical", None) or Qgis.MessageLevel.Critical
        QgsMessageLog.logMessage(texto, "AGROFT Hidráulica", nivel)
    except Exception:  # noqa: BLE001
        print(texto)


def _gestor():
    try:
        from qgis.core import QgsApplication, QgsTask

        gestor = QgsApplication.taskManager()
        QgsTask.fromFunction        # noqa: B018  existe en todo QGIS 3 y 4
    except Exception:  # noqa: BLE001  sin QGIS, o con los dobles de las pruebas
        return None
    return gestor


def hay_gestor() -> bool:
    return _gestor() is not None


def lanzar(
    descripcion: str,
    trabajo: Callable[[], object],
    al_terminar: Callable[[object, Optional[BaseException]], None],
    sincrono: bool = False,
):
    """Corre `trabajo()` en segundo plano y luego `al_terminar(resultado, error)`.

    Devuelve la tarea, que quien llama **tiene que guardar**: si Python la
    recoge como basura mientras corre, QGIS se cae. Devuelve None si el trabajo
    se hizo en el acto.
    """
    gestor = None if sincrono else _gestor()
    if gestor is None:
        try:
            resultado = trabajo()
        except Exception as exc:  # noqa: BLE001  el error se entrega, no se pierde
            al_terminar(None, exc)
        else:
            al_terminar(resultado, None)
        return None

    from qgis.core import QgsTask

    def en_el_hilo(_tarea):
        return trabajo()

    def de_vuelta(excepcion, resultado=None):
        # QgsTask.fromFunction pasa la excepción del trabajo, o None si terminó.
        # Lo que falle aquí dentro QGIS lo atrapa y lo guarda sin decir nada:
        # sin este try, un error al publicar los resultados desaparecería.
        try:
            al_terminar(resultado, excepcion)
        except Exception:  # noqa: BLE001
            _registrar(traceback.format_exc())

    tarea = QgsTask.fromFunction(descripcion, en_el_hilo, on_finished=de_vuelta)
    gestor.addTask(tarea)
    return tarea
