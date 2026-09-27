"""Ediciones que se deshacen con Ctrl+Z.

Hasta la 0.20 el plugin escribía directo en el proveedor de la capa: rápido,
pero cada borrado, cada partición y cada lateral dibujado quedaban guardados en
el GeoPackage al instante, sin vuelta atrás. Ahora las ediciones del usuario
pasan por el búfer de edición de QGIS, que es lo que alimenta su pila de
deshacer:

* `paso(titulo)` envuelve una acción del usuario: todo lo que se escriba
  dentro, en la capa que sea, es **un** paso de deshacer con ese título. Las
  capas se ponen en edición al escribir en ellas por primera vez y quedan en
  edición al terminar, como después de cualquier herramienta de edición de
  QGIS: se guardan con el botón de siempre.
* `escritura(capa)` es el destino de las escrituras: el búfer si la capa está
  en edición, el proveedor si no. Tiene la misma interfaz que el proveedor, así
  que el código que escribe no cambia.

El problema de fondo es que en QGIS cada capa tiene su propia pila de deshacer,
y Ctrl+Z solo actúa sobre la capa activa. Borrar un lateral toca nodos y
tramos: deshacer solo en una de las dos dejaría tramos colgando de nodos que
no existen. `EnlaceDeshacer` vigila las pilas y, cuando se deshace (o rehace)
un paso del plugin en una capa, hace lo mismo en las otras que tocó ese paso.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Dict, List, Optional, Tuple


def _es_capa(capa) -> bool:
    return capa is not None and hasattr(capa, "isEditable") and hasattr(capa, "dataProvider")


def en_edicion(capa) -> bool:
    try:
        return _es_capa(capa) and bool(capa.isEditable())
    except RuntimeError:        # capa ya destruida por QGIS
        return False


class Escritura:
    """La interfaz de escritura del proveedor, pero sobre el búfer de edición.

    Dentro de un `paso`, lo escrito va al comando que abrió el paso. Fuera de
    él (la capa ya estaba en edición, por ejemplo porque el usuario la puso),
    cada llamada es su propio paso de deshacer: sin eso QGIS crearía uno por
    atributo, y volcar los resultados de mil nodos dejaría mil Ctrl+Z.
    """

    def __init__(self, capa, en_paso: bool = False, titulo: str = "AGROFT Hidráulica"):
        self.capa = capa
        self.en_paso = en_paso
        self.titulo = titulo

    @contextmanager
    def _comando(self):
        if self.en_paso:
            yield
            return
        self.capa.beginEditCommand(self.titulo)
        try:
            yield
        except BaseException:
            self.capa.destroyEditCommand()
            raise
        else:
            self.capa.endEditCommand()

    def addFeatures(self, features):
        """Como el proveedor: (ok, features), y cada una sale con su id nuevo.

        Se añaden de una en una porque `QgsVectorLayer.addFeature` actualiza el
        id del objeto que recibe (es de entrada y salida) y `addFeatures` con
        una lista de Python trabaja sobre copias: el código que usa el id del
        elemento recién creado se quedaría con el de antes.
        """
        lista = list(features)
        ok = True
        with self._comando():
            for f in lista:
                ok = bool(self.capa.addFeature(f)) and ok
        return ok, lista

    def changeAttributeValues(self, cambios: Dict[int, Dict[int, object]]) -> bool:
        ok = True
        with self._comando():
            for fid, valores in cambios.items():
                for indice, valor in valores.items():
                    ok = bool(self.capa.changeAttributeValue(fid, indice, valor)) and ok
        return ok

    def changeGeometryValues(self, cambios) -> bool:
        ok = True
        with self._comando():
            for fid, geometria in cambios.items():
                ok = bool(self.capa.changeGeometry(fid, geometria)) and ok
        return ok

    def deleteFeatures(self, fids) -> bool:
        with self._comando():
            return bool(self.capa.deleteFeatures(list(fids)))

    def __getattr__(self, nombre):
        # lo que no es escribir elementos (nombre, campos, capacidades...) es
        # del proveedor
        return getattr(self.capa.dataProvider(), nombre)


# ---------------------------------------------------------------------------
# Un paso de deshacer
# ---------------------------------------------------------------------------


class Paso:
    """Una acción del usuario: las capas que tocó, con el comando abierto."""

    def __init__(self, titulo: str, enlace: Optional["EnlaceDeshacer"] = None):
        self.titulo = titulo
        self.enlace = enlace
        self.capas: List = []

    def tiene(self, capa) -> bool:
        return any(c is capa for c in self.capas)

    def unir(self, capa) -> bool:
        """Pone la capa en edición y le abre el comando, la primera vez."""
        if self.tiene(capa):
            return True
        try:
            if not capa.isEditable() and not capa.startEditing():
                return False        # solo lectura: escribirá el proveedor
            capa.beginEditCommand(self.titulo)
        except (RuntimeError, AttributeError):
            return False
        self.capas.append(capa)
        return True


_pasos: List[Paso] = []


def paso_activo() -> Optional[Paso]:
    return _pasos[-1] if _pasos else None


@contextmanager
def paso(titulo: str, enlace: Optional["EnlaceDeshacer"] = None):
    """Todo lo que se escriba dentro es un solo Ctrl+Z, en cada capa que toque.

    Las capas se ponen en edición solo cuando se escribe en ellas por primera
    vez: una acción que se cancela antes de escribir no deja ni capas en
    edición ni un paso vacío en la pila. Se puede anidar: manda el paso más
    externo, así que una acción que llama a otra sigue siendo un solo Ctrl+Z.
    Si algo falla dentro, se deshace lo que llevara escrito.
    """
    if _pasos:
        yield _pasos[-1]
        return
    actual = Paso(titulo, enlace)
    _pasos.append(actual)
    try:
        yield actual
    except BaseException:
        for capa in actual.capas:
            try:
                capa.destroyEditCommand()
            except RuntimeError:
                pass
        raise
    else:
        cerradas = []
        for capa in actual.capas:
            try:
                capa.endEditCommand()
                cerradas.append(capa)
            except RuntimeError:
                continue
            try:
                capa.triggerRepaint()
            except (RuntimeError, AttributeError):
                pass
        if enlace is not None and len(cerradas) > 1:
            enlace.enlazar(cerradas)
    finally:
        _pasos.pop()


def escritura(capa, deshacible: bool = True):
    """Dónde escribir.

    Dentro de un `paso`, el búfer de edición (la capa se pone en edición si
    hace falta). Fuera, el búfer si la capa ya estaba en edición y el
    proveedor si no, que es como escribía el plugin antes. `deshacible=False`
    fuerza el proveedor en un paso: para capas de miles de elementos que se
    regeneran enteras, como las plantas de la siembra.
    """
    activo = paso_activo()
    if activo is not None and deshacible and _es_capa(capa) and activo.unir(capa):
        return Escritura(capa, en_paso=True, titulo=activo.titulo)
    if deshacible and en_edicion(capa):
        return Escritura(capa)
    return capa.dataProvider()


# ---------------------------------------------------------------------------
# Deshacer en todas las capas a la vez
# ---------------------------------------------------------------------------


def _mismo(a, b) -> bool:
    """¿Son el mismo objeto de C++? Dos envoltorios de Python pueden no serlo."""
    if a is None or b is None:
        return False
    if a is b:
        return True
    try:
        from qgis.PyQt import sip

        return sip.unwrapinstance(a) == sip.unwrapinstance(b)
    except Exception:  # noqa: BLE001  sin sip (las pruebas) o no envuelto
        return False


class EnlaceDeshacer:
    """Deshace y rehace juntos los pasos que tocaron varias capas.

    Cada grupo recuerda, por capa, el comando que dejó en su pila y el índice
    que tenía al cerrarse. Cuando en una capa se deshace ese comando, en las
    demás se deshace el suyo; cuando se rehace, se rehace.

    Solo se actúa si en la otra capa ese comando está justo en la punta de la
    pila (para deshacer) o justo encima (para rehacer). Si el usuario editó esa
    capa después, deshacer ahí arrastraría también su edición, que no tiene
    nada que ver: en ese caso no se toca. Y un grupo cuyo comando ya no está en
    su sitio (se editó encima de un paso deshecho y la pila lo descartó, o se
    guardó la capa) se olvida: el índice solo no basta para reconocerlo.
    """

    def __init__(self):
        # [(capa, pila, índice tras el paso, comando del paso)]
        self._grupos: List[List[Tuple[object, object, int, object]]] = []
        self._conectadas: Dict[int, Tuple[object, object]] = {}
        self._propagando = False
        self._revirtiendo = False
        self._senales: List[Tuple[object, object]] = []

    def enlazar(self, capas) -> None:
        grupo = []
        for capa in capas:
            pila = self._pila(capa)
            if pila is None:
                return
            marca = pila.index()
            comando = self._comando(pila, marca - 1)
            if comando is None:
                return
            grupo.append((capa, pila, marca, comando))
        for capa, pila, _m, _c in grupo:
            self._conectar(capa, pila)
        self._grupos.append(grupo)
        self._grupos = self._grupos[-200:]

    @staticmethod
    def _pila(capa):
        try:
            return capa.undoStack()
        except (RuntimeError, AttributeError):
            return None

    @staticmethod
    def _comando(pila, indice: int):
        if indice < 0:
            return None
        try:
            if indice >= pila.count():
                return None
            return pila.command(indice)
        except (RuntimeError, AttributeError):
            return None

    def _vigente(self, entrada) -> bool:
        _capa, pila, marca, comando = entrada
        return _mismo(self._comando(pila, marca - 1), comando)

    def _conectar(self, capa, pila) -> None:
        clave = id(pila)
        if clave in self._conectadas:
            return

        def al_cambiar(indice, pila=pila):
            self._al_cambiar(pila, indice)

        pila.indexChanged.connect(al_cambiar)
        self._conectadas[clave] = (pila, al_cambiar)
        # «Descartar ediciones» deshace toda la pila de una capa; eso no es
        # un Ctrl+Z y no debe arrastrar a las demás
        for senal, valor in (("beforeRollBack", True), ("afterRollBack", False)):
            s = getattr(capa, senal, None)
            if s is not None:
                def marcar(*_args, v=valor):
                    self._revirtiendo = v

                try:
                    s.connect(marcar)
                    self._senales.append((s, marcar))
                except (RuntimeError, TypeError, AttributeError):
                    pass

    def _al_cambiar(self, pila, indice: int) -> None:
        if self._propagando or self._revirtiendo:
            return
        try:
            vacia = pila.count() == 0
        except RuntimeError:
            return
        if vacia:
            # QGIS vacía la pila al guardar la capa: no es un Ctrl+Z
            self._grupos = [g for g in self._grupos if all(x[1] is not pila for x in g)]
            return
        self._propagando = True
        try:
            vivos = []
            for grupo in self._grupos:
                if not all(self._vigente(e) for e in grupo):
                    continue                  # su paso ya no está: se olvida
                vivos.append(grupo)
                propio = [e for e in grupo if e[1] is pila]
                if not propio:
                    continue
                marca = propio[0][2]
                deshecho = indice < marca
                for _capa, otra, su_marca, _cmd in grupo:
                    if otra is pila:
                        continue
                    try:
                        if deshecho and otra.index() == su_marca:
                            otra.undo()
                        elif not deshecho and otra.index() == su_marca - 1:
                            otra.redo()
                    except RuntimeError:
                        continue
            self._grupos = vivos
        finally:
            self._propagando = False

    def olvidar(self) -> None:
        """Suelta las pilas. Se llama al descargar el plugin."""
        for pila, funcion in self._conectadas.values():
            try:
                pila.indexChanged.disconnect(funcion)
            except (RuntimeError, TypeError):
                pass
        for senal, funcion in self._senales:
            try:
                senal.disconnect(funcion)
            except (RuntimeError, TypeError):
                pass
        self._senales.clear()
        self._conectadas.clear()
        self._grupos.clear()
