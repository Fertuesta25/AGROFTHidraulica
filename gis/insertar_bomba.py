"""Insertar la bomba elegida en la red, para calcularla con EPANET.

Hasta la 0.57 la bomba se elegía después de la ADT y se dibujaba a mano con la
herramienta Bomba. Aquí se pone sola, en el único sitio que tiene sentido en
una red de riego con una fuente: entre la fuente y la primera tubería.

* Si la red **no tiene bomba**, se corta la tubería que sale de la fuente a
  `LARGO_BOMBA` metros y ese trozo pasa a ser la bomba (fuente → nodo nuevo).
* Si **ya tiene una** pegada a la fuente, se le cambia la curva: elegir otra
  bomba es eso, no dibujar una segunda.
* Con `curva_cabezal`, justo después de la bomba va el **cabezal** como una
  válvula de propósito general (GPV) con su curva de pérdida: filtros sucios,
  fertirriego, válvulas, medidor y la succión. Así EPANET ve lo mismo que la
  ADT, y las presiones que da son las de la bomba trabajando de verdad. Si ya
  hay una GPV de cabezal, se le cambia la curva.

Los trozos que pasan a ser bomba o válvula son cortos (2 y 1 m) y se toman de
la propia tubería, de modo que no se inventa geometría ni se mueve nada: el
metrado pierde esos 3 m, que en una matriz de cientos de metros no se notan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from qgis.core import QgsVectorLayer

from ..core import cabezal as cabezal_mod
from ..core import geometria as geo
from ..core.red import Red, TipoNodo, TipoTramo
from . import topologia as topo
from .deshacer import escritura

LARGO_BOMBA = 2.0          # m del trozo de tubería que pasa a ser la bomba
LARGO_CABEZAL = 1.0        # m del trozo que pasa a ser el cabezal
PREFIJO_BOMBA = "BB"       # el mismo que usa la herramienta Bomba
PREFIJO_CABEZAL = "CAB"

#: Campos de tubería que se vacían en un trozo que pasa a ser bomba o válvula
_DE_TUBERIA = ("material", "clase", "nominal", "di_mm", "c_hw", "rug_mm", "costo_m",
               "f_salidas")


@dataclass
class Lugar:
    """Dónde va la bomba en esta red."""

    fuente: str = ""
    salida: str = ""                 # la tubería que sale de la fuente (o de la bomba)
    bomba: str = ""                  # la bomba que ya hay, si hay
    cabezal: str = ""                # la GPV de cabezal que ya hay, si hay
    error: str = ""


@dataclass
class ResultadoInsercion:
    ok: bool = False
    bomba: str = ""
    cabezal: str = ""
    reemplazo: bool = False
    mensajes: List[str] = field(default_factory=list)


def lugar(red: Red) -> Lugar:
    """La fuente, la tubería que sale de ella y lo que ya haya entre ambas."""
    fuentes = [n for n in red.fuentes() if n.tipo != TipoNodo.TANQUE]
    if not fuentes:
        return Lugar(error="La red no tiene fuente: coloque el reservorio o el pozo.")
    if len(fuentes) > 1:
        return Lugar(error=(
            f"La red tiene {len(fuentes)} fuentes ({', '.join(f.id for f in fuentes)}): "
            "no sé en cuál va la bomba. Dibújela a mano con la herramienta Bomba."))
    f = fuentes[0]

    def tocan(nid, excluir=()):
        return [t for t in red.tramos.values()
                if nid in (t.nodo_ini, t.nodo_fin) and t.id not in excluir]

    junto = tocan(f.id)
    bombas = [t for t in junto if t.es_bomba]
    if len(bombas) > 1:
        return Lugar(fuente=f.id, error=(
            f"De {f.id} salen {len(bombas)} bombas (en paralelo): cámbieles la curva a "
            "mano, una por una."))
    if bombas:
        b = bombas[0]
        otro = b.nodo_fin if b.nodo_ini == f.id else b.nodo_ini
        siguientes = tocan(otro, excluir=(b.id,))
        cab = [t for t in siguientes if cabezal_mod.es_tramo_cabezal(t)]
        tubos = [t for t in siguientes if t.es_tuberia]
        return Lugar(fuente=f.id, bomba=b.id, cabezal=cab[0].id if cab else "",
                     salida=tubos[0].id if len(tubos) == 1 else "")
    tubos = [t for t in junto if t.es_tuberia]
    if not tubos:
        return Lugar(fuente=f.id, error=f"De la fuente {f.id} no sale ninguna tubería.")
    if len(tubos) > 1:
        return Lugar(fuente=f.id, error=(
            f"De la fuente {f.id} salen {len(tubos)} tuberías "
            f"({', '.join(t.id for t in tubos)}): no sé cuál lleva la bomba. Dibújela a "
            "mano con la herramienta Bomba, o junte las salidas en una sola tubería."))
    return Lugar(fuente=f.id, salida=tubos[0].id)


def _feature(capa, tid):
    for f in capa.getFeatures():
        if str(f["id"]) == str(tid):
            return f
    return None


def _cambiar(capa: QgsVectorLayer, tid: str, valores: dict) -> bool:
    f = _feature(capa, tid)
    if f is None:
        return False
    campos = capa.fields()
    cambios = {}
    for nombre, valor in valores.items():
        i = campos.indexOf(nombre)
        if i >= 0:
            cambios[i] = valor
    escritura(capa).changeAttributeValues({f.id(): cambios})
    return True


def _sin_tuberia(capa) -> dict:
    return {c: None for c in _DE_TUBERIA if capa.fields().indexOf(c) >= 0}


def _cortar_desde(capa_nodos, capa_tramos, tid: str, desde: str,
                  distancia: float, reusar: bool = True
                  ) -> Tuple[Optional[str], Optional[str], Optional[str], str]:
    """Corta `tid` a `distancia` de su extremo `desde`.

    Devuelve (trozo, nodo_nuevo, resto, error). El trozo queda orientado de
    `desde` al nodo nuevo, que es el sentido del agua en una bomba.
    """
    f = _feature(capa_tramos, tid)
    if f is None:
        return None, None, None, f"El tramo {tid} no está en la capa."
    pts = topo._puntos(f.geometry())
    total = geo.longitud(pts)
    if total <= 0.3:
        return None, None, None, f"El tramo {tid} mide {total:.2f} m: no hay sitio."
    d = min(distancia, total / 3.0)
    al_inicio = str(f["nodo_ini"]) == str(desde)
    if not al_inicio and str(f["nodo_fin"]) != str(desde):
        return None, None, None, f"El tramo {tid} no toca el nodo {desde}."
    corte = geo.recortar(pts, d if al_inicio else total - d)[-1]
    r = topo.partir_tramo(capa_nodos, capa_tramos, tid, corte, reusar=reusar)
    if not r.ok:
        return None, None, None, " ".join(r.mensajes)
    nuevo, primera, segunda = r.ids[0], r.ids[1], r.ids[2]
    if al_inicio:
        return primera, nuevo, segunda, ""
    # el trozo junto a `desde` es la segunda mitad, que va del nodo nuevo a
    # `desde`: se le da la vuelta para que el agua vaya de la fuente a la red
    inv = topo.invertir_tramos(capa_tramos, [segunda])
    if not inv.ok:
        return None, None, None, " ".join(inv.mensajes)
    return segunda, nuevo, primera, ""


def _renombrar(capa_tramos, trozo: str, resto: str, original: str, prefijo: str) -> str:
    """El trozo convertido lleva un id propio (BB1, CAB1) y la tubería que queda
    recupera el suyo: la matriz sigue llamándose como antes en el metrado y en
    los resultados."""
    nuevo = topo.Numerador(capa_tramos).nuevo(prefijo)
    _cambiar(capa_tramos, trozo, {"id": nuevo})
    if resto and resto != original and _feature(capa_tramos, original) is None:
        _cambiar(capa_tramos, resto, {"id": original})
    return nuevo


def insertar(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    red: Red,
    curva,
    velocidad: float = 1.0,
    eficiencia: float = 0.0,
    nombre: str = "",
    curva_cabezal: Optional[Sequence[Tuple[float, float]]] = None,
) -> ResultadoInsercion:
    """Pone la bomba (y el cabezal) en la red, o les cambia la curva."""
    res = ResultadoInsercion()
    if curva is None or curva.vacia or curva.problemas():
        res.mensajes.append("La curva de la bomba no sirve: " + "; ".join(
            (curva.problemas() if curva is not None and not curva.vacia else ["está vacía"])))
        return res
    donde = lugar(red)
    if donde.error:
        res.mensajes.append(donde.error)
        return res
    nombre = nombre or curva.nombre or "bomba"
    datos_bomba = {
        "tipo": TipoTramo.BOMBA.value,
        "etiqueta": nombre,
        "curva": curva.a_texto(),
        "vel_bomba": round(float(velocidad or 1.0), 3),
        "efic_bomba": round(float(eficiencia or 0.0), 3),
    }

    # --- la bomba -----------------------------------------------------------
    if donde.bomba:
        _cambiar(capa_tramos, donde.bomba, datos_bomba)
        res.bomba, res.reemplazo = donde.bomba, True
        b = red.tramos[donde.bomba]
        impulsion = b.nodo_fin if b.nodo_ini == donde.fuente else b.nodo_ini
        res.mensajes.append(f"La bomba {donde.bomba} pasa a ser la {nombre}.")
    else:
        trozo, impulsion, resto, error = _cortar_desde(
            capa_nodos, capa_tramos, donde.salida, donde.fuente, LARGO_BOMBA)
        if error:
            res.mensajes.append(error)
            return res
        _cambiar(capa_tramos, trozo, {**_sin_tuberia(capa_tramos), **datos_bomba})
        _cambiar(capa_nodos, impulsion, {"etiqueta": "impulsión de la bomba"})
        original = donde.salida
        trozo = _renombrar(capa_tramos, trozo, resto, original, PREFIJO_BOMBA)
        if resto != original and _feature(capa_tramos, resto) is None:
            resto = original
        res.bomba = trozo
        donde.salida = resto
        res.mensajes.append(
            f"Bomba {nombre} insertada como {trozo}: de {donde.fuente} a {impulsion}, en "
            f"los primeros {LARGO_BOMBA:g} m de la tubería que salía de la fuente.")

    # --- el cabezal ---------------------------------------------------------
    if curva_cabezal:
        texto = cabezal_mod.curva_a_texto(curva_cabezal)
        if donde.cabezal:
            _cambiar(capa_tramos, donde.cabezal, {"curva_val": texto})
            res.cabezal = donde.cabezal
            res.mensajes.append(f"Se actualizó la curva del cabezal {donde.cabezal}.")
        elif donde.salida:
            tubo = _feature(capa_tramos, donde.salida)
            di = float(tubo["di_mm"] or 0.0) if tubo is not None and \
                capa_tramos.fields().indexOf("di_mm") >= 0 else 0.0
            original = donde.salida
            trozo, _salida, _resto, error = _cortar_desde(
                capa_nodos, capa_tramos, donde.salida, impulsion, LARGO_CABEZAL)
            if error:
                res.mensajes.append(f"El cabezal no se pudo poner: {error}")
            else:
                _cambiar(capa_tramos, trozo, {
                    **_sin_tuberia(capa_tramos),
                    "tipo": TipoTramo.VALVULA.value,
                    "etiqueta": cabezal_mod.ETIQUETA_TRAMO,
                    "valvula": "GPV",
                    "consigna": 0.0,
                    "diam_val": round(di, 2) if di > 0 else 100.0,
                    "curva_val": texto,
                })
                _cambiar(capa_nodos, _salida, {"etiqueta": "salida del cabezal"})
                trozo = _renombrar(capa_tramos, trozo, _resto, original, PREFIJO_CABEZAL)
                res.cabezal = trozo
                # el punto del caudal de diseño (la fracción 1.0 de la curva)
                q, h = curva_cabezal[4] if len(curva_cabezal) > 4 else curva_cabezal[-1]
                res.mensajes.append(
                    f"El cabezal va en la red como la válvula {trozo} (GPV), con su curva "
                    f"de pérdida: {h:.1f} m a {q:.1f} L/s, con los filtros sucios y la "
                    "succión. La ADT ya no lo suma aparte.")
        else:
            res.mensajes.append(
                "El cabezal no se pudo poner: detrás de la bomba no hay una sola tubería.")

    capa_nodos.triggerRepaint()
    capa_tramos.triggerRepaint()
    res.ok = True
    return res
