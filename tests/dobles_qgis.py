"""Dobles mínimos de `qgis.core` para probar el puente con las capas.

No imitan a QGIS entero: solo la parte que el plugin usa —punto, geometría,
campos, registro, proveedor, capa e índice espacial— y con el mismo
comportamiento en lo que importa. Así se puede comprobar sobre la geometría y
los atributos que de verdad se escriben qué hace cada operación, sin arrancar
QGIS.

Fidelidad: el proveedor aplica de verdad los cambios de atributos y de
geometría, y borra. Un doble complaciente esconde justo los fallos que se
quieren cazar.
"""

from __future__ import annotations

import sys
import types
from typing import List

RAIZ_TESTS = None


class PuntoXY:
    def __init__(self, x, y=None):
        if y is None:                     # constructor de copia
            x, y = x.x(), x.y()
        self._x, self._y = float(x), float(y)

    def x(self):
        return self._x

    def y(self):
        return self._y

    def __repr__(self):
        return f"PuntoXY({self._x:.3f}, {self._y:.3f})"


class Caja:
    """Doble de `QgsRectangle`. Se normaliza como el original."""

    def __init__(self, x0=0.0, y0=0.0, x1=0.0, y1=0.0):
        self.x0, self.x1 = min(x0, x1), max(x0, x1)
        self.y0, self.y1 = min(y0, y1), max(y0, y1)

    def contiene(self, x, y):
        return self.x0 - 1e-9 <= x <= self.x1 + 1e-9 and self.y0 - 1e-9 <= y <= self.y1 + 1e-9

    def xMinimum(self):
        return self.x0

    def xMaximum(self):
        return self.x1

    def yMinimum(self):
        return self.y0

    def yMaximum(self):
        return self.y1

    def contains(self, punto):
        return self.contiene(punto.x(), punto.y())

    def intersects(self, otra):
        return not (
            otra.x1 < self.x0 - 1e-9
            or otra.x0 > self.x1 + 1e-9
            or otra.y1 < self.y0 - 1e-9
            or otra.y0 > self.y1 + 1e-9
        )


class ValorPorOmision:
    """Doble de `QgsDefaultValue`.

    Guarda la expresión y si se reevalúa al editar, que es justo lo que hay que
    poder comprobar: un valor por omisión que solo se aplique al crear no
    serviría para que el diámetro interior siga a material, clase y nominal.
    """

    def __init__(self, expresion="", aplicar_al_editar=False):
        self._expresion = expresion
        self._aplicar = bool(aplicar_al_editar)

    def expression(self):
        return self._expresion

    def applyOnUpdate(self):
        return self._aplicar


class PeticionFeatures:
    """Doble de `QgsFeatureRequest`, con lo único que usa el plugin."""

    def __init__(self):
        self.fids = None

    def setFilterFids(self, fids):
        self.fids = list(fids)
        return self


class Geometria:
    def __init__(self, puntos, tipo, anillos=None):
        self.puntos = puntos
        self.tipo = tipo
        self.anillos = anillos or []

    # --- construcción
    @staticmethod
    def fromPointXY(p):
        return Geometria([p], "punto")

    @staticmethod
    def fromPolylineXY(pts):
        return Geometria(list(pts), "linea")

    @staticmethod
    def fromPolygonXY(anillos):
        return Geometria(list(anillos[0]), "poligono", [list(a) for a in anillos])

    # --- lectura
    #
    # Los tres lectores exigen el tipo que les toca, como PyQGIS. Antes
    # devolvían la lista de puntos fuese cual fuese la geometría, y con eso un
    # lector de polilíneas aplicado a un nodo pasaba sin ruido en las pruebas
    # mientras en QGIS reventaba con «Point geometry cannot be converted to a
    # polyline». Un doble que no falla donde falla el original no prueba nada.
    _NOMBRE = {"punto": "Point", "linea": "LineString", "poligono": "Polygon"}

    def _exigir(self, esperado, destino):
        if self.tipo != esperado:
            raise TypeError(
                f"{self._NOMBRE.get(self.tipo, self.tipo)} geometry cannot be "
                f"converted to a {destino}."
            )

    def asPoint(self):
        self._exigir("punto", "point")
        return self.puntos[0]

    def asPolyline(self):
        self._exigir("linea", "polyline")
        return self.puntos

    def asPolygon(self):
        self._exigir("poligono", "polygon")
        return self.anillos

    def isMultipart(self):
        return False

    def isEmpty(self):
        return not self.puntos

    def boundingBox(self):
        xs = [p.x() for p in self.puntos]
        ys = [p.y() for p in self.puntos]
        return Caja(min(xs), min(ys), max(xs), max(ys))

    def contains(self, otra):
        """Solo lo que hace falta: ¿este polígono contiene ese punto?"""
        from agroft_hidraulica.core import geometria as geo

        if self.tipo != "poligono" or otra.tipo != "punto":
            return False
        p = otra.asPoint()
        exterior = [(q.x(), q.y()) for q in self.anillos[0]]
        if not geo.punto_en_anillo((p.x(), p.y()), exterior):
            return False
        for hueco in self.anillos[1:]:
            if geo.punto_en_anillo((p.x(), p.y()), [(q.x(), q.y()) for q in hueco]):
                return False
        return True

    def length(self):
        from agroft_hidraulica.core import geometria as geo

        return geo.longitud([(p.x(), p.y()) for p in self.puntos])

    def area(self):
        from agroft_hidraulica.core import geometria as geo

        if self.tipo != "poligono":
            return 0.0
        return geo.area_poligono([(p.x(), p.y()) for p in self.anillos[0]])

    def isGeosValid(self):
        return True

    def distance(self, otra):
        from agroft_hidraulica.core import geometria as geo

        a = (self.puntos[0].x(), self.puntos[0].y())
        b = (otra.puntos[0].x(), otra.puntos[0].y())
        return geo.distancia(a, b)


class Campos:
    def __init__(self, nombres=()):
        self._nombres = list(nombres)
        self.alias = {}

    def append(self, campo):
        """`QgsFields.append`, para poder construir un esquema campo a campo."""
        self._nombres.append(campo.name())
        return True

    def indexOf(self, nombre):
        return self._nombres.index(nombre) if nombre in self._nombres else -1

    def __iter__(self):
        return iter(_Campo(n) for n in self._nombres)

    def __len__(self):
        return len(self._nombres)

    # QgsFields expone count()/at(i) además de ser iterable; el doble los tiene
    # porque el código del plugin usa las dos formas
    def count(self):
        return len(self._nombres)

    def at(self, i):
        return _Campo(self._nombres[i])

    def field(self, i):
        return self.at(i)

    def names(self):
        return list(self._nombres)


class _Campo:
    def __init__(self, nombre):
        self._nombre = nombre

    def name(self):
        return self._nombre


class CampoSimple:
    """Doble de `QgsField`: solo el nombre, que es lo único que se le pide."""

    def __init__(self, nombre="", tipo=None, *_a, **_k):
        self._nombre = nombre
        self._tipo = tipo

    def name(self):
        return self._nombre


class _ErrorEscritura:
    def __init__(self, mensaje=""):
        self._mensaje = mensaje

    def hasError(self):
        return bool(self._mensaje)

    def errorMessage(self):
        return self._mensaje


#: GeoPackage de mentira: (ruta, nombre de tabla) -> {campos, features}.
#:
#: Con esto, escribir una tabla y volver a abrirla como capa funciona igual que
#: en QGIS, que es lo que hace falta para comprobar que el catálogo de tuberías
#: acaba de verdad dentro del fichero y no solo que se llamó al escritor.
TABLAS_GPKG: dict = {}


class EscritorVectorial:
    """Doble de `QgsVectorFileWriter`, con lo que usa el plugin."""

    class SaveVectorOptions:
        def __init__(self):
            self.driverName = ""
            self.layerName = ""
            self.fileEncoding = ""
            self.actionOnExistingFile = None

    CreateOrOverwriteFile = "fichero"
    CreateOrOverwriteLayer = "capa"
    AppendToLayerNoNewFields = "anadir"

    @staticmethod
    def create(ruta, campos, _wkb, _crs, _ctx, opciones):
        """Escribe respetando `actionOnExistingFile`, como el original.

        Que la acción importe no es un detalle: `CreateOrOverwriteLayer` rehace
        la tabla y cualquier otra cosa **añade** a lo que ya hubiera. Un doble
        que reemplazase siempre dejaría pasar la escritura que duplica el
        catálogo entero cada vez que se abre el formulario.
        """
        accion = opciones.actionOnExistingFile
        clave = (ruta, opciones.layerName)
        if accion == EscritorVectorial.CreateOrOverwriteFile:
            for k in [k for k in TABLAS_GPKG if k[0] == ruta]:
                del TABLAS_GPKG[k]
        elif accion != EscritorVectorial.CreateOrOverwriteLayer and clave in TABLAS_GPKG:
            return _ErrorEscritura()          # se conserva lo que hubiera
        TABLAS_GPKG[clave] = {"campos": list(campos.names()), "features": []}
        return _ErrorEscritura()


class Feature:
    _siguiente = 1

    def __init__(self, campos=None):
        self.campos = campos if campos is not None else Campos([])
        self.attrs = {}
        self.geom = None
        self._fid = Feature._siguiente
        Feature._siguiente += 1

    def id(self):
        return self._fid

    def setId(self, fid):
        """`QgsFeature.setId`. Se usa al armar un índice espacial a mano.

        El índice devuelve los fid de lo que se le metió, así que quien lo
        construye necesita poner el suyo para poder recuperar el objeto.
        """
        self._fid = fid

    def isValid(self):
        return True

    def fields(self):
        return self.campos

    def setGeometry(self, g):
        self.geom = g

    def geometry(self):
        return self.geom

    def _clave(self, k):
        """`QgsFeature` indexa por nombre **y por índice**: f["carga"] y f[17].

        El doble solo aceptaba el nombre y devolvía None para el índice, así que
        el código que lee por índice —el camino natural cuando ya se ha pedido
        `fields().indexOf(...)` una sola vez— parecía leer campos vacíos y las
        pruebas lo daban por bueno. Es la misma trampa de siempre: un doble que
        no falla como falla el original no prueba nada.
        """
        if isinstance(k, int):
            nombres = self.campos.names()
            if not 0 <= k < len(nombres):
                raise IndexError(k)
            return nombres[k]
        return k

    def __setitem__(self, k, v):
        self.attrs[self._clave(k)] = v

    def __getitem__(self, k):
        return self.attrs.get(self._clave(k))

    # QgsFeature acepta también el índice del campo, no solo su nombre
    def setAttribute(self, clave, valor):
        if isinstance(clave, int):
            nombres = self.campos.names()
            if not 0 <= clave < len(nombres):
                return False
            clave = nombres[clave]
        self.attrs[clave] = valor
        return True

    def setAttributes(self, valores):
        """`QgsFeature.setAttributes`: en el orden de los campos."""
        nombres = self.campos.names()
        for nombre, valor in zip(nombres, valores):
            self.attrs[nombre] = valor
        return True

    def attributes(self):
        return [self.attrs.get(n) for n in self.campos.names()]

    def attribute(self, clave):
        if isinstance(clave, int):
            nombres = self.campos.names()
            clave = nombres[clave] if 0 <= clave < len(nombres) else None
        return self.attrs.get(clave)


class Proveedor:
    def __init__(self, capa):
        self.capa = capa

    def addFeatures(self, fs):
        """Como el proveedor de un GeoPackage: el `fid` es único.

        Un GeoPackage lleva siempre una columna `fid` que es su clave primaria,
        y QGIS la expone como un campo más de la capa. Copiar un elemento sin
        vaciar ese campo hace que el proveedor intente insertar dos veces la
        misma clave, y el error que sale —«UNIQUE constraint failed»— no dice
        de dónde viene. El doble tiene que fallar igual o no sirve de nada.
        """
        if "fid" in self.capa.campos.names():
            usados = {
                f["fid"] for f in self.capa.features if f["fid"] not in (None, "")
            }
            for nuevo in fs:
                clave = nuevo["fid"]
                if clave in (None, ""):
                    continue
                if clave in usados:
                    raise RuntimeError(
                        f"UNIQUE constraint failed: {self.capa.nombre}.fid "
                        f"(se intentó insertar dos veces el fid {clave})"
                    )
                usados.add(clave)
        for nuevo in fs:
            if "fid" in self.capa.campos.names() and nuevo["fid"] in (None, ""):
                nuevo["fid"] = self.capa.siguiente_fid()
        self.capa.features.extend(fs)
        return True, fs

    def addAttributes(self, campos):
        """Añade de verdad los campos, como el proveedor de memoria.

        Devolver True sin hacer nada dejaba la capa en memoria sin columnas, y
        entonces cualquier copia de elementos salía vacía sin dar error.
        """
        for campo in campos:
            nombre = campo.name() if hasattr(campo, "name") else str(campo)
            if nombre not in self.capa.campos.names():
                self.capa.campos.append(CampoSimple(nombre))
        return True

    def name(self):
        return self.capa.proveedor

    def changeAttributeValues(self, cambios):
        """{fid: {indice: valor}}, como el proveedor real."""
        nombres = self.capa.campos.names()
        por_fid = {f.id(): f for f in self.capa.features}
        for fid, valores in cambios.items():
            f = por_fid.get(fid)
            if f is None:
                continue
            for indice, valor in valores.items():
                if 0 <= indice < len(nombres):
                    f[nombres[indice]] = valor
        return True

    def changeGeometryValues(self, cambios):
        por_fid = {f.id(): f for f in self.capa.features}
        for fid, g in cambios.items():
            f = por_fid.get(fid)
            if f is not None:
                f.setGeometry(g)
        return True

    def deleteFeatures(self, fids):
        objetivo = set(fids)
        self.capa.features = [f for f in self.capa.features if f.id() not in objetivo]
        return True


def _tabla_de_uri(algo):
    """Si el primer argumento es un URI de GeoPackage, la tabla que nombra."""
    if not isinstance(algo, str) or "|layername=" not in algo:
        return None, None
    ruta, _, resto = algo.partition("|layername=")
    return (ruta, resto.split("|", 1)[0]), TABLAS_GPKG.get(
        (ruta, resto.split("|", 1)[0])
    )


class SistemaReferencia:
    """`QgsCoordinateReferenceSystem` de mentira: solo se compara.

    Con dos CRS iguales el plugin no transforma nada, que es el caso de casi
    todas las pruebas. Para probar el caso contrario basta con dar a la capa
    un `crs_valor` distinto.
    """

    def __init__(self, codigo="EPSG:32718"):
        self.codigo = codigo

    def __eq__(self, otro):
        return isinstance(otro, SistemaReferencia) and otro.codigo == self.codigo

    def __hash__(self):
        return hash(self.codigo)

    def authid(self):
        return self.codigo

    def isGeographic(self):
        return self.codigo.startswith("EPSG:4")


#: CRS de mentira: cada uno se define como escala y desplazamiento sobre un
#: sistema común. La ESCALA importa tanto como el desplazamiento: un doble que
#: solo trasladara dejaría sin probar todo lo que convierte DISTANCIAS —la
#: tolerancia del clic, sin ir más lejos—, porque trasladar no las cambia.
CRS_FALSOS = {
    "EPSG:32718": (1.0, 0.0, 0.0),
    "EPSG:3857": (2.0, 1_000_000.0, 2_000_000.0),
    "EPSG:4326": (0.5, -500.0, 700.0),
}


class Transformacion:
    """Doble de `QgsCoordinateTransform`: escala y traslada según el CRS.

    Sin él, cualquier prueba con el proyecto y las capas en distinto CRS se
    quedaba sin transformación —la clase automática no acepta tres argumentos y
    el plugin lo interpreta como «no hace falta»—, de modo que el caso que se
    quería probar no llegaba a ocurrir.
    """

    def __init__(self, origen, destino, _proyecto=None):
        self.o = CRS_FALSOS.get(getattr(origen, "codigo", ""), (1.0, 0.0, 0.0))
        self.d = CRS_FALSOS.get(getattr(destino, "codigo", ""), (1.0, 0.0, 0.0))

    def transform(self, punto, *_a):
        eo, ox, oy = self.o
        ed, dx, dy = self.d
        mx = (punto.x() - ox) / eo
        my = (punto.y() - oy) / eo
        return PuntoXY(mx * ed + dx, my * ed + dy)


class SenalSimple:
    """Una señal de Qt de mentira: connect, disconnect y emit."""

    def __init__(self):
        self._receptores = []

    def connect(self, funcion):
        self._receptores.append(funcion)

    def disconnect(self, funcion=None):
        if funcion is None:
            self._receptores.clear()
            return
        if funcion not in self._receptores:
            raise TypeError("no estaba conectada")
        self._receptores.remove(funcion)

    def emit(self, *args):
        for f in list(self._receptores):
            f(*args)


class ComandoEdicion:
    """Un paso de la pila: lo hecho, en orden, con su forma de deshacerlo."""

    def __init__(self, texto):
        self.texto = texto
        self.pasos = []            # [(hacer, deshacer)]

    def deshacer(self):
        for _hacer, deshacer in reversed(self.pasos):
            deshacer()

    def rehacer(self):
        for hacer, _deshacer in self.pasos:
            hacer()


class PilaDeshacer:
    """`QUndoStack` de mentira, con la misma aritmética de índices."""

    def __init__(self):
        self.comandos = []
        self._indice = 0
        self.indexChanged = SenalSimple()

    def index(self):
        return self._indice

    def count(self):
        return len(self.comandos)

    def canUndo(self):
        return self._indice > 0

    def canRedo(self):
        return self._indice < len(self.comandos)

    def text(self, i):
        return self.comandos[i].texto

    def command(self, i):
        return self.comandos[i] if 0 <= i < len(self.comandos) else None

    def push(self, comando):
        del self.comandos[self._indice:]
        self.comandos.append(comando)
        self._indice = len(self.comandos)
        self.indexChanged.emit(self._indice)

    def undo(self):
        if not self.canUndo():
            return
        self._indice -= 1
        self.comandos[self._indice].deshacer()
        self.indexChanged.emit(self._indice)

    def redo(self):
        if not self.canRedo():
            return
        self.comandos[self._indice].rehacer()
        self._indice += 1
        self.indexChanged.emit(self._indice)

    def clear(self):
        self.comandos = []
        self._indice = 0
        self.indexChanged.emit(0)


class Capa:
    _contador_id = 0

    #: Nombre del tipo geométrico en un URI de capa en memoria -> código de QGIS.
    GEOMETRIAS = {"point": 0, "linestring": 1, "line": 1, "polygon": 2}

    def __init__(self, nombres_campos, nombre="capa", *_a, tipo_geom=None, **_k):
        # QgsVectorLayer se construye con una lista de campos (en las pruebas)
        # o con un URI (como lo hace el plugin al reabrir lo que acaba de
        # escribir). Las dos formas tienen que funcionar, y sobre todo la
        # segunda tiene que ver lo escrito: dos capas sobre la misma tabla
        # comparten los datos, igual que en QGIS.
        clave, tabla = _tabla_de_uri(nombres_campos)
        self._valida_uri = True
        if clave is not None:
            if tabla is None:
                self._valida_uri = False
                nombres_campos = []
            else:
                nombres_campos = tabla["campos"]
        elif isinstance(nombres_campos, str):
            # URI de capa en memoria («Point?crs=EPSG:32718»). En QGIS nace sin
            # campos y el proveedor se los añade después; el doble hacía
            # `list(uri)` y se quedaba con una columna por letra, de modo que
            # copiar elementos a una capa en memoria «funcionaba» sin copiar
            # nada.
            nombres_campos = []
        self.campos = Campos(nombres_campos)
        self.features: List[Feature] = tabla["features"] if tabla else []
        self.seleccion: List[int] = []
        self._prov = Proveedor(self)
        self._nombre = nombre
        self.alias = {}
        self.widgets = {}
        self.valores_por_omision = {}
        self.expresion_visualizacion = ""
        self._form = ConfigFormulario()
        self._contador_fid = 0
        self.proveedor = "ogr"
        # `QgsVectorLayer.geometryType()` distingue punto, línea y polígono, y
        # el plugin se apoya en eso para saber cuál es la capa de nodos y cuál
        # la de tramos. El doble contestaba 0 —punto— a todo, así que cualquier
        # búsqueda que filtrara por geometría no encontraba nunca los tramos y
        # la prueba no podía verlo.
        self.tipo_geometria = tipo_geom if tipo_geom is not None else 0
        if tipo_geom is None and isinstance(nombres_campos, str):
            # URI de capa en memoria: «LineString?crs=EPSG:32718» dice el tipo
            cabeza = nombres_campos.split("?", 1)[0].strip().lower()
            self.tipo_geometria = self.GEOMETRIAS.get(cabeza, 0)
        # Toda QgsVectorLayer tiene CRS. Sin él, el código que transforma
        # coordenadas entre la capa de sectores y la de la red se salta las
        # pruebas por AttributeError en vez de ejercitarse.
        self.crs_valor = SistemaReferencia()
        Capa._contador_id += 1
        self._id = f"{nombre}_{Capa._contador_id:06d}"
        self.uri = (
            nombres_campos
            if isinstance(nombres_campos, str)
            else f"/tmp/red.gpkg|layername={nombre}"
        )
        self.filtro = ""
        self.resumen = ""
        self.renderer = None
        self.valida = True
        # etiquetado: en QGIS son dos cosas distintas —la configuración y el
        # interruptor— y el plugin tiene que poner las dos. Con una sola, una
        # capa con expresión puesta y etiquetas apagadas pasaría por buena
        self.etiquetado = None
        self.etiquetas_activas = False
        # búfer de edición: los cambios se aplican al momento (el doble no
        # distingue proveedor y búfer) pero quedan en una pila que se deshace
        self.editable = False
        self.solo_lectura = False
        self.pila = PilaDeshacer()
        self.beforeRollBack = SenalSimple()
        self.afterRollBack = SenalSimple()
        self._comando = None
        self.comandos_anidados = 0     # beginEditCommand sin cerrar el anterior

    @property
    def nombre(self):
        return self._nombre

    def siguiente_fid(self) -> int:
        """Clave primaria que asigna el proveedor, como hace el GeoPackage."""
        usados = {f["fid"] for f in self.features if isinstance(f["fid"], int)}
        while True:
            self._contador_fid += 1
            if self._contador_fid not in usados:
                return self._contador_fid

    # --- lo que una capa de verdad expone al duplicarla en otro grupo
    def source(self):
        return self.uri

    def providerType(self):
        """«memory» para las capas en memoria («Polygon?crs=…»), «ogr» para archivos."""
        fuente = str(self.uri or "")
        return "memory" if "?" in fuente and "|" not in fuente and "." not in fuente.split("?")[0] \
            else "ogr"

    def isValid(self):
        return self.valida and self._valida_uri

    def geometryType(self):
        """Como `QgsVectorLayer`: las tablas sin geometría también contestan."""
        return self.tipo_geometria

    def id(self):
        """Identificador único de la capa dentro del proyecto, como en QGIS."""
        return self._id

    def featureCount(self):
        return len(self.features)

    def setName(self, texto):
        self._nombre = texto

    def setSubsetString(self, texto):
        self.filtro = texto
        return True

    def subsetString(self):
        return self.filtro

    def setAbstract(self, texto):
        self.resumen = texto

    def abstract(self):
        return self.resumen

    def setRenderer(self, renderer):
        self.renderer = renderer

    def setLabeling(self, etiquetado):
        self.etiquetado = etiquetado

    def labeling(self):
        return self.etiquetado

    def setLabelsEnabled(self, valor):
        self.etiquetas_activas = bool(valor)

    def labelsEnabled(self):
        return self.etiquetas_activas

    def clone(self):
        copia = Capa(self.campos.names(), self._nombre, tipo_geom=self.tipo_geometria)
        copia.uri, copia.proveedor = self.uri, self.proveedor
        copia.features = list(self.features)
        copia.filtro = self.filtro
        return copia

    # --- formulario de atributos
    def setFieldAlias(self, indice, texto):
        self.alias[self.campos.names()[indice]] = texto

    def setEditorWidgetSetup(self, indice, setup):
        self.widgets[self.campos.names()[indice]] = setup

    def editorWidgetSetup(self, indice):
        return self.widgets.get(self.campos.names()[indice])

    def editFormConfig(self):
        return self._form

    def setEditFormConfig(self, config):
        self._form = config

    def setDisplayExpression(self, e):
        self.expresion_visualizacion = e

    def crs(self):
        return self.crs_valor

    def sourceCrs(self):
        return self.crs_valor

    def wkbType(self):
        return self.tipo_geometria

    def name(self):
        return self._nombre

    def fields(self):
        return self.campos

    def dataProvider(self):
        return self._prov

    def setDefaultValueDefinition(self, indice, definicion):
        self.valores_por_omision[indice] = definicion

    def defaultValueDefinition(self, indice):
        return self.valores_por_omision.get(indice)

    def getFeatures(self, peticion=None):
        """Como PyQGIS: sin petición, todo; con `setFilterFids`, solo esos.

        Que acepte la petición importa: si la ignorara, un filtro mal construido
        —o un índice espacial que no encuentra nada— pasaría inadvertido aquí y
        solo se notaría dentro de QGIS, que es donde no hay pruebas.
        """
        if peticion is None:
            return list(self.features)
        fids = getattr(peticion, "fids", None)
        if fids is None:
            return list(self.features)
        permitidos = set(fids)
        return [f for f in self.features if f.id() in permitidos]

    def getFeature(self, fid):
        for f in self.features:
            if f.id() == fid:
                return f
        vacio = Feature(self.campos)
        vacio.isValid = lambda: False
        return vacio

    def getSelectedFeatures(self):
        objetivo = set(self.seleccion)
        return [f for f in self.features if f.id() in objetivo]

    # --- búfer de edición y pila de deshacer, como QgsVectorLayer ---------

    def isEditable(self):
        return self.editable

    def startEditing(self):
        if self.solo_lectura:
            return False
        self.editable = True
        return True

    def isModified(self):
        return self.editable and self.pila.count() > 0

    def commitChanges(self, *_a):
        self.editable = False
        self.pila.clear()
        return True

    def commitErrors(self):
        return []

    def rollBack(self, *_a):
        self.beforeRollBack.emit()
        while self.pila.canUndo():
            self.pila.undo()
        self.afterRollBack.emit()
        self.editable = False
        self.pila.clear()
        return True

    def undoStack(self):
        return self.pila

    def beginEditCommand(self, texto):
        if self._comando is not None:
            self.comandos_anidados += 1
        self._comando = ComandoEdicion(texto)

    def endEditCommand(self):
        comando, self._comando = self._comando, None
        if comando is not None and comando.pasos:
            self.pila.push(comando)

    def destroyEditCommand(self):
        comando, self._comando = self._comando, None
        if comando is not None:
            comando.deshacer()

    def _editar(self, hacer, deshacer):
        if not self.editable:
            raise RuntimeError(f"{self.nombre}: se editó sin startEditing()")
        hacer()
        if self._comando is not None:
            self._comando.pasos.append((hacer, deshacer))
        else:
            suelto = ComandoEdicion("edición suelta")
            suelto.pasos.append((hacer, deshacer))
            self.pila.push(suelto)

    def addFeature(self, f, *_a):
        ok = [False]

        def hacer():
            ok[0], _ = self._prov.addFeatures([f])

        def deshacer():
            self.features = [x for x in self.features if x is not f]

        self._editar(hacer, deshacer)
        return ok[0]

    def changeAttributeValue(self, fid, indice, valor, *_a):
        f = next((x for x in self.features if x.id() == fid), None)
        nombres = self.campos.names()
        if f is None or not 0 <= indice < len(nombres):
            return False
        campo = nombres[indice]
        antes = f[campo]

        def hacer():
            f[campo] = valor

        def deshacer():
            f[campo] = antes

        self._editar(hacer, deshacer)
        return True

    def changeGeometry(self, fid, geometria, *_a):
        f = next((x for x in self.features if x.id() == fid), None)
        if f is None:
            return False
        antes = f.geometry()

        def hacer():
            f.setGeometry(geometria)

        def deshacer():
            f.setGeometry(antes)

        self._editar(hacer, deshacer)
        return True

    def deleteFeatures(self, fids):
        objetivo = set(fids)
        quitados = [(i, f) for i, f in enumerate(self.features) if f.id() in objetivo]

        def hacer():
            self.features = [f for f in self.features if f.id() not in objetivo]

        def deshacer():
            for i, f in quitados:
                self.features.insert(i, f)

        self._editar(hacer, deshacer)
        return True

    def updateFields(self):
        pass

    def updateExtents(self):
        pass

    def triggerRepaint(self):
        pass


class IndiceEspacial:
    """`QgsSpatialIndex` por fuerza bruta: en las pruebas hay pocos elementos.

    Indexa la **caja envolvente**, como el original, no el primer vértice. La
    diferencia solo se nota con líneas, que es justo donde importa: una tubería
    que cruza a otra puede arrancar lejísimos del cruce, y un índice que la
    guardara por su primer vértice no la encontraría nunca. Ese doble
    complaciente dejaría pasar en las pruebas un fallo que en QGIS sí ocurre.
    """

    def __init__(self, features=None, *_a, **_k):
        self._cajas = {}
        self._puntos = {}
        for f in features or []:
            self.addFeature(f)

    def addFeature(self, f):
        g = f.geometry()
        if g is None or g.isEmpty():
            return True
        caja = g.boundingBox()
        self._cajas[f.id()] = caja
        self._puntos[f.id()] = ((caja.x0 + caja.x1) / 2.0, (caja.y0 + caja.y1) / 2.0)
        return True

    def nearestNeighbor(self, punto, n=1):
        if not self._puntos:
            return []
        xy = (punto.x(), punto.y())
        orden = sorted(
            self._puntos.items(),
            key=lambda kv: (kv[1][0] - xy[0]) ** 2 + (kv[1][1] - xy[1]) ** 2,
        )
        return [fid for fid, _ in orden[:n]]

    def intersects(self, caja):
        return [fid for fid, propia in self._cajas.items() if caja.intersects(propia)]


# ---------------------------------------------------------------------------
# Formulario de atributos
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Etiquetado
# ---------------------------------------------------------------------------
#
# Los dobles llevan los MISMOS nombres de método que la API de QGIS y guardan lo
# que se les pone, para poder comprobarlo. No valen clases vacías: el código del
# plugin envuelve estas llamadas en `try` —una etiqueta no puede tumbar el
# plugin—, así que un doble al que le falte un método haría que la prueba pasara
# viendo cómo el código se rinde en silencio, que es justo el fallo que se
# quiere detectar.


class HaloTexto:
    """`QgsTextBufferSettings`: el halo alrededor de la letra."""

    def __init__(self):
        self._on = False
        self._tam = 0.0
        self._unidad = None
        self._color = None

    def setEnabled(self, valor):
        self._on = bool(valor)

    def enabled(self):
        return self._on

    def setSize(self, valor):
        self._tam = float(valor)

    def size(self):
        return self._tam

    def setSizeUnit(self, unidad):
        self._unidad = unidad

    def sizeUnit(self):
        return self._unidad

    def setColor(self, color):
        self._color = color

    def color(self):
        return self._color


class FormatoTexto:
    """`QgsTextFormat`: tamaño, color y halo."""

    def __init__(self):
        self._tam = 0.0
        self._unidad = None
        self._color = None
        self._halo = HaloTexto()

    def setSize(self, valor):
        self._tam = float(valor)

    def size(self):
        return self._tam

    def setSizeUnit(self, unidad):
        self._unidad = unidad

    def sizeUnit(self):
        return self._unidad

    def setColor(self, color):
        self._color = color

    def color(self):
        return self._color

    def setBuffer(self, halo):
        self._halo = halo

    def buffer(self):
        return self._halo


class AjustesLineaEtiqueta:
    """`QgsLabelLineSettings`: cómo se coloca la etiqueta respecto de la línea."""

    def __init__(self):
        self.banderas = None

    def setPlacementFlags(self, banderas):
        self.banderas = banderas

    def placementFlags(self):
        return self.banderas


class AjustesEtiqueta:
    """`QgsPalLayerSettings`: la expresión y la colocación."""

    def __init__(self):
        self.fieldName = ""
        self.isExpression = False
        self.placement = None
        self.dist = 0.0
        self.distUnits = None
        self._formato = FormatoTexto()
        self._linea = AjustesLineaEtiqueta()

    def setFormat(self, formato):
        self._formato = formato

    def format(self):
        return self._formato

    def lineSettings(self):
        return self._linea


class EtiquetadoSimple:
    """`QgsVectorLayerSimpleLabeling`: envuelve unos ajustes."""

    def __init__(self, ajustes):
        self._ajustes = ajustes

    def settings(self):
        return self._ajustes


class _BanderasLinea:
    AboveLine = 2
    MapOrientation = 8


class Etiquetado:
    """`QgsLabeling`: el espacio de nombres de las banderas de colocación."""

    LinePlacementFlag = _BanderasLinea


# ---------------------------------------------------------------------------
# Símbolos
# ---------------------------------------------------------------------------


class Propiedad:
    """`QgsProperty`: una propiedad definida por datos."""

    def __init__(self, expresion=""):
        self._e = expresion

    @staticmethod
    def fromExpression(expresion):
        return Propiedad(expresion)

    def expressionString(self):
        return self._e

    def expression(self):
        return self._e


class CapaSimbolo:
    """Lo común a las capas de símbolo: color y propiedades por datos."""

    def __init__(self):
        self.propiedades = {}
        self._color = None

    def setColor(self, color):
        self._color = color

    def color(self):
        return self._color

    def setDataDefinedProperty(self, clave, propiedad):
        self.propiedades[clave] = propiedad

    def dataDefinedProperty(self, clave):
        return self.propiedades.get(clave)

    def clone(self):
        copia = type(self)()
        copia.propiedades = dict(self.propiedades)
        copia._color = self._color
        return copia


class CapaMarcadorSimple(CapaSimbolo):
    """`QgsSimpleMarkerSymbolLayer`: forma, tamaño y color."""

    def __init__(self):
        super().__init__()
        self.forma = None
        self.tamano = 0.0
        self.color_trazo = None

    def setShape(self, forma):
        self.forma = forma

    def shape(self):
        return self.forma

    def setSize(self, valor):
        self.tamano = float(valor)

    def size(self):
        return self.tamano

    def setStrokeColor(self, color):
        self.color_trazo = color

    def strokeColor(self):
        return self.color_trazo


class CapaMarcadorSvg(CapaSimbolo):
    """`QgsSvgMarkerSymbolLayer`: el símbolo sale de un archivo SVG."""

    def __init__(self, ruta=""):
        super().__init__()
        self.ruta = ruta
        self.tamano = 0.0
        self.relleno = None
        self.color_trazo = None
        self.ancho_trazo = 0.0

    def path(self):
        return self.ruta

    def setSize(self, valor):
        self.tamano = float(valor)

    def size(self):
        return self.tamano

    def setFillColor(self, color):
        self.relleno = color

    def fillColor(self):
        return self.relleno

    def setStrokeColor(self, color):
        self.color_trazo = color

    def strokeColor(self):
        return self.color_trazo

    def setStrokeWidth(self, valor):
        self.ancho_trazo = float(valor)


class CapaLineaDeMarcadores(CapaSimbolo):
    """`QgsMarkerLineSymbolLayer`: un marcador repartido a lo largo de la línea."""

    def __init__(self):
        super().__init__()
        self.sub = None
        self.colocacion = None
        self.rota = False

    def setSubSymbol(self, simbolo):
        self.sub = simbolo
        return True

    def subSymbol(self):
        return self.sub

    def setPlacements(self, valor):
        """Como QGIS 3.24+: una máscara de colocaciones."""
        self.colocacion = valor

    def placements(self):
        return self.colocacion

    def setRotateSymbols(self, valor):
        self.rota = bool(valor)

    def rotateSymbols(self):
        return self.rota


class Simbolo:
    """Base de `QgsLineSymbol` y `QgsMarkerSymbol`: una pila de capas."""

    def __init__(self, capas=None):
        self.capas = list(capas) if capas else []
        self._color = None

    def symbolLayer(self, i):
        return self.capas[i] if 0 <= i < len(self.capas) else None

    def symbolLayers(self):
        return list(self.capas)

    def symbolLayerCount(self):
        return len(self.capas)

    def appendSymbolLayer(self, capa):
        self.capas.append(capa)
        return True

    def changeSymbolLayer(self, i, capa):
        while len(self.capas) <= i:
            self.capas.append(None)
        self.capas[i] = capa
        return True

    def setColor(self, color):
        self._color = color

    def color(self):
        return self._color


class SimboloLinea(Simbolo):
    @staticmethod
    def createSimple(propiedades):
        simbolo = SimboloLinea()
        simbolo.propiedades = dict(propiedades)
        return simbolo


class SimboloMarcador(Simbolo):
    pass


class RendererSimple:
    """`QgsSingleSymbolRenderer`: un símbolo para toda la capa."""

    def __init__(self, simbolo):
        self._simbolo = simbolo

    def symbol(self):
        return self._simbolo


class FormasMarcador:
    """`QgsSimpleMarkerSymbolLayerBase`: el catálogo de formas."""

    ArrowHeadFilled = "flecha_rellena"
    ArrowHead = "flecha"
    Triangle = "triangulo"
    Circle = "circulo"


class TipoContenedor:
    GroupBox = "grupo"
    Tab = "pestaña"
    Row = "fila"


class WidgetSetup:
    def __init__(self, tipo="TextEdit", config=None):
        self._tipo = tipo
        self._config = dict(config or {})

    def type(self):
        return self._tipo

    def config(self):
        return dict(self._config)


class Expresion:
    def __init__(self, texto=""):
        self.texto = texto

    def expression(self):
        return self.texto


class ExpresionOpcional:
    def __init__(self, expresion=None, habilitada=True):
        self._e = expresion if expresion is not None else Expresion("")
        self._on = habilitada

    def expression(self):
        return self._e

    def enabled(self):
        return self._on


class ElementoCampo:
    def __init__(self, nombre, indice, padre=None):
        self._nombre = nombre
        self.indice = indice
        self.padre = padre

    def name(self):
        return self._nombre


class ContenedorEditor:
    """`QgsAttributeEditorContainer`. Nace como grupo, igual que el de QGIS."""

    def __init__(self, nombre="", padre=None, color=None):
        self._nombre = nombre
        self.padre = padre
        self._tipo = TipoContenedor.GroupBox
        self._visibilidad = ExpresionOpcional()
        self._colapsado = False
        self._columnas = 1
        self.hijos = []

    def name(self):
        return self._nombre

    def setType(self, tipo):
        self._tipo = tipo

    def type(self):
        return self._tipo

    def setIsGroupBox(self, es_grupo):
        self._tipo = TipoContenedor.GroupBox if es_grupo else TipoContenedor.Tab

    def isGroupBox(self):
        return self._tipo == TipoContenedor.GroupBox

    def setVisibilityExpression(self, exp):
        self._visibilidad = exp

    def visibilityExpression(self):
        return self._visibilidad

    def setCollapsed(self, v):
        self._colapsado = v

    def collapsed(self):
        return self._colapsado

    def setColumnCount(self, n):
        self._columnas = n

    def addChildElement(self, e):
        self.hijos.append(e)

    def campos(self):
        """Nombres de campo que cuelgan de aquí, recursivo."""
        salida = []
        for h in self.hijos:
            if isinstance(h, ContenedorEditor):
                salida.extend(h.campos())
            else:
                salida.append(h.name())
        return salida

    def contenedores(self):
        salida = []
        for h in self.hijos:
            if isinstance(h, ContenedorEditor):
                salida.append(h)
                salida.extend(h.contenedores())
        return salida


class ConfigFormulario:
    TabLayout = "arrastrar"
    GeneratedLayout = "generado"

    def __init__(self):
        self._tabs = []
        self._layout = ConfigFormulario.GeneratedLayout
        self._solo_lectura = set()

    def clearTabs(self):
        self._tabs = []

    def addTab(self, t):
        self._tabs.append(t)

    def tabs(self):
        return list(self._tabs)

    def setLayout(self, v):
        self._layout = v

    def layout(self):
        return self._layout

    def setReadOnly(self, idx, valor=True):
        if valor:
            self._solo_lectura.add(idx)
        else:
            self._solo_lectura.discard(idx)

    def readOnly(self, idx):
        return idx in self._solo_lectura


class Proyecto:
    """`QgsProject` mínimo: un registro de capas con singleton."""

    _inst = None

    def __init__(self):
        self.capas = {}

    @classmethod
    def instance(cls):
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    @classmethod
    def reiniciar(cls):
        cls._inst = cls()
        return cls._inst

    def mapLayers(self):
        return dict(self.capas)

    def addMapLayer(self, capa, al_arbol=True):
        # QgsProject indexa por id, no por nombre: dos capas pueden llamarse
        # igual, y quitar una por id no puede llevarse por delante a la otra
        self.capas[capa.id()] = capa
        return capa

    def removeMapLayer(self, cual):
        clave = cual if isinstance(cual, str) else cual.id()
        return self.capas.pop(clave, None) is not None

    def layerTreeRoot(self):
        return None


class _Auto(types.ModuleType):
    """Módulo que fabrica una clase vacía para cualquier nombre que le pidan."""

    def __getattr__(self, nombre):
        cls = type(nombre, (), {})
        setattr(self, nombre, cls)
        return cls


def poblar(core):
    """Pone los dobles concretos en un módulo `qgis.core` ya existente.

    Va aparte de `instalar()` porque varias pruebas montan su propio `qgis.core`
    —con señales de Qt, por ejemplo— y necesitan estas clases igualmente. Varios
    módulos del plugin importan de `qgis.core` dentro de las funciones, así que
    se resuelven contra el módulo que esté puesto en ese momento.
    """
    core.QgsPointXY = PuntoXY
    core.QgsCoordinateTransform = Transformacion
    core.QgsGeometry = Geometria
    core.QgsFeature = Feature
    core.QgsSpatialIndex = IndiceEspacial
    core.QgsRectangle = Caja
    core.QgsFeatureRequest = PeticionFeatures
    core.QgsDefaultValue = ValorPorOmision
    core.QgsFields = Campos
    core.QgsField = CampoSimple
    core.QgsVectorFileWriter = EscritorVectorial
    core.QgsEditFormConfig = ConfigFormulario
    core.QgsEditorWidgetSetup = WidgetSetup
    core.QgsAttributeEditorContainer = ContenedorEditor
    core.QgsAttributeEditorField = ElementoCampo
    core.QgsExpression = Expresion
    core.QgsOptionalExpression = ExpresionOpcional
    # etiquetado
    core.QgsPalLayerSettings = AjustesEtiqueta
    core.QgsTextFormat = FormatoTexto
    core.QgsTextBufferSettings = HaloTexto
    core.QgsVectorLayerSimpleLabeling = EtiquetadoSimple
    core.QgsLabeling = Etiquetado
    # símbolos
    core.QgsProperty = Propiedad
    core.QgsSimpleMarkerSymbolLayer = CapaMarcadorSimple
    core.QgsSvgMarkerSymbolLayer = CapaMarcadorSvg
    core.QgsSimpleMarkerSymbolLayerBase = FormasMarcador
    core.QgsMarkerLineSymbolLayer = CapaLineaDeMarcadores
    core.QgsLineSymbol = SimboloLinea
    core.QgsMarkerSymbol = SimboloMarcador
    core.QgsSingleSymbolRenderer = RendererSimple
    # `QgsUnitTypes` se deja vacío a propósito, como `QgsWkbTypes`: fuerza el
    # camino de QGIS 4, donde las unidades viven en `Qgis.RenderUnit`
    core.QgsUnitTypes = type("QgsUnitTypes", (), {})
    # `QgsVectorLayer` va aquí y no solo en `instalar()`: quien monta su propio
    # `qgis.core` y llama a `poblar` también reabre tablas del GeoPackage, y sin
    # este doble se quedaba con la clase vacía de `_Auto`, que no acepta ni
    # argumentos. El fallo salía en `escribir_tablas_catalogo`, muy lejos de la
    # causa.
    core.QgsVectorLayer = Capa
    try:
        core.Qgis.AttributeEditorContainerType = TipoContenedor
    except AttributeError:
        pass
    return core


def instalar():
    """Deja `qgis.core` con lo justo para importar y ejercitar el puente."""
    if "qgis.core" not in sys.modules:
        qgis = sys.modules.get("qgis") or types.ModuleType("qgis")
        qgis.__path__ = []
        sys.modules["qgis"] = qgis
        core = _Auto("qgis.core")
        sys.modules["qgis.core"] = core
        qgis.core = core
    core = sys.modules["qgis.core"]

    class _GeometryType:
        Point = 0
        Line = 1
        Polygon = 2

    class _Property:
        StrokeWidth = 3
        Angle = 7

    class _RenderUnit:
        Points = "pt"
        Millimeters = "mm"

    class _LabelPlacement:
        Line = "linea"
        AroundPoint = "alrededor"

    class _MarkerLinePlacement:
        CentralPoint = "centro"

    class Qgis:
        QGIS_VERSION = "4.x-simulado"
        GeometryType = _GeometryType
        Property = _Property
        RenderUnit = _RenderUnit
        LabelPlacement = _LabelPlacement
        MarkerLinePlacement = _MarkerLinePlacement
        Point = 1
        LineString = 2
        Polygon = 3
        # las tablas del catálogo no tienen geometría, y en QGIS 4 el tipo vive
        # en Qgis.WkbType.NoGeometry, no en QgsWkbTypes
        NoGeometry = 100

    core.Qgis = Qgis
    core.QgsWkbTypes = type("QgsWkbTypes", (), {})   # vacío: fuerza el camino de QGIS 4
    poblar(core)
    if not hasattr(core.QgsProject, "instance"):
        core.QgsProject = Proyecto
    return core


def instalar_pyqt():
    """qgis.PyQt sobre el PyQt real: `compat` lo necesita para los enumerados."""
    if "qgis.PyQt" in sys.modules:
        return
    for candidato in ("PyQt6", "PyQt5"):
        try:
            __import__(f"{candidato}.QtCore")
        except ImportError:
            continue
        qgis = sys.modules.setdefault("qgis", types.ModuleType("qgis"))
        qgis.__path__ = []
        qp = types.ModuleType("qgis.PyQt")
        qp.__path__ = []
        sys.modules["qgis.PyQt"] = qp
        qgis.PyQt = qp
        for m in ("QtCore", "QtGui", "QtWidgets", "sip"):
            try:
                mod = __import__(f"{candidato}.{m}", fromlist=[m])
            except ImportError:
                continue
            sys.modules[f"qgis.PyQt.{m}"] = mod
            setattr(qp, m, mod)
        return


# El «fid» va el primero, como en un GeoPackage de verdad: es su clave primaria
# y QGIS lo expone como un campo más. Sin él, los dobles dejarían pasar la clase
# de fallo que consiste en copiar un elemento arrastrando su clave.
CAMPOS_NODOS = [
    "fid",
    "id", "tipo", "etiqueta", "subunidad", "cota", "emisor", "q_nom_lh",
    "p_req", "carga_fija",
    "niv_ini", "niv_min", "niv_max", "diam_tq", "vol_min",
    "demanda_ls", "presion", "carga", "q_emit_lh", "q_pct", "estado_em", "n_emis",
]
CAMPOS_TRAMOS = [
    "fid",
    "id", "tipo", "etiqueta", "subunidad", "nodo_ini", "nodo_fin", "longitud",
    "material", "clase", "nominal", "di_mm", "c_hw", "rug_mm", "costo_m",
    "k_local", "abierto", "valvula", "consigna", "diam_val", "curva_val",
    "curva", "vel_bomba", "efic_bomba", "f_salidas",
    "q_ls", "v_ms", "hf_m", "hf_c_m", "hf_l_m", "j_mkm",
]
CAMPOS_SECTORES = [
    "fid", "id", "nombre", "cultivo", "turno", "area_ha", "retiro_m", "notas", "orden", "lote"
]
CAMPOS_CALLES = [
    "fid", "id", "tipo", "direccion", "ancho_m", "largo_m", "area_ha", "lote"
]


def capas():
    return Capa(CAMPOS_NODOS, "red_nodos"), Capa(CAMPOS_TRAMOS, "red_tramos")


def poligono(anillo):
    return Geometria.fromPolygonXY([[PuntoXY(*p) for p in anillo]])
