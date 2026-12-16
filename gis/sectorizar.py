"""Dividir un fundo en subunidades: recortar la rejilla contra el lindero y escribirla.

El reparto lo decide `core.sectorizar`, que no depende de QGIS y se prueba
aparte. Aquí se hace lo único que no se puede hacer sin QGIS, y que tampoco
tiene sentido reimplementar: **cortar cada celda contra el lindero con GEOS**.

Un fundo rara vez es un rectángulo. Tiene la mordida de una quebrada, un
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

from ..core.registro import silenciado

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ..core import sectorizar as nucleo
from . import sectores as sectores_mod
from .deshacer import escritura
from .geometria_capa import partes_para

#: Por debajo de esto, lo que deja el recorte no es una subunidad sino ruido de
#: coma flotante en un vértice compartido.
AREA_MINIMA = 1.0    # m2


@dataclass
class Calle:
    """Una calle ya recortada al fundo, lista para escribirse."""

    geometria: object
    tipo: str
    direccion: str
    ancho: float


@dataclass
class Resultado:
    ids: List[str] = field(default_factory=list)
    areas_ha: List[float] = field(default_factory=list)
    fundidos: int = 0
    #: subunidades que quedaron en varias piezas (un camino las partió) y se
    #: escribieron como S3a, S3b…
    partidos: int = 0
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
    punto. Eso no es una subunidad: escribirlo en una capa de polígonos daría un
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
            silenciado()
            return None


@dataclass
class Pieza:
    """Una subunidad calculada, todavía sin escribir: en el CRS de la capa."""

    etiqueta: str
    geometria: object
    area_ha: float
    #: turno escrito al partir (0.92.1); 0 = ninguno
    turno: int = 0


@dataclass
class Plan:
    """Lo que saldría del reparto: para la vista previa y para escribirlo."""

    piezas: List[Pieza] = field(default_factory=list)
    calles: List[Calle] = field(default_factory=list)
    area_calles_ha: float = 0.0
    fundidos: int = 0
    #: retales que no cupieron en ninguna vecina sin pasar del tope
    sueltos: int = 0
    partidos: int = 0
    celdas: int = 0
    #: subunidades más de RELACION_TIRA veces más largas que anchas
    tiras: int = 0
    #: "UTM 18S" si el reparto se hizo en UTM porque la capa no está en metros
    crs_calculo: str = ""
    #: subunidades que miden a lo largo de la línea más que el largo máximo
    largas: int = 0
    mensajes: List[str] = field(default_factory=list)
    ok: bool = False

    @property
    def subunidades(self) -> int:
        """Subunidades (una partida en a, b cuenta una vez)."""
        return len({p.etiqueta.rstrip("abcdefghijklmnopqrstuvwxyz") for p in self.piezas})

    def resumen(self) -> str:
        if not self.piezas:
            return ""
        # por subunidad: una partida en a, b suma sus piezas
        por = {}
        for p in self.piezas:
            base = p.etiqueta.rstrip("abcdefghijklmnopqrstuvwxyz")
            por[base] = por.get(base, 0.0) + p.area_ha
        areas = list(por.values())
        texto = (f"{self.subunidades} subunidades de {min(areas):.2f} a {max(areas):.2f} ha "
                 f"({sum(areas):.2f} ha sembradas)")
        if self.fundidos:
            texto += f", {self.fundidos} retal(es) fundido(s) con su vecino"
        if self.partidos:
            texto += (f", {self.partidos} subunidad(es) quedaron en varias piezas y se "
                      "escriben aparte (a, b…)")
        if self.calles:
            texto += f", {len(self.calles)} calle(s) que ocupan {self.area_calles_ha:.2f} ha"
        turnos = sorted({p.turno for p in self.piezas if p.turno})
        if turnos:
            por = {t: sum(p.area_ha for p in self.piezas if p.turno == t) for t in turnos}
            texto += (f"; {len(turnos)} turnos de {min(por.values()):.2f} a "
                      f"{max(por.values()):.2f} ha")
        return texto + "."


#: Relación de lados a partir de la cual una subunidad es una tira y se avisa.
RELACION_TIRA = 4.0

#: CRS cuyas distancias no son metros sobre el terreno aunque digan «metros»
#: (Web Mercator estira un 1 % a 8° de latitud y un 15 % a 30°).
CRS_ESTIRADOS = {"EPSG:3857", "EPSG:900913", "EPSG:3395", "EPSG:102100", "ESRI:102100"}


def _utm_para(crs, geometria):
    """(transformación capa→UTM, UTM→capa, nombre) si la capa no está en metros
    de verdad; None si ya lo está o no se puede saber (capas de prueba)."""
    try:
        from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                               QgsProject)

        if crs is None or not crs.isValid():
            return None
        if not crs.isGeographic() and crs.authid() not in CRS_ESTIRADOS:
            return None
        wgs = QgsCoordinateReferenceSystem("EPSG:4326")
        a_wgs = QgsCoordinateTransform(crs, wgs, QgsProject.instance())
        c = a_wgs.transform(geometria.centroid().asPoint())
        zona = int((c.x() + 180.0) // 6.0) + 1
        zona = max(1, min(60, zona))
        epsg = (32700 if c.y() < 0 else 32600) + zona
        utm = QgsCoordinateReferenceSystem(f"EPSG:{epsg}")
        if not utm.isValid():
            return None
        ida = QgsCoordinateTransform(crs, utm, QgsProject.instance())
        vuelta = QgsCoordinateTransform(utm, crs, QgsProject.instance())
        return ida, vuelta, f"UTM {zona}{'S' if c.y() < 0 else 'N'}"
    except Exception:  # noqa: BLE001  sin QGIS de verdad: se calcula en la capa
        return None


def _transformada(geometria, ct):
    if ct is None or geometria is None:
        return geometria
    g = QgsGeometry(geometria)
    g.transform(ct)
    return g


def _relacion(geometria) -> float:
    """Largo entre ancho del rectángulo mínimo orientado; 0 si no se puede medir."""
    try:
        caja = geometria.orientedMinimumBoundingBox()
        w, h = float(caja[3]), float(caja[4])
        return max(w, h) / min(w, h) if min(w, h) > 0 else 0.0
    except Exception:  # noqa: BLE001
        silenciado()
        return 0.0


def _partes_de(geometria) -> List:
    """Las partes poligonales de una geometría (una, si no es multiparte)."""
    try:
        if not geometria.isMultipart():
            return [geometria]
        return [QgsGeometry(g) for g in geometria.asGeometryCollection()
                if g is not None and not g.isEmpty() and g.area() >= AREA_MINIMA]
    except Exception:  # noqa: BLE001
        return [geometria]


def _area_local(geometria, origen, angulo):
    """area_local(u0, u1, v0, v1) de `construir_iguales` contra esta geometría."""
    def area(u0, u1, v0, v1):
        if u1 <= u0 or v1 <= v0:
            return 0.0
        esquinas = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        molde = QgsGeometry.fromPolygonXY(
            [[QgsPointXY(*nucleo.a_mapa(p, origen, angulo)) for p in esquinas]])
        try:
            trozo = geometria.intersection(molde)
            return trozo.area() if trozo is not None and not trozo.isEmpty() else 0.0
        except Exception:  # noqa: BLE001
            silenciado()
            return 0.0
    return area


def _centro(geometria) -> Tuple[float, float]:
    try:
        p = geometria.centroid().asPoint()
        return (p.x(), p.y())
    except Exception:  # noqa: BLE001  dobles sin centroide: el de los vértices
        pts = _vertices(geometria)
        return (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))


def _largo_u(geometria, origen, angulo) -> float:
    """Lo que mide la pieza a lo largo de la línea (por donde van los laterales)."""
    us = [nucleo.a_local(p, origen, angulo)[0] for p in _vertices(geometria)]
    return (max(us) - min(us)) if us else 0.0


def area_real_ha(geometria, crs) -> float:
    """Superficie sobre el elipsoide, en ha. Plana si no hay cómo (pruebas)."""
    if geometria is None:
        return 0.0
    try:
        from qgis.core import QgsDistanceArea, QgsProject

        if crs is None or not crs.isValid():
            raise ValueError
        medidor = QgsDistanceArea()
        medidor.setSourceCrs(crs, QgsProject.instance().transformContext())
        elipsoide = QgsProject.instance().ellipsoid()
        medidor.setEllipsoid(elipsoide if elipsoide and elipsoide != "NONE" else "EPSG:7030")
        valor = float(medidor.measureArea(geometria))
        if valor > 0:
            return valor / 10_000.0
    except Exception:  # noqa: BLE001
        silenciado()
        pass
    return geometria.area() / 10_000.0


def calcular(
    capa: QgsVectorLayer,
    feature: QgsFeature,
    linea: List[Tuple[float, float]],
    opciones: nucleo.Opciones,
    ct=None,
    carretera: Optional[List[Tuple[float, float]]] = None,
    ancho_carretera: float = 0.0,
    geometria: Optional[QgsGeometry] = None,
    lote: str = "",
    carreteras: Optional[List[List[Tuple[float, float]]]] = None,
    fuente: Optional[Tuple[float, float]] = None,
) -> Plan:
    """El reparto entero sin escribir nada: la vista previa y `sectorizar` lo usan.

    Si la capa está en grados o en Web Mercator, el reparto se hace en la zona
    UTM del fundo y las piezas vuelven al CRS de la capa: así la superficie, la
    separación y el ancho de las calles son metros de verdad. Hasta la 0.90.1 se
    medía en la capa, y en Web Mercator cada subunidad salía un 3 % mayor.
    """
    plan = Plan()
    problemas = opciones.problemas()
    if problemas:
        plan.mensajes.extend(problemas)
        return plan
    if capa is None or feature is None:
        plan.mensajes.append("No hay fundo que partir.")
        return plan
    if len(linea) < 2:
        plan.mensajes.append("La línea de referencia necesita dos puntos.")
        return plan

    lote_geom = geometria if geometria is not None else feature.geometry()
    if lote_geom is None or lote_geom.isEmpty():
        plan.mensajes.append("El fundo no tiene geometría.")
        return plan
    lote_geom = QgsGeometry(lote_geom)
    if not lote_geom.isGeosValid():
        arreglado = lote_geom.makeValid()
        if arreglado is None or arreglado.isEmpty():
            plan.mensajes.append("El lindero del fundo no es válido y no se pudo corregir.")
            return plan
        lote_geom = arreglado
        plan.mensajes.append("El lindero se cruzaba a sí mismo: se corrigió antes de partir.")

    # todo a la capa y, si la capa no está en metros, a UTM
    puntos = [sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in linea]
    # una o varias carreteras (0.92): cada una, una lista de vértices
    todas = [list(t) for t in (carreteras or []) if t and len(t) >= 2]
    if carretera and len(carretera) >= 2:
        todas.insert(0, list(carretera))
    trazas = [[sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in t] for t in todas]
    punto_fuente = (sectores_mod.transformar_punto(QgsPointXY(*fuente), ct)
                    if fuente is not None else None)
    crs_capa = getattr(capa, "crs", lambda: None)()
    utm = _utm_para(crs_capa, lote_geom)
    vuelta = None
    if utm is not None:
        ida, vuelta, nombre = utm
        lote_geom = _transformada(lote_geom, ida)
        puntos = [ida.transform(p) for p in puntos]
        trazas = [[ida.transform(p) for p in t] for t in trazas]
        punto_fuente = ida.transform(punto_fuente) if punto_fuente is not None else None
        plan.crs_calculo = nombre
        plan.mensajes.append(
            f"La capa no está en metros sobre el terreno ({crs_capa.authid()}): el reparto "
            f"se hizo en {nombre} y se pasó a la capa, así que superficies y distancias son "
            "las reales.")

    origen = (puntos[0].x(), puntos[0].y())
    angulo = nucleo.angulo_de(origen, (puntos[-1].x(), puntos[-1].y()))

    # La carretera se resta ANTES de la rejilla: así los sectores nacen ya sin
    # ella y a cada lado, en vez de salir partidos después. Si parte el lote en
    # dos, GEOS lo devuelve como dos partes y el recorte las respeta.
    lote_original = QgsGeometry(lote_geom)
    corredores = [c for c in (_corredor_de_traza([(p.x(), p.y()) for p in t], ancho_carretera,
                                                 None) for t in trazas) if c is not None]
    corredor = None
    if corredores:
        corredor = corredores[0] if len(corredores) == 1 else QgsGeometry.unaryUnion(corredores)
    if corredor is not None:
        try:
            recortado = lote_geom.difference(corredor)
        except Exception:  # noqa: BLE001
            recortado = None
        entero = _partes_poligonales(recortado)
        if entero is None:
            plan.mensajes.append("La carretera se come el fundo entero: revise el ancho o el trazo.")
            return plan
        lote_geom = entero

    anillo = _vertices(lote_geom)
    if len(anillo) < 3:
        plan.mensajes.append("No se pudo leer el contorno del fundo.")
        return plan

    #: contra qué se recorta cada celda y cada calle: el fundo entero, o la
    #: parte en la que nació cuando una carretera lo parte (0.93)
    recorte_de: Dict[nucleo.Celda, QgsGeometry] = {}
    recorte_calles: List[QgsGeometry] = []
    if opciones.iguales and opciones.criterio != nucleo.POR_SEPARACION:
        partes_lote = _partes_de(lote_geom)
        if len(partes_lote) <= 1:
            rejilla = nucleo.construir_iguales(anillo, origen, angulo, opciones,
                                               _area_local(lote_geom, origen, angulo),
                                               lote_geom.area())
        else:
            # Una carretera que cruza el fundo lo deja en varias partes. Con una
            # rejilla para todo, las subunidades caían a caballo de la carretera
            # y salían en dos piezas de 0.04 y 0.27 ha. Cada parte se reparte
            # aparte, con las subunidades que le tocan por su superficie.
            total = nucleo.cuantas_iguales(opciones, lote_geom.area())
            cuantas = nucleo.repartir_entre_partes(total, [g.area() for g in partes_lote])
            rejilla = nucleo.Rejilla()
            columna = 0
            for parte, n_parte in zip(partes_lote, cuantas):
                if n_parte <= 0:
                    continue
                sub = nucleo.construir_iguales(
                    _vertices(parte), origen, angulo,
                    replace(opciones, criterio=nucleo.POR_NUMERO, numero=n_parte),
                    _area_local(parte, origen, angulo), parte.area())
                rejilla.avisos.extend(sub.avisos)
                ancho = 1 + max((c[0] for c in sub.celdas), default=-1)
                for (i, j), esquinas in sub.celdas.items():
                    clave = (i + columna, j)
                    rejilla.celdas[clave] = esquinas
                    recorte_de[clave] = parte
                for calle in sub.calles:
                    rejilla.calles.append(calle)
                    recorte_calles.append(parte)
                columna += ancho
            if sum(cuantas) != total:
                rejilla.avisos.append(
                    f"La carretera deja {len(partes_lote)} partes: salen {sum(cuantas)} "
                    f"subunidades en vez de {total}, porque cada parte lleva al menos una.")
    else:
        rejilla = nucleo.construir(anillo, origen, angulo, opciones, area_lote=lote_geom.area())
    plan.mensajes.extend(rejilla.avisos)
    plan.celdas = len(rejilla.celdas)
    if not rejilla.celdas:
        return plan

    # 1. recortar todas las celdas y medir
    trozos: Dict[nucleo.Celda, QgsGeometry] = {}
    areas: Dict[nucleo.Celda, float] = {}
    for celda, esquinas in rejilla.celdas.items():
        molde = QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in esquinas]])
        try:
            trozo = _partes_poligonales(recorte_de.get(celda, lote_geom).intersection(molde))
        except Exception:  # noqa: BLE001 - una celda mala no tumba el reparto
            trozo = None
        if trozo is None:
            continue
        trozos[celda] = trozo
        areas[celda] = trozo.area()

    if not trozos:
        plan.mensajes.append(
            "Ninguna celda de la rejilla cae dentro del fundo. Compruebe que la "
            "línea de referencia esté dibujada sobre él."
        )
        return plan

    # 1b. las calles, recortadas al lote como los sectores
    calles_calc = []
    for k, calle in enumerate(rejilla.calles):
        molde = QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in calle.anillo]])
        contra = recorte_calles[k] if k < len(recorte_calles) else lote_geom
        try:
            trozo = _partes_poligonales(contra.intersection(molde))
        except Exception:  # noqa: BLE001
            trozo = None
        if trozo is not None:
            calles_calc.append(Calle(trozo, "rejilla", calle.direccion, calle.ancho))
    for un_corredor in corredores:
        try:
            dentro = _partes_poligonales(lote_original.intersection(un_corredor))
        except Exception:  # noqa: BLE001
            dentro = None
        if dentro is not None:
            calles_calc.append(Calle(dentro, "carretera", "trazada", ancho_carretera))
    # La UNIÓN y no la suma: dos calles que se cruzan comparten el cuadrado del
    # cruce, y sumarlas lo cuenta dos veces.
    if calles_calc:
        try:
            union = QgsGeometry.unaryUnion([c.geometria for c in calles_calc])
            plan.area_calles_ha = union.area() / 10_000.0
        except Exception:  # noqa: BLE001
            plan.area_calles_ha = sum(c.geometria.area() for c in calles_calc) / 10_000.0
        plan.calles = [Calle(_transformada(c.geometria, vuelta), c.tipo, c.direccion, c.ancho)
                       for c in calles_calc]

    # 2. decidir los retales, con todo medido
    fusion = nucleo.plan_de_fusion(areas, opciones.fraccion_retal, opciones.tope_fusion)
    grupos = nucleo.agrupar(areas, fusion)
    plan.fundidos = len(fusion)
    sueltos = nucleo.retales_sueltos(areas, fusion, opciones.fraccion_retal)
    plan.sueltos = len(sueltos)
    if sueltos:
        plan.mensajes.append(
            f"{len(sueltos)} retal(es) no se fundieron: la vecina pasaría de la subunidad "
            f"entera más un {opciones.tope_fusion * 100:.0f} %. Quedan como subunidades "
            "pequeñas; súbale el tope, júntelos a mano o pruebe «superficies iguales».")

    # 3. unir, en orden de lectura para que S1 caiga siempre igual
    prefijo = opciones.prefijo or (f"{lote}-S" if lote
                                   else sectores_mod.siguiente_id(capa)[0])
    unidos: Dict[nucleo.Celda, QgsGeometry] = {}
    for clave, miembros in grupos.items():
        piezas = [trozos[c] for c in miembros if c in trozos]
        if not piezas:
            continue
        unido = piezas[0] if len(piezas) == 1 else QgsGeometry.unaryUnion(piezas)
        unido = _partes_poligonales(unido)
        if unido is not None:
            unidos[clave] = unido
    orden = nucleo.orden_de_lectura(list(unidos))
    if opciones.numeracion == "fuente":
        if punto_fuente is None:
            plan.mensajes.append(
                "No hay fuente en la red (reservorio, tanque o bombeo): se numera por filas.")
        else:
            centros = {}
            for clave, g in unidos.items():
                c = _centro(g)
                centros[clave] = nucleo.a_local(c, origen, angulo)
            orden = nucleo.orden_desde_fuente(
                list(unidos), centros,
                nucleo.a_local((punto_fuente.x(), punto_fuente.y()), origen, angulo))
    total_sub = len(orden)
    numero = 0
    for clave in orden:
        unido = unidos[clave]
        if _relacion(unido) > RELACION_TIRA:
            plan.tiras += 1
        if opciones.largo_max_u > 0 and _largo_u(unido, origen, angulo) > opciones.largo_max_u * 1.02:
            plan.largas += 1
        # la capa de sectores es de polígonos simples y 2D: un sector que un
        # camino partió en dos se escribe como dos (S3a, S3b), y sin Z
        partes = partes_para(_transformada(unido, vuelta), capa)
        if not partes:
            continue
        numero += 1
        if len(partes) > 1:
            plan.partidos += 1
        for k, parte in enumerate(partes):
            etiqueta = f"{prefijo}{numero}" + (chr(97 + k) if len(partes) > 1 else "")
            if vuelta is not None:
                area = area_real_ha(parte, crs_capa)
            else:
                area = parte.area() / 10_000.0
            turno = (nucleo.turno_de(numero - 1, total_sub, opciones.turnos, opciones.modo_turnos)
                     if opciones.turnos else 0)
            plan.piezas.append(Pieza(etiqueta, parte, round(area, 4), turno))
    if opciones.turnos and numero and numero % min(opciones.turnos, numero):
        plan.mensajes.append(
            f"{numero} subunidades no se reparten igual en {opciones.turnos} turnos: unos "
            "turnos llevan una subunidad más. Pida un múltiplo de los turnos.")
    if plan.largas:
        plan.mensajes.append(
            f"{plan.largas} subunidad(es) miden más de {opciones.largo_max_u:.0f} m a lo largo "
            "de la línea: sus laterales pasarían del largo máximo. Pida más subunidades o "
            "use la rejilla.")
    if plan.tiras:
        plan.mensajes.append(
            f"{plan.tiras} subunidad(es) salen más de {RELACION_TIRA:g} veces más largas que "
            "anchas: son tiras. Pruebe la rejilla en vez de franjas, u otro número.")
    if not plan.piezas:
        plan.mensajes.append("El reparto no dejó ninguna subunidad con superficie.")
        return plan
    plan.ok = True
    return plan


def sectorizar(
    capa: QgsVectorLayer,
    feature: QgsFeature,
    linea: List[Tuple[float, float]],
    opciones: nucleo.Opciones,
    ct=None,
    borrar_original: bool = True,
    carretera: Optional[List[Tuple[float, float]]] = None,
    ancho_carretera: float = 0.0,
    geometria: Optional[QgsGeometry] = None,
    lote: str = "",
    reemplazar: Sequence[int] = (),
    carreteras: Optional[List[List[Tuple[float, float]]]] = None,
    fuente: Optional[Tuple[float, float]] = None,
) -> Resultado:
    """Parte el fundo de `feature` y escribe las subunidades en la misma capa.

    `linea` son los dos puntos de la línea de referencia, y `ct` los lleva del
    CRS en que vienen al de la capa de subunidades.

    Con la capa de fundos, `feature` es el fundo (de otra capa), `geometria` su
    polígono ya en el CRS de las subunidades, `lote` su nombre, que se escribe en
    cada subunidad, y `reemplazar` las subunidades que ese fundo ya tenía, que se
    quitan cuando las nuevas están escritas. El fundo no se borra nunca.
    """
    res = Resultado()
    if lote:
        borrar_original = False
    plan = calcular(capa, feature, linea, opciones, ct=ct, carretera=carretera,
                    ancho_carretera=ancho_carretera, geometria=geometria, lote=lote,
                    carreteras=carreteras, fuente=fuente)
    res.mensajes.extend(plan.mensajes)
    res.celdas, res.fundidos, res.partidos = plan.celdas, plan.fundidos, plan.partidos
    res.calles, res.area_calles_ha = plan.calles, plan.area_calles_ha
    if not plan.ok:
        return res

    if opciones.turnos and capa.fields().indexOf("turno") < 0:
        res.mensajes.append(
            "La capa de subunidades no tiene el campo «turno»: los turnos no se escribieron. "
            "Repártalos con «Turnos de riego».")
    cultivo = _texto(feature, "cultivo")
    retiro = sectores_mod.retiro_de(feature, 0.0)
    nuevos: List[QgsFeature] = []
    for pieza in plan.piezas:
        f = QgsFeature(capa.fields())
        f.setGeometry(pieza.geometria)
        valores = {
            "id": pieza.etiqueta,
            "nombre": pieza.etiqueta,
            "cultivo": cultivo,
            "retiro_m": round(float(retiro), 2),
            "area_ha": pieza.area_ha,
            "lote": lote,
        }
        if pieza.turno:
            valores["turno"] = f"T{pieza.turno}"
        for clave_campo, valor in valores.items():
            if capa.fields().indexOf(clave_campo) >= 0:
                f[clave_campo] = valor
        nuevos.append(f)

    ok, _ = escritura(capa).addFeatures(nuevos)
    if not ok:
        res.mensajes.append("No se pudieron escribir las subunidades en la capa.")
        return res
    res.ids = [p.etiqueta for p in plan.piezas]
    res.areas_ha = [p.area_ha for p in plan.piezas]
    res.ok = True
    if reemplazar:
        try:
            escritura(capa).deleteFeatures(list(reemplazar))
            res.mensajes.append(
                f"Se quitaron las {len(reemplazar)} subunidades que tenía el fundo {lote}.")
        except (AttributeError, RuntimeError):
            res.mensajes.append(
                "Las subunidades nuevas se crearon, pero las anteriores del fundo no se "
                "pudieron quitar: quedan superpuestas. Bórrelas a mano.")

    if borrar_original:
        try:
            escritura(capa).deleteFeatures([feature.id()])
        except (AttributeError, RuntimeError):
            res.mensajes.append(
                "Las subunidades se crearon, pero el fundo original no se pudo borrar: "
                "quedan superpuestos. Bórrelo a mano."
            )
    capa.updateExtents()
    capa.triggerRepaint()
    res.mensajes.insert(0, plan.resumen())
    return res


def escribir_calles(capa_calles, calles: List[Calle], lote: str = "") -> Tuple[int, List[str]]:
    """Guarda las calles en su capa. Devuelve (cuántas, mensajes)."""
    if capa_calles is None or not calles:
        return 0, []
    nuevos = []
    for i, calle in enumerate(calles, start=1):
        partes = partes_para(calle.geometria, capa_calles)
        for k, parte in enumerate(partes):
            f = QgsFeature(capa_calles.fields())
            f.setGeometry(parte)
            area = parte.area()
            valores = {
                "id": f"C{i}" + (chr(97 + k) if len(partes) > 1 else ""),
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
