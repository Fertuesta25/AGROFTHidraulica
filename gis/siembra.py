"""Recortar el marco de plantación contra el lindero y escribirlo en las capas.

El replanteo lo decide `core.siembra`, que no depende de QGIS. Aquí se hace lo
único que no tiene sentido reimplementar: **cortar cada línea de siembra contra
el lindero con GEOS**, que es quien sabe de polígonos cóncavos, con huecos y en
varias partes.

Las plantas NO se prueban una a una contra el polígono. Serían cien mil pruebas
de punto en polígono, y no hacen falta: la línea ya está recortada, así que cada
trozo que quedó dice exactamente entre qué distancias hay terreno. Basta con
mirar en qué trozo cae cada planta, que es una comparación de números. En una
finca de treinta hectáreas eso es la diferencia entre un segundo y varios
minutos.

Se siembran **una, varias o todas** las subunidades de una vez, y hay dos maneras
de hacerlo:

* **Rejilla continua**: un solo replanteo sobre el marco que envuelve a todos
  las subunidades elegidas, y cada subunidad se queda con el trozo que le toca.
  Las filas siguen de largo de una subunidad a la siguiente y solo las corta el
  lindero.
  Es lo que se ve en una plantación de palma: la calle es la misma y las plantas
  van en línea de punta a punta.
* **Rejilla por subunidad**: cada una replantea desde su propio lindero. Vale
  cuando las subunidades son independientes, con caminos por medio, y cada una
  se siembra por su cuenta.
"""

from __future__ import annotations

from ..core.registro import silenciado

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ..core import siembra as nucleo
from ..core.sectorizar import a_local, angulo_de, marco_de
from . import sectores as sectores_mod
from .sectorizar import _vertices
from .deshacer import escritura
from .geometria_capa import partes_para

#: Holgura al medir si una planta cae dentro de un trozo de línea. Un milímetro:
#: por debajo de eso es ruido de coma flotante, y por encima se perderían
#: plantas de borde que en campo sí se siembran.
HOLGURA = 0.001

#: Un trozo de línea más corto que esto no es una línea de siembra: es lo que
#: deja el corte al rozar una esquina del lindero.
LARGO_MINIMO = 0.5


@dataclass
class Lote:
    """Una subunidad lista para sembrar: dónde caben plantas y qué aporta.

    `geometria` ya viene encogida por el retiro, que es la superficie en la que
    se puede plantar. `area_ha` es la de la subunidad ENTERA, sin descontar el
    retiro, porque es la que manda en la densidad: el hidrante riega la subunidad,
    no solo la parte sembrada, y el caudal por hectárea se calcula sobre la
    misma superficie que luego se multiplica por las hectáreas del proyecto.
    """

    geometria: object
    nombre: str = ""
    cultivo: str = ""
    area_ha: float = 0.0
    retiro: float = 0.0


@dataclass
class LineaDibujada:
    """Una línea de siembra ya recortada, con las plantas que le quedaron."""

    geometria: object
    indice: int
    largo: float
    plantas: List[Tuple[float, float]] = field(default_factory=list)
    sector: str = ""
    cultivo: str = ""


@dataclass
class Resultado:
    lineas: List[LineaDibujada] = field(default_factory=list)
    area_ha: float = 0.0
    lineas_escritas: int = 0
    plantas_escritas: int = 0
    mensajes: List[str] = field(default_factory=list)
    #: plantas contadas en cada subunidad, por nombre
    por_sector: Dict[str, int] = field(default_factory=dict)

    @property
    def plantas(self) -> int:
        return sum(len(lin.plantas) for lin in self.lineas)

    @property
    def sectores(self) -> List[str]:
        """Las subunidades que de verdad recibieron plantas."""
        return [s for s, n in self.por_sector.items() if n > 0]

    @property
    def densidad(self) -> float:
        return nucleo.densidad(self.plantas, self.area_ha)


def _partes_lineales(geometria: Optional[QgsGeometry]) -> List[List[QgsPointXY]]:
    """Los trozos de línea que dejó el recorte. Lista vacía si no quedó ninguno.

    Cortar una línea contra un lindero puede devolver un punto —cuando la línea
    solo roza una esquina— y eso no es un trozo de siembra.
    """
    if geometria is None or geometria.isEmpty():
        return []
    try:
        if geometria.isMultipart():
            partes = geometria.asMultiPolyline()
        else:
            partes = [geometria.asPolyline()]
    except (AttributeError, RuntimeError, TypeError, ValueError):
        # colección mezclada: se rescatan solo las líneas
        try:
            partes = []
            for g in geometria.asGeometryCollection():
                if g is None or g.isEmpty() or g.type() != 1:   # 1 = línea
                    continue
                partes.extend(
                    g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
                )
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return []
    return [p for p in partes if p and len(p) >= 2]


def texto_de(feature: QgsFeature, campo: str) -> str:
    """Un campo de texto de la subunidad, vacío si no está o no se deja leer."""
    return _texto(feature, campo)


def retiro_de(feature: QgsFeature) -> float:
    """El retiro guardado en la subunidad, 0 si no tiene."""
    return _numero(feature, "retiro_m")


def _texto(feature: QgsFeature, campo: str) -> str:
    try:
        return str(feature[campo] or "").strip()
    except (KeyError, RuntimeError, TypeError, ValueError):
        return ""


def _numero(feature: QgsFeature, campo: str) -> float:
    try:
        return float(feature[campo] or 0.0)
    except (KeyError, RuntimeError, TypeError, ValueError):
        return 0.0


def nombre_de(feature: QgsFeature) -> str:
    """Cómo se llama la subunidad en las capas: su nombre, y si no, su id."""
    if feature is None:
        return ""
    return _texto(feature, "nombre") or _texto(feature, "id")


def preparar(
    feature: QgsFeature,
    retiro: float = 0.0,
    cultivo: str = "",
    mensajes: Optional[List[str]] = None,
) -> Optional[Lote]:
    """Valida el lindero y le aplica el retiro. None si no queda nada que sembrar.

    Lo que la subunidad traiga guardado manda sobre lo de la ventana: si en la capa
    dice que se retiran 3 m del lindero, es porque allí hay un dren o un camino,
    y eso no lo sabe quien teclea un número para toda la finca. La ventana
    rellena lo que la subunidad no diga.
    """
    avisos = mensajes if mensajes is not None else []
    nombre = nombre_de(feature) if feature is not None else ""
    if feature is None:
        avisos.append("No hay subunidad en la que sembrar.")
        return None
    lote = feature.geometry()
    if lote is None or lote.isEmpty():
        avisos.append(f"La subunidad {nombre or 'elegida'} no tiene geometría.")
        return None
    lote = QgsGeometry(lote)
    if not lote.isGeosValid():
        arreglado = lote.makeValid()
        if arreglado is None or arreglado.isEmpty():
            avisos.append(
                f"El lindero de {nombre or 'una subunidad'} no es válido y no se "
                "pudo corregir."
            )
            return None
        lote = arreglado
        avisos.append(
            f"El lindero de {nombre or 'una subunidad'} se cruzaba a sí mismo: se "
            "corrigió antes de sembrar."
        )

    area_ha = lote.area() / 10_000.0
    propio = _numero(feature, "retiro_m")
    usado = propio if propio > 0 else max(0.0, retiro)
    if usado > 0:
        try:
            encogido = lote.buffer(-usado, 12)
        except Exception:  # noqa: BLE001
            encogido = None
        if encogido is None or encogido.isEmpty() or encogido.area() <= 0:
            avisos.append(
                f"Un retiro de {usado:g} m se come {nombre or 'la subunidad'} "
                "entera: no queda superficie que sembrar."
            )
            return None
        lote = encogido

    return Lote(
        geometria=lote,
        nombre=nombre,
        cultivo=_texto(feature, "cultivo") or cultivo,
        area_ha=area_ha,
        retiro=usado,
    )


def marco_del_lote(lote: Lote, origen, angulo: float):
    """El rectángulo girado que envuelve a la subunidad, en el sistema de la línea."""
    contorno = _vertices(lote.geometria)
    if len(contorno) < 3:
        return None
    return marco_de(contorno, origen, angulo)


def sistema_de(linea: Sequence[Tuple[float, float]], ct=None):
    """Origen y ángulo del sistema girado que define la línea de referencia."""
    puntos = [sectores_mod.transformar_punto(QgsPointXY(*p), ct) for p in linea]
    origen = (puntos[0].x(), puntos[0].y())
    return origen, angulo_de(origen, (puntos[-1].x(), puntos[-1].y()))


def sembrar(
    sectores,
    linea: List[Tuple[float, float]],
    opciones: nucleo.Opciones,
    ct=None,
    retiro: float = 0.0,
    continua: bool = True,
) -> Resultado:
    """Traza el marco dentro de las subunidades y lo recorta contra sus linderos.

    `sectores` es un registro o una lista de ellos; `linea`, los dos puntos de
    la línea de referencia, y `ct` los lleva del CRS en que vienen al de la capa
    de subunidades. `retiro` es el de la ventana, que solo se usa en las subunidades
    que no traigan el suyo.

    Con `continua`, el replanteo se hace una sola vez sobre el marco que
    envuelve a todas las subunidades elegidas, de modo que las filas siguen
    alineadas de una a otra; sin él, cada subunidad replantea desde su lindero.
    """
    res = Resultado()
    problemas = opciones.problemas()
    if problemas:
        res.mensajes.extend(problemas)
        return res
    if sectores is None:
        res.mensajes.append("No hay subunidad en la que sembrar.")
        return res
    if isinstance(sectores, (list, tuple)):
        lista = list(sectores)
    else:
        lista = [sectores]
    if not lista:
        res.mensajes.append("No se eligió ninguna subunidad.")
        return res
    if len(linea) < 2:
        res.mensajes.append("La línea de referencia necesita dos puntos.")
        return res

    lotes = []
    for feature in lista:
        lote = preparar(feature, retiro, opciones.cultivo, res.mensajes)
        if lote is not None:
            lotes.append(lote)
    if not lotes:
        return res

    res.area_ha = sum(lin.area_ha for lin in lotes)
    origen, angulo = sistema_de(linea, ct)

    marcos = {}
    for lote in lotes:
        marco = marco_del_lote(lote, origen, angulo)
        if marco is None:
            res.mensajes.append(
                f"No se pudo leer el contorno de {lote.nombre or 'una subunidad'}."
            )
            continue
        marcos[id(lote)] = marco
    if not marcos:
        return res

    # con rejilla continua la rejilla es la del conjunto, pero de ella solo se
    # construye lo que cae en cada subunidad: el camino que hay entre dos no
    # se replantea para tirarlo después
    base = nucleo.marco_union(list(marcos.values())) if continua else None
    total = sum(nucleo.cabida(m, opciones, base)[1] for m in marcos.values())
    if total > nucleo.MAX_PLANTAS:
        cuantos = len(marcos)
        res.mensajes.append(
            (f"Entre las {cuantos} subunidades salen " if cuantos > 1
             else "El marco pedido da ")
            + f"{total:,} plantas".replace(",", " ")
            + f", por encima de las {nucleo.MAX_PLANTAS:,} que el dibujo".replace(",", " ")
            + " aguanta. Siembre por partes o separe más el marco."
        )
        return res

    for lote in lotes:
        marco = marcos.get(id(lote))
        if marco is None:
            continue
        plan = nucleo.trazar_en(marco, opciones, base)
        for aviso in plan.avisos:
            if aviso not in res.mensajes:
                res.mensajes.append(aviso)
        res.por_sector.setdefault(lote.nombre, 0)
        for linea_plan in plan.lineas:
            for dibujada in _recortar(linea_plan, marco, lote, origen, angulo):
                res.lineas.append(dibujada)
                res.por_sector[lote.nombre] += len(dibujada.plantas)

    if not res.lineas:
        res.mensajes.append(
            "El marco no dejó ninguna línea dentro de la subunidad. Revise las "
            "separaciones y la distancia al borde."
        )
    return res


def _recortar(linea_plan, marco, lote: Lote, origen, angulo) -> List[LineaDibujada]:
    """Corta una línea del replanteo contra el lindero de una subunidad."""
    a, b = nucleo.extremos_en_mapa(linea_plan.v, marco, origen, angulo)
    completa = QgsGeometry.fromPolylineXY([QgsPointXY(*a), QgsPointXY(*b)])
    try:
        recortada = lote.geometria.intersection(completa)
    except Exception:  # noqa: BLE001 - una línea mala no tumba el marco
        silenciado()
        return []
    salida = []
    for trozo in _partes_lineales(recortada):
        geometria = QgsGeometry.fromPolylineXY(trozo)
        largo = geometria.length()
        if largo < LARGO_MINIMO:
            continue
        rango = _rango_u(trozo, origen, angulo)
        plantas = [
            nucleo.a_mapa((u, linea_plan.v), origen, angulo)
            for u in linea_plan.us
            if rango[0] - HOLGURA <= u <= rango[1] + HOLGURA
        ]
        salida.append(
            LineaDibujada(
                geometria=geometria,
                indice=linea_plan.indice,
                largo=largo,
                plantas=plantas,
                sector=lote.nombre,
                cultivo=lote.cultivo,
            )
        )
    return salida


def _rango_u(trozo: List[QgsPointXY], origen, angulo: float) -> Tuple[float, float]:
    """Entre qué distancias, a lo largo de la línea, hay terreno."""
    us = [a_local((p.x(), p.y()), origen, angulo)[0] for p in trozo]
    return min(us), max(us)


def escribir(
    capa_lineas: Optional[QgsVectorLayer],
    capa_plantas: Optional[QgsVectorLayer],
    res: Resultado,
    opciones: nucleo.Opciones,
    sector: str = "",
) -> None:
    """Vuelca el resultado en las dos capas. Cada una es opcional.

    Cada línea lleva su subunidad y su cultivo, que con varias subunidades ya no son
    los mismos para todas; `sector` solo se usa para las que vengan sin él.
    """
    if capa_lineas is not None and res.lineas:
        rasgos = []
        for i, linea in enumerate(res.lineas, start=1):
            # una línea que cruza un hueco de la subunidad sale en dos tramos; la capa
            # es de líneas simples, así que van como L5a, L5b
            partes = partes_para(linea.geometria, capa_lineas) or [linea.geometria]
            for k, parte in enumerate(partes):
                f = QgsFeature(capa_lineas.fields())
                f.setGeometry(parte)
                _poner(f, "id", f"{opciones.prefijo or 'L'}{i}"
                       + (chr(97 + k) if len(partes) > 1 else ""))
                _poner(f, "sector", linea.sector or sector)
                _poner(f, "cultivo", linea.cultivo or opciones.cultivo)
                _poner(f, "marco", opciones.marco)
                _poner(f, "indice", linea.indice)
                _poner(f, "largo_m", round(parte.length() if len(partes) > 1 else linea.largo, 3))
                _poner(f, "sep_m", opciones.sep_plantas)
                _poner(f, "plantas", len(linea.plantas))
                rasgos.append(f)
        ok, _ = escritura(capa_lineas, deshacible=False).addFeatures(rasgos)
        res.lineas_escritas = len(rasgos) if ok else 0
        capa_lineas.updateExtents()
        capa_lineas.triggerRepaint()

    if capa_plantas is not None and res.plantas:
        rasgos = []
        numero = 0
        for i, linea in enumerate(res.lineas, start=1):
            for orden, punto in enumerate(linea.plantas, start=1):
                numero += 1
                f = QgsFeature(capa_plantas.fields())
                f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*punto)))
                _poner(f, "id", f"P{numero}")
                _poner(f, "sector", linea.sector or sector)
                _poner(f, "cultivo", linea.cultivo or opciones.cultivo)
                _poner(f, "linea", f"{opciones.prefijo or 'L'}{i}")
                _poner(f, "orden", orden)
                rasgos.append(f)
        ok, _ = escritura(capa_plantas, deshacible=False).addFeatures(rasgos)
        res.plantas_escritas = len(rasgos) if ok else 0
        capa_plantas.updateExtents()
        capa_plantas.triggerRepaint()


def _poner(feature: QgsFeature, campo: str, valor) -> None:
    if feature.fields().indexOf(campo) >= 0:
        feature[campo] = valor
