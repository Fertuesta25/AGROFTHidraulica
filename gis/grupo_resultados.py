"""Las capas de resultados, en su propio grupo del panel de capas.

Hasta la 0.8 el análisis reescribía la simbología de `red_nodos` y `red_tramos`:
al calcular, el mapa de diámetros con el que se había diseñado desaparecía y en
su lugar salían las presiones. Eso obliga a elegir entre ver el diseño o ver el
resultado, y en una revisión hacen falta los dos.

Ahora las capas de diseño se quedan como estaban y los resultados van a un grupo
llamado **Resultados**, con una capa por magnitud. Son las mismas tablas —el
mismo GeoPackage, los mismos registros— vistas con otra simbología, así que no
se duplica ni un dato: lo que se duplica es la vista.

Solo la primera capa del grupo queda encendida. Con las cinco a la vez el mapa
sería ilegible, y apagarlas una a una es más trabajo que encender la que se
quiere mirar.
"""

from __future__ import annotations

from ..core.registro import silenciado

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from qgis.core import QgsProject, QgsVectorLayer

from ..core import etiquetas as nucleo_etiquetas
from . import etiquetas as etiquetas_mod
from . import resultados as res_mod

#: desde la 0.87 las capas de la red completa van en Resultados ▸ Red completa
#: (antes, sueltas en el grupo «Resultados»)
NOMBRE_GRUPO = "Red completa"
NOMBRE_LEGADO = "Resultados"


@dataclass(frozen=True)
class CapaResultado:
    """Una vista de los resultados: qué capa, cómo se pinta y qué filtra."""

    titulo: str
    origen: str                 # "nodos" | "tramos"
    estilo: str                 # nombre de la función de `gis.resultados`
    filtro: str = ""            # expresión del proveedor, o vacío
    encendida: bool = False
    ayuda: str = ""


#: El orden es el del panel de capas, de arriba abajo. La presión va primero
#: porque es la que se mira siempre; las alertas, al final, porque solo
#: interesan cuando hay algo que mirar.
CAPAS: Tuple[CapaResultado, ...] = (
    CapaResultado(
        "Presión en los nodos (m.c.a.)",
        "nodos",
        "estilo_presiones",
        encendida=True,
        ayuda="Presión por colores. La fuente y el bombeo conservan su icono.",
    ),
    CapaResultado(
        "Velocidad en las tuberías (m/s)",
        "tramos",
        "estilo_velocidades",
        ayuda="Verde entre 0.3 y 1.5 m/s; rojo por encima de 2.",
    ),
    CapaResultado(
        "Pérdida de carga (m/km)",
        "tramos",
        "estilo_gradientes",
        ayuda="Gradiente hidráulico: dónde se está yendo la presión.",
    ),
    CapaResultado(
        "Caudal (L/s)",
        "tramos",
        "estilo_caudales",
        ayuda="Ancho de línea proporcional al caudal que lleva la tubería.",
    ),
    CapaResultado(
        "Estado de los emisores",
        "nodos",
        "estilo_estado_emisores",
        filtro="\"tipo\" = 'emisor'",
        ayuda=(
            "Rojo, bajo su presión mínima (deja de regular y entrega menos); "
            "naranja, sobre su máxima; verde, dentro de su banda. El campo q_pct "
            "dice qué porcentaje de su caudal nominal entrega cada uno."
        ),
    ),
)

#: La capa de flechas no es una vista más: no se apaga al encender otra, porque
#: va ENCIMA de la que se esté mirando. Por eso se añade la primera del grupo y
#: fuera de `CAPAS`, que son excluyentes entre sí.
FLECHAS = CapaResultado(
    "Sentido del flujo",
    "tramos",
    "estilo_flechas",
    filtro=nucleo_etiquetas.FILTRO_FLECHAS,
    encendida=True,
    ayuda=(
        "La punta de flecha en el medio de cada tubería, como el «Flow arrow» de "
        "EPANET. Solo donde hay caudal —un tramo cerrado no lleva flecha— y solo "
        "en tuberías: sobre una bomba o una válvula taparía su propio símbolo."
    ),
)


def titulos() -> List[str]:
    return [c.titulo for c in CAPAS]


# ---------------------------------------------------------------------------
# Construcción del grupo
# ---------------------------------------------------------------------------


def _raiz():
    """Árbol de capas del proyecto, o None si esta versión no lo expone."""
    try:
        proyecto = QgsProject.instance()
    except (RuntimeError, AttributeError):
        return None
    obtener = getattr(proyecto, "layerTreeRoot", None)
    if obtener is None:
        return None
    try:
        return obtener()
    except (RuntimeError, AttributeError, TypeError):
        return None


def buscar_grupo(nombre: str = NOMBRE_GRUPO):
    """El grupo por su clave del plugin; si no la tiene (proyecto anterior a la
    0.87, o un árbol sin propiedades), por su nombre."""
    from . import organizar

    raiz = _raiz()
    if raiz is None:
        return None
    clave = {NOMBRE_GRUPO: "resultados_red", NOMBRE_GRUPO_TURNOS: "turnos"}.get(nombre)
    if clave is not None:
        g = organizar.buscar(clave, raiz)
        if g is not None:
            return g
    for candidato in ((nombre, NOMBRE_LEGADO) if nombre == NOMBRE_GRUPO else (nombre,)):
        try:
            g = raiz.findGroup(candidato)
        except (RuntimeError, AttributeError):
            continue
        # el contenedor «Resultados» de la 0.87 no es el grupo de la red completa
        if g is not None and organizar._clave_de(g) in ("", clave):
            return g
    return None


def quitar_grupo(nombre: str = NOMBRE_GRUPO) -> int:
    """Borra el grupo y sus capas del proyecto. Devuelve cuántas quitó.

    Las capas del grupo son vistas de las mismas tablas, así que quitarlas no
    toca ni un dato: es como cerrar una ventana.
    """
    grupo = buscar_grupo(nombre)
    if grupo is None:
        return 0
    proyecto = QgsProject.instance()
    ids = [n.layerId() for n in grupo.findLayers()]
    for identificador in ids:
        try:
            proyecto.removeMapLayer(identificador)
        except (RuntimeError, AttributeError):
            continue
    padre = grupo.parent()
    if padre is not None:
        padre.removeChildNode(grupo)
        # el contenedor «Resultados» vacío no se queda colgando
        from . import organizar

        try:
            if organizar._clave_de(padre) == "resultados" and not list(padre.children()):
                abuelo = padre.parent()
                if abuelo is not None:
                    abuelo.removeChildNode(padre)
        except (AttributeError, RuntimeError):
            pass
    return len(ids)


def _duplicar(capa: QgsVectorLayer, titulo: str) -> Optional[QgsVectorLayer]:
    """Otra vista de la misma tabla, sin copiar los datos.

    Se construye desde el mismo origen que la capa de diseño, de modo que las
    dos leen el mismo GeoPackage: al recalcular, las dos se enteran. Con capas
    en memoria eso no vale —el origen no lleva los registros—, así que ahí se
    clona, que es lo único posible.
    """
    if capa is None:
        return None
    try:
        proveedor = capa.dataProvider().name()
        nueva = QgsVectorLayer(capa.source(), titulo, proveedor)
        if nueva.isValid() and (proveedor != "memory" or nueva.featureCount()):
            return nueva
    except (RuntimeError, AttributeError, TypeError):
        pass
    try:
        clon = capa.clone()
        clon.setName(titulo)
        return clon
    except (RuntimeError, AttributeError, TypeError):
        return None


def _aplicar_estilo(capa: QgsVectorLayer, nombre: str) -> bool:
    funcion: Optional[Callable] = getattr(res_mod, nombre, None)
    if funcion is None:
        return False
    try:
        funcion(capa)
    except Exception:  # noqa: BLE001 - una simbología no puede tumbar el grupo
        silenciado()
        return False
    return True


def publicar(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    nombre: str = NOMBRE_GRUPO,
    etiquetas: Optional[nucleo_etiquetas.Opciones] = None,
) -> Tuple[int, List[str]]:
    """Crea (o rehace) el grupo de resultados. Devuelve (cuántas, mensajes).

    Se rehace entero en cada cálculo en lugar de actualizarse: así no quedan
    capas de una simulación anterior mezcladas con las de esta, que es la clase
    de confusión que hace tomar decisiones sobre números viejos.
    """
    mensajes: List[str] = []
    if capa_nodos is None or capa_tramos is None:
        return 0, ["No hay capas de red de las que sacar los resultados."]

    raiz = _raiz()
    if raiz is None:
        return 0, ["No se pudo acceder al árbol de capas del proyecto."]

    encendidas = _encendidas_actuales(nombre)
    quitar_grupo(nombre)
    grupo = raiz.insertGroup(0, nombre)
    if grupo is None:
        return 0, [f"No se pudo crear el grupo «{nombre}»."]
    from . import organizar

    proyecto = QgsProject.instance()
    creadas = 0
    for spec in _especificaciones(etiquetas):
        base = capa_nodos if spec.origen == "nodos" else capa_tramos
        capa = _duplicar(base, spec.titulo)
        if capa is None or not capa.isValid():
            mensajes.append(f"No se pudo crear la vista «{spec.titulo}».")
            continue
        if spec.filtro:
            try:
                capa.setSubsetString(spec.filtro)
            except (RuntimeError, AttributeError):
                mensajes.append(
                    f"«{spec.titulo}» no admite filtro en este proveedor: "
                    "se muestra sin filtrar."
                )
        if not _aplicar_estilo(capa, spec.estilo):
            mensajes.append(f"«{spec.titulo}» se quedó con la simbología por defecto.")
        if spec.ayuda:
            try:
                capa.setAbstract(spec.ayuda)
            except (RuntimeError, AttributeError):
                pass
        if etiquetas is not None and spec is not FLECHAS:
            etiquetar(capa, spec.origen, etiquetas)
        proyecto.addMapLayer(capa, False)
        nodo = grupo.addLayer(capa)
        if nodo is not None:
            # al rehacer el grupo se respeta lo que el usuario tenía encendido
            visible = encendidas.get(spec.titulo, spec.encendida)
            nodo.setItemVisibilityChecked(visible)
        creadas += 1

    try:
        grupo.setExpanded(True)
    except (RuntimeError, AttributeError):
        pass
    # a Resultados ▸ Red completa (sin árbol que lo deje, se queda arriba)
    organizar.colocar(grupo, "resultados_red", raiz)

    if creadas:
        mensajes.insert(
            0,
            f"Grupo «{nombre}» con {creadas} capa(s) de resultados. Las capas de "
            "diseño conservan su simbología.",
        )
    return creadas, mensajes


def _especificaciones(etiquetas) -> List[CapaResultado]:
    """Las vistas que toca crear: las de siempre y, si se piden, las flechas."""
    especificaciones = list(CAPAS)
    if etiquetas is not None and etiquetas.flechas:
        especificaciones.insert(0, FLECHAS)
    return especificaciones


def etiquetar(capa: QgsVectorLayer, origen: str, opciones) -> bool:
    """Pone en la capa las etiquetas que le tocan según de dónde salga.

    Es lo único que distingue un nodo de un tramo aquí: los campos que se
    etiquetan son distintos, y la colocación también —alrededor del punto, encima
    de la línea—.
    """
    if origen == "nodos":
        expresion = nucleo_etiquetas.expresion_de_nodos(opciones)
    else:
        expresion = nucleo_etiquetas.expresion_de_tramos(opciones)
    return etiquetas_mod.aplicar(
        capa,
        expresion,
        tamano=opciones.tamano,
        halo=opciones.halo,
        linea=(origen != "nodos"),
    )


def aplicar_etiquetas(
    opciones: nucleo_etiquetas.Opciones,
    capa_tramos: Optional[QgsVectorLayer] = None,
    nombre: str = NOMBRE_GRUPO,
) -> Tuple[int, List[str]]:
    """Cambia etiquetas y flechas del grupo QUE YA ESTÁ publicado.

    Se hace sobre el grupo existente y no rehaciéndolo porque rehacerlo pierde lo
    que el usuario tenga encendido y vuelve a recorrer las cinco vistas: cambiar
    una etiqueta no puede costar eso. Devuelve (capas tocadas, mensajes).
    """
    mensajes: List[str] = []
    grupo = buscar_grupo(nombre)
    if grupo is None:
        return 0, [
            f"No hay grupo «{nombre}». Calcule la red y publique las capas de "
            "resultados; las etiquetas se aplican solas al hacerlo."
        ]

    tocadas = 0
    flechas_puestas = False
    for nodo in list(grupo.findLayers()):
        capa = nodo.layer()
        if capa is None:
            continue
        try:
            titulo = capa.name()
        except (RuntimeError, AttributeError):
            continue
        if titulo == FLECHAS.titulo:
            flechas_puestas = True
            if not opciones.flechas:
                _quitar_capa(grupo, nodo, capa)
                flechas_puestas = False
                mensajes.append("Flechas de sentido quitadas.")
            continue
        origen = "tramos" if etiquetas_mod.es_de_lineas(capa) else "nodos"
        if etiquetar(capa, origen, opciones):
            tocadas += 1

    if opciones.flechas and not flechas_puestas:
        if _anadir_flechas(grupo, capa_tramos):
            tocadas += 1
            mensajes.append("Flechas de sentido del flujo añadidas al grupo.")
        else:
            mensajes.append(
                "No se pudo crear la capa de flechas; el resto de las etiquetas sí."
            )

    mensajes.insert(0, f"Etiquetas: {nucleo_etiquetas.resumen(opciones)}.")
    return tocadas, mensajes


def _quitar_capa(grupo, nodo, capa: QgsVectorLayer) -> None:
    """Saca la capa del árbol Y del proyecto, en ese orden.

    Quitarla solo del proyecto deja el nodo del árbol apuntando a nada, y
    quitarla solo del árbol la deja registrada e invisible, ocupando sitio y
    apareciendo en las búsquedas por firma de campos. Hacen falta las dos.
    """
    try:
        grupo.removeChildNode(nodo)
    except (RuntimeError, AttributeError):
        pass
    try:
        QgsProject.instance().removeMapLayer(capa.id())
    except (RuntimeError, AttributeError):
        pass


def _anadir_flechas(grupo, capa_tramos: Optional[QgsVectorLayer]) -> bool:
    """La capa de flechas encima de todo el grupo.

    Si no se pasa la capa de tramos de diseño se busca una vista de líneas que ya
    esté en el grupo: sirve igual, porque todas leen la misma tabla.
    """
    base = capa_tramos
    if base is None:
        for nodo in grupo.findLayers():
            capa = nodo.layer()
            if capa is not None and etiquetas_mod.es_de_lineas(capa):
                base = capa
                break
    if base is None:
        return False
    capa = _duplicar(base, FLECHAS.titulo)
    if capa is None or not capa.isValid():
        return False
    try:
        capa.setSubsetString(FLECHAS.filtro)
    except (RuntimeError, AttributeError):
        pass
    if not _aplicar_estilo(capa, FLECHAS.estilo):
        return False
    try:
        capa.setAbstract(FLECHAS.ayuda)
    except (RuntimeError, AttributeError):
        pass
    QgsProject.instance().addMapLayer(capa, False)
    nodo = grupo.insertLayer(0, capa)
    if nodo is not None:
        nodo.setItemVisibilityChecked(True)
    return True


def _encendidas_actuales(nombre: str) -> dict:
    """Qué capas del grupo tenía encendidas el usuario, para no perdérselo."""
    grupo = buscar_grupo(nombre)
    if grupo is None:
        return {}
    estado = {}
    for nodo in grupo.findLayers():
        capa = nodo.layer()
        if capa is not None:
            try:
                estado[capa.name()] = nodo.isVisible()
            except (RuntimeError, AttributeError):
                continue
    return estado


# ---------------------------------------------------------------------------
# Resultados turno por turno
# ---------------------------------------------------------------------------

NOMBRE_GRUPO_TURNOS = "Turnos de riego"


def _copiar_a_memoria(capa: QgsVectorLayer, ids, esquema: str, titulo: str, leidas=None):
    """Copia en memoria los elementos cuyo `id` está en la lista.

    Aquí no vale duplicar la vista como en el grupo «Resultados»: dos vistas de
    la misma tabla enseñan los mismos números, y lo que hay que comparar son
    resultados **distintos** sobre los mismos elementos. Así que cada turno se
    lleva su propia copia, con sus presiones y sus caudales, y se le quitan los
    elementos que en ese turno no riegan: de un vistazo se ve qué parte de la
    red está trabajando.
    """
    from qgis.core import QgsFeature

    from . import capas as capas_mod

    origen = capas_mod.CAPA_NODOS if esquema == "nodos" else capas_mod.CAPA_TRAMOS
    geometria = "Point" if esquema == "nodos" else "LineString"
    epsg = 32718
    try:
        codigo = capa.crs().postgisSrid()
        if codigo:
            epsg = codigo
    except (AttributeError, RuntimeError, TypeError):
        pass

    copia = capas_mod.crear_capa_memoria(origen, geometria, epsg)
    if copia is None or not copia.isValid():
        return None
    copia.setName(titulo)

    quiero = set(ids)
    nombres = [n for n in copia.fields().names() if n != "fid"]
    nuevas = []
    # `leidas`: los elementos de la capa ya leídos, para no recorrer el
    # GeoPackage entero una vez por turno (eran 8 lecturas de 5 573 elementos)
    if leidas is not None:
        if esquema not in leidas:
            leidas[esquema] = list(capa.getFeatures())
        elementos = leidas[esquema]
    else:
        elementos = capa.getFeatures()
    # campo a campo por índice y de una vez: por nombre, 1 400 elementos × 30
    # campos × 8 capas eran varios segundos de cada cálculo por turnos
    destino = copia.fields()
    origen_campos = capa.fields()
    pares = [(destino.indexOf(n), origen_campos.indexOf(n)) for n in nombres]
    pares = [(d, o) for d, o in pares if d >= 0 and o >= 0]
    i_id = origen_campos.indexOf("id")
    vacio = [None] * destino.count()
    for f in elementos:
        valores = f.attributes()
        if i_id < 0 or i_id >= len(valores) or str(valores[i_id] or "") not in quiero:
            continue
        nueva = QgsFeature(destino)
        nueva.setGeometry(f.geometry())
        attrs = list(vacio)
        for d, o in pares:
            if o < len(valores):
                attrs[d] = valores[o]
        nueva.setAttributes(attrs)
        nuevas.append(nueva)
    copia.dataProvider().addFeatures(nuevas)
    copia.updateExtents()
    return copia


#: Qué se enseña de cada turno. La presión es la que importa: un turno puede
#: cumplir de sobra y el siguiente dejar seco el sector del fondo.
VISTAS_TURNO = (
    ("presión", "nodos", "estilo_presiones", True),
    ("velocidad", "tramos", "estilo_velocidades", False),
)


def publicar_turnos(
    capa_nodos: QgsVectorLayer,
    capa_tramos: QgsVectorLayer,
    redes,
    nombre: str = NOMBRE_GRUPO_TURNOS,
) -> Tuple[int, List[str]]:
    """Un subgrupo por turno con la red que riega en él, ya calculada.

    `redes` es [(número de turno, red recortada y resuelta), …].
    """
    mensajes: List[str] = []
    if capa_nodos is None or capa_tramos is None:
        return 0, ["No hay capas de red de las que sacar los turnos."]
    if not redes:
        return 0, ["No hay turnos que publicar."]

    raiz = _raiz()
    if raiz is None:
        return 0, ["No se pudo acceder al árbol de capas del proyecto."]

    quitar_grupo(nombre)
    grupo = raiz.insertGroup(0, nombre)
    if grupo is None:
        return 0, [f"No se pudo crear el grupo «{nombre}»."]
    from . import organizar

    proyecto = QgsProject.instance()
    creadas = 0
    leidas: dict = {}
    for numero, red in redes:
        sub = grupo.addGroup(f"Turno {numero}")
        if sub is None:
            continue
        copias = {
            "nodos": _copiar_a_memoria(
                capa_nodos, red.nodos, "nodos", f"T{numero} · presión", leidas
            ),
            "tramos": _copiar_a_memoria(
                capa_tramos, red.tramos, "tramos", f"T{numero} · velocidad", leidas
            ),
        }
        if copias["nodos"] is None or copias["tramos"] is None:
            mensajes.append(f"No se pudieron crear las capas del turno {numero}.")
            continue
        # los resultados del turno se escriben en SU copia; si no, las capas
        # de todos los turnos enseñarían los números del último cálculo
        res_mod.volcar_resultados(copias["nodos"], copias["tramos"], red)

        for etiqueta, esquema, estilo, encendida in VISTAS_TURNO:
            copia = copias[esquema]
            if not _aplicar_estilo(copia, estilo):
                mensajes.append(f"«T{numero} · {etiqueta}» sin simbología.")
            proyecto.addMapLayer(copia, False)
            nodo = sub.addLayer(copia)
            if nodo is not None:
                nodo.setItemVisibilityChecked(encendida and numero == 1)
            creadas += 1
        try:
            sub.setExpanded(numero == 1)
        except (RuntimeError, AttributeError):
            pass

    try:
        grupo.setExpanded(True)
    except (RuntimeError, AttributeError):
        pass
    organizar.colocar(grupo, "turnos", raiz)
    if creadas:
        mensajes.insert(
            0,
            f"Grupo «{nombre}» con {creadas} capa(s): la red de cada turno con "
            "sus propios resultados.",
        )
    return creadas, mensajes
