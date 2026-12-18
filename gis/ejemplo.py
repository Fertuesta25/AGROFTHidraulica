"""Dibuja el proyecto de ejemplo en un GeoPackage nuevo.

Usa los mismos generadores que las herramientas de dibujo, así que la red que
sale es como la que dibujaría el usuario. No añade nada al proyecto de QGIS:
devuelve las capas y quien llama decide qué hacer con ellas.
"""

import os
from dataclasses import dataclass, field
from typing import List, Optional

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ..core import ejemplo as plan
from ..core.i18n import tr

NOMBRE_GPKG = "ejemplo_6ha.gpkg"


@dataclass
class Ejemplo:
    ruta: str = ""
    nodos: Optional[QgsVectorLayer] = None
    tramos: Optional[QgsVectorLayer] = None
    sectores: Optional[QgsVectorLayer] = None
    lotes: Optional[QgsVectorLayer] = None
    mensajes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.nodos is not None and self.tramos is not None and self.sectores is not None


def _poligono(anillo) -> QgsGeometry:
    return QgsGeometry.fromPolygonXY([[QgsPointXY(*p) for p in list(anillo) + [anillo[0]]]])


def _subunidades(capa: QgsVectorLayer, traz: plan.Trazado) -> None:
    feats = []
    nombres = capa.fields().names()
    for orden, s in enumerate(traz.subunidades, start=1):
        f = QgsFeature(capa.fields())
        f.setGeometry(_poligono(s.anillo))
        valores = {"id": s.id, "nombre": s.nombre, "cultivo": plan.CULTIVO,
                   "turno": str(s.turno), "area_ha": s.area_ha, "retiro_m": plan.RETIRO_BORDE,
                   "orden": orden, "lote": plan.NOMBRE_FUNDO}
        for campo, valor in valores.items():
            if campo in nombres:
                f[campo] = valor
        feats.append(f)
    capa.dataProvider().addFeatures(feats)


def _nodo_en(nodos, tramos, punto) -> Optional[str]:
    from . import topologia as topo

    res = topo.nodo_para_conectar(nodos, tramos, punto, 0.5)
    return res.ids[0] if res.ok and res.ids else None


def construir(carpeta: str, sobrescribir: bool = False) -> Ejemplo:
    """Crea `ejemplo_6ha.gpkg` en `carpeta` y dibuja toda la red.

    Las capas quedan guardadas y fuera de edición. Si falla a medias, los
    mensajes dicen dónde.
    """
    from ..core.bomba import CurvaBomba
    from ..core.catalogo import catalogo_emisores_por_defecto, catalogo_por_defecto
    from ..core.red import ParametrosProyecto, TipoNodo, TipoTramo
    from ..gui.generadores import (
        HIDRANTE_CENTRO,
        ConfigBomba,
        ConfigLateral,
        ConfigPortalateral,
        ConfigTuberia,
        generar_bomba,
        generar_portalateral,
        generar_tuberia,
    )
    from ..core import geometria as geo
    from . import capas as capas_mod
    from . import lotes as lotes_mod

    res = Ejemplo(ruta=os.path.join(carpeta, NOMBRE_GPKG))
    if os.path.exists(res.ruta) and not sobrescribir:
        res.mensajes.append(tr("Ya existe {nombre} en esa carpeta: elija otra o bórrelo antes.")
                            .format(nombre=NOMBRE_GPKG))
        return res
    nodos, tramos, msgs = capas_mod.crear_geopackage(res.ruta, plan.EPSG, sobrescribir=True)
    res.mensajes += msgs
    if nodos is None or tramos is None:
        return res
    sectores, msgs = capas_mod.asegurar_capa_sectores(res.ruta, plan.EPSG)
    res.mensajes += msgs
    lotes, msgs = capas_mod.asegurar_capa_lotes(res.ruta, plan.EPSG)
    res.mensajes += msgs
    if sectores is None:
        return res

    traz = plan.trazado()
    terreno = plan.Terreno()
    cat, emisores = catalogo_por_defecto(), catalogo_emisores_por_defecto()
    tubo = {t.nominal: t for t in cat.filtrar("PVC", plan.PN_TUBERIAS)}
    emisor = emisores.buscar(plan.EMISOR)
    if emisor is None or plan.MATRIZ not in tubo or plan.SECUNDARIA not in tubo:
        res.mensajes.append(tr("Faltan en el catálogo el gotero o las tuberías del ejemplo."))
        return res

    # el fundo y sus cuatro subunidades, cada una con su turno
    if lotes is not None:
        lotes.startEditing()
        lotes_mod.crear(lotes, traz.fundo, nombre=plan.NOMBRE_FUNDO, cultivo=plan.CULTIVO)
        lotes.commitChanges()
    _subunidades(sectores, traz)

    # reservorio, bomba y matriz
    r = QgsFeature(nodos.fields())
    r.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*traz.reservorio)))
    z = plan.cota(traz.reservorio)
    r["id"], r["tipo"], r["cota"], r["carga_fija"] = (
        "R1", TipoNodo.RESERVORIO.value, z, round(z + plan.TIRANTE_RESERVORIO, 3))
    nodos.dataProvider().addFeatures([r])
    b = generar_bomba(nodos, tramos, traz.bomba,
                      ConfigBomba(curva=CurvaBomba.desde_texto(plan.CURVA_BOMBA), nombre="B1"),
                      muestreador_dem=terreno)
    res.mensajes += b.mensajes
    for trazo in traz.matriz:
        t = generar_tuberia(nodos, tramos, trazo, ConfigTuberia(tuberia=tubo[plan.MATRIZ]),
                            muestreador_dem=terreno)
        res.mensajes += t.mensajes

    # cada subunidad: su secundaria y su portalateral con el hidrante al centro
    portalaterales = []
    for s in traz.subunidades:
        t = generar_tuberia(nodos, tramos, s.secundaria,
                            ConfigTuberia(tipo=TipoTramo.SECUNDARIA, tuberia=tubo[plan.SECUNDARIA],
                                          subunidad=s.id),
                            muestreador_dem=terreno)
        res.mensajes += t.mensajes
        cabecera = _nodo_en(nodos, tramos, s.hidrante)
        if cabecera is None:
            res.mensajes.append(tr("No se encontró el hidrante de {sub}.").format(sub=s.id))
            continue
        sector = geo.Poligono(exterior=list(s.anillo), nombre=s.id)
        lateral = ConfigLateral(emisor=emisor, separacion=plan.SEPARACION_EMISORES,
                                equivalente=True, subunidad=s.id, sector=sector,
                                retiro_borde=plan.RETIRO_BORDE)
        cfg = ConfigPortalateral(separacion_laterales=plan.SEPARACION_LATERALES, lados="ambos",
                                 largo_lateral=plan.largo_lateral(), config_lateral=lateral,
                                 material="PVC", telescopico=True, subunidad=s.id,
                                 sector=sector, retiro_borde=plan.RETIRO_BORDE,
                                 hidrante=HIDRANTE_CENTRO)
        p = generar_portalateral(nodos, tramos, s.portalateral, cfg, cat, ParametrosProyecto(),
                                 muestreador_dem=terreno, nodo_cabecera=cabecera)
        if not p.ids_tramos:
            res.mensajes += p.mensajes
            res.mensajes.append(tr("No se pudo dibujar el portalateral de {sub}.").format(sub=s.id))
            continue
        portalaterales.append((s.id, cabecera, list(p.ids_tramos), len(p.informes or []) > 1))

    # la reductora de cada subunidad, como al dibujar (0.141.0)
    if portalaterales:
        from . import constructor
        from . import prv_entrada

        for sid, cabecera, ids, centro in portalaterales:
            red, _avisos = constructor.construir_red(nodos, tramos, emisores, ParametrosProyecto(),
                                                     catalogo_tuberias=cat)
            r = prv_entrada.poner(nodos, tramos, red, cabecera, ids, sid, centro)
            res.mensajes += r.mensajes
    for capa in (nodos, tramos, sectores):
        if capa.isEditable() and not capa.commitChanges():
            res.mensajes.append(tr("No se pudo guardar {capa}: {err}").format(
                capa=capa.name(), err="; ".join(capa.commitErrors()[:2])))
    res.nodos, res.tramos, res.sectores, res.lotes = nodos, tramos, sectores, lotes
    return res
