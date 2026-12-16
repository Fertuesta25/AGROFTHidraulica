# -*- coding: utf-8 -*-
"""Las escenas que se dibujan para las pruebas de imagen (0.127.0).

El perfil de la conducción, el diagrama del lateral y del portalateral, la
subunidad en cada tema y la red matriz en plano y en 3D, pintados fuera de
pantalla sobre redes de prueba. Sirven para dos cosas:

* `test_imagenes.py` comprueba propiedades de cada una (que no salga en blanco,
  que lleve sus colores, que dos pasadas den lo mismo);
* antes y después de reordenar el código de dibujo se vuelcan a dos carpetas y
  se comparan píxel a píxel:

      python3 -m agroft_hidraulica.tests.escenas_imagen volcar  antes/
      python3 -m agroft_hidraulica.tests.escenas_imagen volcar  despues/
      python3 -m agroft_hidraulica.tests.escenas_imagen comparar antes/ despues/
"""
from __future__ import annotations

import os
import sys
import tempfile
from typing import Callable, Dict

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))
sys.path.insert(0, AQUI)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def preparar():
    """Qt en pantalla falsa y el entorno simulado de QGIS. Devuelve la aplicación."""
    try:
        from agroft_hidraulica.tests import test_ciclo_vida as cv
    except ImportError:                                   # pragma: no cover
        import test_ciclo_vida as cv
    if cv.QT is None:
        return None
    app, _proyecto, _iface = cv._preparar_entorno()
    return app


def _de_archivo(guardar: Callable[[str], bool]):
    from qgis.PyQt.QtGui import QImage
    carpeta = tempfile.mkdtemp(prefix="agroft_img_")
    ruta = os.path.join(carpeta, "e.png")
    if not guardar(ruta):
        raise RuntimeError("la escena no se pudo dibujar")
    img = QImage(ruta)
    img.load(ruta)
    copia = img.copy()
    os.remove(ruta)
    os.rmdir(carpeta)
    return copia


# --- perfil ---------------------------------------------------------------

def _perfil(proteccion="ninguna", mde=True, juntas=False, alivio=False):
    from agroft_hidraulica.core import perfil as pf
    from agroft_hidraulica.core import solver
    from agroft_hidraulica.tests.test_perfil_conduccion import perfil_completo
    from agroft_hidraulica.tests.test_proteccion_ariete import red_bombeo

    if juntas:
        red = red_bombeo()
        solver.resolver(red)
        tramos, inicio = pf.ruta_hasta_nodo(red, "H")
        p = pf.perfil_de_ruta(red, tramos, inicio)
        b = red.nodos["B"]
        acc = [("I1", b.x + d, b.y, "ventosa", "DN 80", clase)
               for d, clase in ((100, "combinada"), (104, "expulsora"),
                                (300, "admision_expulsion"))]
        acc.append(("I1", b.x + 500, b.y, "purga", "DN 50", ""))
        if alivio:
            m = red.nodos["M"]
            acc.append(("I1", m.x, m.y, "alivio", "alivio 49.5 m"))
        pf.completar(p, red, [], None, None, acc)
    else:
        _r, p, _e = perfil_completo(proteccion)
    if mde:
        z0, z1 = p.puntos[0].cota, p.puntos[-1].cota
        p.terreno = [(0.0, z0), (p.largo * 0.3, z0 + 6.0), (p.largo * 0.7, z0 - 2.0),
                     (p.largo, z1)]
    return p


def perfil(**k):
    from agroft_hidraulica.gui import perfil as gp
    p = _perfil(**k)
    return _de_archivo(lambda ruta: gp.imagen(p, ruta, 1200, 420))


# --- lateral, portalateral y subunidad ------------------------------------

def _diagramas(n_lat=6, n_em=30, pendiente=False, telescopico=False, autocompensante=False,
               carga=None):
    from agroft_hidraulica.core import diagrama_presiones as dp
    from agroft_hidraulica.core import solver
    from agroft_hidraulica.core.catalogo import catalogo_emisores_por_defecto
    from agroft_hidraulica.core.red import ModoEmisor, TipoNodo
    from test_hidrante_compartido import pvc, red_hidrante

    extra = {"carga": carga} if carga is not None else {}
    red = red_hidrante(n_lat=n_lat, n_em=n_em, **extra)
    red.parametros.modo_emisor = ModoEmisor.EMISOR_PRESION
    if pendiente:      # sube 5 cm/m por el lateral y 4 por el portalateral
        for n in red.nodos.values():
            n.cota = 100 + 0.05 * abs(n.x) + 0.04 * abs(n.y - 100)
    if telescopico:
        for lado in "AB":
            for k in range(n_lat // 2, n_lat):
                red.tramos[f"TP{lado}{k}"].tuberia = pvc('1"')
    if autocompensante:
        ac = catalogo_emisores_por_defecto().buscar("Gotero AC 1.6 L/h")
        for n in red.nodos.values():
            if n.tipo == TipoNodo.EMISOR:
                n.emisor = ac
    solver.resolver(red)
    return dp.calcular(red)


def lateral_y_portalateral(**k):
    from agroft_hidraulica.gui import diagrama_presiones as gui_dp
    d = _diagramas(**k)
    return _de_archivo(lambda ruta: gui_dp.imagen(d, ruta, 1200, 460))


def subunidad(tema="presentacion", **k):
    from agroft_hidraulica.gui import diagrama_presiones as gui_dp
    k.setdefault("n_lat", 6)
    d = _diagramas(**k)
    return _de_archivo(lambda ruta: gui_dp.imagen(d, ruta, 1100, 560,
                                                  cual=gui_dp.SUBUNIDAD, tema=tema))


# --- red matriz -----------------------------------------------------------

def red_matriz():
    """Bomba, matriz con dos derivaciones y tres subunidades con su reductora,
    sobre un terreno que sube: lo que dibuja el diagrama de la red matriz."""
    from agroft_hidraulica.core.red import (CurvaBomba, ModoEmisor, Nodo, Red, TipoNodo,
                                            TipoTramo, TipoValvula, Tramo)
    from test_adt_reductoras import CURVA_KV52, MANGUERA, NC, pvc

    r = Red()
    r.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    r.parametros.margen_seguridad = 0.0
    r.add_nodo(Nodo("W", TipoNodo.BOMBEO, 0, 0, 100.0, carga_fija=100.0))
    r.add_nodo(Nodo("B", TipoNodo.UNION, 2, 0, 100.0))
    r.add_nodo(Nodo("J1", TipoNodo.UNION, 150, 0, 102.0))
    r.add_nodo(Nodo("J2", TipoNodo.UNION, 300, 0, 105.0))
    ramas = (("A", "J1", 150, 80, 104.0), ("B", "J2", 300, -60, 108.0),
             ("C", "J2", 380, 40, 110.0))
    n_em = 20
    q = len(ramas) * n_em * NC.q_nominal_m3s if hasattr(NC, "q_nominal_m3s") else 2e-4
    r.add_tramo(Tramo("P", TipoTramo.BOMBA, "W", "B", 2.0,
                      bomba=CurvaBomba.de_un_punto(max(q, 1e-5), 40.0)))
    r.add_tramo(Tramo("M1", TipoTramo.MATRIZ, "B", "J1", 148, tuberia=pvc('2"')))
    r.add_tramo(Tramo("M2", TipoTramo.MATRIZ, "J1", "J2", 150, tuberia=pvc('2"')))
    for rama, de, x, y, cota in ramas:
        r.add_nodo(Nodo(f"V{rama}", TipoNodo.UNION, x, y, cota))
        largo = ((x - r.nodos[de].x) ** 2 + (y - r.nodos[de].y) ** 2) ** 0.5
        r.add_tramo(Tramo(f"C{rama}", TipoTramo.MATRIZ, de, f"V{rama}", largo,
                          tuberia=pvc('1"')))
        r.add_nodo(Nodo(f"H{rama}", TipoNodo.UNION, x + 1, y, cota))
        r.add_tramo(Tramo(f"VA{rama}", TipoTramo.VALVULA, f"V{rama}", f"H{rama}", 1.0,
                          valvula=TipoValvula.PRV, consigna=12.0, diametro_valvula=25.0,
                          curva_valvula=list(CURVA_KV52), subunidad=f"S{rama}"))
        previo = f"H{rama}"
        for j in range(n_em):
            e = f"E{rama}{j}"
            r.add_nodo(Nodo(e, TipoNodo.EMISOR, x + 1 + j, y, cota, emisor=NC))
            r.add_tramo(Tramo(f"T{e}", TipoTramo.LATERAL, previo, e, 1.0, tuberia=MANGUERA))
            previo = e
    return r


def matriz_vacia():
    from agroft_hidraulica.gui import diagrama_presiones as gui_dp
    return _de_archivo(lambda ruta: gui_dp.imagen_matriz(
        None, [], {}, ruta, ancho=900, alto=500, titulo="Sin calcular\nT1"))


def matriz(vista="plano", color="verde", con_rejilla=True, rotulos=None, empinado=False):
    from agroft_hidraulica.core import adt as adt_mod
    from agroft_hidraulica.core import diagrama_matriz as dm
    from agroft_hidraulica.core import solver
    from agroft_hidraulica.gui import diagrama_presiones as gui_dp

    red = red_matriz()
    solver.resolver(red)
    dg = dm.calcular(red, adt_mod.calcular_adt(red), turno="T1")
    polis = [("SA", "SA", "1", [(150, 80), (175, 80), (175, 110), (150, 110)]),
             ("SB", "SB", "1", [(300, -60), (325, -60), (325, -90), (300, -90)]),
             ("SC", "SC", "1", [(380, 40), (410, 40), (410, 70), (380, 70)]),
             ("SD", "SD", "2", [(60, -80), (110, -80), (110, -40), (60, -40)])]
    xs = [-20.0, 100.0, 200.0, 300.0, 430.0]
    ys = [-110.0, -40.0, 30.0, 120.0]
    z = [[100.0 + x / 40.0 + (y + 110.0) / 60.0 for x in xs] for y in ys]
    if empinado:       # subunidades grandes sobre una ladera: pasan curvas maestras
        polis = [("SA", "SA", "1", [(150, 80), (260, 80), (260, 118), (150, 118)]),
                 ("SB", "SB", "1", [(300, -60), (425, -60), (425, -105), (300, -105)]),
                 ("SC", "SC", "1", [(380, 40), (428, 40), (428, 115), (380, 115)]),
                 ("SD", "SD", "2", [(0, -100), (110, -100), (110, -30), (0, -30)])]
        # rejilla fina: las curvas se recortan a las subunidades por sus vértices
        xs = [-20.0 + 10.0 * i for i in range(46)]
        ys = [-110.0 + 10.0 * j for j in range(24)]
        z = [[100.0 + x / 9.0 + (y + 110.0) / 14.0 + 1.5 * ((x / 60.0) % 1.0) for x in xs]
             for y in ys]
    curvas = dm.curvas_de_nivel(xs, ys, z, 1.0)
    datos = gui_dp.DatosMatriz([("T1", dg)], polis, curvas)
    rejilla = (xs, ys, [list(f) for f in z]) if con_rejilla else None
    extra = {"rotulos": rotulos} if rotulos else {}
    return _de_archivo(lambda ruta: gui_dp.imagen_matriz(
        dg, *datos.dibujo(dg), ruta, ancho=1300, alto=830, titulo="Matriz de prueba",
        rejilla=rejilla, vista=vista, color=color, **extra))


def escenas() -> Dict[str, Callable]:
    """{nombre: función que dibuja la escena}. El orden es el del volcado."""
    from agroft_hidraulica.core import diagrama_matriz as dm
    from agroft_hidraulica.gui import diagrama_matriz as gmz
    from agroft_hidraulica.gui import diagrama_presiones as gui_dp

    e: Dict[str, Callable] = {
        "perfil": lambda: perfil(),
        "perfil_calderin": lambda: perfil(proteccion="calderin"),
        "perfil_ventosas": lambda: perfil(proteccion="calderin_ventosas"),
        "perfil_sin_mde": lambda: perfil(mde=False),
        "perfil_accesorios": lambda: perfil(juntas=True),
        "perfil_alivio": lambda: perfil(juntas=True, alivio=True),
        "lateral_portalateral": lateral_y_portalateral,
    }
    for clave, _titulo in gui_dp.TEMAS:
        e[f"subunidad_{clave}"] = (lambda c=clave: subunidad(c))
    e["subunidad_pendiente"] = lambda: subunidad(
        "presentacion", n_lat=20, n_em=60, pendiente=True, carga=112.0)
    e["subunidad_pendiente_viridis"] = lambda: subunidad(
        "viridis", n_lat=20, n_em=60, pendiente=True, carga=112.0)
    e["subunidad_telescopica"] = lambda: subunidad("presentacion", n_lat=8, telescopico=True)
    e["subunidad_autocompensante"] = lambda: subunidad(
        "presentacion", n_lat=4, n_em=60, autocompensante=True, carga=125.0)
    e["lateral_portalateral_telescopico"] = lambda: lateral_y_portalateral(
        n_lat=8, telescopico=True)
    e["subunidad_presentacion_3_laterales"] = lambda: subunidad("presentacion", n_lat=3)
    e["subunidad_presentacion_14_laterales"] = lambda: subunidad("presentacion", n_lat=14)
    e["matriz_plano"] = lambda: matriz(gmz.PLANO)
    e["matriz_plano_sin_rejilla"] = lambda: matriz(gmz.PLANO, con_rejilla=False)
    e["matriz_plano_terreno"] = lambda: matriz(gmz.PLANO, color="terreno")
    e["matriz_vacia"] = matriz_vacia
    e["matriz_plano_ladera"] = lambda: matriz(gmz.PLANO, empinado=True)
    e["matriz_plano_ladera_terreno"] = lambda: matriz(gmz.PLANO, color="terreno", empinado=True)
    e["matriz_3d_ladera"] = lambda: matriz(gmz.TERRENO_3D, empinado=True)
    e["matriz_3d_ladera_viridis"] = lambda: matriz(gmz.TERRENO_3D, color="viridis",
                                                   empinado=True)
    e["matriz_3d"] = lambda: matriz(gmz.TERRENO_3D)
    e["matriz_3d_terreno"] = lambda: matriz(gmz.TERRENO_3D, color="terreno")
    otro = [r for r in (getattr(dm, "ROTULO_PRESION", None),) if r]
    if otro:
        e["matriz_plano_presion"] = lambda: matriz(gmz.PLANO, rotulos=otro[0])
        e["matriz_3d_presion"] = lambda: matriz(gmz.TERRENO_3D, rotulos=otro[0])
    return e


# --- medidas --------------------------------------------------------------

def huella(img) -> bytes:
    """Los píxeles, tal cual: dos imágenes iguales dan la misma huella."""
    from qgis.PyQt.QtGui import QImage
    fmt = getattr(QImage, "Format_ARGB32", None) or QImage.Format.Format_ARGB32
    c = img.convertToFormat(fmt)
    bits = c.constBits()
    bits.setsize(c.sizeInBytes())
    return bytes(bits)


def tinta(img, paso: int = 2) -> float:
    """Fracción de píxeles que no son del color del fondo (la esquina)."""
    fondo = img.pixel(0, 0)
    n = total = 0
    for y in range(0, img.height(), paso):
        for x in range(0, img.width(), paso):
            total += 1
            if img.pixel(x, y) != fondo:
                n += 1
    return n / float(total or 1)


def colores(img, paso: int = 2) -> int:
    """Cuántos colores distintos hay (muestreado)."""
    return len({img.pixel(x, y) for y in range(0, img.height(), paso)
                for x in range(0, img.width(), paso)})


def cuantos_de(img, rgb, tolerancia: int = 12, paso: int = 1) -> int:
    from qgis.PyQt.QtGui import QColor
    n = 0
    for y in range(0, img.height(), paso):
        for x in range(0, img.width(), paso):
            c = QColor(img.pixel(x, y))
            if abs(c.red() - rgb[0]) <= tolerancia and abs(c.green() - rgb[1]) <= tolerancia \
                    and abs(c.blue() - rgb[2]) <= tolerancia:
                n += 1
    return n


def diferencia(a, b) -> int:
    """Píxeles que cambian entre dos imágenes (−1 si no miden lo mismo)."""
    if a.size() != b.size():
        return -1
    ha, hb = huella(a), huella(b)
    if ha == hb:
        return 0
    return sum(1 for i in range(0, len(ha), 4) if ha[i:i + 4] != hb[i:i + 4])


# --- volcar y comparar ----------------------------------------------------

def volcar(carpeta: str) -> int:
    preparar()
    os.makedirs(carpeta, exist_ok=True)
    n = 0
    for nombre, dibujar in escenas().items():
        dibujar().save(os.path.join(carpeta, nombre + ".png"))
        n += 1
    return n


def comparar(antes: str, despues: str) -> int:
    """Cuántas escenas cambian. Las imprime con sus píxeles distintos."""
    preparar()
    from qgis.PyQt.QtGui import QImage
    distintas = 0
    nombres = sorted(set(os.listdir(antes)) | set(os.listdir(despues)))
    for nombre in nombres:
        ra, rb = os.path.join(antes, nombre), os.path.join(despues, nombre)
        if not (os.path.exists(ra) and os.path.exists(rb)):
            print(f"FALTA   {nombre}")
            distintas += 1
            continue
        d = diferencia(QImage(ra), QImage(rb))
        if d:
            distintas += 1
        print(f"{'igual  ' if d == 0 else 'CAMBIA '} {nombre}" + (f"  ({d} px)" if d else ""))
    print(f"{len(nombres) - distintas} de {len(nombres)} escenas idénticas")
    return distintas


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "volcar":
        print(volcar(sys.argv[2]), "escenas")
    elif len(sys.argv) == 4 and sys.argv[1] == "comparar":
        sys.exit(1 if comparar(sys.argv[2], sys.argv[3]) else 0)
    else:
        print(__doc__)
