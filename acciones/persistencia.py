"""Los parámetros del diseño, guardados dentro del proyecto de QGIS.

Se guardan como una entrada del proyecto (`QgsProject.writeEntry`), así que
viajan en el .qgz y no dependen del perfil de QGIS de quien lo abre. Qué se
guarda y cómo se lee está en `core/estado.py`; aquí solo se conecta con el
ciclo del proyecto:

    abrir proyecto   -> se repone el panel y lo que recuerda el plugin
    cambiar algo     -> se escribe la entrada (el proyecto queda con cambios)
    guardar          -> se vuelve a escribir, por si algo quedó sin avisar
    cerrar proyecto  -> todo vuelve a los valores de un proyecto nuevo

La entrada se escribe en cuanto algo cambia, y no solo al guardar: QGIS vuelca
las entradas al archivo antes de emitir `writeProject`, así que lo escrito en
ese momento llegaría tarde, al guardado siguiente.
"""

from __future__ import annotations

from ..core.registro import silenciado

from qgis.core import QgsProject

from ..compat import vivo
from ..core import estado as est
from ..core import sectorizar as sec_mod
from ..core import siembra as siembra_mod
from ..core.agronomia import DatosAgronomicos
from ..core.red import Tanque, TipoValvula
from ..gui import generadores as gen_mod
from ..core.i18n import tr

#: Milisegundos que se espera tras el último cambio antes de escribir: mover
#: una rueda de un control numérico no debería escribir veinte veces.
ESPERA_MS = 400


class AccionesPersistencia:
    """Mixin del plugin. Usa `self.panel` y el estado que el plugin recuerda."""

    # ------------------------------------------------------------------
    # conexión con el proyecto
    # ------------------------------------------------------------------

    def _conectar_persistencia(self):
        proyecto = QgsProject.instance()
        for nombre, receptor in self._senales_persistencia():
            senal = getattr(proyecto, nombre, None)
            if senal is not None:
                senal.connect(receptor)
        if vivo(self.panel):
            self.panel.estadoCambiado.connect(self._programar_guardado)
        # el plugin puede cargarse con un proyecto ya abierto
        self._leer_estado_del_proyecto(avisar=False)

    def _desconectar_persistencia(self):
        proyecto = QgsProject.instance()
        for nombre, receptor in self._senales_persistencia():
            senal = getattr(proyecto, nombre, None)
            if senal is None:
                continue
            try:
                senal.disconnect(receptor)
            except (TypeError, RuntimeError):
                pass
        temporizador = getattr(self, "_temporizador_estado", None)
        if temporizador is not None:
            try:
                temporizador.stop()
            except RuntimeError:
                pass
            self._temporizador_estado = None

    def _senales_persistencia(self):
        return (
            ("readProject", self._al_leer_proyecto),
            ("writeProject", self._al_escribir_proyecto),
            ("cleared", self._al_limpiar_proyecto),
        )

    def _al_leer_proyecto(self, *_a):
        self._leer_estado_del_proyecto(avisar=True)
        self._programar_restaurar_turnos()

    def _programar_restaurar_turnos(self, espera_ms: int = 1500):
        """Después de abrir: los resultados por turno guardados, y fuera las vistas vacías.

        Con un temporizador porque al leer el proyecto las capas todavía se están
        cargando; nada de esto puede impedir que el proyecto se abra.
        """
        try:
            from qgis.PyQt.QtCore import QTimer
        except ImportError:  # pragma: no cover
            return
        quitar = getattr(self, "_pres_quitar_vacia", None)
        restaurar = getattr(self, "_restaurar_turnos_seguro", None)

        def despues():
            if self._descargado or not vivo(self.panel):
                return
            if quitar is not None:
                try:
                    quitar()
                except Exception:  # noqa: BLE001
                    silenciado()
                    pass
            if restaurar is not None:
                restaurar()

        QTimer.singleShot(espera_ms, despues)

    def _al_escribir_proyecto(self, *_a):
        self._guardar_estado_en_proyecto()

    def _al_limpiar_proyecto(self, *_a):
        """Proyecto cerrado o nuevo: nada del anterior se queda en el plugin."""
        # una herramienta de dibujo seguiría en el lienzo apuntando a las capas
        # del proyecto cerrado, y el clic siguiente fallaría
        soltar = getattr(self, "soltar_herramienta", None)
        if soltar is not None and getattr(self, "herramienta", None) is not None:
            try:
                soltar()
            except RuntimeError:
                pass
        olvidar = getattr(self, "_olvidar_resultados", None)
        if olvidar is not None:
            olvidar()
        self._reponer_por_omision()
        refrescar = getattr(self, "refrescar_estado", None)
        if refrescar is not None:
            refrescar()

    def _reponer_por_omision(self):
        """El panel y lo que recuerda el plugin, como en un proyecto nuevo."""
        self._reponiendo_estado = True
        try:
            if vivo(self.panel):
                self.panel.restaurar_por_omision()
            self._aplicar_estado_del_plugin({})
        finally:
            self._reponiendo_estado = False
        # lo de un proyecto nuevo es lo que vale sin la entrada: no hay nada
        # que escribir hasta que el usuario cambie algo. Si no, abrir un
        # proyecto viejo lo dejaría marcado con cambios sin haber tocado nada
        self._ultimo_estado_escrito = (
            est.a_texto(self.estado_del_diseno()) if vivo(self.panel) else None
        )

    # ------------------------------------------------------------------
    # escribir
    # ------------------------------------------------------------------

    def _programar_guardado(self, *_a):
        """Escribe la entrada un momento después del último cambio."""
        if getattr(self, "_reponiendo_estado", False) or self._descargado:
            return
        temporizador = getattr(self, "_temporizador_estado", None)
        if temporizador is None:
            try:
                from qgis.PyQt.QtCore import QTimer
            except ImportError:
                self._guardar_estado_en_proyecto()
                return
            temporizador = QTimer()
            temporizador.setSingleShot(True)
            temporizador.setInterval(ESPERA_MS)
            temporizador.timeout.connect(self._guardar_estado_en_proyecto)
            self._temporizador_estado = temporizador
        temporizador.start()

    def estado_del_diseno(self) -> dict:
        """El panel y lo que recuerda el plugin, en tipos de JSON."""
        salida = {}
        if vivo(self.panel):
            salida["panel"] = self.panel.estado()
        salida.update(self._estado_del_plugin())
        return salida

    def _guardar_estado_en_proyecto(self) -> bool:
        """Escribe la entrada si cambió. Devuelve si escribió.

        Comparar con lo último escrito evita marcar el proyecto con cambios
        solo por haberlo abierto.
        """
        if self._descargado or not vivo(self.panel):
            return False
        if getattr(self, "_reponiendo_estado", False):
            return False
        texto = est.a_texto(self.estado_del_diseno())
        if texto == getattr(self, "_ultimo_estado_escrito", None):
            return False
        proyecto = QgsProject.instance()
        escribir = getattr(proyecto, "writeEntry", None)
        if escribir is None:
            return False
        escribir(est.AMBITO, est.CLAVE, texto)
        self._ultimo_estado_escrito = texto
        return True

    # ------------------------------------------------------------------
    # leer
    # ------------------------------------------------------------------

    def _texto_del_proyecto(self) -> str:
        leer = getattr(QgsProject.instance(), "readEntry", None)
        if leer is None:
            return ""
        valor = leer(est.AMBITO, est.CLAVE, "")
        # PyQGIS devuelve (texto, encontrado)
        if isinstance(valor, tuple):
            return valor[0] if len(valor) > 1 and valor[1] else ""
        return valor or ""

    def _leer_estado_del_proyecto(self, avisar: bool = True) -> bool:
        """Repone lo guardado en el proyecto. Devuelve si había algo."""
        texto = self._texto_del_proyecto()
        datos = est.de_texto(texto)
        if not datos:
            # un proyecto sin la entrada (de antes de la 0.24, o que nunca usó
            # el plugin) se abre con los valores de un proyecto nuevo, no con
            # los del proyecto que estaba abierto antes
            self._reponer_por_omision()
            return False
        avisos = []
        self._reponiendo_estado = True
        try:
            if vivo(self.panel):
                avisos = self.panel.aplicar_estado(datos.get("panel") or {})
            self._aplicar_estado_del_plugin(datos)
        finally:
            self._reponiendo_estado = False
        # lo repuesto es lo que hay escrito: no hay nada que volver a escribir
        self._ultimo_estado_escrito = est.a_texto(self.estado_del_diseno())
        if avisar and vivo(self.panel):
            self.panel.mensaje(tr("Parámetros del diseño leídos del proyecto."), "ok")
            self.panel.mensajes(avisos, "aviso")
        return True

    # ------------------------------------------------------------------
    # lo que recuerda el plugin fuera del panel
    # ------------------------------------------------------------------

    def _estado_del_plugin(self) -> dict:
        salida = {
            "agronomia": {
                "datos": est.a_dict(self._datos_agronomia),
                "clima": est.clima_a_dict(self._clima_agronomia),
                # el resultado no se guarda: se recalcula al abrir, y solo si
                # se había aceptado (unos datos a medio teclear no mandan)
                "aceptada": self.res_agronomia is not None,
            },
            "sectorizar": est.a_dict(self._opciones_sectorizar),
            "siembra": est.a_dict(self._opciones_siembra),
            "densidad_sembrada": self._densidad_sembrada,
            "tanque": est.a_dict(self._tanque_por_defecto),
            "tanque_nombre": self._nombre_tanque,
            "valvula": est.a_dict(self._config_valvula),
            "tiempo_cierre_valvula": self._tiempo_cierre_valvula,
            "desperdicio_metrado": self._desperdicio_metrado,
            "grupos_predimensionar": getattr(self, "_grupos_predimensionar", None),
            # el reparto en turnos: se rehace al calcular, con las capas de ese momento
            "turnos": getattr(self, "_turnos_guardados", None),
            # dónde se guardó la memoria la última vez: «Actualizar la memoria» la reescribe
            "ruta_memoria": getattr(self, "_ruta_memoria", None) or "",
        }
        tipo = self._config_valvula.tipo_valvula
        salida["valvula"]["tipo_valvula"] = tipo.value if isinstance(tipo, TipoValvula) else None
        return salida

    def _aplicar_estado_del_plugin(self, datos: dict):
        """Repone lo que el plugin recuerda. Con `{}`, lo de un proyecto nuevo."""
        agro = datos.get("agronomia") or {}
        self._datos_agronomia = (
            est.de_dict(DatosAgronomicos, agro["datos"])
            if isinstance(agro.get("datos"), dict)
            else None
        )
        self._clima_agronomia = est.clima_de_dict(agro.get("clima"))
        self.res_agronomia = None
        if agro.get("aceptada") and self._datos_agronomia is not None:
            try:
                from ..core import agronomia as ag

                res = ag.calcular(self._datos_agronomia)
                self.res_agronomia = res if res.ok else None
            except Exception:  # noqa: BLE001  abrir el proyecto no puede fallar por esto
                self.res_agronomia = None

        self._opciones_sectorizar = est.de_dict(sec_mod.Opciones, datos.get("sectorizar"))
        self._opciones_siembra = (
            est.de_dict(siembra_mod.Opciones, datos["siembra"])
            if isinstance(datos.get("siembra"), dict)
            else None
        )
        self._densidad_sembrada = _numero(datos.get("densidad_sembrada"), 0.0)
        self._tanque_por_defecto = est.de_dict(Tanque, datos.get("tanque"))
        nombre = datos.get("tanque_nombre")
        self._nombre_tanque = nombre if isinstance(nombre, str) else ""

        valvula = dict(datos.get("valvula") or {})
        tipo = valvula.pop("tipo_valvula", None)
        cfg = est.de_dict(gen_mod.ConfigValvula, valvula)
        try:
            cfg.tipo_valvula = TipoValvula(tipo) if tipo else None
        except ValueError:
            cfg.tipo_valvula = None
        self._config_valvula = cfg

        tiempo = datos.get("tiempo_cierre_valvula")
        self._tiempo_cierre_valvula = _numero(tiempo, None) if tiempo is not None else None
        self._desperdicio_metrado = _numero(datos.get("desperdicio_metrado"), 0.0)
        turnos = datos.get("turnos")
        self._turnos_guardados = turnos if isinstance(turnos, dict) and turnos.get(
            "asignacion") else None
        ruta = datos.get("ruta_memoria")
        self._ruta_memoria = ruta if isinstance(ruta, str) and ruta else None
        grupos = datos.get("grupos_predimensionar")
        self._grupos_predimensionar = (
            [g for g in grupos if isinstance(g, str)] if isinstance(grupos, list) else None
        )


def _numero(valor, por_omision):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return por_omision
    return float(valor)
