"""Traducción entre las capas de QGIS y el modelo `core.red.Red`."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsSpatialIndex,
    QgsVectorLayer,
)

from ..core.bomba import CurvaBomba
from ..core.catalogo import CatalogoEmisores, Emisor, Tuberia
from ..core.red import (
    Nodo,
    ParametrosProyecto,
    Red,
    Tanque,
    Tramo,
    TipoNodo,
    TipoTramo,
    TipoValvula,
)
from .deshacer import escritura

TOL_SNAP = 0.05  # m


# ---------------------------------------------------------------------------
# Capas -> Red
# ---------------------------------------------------------------------------


def _tuberia_de_feature(f: QgsFeature) -> Optional[Tuberia]:
    di = f["di_mm"]
    if di in (None, 0) or (isinstance(di, float) and di <= 0):
        return None
    return Tuberia(
        material=f["material"] or "PVC",
        clase=f["clase"] or "",
        nominal=f["nominal"] or "",
        de_mm=float(di),
        di_mm=float(di),
        pn_bar=0.0,
        c_hw=float(f["c_hw"] or 150.0),
        rug_mm=float(f["rug_mm"] or 0.0015),
        costo=float(f["costo_m"] or 0.0),
    )


def _campo(f: QgsFeature, nombre: str):
    """Valor del campo si la capa lo tiene; None si es de una versión anterior."""
    if f.fields().indexOf(nombre) < 0:
        return None
    valor = f[nombre]
    return None if valor in ("", None) else valor


def _puntos_de_texto(texto) -> List[Tuple[float, float]]:
    """Lee «x,y; x,y; …» en pares de números. Ignora lo que no lo sea.

    Es el mismo formato que ya usa la curva de la bomba, para que quien sepa
    teclear una sepa teclear la otra.
    """
    salida: List[Tuple[float, float]] = []
    for trozo in str(texto or "").replace("\n", ";").split(";"):
        trozo = trozo.strip()
        if not trozo:
            continue
        partes = trozo.replace("\t", " ").split(",")
        if len(partes) != 2:
            partes = trozo.split()
        if len(partes) != 2:
            continue
        try:
            salida.append((float(partes[0]), float(partes[1])))
        except ValueError:
            continue
    return sorted(salida)


def _tanque_de_feature(f: QgsFeature) -> Optional[Tanque]:
    """Los niveles del tanque, o None si la capa es de una versión anterior.

    Un proyecto hecho antes de que existiera el tanque no tiene estos campos;
    devolver None y que la validación lo diga es mejor que inventarse unos
    niveles y calcular con ellos sin avisar.
    """
    if f.fields().indexOf("niv_ini") < 0:
        return None
    return Tanque(
        nivel_inicial=float(_campo(f, "niv_ini") or 0.0),
        nivel_min=float(_campo(f, "niv_min") or 0.0),
        nivel_max=float(_campo(f, "niv_max") or 0.0),
        diametro=float(_campo(f, "diam_tq") or 0.0),
        volumen_min=float(_campo(f, "vol_min") or 0.0),
    )


def construir_red(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    catalogo_emisores: CatalogoEmisores,
    parametros: Optional[ParametrosProyecto] = None,
    solo_seleccionados: bool = False,
) -> Tuple[Red, List[str]]:
    """Construye la red a partir de las capas. Devuelve (red, avisos)."""
    red = Red(parametros=parametros or ParametrosProyecto())
    avisos: List[str] = []
    escalados = 0

    it_nodos = (
        capa_nodos.getSelectedFeatures() if solo_seleccionados else capa_nodos.getFeatures()
    )
    for f in it_nodos:
        nid = str(f["id"] or "").strip()
        if not nid:
            avisos.append(
                f"Nodo sin id (fid {f.id()}): se omitió. Ejecute «Sanear topología» "
                "en la pestaña Proyecto para asignarle uno."
            )
            continue
        geom = f.geometry()
        if geom.isEmpty():
            continue
        pt = geom.asPoint()

        try:
            tipo = TipoNodo(str(f["tipo"] or "union"))
        except ValueError:
            tipo = TipoNodo.UNION
            avisos.append(f"Nodo {nid}: tipo '{f['tipo']}' no reconocido, se usó 'union'.")

        emisor: Optional[Emisor] = None
        if tipo == TipoNodo.EMISOR:
            nombre = str(f["emisor"] or "").strip()
            emisor = catalogo_emisores.buscar(nombre)
            if emisor is not None:
                # El caudal del atributo manda sobre el del catálogo: es lo que
                # permite agrupar N emisores en un nodo (q = N·q_nom) y cambiar
                # el caudal de un sector sin salirse de la familia de emisor.
                # Sin esto, un modelo con «agrupar cada N» quedaba con el caudal
                # de un solo emisor y la red entera se calculaba con N veces
                # menos agua de la que en realidad consume.
                q_atributo = f["q_nom_lh"]
                try:
                    q_atributo = float(q_atributo) if q_atributo not in (None, "") else 0.0
                except (TypeError, ValueError):
                    q_atributo = 0.0
                if q_atributo > 0 and abs(q_atributo - emisor.q_nom_lh) > 1e-6:
                    emisor = emisor.escalado(q_atributo)
                    escalados += 1
            if emisor is None:
                q = f["q_nom_lh"]
                if q:
                    emisor = Emisor(
                        nombre=nombre or f"emisor_{nid}",
                        tipo="gotero",
                        k=float(q),
                        x=0.0,
                        q_nom_lh=float(q),
                        p_nom_mca=float(f["p_req"] or 15.0),
                        p_min_mca=5.0,
                        p_max_mca=40.0,
                    )
                    avisos.append(
                        f"Nodo {nid}: emisor '{nombre}' no está en el catálogo; se creó "
                        "uno autocompensante con el caudal del atributo."
                    )
                else:
                    avisos.append(f"Nodo {nid}: emisor sin caudal ni modelo. Se trató como unión.")
                    tipo = TipoNodo.UNION

        demanda = f["demanda_ls"]
        red.add_nodo(
            Nodo(
                id=nid,
                tipo=tipo,
                x=pt.x(),
                y=pt.y(),
                cota=float(f["cota"] or 0.0),
                emisor=emisor,
                demanda_m3s=float(demanda or 0.0) / 1000.0,
                presion_requerida=float(f["p_req"]) if f["p_req"] not in (None, "") else None,
                carga_fija=(
                    float(f["carga_fija"]) if f["carga_fija"] not in (None, "") else None
                ),
                tanque=_tanque_de_feature(f) if tipo == TipoNodo.TANQUE else None,
                etiqueta=str(f["etiqueta"] or ""),
            )
        )

    it_tramos = (
        capa_tramos.getSelectedFeatures() if solo_seleccionados else capa_tramos.getFeatures()
    )
    for f in it_tramos:
        tid = str(f["id"] or "").strip()
        if not tid:
            avisos.append(
                f"Tramo sin id (fid {f.id()}): se omitió. Ejecute «Sanear topología» "
                "en la pestaña Proyecto para asignarle uno."
            )
            continue
        geom = f.geometry()
        longitud = f["longitud"]
        if not longitud:
            longitud = geom.length()
        try:
            tipo = TipoTramo(str(f["tipo"] or "lateral"))
        except ValueError:
            tipo = TipoTramo.LATERAL

        valvula = None
        if tipo == TipoTramo.VALVULA:
            crudo = str(_campo(f, "valvula") or "").strip().upper()
            try:
                valvula = TipoValvula(crudo) if crudo else None
            except ValueError:
                valvula = None
            if valvula is None:
                avisos.append(
                    f"Tramo {tid} marcado como válvula pero sin un tipo válido "
                    f"({crudo or 'vacío'}): elija PRV, PSV, PBV, FCV, TCV, GPV o PCV."
                )

        curva = None
        if tipo == TipoTramo.BOMBA:
            curva = CurvaBomba.desde_texto(
                str(_campo(f, "curva") or ""), nombre=str(f["etiqueta"] or tid)
            )

        red.add_tramo(
            Tramo(
                id=tid,
                tipo=tipo,
                nodo_ini=str(f["nodo_ini"] or ""),
                nodo_fin=str(f["nodo_fin"] or ""),
                longitud=float(longitud),
                tuberia=_tuberia_de_feature(f),
                k_local=float(f["k_local"] or 0.0),
                abierto=bool(f["abierto"] if f["abierto"] is not None else 1),
                etiqueta=str(f["etiqueta"] or ""),
                bomba=curva,
                velocidad_bomba=float(_campo(f, "vel_bomba") or 1.0),
                eficiencia_bomba=float(_campo(f, "efic_bomba") or 0.0),
                valvula=valvula,
                consigna=float(_campo(f, "consigna") or 0.0),
                diametro_valvula=float(_campo(f, "diam_val") or 0.0),
                curva_valvula=_puntos_de_texto(_campo(f, "curva_val")),
            )
        )

    if escalados:
        avisos.append(
            f"{escalados} emisor(es) usan un caudal distinto al de su modelo de "
            "catálogo (agrupación de emisores o cambio de caudal por sector): se "
            "escaló su curva q = k·H^x para respetar ese caudal."
        )

    return red, avisos


# ---------------------------------------------------------------------------
# Topología
# ---------------------------------------------------------------------------


class BuscadorNodos:
    """Índice espacial de la capa de nodos, con creación de nodos de unión.

    Lo usan tanto el saneamiento de topología como las herramientas de dibujo,
    para que un extremo de tubería se enganche siempre al nodo que ya existe en
    ese punto en vez de duplicarlo.
    """

    def __init__(
        self,
        capa_nodos: QgsVectorLayer,
        tolerancia: float = TOL_SNAP,
        prefijo: str = "N",
    ):
        self.capa = capa_nodos
        self.tolerancia = tolerancia
        self.prefijo = prefijo
        self.creados = 0
        self._indice = QgsSpatialIndex()
        self._puntos: Dict[int, Tuple[str, QgsPointXY]] = {}
        self._ids = set()
        self._contador = 0
        for f in capa_nodos.getFeatures():
            if f.geometry().isEmpty():
                continue
            self._indice.addFeature(f)
            nid = str(f["id"] or "")
            self._puntos[f.id()] = (nid, f.geometry().asPoint())
            self._ids.add(nid)

    def nuevo_id(self) -> str:
        while True:
            self._contador += 1
            cand = f"{self.prefijo}{self._contador}"
            if cand not in self._ids:
                self._ids.add(cand)
                return cand

    def buscar(self, p: QgsPointXY) -> Optional[str]:
        """Id del nodo existente en ese punto, dentro de la tolerancia."""
        cercanos = self._indice.nearestNeighbor(p, 1)
        if not cercanos:
            return None
        nid, pt = self._puntos.get(cercanos[0], (None, None))
        if pt is None:
            return None
        if math.dist((p.x(), p.y()), (pt.x(), pt.y())) <= self.tolerancia:
            return nid
        return None

    def crear(self, p: QgsPointXY, **atributos) -> Optional[str]:
        nid = self.nuevo_id()
        nuevo = QgsFeature(self.capa.fields())
        nuevo.setGeometry(QgsGeometry.fromPointXY(p))
        nuevo["id"] = nid
        nuevo["tipo"] = TipoNodo.UNION.value
        nuevo["cota"] = 0.0
        for k, v in atributos.items():
            if self.capa.fields().indexOf(k) >= 0:
                nuevo[k] = v
        ok, agregados = escritura(self.capa).addFeatures([nuevo])
        if not (ok and agregados):
            return None
        f_nuevo = agregados[0]
        self._indice.addFeature(f_nuevo)
        self._puntos[f_nuevo.id()] = (nid, p)
        self.creados += 1
        return nid

    def buscar_o_crear(self, p: QgsPointXY, **atributos) -> Optional[str]:
        return self.buscar(p) or self.crear(p, **atributos)


def asignar_ids_faltantes(
    capa: QgsVectorLayer, prefijo: str
) -> int:
    """Pone un id a los registros que no lo tengan.

    Pasa sobre todo con elementos dibujados a mano con las herramientas de
    digitalización de QGIS, que crean el registro con los campos vacíos. Sin id
    el plugin no puede referenciarlos y los descarta del cálculo.
    """
    usados = set()
    sin_id = []
    for f in capa.getFeatures():
        v = str(f["id"] or "").strip()
        if v:
            usados.add(v)
        else:
            sin_id.append(f.id())
    if not sin_id:
        return 0

    idx = capa.fields().indexOf("id")
    contador = 0
    cambios = {}
    for fid in sin_id:
        while True:
            contador += 1
            cand = f"{prefijo}{contador}"
            if cand not in usados:
                usados.add(cand)
                break
        cambios[fid] = {idx: cand}
    escritura(capa).changeAttributeValues(cambios)
    capa.triggerRepaint()
    return len(cambios)


def reconstruir_topologia(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    tolerancia: float = TOL_SNAP,
    crear_nodos_faltantes: bool = True,
    prefijo_nodo: str = "N",
) -> Dict[str, int]:
    """Sanea la red: pone ids que falten y rellena nodo_ini/nodo_fin.

    Empareja los extremos de cada línea con el nodo más cercano dentro de la
    tolerancia. Si no hay nodo y `crear_nodos_faltantes`, crea uno de unión.
    Es la operación a ejecutar después de editar la red a mano.
    """
    stats = {
        "tramos": 0,
        "asignados": 0,
        "nodos_creados": 0,
        "sin_resolver": 0,
        "ids_nodos": 0,
        "ids_tramos": 0,
    }

    stats["ids_nodos"] = asignar_ids_faltantes(capa_nodos, "N")
    stats["ids_tramos"] = asignar_ids_faltantes(capa_tramos, "T")

    buscador = BuscadorNodos(capa_nodos, tolerancia, prefijo_nodo)

    cambios: Dict[int, Dict[int, object]] = {}
    i_ini = capa_tramos.fields().indexOf("nodo_ini")
    i_fin = capa_tramos.fields().indexOf("nodo_fin")
    i_len = capa_tramos.fields().indexOf("longitud")

    for f in capa_tramos.getFeatures():
        stats["tramos"] += 1
        geom = f.geometry()
        if geom.isEmpty():
            continue
        linea = geom.asPolyline() if not geom.isMultipart() else geom.asMultiPolyline()[0]
        if len(linea) < 2:
            continue
        if crear_nodos_faltantes:
            n_ini = buscador.buscar_o_crear(QgsPointXY(linea[0]))
            n_fin = buscador.buscar_o_crear(QgsPointXY(linea[-1]))
        else:
            n_ini = buscador.buscar(QgsPointXY(linea[0]))
            n_fin = buscador.buscar(QgsPointXY(linea[-1]))
        if not n_ini or not n_fin:
            stats["sin_resolver"] += 1
            continue
        cambios[f.id()] = {
            i_ini: n_ini,
            i_fin: n_fin,
            i_len: round(geom.length(), 3),
        }
        stats["asignados"] += 1

    stats["nodos_creados"] = buscador.creados
    if cambios:
        escritura(capa_tramos).changeAttributeValues(cambios)
        capa_tramos.triggerRepaint()
    capa_nodos.triggerRepaint()
    return stats


def siguiente_id_disponible(capa: QgsVectorLayer, prefijo: str) -> str:
    """Genera un id libre con el prefijo dado (E1, E2... / T1, T2...)."""
    usados = set()
    for f in capa.getFeatures():
        v = str(f["id"] or "")
        if v.startswith(prefijo):
            resto = v[len(prefijo) :]
            if resto.isdigit():
                usados.add(int(resto))
    i = 1
    while i in usados:
        i += 1
    return f"{prefijo}{i}"
