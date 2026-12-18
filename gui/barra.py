"""Barra de herramientas del plugin.

El catálogo de acciones es una lista de datos, no código: cada entrada dice
cómo se llama, qué icono lleva, en qué menú vive y si activa una herramienta
del mapa. `BarraHidraulica` la recorre y arma la barra; el plugin solo escucha
una señal —`pedida(clave)`— y despacha.

Ese reparto es lo que permite probar el catálogo sin abrir QGIS: que ninguna
clave esté repetida, que todos los iconos existan en disco y que cada acción
tenga quien la atienda son pruebas que corren en un segundo.

Desde la 0.84 la barra va por etapas del diseño, las mismas del menú principal:

    [Panel] | [Agronomía▾] | [Trazado▾] [Lateral] [Portalateral] [Tubería]
            | [Elementos▾] | [Cálculo▾] | [Verificación▾] | [Salidas▾]
            | [Proyecto▾] | [Buscar]

Solo iconos, con desplegable, como QGISRed; el nombre va en el tooltip.
Agronomía, Trazado y Elementos repiten con el clic la última acción elegida
(el icono la muestra) y la flecha abre el menú; Cálculo, Verificación, Salidas
y Proyecto llevan el icono de la etapa y el clic abre el menú. Lateral,
portalateral y tubería van sueltos porque se usan con la mano en el ratón.
«Proyecto ▸ Nombres de las etapas en la barra» añade los nombres.
"""

from __future__ import annotations

from ..core.registro import silenciado

import os
from dataclasses import dataclass, replace
from typing import Dict, List, Optional

from qgis.PyQt.QtCore import QObject, QSize, pyqtSignal
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QMenu, QToolButton

from ..compat import QAction, vivo
from ..core.i18n import tr

DIR_ICONOS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "iconos"
)


@dataclass(frozen=True)
class Accion:
    """Una entrada de la barra.

    `herramienta=True` marca las que dejan el ratón esperando un clic en el
    mapa: van en un grupo exclusivo, de modo que activar una desmarca la
    anterior y el usuario siempre ve cuál está en curso.
    """

    clave: str
    titulo: str
    icono: str
    ayuda: str = ""
    grupo: str = ""
    herramienta: bool = False
    separador: bool = False


ACCIONES: List[Accion] = [
    # --- panel -------------------------------------------------------
    Accion(
        "panel",
        "Panel de AGROFT Riego",
        "panel",
        "Muestra u oculta el panel con los parámetros de dibujo y de cálculo.",
    ),
    # --- dibujo de la red: sueltas y el botón Subunidad--------------
    Accion(
        "lote",
        "Dibujar fundo",
        "predio",
        "Traza el fundo: la base para dividirlo en subunidades. Al dividirlo en "
        "subunidades de riego, el fundo no se borra.",
        herramienta=True,
    ),
    Accion(
        "copiar_lotes",
        "Copiar fundos de otra capa…",
        "predio",
        "Trae los fundos de otra capa (catastro, plano general), con "
        "su nombre y su cultivo.",
    ),
    Accion(
        "sector",
        "Dibujar subunidad de riego",
        "sector",
        "Traza el lindero de la subunidad de riego. Recorta los laterales.",
        herramienta=True,
    ),
    Accion(
        "sectorizar",
        "Dividir el fundo en subunidades",
        "sectorizar",
        "Parte un fundo en subunidades de riego con una rejilla alineada con la "
        "línea de referencia que se dibuje. El fundo se queda y sus subunidades "
        "llevan su nombre.",
        herramienta=True,
    ),
    Accion(
        "siembra",
        "Líneas y plantas del cultivo",
        "siembra",
        "Traza el marco de plantación dentro de una subunidad, alineado con la "
        "línea de referencia que se dibuje.",
        herramienta=True,
    ),
    Accion(
        "sector_siembra",
        "Subunidad con líneas y plantas",
        "siembra",
        "Dibuja el lindero de una subunidad, con autoensamblado, y al cerrarlo traza "
        "dentro las líneas de siembra y las plantas. Las líneas siguen el primer "
        "lado dibujado.",
        herramienta=True,
    ),
    Accion(
        "disenar_subunidades",
        "Diseñar subunidades…",
        "portalateral",
        "Propone en cuántas subunidades dividir un área para cumplir la tolerancia "
        "de caudal y dónde va el portalateral de cada una, compara las opciones y "
        "dibuja la elegida con sus laterales.",
    ),
    Accion(
        "diseno_automatico",
        "Diseño automático (portalaterales, laterales y matriz)…",
        "portalateral",
        "Con las subunidades y la fuente: diseña de una vez los portalaterales y "
        "laterales de las subunidades marcadas y la matriz que los une a la fuente "
        "por los linderos, con su diámetro económico por turnos.",
    ),
    Accion(
        "revisar_predios",
        "Revisar fundos y subunidades",
        "verificar",
        "Busca subunidades que se salen de su fundo o se superponen, subunidades "
        "sin fundo, portalaterales que riegan en dos subunidades y emisores fuera "
        "de toda subunidad.",
    ),
    Accion(
        "separar_ids",
        "Separar subunidades con el mismo id",
        "sector",
        "Da su propio id (L1-S7a, L1-S7b…) a cada polígono que comparte id con otro, "
        "como los que deja la herramienta de partir de QGIS, y vuelve a medir su área.",
    ),
    Accion(
        "capa_subunidades",
        "Área regada por portalateral",
        "subunidad",
        "Dibuja el área que riega cada portalateral (con sus laterales) en "
        "riego_subunidades, con su nombre, subunidad, fundo, caudal y área. Se "
        "rehace desde la red; los turnos por portalateral la pintan por turno.",
    ),
    Accion(
        "copiar_sectores",
        "Copiar subunidades de otra capa…",
        "sector",
        "Trae como subunidades de riego los polígonos de otra capa (parcelas del "
        "catastro u otro plano), con su nombre y su orden desde un campo o puestos solos.",
    ),
    Accion(
        "ordenar_sectores",
        "Ordenar y numerar subunidades…",
        "turnos",
        "Ordena las subunidades por un campo o por su posición en el terreno y las "
        "renumera; los turnos pueden seguir ese orden.",
    ),
    Accion(
        "lateral",
        "Dibujar lateral",
        "lateral",
        "Lateral con sus emisores al espaciamiento del panel.",
        herramienta=True,
    ),
    Accion(
        "portalateral",
        "Dibujar portalateral",
        "portalateral",
        "Portalateral con sus salidas y los laterales que cuelgan de cada una.",
        herramienta=True,
    ),
    Accion(
        "tuberia",
        "Dibujar tubería de conducción",
        "tuberia",
        "Matriz, secundaria o impulsión: una tubería sin emisores.",
        herramienta=True,
    ),
    # --- elementos ---------------------------------------------------
    Accion(
        "bomba",
        "Dibujar bomba",
        "bomba",
        "Dos clics: succión e impulsión. Lleva la curva H-Q del panel.",
        herramienta=True,
    ),
    Accion(
        "fuente",
        "Colocar reservorio",
        "reservorio",
        "Reservorio, canal o cisterna: el origen del agua por gravedad.",
        herramienta=True,
    ),
    Accion(
        "tanque",
        "Colocar tanque",
        "tanque",
        "Depósito con nivel: un clic donde está. Se le piden los niveles y el "
        "diámetro, y sale en el .INP como TANK.",
        herramienta=True,
    ),
    Accion(
        "valvula",
        "Dibujar válvula",
        "valvula",
        "Dos clics sobre la tubería que regula: en EPANET la válvula es un "
        "tramo, no un nodo. PRV, PSV, PBV, FCV, TCV, GPV o PCV.",
        herramienta=True,
    ),
    Accion(
        "emisor",
        "Colocar emisor suelto",
        "emisor",
        "Un emisor aislado, fuera de un lateral.",
        herramienta=True,
    ),
    # --- cálculo -----------------------------------------------------
    Accion(
        "verificar",
        "Verificar red",
        "verificar",
        "Lista los problemas de topología y de datos, y lleva a cada uno.",
    ),
    Accion(
        "dimensionar",
        "Predimensionar por velocidad",
        "dimensionar",
        "Asigna a cada tubería el diámetro del catálogo que cumple la velocidad.",
    ),
    Accion(
        "presion_conduccion",
        "Agrandar la conducción por presión…",
        "dimensionar",
        "Con la red calculada (por turnos) y la bomba que tiene, agranda los tramos de "
        "conducción más rentables del camino de cada subunidad que no llega a su "
        "presión, hasta que lleguen todas, y vuelve a calcular.",
    ),
    Accion(
        "calcular_epanet",
        "Calcular con EPANET",
        "epanet",
        "Resuelve con el motor EPANET instalado.",
    ),
    Accion(
        "calcular_interno",
        "Calcular (solver interno)",
        "calcular",
        "Resuelve la red ramificada sin salir de QGIS.",
    ),
    Accion(
        "turnos",
        "Turnos de riego…",
        "turnos",
        "Reparte las subunidades (o los portalaterales) en turnos que quepan en el caudal "
        "disponible, da el cronograma y calcula la red turno por turno.",
    ),
    Accion(
        "programa_riego",
        "Programa de riego…",
        "programa",
        "Guarda en Excel el programa para el operador: cada turno con su día, hora de "
        "inicio y fin, lo que hay que abrir (subunidades e hidrantes), caudal y "
        "presión; y una hoja con cada válvula y su turno.",
    ),
    Accion(
        "adt",
        "Calcular ADT",
        "adt",
        "Altura dinámica total desglosada y punto de funcionamiento de la bomba.",
    ),
    Accion(
        "insertar_bomba",
        "Elegir e insertar bomba…",
        "bomba",
        "Elige la bomba por la ADT (catálogo, a medida o la del panel), la pone entre la "
        "fuente y la primera tubería con el cabezal detrás y vuelve a calcular con EPANET.",
    ),
    Accion(
        "comparar",
        "Comparar DDA y PDA",
        "comparar",
        "Calcula la red por demanda y dependiente de la presión, y dice por "
        "subunidad cuánto caudal deja de entregar cuando la presión no alcanza.",
    ),
    # --- proyecto ----------------------------------------------------
    Accion(
        "parametros",
        "Parámetros del proyecto…",
        "parametros",
        "Autoensamblado, criterios de cálculo, catálogos, datos de bombeo y "
        "cabezal. Se guardan en el proyecto.",
    ),
    Accion(
        "crear_capas",
        "Crear capas del proyecto…",
        "capas",
        "Crea red_nodos, red_tramos y riego_sectores en un GeoPackage.",
    ),
    Accion(
        "proyecto_ejemplo",
        "Proyecto de ejemplo (6 ha)…",
        "subunidad",
        "Crea un proyecto nuevo con un fundo de 6 ha en 4 subunidades de 1,5 ha, "
        "cada una en su turno, con reservorio, bomba, matriz y goteo ya dibujados. "
        "Para aprender el plugin o probarlo sin tocar un proyecto propio.",
    ),
    Accion(
        "ayuda_motor",
        "Motor EPANET (opcional)…",
        "epanet",
        "Dice qué motor de cálculo usa el plugin y, si falta EPANET, cómo "
        "instalarlo (paquete epyt) y cuándo conviene.",
    ),
    Accion(
        "crear_sectores",
        "Crear capa de subunidades",
        "sector",
        "Añade riego_sectores (las subunidades) a un proyecto que ya tenía las otras dos capas.",
    ),
    Accion(
        "crear_lotes",
        "Crear capa de fundos",
        "predio",
        "Añade riego_lotes (los fundos) al GeoPackage del proyecto. Si queda "
        "la capa riego_predio de la 0.43, pasa sus polígonos.",
    ),
    Accion(
        "ordenar_capas",
        "Ordenar capas",
        "capas",
        "Pone las capas del plugin en sus grupos, de arriba abajo: Presentación, "
        "Resultados (turnos, red completa, verificación), Plano de obra, Red, Base (el "
        "MDE y las capas CAD) y Catálogos. Las demás capas no se tocan.",
    ),
    Accion(
        "sanear",
        "Sanear topología (nodo_ini / nodo_fin)",
        "sanear",
        "Rellena identificadores, extremos y longitudes a partir del dibujo.",
    ),
    Accion(
        "cotas",
        "Muestrear cotas en los nodos",
        "cotas",
        "Toma la cota de cada nodo del modelo de elevación elegido en el panel.",
    ),
    Accion(
        "enganche",
        "Comprobar autoensamblado",
        "enganche",
        "Informa de si el enganche quedó activo sobre las capas del plugin.",
    ),
    Accion(
        "autoprueba",
        "Autoprueba del plugin en este QGIS",
        "verificar",
        "Dibuja, calcula, deshace y abre los diálogos en un GeoPackage temporal, sin "
        "tocar su proyecto, y da un informe para enviar si algo falla en esta versión "
        "de QGIS.",
    ),
    Accion(
        "agronomia",
        "Diseño agronómico…",
        "agronomia",
        "De la ETo y el Kc al caudal del emisor, el tiempo de riego y los turnos.",
    ),
    Accion(
        "ficha_bomba",
        "Curva de la bomba desde ficha técnica…",
        "bomba",
        "Tabla con los puntos de la ficha del fabricante, su rendimiento y su NPSH.",
    ),
    Accion(
        "formularios",
        "Mejorar formularios de edición",
        "formulario",
        "Pestañas, alias y unidades en el formulario de atributos de las capas.",
    ),
    # --- edición -----------------------------------------------------
    Accion(
        "emisores",
        "Configurar emisores (goteo, microaspersión, aspersión)…",
        "emisores_sector",
        "Cambia el modelo o el caudal de los emisores ya dibujados, según el tipo "
        "de riego: en una o varias subunidades, en los seleccionados o en todo el "
        "proyecto.",
    ),
    Accion(
        "longitud",
        "Ajustar longitud del tramo…",
        "longitud",
        "Estira o acorta el tramo seleccionado arrastrando lo que cuelga de él.",
    ),
    Accion(
        "repetir",
        "Repetir lateral…",
        "repetir",
        "Copia el lateral seleccionado N veces a lo largo del portalateral.",
    ),
    Accion(
        "borrar_lateral",
        "Borrar lateral completo",
        "borrar",
        "Clic en un tramo: borra el lateral entero con sus emisores.",
        herramienta=True,
    ),
    Accion(
        "vaciar_subunidad",
        "Borrar la red de una subunidad",
        "borrar",
        "Clic dentro de una subunidad: borra sus portalaterales, laterales y emisores.",
        herramienta=True,
    ),
    Accion(
        "invertir",
        "Invertir sentido del tramo",
        "invertir",
        "Clic en un tramo: intercambia nodo inicial y final, y da la vuelta al dibujo.",
        herramienta=True,
    ),
    Accion(
        "partir",
        "Partir tramo",
        "partir",
        "Clic sobre una tubería: inserta un nodo ahí y la parte en dos.",
        herramienta=True,
    ),
    Accion(
        "unir",
        "Unir tramos en un nodo",
        "unir",
        "Clic en un nodo de paso: funde los dos tramos que se tocan en él.",
        herramienta=True,
    ),
    Accion(
        "diametro_laterales",
        "Cambiar diámetro de laterales…",
        "lateral",
        "Clic en un lateral ya dibujado: compara los diámetros del catálogo para "
        "ese lateral, su subunidad o todos los iguales, y cambia la tubería.",
        herramienta=True,
    ),
    Accion(
        "terciaria",
        "Redimensionar terciaria (portalateral)…",
        "terciaria",
        "Clic en un portalateral ya dibujado: le pone tubería de nuevo, telescópica "
        "o de diámetro único, con el caudal que tiene ahora.",
        herramienta=True,
    ),
    # --- análisis ----------------------------------------------------
    Accion(
        "perfil",
        "Perfil longitudinal",
        "perfil",
        "Clic en un tramo: terreno y línea piezométrica desde la fuente hasta él.",
        herramienta=True,
    ),
    Accion(
        "perfil_conduccion",
        "Perfil de la conducción (ruta crítica)",
        "perfil",
        "De la fuente al emisor del turno crítico: terreno, piezométrica de cada turno, "
        "la red parada con la bomba en cierre, la envolvente del golpe de ariete, lo que "
        "aguanta la clase de cada tubería y las ventosas.",
    ),
    Accion(
        "panel_resultados",
        "Resultados del cálculo",
        "resultados",
        "Abre el panel en la pestaña Cálculo (resumen, emisores, tramos, subunidades, "
        "turnos y bomba); si ya está ahí, lo oculta.",
    ),
    Accion(
        "presentacion",
        "Presentación de la red (filtro por turno y rótulos)…",
        "resultados",
        "Salidas ▸ Presentación, en el panel: ver solo la red matriz, filtrarla por turno y rotular tuberías "
        "(velocidad, caudal, pérdida por km…) y nudos (presión, cota, carga); o ver los "
        "turnos de riego, cada uno de un color, con la matriz en gris.",
    ),
    Accion(
        "capas_resultados",
        "Capas de resultados…",
        "resultados",
        "Rehace el grupo «Resultados» con presión, velocidad, gradiente y caudal.",
    ),
    Accion(
        "radio_mojado",
        "Radio de mojado de los aspersores",
        "radio_mojado",
        "Muestra u oculta, alrededor de cada aspersor o microaspersor, el círculo que "
        "moja según el radio del catálogo, para ver el solape y los rincones secos. "
        "Es la capa de nodos con otro símbolo: se guarda con el proyecto y no toca la red.",
    ),
    Accion(
        "etiquetas",
        "Etiquetas y sentido del flujo…",
        "etiquetas",
        "Escribe caudal, velocidad o presión sobre los elementos del grupo "
        "«Resultados», y añade la flecha del sentido del flujo.",
    ),
    Accion(
        "quitar_resultados",
        "Cerrar las capas de resultados",
        "resultados_off",
        "Quita el grupo «Resultados» del panel de capas. No borra ningún dato.",
    ),
    Accion(
        "presiones",
        "Presión nominal y golpe de ariete…",
        "ariete",
        "Compara cada tubería con su clase, en marcha y con la bomba en cierre, "
        "y estima el golpe de ariete por parada de bomba y cierre de válvula.",
    ),
    Accion(
        "ventosas",
        "Ventosas y purgas…",
        "perfil",
        "Ventosa en cada punto alto de la conducción, a la salida de la bomba, en "
        "los cambios de pendiente y en los tramos largos; purga en los puntos "
        "bajos. Lo saca del perfil del MDE y lo deja en una capa.",
    ),
    Accion(
        "subunidades",
        "Subunidades y tolerancia de caudal",
        "emisores_sector",
        "Comprueba cada subunidad contra la variación de caudal admisible: "
        "reparte la variación de presión entre lateral y portalateral, dice qué "
        "presión necesita la entrada y cuánto podría medir el lateral.",
    ),
    Accion(
        "lavado",
        "Lavado de laterales",
        "lateral",
        "Abriendo el final de cada lateral, ¿llega el agua a 0.3 m/s para arrastrar "
        "los sedimentos? Presión que necesita la entrada y en cuántos grupos lavar.",
    ),
    Accion(
        "reguladoras",
        "Reguladoras de presión…",
        "valvula",
        "Propone una válvula reductora con su consigna a la entrada de cada "
        "subunidad a la que le sobra presión, y calcula la red con ellas.",
    ),
    Accion(
        "ubicar_valvulas",
        "Ubicar válvulas en las subunidades…",
        "valvula",
        "Pone una válvula (reductora, sostenedora, rompedora o limitadora de caudal) "
        "a la entrada de las subunidades que elija, con su consigna, y vuelve a "
        "calcular con EPANET. Con dos subunidades en un hidrante, una para cada una.",
    ),
    Accion(
        "clases",
        "Clase de tubería: subir donde no cumple…",
        "verificar",
        "Para cada tubería que trabaja por encima de su presión nominal, la clase más baja "
        "del catálogo (mismo material y diámetro) que sí aguanta, en marcha, con la red "
        "parada o con el golpe de ariete simulado, con el costo de más. Puede aplicarla.",
    ),
    Accion(
        "alivio",
        "Válvula de alivio: dónde y a cuánto…",
        "verificar",
        "Propone en qué nudo de la conducción poner una válvula de alivio y su tarado, "
        "para que con la red parada y la bomba en cierre las tuberías no pasen su clase, "
        "y dice cuántas quedan por subir de clase. Puede dejarlas en los parámetros.",
    ),
    Accion(
        "simular_ariete",
        "Golpe de ariete: simular la parada de la bomba…",
        "perfil",
        "Simula el transitorio por el método de las características sobre la conducción, "
        "con la protección elegida (calderín, ventosas anti-golpe): presiones máxima y "
        "mínima punto a punto, separación de columna, y la envolvente en el perfil.",
    ),
    Accion(
        "protecciones",
        "Golpe de ariete: comparar protecciones…",
        "perfil",
        "Simula la parada de la bomba turno por turno con más ventosas, un tanque "
        "unidireccional y un volante de inercia, los dimensiona y los compara con la "
        "línea sin protección.",
    ),
    Accion(
        "revisar_cabezal",
        "Revisar el cabezal…",
        "dimensionar",
        "Lo que pierde cada equipo del cabezal limpio y sucio al caudal de diseño, lo que "
        "cuesta cada metro de pérdida al año, qué se puede ahorrar y la batería de filtros "
        "de arena que pide el caudal.",
    ),
    Accion(
        "variador",
        "Bomba con variador de velocidad…",
        "dimensionar",
        "Energía de la bomba turno por turno a velocidad fija y con variador de "
        "frecuencia (la velocidad justa para la ADT de cada turno), lo que se ahorra al "
        "año y en cuánto se paga el variador.",
    ),
    Accion(
        "escenario_variador",
        "Escenario con variador: rpm, Hz y presiones por turno…",
        "dimensionar",
        "La bomba a velocidad fija y con variador de frecuencia, turno por turno: el giro, "
        "las rpm y los Hz que se programan, y las presiones de trabajo que quedan (salida "
        "de la bomba, máxima de la red, mínima en los emisores y tramos sobre su clase). "
        "No cambia el cálculo del proyecto.",
    ),
    Accion(
        "importar_bombas",
        "Importar curvas de bombas (CSV)…",
        "dimensionar",
        "Curvas de otros fabricantes desde un CSV (modelo, q_ls, h_m y, si las hay, "
        "eficiencia, kw, marca): entran en la selección de bombas de la ADT.",
    ),
    Accion(
        "costos",
        "Costos y energía…",
        "dimensionar",
        "Inversión, energía de bombeo y costo anual equivalente; compara cada "
        "tramo de la conducción con su diámetro económico.",
    ),
    Accion(
        "optimizar",
        "Optimizar diámetros de la red…",
        "dimensionar",
        "Elige los diámetros de la conducción todos a la vez: la menor inversión con "
        "la presión que pide cada subunidad o, con bombeo, el menor costo anual entre "
        "tubería y energía.",
    ),
    Accion(
        "plano",
        "Plano del proyecto…",
        "perfil",
        "Composición de impresión con la planta a escala, la leyenda, el cuadro de "
        "tuberías, el cajetín y el perfil hasta el nodo crítico, lista para el PDF.",
    ),
    Accion(
        "metrado",
        "Metrado de materiales…",
        "metrado",
        "Tuberías por clase y diámetro, emisores, válvulas y accesorios, por "
        "subunidad y con costo. Se guarda en Excel o CSV.",
    ),
    Accion(
        "memoria",
        "Memoria de cálculo…",
        "memoria",
        "Criterios, agronomía, resultados, turnos, ADT, cabezal, variador, presiones, "
        "golpe de ariete (estimado y simulado) y metrado en un documento PDF u ODT "
        "(se abre en Word).",
    ),
    Accion(
        "actualizar_memoria",
        "Actualizar la memoria",
        "memoria",
        "Reescribe la memoria de cálculo donde se guardó la última vez, con los "
        "resultados del último cálculo, sin preguntar dónde.",
    ),
    Accion(
        "exportar_inp",
        "Exportar .INP",
        "inp",
        "Escribe el archivo de EPANET con la red tal como está.",
    ),
    Accion(
        "exportar_cad",
        "Exportar a AutoCAD (.dxf)…",
        "cad",
        "Escribe un DXF con una capa por cada cosa: tuberías por tipo con su diámetro, "
        "válvulas, bomba y cabezal, subunidades por turno, emisores y curvas de nivel. "
        "De toda la red, de un turno o de lo seleccionado en el mapa.",
    ),
]

# ---------------------------------------------------------------------------
# Menú principal por etapas (0.83)
# ---------------------------------------------------------------------------
#
# El menú «AGROFT Riego» de QGIS era una lista plana de casi ochenta
# entradas. Ahora va en submenús, uno por etapa del diseño y en el orden del
# curso, y cada acción vive en una sola etapa. La barra de herramientas no
# cambia todavía: sus menús siguen saliendo de `grupo`.
#
# (clave, título del submenú, acciones en orden; "|" es un separador)
ETAPAS = (
    ("agronomia", "&1. Agronomía", (
        "agronomia",
    )),
    ("trazado", "&2. Trazado", (
        "lote", "copiar_lotes", "|",
        "sector", "sectorizar", "siembra", "sector_siembra", "copiar_sectores",
        "ordenar_sectores", "separar_ids", "revisar_predios", "|",
        "disenar_subunidades", "diseno_automatico", "|",
        "lateral", "portalateral", "tuberia", "|",
        "emisores", "longitud", "repetir", "borrar_lateral", "vaciar_subunidad", "invertir",
        "partir", "unir",
        "terciaria", "|",
        "capa_subunidades",
    )),
    ("elementos", "&3. Elementos y diámetros", (
        "bomba", "fuente", "tanque", "valvula", "emisor", "|",
        "cotas", "enganche", "|",
        "dimensionar", "diametro_laterales", "presion_conduccion", "|",
        "insertar_bomba", "ficha_bomba", "importar_bombas",
    )),
    ("calculo", "&4. Cálculo", (
        "verificar", "|",
        "calcular_epanet", "calcular_interno", "turnos", "|",
        "adt", "programa_riego", "comparar", "variador", "escenario_variador", "|",
        "panel_resultados",
    )),
    ("verificacion", "&5. Verificación", (
        "perfil", "perfil_conduccion", "|",
        "subunidades", "lavado", "radio_mojado", "|",
        "presiones", "clases", "alivio", "simular_ariete", "protecciones", "ventosas", "|",
        "reguladoras", "ubicar_valvulas", "revisar_cabezal",
    )),
    ("salidas", "&6. Salidas", (
        "presentacion", "capas_resultados", "etiquetas", "quitar_resultados", "|",
        "costos", "optimizar", "|",
        "plano", "metrado", "memoria", "actualizar_memoria", "|",
        "exportar_inp", "exportar_cad",
    )),
    ("proyecto", "&Proyecto", (
        "panel", "parametros", "|",
        "crear_capas", "proyecto_ejemplo", "crear_sectores", "crear_lotes", "ordenar_capas", "|",
        "sanear", "formularios", "ayuda_motor", "autoprueba",
    )),
)

#: etapa de cada acción: clave -> clave de la etapa
ETAPA_DE: Dict[str, str] = {
    c: etapa for etapa, _t, claves in ETAPAS for c in claves if c != "|"
}
#: acciones de cada etapa, sin separadores
ETAPAS_CLAVES: Dict[str, tuple] = {
    e: tuple(c for c in claves if c != "|") for e, _t, claves in ETAPAS
}
#: título legible de cada etapa (sin el & del atajo de menú)
TITULO_ETAPA: Dict[str, str] = {e: t.replace("&", "") for e, t, _c in ETAPAS}



def titulo_etapa(etapa: str) -> str:
    """El nombre de la etapa («5. Verificación») en el idioma del plugin."""
    return tr(dict((e, t) for e, t, _c in ETAPAS)[etapa]).replace("&", "")


# cada acción lleva como grupo su etapa: el grupo es el botón de la barra
ACCIONES = [replace(a, grupo=ETAPA_DE[a.clave]) for a in ACCIONES]
POR_CLAVE: Dict[str, Accion] = {a.clave: a for a in ACCIONES}
HERRAMIENTAS = tuple(a.clave for a in ACCIONES if a.herramienta)

#: Botón de cada etapa en la barra: nombre (tooltip, o junto al icono si se
#: piden los nombres) y la acción que hace el clic al empezar.
#:
#: Con acción (Agronomía y las dos paletas de dibujo, Trazado y Elementos), el
#: clic repite la última elegida, el icono la muestra y la flecha abre el menú.
#: Con None, el botón lleva el icono fijo de la etapa y el clic abre el menú,
#: como los desplegables de QGISRed.
BOTONES_ETAPA: Dict[str, tuple] = {
    "agronomia": ("Agronomía", "agronomia"),
    "trazado": ("Trazado", "sector"),
    "elementos": ("Elementos", "bomba"),
    "calculo": ("Cálculo", None),
    "verificacion": ("Verificación", None),
    "salidas": ("Salidas", None),
    "proyecto": ("Proyecto", None),
}

#: Icono fijo del botón que solo abre el menú
ICONO_MENU = {
    "calculo": "epanet",
    "verificacion": "perfil",
    "salidas": "resultados",
    "proyecto": "parametros",
}

#: Orden de la barra: una clave suelta, "|" separador o ("etapa", clave).
#: Sueltas, las tres de dibujar que se usan con la mano en el ratón y el panel.
DISPOSICION = (
    "panel",
    "|",
    ("etapa", "agronomia"),
    "|",
    ("etapa", "trazado"),
    "lateral",
    "portalateral",
    "tuberia",
    "|",
    ("etapa", "elementos"),
    "|",
    ("etapa", "calculo"),
    "|",
    ("etapa", "verificacion"),
    "|",
    ("etapa", "salidas"),
    "|",
    ("etapa", "proyecto"),
)

#: en QgsSettings: ¿la barra lleva el nombre de cada etapa junto al icono?
#: Por omisión no: solo iconos, como QGISRed (la 0.84.0 los ponía y la barra
#: medía 950 px). Clave nueva para no heredar lo guardado por la 0.84.0.
AJUSTE_NOMBRES = "agroft_hidraulica/barra/nombres_etapas_v2"

#: Atajos por omisión. Se registran en Configuración ▸ Atajos de teclado de
#: QGIS, donde se pueden cambiar. Elegidos libres en QGIS 4.2 (F5 es
#: «Actualizar», Ctrl+Alt+P la consola de Python, Ctrl+Shift+A «Medir áreas»).
ATAJOS: Dict[str, str] = {
    "panel": "Alt+0",
    "sector": "Ctrl+Alt+S",
    "lateral": "Ctrl+Alt+L",
    "portalateral": "Ctrl+Alt+K",
    "tuberia": "Ctrl+Alt+J",
    "verificar": "Shift+F9",
    "calcular_epanet": "F9",
    "panel_resultados": "Ctrl+F9",
    "perfil_conduccion": "F8",
}

#: Alt+número abre el menú de la etapa donde está el ratón
ATAJOS_ETAPA: Dict[str, str] = {
    "agronomia": "Alt+1",
    "trazado": "Alt+2",
    "elementos": "Alt+3",
    "calculo": "Alt+4",
    "verificacion": "Alt+5",
    "salidas": "Alt+6",
    "proyecto": "Alt+7",
}

#: prefijo del plugin en el buscador de QGIS (Ctrl+K): «ag perfil»
PREFIJO_BUSQUEDA = "ag"


def _normalizar(texto: str) -> str:
    """Minúsculas y sin tildes: «cálculo» y «calculo» son lo mismo al buscar."""
    import unicodedata

    t = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


@dataclass(frozen=True)
class Entrada:
    """Lo que el buscador sabe de una acción (solo texto: corre en otro hilo)."""

    clave: str
    titulo: str
    ayuda: str
    etapa: str
    atajo: str = ""


def entradas_busqueda(atajos: Optional[Dict[str, str]] = None) -> List[Entrada]:
    """Una entrada por acción, en el orden de las etapas."""
    atajos = ATAJOS if atajos is None else atajos
    out = []
    for etapa, _t, claves in ETAPAS:
        for c in claves:
            if c == "|":
                continue
            a = POR_CLAVE[c]
            out.append(Entrada(c, tr(a.titulo).rstrip("…").strip(), tr(a.ayuda),
                               titulo_etapa(etapa), atajos.get(c, "")))
    return out


def buscar(texto: str, entradas: List[Entrada], limite: int = 12) -> List[Entrada]:
    """Las acciones cuyo nombre, ayuda o etapa contienen todas las palabras.

    Pesa más lo que está en el nombre, y más aún si el nombre empieza así: «perf»
    da primero «Perfil longitudinal» que «Ventosas y purgas» (que habla del perfil).
    Sin texto, todas en el orden de las etapas.
    """
    palabras = _normalizar(texto).split()
    if not palabras:
        return list(entradas)[:limite] if limite else list(entradas)
    puntuadas = []
    for i, e in enumerate(entradas):
        nombre = _normalizar(e.titulo)
        resto = _normalizar(f"{e.ayuda} {e.etapa} {e.clave}")
        puntos = 0
        for p in palabras:
            if p in nombre:
                puntos += 3
                if nombre.startswith(p) or f" {p}" in nombre:
                    puntos += 2
            elif p in resto:
                puntos += 1
            else:
                puntos = -1
                break
        if puntos > 0:
            puntuadas.append((-puntos, i, e))
    puntuadas.sort()
    salida = [e for _p, _i, e in puntuadas]
    return salida[:limite] if limite else salida


def ruta_icono(nombre: str) -> str:
    return os.path.join(DIR_ICONOS, f"{nombre}.svg")


def icono(nombre: str) -> QIcon:
    return QIcon(ruta_icono(nombre))


class BarraHidraulica(QObject):
    """Arma la barra y emite `pedida(clave)`. No sabe qué hace cada acción."""

    pedida = pyqtSignal(str)

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.barra = None
        self.menu_nombre = "&AGROFT Riego"
        self.acciones: Dict[str, QAction] = {}
        self._botones: List[QToolButton] = []
        self._menus: List[QMenu] = []
        self._desplegables: Dict[str, QToolButton] = {}
        self._ultima: Dict[str, str] = {}
        # menú principal por etapas, sus atajos Alt+n y el «Buscar…»
        self._menus_etapa: Dict[str, QMenu] = {}
        self._acciones_menu: List[QAction] = []
        self._registradas: List[QAction] = []
        self.atajos: Dict[str, str] = {}
        self._accion_buscar: Optional[QAction] = None
        self._nombres_visibles = False

    # -- construcción -------------------------------------------------------

    def construir(self, nombre: str = "AGROFT Riego") -> None:
        self.barra = self.iface.addToolBar(nombre)
        self.barra.setObjectName("AgroftHidraulica")
        try:
            self.barra.setIconSize(QSize(24, 24))
        except (AttributeError, TypeError):
            pass
        ventana = self.iface.mainWindow()

        for spec in ACCIONES:
            # en el idioma del plugin (0.131.0); la clave no cambia
            spec = replace(spec, titulo=tr(spec.titulo), ayuda=tr(spec.ayuda))
            accion = QAction(icono(spec.icono), spec.titulo, ventana)
            accion.setToolTip(f"{spec.titulo}\n{spec.ayuda}" if spec.ayuda else spec.titulo)
            accion.setStatusTip(spec.ayuda or spec.titulo)
            accion.setCheckable(spec.herramienta)
            accion.setObjectName(f"agroft_{spec.clave}")
            accion.triggered.connect(self._disparador(spec.clave))
            self.acciones[spec.clave] = accion
            atajo = self._registrar_atajo(accion, ATAJOS.get(spec.clave, ""))
            if atajo:
                self.atajos[spec.clave] = atajo
                accion.setToolTip(f"{spec.titulo} ({atajo})\n{spec.ayuda}" if spec.ayuda
                                  else f"{spec.titulo} ({atajo})")

        self._construir_menu_principal(ventana)
        self._nombres_visibles = bool(_ajuste(AJUSTE_NOMBRES, False))

        for pieza in DISPOSICION:
            if pieza == "|":
                self.barra.addSeparator()
            elif isinstance(pieza, str):
                self.barra.addAction(self.acciones[pieza])
            else:
                self._boton_etapa(pieza[1])
        self.barra.addSeparator()
        self.barra.addAction(self._accion_buscar)

        # Proyecto ▸ «Nombres de las etapas en la barra»
        nombres = QAction(tr("Nombres de las etapas en la barra"), ventana)
        nombres.setObjectName("agroft_nombres_etapas")
        nombres.setCheckable(True)
        nombres.setChecked(self._nombres_visibles)
        nombres.setToolTip(tr("Sin nombres, la barra lleva solo iconos y ocupa la mitad."))
        nombres.toggled.connect(self.mostrar_nombres)
        menu = self._menus_etapa.get("proyecto")
        if menu is not None:
            menu.addSeparator()
            menu.addAction(nombres)
        self._acciones_menu.append(nombres)

    # -- menú principal por etapas -------------------------------------------

    def _construir_menu_principal(self, ventana) -> None:
        """«AGROFT Riego» con un submenú por etapa, y «Buscar…» arriba."""
        buscar_accion = QAction(_icono_buscar(), tr("Buscar una herramienta…"), ventana)
        buscar_accion.setObjectName("agroft_buscar")
        buscar_accion.setToolTip(tr(
            "Abre el buscador de QGIS (Ctrl+K) con «{prefijo} »: escriba "
            "parte del nombre (perfil, ariete, turnos…) y pulse Enter."
        ).format(prefijo=PREFIJO_BUSQUEDA))
        buscar_accion.triggered.connect(self._abrir_buscador)
        self.iface.addPluginToMenu(self.menu_nombre, buscar_accion)
        self._acciones_menu.append(buscar_accion)
        self._accion_buscar = buscar_accion

        for etapa, titulo, claves in ETAPAS:
            titulo = tr(titulo)
            menu = QMenu(titulo, ventana)
            menu.setObjectName(f"agroft_menu_{etapa}")
            for c in claves:
                if c == "|":
                    if menu.actions() and not menu.actions()[-1].isSeparator():
                        menu.addSeparator()
                else:
                    menu.addAction(self.acciones[c])
            self._menus_etapa[etapa] = menu
            self.iface.addPluginToMenu(self.menu_nombre, menu.menuAction())
            self._acciones_menu.append(menu.menuAction())

            # Alt+n: el menú de la etapa, donde está el ratón
            atajo = ATAJOS_ETAPA.get(etapa, "")
            if atajo:
                limpio = titulo.replace("&", "")
                abrir = QAction(tr("Menú {etapa}").format(etapa=limpio), ventana)
                abrir.setObjectName(f"agroft_abrir_{etapa}")
                abrir.triggered.connect(self._abridor(etapa))
                try:
                    ventana.addAction(abrir)
                except (AttributeError, RuntimeError):
                    pass
                real = self._registrar_atajo(abrir, atajo)
                if real:
                    self.atajos[f"etapa:{etapa}"] = real
                    menu.menuAction().setToolTip(f"{limpio} ({real})")
                self._acciones_menu.append(abrir)

    def _abridor(self, etapa: str):
        def abrir(*_a):
            from qgis.PyQt.QtGui import QCursor

            boton = self._desplegables.get(etapa)
            try:
                if boton is not None and vivo(boton) and boton.isVisible():
                    boton.showMenu()
                    return
            except RuntimeError:
                pass
            menu = self._menus_etapa.get(etapa)
            if menu is not None and vivo(menu):
                menu.popup(QCursor.pos())

        return abrir

    def _abrir_buscador(self, *_a):
        try:
            self.iface.locatorSearch(f"{PREFIJO_BUSQUEDA} ")
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _registrar_atajo(self, accion: QAction, atajo: str) -> str:
        """Lo da de alta en los atajos de QGIS (editable allí); devuelve el que quedó.

        Si el usuario lo cambió en Configuración ▸ Atajos de teclado, QGIS pone
        el suyo. Sin gestor de atajos (pruebas), se pone tal cual.
        """
        if not atajo:
            return ""
        try:
            from qgis.gui import QgsGui

            gestor = QgsGui.shortcutsManager()
            gestor.registerAction(accion, atajo)
            self._registradas.append(accion)
        except Exception:  # noqa: BLE001  sin QgsGui: el atajo, sin más
            try:
                from qgis.PyQt.QtGui import QKeySequence

                accion.setShortcut(QKeySequence(atajo))
            except Exception:  # noqa: BLE001
                silenciado()
                return ""
        try:
            return accion.shortcut().toString() or atajo
        except (AttributeError, RuntimeError):
            return atajo

    def ejecutar(self, clave: str) -> bool:
        """Dispara la acción como si se pulsara (la usa el buscador)."""
        accion = self.acciones.get(clave)
        if accion is None or not vivo(accion) or not accion.isEnabled():
            return False
        accion.trigger()
        return True

    def entradas_busqueda(self) -> List[Entrada]:
        return entradas_busqueda(self.atajos)

    # -- botones de etapa -----------------------------------------------------

    def _boton_etapa(self, etapa: str) -> None:
        """Botón de la etapa: nombre fijo, el icono de la última acción elegida.

        El clic repite esa acción; la flecha abre el menú de la etapa (el mismo
        submenú del menú principal). Si la acción es una herramienta del mapa,
        el botón queda hundido mientras está activa.
        """
        texto, inicial = BOTONES_ETAPA[etapa]
        texto = tr(texto)
        menu = self._menus_etapa[etapa]
        boton = QToolButton(self.barra)
        boton.setObjectName(f"agroft_etapa_{etapa}")
        boton.setText(texto)
        boton.setAccessibleName(titulo_etapa(etapa))
        boton.setMenu(menu)
        boton.setToolButtonStyle(self._estilo_botones())
        self.barra.addWidget(boton)
        self._botones.append(boton)
        self._desplegables[etapa] = boton
        self._menus.append(menu)
        atajo = self.atajos.get(f"etapa:{etapa}", "")
        if inicial is None:
            boton.setIcon(icono(ICONO_MENU.get(etapa, "parametros")))
            boton.setPopupMode(_modo_menu(boton))
            boton.setToolTip(f"{titulo_etapa(etapa)}" + (f" ({atajo})" if atajo else "")
                             + "\n" + tr("Clic: abre el menú de la etapa."))
            return
        boton.setPopupMode(_modo_desplegable(boton))
        if any(POR_CLAVE[c].herramienta for c in ETAPAS_CLAVES[etapa]):
            boton.setCheckable(True)
        boton.clicked.connect(self._repetir(etapa))
        menu.triggered.connect(self._recordar(etapa))
        self._elegir_en_boton(etapa, inicial)

    def _estilo_botones(self):
        return _estilo_texto_e_icono() if self._nombres_visibles else _estilo_solo_icono()

    def mostrar_nombres(self, visibles: bool) -> None:
        """Nombres de las etapas junto al icono, o solo iconos."""
        self._nombres_visibles = bool(visibles)
        _guardar_ajuste(AJUSTE_NOMBRES, self._nombres_visibles)
        estilo = self._estilo_botones()
        for boton in self._desplegables.values():
            if vivo(boton):
                try:
                    boton.setToolButtonStyle(estilo)
                except RuntimeError:
                    pass

    def _repetir(self, etapa: str):
        def repetir(*_a):
            clave = self._ultima.get(etapa)
            accion = self.acciones.get(clave)
            if accion is not None and vivo(accion):
                accion.trigger()
            self._sincronizar(etapa)

        return repetir

    def _recordar(self, etapa: str):
        def recordar(accion):
            for clave, a in self.acciones.items():
                if a is accion:
                    if ETAPA_DE.get(clave) == etapa:
                        self._elegir_en_boton(etapa, clave)
                    return

        return recordar

    def _elegir_en_boton(self, etapa: str, clave: str) -> None:
        """Deja `clave` como la acción del clic en el botón de la etapa."""
        boton = self._desplegables.get(etapa)
        accion = self.acciones.get(clave)
        if boton is None or accion is None or not vivo(boton):
            return
        self._ultima[etapa] = clave
        boton.setIcon(accion.icon())
        texto = accion.text().rstrip("…")
        atajo = self.atajos.get(clave, "")
        atajo_menu = self.atajos.get(f"etapa:{etapa}", "")
        boton.setToolTip(
            f"{titulo_etapa(etapa)}\n" + tr("Clic: {accion}").format(accion=texto)
            + (f" ({atajo})" if atajo else "")
            + "\n" + tr("La flecha abre el menú de la etapa")
            + (f" ({atajo_menu})" if atajo_menu else "") + ".")
        self._sincronizar(etapa)

    def _sincronizar(self, etapa: str) -> None:
        """El botón hundido si la acción que repite es la herramienta activa."""
        boton = self._desplegables.get(etapa)
        if boton is None or not vivo(boton):
            return
        try:
            if not boton.isCheckable():
                return
            accion = self.acciones.get(self._ultima.get(etapa))
            activa = bool(accion is not None and vivo(accion) and accion.isCheckable()
                          and accion.isChecked())
            boton.setChecked(activa)
        except RuntimeError:
            pass

    def ultima(self, etapa: str) -> Optional[str]:
        return self._ultima.get(etapa)

    def _disparador(self, clave: str):
        """Cierre con nombre: un lambda por acción no se podría desconectar."""

        def disparar(*_args):
            self.pedida.emit(clave)

        return disparar

    # -- estado -------------------------------------------------------------

    def marcar(self, clave: Optional[str]) -> None:
        """Deja marcada solo la herramienta indicada (None = ninguna).

        Si la herramienta vive en un botón con desplegable, el botón pasa a
        mostrarla: así se ve cuál está en curso aunque se eligiera del menú.
        """
        spec = POR_CLAVE.get(clave) if clave else None
        if spec is not None and spec.grupo in self._desplegables:
            self._ultima[spec.grupo] = clave
        for nombre in HERRAMIENTAS:
            accion = self.acciones.get(nombre)
            if accion is None or not vivo(accion):
                continue
            try:
                accion.setChecked(nombre == clave)
            except RuntimeError:
                continue
        if spec is not None and spec.grupo in self._desplegables:
            self._elegir_en_boton(spec.grupo, clave)
        for etapa in self._desplegables:
            self._sincronizar(etapa)

    def habilitar(self, claves, activo: bool = True) -> None:
        for clave in claves:
            accion = self.acciones.get(clave)
            if accion is not None and vivo(accion):
                try:
                    accion.setEnabled(activo)
                except RuntimeError:
                    continue

    def traducir_interfaz(self) -> int:
        """Lo que quede en español en la barra y sus menús, al idioma del plugin."""
        from . import idioma as idioma_mod

        return idioma_mod.traducir(self.barra, *self._menus_etapa.values(),
                                   *self._acciones_menu)

    # -- desmontaje ---------------------------------------------------------

    def quitar(self) -> None:
        """Deja QGIS como estaba: sin barra, sin menú y sin acciones vivas."""
        try:
            from qgis.gui import QgsGui

            gestor = QgsGui.shortcutsManager()
            for accion in self._registradas:
                if vivo(accion):
                    gestor.unregisterAction(accion)
        except Exception:  # noqa: BLE001
            silenciado()
            pass
        self._registradas = []
        ventana = None
        try:
            ventana = self.iface.mainWindow()
        except (AttributeError, RuntimeError):
            pass
        for accion in self._acciones_menu:
            if not vivo(accion):
                continue
            try:
                self.iface.removePluginMenu(self.menu_nombre, accion)
            except (AttributeError, RuntimeError):
                pass
            if ventana is not None:
                try:
                    ventana.removeAction(accion)
                except (AttributeError, RuntimeError, TypeError):
                    pass
        self._acciones_menu = []
        for menu in self._menus_etapa.values():
            try:
                menu.deleteLater()
            except RuntimeError:
                pass
        self._menus_etapa = {}
        self.atajos = {}
        for clave, accion in list(self.acciones.items()):
            if not vivo(accion):
                continue
            try:
                accion.triggered.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self.iface.removePluginMenu(self.menu_nombre, accion)
            except (AttributeError, RuntimeError):
                pass
            try:
                accion.deleteLater()
            except RuntimeError:
                pass
            self.acciones.pop(clave, None)
        for menu in self._menus:
            try:
                menu.deleteLater()
            except RuntimeError:
                pass
        self._menus = []
        self._botones = []
        self._desplegables = {}
        if self.barra is not None and vivo(self.barra):
            try:
                self.barra.deleteLater()
            except RuntimeError:
                pass
        self.barra = None


def _modo_menu(boton: QToolButton):
    """Modo «solo menú», con el nombre que tenga en esta versión de Qt."""
    modo = getattr(QToolButton, "InstantPopup", None)
    if modo is None:
        modo = getattr(getattr(QToolButton, "ToolButtonPopupMode", object), "InstantPopup", None)
    return modo if modo is not None else boton.popupMode()


def _modo_desplegable(boton: QToolButton):
    """Clic hace la acción, la flecha abre el menú (MenuButtonPopup)."""
    modo = getattr(QToolButton, "MenuButtonPopup", None)
    if modo is None:
        modo = getattr(
            getattr(QToolButton, "ToolButtonPopupMode", object), "MenuButtonPopup", None
        )
    return modo if modo is not None else boton.popupMode()


def _estilo_texto_e_icono():
    from qgis.PyQt.QtCore import Qt

    estilo = getattr(Qt, "ToolButtonTextBesideIcon", None)
    if estilo is None:
        estilo = Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    return estilo


def _estilo_solo_icono():
    from qgis.PyQt.QtCore import Qt

    estilo = getattr(Qt, "ToolButtonIconOnly", None)
    if estilo is None:
        estilo = Qt.ToolButtonStyle.ToolButtonIconOnly
    return estilo


def _ajuste(clave: str, defecto):
    """Valor de QgsSettings; sin QGIS (pruebas), el de por omisión."""
    try:
        from qgis.core import QgsSettings

        valor = QgsSettings().value(clave, defecto)
    except Exception:  # noqa: BLE001
        return defecto
    if isinstance(defecto, bool) and isinstance(valor, str):
        return valor.lower() in ("true", "1", "yes")
    return valor


def _guardar_ajuste(clave: str, valor) -> None:
    try:
        from qgis.core import QgsSettings

        QgsSettings().setValue(clave, valor)
    except Exception:  # noqa: BLE001
        silenciado()
        pass


def _icono_buscar() -> QIcon:
    """La lupa del tema de QGIS; si no la hay, el icono de verificar."""
    try:
        from qgis.core import QgsApplication

        ic = QgsApplication.getThemeIcon("/search.svg")
        if ic is not None and not ic.isNull():
            return ic
    except Exception:  # noqa: BLE001
        silenciado()
        pass
    return icono("verificar")
