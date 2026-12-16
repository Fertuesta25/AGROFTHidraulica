"""Subunidades de riego: puente entre la capa de polígonos de QGIS y `core.geometria`.

Una subunidad es el área que se riega con una válvula y un portalateral: su
lindero define hasta dónde llegan los laterales y, cuando el portalateral se
traza por el borde, de qué lado quedan. Aquí se leen los polígonos de la capa y se convierten en los
objetos `Poligono` de Python puro con los que trabaja el resto del cálculo.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Dict, List, Optional, Tuple

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core import geometria as geo
from .deshacer import escritura


def transformacion(crs_origen, crs_destino):
    """Transformación entre dos CRS, o None si no hace falta.

    La subunidad puede venir de una capa que el usuario ya tenía, en otro sistema
    de coordenadas que el de la red. Sin esto el lindero caería a kilómetros de
    los laterales y el recorte no encontraría nada.
    """
    if crs_origen is None or crs_destino is None:
        return None
    try:
        if crs_origen == crs_destino:
            return None
        return QgsCoordinateTransform(crs_origen, crs_destino, QgsProject.instance())
    except Exception:  # noqa: BLE001
        silenciado()
        return None


def transformar_punto(punto: QgsPointXY, ct) -> QgsPointXY:
    if ct is None:
        return punto
    try:
        return ct.transform(punto)
    except Exception:  # noqa: BLE001
        return punto


def transformar_puntos(coords, ct):
    if ct is None:
        return [tuple(p) for p in coords]
    salida = []
    for p in coords:
        q = transformar_punto(QgsPointXY(*p), ct)
        salida.append((q.x(), q.y()))
    return salida


def _anillos_de(geometria: QgsGeometry, punto: Optional[QgsPointXY] = None):
    """Anillos (exterior, huecos) del polígono, en coordenadas de la capa.

    Con multipolígonos se toma la parte que contiene `punto`; si no se indica
    ninguno, o ninguna lo contiene, la de mayor área — que es la que el usuario
    entiende como «la subunidad».
    """
    if geometria is None or geometria.isEmpty():
        return None
    if geometria.isMultipart():
        partes = geometria.asMultiPolygon()
    else:
        partes = [geometria.asPolygon()]
    partes = [p for p in partes if p and len(p[0]) >= 4]
    if not partes:
        return None
    if punto is not None:
        for parte in partes:
            if geo.punto_en_anillo(
                (punto.x(), punto.y()), [(p.x(), p.y()) for p in parte[0]]
            ):
                return parte
    return max(partes, key=lambda p: geo.area_poligono([(q.x(), q.y()) for q in p[0]]))


def poligono_de(
    feature: QgsFeature, punto: Optional[QgsPointXY] = None, ct=None
) -> Optional[geo.Poligono]:
    """Convierte un registro de la capa de subunidades en un `Poligono`.

    `ct` transforma del CRS de la capa de subunidades al de la red; `punto` viene
    en el CRS de la capa, no en el de la red.
    """
    if feature is None:
        return None
    geometria = feature.geometry()
    if ct is not None and geometria is not None:
        try:
            geometria = QgsGeometry(geometria)
            geometria.transform(ct)
            punto = None          # el punto ya no sirve: esta en el otro CRS
        except Exception:  # noqa: BLE001
            geometria = feature.geometry()
    parte = _anillos_de(geometria, punto)
    if parte is None:
        return None
    exterior = [(p.x(), p.y()) for p in parte[0]]
    huecos = [[(p.x(), p.y()) for p in anillo] for anillo in parte[1:] if len(anillo) >= 4]
    return geo.Poligono(exterior=exterior, huecos=huecos, nombre=etiqueta_de(feature))


def nombres_campos(feature: QgsFeature) -> set:
    """Los campos que trae la feature. Vacío si no se puede preguntar.

    Se usa desde fuera del módulo —los turnos leen «turno» y «area_ha» de la
    misma capa— porque una capa de subunidades que el usuario ya tenía puede no
    traer todos los campos del esquema del plugin.
    """
    try:
        return {f.name() for f in feature.fields()}
    except (AttributeError, TypeError):
        return set()


#: Nombre anterior, todavía usado dentro de este módulo.
_nombres_campos = nombres_campos


def etiqueta_de(feature: QgsFeature) -> str:
    campos = _nombres_campos(feature)
    for campo in ("nombre", "id"):
        if campo in campos:
            valor = feature[campo]
            if valor not in (None, ""):
                return str(valor)
    return f"subunidad {feature.id()}"


def retiro_de(feature: QgsFeature, por_defecto: float = 0.0) -> float:
    """Retiro contra el lindero guardado en la propia subunidad, si lo tiene."""
    if feature is None or "retiro_m" not in _nombres_campos(feature):
        return por_defecto
    valor = feature["retiro_m"]
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        return por_defecto
    return valor if valor > 0 else por_defecto


def orden_de(feature: QgsFeature) -> Optional[int]:
    """El valor del campo `orden`, si lo tiene y es un número."""
    if feature is None or "orden" not in _nombres_campos(feature):
        return None
    try:
        valor = feature["orden"]
        return None if valor in (None, "") else int(float(valor))
    except (TypeError, ValueError, AttributeError):
        return None


def clave_de_orden(feature: QgsFeature) -> tuple:
    """Primero el campo `orden`; luego el nombre leído como se lee (S2 antes que S10)."""
    from ..core.orden_sectores import clave_natural

    orden = orden_de(feature)
    return (orden is None, orden if orden is not None else 0, clave_natural(etiqueta_de(feature)))


def listar(capa: QgsVectorLayer) -> List[Tuple[int, str]]:
    """(fid, etiqueta) de cada subunidad, en su orden: el campo `orden` y el nombre."""
    if capa is None:
        return []
    filas = sorted(capa.getFeatures(), key=clave_de_orden)
    return [(f.id(), etiqueta_de(f)) for f in filas]


def por_fid(capa: QgsVectorLayer, fid: int) -> Optional[QgsFeature]:
    if capa is None or fid is None:
        return None
    f = capa.getFeature(fid)
    return f if f.isValid() else None


def sector_en(capa: QgsVectorLayer, punto: QgsPointXY,
              indice: Optional[QgsSpatialIndex] = None) -> Optional[QgsFeature]:
    """Subunidad que contiene el punto (la primera que lo contenga).

    `indice`: el índice espacial de la capa, si ya se hizo (una herramienta que
    pregunta a cada movimiento del ratón no puede rehacerlo cada vez)."""
    if capa is None:
        return None
    indice = indice if indice is not None else QgsSpatialIndex(capa.getFeatures())
    geom = QgsGeometry.fromPointXY(punto)
    for fid in indice.intersects(geom.boundingBox()):
        f = capa.getFeature(fid)
        if f.isValid() and f.geometry() is not None and f.geometry().intersects(geom):
            return f
    return None


class LocalizadorSectores:
    """A qué subunidad pertenece un punto de la red, por su posición.

    Las subunidades se pasan una vez al CRS de la red y se indexan; luego cada
    punto cuesta una consulta al índice y una prueba contra uno o dos
    polígonos, así que miles de emisores se ubican en una fracción de segundo.
    """

    def __init__(self, capa: QgsVectorLayer, crs_red=None):
        self._indice = QgsSpatialIndex()
        self._sectores: Dict[int, Tuple[str, object, QgsGeometry]] = {}
        if capa is None:
            return
        ct = transformacion(capa.crs(), crs_red) if crs_red is not None else None
        for f in capa.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            g = QgsGeometry(g)
            if ct is not None:
                try:
                    g.transform(ct)
                except Exception:  # noqa: BLE001 - se queda sin transformar
                    silenciado()
                    pass
            motor = QgsGeometry.createGeometryEngine(g.constGet())
            motor.prepareGeometry()
            caja = QgsFeature(f.id())
            caja.setGeometry(g)
            self._indice.addFeature(caja)
            self._sectores[f.id()] = (etiqueta_de(f), motor, g)

    @property
    def vacio(self) -> bool:
        return not self._sectores

    def sector(self, x: float, y: float) -> str:
        """El nombre de la subunidad que contiene el punto, o "" si ninguna."""
        punto = QgsGeometry.fromPointXY(QgsPointXY(x, y))
        for fid in self._indice.intersects(punto.boundingBox()):
            nombre, motor, g = self._sectores[fid]
            try:
                dentro = motor.intersects(punto.constGet())
            except Exception:  # noqa: BLE001
                dentro = g.intersects(punto)
            if dentro:
                return nombre
        return ""


def sectores_por_ubicacion(capa: QgsVectorLayer, puntos: Dict[str, Tuple[float, float]],
                           crs_red=None) -> Dict[str, str]:
    """{id: subunidad} de los puntos que caen dentro de alguna subunidad."""
    loc = LocalizadorSectores(capa, crs_red)
    if loc.vacio:
        return {}
    salida = {}
    for ident, (x, y) in puntos.items():
        nombre = loc.sector(x, y)
        if nombre:
            salida[ident] = nombre
    return salida


def sector_del_trazo(capa: QgsVectorLayer, polilinea) -> Optional[QgsFeature]:
    """Subunidad bajo la línea dibujada.

    Se prueba con el punto medio y con los extremos: un portalateral trazado
    justo por el lindero puede caer sobre el borde o un palmo afuera, y aun así
    la subunidad que el usuario quiere es evidente. Si ninguno acierta, se devuelve
    la subunidad más cercana al punto medio dentro de una tolerancia corta.
    """
    if capa is None or len(polilinea) < 2:
        return None
    medio = geo.interpolar(polilinea, geo.longitud(polilinea) / 2.0)
    candidatos = [medio, polilinea[0], polilinea[-1]]
    for p in candidatos:
        f = sector_en(capa, QgsPointXY(*p))
        if f is not None:
            return f
    return _mas_cercano(capa, QgsPointXY(*medio), tolerancia=5.0)


def _mas_cercano(
    capa: QgsVectorLayer, punto: QgsPointXY, tolerancia: float
) -> Optional[QgsFeature]:
    geom = QgsGeometry.fromPointXY(punto)
    mejor, mejor_d = None, tolerancia
    for f in capa.getFeatures():
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        d = g.distance(geom)
        if d <= mejor_d:
            mejor, mejor_d = f, d
    return mejor


def siguiente_id(capa: QgsVectorLayer, prefijo: str = "S") -> str:
    usados = {str(f["id"]) for f in capa.getFeatures()} if capa is not None else set()
    i = 1
    while f"{prefijo}{i}" in usados:
        i += 1
    return f"{prefijo}{i}"


def crear_sector(
    capa: QgsVectorLayer,
    anillo,
    nombre: str = "",
    cultivo: str = "",
    retiro: float = 0.0,
    ct=None,
    sin_solapes: bool = False,
    lote: str = "",
) -> Tuple[Optional[str], List[str]]:
    """Añade una subunidad a la capa a partir de los vértices dibujados.

    `ct` transforma del CRS del lienzo al de la capa de subunidades. Con
    `sin_solapes`, al polígono se le resta lo que pisa a las subunidades que ya
    están: un emisor no puede ser de dos subunidades, y el reparto en turnos
    contaría dos veces su caudal.
    """
    mensajes: List[str] = []
    if capa is None:
        return None, ["No hay capa de subunidades."]
    pts = [transformar_punto(QgsPointXY(*p), ct) for p in anillo]
    if len(pts) < 3:
        return None, ["Una subunidad necesita al menos tres vértices."]
    geometria = QgsGeometry.fromPolygonXY([pts])
    if geometria is None or geometria.isEmpty():
        return None, ["No se pudo construir el polígono de la subunidad."]
    if not geometria.isGeosValid():
        arreglada = geometria.makeValid()
        if arreglada is not None and not arreglada.isEmpty():
            geometria = arreglada
            mensajes.append("El polígono se cruzaba a sí mismo: se corrigió.")
        else:
            return None, ["El polígono se cruza a sí mismo y no se pudo corregir."]

    if sin_solapes:
        geometria, aviso = quitar_solapes(capa, geometria)
        if geometria is None:
            return None, [aviso]
        if aviso:
            mensajes.append(aviso)

    from .geometria_capa import partes_para

    partes = partes_para(geometria, capa)
    if not partes:
        return None, ["El polígono no tiene superficie."]
    if len(partes) > 1:
        mensajes.append(f"El polígono quedó en {len(partes)} piezas: se guardó la mayor.")
    geometria = max(partes, key=lambda p: p.area())
    sid = siguiente_id(capa)
    f = QgsFeature(capa.fields())
    f.setGeometry(geometria)
    valores = {
        "id": sid,
        "nombre": nombre or sid,
        "cultivo": cultivo,
        "retiro_m": round(float(retiro), 2),
        "area_ha": round(geometria.area() / 10000.0, 4),
        "lote": lote,
    }
    for clave, valor in valores.items():
        if capa.fields().indexOf(clave) >= 0:
            f[clave] = valor
    ok, _ = escritura(capa).addFeatures([f])
    if not ok:
        return None, ["No se pudo escribir la subunidad en la capa."]
    capa.updateExtents()
    capa.triggerRepaint()
    mensajes.insert(
        0, f"Subunidad {valores['nombre']}: {valores['area_ha']:.3f} ha, {len(pts)} vértices."
    )
    return sid, mensajes


def quitar_solapes(capa: QgsVectorLayer, geometria: QgsGeometry, ignorar=()):
    """(geometría sin lo que pisa a otras subunidades, aviso). None si no queda nada.

    Si la resta parte el polígono en trozos, queda el más grande: la capa de
    subunidades es de polígonos simples. Las astillas de menos de 1 m² que dejan
    dos bordes casi iguales no se cuentan como solape.
    """
    pisados = []
    caja = geometria.boundingBox()
    try:
        candidatos = list(capa.getFeatures(caja)) if hasattr(capa, "getFeatures") else []
    except TypeError:
        candidatos = list(capa.getFeatures())
    for f in candidatos:
        if f.id() in ignorar:
            continue
        g = f.geometry()
        if g is None or g.isEmpty() or not g.intersects(geometria):
            continue
        comun = g.intersection(geometria)
        if comun is None or comun.isEmpty() or comun.area() < 1.0:
            continue
        pisados.append((etiqueta_de(f), g, comun.area()))
    if not pisados:
        return geometria, ""
    resto = QgsGeometry(geometria)
    for _n, g, _a in pisados:
        resto = resto.difference(g)
    if resto is None or resto.isEmpty() or resto.area() < 1.0:
        return None, ("La subunidad cae entera dentro de otras subunidades: no queda nada que "
                      "dibujar. Desmarque «Quitar lo que pise a otras subunidades» si quiere "
                      "superponerlas.")
    aviso = ("Se quitaron " + ", ".join(f"{a:,.0f} m² que pisaban a {n}" for n, _g, a in pisados)
             + ".")
    if resto.isMultipart():
        partes = []
        try:
            partes = [QgsGeometry.fromPolygonXY(p) for p in resto.asMultiPolygon()]
        except Exception:  # noqa: BLE001
            partes = []
        if len(partes) > 1:
            mayor = max(partes, key=lambda g: g.area())
            aviso += (f" Lo que quedó eran {len(partes)} trozos sueltos: se guardó el "
                      "mayor.")
            resto = mayor
        elif len(partes) == 1:
            resto = partes[0]
    return resto, aviso


def actualizar_areas(capa: QgsVectorLayer) -> int:
    """Rellena `area_ha` en todas las subunidades. Devuelve cuántas se tocaron."""
    if capa is None:
        return 0
    idx = capa.fields().indexOf("area_ha")
    if idx < 0:
        return 0
    cambios = {}
    for f in capa.getFeatures():
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        cambios[f.id()] = {idx: round(g.area() / 10000.0, 4)}
    if cambios:
        escritura(capa).changeAttributeValues(cambios)
        capa.triggerRepaint()
    return len(cambios)


def ids_repetidos(capa: QgsVectorLayer) -> Dict[str, List[int]]:
    """{id: [fids]} de los ids que llevan varios polígonos."""
    grupos: Dict[str, List[int]] = {}
    if capa is None or capa.fields().indexOf("id") < 0:
        return {}
    for f in capa.getFeatures():
        valor = f["id"]
        if valor in (None, ""):
            continue
        grupos.setdefault(str(valor), []).append(f.id())
    return {k: v for k, v in grupos.items() if len(v) > 1}


def separar_ids_repetidos(capa: QgsVectorLayer) -> Tuple[int, List[str]]:
    """A cada pieza de un id repetido, su propio id: L1-S7 -> L1-S7a, L1-S7b…

    Pasa al partir una subunidad con la herramienta de QGIS, que copia los
    atributos a las dos piezas, area_ha incluida. Las letras van de norte a sur
    y de oeste a este; el nombre cambia igual si era el id (o estaba vacío) y si
    no, se le añade la letra. El área se vuelve a medir en las piezas. Se
    deshace con Ctrl+Z como un solo paso.
    """
    repetidos = ids_repetidos(capa)
    if not repetidos:
        return 0, ["No hay subunidades con el id repetido."]
    i_id = capa.fields().indexOf("id")
    i_nom = capa.fields().indexOf("nombre")
    i_area = capa.fields().indexOf("area_ha")
    usados = {str(f["id"]) for f in capa.getFeatures()}
    cambios: Dict[int, Dict[int, object]] = {}
    textos = []
    por_fid = {f.id(): f for f in capa.getFeatures()}
    for viejo, fids in sorted(repetidos.items()):
        def clave(fid):
            g = por_fid[fid].geometry()
            c = g.centroid().asPoint() if g is not None and not g.isEmpty() else None
            return (-(c.y()) if c else 0.0, c.x() if c else 0.0)

        nuevos = []
        letra = 0
        for fid in sorted(fids, key=clave):
            while True:
                sufijo = _letras(letra)
                letra += 1
                nuevo = f"{viejo}{sufijo}"
                if nuevo not in usados:
                    break
            usados.add(nuevo)
            f = por_fid[fid]
            valores: Dict[int, object] = {i_id: nuevo}
            if i_nom >= 0:
                nombre = str(f["nombre"] or "")
                valores[i_nom] = nuevo if nombre in ("", viejo) else f"{nombre}{sufijo}"
            g = f.geometry()
            if i_area >= 0 and g is not None and not g.isEmpty():
                valores[i_area] = round(g.area() / 10000.0, 4)
            cambios[fid] = valores
            nuevos.append(nuevo)
        textos.append(f"{viejo} → {', '.join(nuevos)}")
    escritura(capa).changeAttributeValues(cambios)
    capa.triggerRepaint()
    return len(cambios), [f"Subunidades separadas ({len(cambios)} polígonos): " + "; ".join(textos)
                          + ". Vuelva a calcular las áreas regadas por portalateral y los turnos."]


def _letras(n: int) -> str:
    """0 -> a, 25 -> z, 26 -> aa…"""
    texto = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        texto = chr(97 + r) + texto
    return texto


# ---------------------------------------------------------------------------
# orden de las subunidades y copia desde otra capa
# ---------------------------------------------------------------------------


def asegurar_campo_lote(capa: QgsVectorLayer) -> bool:
    """La capa de subunidades de un proyecto anterior a la 0.43 no tiene `lote`."""
    if capa is None:
        return False
    if capa.fields().indexOf("lote") >= 0:
        return True
    from . import capas as capas_mod

    try:
        capas_mod.agregar_campos_faltantes(capa, "sectores")
    except Exception:  # noqa: BLE001  una capa de solo lectura: sin lote
        silenciado()
        return False
    return capa.fields().indexOf("lote") >= 0


def asegurar_campo_orden(capa: QgsVectorLayer) -> bool:
    """La capa de subunidades de un proyecto anterior no tiene `orden`: se añade."""
    if capa is None:
        return False
    if capa.fields().indexOf("orden") >= 0:
        return True
    from . import capas as capas_mod

    try:
        capas_mod.agregar_campos_faltantes(capa, "sectores")
    except Exception:  # noqa: BLE001  una capa de solo lectura: sin orden
        silenciado()
        return False
    return capa.fields().indexOf("orden") >= 0


def pieza_de(clave, geometria: QgsGeometry, valor=None):
    """Lo que el ordenador necesita de un polígono: su centro y su tamaño."""
    from ..core.orden_sectores import Pieza

    caja = geometria.boundingBox()
    try:
        centro = geometria.pointOnSurface().asPoint()
    except Exception:  # noqa: BLE001
        centro = caja.center()
    return Pieza(clave, centro.x(), centro.y(), caja.width(), caja.height(), valor)


def _valor(feature: QgsFeature, campo: str):
    if not campo or campo not in _nombres_campos(feature):
        return None
    valor = feature[campo]
    try:
        if valor is None or (hasattr(valor, "isNull") and valor.isNull()):
            return None
    except Exception:  # noqa: BLE001
        silenciado()
        pass
    return valor


def ordenar_capa(capa: QgsVectorLayer, modo: str, campo: str = "", descendente: bool = False,
                 angulo: float = 0.0, origen=None, renombrar: bool = False,
                 prefijo: str = "S", inicio: int = 1, cambiar_id: bool = False,
                 solo=None) -> Tuple[List[int], List[str]]:
    """Escribe el campo `orden` (y, si se pide, el nombre y el id) de las subunidades.

    `solo`: los fid que se ordenan; por defecto, todos. Devuelve (fids en el
    orden nuevo, mensajes).
    """
    from ..core import orden_sectores as orden_mod

    if capa is None:
        return [], ["No hay capa de subunidades."]
    if not asegurar_campo_orden(capa):
        return [], ["La capa de subunidades no deja añadir el campo «orden»."]
    piezas = []
    for f in capa.getFeatures():
        if solo is not None and f.id() not in solo:
            continue
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        piezas.append(pieza_de(f.id(), g, _valor(f, campo)))
    fids = orden_mod.ordenar(piezas, modo, descendente, angulo, origen)
    if not fids:
        return [], ["No hay subunidades que ordenar."]
    campos = capa.fields()
    i_orden, i_nombre, i_id = (campos.indexOf("orden"), campos.indexOf("nombre"),
                               campos.indexOf("id"))
    nombres = orden_mod.nombres(len(fids), prefijo or "S", inicio)
    cambios: Dict[int, Dict[int, object]] = {}
    for k, fid in enumerate(fids):
        d = {i_orden: inicio + k}
        if renombrar and i_nombre >= 0:
            d[i_nombre] = nombres[k]
        if cambiar_id and i_id >= 0:
            d[i_id] = nombres[k]
        cambios[fid] = d
    escritura(capa).changeAttributeValues(cambios)
    capa.triggerRepaint()
    texto = f"{len(fids)} subunidades ordenadas ({orden_mod.MODOS.get(modo, modo).lower()})"
    if renombrar or cambiar_id:
        texto += f" y numeradas de {nombres[0]} a {nombres[-1]}"
    return fids, [texto + "."]


def _partes(geometria: QgsGeometry) -> List[QgsGeometry]:
    if geometria.isMultipart():
        try:
            return [QgsGeometry.fromPolygonXY(p) for p in geometria.asMultiPolygon()]
        except Exception:  # noqa: BLE001
            return [geometria]
    return [geometria]


def copiar_de(origen: QgsVectorLayer, destino: QgsVectorLayer, solo_seleccion: bool = False,
              campo_nombre: str = "", campo_cultivo: str = "", modo: str = "norte_sur",
              campo_orden: str = "", descendente: bool = False, angulo: float = 0.0,
              origen_xy=None, prefijo: str = "S", separar_partes: bool = True,
              reemplazar: bool = False, retiro: float = 0.0,
              que: str = "sectores") -> Tuple[int, List[str]]:
    """Copia los polígonos de `origen` a la capa de subunidades, ya ordenados.

    Con `que` = «fundos» copia igual a esa capa: cambian los textos y no se
    tocan los campos de la capa, que no es de subunidades. `que` es también la
    clave que se compara: "sectores" (por omisión) es la capa de subunidades.

    El nombre sale de `campo_nombre` o se numera (S01, S02…) en el orden pedido;
    el orden, de `campo_orden` o de la posición. Un polígono de varias partes
    se parte en subunidades, una por parte, o se queda con la mayor. Devuelve
    (cuántas subunidades se crearon, mensajes).
    """
    from ..core import orden_sectores as orden_mod

    mensajes: List[str] = []
    # `que` se compara (== "sectores"); lo que se lee en los mensajes es esto
    nombre_que = "subunidades" if que == "sectores" else que
    fem = nombre_que.startswith("subunidad")
    los, o = ("las", "a") if fem else ("los", "o")
    if origen is None or destino is None:
        return 0, [f"Falta la capa de origen o la de {nombre_que}."]
    if que == "sectores":
        asegurar_campo_orden(destino)
    ct = transformacion(origen.crs(), destino.crs())
    elementos = origen.getSelectedFeatures() if solo_seleccion else origen.getFeatures()
    piezas, datos, sin_geometria, invalidas, multiples = [], {}, 0, 0, 0
    for f in elementos:
        g = f.geometry()
        if g is None or g.isEmpty():
            sin_geometria += 1
            continue
        g = QgsGeometry(g)
        if ct is not None:
            try:
                g.transform(ct)
            except Exception:  # noqa: BLE001
                invalidas += 1
                continue
        if not g.isGeosValid():
            g = g.makeValid()
            if g is None or g.isEmpty():
                invalidas += 1
                continue
        from .geometria_capa import partes_para

        partes = [q for p in _partes(g) if p.area() > 0 for q in partes_para(p, destino)]
        if len(partes) > 1:
            multiples += 1
            if not separar_partes:
                partes = [max(partes, key=lambda p: p.area())]
        nombre = _valor(f, campo_nombre)
        cultivo = _valor(f, campo_cultivo)
        valor = _valor(f, campo_orden)
        for k, parte in enumerate(partes):
            clave = (f.id(), k)
            sufijo = f"-{k + 1}" if len(partes) > 1 else ""
            datos[clave] = (parte, (str(nombre) + sufijo) if nombre is not None else "",
                            "" if cultivo is None else str(cultivo))
            piezas.append(pieza_de(clave, parte, valor))
    if not piezas:
        return 0, ["La capa de origen no tiene polígonos que copiar."
                   + (" ¿Hay alguno seleccionado?" if solo_seleccion else "")]
    claves = orden_mod.ordenar(piezas, modo, descendente, angulo, origen_xy)

    if reemplazar:
        viejos = [f.id() for f in destino.getFeatures()]
        if viejos:
            escritura(destino).deleteFeatures(viejos)
            mensajes.append(f"Se quitaron {los} {len(viejos)} {nombre_que} que había.")
        primero = 1
    else:
        ordenes = [o for o in (orden_de(f) for f in destino.getFeatures()) if o is not None]
        primero = (max(ordenes) + 1) if ordenes else destino.featureCount() + 1
    usados = set() if reemplazar else {str(f["id"]) for f in destino.getFeatures()}
    nombres = orden_mod.nombres(len(claves), prefijo or "S", primero)
    nuevos = []
    for k, clave in enumerate(claves):
        parte, nombre, cultivo = datos[clave]
        sid = nombres[k]
        while sid in usados:
            sid += "b"
        usados.add(sid)
        f = QgsFeature(destino.fields())
        f.setGeometry(parte)
        valores = {"id": sid, "nombre": nombre or sid, "cultivo": cultivo,
                   "area_ha": round(parte.area() / 10000.0, 4), "orden": primero + k,
                   "retiro_m": round(float(retiro), 2)}
        for campo, valor in valores.items():
            if destino.fields().indexOf(campo) >= 0:
                f[campo] = valor
        nuevos.append(f)
    ok, _ = escritura(destino).addFeatures(nuevos)
    if not ok:
        return 0, mensajes + [f"No se pudieron escribir {los} {nombre_que} en la capa."]
    destino.updateExtents()
    destino.triggerRepaint()
    area = sum(datos[c][0].area() for c in claves) / 10000.0
    mensajes.insert(0, f"{len(nuevos)} {nombre_que} copiad{o}s de «{origen.name()}»: {area:,.2f} ha, "
                       f"de {nuevos[0]['id']} a {nuevos[-1]['id']}.")
    if multiples:
        mensajes.append(
            f"{multiples} polígono(s) tenían varias partes: "
            + (f"cada parte va aparte ({nombre_que})." if separar_partes
               else "se copió la mayor de cada uno.")
        )
    if sin_geometria or invalidas:
        mensajes.append(f"{sin_geometria + invalidas} elemento(s) sin geometría válida se saltaron.")
    solapes = _contar_solapes(destino)
    if solapes:
        mensajes.append(
            f"{solapes} par(es) de {nombre_que} se superponen: un emisor en el solape sería "
            f"de dos. Revísel{o}s antes de dividir en subunidades o repartir turnos."
        )
    return len(nuevos), mensajes


def _contar_solapes(capa: QgsVectorLayer, minimo_m2: float = 1.0) -> int:
    elementos = [(f.id(), f.geometry()) for f in capa.getFeatures()
                 if f.geometry() is not None and not f.geometry().isEmpty()]
    indice = QgsSpatialIndex()
    for fid, g in elementos:
        f = QgsFeature(fid)
        f.setGeometry(g)
        indice.addFeature(f)
    por_fid = dict(elementos)
    pares = 0
    for fid, g in elementos:
        for otro in indice.intersects(g.boundingBox()):
            if otro <= fid:
                continue
            h = por_fid.get(otro)
            if h is not None and g.intersects(h):
                comun = g.intersection(h)
                if comun is not None and not comun.isEmpty() and comun.area() >= minimo_m2:
                    pares += 1
    return pares
