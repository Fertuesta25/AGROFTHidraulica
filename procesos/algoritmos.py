"""Algoritmos de la caja de Procesos.

Lo mismo que la barra, pero como algoritmos: se pueden correr por lotes sobre
varias redes, meter en el modelador gráfico o llamar desde la consola de Python
con `processing.run("agroft_hidraulica:calcular_red", {...})`.

A diferencia de la barra, no tocan las capas de entrada: cada algoritmo deja
sus resultados en capas o archivos nuevos, que es lo que se espera de un
algoritmo de Procesos.
"""

from __future__ import annotations

import contextlib

import os

from qgis.core import (
    QgsFeature,
    QgsFields,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterNumber,
    QgsProcessingParameterVectorLayer,
)

from ..compat import crear_campo
from ..core import ariete as ariete_mod
from ..core import memoria as memoria_mod
from ..core import metrado as metrado_mod
from ..core import presiones as pres_mod
from . import nucleo

DIR_ICONOS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources", "iconos")


def _constante(*caminos):
    """La primera constante que exista: los nombres cambiaron de QGIS 3 a 4."""
    import qgis.core as qc

    for camino in caminos:
        obj = qc
        for parte in camino.split("."):
            obj = getattr(obj, parte, None)
            if obj is None:
                break
        if obj is not None:
            return obj
    raise AttributeError(f"ninguna de {caminos}")


def _tipo_puntos():
    return _constante("QgsProcessing.TypeVectorPoint", "Qgis.ProcessingSourceType.VectorPoint")


def _tipo_lineas():
    return _constante("QgsProcessing.TypeVectorLine", "Qgis.ProcessingSourceType.VectorLine")


def _numero_decimal():
    return _constante("QgsProcessingParameterNumber.Double",
                      "Qgis.ProcessingNumberParameterType.Double")


def _insercion_rapida():
    try:
        return _constante("QgsFeatureSink.FastInsert", "QgsFeatureSink.Flag.FastInsert")
    except AttributeError:
        return 0


def _sin_hilos():
    try:
        return _constante("QgsProcessingAlgorithm.FlagNoThreading",
                          "Qgis.ProcessingAlgorithmFlag.NoThreading")
    except AttributeError:
        return 0


class _Instantanea:
    """Lo que un algoritmo necesita de una capa, leído en el hilo principal.

    Procesos corre `processAlgorithm` en otro hilo, y las capas de la red
    pueden estar en edición (el plugin las deja así para Ctrl+Z): recorrer su
    búfer mientras el usuario edita en el hilo principal puede tumbar QGIS.
    Por eso se leen enteras en `prepareAlgorithm`, que QGIS llama en el hilo
    principal, y después solo se usa esta copia.
    """

    def __init__(self, capa):
        self.campos = capa.fields()
        self.wkb = capa.wkbType()
        self.crs = capa.sourceCrs()
        self.features = list(capa.getFeatures())
        self.nombre = capa.name() if hasattr(capa, "name") else ""


def _avisar(feedback, texto: str) -> None:
    aviso = getattr(feedback, "pushWarning", None) or feedback.pushInfo
    aviso(texto)


class _Base(QgsProcessingAlgorithm):
    """Entradas comunes (las dos capas de la red) y la lectura de la red."""

    NODOS = "NODOS"
    TRAMOS = "TRAMOS"
    MOTOR = "MOTOR"
    MODELO = "MODELO"
    EMISOR = "EMISOR"
    METODO = "METODO"

    #: identificador, título y ayuda de cada algoritmo
    ID = ""
    #: True si el algoritmo acepta una red sin diámetros (predimensionar, metrado)
    LAXA = False
    TITULO = ""
    AYUDA = ""
    ICONO = "calcular"

    def name(self):
        return self.ID

    def displayName(self):
        return self.TITULO

    def group(self):
        return "Análisis de la red"

    def groupId(self):
        return "analisis"

    def shortHelpString(self):
        return self.AYUDA

    def createInstance(self):
        return type(self)()

    def icon(self):
        try:
            from qgis.PyQt.QtGui import QIcon

            return QIcon(os.path.join(DIR_ICONOS, f"{self.ICONO}.svg"))
        except Exception:  # noqa: BLE001
            return super().icon()

    # --- entradas -------------------------------------------------------

    def _entradas_red(self):
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.NODOS, "Nodos de la red (red_nodos)", [_tipo_puntos()]))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.TRAMOS, "Tramos de la red (red_tramos)", [_tipo_lineas()]))

    def _entradas_calculo(self):
        self.addParameter(QgsProcessingParameterEnum(
            self.MOTOR, "Motor de cálculo", options=nucleo.MOTORES, defaultValue=0))
        self.addParameter(QgsProcessingParameterEnum(
            self.MODELO, "Modelo de demanda", options=nucleo.MODELOS, defaultValue=0))
        self.addParameter(QgsProcessingParameterEnum(
            self.EMISOR, "Modelo de los emisores", options=nucleo.EMISORES, defaultValue=1))
        self.addParameter(QgsProcessingParameterEnum(
            self.METODO, "Pérdida de carga", options=nucleo.METODOS, defaultValue=1))

    def _capas(self, parameters, context):
        nodos = self.parameterAsVectorLayer(parameters, self.NODOS, context)
        tramos = self.parameterAsVectorLayer(parameters, self.TRAMOS, context)
        if nodos is None or tramos is None:
            raise QgsProcessingException("Faltan las capas de nodos y tramos de la red.")
        return nodos, tramos

    def _parametros(self, parameters, context, v_max: float = 1.8):
        def entero(nombre):
            if nombre not in parameters:
                return 0 if nombre != self.EMISOR else 1
            return self.parameterAsEnum(parameters, nombre, context)

        return nucleo.parametros(
            metodo=entero(self.METODO), modelo=entero(self.MODELO),
            emisor=entero(self.EMISOR), v_max=v_max,
        )

    def _vmax(self, parameters, context) -> float:
        return 1.8

    def prepareAlgorithm(self, parameters, context, feedback):
        """En el hilo principal: copia las capas y arma la red."""
        nodos, tramos = self._capas(parameters, context)
        self._nodos = _Instantanea(nodos)
        self._tramos = _Instantanea(tramos)
        prm = self._parametros(parameters, context, self._vmax(parameters, context))
        self._red_lista = self._red(nodos, tramos, prm, feedback, laxa=self.LAXA)
        return True

    def _preparado(self):
        return self._red_lista, self._nodos, self._tramos

    def _red(self, nodos, tramos, prm, feedback, laxa=False):
        red, avisos, errores = nucleo.red_de_capas(nodos, tramos, prm, laxa=laxa)
        for a in avisos:
            _avisar(feedback, a)
        if errores:
            raise QgsProcessingException("La red no se puede calcular:\n" + "\n".join(errores))
        return red

    def _calcular(self, red, parameters, context, feedback):
        motor = self.parameterAsEnum(parameters, self.MOTOR, context) \
            if self.MOTOR in parameters else 0
        feedback.pushInfo(f"Calculando {len(red.nodos)} nodos con {nucleo.MOTORES[motor]}…")
        ok, mensajes, etiqueta = nucleo.calcular(red, motor)
        for m in mensajes:
            feedback.pushInfo(m)
        if not ok:
            raise QgsProcessingException("El cálculo no terminó:\n" + "\n".join(mensajes))
        return etiqueta

    # --- salidas --------------------------------------------------------

    def _copiar(self, capa, valores, campos_extra, clave, parameters, context, feedback):
        """Copia la capa (su instantánea) a la salida `clave`, con lo calculado encima."""
        campos = QgsFields()
        for c in capa.campos:
            campos.append(c)
        existentes = capa.campos.names()
        for nombre, tipo in nucleo.campos_que_faltan(existentes, campos_extra):
            campos.append(crear_campo(nombre, tipo, 0, 3 if tipo == "double" else 0))
        sink, dest = self.parameterAsSink(parameters, clave, context, campos, capa.wkb, capa.crs)
        if sink is None:
            raise QgsProcessingException(f"No se pudo crear la salida {clave}.")
        nombres = campos.names()
        total = max(1, len(capa.features))
        for i, f in enumerate(capa.features):
            if feedback.isCanceled():
                break
            nueva = QgsFeature(campos)
            nueva.setGeometry(f.geometry())
            nueva.setAttributes(nucleo.atributos_de_salida(f, nombres, valores))
            if not sink.addFeature(nueva, _insercion_rapida()):
                error = getattr(self, "writeFeatureError", None)
                raise QgsProcessingException(
                    error(sink, parameters, clave) if error
                    else f"No se pudo escribir en la salida {clave}."
                )
            feedback.setProgress(100.0 * (i + 1) / total)
        return dest


# ---------------------------------------------------------------------------


class CalcularRed(_Base):
    ID = "calcular_red"
    TITULO = "Calcular la red"
    ICONO = "epanet"
    AYUDA = (
        "Resuelve la red con EPANET o con el solver interno y devuelve dos capas "
        "nuevas con los resultados: presión, carga y caudal emitido en los nodos, "
        "el porcentaje del caudal nominal y el estado de cada emisor frente a su "
        "banda de presión (y la presión con la red parada y la bomba en cierre), y caudal, "
        "velocidad, pérdida y gradiente en los tramos. Las capas de entrada no "
        "se modifican."
    )
    SALIDA_NODOS = "SALIDA_NODOS"
    SALIDA_TRAMOS = "SALIDA_TRAMOS"

    def initAlgorithm(self, config=None):
        self._entradas_red()
        self._entradas_calculo()
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SALIDA_NODOS, "Nodos con resultados"))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SALIDA_TRAMOS, "Tramos con resultados"))

    def processAlgorithm(self, parameters, context, feedback):
        red, nodos, tramos = self._preparado()
        self._calcular(red, parameters, context, feedback)
        return {
            self.SALIDA_NODOS: self._copiar(
                nodos, nucleo.valores_nodos(red), nucleo.CAMPOS_NODOS,
                self.SALIDA_NODOS, parameters, context, feedback),
            self.SALIDA_TRAMOS: self._copiar(
                tramos, nucleo.valores_tramos(red), nucleo.CAMPOS_TRAMOS,
                self.SALIDA_TRAMOS, parameters, context, feedback),
        }


class Predimensionar(_Base):
    ID = "predimensionar"
    TITULO = "Predimensionar diámetros por velocidad"
    ICONO = "dimensionar"
    AYUDA = (
        "Asigna a cada tramo el menor diámetro del catálogo que no pasa de la "
        "velocidad máxima con su caudal de diseño. Devuelve una capa de tramos "
        "nueva con material, clase, diámetro y costo. Elija qué tuberías se "
        "dimensionan: en goteo los laterales suelen ser manguera de 16 o 17 mm "
        "elegida de antemano y se dejan como están; en aspersión conviene "
        "dimensionarlos."
    )
    VMAX = "VMAX"
    TUBERIAS = "TUBERIAS"
    SALIDA_TRAMOS = "SALIDA_TRAMOS"
    LAXA = True

    def _vmax(self, parameters, context) -> float:
        return self.parameterAsDouble(parameters, self.VMAX, context)

    def _enteros(self, parameters, nombre, context, omision):
        try:
            valores = self.parameterAsEnums(parameters, nombre, context)
        except AttributeError:
            valores = parameters.get(nombre, omision)
        if valores is None or valores == []:
            return list(omision) if nombre not in parameters else []
        return [int(v) for v in valores]

    def initAlgorithm(self, config=None):
        self._entradas_red()
        self.addParameter(QgsProcessingParameterNumber(
            self.VMAX, "Velocidad máxima (m/s)", _numero_decimal(), 1.8, False, 0.1, 5.0))
        self.addParameter(QgsProcessingParameterEnum(
            self.TUBERIAS, "Tuberías que se dimensionan",
            options=[t for _c, t in nucleo.GRUPOS_PREDIMENSIONAR],
            allowMultiple=True, defaultValue=[0, 1]))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SALIDA_TRAMOS, "Tramos predimensionados"))

    def processAlgorithm(self, parameters, context, feedback):
        red, _nodos, tramos = self._preparado()
        elegidos = self._enteros(parameters, self.TUBERIAS, context, [0, 1])
        grupos = [nucleo.GRUPOS_PREDIMENSIONAR[i][0] for i in elegidos
                  if 0 <= i < len(nucleo.GRUPOS_PREDIMENSIONAR)]
        for aviso in nucleo.dimensionar(red, grupos):
            feedback.pushInfo(aviso)
        return {
            self.SALIDA_TRAMOS: self._copiar(
                tramos, nucleo.valores_diametros(red), nucleo.CAMPOS_DIAMETROS,
                self.SALIDA_TRAMOS, parameters, context, feedback),
        }


class PresionYAriete(_Base):
    ID = "presion_ariete"
    TITULO = "Presión nominal y golpe de ariete"
    ICONO = "ariete"
    AYUDA = (
        "Calcula la red y compara cada tubería con la presión de su clase, en "
        "marcha y con la red parada y la bomba en cierre. Estima además el golpe "
        "de ariete (Joukowsky o Michaud, con la parada de bomba por Mendiluce) en "
        "la conducción principal. Devuelve los tramos con la verificación y, si "
        "se pide, un informe HTML."
    )
    TIEMPO = "TIEMPO_CIERRE"
    SALIDA_TRAMOS = "SALIDA_TRAMOS"
    INFORME = "INFORME"

    def initAlgorithm(self, config=None):
        self._entradas_red()
        self._entradas_calculo()
        self.addParameter(QgsProcessingParameterNumber(
            self.TIEMPO, "Tiempo de cierre de las válvulas (s)", _numero_decimal(),
            10.0, False, 0.1, 3600.0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SALIDA_TRAMOS, "Tramos con la verificación de PN"))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.INFORME, "Informe", "HTML (*.html)", optional=True))

    def processAlgorithm(self, parameters, context, feedback):
        red, _nodos, tramos = self._preparado()
        self._calcular(red, parameters, context, feedback)
        tiempo = self.parameterAsDouble(parameters, self.TIEMPO, context)
        escenarios = nucleo.escenarios_ariete(red, tiempo)
        for m in ariete_mod.mensajes(escenarios):
            _avisar(feedback, m)
        valores = nucleo.valores_tramos(red)
        for tid, extra in nucleo.valores_pn(red).items():
            valores.setdefault(tid, {}).update(extra)
        salida = {
            self.SALIDA_TRAMOS: self._copiar(
                tramos, valores, nucleo.CAMPOS_TRAMOS + nucleo.CAMPOS_PN,
                self.SALIDA_TRAMOS, parameters, context, feedback),
        }
        ruta = self.parameterAsFileOutput(parameters, self.INFORME, context)
        if ruta:
            html = (
                "<html><head><meta charset='utf-8'></head><body>"
                "<h2>Presión nominal</h2>"
                + pres_mod.tabla_html(pres_mod.verificar_pn(red))
                + "<h2>Golpe de ariete</h2>" + ariete_mod.tabla_html(escenarios)
                + "</body></html>"
            )
            with open(ruta, "w", encoding="utf-8") as fh:
                fh.write(html)
            salida[self.INFORME] = ruta
        return salida


class Metrado(_Base):
    ID = "metrado"
    TITULO = "Metrado de materiales"
    ICONO = "metrado"
    AYUDA = (
        "Tuberías por material, clase y diámetro, emisores, válvulas, bombas y "
        "accesorios estimados por topología, por subunidad (campo «subunidad») y "
        "con costo. Se guarda en .xlsx o .csv. No necesita calcular la red."
    )
    DESPERDICIO = "DESPERDICIO"
    SALIDA = "SALIDA"
    LAXA = True

    def initAlgorithm(self, config=None):
        self._entradas_red()
        self.addParameter(QgsProcessingParameterNumber(
            self.DESPERDICIO, "Desperdicio de tubería (%)", _numero_decimal(),
            0.0, False, 0.0, 50.0))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.SALIDA, "Metrado", "Libro de Excel (*.xlsx);;CSV (*.csv)"))

    def processAlgorithm(self, parameters, context, feedback):
        red, nodos, tramos = self._preparado()
        desperdicio = self.parameterAsDouble(parameters, self.DESPERDICIO, context)

        def sectores(capa):
            try:
                return metrado_mod.sectores_desde_atributos(
                    (f["id"], f["subunidad"]) for f in capa.features
                )
            except Exception:  # noqa: BLE001  capa sin «subunidad»
                return {}

        m = metrado_mod.calcular(red, sectores(tramos), sectores(nodos), desperdicio)
        ruta = self.parameterAsFileOutput(parameters, self.SALIDA, context)
        if ruta.lower().endswith(".csv"):
            metrado_mod.escribir_csv(m, ruta)
        else:
            if not ruta.lower().endswith(".xlsx"):
                ruta += ".xlsx"
            metrado_mod.escribir_xlsx(m, ruta)
        feedback.pushInfo(f"{len(m.totales())} partidas escritas en {ruta}")
        return {self.SALIDA: ruta}


class Memoria(_Base):
    ID = "memoria"
    TITULO = "Memoria de cálculo"
    ICONO = "memoria"
    AYUDA = (
        "Calcula la red y escribe la memoria de cálculo: criterios, descripción, "
        "resultados, presión nominal, golpe de ariete y metrado. PDF, ODT (se "
        "abre en Word) o HTML según la extensión. El diseño agronómico, los "
        "turnos y la ADT se añaden cuando se genera desde la barra del plugin, "
        "que es donde están."
    )
    TIEMPO = "TIEMPO_CIERRE"
    SALIDA = "SALIDA"

    def flags(self):
        # QTextDocument y QPdfWriter: mejor en el hilo principal
        return super().flags() | _sin_hilos()

    def initAlgorithm(self, config=None):
        self._entradas_red()
        self._entradas_calculo()
        self.addParameter(QgsProcessingParameterNumber(
            self.TIEMPO, "Tiempo de cierre de las válvulas (s)", _numero_decimal(),
            10.0, False, 0.1, 3600.0))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.SALIDA, "Memoria de cálculo",
            "PDF (*.pdf);;Documento ODT (*.odt);;HTML (*.html)"))

    def processAlgorithm(self, parameters, context, feedback):
        from ..gui import exportar as exportar_mod

        red, _nodos, _tramos = self._preparado()
        etiqueta = self._calcular(red, parameters, context, feedback)
        tiempo = self.parameterAsDouble(parameters, self.TIEMPO, context)
        titulo = autor = ""
        with contextlib.suppress(Exception):          # sin proyecto
            proyecto = context.project()
            titulo = proyecto.title() or proyecto.baseName() or ""
            autor = proyecto.metadata().author() or ""
        html = memoria_mod.componer(memoria_mod.DatosMemoria(
            red=red, motor=etiqueta, tiempo_cierre=tiempo, proyecto=titulo, autor=autor,
        ))
        ruta = exportar_mod.exportar(html, self.parameterAsFileOutput(
            parameters, self.SALIDA, context))
        feedback.pushInfo(f"Memoria escrita en {ruta}")
        return {self.SALIDA: ruta}


ALGORITMOS = (CalcularRed, Predimensionar, PresionYAriete, Metrado, Memoria)
