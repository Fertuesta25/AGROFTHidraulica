"""Ayuda «?» de cada pestaña del panel: qué se hace en la etapa y con qué.

El texto es puro HTML sencillo (lo pinta un QTextBrowser) y se prueba sin Qt:
cada pestaña del panel tiene su ayuda y cada acción que nombra existe.
"""

from __future__ import annotations

from typing import Dict, Tuple
from ..core.i18n import tr

#: pestaña -> (título, párrafo de qué es, pasos, acciones que cita por clave)
AYUDA: Dict[str, Tuple[str, str, Tuple[str, ...], Tuple[str, ...]]] = {
    "estado": (
        "Estado del proyecto",
        "La lista dice cómo va cada parte del diseño: hecho, con avisos o pendiente. "
        "Un clic en el nombre de un paso lo abre. Debajo, el siguiente paso que conviene "
        "dar, con su botón.",
        (
            "Siga el botón de «Siguiente paso»: el orden es el del curso.",
            "Los pasos opcionales (el fundo, por ejemplo) no frenan el resto.",
            "Ctrl+K y «ag …» buscan cualquier herramienta por su nombre.",
        ),
        (),
    ),
    "agronomia": (
        "1. Agronomía",
        "Del clima y el cultivo al emisor: ETo, Kc, necesidades netas y totales, "
        "lámina, intervalo, tiempo de riego y cuántos turnos caben en la jornada.",
        (
            "Abra «Diseño agronómico…» y complete clima, cultivo, agua y suelo, emisor y "
            "operación.",
            "El convenio de eficiencia (Ea, CU·Ea o CU·(1−K)) cambia las necesidades "
            "totales.",
            "Al aceptar, el resultado queda en esta pestaña y en la memoria de cálculo.",
        ),
        ("agronomia",),
    ),
    "trazado": (
        "2. Trazado",
        "El dibujo de la red: fundo, subunidades, laterales, portalaterales y la "
        "conducción. Aquí salen las opciones de la herramienta activa.",
        (
            "Dibuje o copie las subunidades (Ctrl+Alt+S), o divida el fundo.",
            "Lateral (Ctrl+Alt+L), portalateral (Ctrl+Alt+K) y tubería (Ctrl+Alt+J): "
            "las opciones de cada una aparecen aquí mientras dibuja.",
            "«Diseñar subunidades» y «Diseño automático» proponen el trazado por usted.",
            "Esc o «Terminar» sueltan la herramienta.",
        ),
        ("sector", "lateral", "portalateral", "tuberia", "disenar_subunidades",
         "diseno_automatico"),
    ),
    "elementos": (
        "3. Elementos y diámetros",
        "La fuente, la bomba y las válvulas, las cotas del MDE y el diámetro de "
        "cada tubería.",
        (
            "Coloque el reservorio o tanque y dibuje la bomba con su curva H-Q.",
            "Muestree las cotas en los nodos desde el MDE elegido en Trazado.",
            "Predimensione por velocidad; con la red calculada, agrande la conducción "
            "por presión o elija e inserte la bomba por la ADT.",
        ),
        ("fuente", "bomba", "cotas", "dimensionar", "insertar_bomba"),
    ),
    "calculo": (
        "4. Cálculo",
        "La red resuelta: presiones, caudales, velocidades, uniformidad, turnos y "
        "bomba. Las tablas se ordenan y filtran, y un doble clic lleva al elemento.",
        (
            "Verifique la red (Shift+F9) antes de calcular.",
            "Reparta los turnos y calcule con EPANET (F9), turno por turno.",
            "La ADT y el punto de la bomba salen solos en la página Bomba.",
        ),
        ("verificar", "turnos", "calcular_epanet", "adt"),
    ),
    "verificacion": (
        "5. Verificación",
        "Lo que hay que revisar antes de firmar: válvulas de cada subunidad, presión "
        "nominal y golpe de ariete, ventosas, lavado, tolerancia de caudal.",
        (
            "Válvulas: presión aguas arriba y abajo de cada una en su turno.",
            "El perfil de la conducción (F8) junta piezométrica, red parada, ariete y "
            "clase de tubería.",
            "Los botones de Verificaciones dejan su informe en esta misma pestaña.",
        ),
        ("perfil_conduccion", "presiones", "ventosas", "lavado", "subunidades"),
    ),
    "salidas": (
        "6. Salidas",
        "Lo que se entrega: la red presentada en el mapa, los costos, el plano, el "
        "metrado, la memoria de cálculo y los archivos para EPANET y AutoCAD.",
        (
            "Presentación: la matriz con rótulos o los turnos por color, y una imagen "
            "a doble resolución.",
            "Costos y optimizar comparan cada tramo con su diámetro económico.",
            "Metrado, plano y memoria se piden desde el menú Salidas.",
        ),
        ("presentacion", "costos", "plano", "metrado", "memoria", "exportar_inp",
         "exportar_cad"),
    ),
}


def html(pestana: str, titulos: Dict[str, str] = None, atajos: Dict[str, str] = None) -> str:
    """La ayuda de la pestaña en HTML; `titulos` y `atajos` por clave de acción."""
    from html import escape

    titulo, que, pasos, acciones = AYUDA.get(pestana, AYUDA["estado"])
    partes = [f"<h3>{escape(titulo)}</h3>", f"<p>{escape(que)}</p>"]
    if pasos:
        partes.append("<ol>" + "".join(f"<li>{escape(p)}</li>" for p in pasos) + "</ol>")
    if acciones and titulos:
        filas = []
        for clave in acciones:
            nombre = titulos.get(clave)
            if not nombre:
                continue
            atajo = (atajos or {}).get(clave, "")
            filas.append(f"<li>{escape(nombre)}" + (f" <i>({escape(atajo)})</i>" if atajo else "")
                         + "</li>")
        if filas:
            partes.append(tr("<p><b>Herramientas de la etapa</b></p><ul>") + "".join(filas) + "</ul>")
    partes.append(tr("<p><small>La guía completa está en <i>docs/uso.md</i>, dentro de la "
                  "carpeta del plugin.</small></p>"))
    return "".join(partes)
