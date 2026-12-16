"""Autoensamblado (snapping) mientras se usan las herramientas del plugin.

Las herramientas ya preguntaban por el enganche con `snappingUtils().snapToMap()`,
pero eso respeta la configuración del proyecto: si el usuario no la tiene
activada, no engancha nada y la red queda con extremos a milímetros de su nodo
—que es exactamente el fallo que después aparece como «nodos desconectados de la
fuente».

Aquí se activa el enganche sobre las capas del plugin al empezar a dibujar y se
devuelve el proyecto a como estaba al cambiar de herramienta.

Dos detalles de la API de QGIS que hay que tener presentes:

* `QgsProject.snappingConfig()` devuelve **por valor**: cada llamada da una copia
  independiente, así que se puede modificar sin tocar el proyecto. En cambio
  `QgsSnappingConfig` **no expone constructor de copia a Python** —solo
  `QgsSnappingConfig(project)`—, de modo que para tener dos copias hay que pedir
  dos veces la configuración, no copiar una.
* `IndividualLayerSettings` tiene dos constructores de cuatro argumentos: el
  vigente toma `Qgis.SnappingTypes` (banderas) y el obsoleto toma el enumerado
  antiguo, donde el valor 3 significa «segmento». Llamando con los seis
  argumentos se fuerza el vigente; con cuatro se corre el riesgo de pedir
  vértice+segmento (1|2 = 3) y que QGIS lo entienda como «solo segmento», que es
  justo lo contrario de lo que hace falta para enganchar nodos.

Toda la resolución de enumerados pasa por `compat`: entre QGIS 3 y 4 se movieron
de `QgsSnappingConfig` / `QgsTolerance` a `Qgis`.
"""

from __future__ import annotations

from ..core.registro import silenciado

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.core import QgsProject, QgsSnappingConfig, QgsVectorLayer

from ..compat import buscar_enum
from ..core import geometria as geo

try:  # QGIS 4 movió el enumerado a Qgis.MapToolUnit; la clase puede desaparecer
    from qgis.core import QgsTolerance
except ImportError:  # pragma: no cover
    QgsTolerance = None  # type: ignore

TOLERANCIA_PX = 12.0


def _anidado(clase, grupo: str, nombre: str):
    """`clase.grupo.nombre`, si existe."""
    contenedor = getattr(clase, grupo, None)
    return getattr(contenedor, nombre, None) if contenedor is not None else None


def _modo(nombre: str):
    valor = buscar_enum(QgsSnappingConfig, nombre)
    if valor is not None:
        return valor
    from qgis.core import Qgis

    return _anidado(Qgis, "SnappingMode", nombre)


def _tipos(centros: bool = False):
    """Vértice + segmento (y el centro del segmento), como banderas combinadas.

    El centro del segmento existe desde QGIS 3.12 (`MiddleOfSegmentFlag`) y en
    QGIS 4 como `Qgis.SnappingType.MiddleOfSegment`; si no está, se omite.
    """
    from qgis.core import Qgis

    pares = [("VertexFlag", "Vertex"), ("SegmentFlag", "Segment")]
    if centros:
        pares.append(("MiddleOfSegmentFlag", "MiddleOfSegment"))
    combinado = None
    for viejo, nuevo in pares:
        valor = getattr(QgsSnappingConfig, viejo, None)
        if valor is None:
            valor = _anidado(Qgis, "SnappingType", nuevo)
        if valor is None:
            continue
        combinado = valor if combinado is None else combinado | valor
    return combinado


def _unidades_pixeles():
    if QgsTolerance is not None:
        valor = buscar_enum(QgsTolerance, "Pixels")
        if valor is not None:
            return valor
    from qgis.core import Qgis

    return _anidado(Qgis, "MapToolUnit", "Pixels")


def _poner_tipos(config, tipos) -> None:
    """setTypeFlag si existe; si no, el setter antiguo con vértice y segmento."""
    metodo = getattr(config, "setTypeFlag", None)
    if metodo is not None:
        try:
            metodo(tipos)
            return
        except (TypeError, ValueError):
            pass
    metodo = getattr(config, "setType", None)
    if metodo is None:
        return
    # el enumerado antiguo no son banderas: 2 = vértice y segmento
    antiguo = buscar_enum(QgsSnappingConfig, "VertexAndSegment")
    try:
        metodo(antiguo if antiguo is not None else tipos)
    except (TypeError, ValueError):
        pass


def _nuevo_ajuste(habilitado: bool, tipos, tolerancia: float, unidades):
    """`IndividualLayerSettings`, forzando la firma vigente de seis argumentos."""
    clase = getattr(QgsSnappingConfig, "IndividualLayerSettings", None)
    if clase is None:
        return None
    for args in (
        (habilitado, tipos, tolerancia, unidades, 0.0, 0.0),
        (habilitado, tipos, tolerancia, unidades),
    ):
        try:
            return clase(*args)
        except (TypeError, ValueError):
            continue
    return None


def _ajuste_actual(config, capa):
    """El `IndividualLayerSettings` que el proyecto tiene para esta capa, o None."""
    try:
        ajuste = config.individualLayerSettings(capa)
        if ajuste is not None:
            return ajuste
    except (TypeError, AttributeError):
        pass
    try:
        for otra, ajuste in config.individualLayerSettings().items():
            if otra is not None and otra.id() == capa.id():
                return ajuste
    except (AttributeError, TypeError, RuntimeError):
        pass
    return None


def en_el_proyecto(capa) -> bool:
    """Si la capa sigue registrada en el proyecto, y es ella misma.

    Registrar en la configuración de autoensamblado una capa que el proyecto ya
    no tiene deja al proyecto guardando un puntero a algo que no existe. QGIS no
    se entera hasta que construye el índice, y entonces no lanza una excepción:
    se cierra. Por eso esta comprobación no es paranoia, es la única barrera.
    """
    if capa is None:
        return False
    try:
        return QgsProject.instance().mapLayer(capa.id()) is capa
    except (RuntimeError, AttributeError, TypeError):
        return False


def utilizable(capa) -> bool:
    """Capa vectorial viva, en el proyecto, válida y con un CRS que se entiende.

    El CRS importa porque el índice de enganche se construye transformando la
    extensión del lienzo al sistema de la capa: con un CRS inválido, esa
    transformación es donde QGIS se cae.
    """
    if not isinstance(capa, QgsVectorLayer) or not en_el_proyecto(capa):
        return False
    try:
        if not capa.isValid():
            return False
        crs = capa.crs()
        return crs is not None and crs.isValid()
    except (RuntimeError, AttributeError):
        return False


def capas_utilizables(capas: Sequence[QgsVectorLayer]) -> List[QgsVectorLayer]:
    return [c for c in capas or [] if utilizable(c)]


def _nombre_modo(valor) -> str:
    for nombre in ("AdvancedConfiguration", "AllLayers", "ActiveLayer"):
        if valor == _modo(nombre):
            return nombre
    return repr(valor)


def _purgar(config) -> int:
    """Apaga en la configuración las capas que ya no están en el proyecto.

    Devuelve cuántas quitó. No se pueden borrar entradas de un
    `QgsSnappingConfig` desde Python, pero sí dejarlas apagadas, que basta:
    QGIS no construye índice para una capa apagada.
    """
    try:
        ajustes = config.individualLayerSettings()
    except (AttributeError, RuntimeError, TypeError):
        return 0
    quitadas = 0
    for capa, ajuste in list(ajustes.items()):
        if utilizable(capa):
            continue
        try:
            ajuste.setEnabled(False)
            config.setIndividualLayerSettings(capa, ajuste)
            quitadas += 1
        except (AttributeError, RuntimeError, TypeError):
            continue
    return quitadas


@dataclass
class Coincidencia:
    """Un punto al que engancharse, encontrado por el propio plugin."""

    x: float
    y: float
    capa: str = ""
    vertice: bool = True
    #: "vertice" | "cruce" | "segmento". `vertice` se conserva porque es lo que
    #: mira el resto del plugin; `clase` distingue además el cruce, que no es un
    #: punto dibujado por nadie sino donde dos líneas se pisan.
    clase: str = "vertice"
    #: En qué línea o anillo cayó (índice en `EngancheLocal.lineas`) y a qué
    #: distancia de su inicio, medida a lo largo. Es lo que permite seguir el
    #: borde de un sector vecino entre dos clics. -1 si cayó en un punto.
    anillo: int = -1
    s: float = 0.0

    @property
    def punto(self):
        return (self.x, self.y)


class EngancheLocal:
    """Enganche propio del plugin sobre sus capas, sin pasar por el proyecto.

    El enganche de QGIS depende de que el proyecto tenga la configuración
    adecuada y de que la versión acepte los enumerados que se le pasan. Eso es
    una cadena larga para algo tan crítico como que el extremo de una tubería
    caiga exactamente sobre su nodo: si falla en cualquier eslabón, el usuario no
    se entera hasta que el análisis dice «nodos desconectados de la fuente».

    Aquí el plugin hace su propio enganche contra sus propias capas, con
    geometría de Python puro. No sustituye al de QGIS —los dos se consultan, y
    manda el que encuentre algo más cerca—: lo respalda.
    """

    #: ¿Se engancha también al centro de cada segmento? Lo pone el panel.
    centros = True

    def __init__(self):
        self.puntos: List[Tuple[str, Tuple[float, float]]] = []
        self.lineas: List[Tuple[str, List[Tuple[float, float]]]] = []
        self.capas: List[str] = []

    #: Tope de elementos que se leen de una capa de referencia (un catastro
    #: entero no cabe en un enganche que se recorre a cada movimiento del ratón).
    MAX_REFERENCIA = 20000

    def refrescar(self, capas: Sequence[QgsVectorLayer], extras: Sequence = (),
                  extension=None, crs_destino=None) -> None:
        """Relee la geometría de las capas. Barato: son listas de coordenadas.

        `extras` son capas de referencia que no son del plugin (los linderos de
        las parcelas, los caminos): de ellas se lee solo lo que cae en
        `extension` y se pasa al SRC del mapa, `crs_destino`.
        """
        self.puntos = []
        self.lineas = []
        self.capas = []
        for capa in capas:
            if capa is None:
                continue
            self._leer(capa, capa.getFeatures)
        for capa in extras or ():
            if capa is None:
                continue
            self._leer_referencia(capa, extension, crs_destino)

    def _leer_referencia(self, capa, extension, crs_destino) -> None:
        try:
            from qgis.core import QgsCoordinateTransform, QgsFeatureRequest, QgsProject

            peticion = QgsFeatureRequest()
            transformar = None
            if crs_destino is not None and capa.crs() != crs_destino:
                transformar = QgsCoordinateTransform(capa.crs(), crs_destino,
                                                     QgsProject.instance())
            if extension is not None:
                caja = extension
                if transformar is not None:
                    caja = QgsCoordinateTransform(crs_destino, capa.crs(), QgsProject.instance()) \
                        .transformBoundingBox(extension)
                peticion.setFilterRect(caja)
            peticion.setLimit(self.MAX_REFERENCIA)
        except Exception:  # noqa: BLE001  una capa rara: sin filtro
            peticion, transformar = None, None

        def elementos():
            for f in (capa.getFeatures(peticion) if peticion is not None else capa.getFeatures()):
                if transformar is not None:
                    g = f.geometry()
                    try:
                        g.transform(transformar)
                        f.setGeometry(g)
                    except Exception:  # noqa: BLE001
                        silenciado()
                        continue
                yield f

        self._leer(capa, elementos)

    def _leer(self, capa, origen) -> None:
        nombre = capa.name()
        self.capas.append(nombre)
        try:
            for f in origen():
                g = f.geometry()
                if g is None or g.isEmpty():
                    continue
                for anillo in _coordenadas(g):
                    if len(anillo) == 1:
                        self.puntos.append((nombre, anillo[0]))
                    elif len(anillo) > 1:
                        self.lineas.append((nombre, anillo))
        except Exception:  # noqa: BLE001 - una capa ilegible no bloquea el dibujo
            silenciado()
            return

    @property
    def vacio(self) -> bool:
        return not self.puntos and not self.lineas

    def enganchar(self, x: float, y: float, tolerancia: float) -> Optional[Coincidencia]:
        """Mejor punto de enganche dentro de `tolerancia` (en unidades de mapa).

        Los vértices ganan a los segmentos aunque estén algo más lejos: en una
        red, engancharse al nodo es lo que crea la conexión; engancharse al
        segmento solo deja el punto encima de la línea.
        """
        if tolerancia <= 0 or self.vacio:
            return None
        p = (x, y)
        mejor: Optional[Tuple[int, float, Coincidencia]] = None

        def considerar(candidato: Coincidencia, prioridad: int, distancia: float):
            nonlocal mejor
            if distancia > tolerancia:
                return
            clave = (prioridad, distancia)
            if mejor is None or clave < (mejor[0], mejor[1]):
                mejor = (prioridad, distancia, candidato)

        for nombre, q in self.puntos:
            considerar(Coincidencia(q[0], q[1], nombre, True), 0, geo.distancia(p, q))
        cerca: List[Tuple[str, List[Tuple[float, float]]]] = []
        indices: List[int] = []
        for i, (nombre, linea) in enumerate(self.lineas):
            q, d = geo.vertice_mas_cercano(linea, p)
            considerar(Coincidencia(q[0], q[1], nombre, True, anillo=i), 0, d)
            q, d = geo.punto_mas_cercano_en(linea, p)
            considerar(Coincidencia(q[0], q[1], nombre, False, "segmento", anillo=i), 2, d)
            if d <= tolerancia:
                cerca.append((nombre, linea))
                indices.append(i)
        if self.centros:
            # el centro de cada segmento, solo de las líneas que pasan cerca: un
            # centro dentro de la tolerancia está en un segmento que también lo está.
            # Va detrás del cruce: donde coinciden, el cruce es el que pide un nodo
            for (nombre, linea), indice in zip(cerca, indices):
                for a, b in zip(linea, linea[1:]):
                    q = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
                    considerar(Coincidencia(q[0], q[1], nombre, False, "centro", anillo=indice),
                               1.5, geo.distancia(p, q))
        for nombre, q, d in self._cruces(cerca, p, tolerancia):
            considerar(Coincidencia(q[0], q[1], nombre, False, "cruce"), 1, d)
        if mejor is None:
            return None
        c = mejor[2]
        if c.anillo >= 0:
            c.s = geo.abscisa_en(self.lineas[c.anillo][1], (c.x, c.y))
        return c

    def camino(self, desde: "Coincidencia", hasta: "Coincidencia") -> List[Tuple[float, float]]:
        """Vértices del borde entre dos enganches al mismo anillo; [] si no lo son."""
        if desde is None or hasta is None or desde.anillo < 0 or desde.anillo != hasta.anillo:
            return []
        if desde.anillo >= len(self.lineas):
            return []
        return geo.camino_por_anillo(self.lineas[desde.anillo][1], desde.s, hasta.s)

    @staticmethod
    def _cruces(cerca, p, tolerancia):
        """Cruces entre las líneas próximas al cursor.

        Cruzar todas las líneas con todas sería cuadrático, y en una red con
        dos mil emisores el mapa se volvería inservible. No hace falta: si el
        cruce ha de caer dentro de la tolerancia, las dos líneas pasan por él,
        así que las dos están dentro de la tolerancia. Filtrando primero por
        eso quedan dos o tres, y cruzarlas entre sí es inmediato.
        """
        fuera = []
        for i in range(len(cerca)):
            nombre_a, a = cerca[i]
            for j in range(i + 1, len(cerca)):
                nombre_b, b = cerca[j]
                for q in geo.intersecciones(a, b):
                    d = geo.distancia(p, q)
                    if d <= tolerancia:
                        etiqueta = (
                            nombre_a if nombre_a == nombre_b else f"{nombre_a} × {nombre_b}"
                        )
                        fuera.append((etiqueta, q, d))
        return fuera


def _coordenadas(geometria) -> List[List[Tuple[float, float]]]:
    """Anillos de coordenadas de una geometría, sea punto, línea o polígono."""
    try:
        if geometria.isMultipart():
            for lector in ("asMultiPolyline", "asMultiPolygon", "asMultiPoint"):
                metodo = getattr(geometria, lector, None)
                if metodo is None:
                    continue
                partes = metodo()
                if not partes:
                    continue
                if lector == "asMultiPolygon":
                    return [[(p.x(), p.y()) for p in a] for parte in partes for a in parte]
                if lector == "asMultiPoint":
                    return [[(p.x(), p.y())] for p in partes]
                return [[(p.x(), p.y()) for p in parte] for parte in partes]
            return []
        for lector in ("asPolygon", "asPolyline", "asPoint"):
            metodo = getattr(geometria, lector, None)
            if metodo is None:
                continue
            try:
                valor = metodo()
            except Exception:  # noqa: BLE001
                silenciado()
                continue
            if not valor:
                continue
            if lector == "asPolygon":
                return [[(p.x(), p.y()) for p in anillo] for anillo in valor]
            if lector == "asPoint":
                return [[(valor.x(), valor.y())]]
            return [[(p.x(), p.y()) for p in valor]]
    except Exception:  # noqa: BLE001
        silenciado()
        return []
    return []


#: (lector, escritor) de lo general del autoensamblado; los que una versión de
#: QGIS no tenga se saltan
_GENERALES = (
    ("enabled", "setEnabled"), ("mode", "setMode"), ("tolerance", "setTolerance"),
    ("units", "setUnits"), ("typeFlag", "setTypeFlag"),
    ("intersectionSnapping", "setIntersectionSnapping"),
    ("selfSnapping", "setSelfSnapping"),
    ("scaleDependencyMode", "setScaleDependencyMode"),
    ("minimumScale", "setMinimumScale"), ("maximumScale", "setMaximumScale"),
)


class _Instantanea:
    """La configuración de autoensamblado de antes, guardada sin punteros a capas.

    Guardar la `QgsSnappingConfig` misma no sirve: es una copia por valor, y
    QGIS solo limpia la del proyecto cuando se quita una capa. Si mientras se
    dibuja se cierran capas (las de resultados, por ejemplo), la copia guardada
    se queda con punteros a capas borradas, y con solo pedirle
    `individualLayerSettings()` Python toca memoria liberada y QGIS se cierra.
    Por eso se guarda lo general en valores y cada capa por su id.
    """

    def __init__(self, generales: Dict[str, object], por_capa: Dict[str, object]):
        self.generales = generales
        self.por_capa = por_capa

    @classmethod
    def de(cls, config) -> "_Instantanea":
        generales: Dict[str, object] = {}
        for lector, escritor in _GENERALES:
            if hasattr(config, lector) and hasattr(config, escritor):
                try:
                    generales[escritor] = getattr(config, lector)()
                except Exception:  # noqa: BLE001
                    silenciado()
                    pass
        por_capa: Dict[str, object] = {}
        try:
            for capa, ajuste in config.individualLayerSettings().items():
                try:
                    por_capa[capa.id()] = ajuste
                except (AttributeError, RuntimeError):
                    continue
        except (AttributeError, RuntimeError, TypeError):
            pass
        return cls(generales, por_capa)

    def aplicar(self, proyecto, config):
        """Pone sobre `config` (la vigente del proyecto, ya limpia) lo guardado."""
        for escritor, valor in self.generales.items():
            try:
                getattr(config, escritor)(valor)
            except Exception:  # noqa: BLE001
                silenciado()
                pass
        for cid, ajuste in self.por_capa.items():
            capa = proyecto.mapLayer(cid)
            if utilizable(capa):
                try:
                    config.setIndividualLayerSettings(capa, ajuste)
                except (AttributeError, RuntimeError, TypeError):
                    pass
        # las capas que no estaban antes (las que encendió el plugin, o nuevas)
        # vuelven apagadas, como quedaban al devolver la configuración entera
        try:
            actuales = list(config.individualLayerSettings().items())
        except (AttributeError, RuntimeError, TypeError):
            actuales = []
        for capa, ajuste in actuales:
            try:
                if capa.id() in self.por_capa or not utilizable(capa):
                    continue
                ajuste.setEnabled(False)
                config.setIndividualLayerSettings(capa, ajuste)
            except (AttributeError, RuntimeError, TypeError):
                continue
        return config


class Enganche:
    """Activa el autoensamblado al dibujar y lo deja como estaba al terminar."""

    def __init__(self):
        #: Lo que había antes de activar, en datos propios (ver `_Instantanea`).
        self._previo: Optional["_Instantanea"] = None
        self.ultimo_modo: str = ""

    @property
    def activo(self) -> bool:
        return self._previo is not None

    # ------------------------------------------------------------------

    def activar(
        self,
        capas: Sequence[QgsVectorLayer],
        tolerancia: float = TOLERANCIA_PX,
        todas_las_capas: bool = False,
        centros: bool = False,
    ) -> List[str]:
        """Enciende el enganche sobre `capas`. Devuelve los avisos que haya."""
        descartadas = [c for c in (capas or []) if c is not None and not utilizable(c)]
        capas = capas_utilizables(capas)
        if not capas:
            if descartadas:
                return [
                    "Ninguna de las capas de la red está en condiciones de "
                    "engancharse (falta en el proyecto, no es válida o no tiene "
                    "CRS). El plugin usa su propio enganche."
                ]
            return []
        proyecto = QgsProject.instance()

        tipos = _tipos(centros)
        unidades = _unidades_pixeles()
        if tipos is None or unidades is None:
            return [
                "No reconocí los enumerados de autoensamblado de esta versión de "
                "QGIS: actívelo a mano en Proyecto → Opciones de autoensamblado."
            ]

        try:
            # snappingConfig() devuelve por valor: dos llamadas, dos copias
            if self._previo is None:
                self._previo = _Instantanea.de(proyecto.snappingConfig())
            config = proyecto.snappingConfig()
        except Exception as exc:  # noqa: BLE001
            return [
                "No se pudo leer la configuración de autoensamblado "
                f"({type(exc).__name__}: {exc}). Actívelo a mano en "
                "Proyecto → Opciones de autoensamblado."
            ]

        problema = self._por_capa(
            proyecto, config, capas, tipos, tolerancia, unidades, todas_las_capas
        )
        if problema is None:
            self.ultimo_modo = "AdvancedConfiguration"
            return []

        # Plan B: el modo por capa es el más fino, pero también el que más ha
        # cambiado entre versiones. Enganchar a todas las capas siempre funciona.
        respaldo = self._todas(proyecto, tipos, tolerancia, unidades)
        if respaldo is None:
            self.ultimo_modo = "AllLayers"
            return [
                "El autoensamblado por capa no surtió efecto en esta versión de "
                f"QGIS ({problema}); se activó sobre todas las capas del proyecto."
            ]
        self.ultimo_modo = ""
        return [
            f"No se pudo activar el autoensamblado ({problema}; {respaldo}). "
            "Actívelo a mano en Proyecto → Opciones de autoensamblado.\n"
            + self.estado()
        ]

    # ------------------------------------------------------------------

    def _por_capa(
        self, proyecto, config, capas, tipos, tolerancia, unidades, todas_las_capas
    ) -> Optional[str]:
        modo = _modo("AdvancedConfiguration")
        if modo is None:
            return "no existe el modo por capa"
        habilitado = _nuevo_ajuste(True, tipos, tolerancia, unidades)
        if habilitado is None:
            return "no se pudo construir la configuración de capa"
        apagado = _nuevo_ajuste(False, tipos, tolerancia, unidades)

        config.setEnabled(True)
        config.setMode(modo)
        config.setTolerance(tolerancia)
        config.setUnits(unidades)
        _poner_tipos(config, tipos)

        propias = {c.id() for c in capas}
        for capa in capas:
            config.setIndividualLayerSettings(capa, habilitado)
        for capa in list(proyecto.mapLayers().values()):
            # `utilizable` filtra las que no son vectoriales, las inválidas y
            # las que no tienen CRS: registrar cualquiera de esas es lo que
            # deja al proyecto con un puntero suelto y a QGIS cerrándose al
            # construir el índice
            if capa.id() in propias or not utilizable(capa):
                continue
            # en modo por capa el resto del proyecto podría venir habilitado, y
            # el usuario acabaría enganchando a curvas de nivel o a catastro
            ajuste = habilitado if todas_las_capas else apagado
            if ajuste is not None:
                config.setIndividualLayerSettings(capa, ajuste)

        proyecto.setSnappingConfig(config)
        return self._verificar(proyecto, capas, modo)

    def _todas(self, proyecto, tipos, tolerancia, unidades) -> Optional[str]:
        modo = _modo("AllLayers")
        if modo is None:
            return "no existe el modo «todas las capas»"
        try:
            config = proyecto.snappingConfig()
        except Exception as exc:  # noqa: BLE001
            return f"{type(exc).__name__}: {exc}"
        config.setEnabled(True)
        config.setMode(modo)
        config.setTolerance(tolerancia)
        config.setUnits(unidades)
        _poner_tipos(config, tipos)
        proyecto.setSnappingConfig(config)
        return self._verificar(proyecto, [], modo)

    def _verificar(self, proyecto, capas, modo) -> Optional[str]:
        """Relee lo que quedó en el proyecto. None si de verdad está activo."""
        try:
            config = proyecto.snappingConfig()
        except Exception as exc:  # noqa: BLE001
            return f"no se pudo releer la configuración ({type(exc).__name__})"
        if not config.enabled():
            return "el proyecto siguió con el autoensamblado apagado"
        if config.mode() != modo:
            return f"el modo quedó en {_nombre_modo(config.mode())}"
        for capa in capas:
            ajuste = _ajuste_actual(config, capa)
            if ajuste is None or not ajuste.enabled():
                return f"la capa «{capa.name()}» no quedó habilitada"
        return None

    # ------------------------------------------------------------------

    def restaurar(self) -> None:
        """Devuelve al proyecto su configuración de autoensamblado.

        Se limpia antes de devolverla: entre que se guardó y ahora, alguna de
        las capas que llevaba dentro puede haber desaparecido del proyecto, y
        devolver esa configuración tal cual volvería a dejar el puntero suelto
        que cierra QGIS.
        """
        if self._previo is None:
            return
        anterior, self._previo = self._previo, None
        try:
            proyecto = QgsProject.instance()
            config = anterior.aplicar(proyecto, proyecto.snappingConfig())
            _purgar(config)
            proyecto.setSnappingConfig(config)
        except Exception:  # noqa: BLE001 - nunca debe impedir cerrar el plugin
            silenciado()
            pass

    def descripcion(self, capas: Sequence[QgsVectorLayer], tolerancia: float) -> str:
        nombres = ", ".join(c.name() for c in capas if c is not None)
        if self.ultimo_modo == "AllLayers":
            nombres = "todas las capas del proyecto"
        return (
            f"Autoensamblado activado sobre {nombres} ({tolerancia:.0f} px). "
            "Su configuración vuelve a la de antes al cambiar de herramienta."
        )

    def estado(self) -> str:
        """Cómo está ahora mismo el autoensamblado del proyecto."""
        try:
            config = QgsProject.instance().snappingConfig()
        except Exception as exc:  # noqa: BLE001
            return f"No se pudo leer el autoensamblado: {type(exc).__name__}: {exc}"
        lineas = [
            f"Autoensamblado: {'activado' if config.enabled() else 'apagado'}, "
            f"modo {_nombre_modo(config.mode())}, "
            f"tolerancia {config.tolerance():g}"
        ]
        for capa in QgsProject.instance().mapLayers().values():
            if not isinstance(capa, QgsVectorLayer):
                continue
            ajuste = _ajuste_actual(config, capa)
            if ajuste is None:
                continue
            marca = "sí" if ajuste.enabled() else "no"
            lineas.append(f"   · {capa.name()}: {marca}")
        return "\n".join(lineas)
