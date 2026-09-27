"""Sectorizar un lote: recortar la rejilla contra el lindero y escribirla.

El reparto lo decide `core.sectorizar`, que no depende de QGIS y se prueba
aparte. Aquí se hace lo único que no se puede hacer sin QGIS, y que tampoco
tiene sentido reimplementar: **cortar cada celda contra el lindero con GEOS**.

Un lote de riego rara vez es un rectángulo. Tiene la mordida de una quebrada, un
camino que lo atraviesa, a veces un hueco. Un recorte escrito a mano —Sutherland
y Hodgman, que es lo que uno escribiría— funciona con polígonos convexos y
devuelve figuras con puentes en los cóncavos, sin avisar. `QgsGeometry`
intersecta bien los cóncavos, los huecos y las partes múltiples, así que el
trabajo se le deja a él.

El orden importa y es este: recortar todas las celdas, medir lo que quedó,
decidir qué retales se funden —eso vuelve al núcleo— y solo entonces unir y
escribir. Decidir mientras se recorta daría un reparto distinto según el orden
en que salieran las celdas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ..core import sectorizar as nucleo
from . import sectores as sectores_mod
from .deshacer import escritura

#: Por debajo de esto, lo que deja el recorte no es un sector sino ruido de
#: coma flotante en un vértice compartido.
AREA_MINIMA = 1.0    # m2


@dataclass
class Calle:
    """Una calle ya recortada al lote, lista para escribirse."""

    geometria: object
    tipo: str
    direccion: str
    ancho: float


@dataclass
class Resultado:
    ids: List[str] = field(default_factory=list)
    areas_ha: List[float] = field(default_factory=list)
    fundidos: int = 0
    celdas: int = 0
    calles: List[Calle] = field(default_factory=list)
    area_calles_ha: float = 0.0
    mensajes: List[str] = field(default_factory=list)
    ok: bool = False

    @property
    def cuantos(self) -> int:
        return len(self.ids)


def _partes_poligonales(geometria: QgsGeometry) -> Optional[QgsGeometry]:
    """Lo que quede del recorte, si es superficie; None si es una línea o nada.

    Cortar una celda justo por el borde del lote deja a veces un segmento o un
    punto. Eso no es un sector: escribirlo en una capa de polígonos daría un
    registro con geometría inválida que estropea todo lo que venga después.
    """
    if geometria is None or geometria.isEmpty():
        return None
    try:
        if geometria.type() != 2:          # 2 = superficie, en QGIS 3 y en 4
            trozos = [
                QgsGeometry(g) for g in geometria.asGeometryCollection()
                if g is not None and not g.isEmpty() and g.type() == 2
            ]
            if not trozos:
                return None
            geometria = QgsGeometry.unaryUnion(trozos)
    except (AttributeError, RuntimeError, TypeError):
        return None
    if geometria is None or geometria.isEmpty() or geometria.area() < AREA_MINIMA:
        return None
    return geometria


def _vertices(geometria: QgsGeometry) -> List[Tuple[float, float]]:
    """Los vértices del contorno de TODAS las partes, para medir el marco.

    De todas y no de la mayor: en cuanto una carretera parte el lote en dos, la
    geometría pasa a ser multiparte, y quedarse con la parte mayor dejaba el
    marco cubriendo media finca. La otra media no recibía ni una celda y se
    perdía sin un solo aviso: los sectores salían bien, solo que faltaba la
    mitad. Un lote con dos cuerpos separados por una quebrada tenía el mismo
    problema desde el principio.
    """
    try:
        partes = geometria.asMultiPolygon() if geometria.isMultipart() else [geometria.asPolygon()]
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return []
    puntos: List[Tuple[float, float]] = []
    for anillos in partes:
        if anillos:
            puntos.extend((p.x(), p.y()) for p in anillos[0])
    return puntos


def _corredor_de_traza(traza, ancho: float, ct=None):
    """El polígono de una carretera: su traza engordada media anchura a cada lado.

    `buffer` con juntas planas y no redondeadas: una carretera no tiene los
    extremos en semicírculo, y en un cruce las esquinas redondeadas dejan
    triangulitos de sector entre dos calles que no existen en el campo.
    """
    if traza is None or len(traza) < 2 or ancho <= 0:
        return None
    puntos = [sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in traza]
    linea = QgsGeometry.fromPolylineXY(puntos)
    if linea is None or linea.isEmpty():
        return None
    try:
        # 2 = extremo plano, 2 = junta a inglete; los números son los de QGIS
        return linea.buffer(ancho / 2.0, 8, 2, 2, 2.0)
    except (AttributeError, RuntimeError, TypeError):
        try:
            return linea.buffer(ancho / 2.0, 8)
        except Exception:  # noqa: BLE001
            return None


def sectorizar(
    capa: QgsVectorLayer,
    feature: QgsFeature,
    linea: List[Tuple[float, float]],
    opciones: nucleo.Opciones,
    ct=None,
    borrar_original: bool = True,
    carretera: Optional[List[Tuple[float, float]]] = None,
    ancho_carretera: float = 0.0,
) -> Resultado:
    """Parte el lote de `feature` y escribe los sectores en la misma capa.

    `linea` son los dos puntos de la línea de referencia, y `ct` los lleva del
    CRS en que vienen al de la capa de sectores.
    """
    res = Resultado()
    problemas = opciones.problemas()
    if problemas:
        res.mensajes.extend(problemas)
        return res
    if capa is None or feature is None:
        res.mensajes.append("No hay lote que partir.")
        return res
    if len(linea) < 2:
        res.mensajes.append("La línea de referencia necesita dos puntos.")
        return res

    lote = feature.geometry()
    if lote is None or lote.isEmpty():
        res.mensajes.append("El lote no tiene geometría.")
        return res
    lote = QgsGeometry(lote)
    if not lote.isGeosValid():
        arreglado = lote.makeValid()
        if arreglado is None or arreglado.isEmpty():
            res.mensajes.append("El lindero del lote no es válido y no se pudo corregir.")
            return res
        lote = arreglado
        res.mensajes.append("El lindero se cruzaba a sí mismo: se corrigió antes de partir.")

    puntos = [sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in linea]
    origen = (puntos[0].x(), puntos[0].y())
    angulo = nucleo.angulo_de(origen, (puntos[-1].x(), puntos[-1].y()))

    # La carretera se resta ANTES de la rejilla: así los sectores nacen ya sin
    # ella y a cada lado, en vez de salir partidos después. Si parte el lote en
    # dos, GEOS lo devuelve como dos partes y el recorte las respeta.
    _lote_original = QgsGeometry(lote)
    corredor_carretera = _corredor_de_traza(carretera, ancho_carretera, ct)
    if corredor_carretera is not None:
        try:
            recortado = lote.difference(corredor_carretera)
        except Exception:  # noqa: BLE001
            recortado = None
        entero = _partes_poligonales(recortado)
        if entero is None:
            res.mensajes.append(
                "La carretera se come el lote entero: revise el ancho o el trazo."
            )
            return res
        lote = entero

    anillo = _vertices(lote)
    if len(anillo) < 3:
        res.mensajes.append("No se pudo leer el contorno del lote.")
        return res

    rejilla = nucleo.construir(anillo, origen, angulo, opciones, area_lote=lote.area())
    res.mensajes.extend(rejilla.avisos)
    res.celdas = len(rejilla.celdas)
    if not rejilla.celdas:
        return res

    # 1. recortar todas las celdas y medir
    trozos: Dict[nucleo.Celda, QgsGeometry] = {}
    areas: Dict[nucleo.Celda, float] = {}
    for celda, esquinas in rejilla.celdas.items():
        molde = QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in esquinas]])
        try:
            trozo = _partes_poligonales(lote.intersection(molde))
        except Exception:  # noqa: BLE001 - una celda mala no tumba el reparto
            trozo = None
        if trozo is None:
            continue
        trozos[celda] = trozo
        areas[celda] = trozo.area()

    if not trozos:
        res.mensajes.append(
            "Ninguna celda de la rejilla cae dentro del lote. Compruebe que la "
            "línea de referencia esté dibujada sobre él."
        )
        return res

    # 1b. las calles, recortadas al lote como los sectores
    for calle in rejilla.calles:
        molde = QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in calle.anillo]])
        try:
            trozo = _partes_poligonales(lote.intersection(molde))
        except Exception:  # noqa: BLE001
            trozo = None
        if trozo is None:
            continue
        res.calles.append(
            Calle(trozo, "rejilla", calle.direccion, calle.ancho)
        )
    if corredor_carretera is not None:
        try:
            dentro = _partes_poligonales(_lote_original.intersection(corredor_carretera))
        except Exception:  # noqa: BLE001
            dentro = None
        if dentro is not None:
            res.calles.append(Calle(dentro, "carretera", "trazada", ancho_carretera))
    # La UNIÓN y no la suma: dos calles que se cruzan comparten el cuadrado del
    # cruce, y sumarlas lo cuenta dos veces —con cuatro cruces de 8 m eran 256 m²
    # de más—. Cada calle se guarda entera, con su cruce incluido, porque como
    # objeto es lo que es; el total es la unión, que es lo que se afirma y lo
    # que deja de sembrarse.
    if res.calles:
        try:
            union = QgsGeometry.unaryUnion([c.geometria for c in res.calles])
            res.area_calles_ha = union.area() / 10_000.0
        except Exception:  # noqa: BLE001
            res.area_calles_ha = sum(c.geometria.area() for c in res.calles) / 10_000.0

    # 2. decidir los retales, con todo medido
    plan = nucleo.plan_de_fusion(areas, opciones.fraccion_retal)
    grupos = nucleo.agrupar(areas, plan)
    res.fundidos = len(plan)

    # 3. unir y escribir, en orden de lectura para que S1 caiga siempre igual
    cultivo = _texto(feature, "cultivo")
    retiro = sectores_mod.retiro_de(feature, 0.0)
    prefijo = opciones.prefijo or sectores_mod.siguiente_id(capa)[0]
    nuevos: List[QgsFeature] = []
    etiquetas: List[str] = []
    numero = 0
    for clave in nucleo.orden_de_lectura(list(grupos)):
        piezas = [trozos[c] for c in grupos[clave] if c in trozos]
        if not piezas:
            continue
        unido = piezas[0] if len(piezas) == 1 else QgsGeometry.unaryUnion(piezas)
        unido = _partes_poligonales(unido)
        if unido is None:
            continue
        numero += 1
        etiqueta = f"{prefijo}{numero}"
        f = QgsFeature(capa.fields())
        f.setGeometry(unido)
        valores = {
            "id": etiqueta,
            "nombre": etiqueta,
            "cultivo": cultivo,
            "retiro_m": round(float(retiro), 2),
            "area_ha": round(unido.area() / 10_000.0, 4),
        }
        for clave_campo, valor in valores.items():
            if capa.fields().indexOf(clave_campo) >= 0:
                f[clave_campo] = valor
        nuevos.append(f)
        etiquetas.append(etiqueta)
        res.areas_ha.append(valores["area_ha"])

    if not nuevos:
        res.mensajes.append("El reparto no dejó ningún sector con superficie.")
        return res

    ok, _ = escritura(capa).addFeatures(nuevos)
    if not ok:
        res.mensajes.append("No se pudieron escribir los sectores en la capa.")
        return res
    res.ids = etiquetas
    res.ok = True

    if borrar_original:
        try:
            escritura(capa).deleteFeatures([feature.id()])
        except (AttributeError, RuntimeError):
            res.mensajes.append(
                "Los sectores se crearon, pero el lote original no se pudo borrar: "
                "quedan superpuestos. Bórrelo a mano."
            )
    capa.updateExtents()
    capa.triggerRepaint()

    menor, mayor = min(res.areas_ha), max(res.areas_ha)
    detalle = f", {res.fundidos} retal(es) fundido(s) con su vecino" if res.fundidos else ""
    if res.calles:
        detalle += (
            f", {len(res.calles)} calle(s) que ocupan {res.area_calles_ha:.2f} ha"
        )
    res.mensajes.insert(
        0,
        f"{len(res.ids)} sectores de {menor:.2f} a {mayor:.2f} ha "
        f"({sum(res.areas_ha):.2f} ha sembradas){detalle}.",
    )
    return res


def escribir_calles(capa_calles, calles: List[Calle], lote: str = "") -> Tuple[int, List[str]]:
    """Guarda las calles en su capa. Devuelve (cuántas, mensajes)."""
    if capa_calles is None or not calles:
        return 0, []
    nuevos = []
    for i, calle in enumerate(calles, start=1):
        f = QgsFeature(capa_calles.fields())
        f.setGeometry(calle.geometria)
        area = calle.geometria.area()
        valores = {
            "id": f"C{i}",
            "tipo": calle.tipo,
            "direccion": calle.direccion,
            "ancho_m": round(float(calle.ancho), 2),
            # largo medio: superficie entre ancho. En una calle recortada por el
            # lindero no hay un «largo» geométrico único, y este es el que sirve
            # para el metrado, que es para lo que se mide.
            "largo_m": round(area / calle.ancho, 2) if calle.ancho > 0 else 0.0,
            "area_ha": round(area / 10_000.0, 4),
            "lote": lote,
        }
        for clave, valor in valores.items():
            if capa_calles.fields().indexOf(clave) >= 0:
                f[clave] = valor
        nuevos.append(f)
    ok, _ = escritura(capa_calles).addFeatures(nuevos)
    if not ok:
        return 0, ["No se pudieron escribir las calles en su capa."]
    capa_calles.updateExtents()
    capa_calles.triggerRepaint()
    return len(nuevos), []


def _texto(feature: QgsFeature, campo: str) -> str:
    try:
        v = feature[campo]
    except (KeyError, IndexError):
        return ""
    return "" if v is None else str(v)
