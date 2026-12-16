"""Turnos de riego: puente entre la capa de subunidades y `core.turnos`.

Aquí se hacen las tres cosas que necesitan QGIS y que el núcleo no puede
hacer: averiguar **qué emisor cae en qué subunidad** (punto en polígono, con los
dos sistemas de coordenadas que puede haber en juego), **escribir el turno**
en la capa y **pintarla por turnos**.

Del reparto y del recorte de la red no hay nada aquí: eso es `core.turnos`, y
se prueba sin abrir QGIS.
"""

from __future__ import annotations

from ..core.registro import silenciado

from typing import Dict, List, Optional, Tuple

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core import turnos as nucleo
from . import sectores as sectores_mod
from .deshacer import escritura

CAMPO_TURNO = "turno"

#: Doce colores bien separados en tono. Con más de doce turnos se repiten, que
#: es mejor que doce grises indistinguibles.
#: los de la presentación por turnos: un turno tiene el mismo color en todas partes
from ..core.presentacion import COLORES_TURNO  # noqa: E402


# ---------------------------------------------------------------------------
# Qué emisor cae en qué subunidad
# ---------------------------------------------------------------------------


def _poligonos(capa: QgsVectorLayer, crs_destino) -> List[Tuple[str, QgsFeature, QgsGeometry]]:
    """(id de subunidad, feature, geometría ya en el CRS de la red)."""
    ct = sectores_mod.transformacion(capa.crs(), crs_destino)
    salida = []
    for f in capa.getFeatures():
        geom = f.geometry()
        if geom is None or geom.isEmpty():
            continue
        if ct is not None:
            geom = QgsGeometry(geom)
            try:
                geom.transform(ct)
            except Exception:  # noqa: BLE001
                geom = f.geometry()
        salida.append((_id_de(f), f, geom))
    return salida


def _id_de(f: QgsFeature) -> str:
    """El id de la subunidad. Si la capa no lo trae, el fid: sirve igual de clave."""
    nombres = sectores_mod.nombres_campos(f)
    if "id" in nombres:
        valor = f["id"]
        if valor not in (None, ""):
            return str(valor)
    return f"fid{f.id()}"


def sector_de_nodo(
    red, capa_sectores: QgsVectorLayer, crs_red
) -> Tuple[Dict[str, str], List[str]]:
    """nodo de consumo -> subunidad que lo contiene, y los que no caen en ninguna.

    Se busca con índice espacial y luego se comprueba de verdad con
    `contains`: el índice solo descarta por rectángulo envolvente, y una subunidad
    en forma de L «contiene» en su rectángulo media parcela del vecino.

    Los nodos que quedan fuera de todo polígono no son un error —puede haber
    emisores sueltos a propósito— pero sí una advertencia, porque riegan en
    todos los turnos.
    """
    if capa_sectores is None:
        return {}, []
    poligonos = _poligonos(capa_sectores, crs_red)
    if not poligonos:
        return {}, []

    indice = QgsSpatialIndex()
    por_fid: Dict[int, Tuple[str, QgsGeometry]] = {}
    for i, (sid, feature, geom) in enumerate(poligonos):
        temp = QgsFeature()
        temp.setId(i)
        temp.setGeometry(geom)
        indice.addFeature(temp)
        por_fid[i] = (sid, geom)

    mapa: Dict[str, str] = {}
    fuera: List[str] = []
    for nodo in red.nodos.values():
        if not nodo.es_consumo:
            continue
        punto = QgsPointXY(nodo.x, nodo.y)
        geom_punto = QgsGeometry.fromPointXY(punto)
        elegido = None
        for fid in indice.intersects(geom_punto.boundingBox()):
            sid, geom = por_fid[fid]
            try:
                dentro = geom.contains(geom_punto)
            except Exception:  # noqa: BLE001
                dentro = False
            if dentro:
                elegido = sid
                break
        if elegido is None:
            fuera.append(nodo.id)
        else:
            mapa[nodo.id] = elegido
    return mapa, sorted(fuera)


def leer_sectores(
    capa_sectores: QgsVectorLayer,
    red,
    crs_red,
    tiempo_h: float = 0.0,
    capa_lotes: Optional[QgsVectorLayer] = None,
) -> Tuple[List[nucleo.SectorRiego], Dict[str, str], List[str]]:
    """Las subunidades de la capa, ya con su caudal y sus emisores dentro.

    El caudal de la subunidad es la suma de los caudales nominales de los consumos
    que caen dentro: es el que pide mientras riega, y el que hay que meter en
    el turno.
    """
    if capa_sectores is None:
        return [], {}, []
    mapa, fuera = sector_de_nodo(red, capa_sectores, crs_red)

    caudal: Dict[str, float] = {}
    emisores: Dict[str, List[str]] = {}
    for nid, sid in mapa.items():
        nodo = red.nodos.get(nid)
        if nodo is None:
            continue
        caudal[sid] = caudal.get(sid, 0.0) + nodo.caudal_nominal_m3s * 1000.0
        emisores.setdefault(sid, []).append(nid)

    from . import lotes as lotes_mod

    # el fundo de cada subunidad: su campo y, si está vacío, dónde cae
    lote_de = lotes_mod.lotes_de_sectores(capa_sectores, capa_lotes)
    salida = []
    claves = {}
    for f in capa_sectores.getFeatures():
        sid = _id_de(f)
        nombres = sectores_mod.nombres_campos(f)
        area = 0.0
        if "area_ha" in nombres and f["area_ha"] not in (None, ""):
            try:
                area = float(f["area_ha"])
            except (TypeError, ValueError):
                area = 0.0
        if area <= 0:
            geom = f.geometry()
            if geom is not None and not geom.isEmpty():
                area = geom.area() / 10000.0
        salida.append(
            nucleo.SectorRiego(
                id=sid,
                nombre=sectores_mod.etiqueta_de(f),
                area_ha=area,
                caudal_ls=caudal.get(sid, 0.0),
                tiempo_h=float(tiempo_h),
                emisores=sorted(emisores.get(sid, [])),
                turno=_turno_de(f),
                orden=sectores_mod.orden_de(f) or 0,
                lote=lote_de.get(f.id(), ""),
            )
        )
        claves[sid] = sectores_mod.clave_de_orden(f)
    # en el orden de la capa (campo `orden`, luego S2 antes que S10)
    salida.sort(key=lambda s: claves[s.id])
    return salida, mapa, fuera


def leer_subunidades(
    red,
    capa_sectores: Optional[QgsVectorLayer],
    crs_red,
    tiempo_h: float = 0.0,
    capa_lotes: Optional[QgsVectorLayer] = None,
    formas: Optional[Dict[str, QgsGeometry]] = None,
) -> Tuple[List[nucleo.SectorRiego], Dict[str, str], List[str]]:
    """El área que riega cada portalateral, como unidad de turno, con su
    subunidad y su fundo.

    Con `formas` (los polígonos de `subunidades_capa.poligonos`) el área es la
    del polígono; sin ellas, la parte de la subunidad que le toca por emisores.

    Cada una es un portalateral con sus laterales que cuelga de una misma
    entrada: es lo que se abre o se cierra con su válvula, así que un turno
    puede juntar portalaterales de una o más subunidades. Su subunidad es la
    de la mayoría de sus emisores; su superficie, la parte de la subunidad que
    le toca por número de emisores. Se llaman como su subunidad seguida de 1, 2…
    """
    from collections import Counter

    from ..core import subunidades as sub_mod
    from . import lotes as lotes_mod

    mapa_sector: Dict[str, str] = {}
    info: Dict[str, dict] = {}
    if capa_sectores is not None:
        mapa_sector, _fuera = sector_de_nodo(red, capa_sectores, crs_red)
        lote_de = lotes_mod.lotes_de_sectores(capa_sectores, capa_lotes)
        for f in capa_sectores.getFeatures():
            sid = _id_de(f)
            area = 0.0
            if "area_ha" in sectores_mod.nombres_campos(f) and f["area_ha"] not in (None, ""):
                try:
                    area = float(f["area_ha"])
                except (TypeError, ValueError):
                    area = 0.0
            geo = 0.0
            if f.geometry() is not None and not f.geometry().isEmpty():
                geo = f.geometry().area() / 10000.0
            if area <= 0:
                area = geo
            if sid in info:
                # varias piezas con el mismo id (un sector partido en QGIS copia
                # los atributos, area_ha incluida): un sector con el área de todas
                geo += info[sid]["geo"]
                area = geo
            info[sid] = {"nombre": sectores_mod.etiqueta_de(f), "area": area, "geo": geo,
                         "lote": lote_de.get(f.id(), ""),
                         "clave": sectores_mod.clave_de_orden(f)}
    consumos_del_sector = Counter(mapa_sector.values())

    grupos: Dict[str, List[Tuple[object, List[str]]]] = {}
    for su in sub_mod.identificar(red):
        consumos = [n for n in su.nodos if red.nodos[n].es_consumo]
        if not consumos:
            continue
        votos = Counter(mapa_sector[n] for n in consumos if n in mapa_sector)
        sid = votos.most_common(1)[0][0] if votos else ""
        grupos.setdefault(sid, []).append((su, consumos))

    salida: List[nucleo.SectorRiego] = []
    mapa: Dict[str, str] = {}
    orden_sectores = sorted(grupos, key=lambda sid: (sid == "", info.get(sid, {}).get(
        "clave", (0, sid)) if sid else (), sid))
    for i, sid in enumerate(orden_sectores):
        datos = info.get(sid, {})
        nombre_sector = datos.get("nombre", sid)
        lista = sorted(grupos[sid], key=lambda par: sub_mod._clave_natural(par[0].cabecera))
        for k, (su, consumos) in enumerate(lista, start=1):
            for n in consumos:
                mapa[n] = su.id
            en_sector = sum(1 for n in consumos if mapa_sector.get(n) == sid)
            total = consumos_del_sector.get(sid, 0)
            area = datos.get("area", 0.0) * en_sector / total if sid and total else 0.0
            if formas and su.id in formas:
                area = formas[su.id].area() / 10000.0
            caudal = sum(red.nodos[n].caudal_nominal_m3s for n in consumos) * 1000.0
            salida.append(nucleo.SectorRiego(
                id=su.id,
                # sin polígono de subunidad, el nombre de la válvula: «S21-V41»,
                # no el id interno «SU-N2399»
                nombre=f"{nombre_sector}-{k}" if sid else sub_mod.nombre(su),
                area_ha=area,
                caudal_ls=caudal,
                tiempo_h=float(tiempo_h),
                emisores=sorted(consumos),
                orden=(i + 1) * 1000 + k,
                lote=datos.get("lote", ""),
                sector=nombre_sector if sid else "",
            ))
    fuera = sorted(n.id for n in red.nodos.values() if n.es_consumo and n.id not in mapa)
    return salida, mapa, fuera


def leer_turnos_de_unidades(unidades: List[nucleo.SectorRiego],
                            capa_subunidades: Optional[QgsVectorLayer],
                            capa_sectores: Optional[QgsVectorLayer] = None) -> int:
    """Pone en cada portalateral (`unidades` de `leer_subunidades`) el turno que
    tenga en la capa, por si se editó a mano en QGIS. Devuelve cuántas lo tienen.

    Primero el campo «turno» de «Área regada por portalateral» (por su id); si
    no está ahí, el de su subunidad de riego cuando es uno solo («T2»): una
    subunidad con «T1, T3» tiene portalaterales en dos turnos y no se sabe cuál
    va en cuál.
    """
    de_capa: Dict[str, int] = {}
    if capa_subunidades is not None:
        try:
            for f in capa_subunidades.getFeatures():
                if "id" not in sectores_mod.nombres_campos(f):
                    continue
                n = _turno_de(f)
                if n > 0:
                    de_capa[str(f["id"])] = n
        except (KeyError, RuntimeError):
            pass
    de_sector: Dict[str, int] = {}
    if capa_sectores is not None:
        try:
            for f in capa_sectores.getFeatures():
                if CAMPO_TURNO not in sectores_mod.nombres_campos(f):
                    continue
                valor = str(f[CAMPO_TURNO] or "")
                numeros = [t for t in valor.replace(";", ",").split(",") if t.strip()]
                if len(numeros) == 1 and _turno_de(f) > 0:
                    de_sector[sectores_mod.etiqueta_de(f)] = _turno_de(f)
        except (KeyError, RuntimeError):
            pass
    cuantas = 0
    for u in unidades:
        n = de_capa.get(u.id) or de_sector.get(u.sector, 0)
        u.turno = n
        cuantas += 1 if n > 0 else 0
    return cuantas


def turnos_por_sector(plan: nucleo.Plan) -> Dict[str, str]:
    """{subunidad: «T1, T3»}: los turnos en que riega algún portalateral de cada subunidad."""
    por_sector: Dict[str, List[int]] = {}
    sector_de = {s.id: s.sector for s in plan.sectores}
    for t in plan.turnos:
        for uid in t.sectores:
            sector = sector_de.get(uid, "")
            if sector:
                por_sector.setdefault(sector, [])
                if t.numero not in por_sector[sector]:
                    por_sector[sector].append(t.numero)
    return {s: ", ".join(f"T{n}" for n in sorted(ns)) for s, ns in por_sector.items()}


def _turno_de(f: QgsFeature) -> int:
    """El turno que ya tuviera la subunidad. «T3», «3» y «Turno 3» valen igual."""
    if CAMPO_TURNO not in sectores_mod.nombres_campos(f):
        return 0
    valor = f[CAMPO_TURNO]
    if valor in (None, ""):
        return 0
    digitos = "".join(c for c in str(valor) if c.isdigit())
    try:
        return int(digitos) if digitos else 0
    except ValueError:
        return 0


# ---------------------------------------------------------------------------
# Escribir el turno
# ---------------------------------------------------------------------------


def escribir_turnos(
    capa_sectores: QgsVectorLayer, asignacion: Dict[str, int],
    textos: Optional[Dict[str, str]] = None,
) -> Tuple[int, List[str]]:
    """Escribe «T1», «T2»… en el campo `turno`. Devuelve (cuántos, mensajes).

    Con `textos` ({nombre de la subunidad: «T1, T3»}) se escribe eso: es lo que pasa
    cuando los turnos se reparten por portalateral y una subunidad riega en varios.
    """
    mensajes: List[str] = []
    if capa_sectores is None:
        return 0, ["No hay capa de subunidades donde escribir los turnos."]
    indice = capa_sectores.fields().indexOf(CAMPO_TURNO)
    if indice < 0:
        return 0, [
            f"La capa de subunidades no tiene el campo «{CAMPO_TURNO}». "
            "Vuelva a crear las capas del proyecto."
        ]

    cambios: Dict[int, Dict[int, object]] = {}
    largo = 24
    try:
        largo = capa_sectores.fields().at(indice).length() or 24
    except Exception:  # noqa: BLE001
        silenciado()
        pass
    for f in capa_sectores.getFeatures():
        if textos is not None:
            nuevo = textos.get(sectores_mod.etiqueta_de(f), "")[:largo]
        else:
            numero = asignacion.get(_id_de(f), 0)
            nuevo = f"T{numero}" if numero else ""
        if str(f[CAMPO_TURNO] or "") != nuevo:
            cambios[f.id()] = {indice: nuevo}
    if not cambios:
        return 0, ["Los turnos de la capa ya eran estos: no se cambió nada."]

    proveedor = escritura(capa_sectores)
    if not proveedor.changeAttributeValues(cambios):
        return 0, ["El proveedor de la capa de subunidades rechazó los cambios."]
    capa_sectores.updateExtents()
    capa_sectores.triggerRepaint()
    mensajes.append(f"Turno escrito en {len(cambios)} subunidad(es).")
    return len(cambios), mensajes


# ---------------------------------------------------------------------------
# Simbología
# ---------------------------------------------------------------------------


def renderer_turnos(cuantos: int, borde: str = "0.5"):
    """El renderer de los turnos: un color sólido y vivo por turno (0.102), con
    el borde del mismo tono más oscuro. None si no se pudo armar."""
    from qgis.core import (
        QgsCategorizedSymbolRenderer,
        QgsFillSymbol,
        QgsRendererCategory,
    )

    if cuantos <= 0:
        return None
    categorias = []
    try:
        for i in range(1, cuantos + 1):
            color = COLORES_TURNO[(i - 1) % len(COLORES_TURNO)]
            simbolo = QgsFillSymbol.createSimple(
                {
                    "color": _con_alfa(color, 255),
                    "outline_color": _oscuro(color),
                    "outline_width": borde,
                }
            )
            categorias.append(QgsRendererCategory(f"T{i}", simbolo, f"Turno {i}"))
        gris = QgsFillSymbol.createSimple(
            {"color": "0,0,0,0", "outline_color": "#94a3b8",
             "outline_width": "0.4", "outline_style": "dash"}
        )
        categorias.append(QgsRendererCategory("", gris, "sin turno"))
        return QgsCategorizedSymbolRenderer(CAMPO_TURNO, categorias)
    except Exception:  # noqa: BLE001 - la simbología nunca bloquea el cálculo
        silenciado()
        return None


def estilo_turnos(capa_sectores: QgsVectorLayer, cuantos: int) -> bool:
    """Un color de relleno por turno, sólido y vivo (0.102), con el borde del
    mismo tono más oscuro. La capa va debajo de la red, así que no la tapa; la
    foto aérea, sí, a propósito: el plano de turnos se lee mejor sin ella."""
    if capa_sectores is None or cuantos <= 0:
        return False
    renderer = renderer_turnos(cuantos)
    if renderer is None:
        return False
    try:
        capa_sectores.setRenderer(renderer)
    except Exception:  # noqa: BLE001
        silenciado()
        return False
    capa_sectores.triggerRepaint()
    return True


def _oscuro(hexa: str, factor: float = 0.6) -> str:
    """El mismo tono más oscuro, para el borde: «#e6194b» -> «138,15,45,255»."""
    h = hexa.lstrip("#")
    r, g, b = (int(int(h[i:i + 2], 16) * factor) for i in (0, 2, 4))
    return f"{r},{g},{b},255"


def _con_alfa(hexa: str, alfa: int) -> str:
    """«#1f77b4» -> «31,119,180,70». QgsFillSymbol quiere r,g,b,a."""
    h = hexa.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"{r},{g},{b},{alfa}"
