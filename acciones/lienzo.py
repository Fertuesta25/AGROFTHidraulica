"""Coordenadas del lienzo y de la red, y la herramienta de señalar con su resaltado.

Métodos del plugin: el estado vive en la instancia de `AgroftHidraulica`.
"""

from __future__ import annotations

from ..core.registro import silenciado

import math

from qgis.core import QgsPointXY

from ..compat import vivo
from ..core import perfil as perfil_mod
from ..gis import constructor
from ..gis import escala as escala_mod
from ..gis import sectores as sectores_mod
from ..gis import topologia as topo_mod
from ..gui.herramientas import (
    HerramientaSenalar,
)
from ..core.i18n import tr


class AccionesLienzo:


    # ------------------------------------------------------------------
    # edición topológica: repetir, borrar, invertir, partir, unir
    # ------------------------------------------------------------------

    def _invalidar_red_señalada(self):
        """La red cambió: hay que releerla para el enganche y el resaltado."""
        self._red_señalada = None
        self._indice_señalado = None
        self._refrescar_enganche_local()


    # --- el lienzo y las capas pueden estar en distinto CRS ----------------
    #
    # El ratón da coordenadas del LIENZO —el CRS del proyecto— y la red está en
    # el de sus capas. Mientras son el mismo no se nota nada; en cuanto el
    # usuario cambia el CRS del proyecto, o carga las capas en otro, cada clic
    # cae a kilómetros de la tubería que tiene debajo y NADA responde: ni se
    # elige el tramo, ni se resalta, ni se dibuja donde se pincha. Y no hay
    # ningún error: las dos coordenadas son números perfectamente válidos.

    def _crs_lienzo(self):
        try:
            return self.canvas.mapSettings().destinationCrs()
        except (AttributeError, RuntimeError):
            return None


    def _del_lienzo(self, x: float, y: float):
        """Un punto del ratón, en el CRS de la red."""
        ct = sectores_mod.transformacion(self._crs_lienzo(), self._crs_red())
        if ct is None:
            return float(x), float(y)
        try:
            p = ct.transform(QgsPointXY(float(x), float(y)))
            return p.x(), p.y()
        except Exception:  # noqa: BLE001 - un clic nunca puede tumbar la herramienta
            return float(x), float(y)


    def _al_lienzo(self, partes):
        """Polilíneas de la red, en el CRS del lienzo, para poder pintarlas."""
        if not partes:
            return partes
        ct = sectores_mod.transformacion(self._crs_red(), self._crs_lienzo())
        if ct is None:
            return partes
        salida = []
        for parte in partes:
            try:
                convertida = []
                for px, py in parte:
                    q = ct.transform(QgsPointXY(float(px), float(py)))
                    convertida.append((q.x(), q.y()))
                salida.append(convertida)
            except Exception:  # noqa: BLE001
                salida.append(parte)
        return salida


    def _en_crs_red(self, funcion):
        """Envuelve un callback del ratón para que reciba coordenadas de la red.

        Las herramientas entregan o dos números —un punto— o una lista de
        puntos, así que se atienden las dos formas aquí, en el único sitio por
        el que pasan todas.
        """

        def envoltura(*args):
            if len(args) >= 2 and isinstance(args[0], (int, float)):
                x, y = self._del_lienzo(args[0], args[1])
                return funcion(x, y, *args[2:])
            if args and isinstance(args[0], (list, tuple)):
                puntos = [self._del_lienzo(p[0], p[1]) for p in args[0]]
                return funcion(puntos, *args[1:])
            return funcion(*args)

        return envoltura


    def _resaltado_en_crs_red(self, funcion):
        """Igual, y además devuelve el resaltado al CRS del lienzo para pintarlo."""
        if funcion is None:
            return None

        def envoltura(x, y):
            px, py = self._del_lienzo(x, y)
            return self._al_lienzo(funcion(px, py))

        return envoltura


    def _avisar_crs(self):
        """Dice, una sola vez, que el proyecto y las capas no coinciden."""
        lienzo, red = self._crs_lienzo(), self._crs_red()
        if lienzo is None or red is None or lienzo == red:
            return
        try:
            marca = (lienzo.authid(), red.authid())
        except (AttributeError, RuntimeError):
            return
        if getattr(self, "_crs_avisado", None) == marca:
            return
        self._crs_avisado = marca
        self.panel.mensaje(
            tr("El proyecto está en {marca_0} y las capas de la red en {marca_1}. El plugin convierte las coordenadas, así que puede trabajar; pero si algo cae donde no toca, ponga el proyecto en el CRS de las capas (Proyecto → Propiedades → SRC).").format(marca_0=marca[0], marca_1=marca[1]),
            "aviso",
        )


    def _avisar_escala(self):
        """Dice, una vez, si el CRS de la red deforma las distancias.

        Va aparte del aviso de CRS distintos porque son cosas independientes:
        el proyecto y las capas pueden coincidir perfectamente y estar los dos
        en un sistema que mide mal. De hecho es el caso más peligroso, porque
        entonces no hay ningún síntoma: todo responde, todo se dibuja donde
        toca, y las longitudes salen sesgadas sin que nada chirríe.
        """
        if not vivo(self.capa_tramos):
            return
        try:
            factor, aviso = escala_mod.revisar(self.capa_tramos)
        except Exception:  # noqa: BLE001
            silenciado()
            return
        if not aviso:
            return
        marca = round(factor, 5)
        if getattr(self, "_escala_avisada", None) == marca:
            return
        self._escala_avisada = marca
        self.panel.mensaje(aviso, "aviso")


    def _tolerancia_mapa(self, pixeles: float = 14.0) -> float:
        """Tolerancia de selección en unidades de la RED, según el zoom.

        Se mide en píxeles y no en metros porque lo que el usuario juzga al
        hacer clic es la distancia en pantalla: a escala 1:200 quince metros
        son media pantalla, y a 1:20 000 son un píxel. Y se devuelve en las
        unidades de la red porque con ella se compara: si el lienzo va en otro
        CRS, la tolerancia del lienzo no significa nada allí.
        """
        try:
            tol = float(self.canvas.mapUnitsPerPixel()) * pixeles
        except (AttributeError, TypeError, ValueError):
            return 1.0
        ct = sectores_mod.transformacion(self._crs_lienzo(), self._crs_red())
        if ct is None or tol <= 0:
            return tol
        try:
            centro = self.canvas.extent().center()
            a = ct.transform(QgsPointXY(centro.x(), centro.y()))
            b = ct.transform(QgsPointXY(centro.x() + tol, centro.y()))
            return math.hypot(b.x() - a.x(), b.y() - a.y()) or tol
        except Exception:  # noqa: BLE001
            return tol


    def _tramos_seleccionados(self):
        if not vivo(self.capa_tramos):
            return []
        return [
            str(f["id"])
            for f in self.capa_tramos.getSelectedFeatures()
            if f["id"] not in (None, "")
        ]


    def _señalar(self, clave: str, ayuda: str, forma: str, color, engancha=False,
                 enganche_propio=None):
        """Deja el ratón esperando un clic sobre un elemento ya dibujado.

        La red se construye una vez, al activar la herramienta, y se guarda: el
        resaltado se consulta en cada movimiento del ratón y reconstruirla ahí
        dejaría el mapa inservible en una red de dos mil emisores.
        """
        if not self._asegurar_capas():
            self._soltar()
            return None
        self._red_señalada = None
        self._indice_señalado = None
        self.herramienta = HerramientaSenalar(
            self.canvas,
            self._tras_dibujar(getattr(self, f"_al_señalar_{clave}")),
            ayuda,
            forma=forma,
            color=color,
            engancha=engancha,
            resaltar=self._resaltado_en_crs_red(getattr(self, f"_resaltar_{clave}", None)),
            enganche_propio=enganche_propio,
        )
        self._usar_herramienta(self.herramienta)
        return self.herramienta


    # --- resaltado bajo el cursor ---------------------------------------

    def _red_en_cache(self):
        """Red construida una sola vez por herramienta activa."""
        if getattr(self, "_red_señalada", None) is None:
            if not vivo(self.capa_nodos) or not vivo(self.capa_tramos):
                return None
            try:
                red, _avisos = constructor.construir_red(
                    self.capa_nodos,
                    self.capa_tramos,
                    self.panel.catalogo_emisores,
                    self.panel.leer_parametros(),
                    catalogo_tuberias=self.panel.catalogo_tuberias,
                )
            except Exception:  # noqa: BLE001 - el resaltado nunca puede romper
                silenciado()
                return None
            self._red_señalada = red
        return self._red_señalada


    def _red_para_señalar(self):
        """La red ya leída al activar la herramienta, o leída ahora.

        Leer la red de las capas es lo que más tarda en una red grande (unos
        2 s con 15 000 tramos), y la herramienta ya la leyó para el resaltado:
        al hacer clic se usa esa, en vez de leerla otra vez.
        """
        red = getattr(self, "_red_señalada", None)
        if red is not None:
            return red
        red = self._construir_red_laxa()
        if red is not None:
            self._red_señalada = red
        return red


    def _arbol_señalado(self, red):
        """El árbol de la red señalada, hecho una vez: no cambia al moverse."""
        guardado = getattr(self, "_arbol_guardado", None)
        if guardado is None or guardado[0] is not red:
            guardado = self._arbol_guardado = (red, red.arbol())
        return guardado[1]


    def _poner_tuberias_en_cache(self, red, cambios) -> None:
        """Tras cambiar tuberías, la red guardada se pone al día sin releerla.

        Cambiar el diámetro no mueve nada: ni nodos ni tramos ni geometría. No
        hace falta tirar la red ni el índice, solo poner la tubería nueva.
        """
        if red is None or red is not getattr(self, "_red_señalada", None):
            self._invalidar_red_señalada()
            return
        for tid, tuberia in (cambios or {}).items():
            tramo = red.tramos.get(tid)
            if tramo is not None:
                tramo.tuberia = tuberia


    def _tramo_bajo_cursor(self, x, y):
        """El tramo bajo el cursor, con el índice espacial guardado.

        El resaltado lo pide a cada movimiento del ratón; rehacer el índice de
        la capa cada vez era casi todo lo que tardaba. Se guarda mientras la
        herramienta está activa y se tira con la red señalada.
        """
        indice = getattr(self, "_indice_señalado", None)
        if indice is None and vivo(self.capa_tramos):
            indice = self._indice_señalado = topo_mod.indice_de(self.capa_tramos)
        return topo_mod.tramo_bajo(self.capa_tramos, (x, y), self._tolerancia_mapa(),
                                   indice=indice)


    def _geometria_de(self, ids_tramos):
        """Polilíneas de esos tramos, para pintarlas resaltadas."""
        objetivo = set(ids_tramos)
        partes = []
        for f in self.capa_tramos.getFeatures():
            if str(f["id"]) not in objetivo:
                continue
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            trozos = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            for trozo in trozos:
                if len(trozo) >= 2:
                    partes.append([(p.x(), p.y()) for p in trozo])
        return partes


    def _resaltar_borrar(self, x, y):
        """El lateral entero que se va a borrar."""
        f = self._tramo_bajo_cursor(x, y)
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        return self._geometria_de(topo_mod.cadena_de(red, str(f["id"])))


    def _resaltar_invertir(self, x, y):
        f = self._tramo_bajo_cursor(x, y)
        return None if f is None else self._geometria_de([str(f["id"])])


    def _resaltar_partir(self, x, y):
        """La tubería que se va a partir, con una marca en el punto de corte.

        La marca sale del mismo `corte_sugerido` que atiende al clic, así que la
        cruz está donde va a quedar el nodo y no donde cayó el ratón. Cuando el
        corte viene enganchado —un cruce, un nodo encima, un codo— la cruz lleva
        además un rombo alrededor: es la diferencia entre «corto por aquí» y
        «corto exactamente en esto».
        """
        f = self._tramo_bajo_cursor(x, y)
        if f is None:
            return None
        partes = self._geometria_de([str(f["id"])])
        if not partes:
            return None
        corte = topo_mod.corte_sugerido(
            self.capa_tramos, self.capa_nodos, f, (x, y), self._tolerancia_mapa()
        )
        cx, cy = corte.punto
        brazo = max(self._tolerancia_mapa(6.0), 1e-6)
        partes.append([(cx - brazo, cy), (cx + brazo, cy)])
        partes.append([(cx, cy - brazo), (cx, cy + brazo)])
        if corte.enganchado:
            partes.append(
                [
                    (cx - brazo, cy),
                    (cx, cy + brazo),
                    (cx + brazo, cy),
                    (cx, cy - brazo),
                    (cx - brazo, cy),
                ]
            )
        return partes


    def _resaltar_perfil(self, x, y):
        """La ruta desde la fuente hasta el tramo señalado."""
        f = self._tramo_bajo_cursor(x, y)
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        ruta = perfil_mod.ruta_desde_fuente(red, str(f["id"]))
        return self._geometria_de(ruta[0]) if ruta else None


    def _resaltar_unir(self, x, y):
        """Los dos tramos que se van a fundir."""
        f = topo_mod.nodo_bajo(self.capa_nodos, (x, y), self._tolerancia_mapa())
        red = self._red_en_cache()
        if f is None or red is None:
            return None
        vecinos = red.adyacencia().get(str(f["id"]), [])
        return self._geometria_de([tid for tid, _ in vecinos])


    def _tramo_en(self, x: float, y: float):
        """(feature, id) del tramo bajo el punto, o (None, None) con aviso."""
        tol = self._tolerancia_mapa()
        indice = getattr(self, "_indice_señalado", None)
        f = topo_mod.tramo_bajo(self.capa_tramos, (x, y), tol, indice=indice)
        if f is None:
            self.panel.mensaje(self._por_que_no_hay_tramo((x, y), tol), "aviso")
            return None, None
        return f, str(f["id"])


    def _por_que_no_hay_tramo(self, punto, tolerancia: float) -> str:
        """El mensaje con los números dentro, en vez de «acérquese un poco más».

        Un clic que no encuentra nada puede ser un clic torpe o puede ser que la
        red esté a ochocientos kilómetros porque el proyecto y las capas no
        comparten sistema de coordenadas. Son cosas muy distintas y el mensaje
        de antes valía igual para las dos, que es como no decir nada.
        """
        base = tr("No hay ninguna tubería bajo el clic.")
        try:
            cerca, dist = topo_mod.mas_cercano_con_distancia(
                self.capa_tramos, punto, linea=True
            )
        except Exception:  # noqa: BLE001 - un aviso nunca puede fallar
            cerca, dist = None, None
        if cerca is None or dist is None:
            return base + tr(" La capa de tramos no tiene ninguna tubería dibujada.")
        base += (
            tr(" La más cercana ({cerca_id}) está a {dist:,.2f} m y la tolerancia del clic es {tolerancia:,.2f} m.").format(cerca_id=cerca['id'], dist=dist, tolerancia=tolerancia)
        )
        if dist > max(100.0, tolerancia * 1000):
            lienzo, red = self._crs_lienzo(), self._crs_red()
            try:
                codigos = (lienzo.authid(), red.authid())
            except (AttributeError, RuntimeError):
                codigos = None
            if codigos and codigos[0] != codigos[1]:
                base += (
                    tr(" Esa distancia es disparatada: el proyecto está en {codigos_0} y las capas en {codigos_1}. Ponga el proyecto en el CRS de las capas (Proyecto → Propiedades → SRC).").format(codigos_0=codigos[0], codigos_1=codigos[1])
                )
            else:
                base += tr(" Esa distancia es disparatada: revise dónde está dibujada la red.")
        else:
            base += tr(" Acérquese un poco más o haga clic más cerca de la línea.")
        return base
