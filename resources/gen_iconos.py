"""Genera los iconos SVG de la barra de herramientas.

    python3 resources/gen_iconos.py


Todos comparten lienzo de 24x24, trazo de 2 px con extremos redondeados y una
paleta corta. Se generan desde un script y no a mano para que ninguno se
desvíe: en una barra de veinte botones, un icono con otro grosor de línea se
nota antes que el dibujo en sí.
"""

import os

DESTINO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iconos")

AZUL = "#1E6FD9"
AZUL_OSCURO = "#2A5DA8"
VERDE = "#1F9D55"
ROJO = "#D92B2B"
NARANJA = "#E08A1E"
GRIS = "#78889B"
MORADO = "#8B34B0"

CABECERA = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
    'viewBox="0 0 24 24" fill="none" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
)

ICONOS = {
    # --- proyecto ---------------------------------------------------------
    "capas": f"""
      <path d="M12 3 3 7.5 12 12l9-4.5z" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".18"/>
      <path d="M3 12.5 12 17l9-4.5" stroke="{GRIS}"/>
      <path d="M3 17 12 21.5 21 17" stroke="{GRIS}"/>
    """,
    "sanear": f"""
      <path d="M4 16 9.5 9 15 13" stroke="{GRIS}"/>
      <circle cx="4" cy="16" r="2.2" stroke="{AZUL}" fill="#fff"/>
      <circle cx="9.5" cy="9" r="2.2" stroke="{AZUL}" fill="#fff"/>
      <path d="M14 18.5 16.5 21 21 15" stroke="{VERDE}" stroke-width="2.4"/>
    """,
    "cotas": f"""
      <path d="M2 19 9 8l4.5 6.5L16.5 11 22 19z" stroke="{GRIS}"
            fill="{GRIS}" fill-opacity=".14"/>
      <circle cx="9" cy="8" r="1.8" stroke="{ROJO}" fill="{ROJO}" fill-opacity=".35"/>
      <path d="M2 19h20" stroke="{GRIS}"/>
    """,
    "enganche": f"""
      <path d="M7 4v8a5 5 0 0 0 10 0V4" stroke="{ROJO}"/>
      <path d="M7 4h4M13 4h4" stroke="{GRIS}" stroke-width="3"/>
      <path d="M7 9h4M13 9h4" stroke="{ROJO}" stroke-opacity=".45"/>
    """,
    "formulario": f"""
      <rect x="3" y="5" width="18" height="15" rx="2" stroke="{GRIS}"/>
      <path d="M3 9h18" stroke="{GRIS}"/>
      <path d="M4 9V6.5A1.5 1.5 0 0 1 5.5 5h4A1.5 1.5 0 0 1 11 6.5V9"
            stroke="{AZUL}" fill="{AZUL}" fill-opacity=".2"/>
      <path d="M6.5 12.5h11M6.5 16h7" stroke="{AZUL}" stroke-opacity=".75"/>
    """,
    "panel": f"""
      <rect x="2.5" y="4" width="19" height="16" rx="2" stroke="{GRIS}"/>
      <path d="M14 4v16" stroke="{GRIS}"/>
      <rect x="14" y="4" width="7.5" height="16" rx="2" stroke="{AZUL}"
            fill="{AZUL}" fill-opacity=".18"/>
      <path d="M16 8h3.5M16 11.5h3.5M16 15h2" stroke="{AZUL}"/>
      <path d="M5 8h6M5 12h6M5 16h4" stroke="{GRIS}" stroke-opacity=".7"/>
    """,
    "agronomia": f"""
      <path d="M12 21v-8" stroke="{VERDE}" stroke-width="2.4"/>
      <path d="M12 13c0-3.5-2.6-5.5-5.5-5.8C6.2 10.7 8.4 13 12 13z"
            stroke="{VERDE}" fill="{VERDE}" fill-opacity=".22"/>
      <path d="M12 15.5c0-3.5 2.6-5.5 5.5-5.8-.3 3.5-2.5 5.8-5.5 5.8z"
            stroke="{VERDE}" fill="{VERDE}" fill-opacity=".22"/>
      <path d="M17 2.5c1.9 2.3 2.9 3.9 2.9 5a2.9 2.9 0 0 1-5.8 0c0-1.1 1-2.7 2.9-5z"
            stroke="{AZUL}" fill="{AZUL}" fill-opacity=".25"/>
      <path d="M4.5 21h15" stroke="{GRIS}" stroke-width="2.2"/>
    """,
    "parametros": f"""
      <path d="M4 6h16M4 12h16M4 18h16" stroke="{GRIS}"/>
      <circle cx="9" cy="6" r="2.2" stroke="{AZUL}" fill="#fff"/>
      <circle cx="15.5" cy="12" r="2.2" stroke="{AZUL}" fill="#fff"/>
      <circle cx="7" cy="18" r="2.2" stroke="{AZUL}" fill="#fff"/>
    """,
    # --- dibujo -----------------------------------------------------------
    "sector": f"""
      <path d="M4 8.5 10 3.5 20 6.5 19 18 8 20.5z" stroke="{VERDE}"
            fill="{VERDE}" fill-opacity=".16"/>
      <circle cx="4" cy="8.5" r="1.6" fill="{VERDE}" stroke="none"/>
      <circle cx="20" cy="6.5" r="1.6" fill="{VERDE}" stroke="none"/>
      <circle cx="8" cy="20.5" r="1.6" fill="{VERDE}" stroke="none"/>
    """,
    # el predio: un lindero ancho de esquinas marcadas (los hitos), más grande
    # y más quieto que el del sector, que es una parte de él
    "predio": f"""
      <path d="M3 5.5h18v13H3z" stroke="{VERDE}" fill="{VERDE}" fill-opacity=".1"/>
      <path d="M3 5.5h3.5M3 5.5V9M21 5.5h-3.5M21 5.5V9M3 18.5h3.5M3 18.5V15M21 18.5h-3.5M21 18.5V15"
            stroke="{VERDE}" stroke-width="2.6"/>
      <path d="M8.5 15.5v-4L12 8.5l3.5 3v4z" stroke="{GRIS}"/>
    """,
    # la subunidad: el portalateral abajo y sus laterales hacia arriba, dentro
    # de su área
    "subunidad": f"""
      <path d="M3.5 4h17v16h-17z" stroke="{GRIS}" stroke-dasharray="2 2.2"/>
      <path d="M5.5 17h13" stroke="{AZUL}" stroke-width="2.4"/>
      <path d="M8 17V7M12 17V7M16 17V7" stroke="{VERDE}"/>
      <circle cx="5.5" cy="17" r="1.7" fill="{AZUL}" stroke="none"/>
    """,
    # el programa: una hoja con renglones y un reloj
    "programa": f"""
      <path d="M5 3.5h10l4 4V20.5H5z" stroke="{GRIS}"/>
      <path d="M8 9h6M8 12.5h4" stroke="{GRIS}"/>
      <circle cx="15.5" cy="16" r="4" stroke="{NARANJA}" fill="#fff"/>
      <path d="M15.5 14v2.2l1.5 1" stroke="{NARANJA}"/>
    """,
    # el lindero y la rejilla que lo parte: dos cortes en cada sentido.
    #
    # Llevaba encima la línea de referencia, en diagonal y en naranja, porque
    # es el gesto con el que se usa la herramienta. En un icono de 24 píxeles
    # esa diagonal no se leía como una línea de referencia: se leía como la
    # barra de «prohibido», que es justo lo contrario de un botón que sirve.
    "sectorizar": f"""
      <path d="M3.5 5.5h17v13h-17z" stroke="{VERDE}"
            fill="{VERDE}" fill-opacity=".14"/>
      <path d="M9.2 5.5v13M14.8 5.5v13" stroke="{VERDE}" stroke-opacity=".75"/>
      <path d="M3.5 12h17" stroke="{VERDE}" stroke-opacity=".75"/>
    """,
    # el lindero, las líneas de siembra paralelas y las plantas sobre ellas
    "siembra": f"""
      <path d="M3 5.5h18v13H3z" stroke="{GRIS}" fill="{VERDE}" fill-opacity=".10"/>
      <path d="M3 9.2h18M3 14.8h18" stroke="{VERDE}" stroke-opacity=".8"/>
      <circle cx="7" cy="9.2" r="1.6" fill="{VERDE}" stroke="none"/>
      <circle cx="13" cy="9.2" r="1.6" fill="{VERDE}" stroke="none"/>
      <circle cx="19" cy="9.2" r="1.6" fill="{VERDE}" stroke="none"/>
      <circle cx="10" cy="14.8" r="1.6" fill="{VERDE}" stroke="none"/>
      <circle cx="16" cy="14.8" r="1.6" fill="{VERDE}" stroke="none"/>
    """,
    "lateral": f"""
      <path d="M2 8h20" stroke="{AZUL}" stroke-width="2.4"/>
      <path d="M6 8v4M12 8v4M18 8v4" stroke="{AZUL}" stroke-opacity=".6"/>
      <path d="M6 16.5c0-1.4 1.6-2.6 1.6-2.6S9.2 15.1 9.2 16.5a1.6 1.6 0 1 1-3.2 0z"
            fill="{AZUL}" stroke="none" transform="translate(-1.6 -1)"/>
      <circle cx="12" cy="14.5" r="1.7" fill="{AZUL}" stroke="none"/>
      <circle cx="18" cy="14.5" r="1.7" fill="{AZUL}" stroke="none"/>
    """,
    "portalateral": f"""
      <path d="M4 3v18" stroke="{AZUL_OSCURO}" stroke-width="2.8"/>
      <path d="M4 6.5h16M4 12h16M4 17.5h16" stroke="{AZUL}"/>
      <circle cx="4" cy="6.5" r="1.5" fill="{AZUL_OSCURO}" stroke="none"/>
      <circle cx="4" cy="12" r="1.5" fill="{AZUL_OSCURO}" stroke="none"/>
      <circle cx="4" cy="17.5" r="1.5" fill="{AZUL_OSCURO}" stroke="none"/>
    """,
    "terciaria": f"""
      <path d="M4 3v6" stroke="{AZUL_OSCURO}" stroke-width="4"/>
      <path d="M4 9v6" stroke="{AZUL_OSCURO}" stroke-width="2.8"/>
      <path d="M4 15v6" stroke="{AZUL_OSCURO}" stroke-width="1.6"/>
      <path d="M6.5 6h7M6.5 12h7M6.5 18h7" stroke="{AZUL}"/>
      <path d="M18.5 4.5v15M16 7l2.5-2.5L21 7M16 17l2.5 2.5L21 17" stroke="{AZUL_OSCURO}" stroke-width="1.6"/>
    """,
    "tuberia": f"""
      <path d="M2 12h20" stroke="{AZUL}" stroke-width="6" stroke-opacity=".28"/>
      <path d="M2 12h20" stroke="{AZUL_OSCURO}" stroke-width="2"/>
      <path d="M8 8.5v7M16 8.5v7" stroke="{AZUL_OSCURO}" stroke-width="2.4"/>
    """,
    "emisor": f"""
      <path d="M7 21v-6" stroke="{GRIS}" stroke-width="2.4"/>
      <path d="M4.5 21h5" stroke="{GRIS}" stroke-width="2.4"/>
      <circle cx="7" cy="13" r="2.4" fill="{VERDE}" stroke="{VERDE}"/>
      <path d="M9 11.5C12 5 17.5 5.5 20 10.5" stroke="{VERDE}" stroke-width="2.2"/>
      <circle cx="20.3" cy="12.5" r="1.5" fill="{VERDE}" stroke="none"/>
      <circle cx="16" cy="6.6" r="1.2" fill="{VERDE}" fill-opacity=".55" stroke="none"/>
    """,
    "tanque": f"""
      <path d="M4 8h16" stroke="{GRIS}"/>
      <path d="M4 8V4M20 8V4" stroke="{GRIS}"/>
      <rect x="4" y="8" width="16" height="12" rx="1" stroke="{AZUL}"
            fill="{AZUL}" fill-opacity=".28"/>
      <path d="M9 12h6" stroke="{AZUL}" stroke-width="2.4"/>
    """,
    "valvula": f"""
      <path d="M3 5 12 12 3 19z" stroke="{NARANJA}" fill="{NARANJA}"
            fill-opacity=".9"/>
      <path d="M21 5 12 12 21 19z" stroke="{NARANJA}"/>
      <path d="M12 12v-1" stroke="{NARANJA}"/>
    """,
    "reservorio": f"""
      <path d="M3 5h18l-9 15z" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".18"/>
      <path d="M5.5 9.5h13" stroke="{AZUL}" stroke-width="2.4"/>
      <path d="M7 12.5c1.3 1.2 2.6-1.2 3.9 0 1.3 1.2 2.6-1.2 3.9 0"
            stroke="{AZUL}" stroke-opacity=".7"/>
    """,
    "bomba": f"""
      <circle cx="10" cy="14" r="6" stroke="{MORADO}" fill="{MORADO}" fill-opacity=".14"/>
      <path d="M10 10.5 13.5 14 10 17.5z" fill="{MORADO}" stroke="none"/>
      <path d="M10 4v4M10 4h6l-1.5 2.5" stroke="{MORADO}"/>
      <path d="M16 14h5" stroke="{MORADO}" stroke-width="2.4"/>
    """,
    # --- edición ----------------------------------------------------------
    "emisores_sector": f"""
      <path d="M3 7.5 9.5 3.5 20.5 6.5 19.5 19 8 21z" stroke="{VERDE}"
            fill="{VERDE}" fill-opacity=".12"/>
      <circle cx="9" cy="9.5" r="1.7" fill="{VERDE}" stroke="none"/>
      <circle cx="15" cy="11" r="1.7" fill="{VERDE}" stroke="none"/>
      <circle cx="11" cy="16" r="1.7" fill="{VERDE}" stroke="none"/>
      <path d="M17.5 16.5h4M19.5 14.5v4" stroke="{NARANJA}" stroke-width="2.4"/>
    """,
    "longitud": f"""
      <path d="M3 12h18" stroke="{NARANJA}" stroke-width="2.2"/>
      <path d="M3 8v8M21 8v8" stroke="{NARANJA}" stroke-width="2.4"/>
      <path d="M6.5 10.5v3M12 10.5v3M17.5 10.5v3" stroke="{GRIS}"/>
    """,
    "repetir": f"""
      <path d="M3 6h13M3 12h13M3 18h13" stroke="{AZUL}"/>
      <path d="M20 5v14" stroke="{NARANJA}" stroke-width="2.2"/>
      <path d="M17.5 7.5 20 5l2.5 2.5M17.5 16.5 20 19l2.5-2.5" stroke="{NARANJA}"/>
    """,
    "borrar": f"""
      <path d="M2 15h11" stroke="{AZUL}" stroke-width="2.4"/>
      <path d="M5 15v3.5M9.5 15v3.5" stroke="{AZUL}" stroke-opacity=".7"/>
      <circle cx="2.5" cy="15" r="1.6" fill="{AZUL}" stroke="none"/>
      <path d="M15 6l7 7M22 6l-7 7" stroke="{ROJO}" stroke-width="2.6"/>
    """,
    "invertir": f"""
      <path d="M4 8.5h16" stroke="{AZUL}" stroke-width="2.2"/>
      <path d="M17 5.5 20 8.5 17 11.5" stroke="{AZUL}" stroke-width="2.2"/>
      <path d="M20 15.5H4" stroke="{NARANJA}" stroke-width="2.2"/>
      <path d="M7 12.5 4 15.5 7 18.5" stroke="{NARANJA}" stroke-width="2.2"/>
    """,
    "partir": f"""
      <path d="M2 17h7" stroke="{AZUL}" stroke-width="2.4"/>
      <path d="M15 17h7" stroke="{AZUL}" stroke-width="2.4"/>
      <circle cx="12" cy="17" r="2.6" stroke="{ROJO}" fill="#fff"/>
      <path d="M12 3v7" stroke="{ROJO}" stroke-width="2.2"/>
      <path d="M9.5 7.5 12 10l2.5-2.5" stroke="{ROJO}" stroke-width="2.2"/>
    """,
    "unir": f"""
      <path d="M2 6h6.5l4 6" stroke="{AZUL}" stroke-width="2.2"/>
      <path d="M2 18h6.5l4-6" stroke="{AZUL}" stroke-width="2.2"/>
      <path d="M12.5 12H22" stroke="{VERDE}" stroke-width="2.6"/>
      <circle cx="8.5" cy="6" r="1.6" fill="{GRIS}" stroke="none"/>
      <circle cx="8.5" cy="18" r="1.6" fill="{GRIS}" stroke="none"/>
    """,
    "resultados": f"""
      <path d="M12 3 3.5 7.2 12 11.4l8.5-4.2z" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".18"/>
      <path d="M3.5 12 12 16.2 20.5 12" stroke="{VERDE}"/>
      <path d="M3.5 16.6 12 20.8l8.5-4.2" stroke="{NARANJA}"/>
    """,
    "resultados_off": f"""
      <path d="M12 3 3.5 7.2 12 11.4l8.5-4.2z" stroke="{GRIS}" fill="{GRIS}" fill-opacity=".14"/>
      <path d="M3.5 12 12 16.2 20.5 12" stroke="{GRIS}" stroke-opacity=".7"/>
      <path d="M16 16.5l5.5 5.5M21.5 16.5L16 22" stroke="{ROJO}" stroke-width="2.4"/>
    """,
    # una tubería con su número encima y la flecha del sentido dentro
    "etiquetas": f"""
      <path d="M2.5 15.5h19" stroke="{AZUL}" stroke-width="2.6"/>
      <path d="M12.5 13.2 15.4 15.5 12.5 17.8z" stroke="{NARANJA}"
            fill="{NARANJA}" fill-opacity=".9"/>
      <rect x="3" y="4" width="11.5" height="7" rx="1.6" stroke="{GRIS}"
            fill="#fff"/>
      <path d="M5.5 7.5h6.5" stroke="{VERDE}" stroke-width="2.2"/>
    """,
    # --- análisis ---------------------------------------------------------
    "verificar": f"""
      <circle cx="10.5" cy="10.5" r="6.5" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".1"/>
      <path d="M15.5 15.5 21 21" stroke="{AZUL}" stroke-width="2.4"/>
      <path d="M10.5 6.5v5" stroke="{ROJO}" stroke-width="2.2"/>
      <circle cx="10.5" cy="14.2" r="1.1" fill="{ROJO}" stroke="none"/>
    """,
    "turnos": f"""
      <path d="M4.5 10a7.5 7.5 0 0 1 15 0" stroke="{AZUL}" stroke-width="2.2"/>
      <path d="M17 7.3 19.7 10 17 12.7" stroke="{AZUL}" stroke-width="2.2"/>
      <rect x="2.5" y="14" width="5.5" height="6" rx="1.2" stroke="{VERDE}"
            fill="{VERDE}" fill-opacity=".45"/>
      <rect x="9.25" y="14" width="5.5" height="6" rx="1.2" stroke="{GRIS}"/>
      <rect x="16" y="14" width="5.5" height="6" rx="1.2" stroke="{GRIS}"/>
    """,
    "perfil": f"""
      <path d="M2 20h20" stroke="{GRIS}"/>
      <path d="M2 20V4" stroke="{GRIS}"/>
      <path d="M3 17 8 12l4 3 5-7 4 4" stroke="{NARANJA}" stroke-width="2.2"/>
      <path d="M3 9c5 1.5 14 3.5 18 4.5" stroke="{AZUL}" stroke-width="2.2"
            stroke-dasharray="1 3.2"/>
    """,
    "dimensionar": f"""
      <path d="M2 9.5h20M2 14.5h20" stroke="{GRIS}" stroke-width="2"/>
      <path d="M12 4.5v3M12 16.5v3" stroke="{AZUL}" stroke-width="2"/>
      <path d="M9.5 7 12 4.5 14.5 7M9.5 17 12 19.5 14.5 17" stroke="{AZUL}"/>
      <path d="M5 12h14" stroke="{AZUL}" stroke-opacity=".35" stroke-dasharray="2 3"/>
    """,
    "calcular": f"""
      <path d="M3 3v15a2 2 0 0 0 2 2h13" stroke="{GRIS}" stroke-width="2.2"/>
      <path d="M6 15l3.5-6 3 3.5L17 5" stroke="{AZUL}" stroke-width="2.2"/>
      <path d="M15.5 14.5 22 18l-6.5 3.5z" fill="{VERDE}" stroke="{VERDE}"/>
    """,
    "epanet": f"""
      <circle cx="6" cy="7" r="2.2" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".2"/>
      <circle cx="6" cy="17" r="2.2" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".2"/>
      <circle cx="13.5" cy="12" r="2.2" stroke="{AZUL}" fill="{AZUL}" fill-opacity=".2"/>
      <path d="M7.6 8.6 12 10.6M7.6 15.4 12 13.4" stroke="{AZUL}"/>
      <path d="M17 7.5 22.5 12 17 16.5z" fill="{VERDE}" stroke="{VERDE}"/>
    """,
    "adt": f"""
      <path d="M6 21V8" stroke="{AZUL_OSCURO}" stroke-width="2.4"/>
      <path d="M3 11 6 8l3 3" stroke="{AZUL_OSCURO}" stroke-width="2.4"/>
      <path d="M3 21h18" stroke="{GRIS}"/>
      <path d="M13 17V7M20 17V7M13 12h7" stroke="{MORADO}" stroke-width="2.2"/>
    """,
    "comparar": f"""
      <path d="M3 21h18" stroke="{GRIS}"/>
      <rect x="4.5" y="6" width="5.5" height="15" rx="1" stroke="{AZUL}"/>
      <rect x="14" y="11" width="5.5" height="10" rx="1" stroke="{AZUL}"
            fill="{AZUL}" fill-opacity=".35"/>
      <path d="M14 6h5.5" stroke="{ROJO}" stroke-dasharray="1.5 2"/>
    """,
    "ariete": f"""
      <path d="M2 20h20" stroke="{GRIS}"/>
      <path d="M2 15h4l2.2-10 2.6 14 2.2-9 1.8 5H22" stroke="{ROJO}" stroke-width="2.2"/>
    """,
    "metrado": f"""
      <rect x="4" y="3.5" width="16" height="18" rx="2" stroke="{GRIS}"/>
      <path d="M9 3.5V2.5h6v1" stroke="{GRIS}"/>
      <path d="M7.5 9h9M7.5 13h9M7.5 17h5" stroke="{AZUL}"/>
    """,
    "memoria": f"""
      <path d="M6 3h8l5 5v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"
            stroke="{GRIS}"/>
      <path d="M14 3v5h5" stroke="{GRIS}"/>
      <path d="M8 11h5M8 14h8" stroke="{AZUL}"/>
      <path d="M8 19l2.5-2.5 2 1.5 3.5-3.5" stroke="{VERDE}" stroke-width="2.2"/>
    """,
    "inp": f"""
      <path d="M6 3h8l5 5v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"
            stroke="{GRIS}" fill="{GRIS}" fill-opacity=".08"/>
      <path d="M14 3v5h5" stroke="{GRIS}"/>
      <path d="M9 15h7" stroke="{VERDE}" stroke-width="2.2"/>
      <path d="M13.5 12.5 16 15l-2.5 2.5" stroke="{VERDE}" stroke-width="2.2"/>
    """,
    # el radio de mojado: tres círculos que se solapan y sus aspersores
    "radio_mojado": f"""
      <circle cx="8" cy="9" r="6" stroke="{GRIS}" fill="{GRIS}" fill-opacity=".08"/>
      <circle cx="16" cy="9" r="6" stroke="{GRIS}" fill="{GRIS}" fill-opacity=".08"/>
      <circle cx="12" cy="16" r="6" stroke="{GRIS}" fill="{GRIS}" fill-opacity=".08"/>
      <circle cx="8" cy="9" r="1.2" fill="{VERDE}" stroke="{VERDE}"/>
      <circle cx="16" cy="9" r="1.2" fill="{VERDE}" stroke="{VERDE}"/>
      <circle cx="12" cy="16" r="1.2" fill="{VERDE}" stroke="{VERDE}"/>
    """,
    # el plano: escuadra y una línea acotada
    "cad": f"""
      <path d="M4 20V5l15 15z" stroke="{GRIS}" fill="{GRIS}" fill-opacity=".08"/>
      <path d="M8 16v-4.5l4.5 4.5z" stroke="{GRIS}"/>
      <path d="M13 4h7M13 2.5v3M20 2.5v3" stroke="{VERDE}" stroke-width="2.2"/>
    """,
}


# ---------------------------------------------------------------------------
# Estilo «tarjeta», al modo de RedRiego
# ---------------------------------------------------------------------------
#
# RedRiego dibuja cada botón como un cuadrado verde de esquinas redondeadas con
# un solo glifo claro dentro. Los dos colores están muestreados de una captura
# de su barra: el verde es #0D6B3F y el glifo no es blanco puro sino un blanco
# amentolado, #E6F7EE, que sobre el verde cansa menos la vista.
#
# Los dibujos son los mismos: lo único que cambia es cómo se pintan. Eso importa
# porque son treinta, y redibujarlos a mano uno por uno es la forma segura de
# que acaben con siete grosores de línea distintos.

VERDE_TARJETA = "#0D6B3F"
TINTA = "#E6F7EE"

#: Sobre verde, el color deja de distinguir nada: el rojo del aspa de borrar y
#: el gris de la línea que la acompaña serían el mismo blanco. La jerarquía la
#: hace entonces la opacidad, y estos son los colores que en el dibujo a línea
#: hacían de contexto y no de sujeto.
SECUNDARIOS = {GRIS, AZUL_OSCURO}

#: El glifo ocupa este trozo del lienzo; el resto es margen de la tarjeta.
ESCALA = 0.68

#: Grosores de trazo **en píxeles de pantalla**, para un icono de 24 px.
#:
#: La primera versión de la tarjeta los sacaba de engordar el trazo original en
#: la misma proporción en que se encogía el dibujo, para que llegara a pantalla
#: con los 2 px de siempre. Eso era un error de bulto: los 2 px del estilo de
#: línea eran 2 sobre un lienzo de 24, y encogido al 60% pasaban a ser 2 sobre
#: un glifo de 14.4. El trazo saltaba del 8% del dibujo al 14%, y por eso la
#: barra salía basta.
#:
#: Ahora el grosor se fija en pantalla y no se deduce del original, y son dos:
#: el sujeto del icono va grueso y el contexto fino. Esa diferencia hace el
#: trabajo que en el estilo de línea hacía el color, y lo hace mejor que la
#: opacidad sola —una línea al 55% sobre un color saturado se ve sucia, una
#: línea fina se ve fina—.
GRUESO_PX = 1.50            # el sujeto: la tubería, el emisor, la marca
FINO_PX = 1.00              # el contexto: el terreno, el marco, la hoja
ENFASIS = 1.18              # lo que en el dibujo original ya iba reforzado

CABECERA_TARJETA = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
    'viewBox="0 0 24 24" fill="none" '
    'stroke-linecap="round" stroke-linejoin="round">'
)


def _a_tinta(cuerpo: str) -> str:
    """Repinta un dibujo multicolor como glifo claro sobre la tarjeta."""
    import re

    def repintar_trazo(etiqueta: str) -> str:
        """Color y grosor de un elemento, de una vez.

        Van juntos porque salen de lo mismo: el color del dibujo original dice
        si ese trazo era el sujeto o el contexto, y de ahí sale tanto la tinta
        como si va grueso o fino.

        Se escribe elemento a elemento y comprobando lo que ya trae. Hacerlo con
        una sustitución global dejaba dos `stroke-opacity` en el mismo elemento,
        y un SVG con un atributo repetido no es XML válido: el renderizador de
        Qt lo descarta entero y el icono sale en blanco.
        """
        m = re.search(r'stroke="(#[0-9A-Fa-f]{3,6})"', etiqueta)
        if m is None:
            return etiqueta
        secundario = m.group(1) in SECUNDARIOS
        etiqueta = etiqueta.replace(m.group(0), f'stroke="{TINTA}"')

        propio = re.search(r'stroke-width="([0-9.]+)"', etiqueta)
        reforzado = propio is not None and float(propio.group(1)) > 2.0
        px = FINO_PX if secundario else GRUESO_PX
        if reforzado and not secundario:
            px *= ENFASIS
        ancho = f'stroke-width="{px / ESCALA:.2f}"'
        if propio is not None:
            etiqueta = etiqueta.replace(propio.group(0), ancho)
        else:
            etiqueta = etiqueta.replace(f'stroke="{TINTA}"', f'stroke="{TINTA}" {ancho}')

        # el grosor ya separa sujeto de contexto; la opacidad solo tiene que
        # rematar, no cargar con el trabajo
        if secundario and "stroke-opacity" not in etiqueta:
            etiqueta = etiqueta.replace(
                f'stroke="{TINTA}"', f'stroke="{TINTA}" stroke-opacity=".78"'
            )
        return etiqueta

    def repintar_relleno(etiqueta: str) -> str:
        """Rellenos: el blanco tapa, los velos se quitan.

        En el dibujo a línea, un relleno del mismo color al 10-25% es un velo
        que da cuerpo a la forma sin taparla, y funciona porque el trazo va en
        otro color. Sobre la tarjeta todo es del mismo blanco, así que ese velo
        deja de ser fondo y se convierte en niebla: en «verificar», el signo de
        admiración quedaba blanco sobre un velo blanco y el icono se leía como
        una «Q». Quitando los velos, cada marca interior contrasta contra el
        verde plano, que es el máximo contraste que hay disponible.
        """
        m = re.search(r'fill="(#[0-9A-Fa-f]{3,6})"', etiqueta)
        if m is None:
            return etiqueta
        color = m.group(1).lower()
        if color in ("#fff", "#ffffff"):
            # el blanco tapaba lo de debajo; sobre la tarjeta lo que tapa es
            # el propio verde
            return etiqueta.replace(m.group(0), f'fill="{VERDE_TARJETA}"')
        velo = re.search(r'fill-opacity="([0-9.]+)"', etiqueta)
        if velo is not None and float(velo.group(1)) < 0.3:
            etiqueta = etiqueta.replace(velo.group(0), "")
            return etiqueta.replace(m.group(0), 'fill="none"')
        return etiqueta.replace(m.group(0), f'fill="{TINTA}"')

    trozos = cuerpo.split("<")
    return trozos[0] + "".join(
        "<" + repintar_relleno(repintar_trazo(t)) for t in trozos[1:]
    )


#: Dibujos rehechos solo para la tarjeta. Casi todos los iconos sobreviven al
#: aplanado, pero unos pocos dependían del color para separar dos partes y en un
#: solo tono se leen mal. Aquí se dibujan al revés —forma maciza y detalle
#: calado en el color de la tarjeta—, que es el truco de contraste que usa
#: RedRiego. `{tile}` se sustituye por el color de la tarjeta, de modo que el
#: calado sigue funcionando aunque se tiña por grupos.
#:
#: «verificar» era una lupa azul con un signo de admiración rojo dentro. En un
#: solo tono, un palo y un punto dentro de un círculo hueco no se leen como una
#: alerta: se leen como una «Q».
AJUSTES_TARJETA = {
    "verificar": f"""
      <circle cx="10.5" cy="10.5" r="7" fill="{TINTA}" stroke="none"/>
      <path d="M15.6 15.6 21 21" stroke="{TINTA}"
            stroke-width="{GRUESO_PX * ENFASIS / ESCALA:.2f}"/>
      <path d="M10.5 6.7v4.9" stroke="{{tile}}"
            stroke-width="{GRUESO_PX * ENFASIS / ESCALA:.2f}"/>
      <circle cx="10.5" cy="14.3" r="1.2" fill="{{tile}}" stroke="none"/>
    """,
}


def tarjeta(cuerpo: str, verde: str = VERDE_TARJETA, nombre: str = "") -> str:
    """El SVG completo de un icono en estilo tarjeta."""
    ajuste = AJUSTES_TARJETA.get(nombre)
    if ajuste is not None:
        cuerpo_final = ajuste.format(tile=verde)
    else:
        cuerpo_final = _a_tinta(cuerpo)
    margen = (1 - ESCALA) * 24 / 2
    ancho = GRUESO_PX / ESCALA
    return (
        CABECERA_TARJETA
        + f'<rect x=".75" y=".75" width="22.5" height="22.5" rx="3.6" fill="{verde}"/>'
        + f'<g transform="translate({margen:.2f} {margen:.2f}) scale({ESCALA})" '
        + f'stroke-width="{ancho:.2f}">'
        + cuerpo_final.rstrip()
        + "\n</g>\n</svg>\n"
    )


#: Color de la tarjeta según la familia de la acción.
#:
#: RedRiego pinta las suyas todas del mismo verde, y con diez botones eso está
#: bien. Aquí son cuarenta: una barra entera del mismo color deja de tener
#: color. Desde la 0.25 la barra agrupa por familias (dibujo, elementos,
#: cálculo y los tres menús de texto) y cada familia lleva el suyo, de modo que
#: un botón con desplegable se reconoce por el color aunque cambie de dibujo
#: al recordar la última herramienta usada.
AZUL_DIBUJO = "#1D5FA8"             # sector, lateral, portalateral, tubería
TURQUESA_ELEMENTOS = "#0B6E66"      # bomba, válvulas, tanque, reservorio, emisor
NARANJA_CALCULO = "#B4480F"         # verificar, predimensionar, calcular, ADT
PIZARRA_PROYECTO = "#475569"        # menú Proyecto y el panel
AMBAR_EDICION = "#8A5A12"           # menú Edición de la red
MORADO_ANALISIS = "#5B2E86"         # menú Análisis

# nombres anteriores, por si algún script externo los usaba
VERDE_DIBUJO = AZUL_DIBUJO
AZUL_PROYECTO = PIZARRA_PROYECTO

TARJETA_POR_ICONO = {
    # panel y menú Proyecto
    "panel": PIZARRA_PROYECTO,
    "capas": PIZARRA_PROYECTO,
    "sanear": PIZARRA_PROYECTO,
    "cotas": PIZARRA_PROYECTO,
    "enganche": PIZARRA_PROYECTO,
    "formulario": PIZARRA_PROYECTO,
    "agronomia": PIZARRA_PROYECTO,
    "parametros": PIZARRA_PROYECTO,
    # dibujo de la red
    "sector": AZUL_DIBUJO,
    "sectorizar": AZUL_DIBUJO,
    "predio": AZUL_DIBUJO,
    "subunidad": AZUL_DIBUJO,
    "siembra": AZUL_DIBUJO,
    "lateral": AZUL_DIBUJO,
    "portalateral": AZUL_DIBUJO,
    "tuberia": AZUL_DIBUJO,
    # elementos
    "bomba": TURQUESA_ELEMENTOS,
    "emisor": TURQUESA_ELEMENTOS,
    "reservorio": TURQUESA_ELEMENTOS,
    "tanque": TURQUESA_ELEMENTOS,
    "valvula": TURQUESA_ELEMENTOS,
    # menú Edición de la red
    "emisores_sector": AMBAR_EDICION,
    "longitud": AMBAR_EDICION,
    "repetir": AMBAR_EDICION,
    "borrar": AMBAR_EDICION,
    "invertir": AMBAR_EDICION,
    "partir": AMBAR_EDICION,
    "unir": AMBAR_EDICION,
    "terciaria": AMBAR_EDICION,
    # cálculo
    "verificar": NARANJA_CALCULO,
    "dimensionar": NARANJA_CALCULO,
    "calcular": NARANJA_CALCULO,
    "epanet": NARANJA_CALCULO,
    "adt": NARANJA_CALCULO,
    "comparar": NARANJA_CALCULO,
    "turnos": NARANJA_CALCULO,
    "programa": NARANJA_CALCULO,
    # menú Análisis
    "perfil": MORADO_ANALISIS,
    "inp": MORADO_ANALISIS,
    "cad": MORADO_ANALISIS,
    "radio_mojado": MORADO_ANALISIS,
    "ariete": MORADO_ANALISIS,
    "metrado": MORADO_ANALISIS,
    "memoria": MORADO_ANALISIS,
    "resultados": MORADO_ANALISIS,
    "resultados_off": MORADO_ANALISIS,
    "etiquetas": MORADO_ANALISIS,
}


def escribir_tarjetas(destino: str = DESTINO, verdes=None) -> list:
    """Genera los iconos en estilo tarjeta. `verdes` permite teñir por grupo."""
    verdes = TARJETA_POR_ICONO if verdes is None else verdes
    os.makedirs(destino, exist_ok=True)
    for nombre, cuerpo in ICONOS.items():
        svg = tarjeta(cuerpo, verdes.get(nombre, VERDE_TARJETA), nombre)
        with open(os.path.join(destino, f"{nombre}.svg"), "w", encoding="utf-8") as fh:
            fh.write(svg)
    return sorted(ICONOS)


def escribir_lineas(destino: str = DESTINO) -> list:
    """El estilo original: dibujo multicolor sobre fondo transparente."""
    os.makedirs(destino, exist_ok=True)
    for nombre, cuerpo in ICONOS.items():
        svg = CABECERA + cuerpo.rstrip() + "\n</svg>\n"
        with open(os.path.join(destino, f"{nombre}.svg"), "w", encoding="utf-8") as fh:
            fh.write(svg)
    return sorted(ICONOS)


#: El estilo que se publica. Los dibujos son los mismos en los dos, así que
#: cambiar de uno a otro es volver a correr este script.
ESTILO = "tarjeta"          # "tarjeta" | "linea"


def escribir(destino: str = DESTINO, estilo: str = "") -> list:
    estilo = estilo or ESTILO
    if estilo == "linea":
        return escribir_lineas(destino)
    return escribir_tarjetas(destino)


if __name__ == "__main__":
    import sys

    cual = sys.argv[1] if len(sys.argv) > 1 else ESTILO
    nombres = escribir(estilo=cual)
    print(len(nombres), f"iconos en estilo «{cual}»:", ", ".join(nombres))
