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

from ..core.registro import silenciado

from contextlib import contextmanager
from typing import Dict, List, Optional, Tuple

from ..compat import vivo

try:                                     # Qt 6: QtGui; Qt 5: QtWidgets
    from qgis.PyQt.QtGui import QUndoCommand
except ImportError:                      # pragma: no cover - según la versión
    try:
        from qgis.PyQt.QtWidgets import QUndoCommand
    except ImportError:
        QUndoCommand = None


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

    def __init__(self, capa, en_paso: bool = False, titulo: str = "AGROFT Riego"):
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
        # con cientos de elementos (los emisores de un portalateral), la señal
        # de cada alta se calla y se avisa al final: `dataChanged` hace además
        # que QGIS rehaga su índice de enganche con todo lo nuevo
        callar = len(lista) >= self.MUCHOS and hasattr(self.capa, "blockSignals")
        antes = self.capa.blockSignals(True) if callar else None
        try:
            with self._comando():
                for f in lista:
                    ok = bool(self.capa.addFeature(f)) and ok
        finally:
            if callar:
                self.capa.blockSignals(bool(antes))
                _avisar_cambios(self.capa)
        return ok, lista

    #: A partir de cuántos valores se escriben con las señales de la capa en
    #: silencio. Cada valor escrito en el búfer emite una señal que QGIS
    #: atiende (tabla de atributos, enganche, repintado): con miles de tramos
    #: eso era la mayor parte del tiempo. Se callan durante la escritura y al
    #: final se avisa una sola vez.
    MUCHOS = 300

    #: A partir de cuántos valores se escribe por el proveedor con un comando
    #: de deshacer propio (ver `_ComandoProveedor`).
    MASIVO = 1000

    def changeAttributeValues(self, cambios: Dict[int, Dict[int, object]]) -> bool:
        ok = True
        total = sum(len(v) for v in cambios.values())
        callar = total >= self.MUCHOS and hasattr(self.capa, "blockSignals")
        antes = self.capa.blockSignals(True) if callar else None
        try:
            with self._comando():
                if total >= self.MASIVO:
                    cambios = self._por_el_proveedor(cambios)
                for fid, valores in cambios.items():
                    for indice, valor in valores.items():
                        ok = bool(self.capa.changeAttributeValue(fid, indice, valor)) and ok
        finally:
            if callar:
                self.capa.blockSignals(bool(antes))
                _avisar_cambios(self.capa)
        return ok

    def _por_el_proveedor(self, cambios: Dict[int, Dict[int, object]]):
        """Escribe por el proveedor lo que se puede; devuelve lo que no.

        En el búfer, QGIS crea un comando de deshacer por valor, y deshacer un
        paso con miles crece con el cuadrado: 4 000 valores tardaban 2 s y
        30 000 más de un minuto. Lo que no tiene nada pendiente en el búfer
        (ni es un elemento nuevo o borrado, ni tiene ese campo editado) se
        escribe de golpe en el proveedor con un comando propio en la misma
        pila, que guarda los valores de antes: Ctrl+Z, rehacer y «Descartar
        ediciones» siguen funcionando, y deshacer cuesta lo mismo que escribir.
        """
        capa = self.capa
        try:
            pila = capa.undoStack()
            proveedor = capa.dataProvider()
            bufer = capa.editBuffer()
            pendientes = bufer.changedAttributeValues() if bufer is not None else {}
            nuevos = set(bufer.addedFeatures()) if bufer is not None else set()
            borrados = set(bufer.deletedFeatureIds()) if bufer is not None else set()
        except (AttributeError, RuntimeError, TypeError):
            return cambios
        if QUndoCommand is None or pila is None or not hasattr(pila, "push") \
                or not _puede_cambiar_atributos(proveedor):
            return cambios
        directos, resto = {}, {}
        for fid, valores in cambios.items():
            ocupados = set(pendientes.get(fid, {}) or {})
            if fid < 0 or fid in nuevos or fid in borrados or ocupados & set(valores):
                resto[fid] = valores
            else:
                directos[fid] = valores
        if not directos:
            return cambios
        viejos = _valores_actuales(proveedor, directos)
        if viejos is None:
            return cambios
        comando = _ComandoProveedor(capa, directos, viejos, self.titulo)
        _COMANDOS_VIVOS.append(comando)
        del _COMANDOS_VIVOS[:-50]
        pila.push(comando)
        if not comando.ok:
            return cambios
        return resto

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


#: Los últimos comandos propios: la pila los posee, pero un envoltorio de
#: Python que nadie referencia podría recogerse antes de tiempo.
_COMANDOS_VIVOS: List[object] = []


def _puede_cambiar_atributos(proveedor) -> bool:
    try:
        from qgis.core import QgsVectorDataProvider

        bandera = getattr(QgsVectorDataProvider, "ChangeAttributeValues", None)
        if bandera is None:
            from qgis.core import Qgis

            bandera = Qgis.VectorProviderCapability.ChangeAttributeValues
        return bool(proveedor.capabilities() & bandera)
    except Exception:  # noqa: BLE001 - sin poder saberlo, por el búfer
        silenciado()
        return False


def _valores_actuales(proveedor, cambios) -> Optional[Dict[int, Dict[int, object]]]:
    """Los valores que tienen ahora esos campos de esos elementos."""
    try:
        from qgis.core import QgsFeatureRequest

        from ..compat import buscar_enum

        indices = sorted({i for v in cambios.values() for i in v})
        peticion = QgsFeatureRequest().setFilterFids(list(cambios))
        sin_geom = buscar_enum(QgsFeatureRequest, "NoGeometry")
        if sin_geom is not None:
            peticion.setFlags(sin_geom)
        peticion.setSubsetOfAttributes(indices)
        viejos = {}
        for f in proveedor.getFeatures(peticion):
            atributos = f.attributes()
            viejos[f.id()] = {i: atributos[i] for i in cambios.get(f.id(), {})}
        if len(viejos) != len(cambios):
            return None
        return viejos
    except Exception:  # noqa: BLE001 - sin los de antes no hay deshacer
        silenciado()
        return None


if QUndoCommand is not None:

    class _ComandoProveedor(QUndoCommand):
        """Valores escritos en el proveedor, con los de antes para deshacer."""

        def __init__(self, capa, nuevos, viejos, texto):
            super().__init__(texto)
            self._capa = capa
            self._nuevos = nuevos
            self._viejos = viejos
            self.ok = True

        def _poner(self, valores):
            capa = self._capa
            if not vivo(capa):
                return
            try:
                self.ok = bool(capa.dataProvider().changeAttributeValues(valores))
            except (RuntimeError, TypeError):
                self.ok = False
                return
            _avisar_cambios(capa)

        def redo(self):
            self._poner(self._nuevos)

        def undo(self):
            self._poner(self._viejos)
else:                                    # pragma: no cover
    _ComandoProveedor = None


def _avisar_cambios(capa) -> None:
    """Lo que QGIS habría oído valor a valor, dicho una vez al final."""
    for nombre in ("layerModified", "dataChanged"):
        senal = getattr(capa, nombre, None)
        if senal is None:
            continue
        try:
            senal.emit()
        except (AttributeError, RuntimeError, TypeError):
            pass
    try:
        capa.triggerRepaint()
    except (AttributeError, RuntimeError):
        pass


class EscrituraResultados:
    """Escribe resultados del cálculo sin pasar por el búfer si no hace falta.

    Presión, caudal, velocidad y pérdidas no son ediciones del usuario: se
    rehacen en cada cálculo y no tiene sentido deshacerlas una a una. Por el
    búfer de edición, además, cada valor es un comando de deshacer y una señal
    de QGIS, y con 9 000 tramos y diez campos eran cien mil: el cálculo y el
    predimensionado se quedaban congelados decenas de segundos.

    Así que van directo al proveedor, en una sola llamada, salvo lo que el
    búfer ya tenga pendiente para ese mismo elemento y campo (un elemento
    recién dibujado y sin guardar, o un valor que el usuario editó a mano):
    eso va al búfer, porque si no el valor del búfer taparía al nuevo.
    """

    def __init__(self, capa):
        self.capa = capa

    def _pendientes(self):
        """{fid: {índices}} de lo que el búfer tiene sin guardar; None si no se sabe."""
        try:
            eb = self.capa.editBuffer()
        except (AttributeError, RuntimeError):
            return None
        if eb is None:
            return None
        pendientes: Dict[int, set] = {}
        try:
            for fid, valores in eb.changedAttributeValues().items():
                pendientes.setdefault(fid, set()).update(valores.keys())
            for fid in eb.addedFeatures().keys():
                pendientes[fid] = None          # todo el elemento vive en el búfer
        except (AttributeError, RuntimeError, TypeError):
            return None
        return pendientes

    def changeAttributeValues(self, cambios: Dict[int, Dict[int, object]]) -> bool:
        if not cambios:
            return True
        if not en_edicion(self.capa):
            return self.capa.dataProvider().changeAttributeValues(cambios)
        pendientes = self._pendientes()
        if pendientes is None:
            # un QGIS (o un doble) que no deja mirar el búfer: como antes
            return Escritura(self.capa, titulo="Resultados del cálculo").changeAttributeValues(cambios)
        al_proveedor: Dict[int, Dict[int, object]] = {}
        al_bufer: Dict[int, Dict[int, object]] = {}
        for fid, valores in cambios.items():
            ocupados = pendientes.get(fid, set()) if fid in pendientes else set()
            for indice, valor in valores.items():
                if ocupados is None or indice in ocupados or fid < 0:
                    al_bufer.setdefault(fid, {})[indice] = valor
                else:
                    al_proveedor.setdefault(fid, {})[indice] = valor
        ok = True
        if al_proveedor:
            ok = bool(self.capa.dataProvider().changeAttributeValues(al_proveedor)) and ok
        if al_bufer:
            ok = Escritura(self.capa, titulo="Resultados del cálculo").changeAttributeValues(al_bufer) and ok
        return ok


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
        silenciado()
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
        # id(pila) -> (capa, pila, función conectada a indexChanged)
        self._conectadas: Dict[int, Tuple[object, object, object]] = {}
        self._propagando = False
        self._revirtiendo = False
        # (capa, nombre de la señal, función): la señal se pide a la capa al
        # desconectar, y solo si la capa sigue viva. Guardar la señal ya ligada
        # y desconectarla después de que QGIS borró la capa cierra QGIS en seco
        # (access violation en QObject::disconnect), que es lo que pasaba al
        # salir de QGIS: borra las capas antes de descargar los complementos.
        self._senales: List[Tuple[object, str, object]] = []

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
        self._conectadas[clave] = (capa, pila, al_cambiar)
        # «Descartar ediciones» deshace toda la pila de una capa; eso no es
        # un Ctrl+Z y no debe arrastrar a las demás
        for nombre, valor in (("beforeRollBack", True), ("afterRollBack", False)):
            s = getattr(capa, nombre, None)
            if s is not None:
                def marcar(*_args, v=valor):
                    self._revirtiendo = v

                try:
                    s.connect(marcar)
                    self._senales.append((capa, nombre, marcar))
                except (RuntimeError, TypeError, AttributeError):
                    pass
        # Cuando QGIS borra la capa (al quitarla, al cerrar el proyecto o al
        # salir) se la olvida sin desconectar nada: sus conexiones mueren con
        # ella, y tocarla ya muerta es lo que tumba a QGIS. `vivo()` no basta:
        # una capa que QGIS creó al abrir el proyecto no avisa a sip al morir.
        for nombre in ("willBeDeleted", "destroyed"):
            s = getattr(capa, nombre, None)
            if s is None:
                continue
            def soltar(*_a, c=capa, p=pila):
                self._soltar_capa(c, p)

            try:
                s.connect(soltar)
                self._senales.append((capa, nombre, soltar))
            except (RuntimeError, TypeError, AttributeError):
                pass

    def _soltar_capa(self, capa, pila) -> None:
        """La capa va a desaparecer: fuera de todo, sin tocarla."""
        self._conectadas.pop(id(pila), None)
        self._senales = [e for e in self._senales if e[0] is not capa]
        self._grupos = [g for g in self._grupos
                        if all(x[0] is not capa and x[1] is not pila for x in g)]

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
        for capa, pila, funcion in list(self._conectadas.values()):
            if not (vivo(capa) and vivo(pila)):
                continue
            try:
                pila.indexChanged.disconnect(funcion)
            except (RuntimeError, TypeError):
                pass
        for capa, nombre, funcion in list(self._senales):
            if not vivo(capa):
                continue
            try:
                getattr(capa, nombre).disconnect(funcion)
            except (RuntimeError, TypeError, AttributeError):
                pass
        self._senales.clear()
        self._conectadas.clear()
        self._grupos.clear()
