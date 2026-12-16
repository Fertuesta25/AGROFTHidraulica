"""Grupos de capas del plugin y vistas del proyecto (0.87), sobre un árbol falso
con la misma forma que `QgsLayerTreeGroup`: hijos, clonar, insertar, propiedades."""

from __future__ import annotations

import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(RAIZ))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from agroft_hidraulica.tests import test_ciclo_vida as cv   # noqa: E402
except ImportError:                                           # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_ciclo_vida as cv                              # noqa: E402


class Capa:
    def __init__(self, nombre, tabla=""):
        self._n, self.tabla = nombre, tabla or nombre

    def id(self):
        return f"id_{self._n}"

    def name(self):
        return self._n

    def source(self):
        return f"/x/{self._n}.dxf" if self._n.startswith("CAD") else "/x/p.gpkg"


class Nodo:
    def __init__(self, padre=None):
        self._padre = padre
        self._props = {}
        self._visible = True

    def parent(self):
        return self._padre

    def customProperty(self, k, d=None):
        return self._props.get(k, d)

    def setCustomProperty(self, k, v):
        self._props[k] = v

    def setItemVisibilityChecked(self, v):
        self._visible = bool(v)

    def itemVisibilityChecked(self):
        return self._visible


class NodoCapa(Nodo):
    def __init__(self, capa, padre=None):
        super().__init__(padre)
        self._capa = capa

    def layer(self):
        return self._capa

    def layerId(self):
        return self._capa.id()

    def clone(self):
        n = NodoCapa(self._capa)
        n._props, n._visible = dict(self._props), self._visible
        return n


class Grupo(Nodo):
    def __init__(self, nombre, padre=None):
        super().__init__(padre)
        self._nombre = nombre
        self.hijos = []

    def name(self):
        return self._nombre

    def setName(self, n):
        self._nombre = n

    def children(self):
        return list(self.hijos)

    def insertChildNode(self, i, nodo):
        nodo._padre = self
        self.hijos.insert(i, nodo)

    def removeChildNode(self, nodo):
        self.hijos = [h for h in self.hijos if h is not nodo]

    def insertGroup(self, i, nombre):
        g = Grupo(nombre, self)
        self.hijos.insert(i, g)
        return g

    def addLayer(self, capa):
        n = NodoCapa(capa, self)
        self.hijos.append(n)
        return n

    def findLayer(self, ident):
        for h in self.hijos:
            if isinstance(h, Grupo):
                r = h.findLayer(ident)
                if r is not None:
                    return r
            elif h.layerId() == ident:
                return h
        return None

    def findLayers(self):
        out = []
        for h in self.hijos:
            out += h.findLayers() if isinstance(h, Grupo) else [h]
        return out

    def findGroup(self, nombre):
        for h in self.hijos:
            if isinstance(h, Grupo):
                if h.name() == nombre:
                    return h
                r = h.findGroup(nombre)
                if r is not None:
                    return r
        return None

    def setExpanded(self, _v):
        pass

    def clone(self):
        g = Grupo(self._nombre)
        g._props, g._visible = dict(self._props), self._visible
        for h in self.hijos:
            c = h.clone()
            c._padre = g
            g.hijos.append(c)
        return g


def nombres(g):
    return [h.name() if isinstance(h, Grupo) else h.layer().name() for h in g.children()]


@unittest.skipIf(cv.QT is None, "Se necesita Qt para importar el plugin")
class Organizar(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cv._preparar_entorno()
        from agroft_hidraulica.gis import organizar, vistas

        cls.org, cls.vistas = organizar, vistas

    def proyecto_viejo(self):
        """El árbol de un proyecto de la 0.86: grupos sueltos y la red en la raíz."""
        r = Grupo("raiz")
        pres = r.insertGroup(0, "Presentación")
        pres.addLayer(Capa("Matriz · tuberías"))
        tur = r.insertGroup(1, "Turnos de riego")
        for n in (1, 2):
            t = Grupo(f"Turno {n}", tur)
            tur.hijos.append(t)
            t.addLayer(Capa(f"T{n} · presión"))
            t.addLayer(Capa(f"T{n} · velocidad"))
        res = r.insertGroup(2, "Resultados")
        for nombre in ("Presión en los nodos", "Velocidad en las tuberías"):
            res.addLayer(Capa(nombre))
        r.addLayer(Capa("Ortofoto del cliente"))
        self.nodos = r.addLayer(Capa("red_nodos")).layer()
        self.tramos = r.addLayer(Capa("red_tramos")).layer()
        self.sub = r.addLayer(Capa("Subunidades de riego", "riego_sectores")).layer()
        self.dem = r.addLayer(Capa("DEM uva")).layer()
        self.cad = r.addLayer(Capa("CAD red principal")).layer()
        cat = r.insertGroup(len(r.hijos), "Catálogo de tuberías")
        cat.addLayer(Capa("cat_tuberias"))
        return r

    def test_ordenar_un_proyecto_viejo(self):
        r = self.proyecto_viejo()
        n, _m = self.org.ordenar([self.nodos, self.tramos, self.sub], [self.dem, self.cad], raiz=r)
        self.assertGreater(n, 0)
        self.assertEqual(nombres(r)[:6], ["Presentación", "Resultados", "Red", "Base",
                                         "Catálogos", "Ortofoto del cliente"])
        res = self.org.buscar("resultados", r)
        self.assertEqual(nombres(res), ["Turnos de riego", "Red completa"])
        self.assertEqual(nombres(self.org.buscar("resultados_red", r)),
                         ["Presión en los nodos", "Velocidad en las tuberías"])
        self.assertEqual(nombres(self.org.buscar("red", r)),
                         ["red_nodos", "red_tramos", "Subunidades de riego"])
        self.assertEqual(nombres(self.org.buscar("base", r)), ["DEM uva", "CAD red principal"])
        # la capa ajena se queda fuera de los grupos
        self.assertIs(r.findLayer("id_Ortofoto del cliente").parent(), r)
        # y otra vez: nada que mover
        n2, msgs = self.org.ordenar([self.nodos, self.tramos, self.sub], [self.dem], raiz=r)
        self.assertEqual(n2, 0)
        self.assertIn("ya estaban", msgs[0])

    def test_un_grupo_nuevo_va_a_su_sitio(self):
        r = self.proyecto_viejo()
        self.org.ordenar([self.nodos], [], raiz=r)
        nuevo = r.insertGroup(0, "Plano de obra")
        nuevo.addLayer(Capa("Plano · rótulos"))
        g = self.org.colocar(nuevo, "plano", r)
        self.assertEqual(nombres(r)[:3], ["Presentación", "Resultados", "Plano de obra"])
        self.assertEqual(nombres(g), ["Plano · rótulos"])
        v = self.org.asegurar("verificacion", r)
        self.assertIs(v.parent(), self.org.buscar("resultados", r))
        self.assertEqual(nombres(v.parent())[-1], "Verificación")

    def test_al_rehacer_un_grupo_no_conviven_dos_resultados(self):
        """Caso real: al recargar el plugin en un proyecto de la 0.86, reponer los
        turnos creaba el contenedor «Resultados» junto al «Resultados» viejo."""
        r = self.proyecto_viejo()
        viejo = r.findGroup("Turnos de riego")
        r.removeChildNode(viejo)
        nuevo = r.insertGroup(0, "Turnos de riego")
        self.org.colocar(nuevo, "turnos", r)
        raiz_nombres = nombres(r)
        self.assertEqual(raiz_nombres.count("Resultados"), 1)
        self.assertEqual(nombres(self.org.buscar("resultados", r)),
                         ["Turnos de riego", "Red completa"])
        # las capas sueltas, donde estaban
        self.assertIs(r.findLayer("id_red_nodos").parent(), r)

    def test_un_grupo_del_usuario_con_el_mismo_nombre_no_se_confunde(self):
        r = Grupo("raiz")
        suyo = r.insertGroup(0, "Red")        # del usuario: sin la propiedad
        suyo.addLayer(Capa("vías"))
        nodos = r.addLayer(Capa("red_nodos")).layer()
        self.org.ordenar([nodos], [], raiz=r)
        red = self.org.buscar("red", r)
        self.assertIsNot(red, suyo)
        self.assertEqual(nombres(red), ["red_nodos"])
        self.assertEqual(nombres(suyo), ["vías"])

    def test_lo_automatico_no_reordena_dentro_de_red(self):
        r = Grupo("raiz")
        a = r.addLayer(Capa("red_nodos")).layer()
        b = r.addLayer(Capa("red_tramos")).layer()
        self.org.ordenar([a, b], [], raiz=r)
        red = self.org.buscar("red", r)
        red.hijos.reverse()                   # el usuario puso los tramos arriba
        nueva = r.addLayer(Capa("Fundo", "riego_lotes")).layer()
        self.org._a_grupo([a, b, nueva], "red", r, solo_fuera=True)
        self.assertEqual(nombres(red), ["red_tramos", "red_nodos", "Fundo"])

    def test_el_doble_viejo_sin_arbol_no_rompe(self):
        class Pobre:
            def children(self):
                return []

        self.assertIsNone(self.org.asegurar("red", Pobre()))
        g = object()
        self.assertIs(self.org.colocar(g, "plano", Pobre()), g)

    # --- vistas -------------------------------------------------------

    def test_vistas_y_su_visibilidad(self):
        r = self.proyecto_viejo()
        self.org.ordenar([self.nodos, self.tramos, self.sub], [self.dem], raiz=r)
        self.vistas._tabla = lambda capa: capa.tabla
        lista = self.vistas.listar(r)
        titulos = [t for _c, t in lista]
        self.assertEqual(titulos[0], "Diseño")
        self.assertIn("Resultados · Presión en los nodos", titulos)
        self.assertIn("Turno 2 · velocidad", titulos)
        clave = dict((t, c) for c, t in lista)["Turno 2 · velocidad"]
        self.assertEqual(self.vistas.aplicar(clave, r), "Turno 2 · velocidad")
        vis = {n.layer().name(): n.itemVisibilityChecked() for n in r.findLayers()}
        self.assertTrue(vis["T2 · velocidad"])
        self.assertFalse(vis["T1 · presión"])
        self.assertFalse(vis["T2 · presión"])
        self.assertFalse(vis["Matriz · tuberías"])
        self.assertFalse(vis["red_tramos"], "la red se apaga: los resultados son su vista")
        self.assertTrue(vis["Subunidades de riego"], "las subunidades quedan de fondo")
        self.assertTrue(vis["DEM uva"])
        turno2 = r.findLayer("id_T2 · velocidad").parent()
        self.assertTrue(turno2.itemVisibilityChecked())
        self.assertTrue(turno2.parent().itemVisibilityChecked())
        self.assertFalse(r.findGroup("Turno 1").itemVisibilityChecked())
        self.vistas.aplicar("diseno", r)
        vis = {n.layer().name(): n.itemVisibilityChecked() for n in r.findLayers()}
        self.assertTrue(vis["red_tramos"])
        self.assertFalse(vis["T2 · velocidad"])
        self.assertIsNone(self.vistas.aplicar("res:no_existe", r))


if __name__ == "__main__":
    unittest.main()
