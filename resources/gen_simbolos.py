"""Genera los símbolos SVG que se pintan en el mapa.

    python3 resources/gen_simbolos.py

No son los iconos de la barra —esos los hace `gen_iconos.py` y viven dentro de
un botón— sino lo que se dibuja **sobre la ortofoto**: el reservorio, el tanque,
la bomba y la válvula. Son cosas distintas y por eso van aparte: un icono de
barra se ve siempre a 24 px sobre fondo liso, y un símbolo de mapa tiene que
leerse a 3 mm encima de una foto aérea, entre cientos de puntos.

De ahí las tres decisiones del dibujo:

* **Trazo negro y grueso, relleno claro.** Sobre una ortofoto no hay color de
  fondo que valga: lo único que separa la figura del suelo es el contorno.
* **Silueta reconocible a tamaño mínimo.** Un triángulo invertido y un
  rectángulo abierto se distinguen aunque midan tres milímetros; dos círculos
  de distinto color, no.
* **Colores como parámetros.** QGIS sustituye `param(fill)` y `param(outline)`
  al cargar el SVG, así que el mismo archivo sirve para el mapa y para una
  leyenda en otro color sin duplicar dibujos.

La forma sigue el convenio de **QGISRED**, que es el que pidió el usuario:
tanque = recipiente abierto, reservorio = triángulo invertido. EPANET dibuja el
reservorio como un rectángulo con una raya y el tanque como un cilindro sobre
pie; son los mismos elementos con otra silueta.
"""

import os

DESTINO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "simbolos")

#: Lienzo cuadrado. QGIS escala el SVG al tamaño en mm que le pida el símbolo,
#: así que el número solo fija la proporción del trazo.
LADO = 100

#: Grosor del contorno en unidades del lienzo. Con 9/100 el trazo sigue siendo
#: visible cuando el símbolo mide 3 mm.
TRAZO = 9

AGUA = "param(fill) #7EB6DE"        # el azul de QGISRED, si nadie lo cambia
TINTA = "param(outline) #000000"


def _svg(cuerpo: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{LADO}" height="{LADO}" '
        f'viewBox="0 0 {LADO} {LADO}" fill="none" '
        f'stroke-linecap="round" stroke-linejoin="round" '
        f'stroke-width="param(outline-width) {TRAZO}">'
        + cuerpo.rstrip()
        + "\n</svg>\n"
    )


#: nombre -> cuerpo del SVG.
#:
#: Las coordenadas están puestas para que la figura quede centrada en el lienzo:
#: QGIS ancla el símbolo en el centro del SVG, y una figura descentrada haría
#: que el punto dibujado no cayera donde está el nodo.
SIMBOLOS = {
    # --- recipiente abierto: dos montantes, la boca y el cuerpo con agua -----
    "tanque": f"""
      <rect x="15" y="34" width="70" height="52" fill="{AGUA}"
            stroke="{TINTA}"/>
      <path d="M15 34H85" stroke="{TINTA}"/>
      <path d="M15 34V14M85 34V14" stroke="{TINTA}"/>
      <path d="M38 48H62" stroke="{TINTA}" stroke-width="7"/>
    """,
    # --- triángulo invertido: la lámina de agua libre -----------------------
    "reservorio": f"""
      <path d="M14 34H86L50 82z" fill="{AGUA}" stroke="{TINTA}"/>
      <path d="M6 26 14 34M94 26 86 34" stroke="{TINTA}"/>
      <path d="M38 46H62" stroke="{TINTA}" stroke-width="7"/>
    """,
    # --- pozo o cárcamo: el triángulo del agua con el entubado que baja -----
    #
    # Lleva el mismo triángulo que el reservorio a propósito: los dos son agua
    # con nivel impuesto, y lo que los separa es de dónde se saca. El vástago
    # que baja del vértice es el pozo, y se lee incluso a tres milímetros.
    "bombeo": f"""
      <path d="M12 26H88L50 68z" fill="{AGUA}" stroke="{TINTA}"/>
      <path d="M4 18 12 26M96 18 88 26" stroke="{TINTA}"/>
      <path d="M36 38H64" stroke="{TINTA}" stroke-width="7"/>
      <path d="M50 68V94" stroke="{TINTA}"/>
    """,
    # --- bomba: el círculo con el triángulo de impulsión --------------------
    "bomba": f"""
      <circle cx="50" cy="50" r="38" fill="none" stroke="{TINTA}"/>
      <path d="M34 24 84 50 34 76z" fill="{TINTA}" stroke="{TINTA}"
            stroke-width="4"/>
    """,
    # --- válvula: el corbatín, medio lleno y medio hueco, con su volante ------
    #
    # El volante (el vástago y la T de arriba) es lo que hace que se lea como
    # una válvula y no como dos triángulos: es el símbolo de los esquemas, el
    # mismo de la purga. El corbatín queda casi centrado en el lienzo, que es donde
    # QGIS ancla el símbolo; el volante sube desde ese centro (0.120.7).
    "valvula": f"""
      <path d="M14 28 50 54 14 80z" fill="{TINTA}" stroke="{TINTA}"/>
      <path d="M86 28 50 54 86 80z" fill="none" stroke="{TINTA}"/>
      <path d="M50 54V16M32 16H68" stroke="{TINTA}"/>
    """,
    # --- válvula de alivio (0.130.0) -----------------------------------------
    #
    # El símbolo de los esquemas: válvula en ángulo (entra por abajo, descarga
    # hacia un lado) con el muelle encima, que es lo que la distingue de una
    # válvula de corte y de una purga. El cruce de los dos triángulos queda en
    # el centro del lienzo, que es donde QGIS ancla el símbolo.
    "alivio": f"""
      <path d="M34 88H66L50 52z" fill="{AGUA}" stroke="{TINTA}"/>
      <path d="M88 34V70L50 52z" fill="none" stroke="{TINTA}"/>
      <path d="M50 52V42L38 37 62 29 38 21 62 13 50 8" stroke="{TINTA}"
            stroke-linejoin="miter"/>
    """,
    # --- hidrante: la toma del sector ---------------------------------------
    "hidrante": f"""
      <rect x="20" y="20" width="60" height="60" rx="8" fill="{AGUA}"
            stroke="{TINTA}"/>
      <path d="M50 20V4M36 44H64" stroke="{TINTA}"/>
    """,
    # --- punta de flecha del sentido del flujo -------------------------------
    #
    # Dardo con la cola ENTRANTE: la punta, las dos barbas y un vértice de
    # vuelta hacia el centro. Esa muesca es lo que hace que se lea como un
    # sentido y no como un triángulo cualquiera, y además le da a la figura un
    # eje claro cuando gira con la tubería.
    #
    # APUNTA HACIA LA DERECHA, y esto no es un detalle de gusto. Una «línea de
    # marcadores» le pasa al símbolo el ángulo del tramo medido DESDE EL ESTE,
    # no desde el norte: por eso la propia punta de flecha de fábrica de QGIS
    # —la forma ArrowHead— está definida apuntando a +x. Dibujada hacia arriba,
    # la flecha sale girada un cuarto de vuelta respecto de la tubería, que es
    # exactamente lo que se vio en el mapa en la 0.17.1.
    #
    # Simétrico respecto de y=50 y con la misma holgura a izquierda y derecha,
    # porque QGIS ancla el símbolo en el centro del lienzo: descentrado, la
    # flecha no caería en el medio del tramo.
    "flecha": f"""
      <path d="M84 50 16 90 40 50 16 10z" fill="{AGUA}" stroke="{TINTA}"
            stroke-linejoin="miter"/>
    """,
}


def escribir(destino: str = DESTINO) -> list:
    os.makedirs(destino, exist_ok=True)
    for nombre, cuerpo in SIMBOLOS.items():
        with open(os.path.join(destino, f"{nombre}.svg"), "w", encoding="utf-8") as fh:
            fh.write(_svg(cuerpo))
    return sorted(SIMBOLOS)


if __name__ == "__main__":
    nombres = escribir()
    print(len(nombres), "símbolos:", ", ".join(nombres))
