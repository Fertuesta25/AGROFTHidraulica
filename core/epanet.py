"""Localización y ejecución del motor EPANET.

QGIS no trae EPANET. El plugin busca un motor en este orden:

1. `wntr`            - paquete de la USEPA, trae el binario compilado
2. `epyt`            - EPANET Python Toolkit (OpenWaterAnalytics)
3. `epanet` / `owa-epanet`  - wrapper directo del toolkit
4. Ejecutable de consola: `epanet2.exe`, `runepanet`, ruta configurada
5. Ninguno           - se usa el solver interno (solo redes ramificadas)

Todos los motores reciben lo mismo: un .INP escrito por core.inp. Eso mantiene
el plugin independiente de la API concreta de cada wrapper.
"""

from __future__ import annotations

from .registro import silenciado

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from typing import List, Optional

from . import hidraulica as hyd
from . import inp as inp_mod
from .red import ModoEmisor, Red
from .i18n import tr
from .i18n import tr


@dataclass
class MotorInfo:
    disponible: bool
    clase: str          # "wntr" | "epyt" | "owa" | "cli" | "interno"
    detalle: str
    ruta: str = ""
    version: str = ""   # "2.3.5", "2.2.0"...

    @property
    def version_tupla(self):
        try:
            return tuple(int(x) for x in self.version.split("."))
        except (ValueError, AttributeError):
            return ()


def _formatear_version(n: int) -> str:
    """20305 -> '2.3.5'."""
    return f"{n // 10000}.{(n // 100) % 100}.{n % 100}"


def _leer_version_de_biblioteca(rutas) -> str:
    """Primera biblioteca de la lista que se pueda cargar y responda su versión.

    Los paquetes traen los binarios de las tres plataformas, así que intentar
    cargar el .dll en Linux falla: cada intento debe fallar por separado, no
    abortar la búsqueda.
    """
    import ctypes

    for ruta in rutas:
        try:
            h = ctypes.CDLL(ruta)
            v = ctypes.c_int()
            h.ENgetversion(ctypes.byref(v))
            if v.value:
                return _formatear_version(v.value)
        except (OSError, AttributeError):
            continue
    return ""


def version_del_motor(clase: str) -> str:
    """Versión de EPANET que usa ese motor. Requiere importarlo, así que solo
    se llama cuando el usuario ya pidió calcular."""
    try:
        if clase == "owa":
            import epanet.toolkit as tk

            return _formatear_version(tk.getversion())
        if clase == "epyt":
            # epyt no da la versión sin abrir un proyecto, pero trae el binario
            # dentro del paquete: se lee directamente, sin importar epyt.
            import glob
            import os as _os

            spec = importlib.util.find_spec("epyt")
            if not (spec and spec.submodule_search_locations):
                return ""
            base = _os.path.join(list(spec.submodule_search_locations)[0], "libraries")
            rutas = []
            for patron in ("win/epanet2.dll", "glnx/libepanet2.so", "mac/libepanet2.dylib"):
                rutas.extend(glob.glob(_os.path.join(base, patron)))
            return _leer_version_de_biblioteca(rutas)
        if clase == "wntr":
            import glob
            import os as _os

            spec = importlib.util.find_spec("wntr")
            if not (spec and spec.submodule_search_locations):
                return ""
            base = _os.path.join(
                list(spec.submodule_search_locations)[0], "epanet", "libepanet"
            )
            rutas = []
            for patron in ("*/libepanet2.so", "*/epanet2.dll", "*/libepanet2.dylib"):
                rutas.extend(glob.glob(_os.path.join(base, patron)))
            return _leer_version_de_biblioteca(rutas)
    except Exception:  # noqa: BLE001
        silenciado()
        pass
    return ""


_CANDIDATOS_CLI = ["epanet2", "epanet2.exe", "runepanet", "epanet", "epanet.exe"]

_cache_motor: Optional[MotorInfo] = None


def _instalado(nombre: str) -> bool:
    """¿Existe el paquete, sin importarlo?

    Importar wntr arrastra pandas, scipy, matplotlib y networkx: entre 4 y 60
    segundos la primera vez. Hacerlo al abrir el panel congela QGIS, porque
    ocurre en el hilo de la interfaz. `find_spec` solo comprueba que el paquete
    esté en sys.path, sin ejecutar nada, y tarda milisegundos.
    """
    try:
        return importlib.util.find_spec(nombre) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def detectar_motor(ruta_cli: Optional[str] = None, refrescar: bool = False) -> MotorInfo:
    """Mejor motor disponible, sin importar nada pesado.

    La comprobación es deliberadamente barata: solo mira si el paquete existe.
    El import de verdad ocurre en `simular()`, cuando el usuario ya pidió
    calcular y se le puede avisar de la espera.
    """
    global _cache_motor
    if ruta_cli is None and _cache_motor is not None and not refrescar:
        return _cache_motor

    # Orden de preferencia: primero los que traen EPANET 2.3 y se usan en
    # milisegundos (epyt, por su biblioteca: ver `_correr_epyt_rapido`); wntr
    # queda al final porque arrastra pandas y scipy y solo
    # incluye el motor 2.2.
    info: Optional[MotorInfo] = None
    if _instalado("epanet"):
        info = MotorInfo(True, "owa", "owa-epanet instalado")
    elif _instalado("epyt"):
        info = MotorInfo(True, "epyt", "epyt instalado" + (
            tr(" (se usa su biblioteca de EPANET directamente)")
            if EPYT_DIRECTO and biblioteca_epyt() else ""))
    elif _instalado("wntr"):
        info = MotorInfo(True, "wntr", tr("wntr instalado (motor EPANET 2.2)"))
    elif ruta_cli and os.path.isfile(ruta_cli):
        info = MotorInfo(True, "cli", "ejecutable configurado", ruta_cli)
    else:
        for nombre in _CANDIDATOS_CLI:
            hallado = shutil.which(nombre)
            if hallado:
                info = MotorInfo(True, "cli", tr("ejecutable en PATH: {nombre}").format(nombre=nombre), hallado)
                break

    if info is None:
        info = MotorInfo(
            False,
            "interno",
            tr("No se encontró EPANET. Se usará el solver interno, que resuelve "
            "redes ramificadas. Para instalar el motor: abra el «OSGeo4W Shell» "
            "del menú de QGIS y ejecute  python -m pip install --user epyt  "
            "(trae EPANET 2.3.5 ya compilado). Luego reinicie QGIS."),
        )

    if ruta_cli is None:
        _cache_motor = info
    return info


def limpiar_cache_motor() -> None:
    """Olvida el motor detectado (tras instalar uno nuevo)."""
    global _cache_motor
    _cache_motor = None


def instrucciones_instalacion() -> str:
    """Cómo instalar el motor en este sistema, con la ruta real del intérprete.

    `sys.executable` en QGIS para Windows apunta a qgis-bin.exe, no a python.exe:
    el clásico `pip.main(...)` o `sys.executable -m pip` falla o instala en el
    sitio equivocado. Por eso se resuelve el intérprete a partir de sys.prefix.
    """
    import sys

    nombre = "python.exe" if os.name == "nt" else "python3"
    candidatos = [
        os.path.join(getattr(sys, "prefix", ""), nombre),
        os.path.join(getattr(sys, "base_prefix", ""), nombre),
        os.path.join(getattr(sys, "prefix", ""), "bin", nombre),
    ]
    interprete = next((c for c in candidatos if c and os.path.isfile(c)), nombre)
    if os.name == "nt":
        return (
            tr("Abra el «OSGeo4W Shell» desde el menú de inicio, dentro del grupo de QGIS, y ejecute:\n    python -m pip install --user epyt\nDespués reinicie QGIS.\n\nUse epyt, no owa-epanet: owa-epanet no publica ruedas precompiladas y pip intenta compilarlo, lo que exige Visual Studio. epyt es Python puro y trae el binario de EPANET 2.3.5 dentro del paquete.\n\nAlternativa desde esta misma consola:\n    import subprocess; subprocess.run([r\"{interprete}\", \"-m\", \"pip\", \"install\", \"--user\", \"epyt\"])").format(interprete=interprete)
        )
    return (
        tr("Ejecute en una terminal:\n    {interprete} -m pip install --user epyt\nDespués reinicie QGIS. (owa-epanet es más ligero pero se compila desde el código fuente; epyt trae el binario ya hecho.)").format(interprete=interprete)
    )


@dataclass
class ResultadoEpanet:
    ok: bool
    motor: str
    mensajes: List[str]
    ruta_inp: str = ""
    ruta_rpt: str = ""


#: Un cálculo a la vez. Los motores usan la API global del toolkit de EPANET,
#: que no admite dos proyectos abiertos en paralelo, y el cálculo puede venir
#: a la vez de la barra (en su tarea) y de la caja de Procesos (en la suya).
_CANDADO = threading.Lock()


def simular(*args, **kwargs) -> "ResultadoEpanet":
    """Escribe el INP, corre EPANET y vuelca los resultados sobre `red`."""
    with _CANDADO:
        return _simular(*args, **kwargs)


def _simular(
    red: Red,
    carpeta: Optional[str] = None,
    ruta_cli: Optional[str] = None,
    conservar_archivos: bool = True,
) -> ResultadoEpanet:
    if red.modelo_demanda_efectivo() == "PDA" and (
        presiones_minimas_distintas(red) or emisores_con_curva(red)
    ):
        return _simular_pda_por_emisor(red, carpeta, ruta_cli, conservar_archivos)
    carpeta = carpeta or tempfile.mkdtemp(prefix="agroft_hid_")
    os.makedirs(carpeta, exist_ok=True)
    ruta_inp = os.path.join(carpeta, "red.inp")
    ruta_rpt = os.path.join(carpeta, "red.rpt")

    avisos = inp_mod.escribir_inp(red, ruta_inp)
    motor = detectar_motor(ruta_cli)

    if not motor.disponible:
        return ResultadoEpanet(False, "interno", avisos + [motor.detalle], ruta_inp, "")

    try:
        if motor.clase == "wntr":
            mensajes = _correr_wntr(red, ruta_inp, ruta_rpt)
        elif motor.clase == "epyt":
            mensajes = _correr_epyt_rapido(red, ruta_inp, ruta_rpt)
        elif motor.clase == "owa":
            mensajes = _correr_owa(red, ruta_inp, ruta_rpt)
        else:
            mensajes = _correr_cli(red, motor.ruta, ruta_inp, ruta_rpt)
    except Exception as exc:  # noqa: BLE001
        fallo = [tr("Fallo del motor {motor_clase}: {exc}").format(motor_clase=motor.clase, exc=exc)]
        return ResultadoEpanet(
            False, motor.clase, avisos + fallo + _pistas(red), ruta_inp, ruta_rpt
        )

    mensajes = avisos + mensajes
    hay_error = any(m.lower().startswith("error") for m in mensajes)
    if hay_error:
        mensajes = mensajes + _pistas(red)
    return ResultadoEpanet(not hay_error, motor.clase, mensajes, ruta_inp, ruta_rpt)


# ---------------------------------------------------------------------------
# PDA con la presión de cada emisor
# ---------------------------------------------------------------------------

#: Cuándo se da por bueno el reparto: el mayor cambio de caudal de un emisor
#: entre dos pasadas, en L/h. Un 0.25 % de un gotero de 2 L/h.
TOLERANCIA_PDA_LH = 0.005
MAX_ITERACIONES_PDA = 80


def presiones_minimas_distintas(red: Red) -> List[float]:
    """Las presiones mínimas de los emisores, si hay más de una; si no, []."""
    minimos = sorted({
        round(n.emisor.p_min_mca, 3) for n in red.emisores() if n.emisor is not None
    })
    return minimos if len(minimos) > 1 else []


def emisores_con_curva(red: Red) -> List[str]:
    """Nombres de los emisores que llevan la curva del fabricante.

    EPANET solo conoce q = k·H^x; con una curva medida el reparto lo hace el
    plugin, igual que cuando los emisores tienen mínimos distintos.
    """
    nombres = []
    for n in red.emisores():
        e = n.emisor
        if e is not None and e.tiene_curva and e.nombre not in nombres:
            nombres.append(e.nombre)
    return nombres


def _caudal_segun_presion(nodo, presion: Optional[float], p_req_global: float) -> float:
    """Lo que entrega un consumo a esa presión, en m³/s, con su propia ley."""
    if presion is None or presion <= 0:
        return 0.0
    if nodo.emisor is not None:
        return nodo.emisor.caudal_lh(presion) / 3_600_000.0
    pedido = nodo.demanda_m3s
    requerida = nodo.presion_requerida or p_req_global
    if requerida <= 0 or presion >= requerida:
        return pedido
    return pedido * (presion / requerida) ** 0.5


def _simular_pda_por_emisor(red, carpeta, ruta_cli, conservar_archivos) -> "ResultadoEpanet":
    """PDA con la presión mínima de cada emisor, no una sola para toda la red.

    EPANET define la presión requerida del PDA una vez para toda la red. Con
    emisores de mínimos distintos (goteros de 7 m y microaspersores de 15 m,
    por ejemplo) hay que elegir una, y cualquiera equivoca a los demás. Aquí se
    usa EPANET como lo que hace mejor, resolver la red con demandas dadas, y el
    reparto de caudal lo hace el plugin con la ley de cada emisor:

    1. se calcula en DDA con una demanda por consumo (al principio, la nominal);
    2. con la presión que sale, cada emisor dice cuánto entregaría de verdad
       (`Emisor.caudal_lh`, la misma ley del solver interno);
    3. se corrige la demanda hacia ese caudal y se repite hasta que no cambie.

    Es un punto fijo amortiguado, como el del solver interno, y vale también
    para redes con mallas, que el solver interno no resuelve.
    """
    import copy

    p_req = red.presion_requerida_pda()
    copia = copy.deepcopy(red)
    copia.parametros.modelo_demanda = "DDA"
    copia.parametros.modo_emisor = ModoEmisor.DEMANDA_FIJA
    consumos = [nid for nid, n in red.nodos.items() if n.es_consumo]
    for nid in consumos:
        copia.nodos[nid].emisor = None           # en la copia, cada consumo es una demanda
    demanda = {nid: red.nodos[nid].caudal_nominal_m3s for nid in consumos}

    relajacion = 0.7
    error_prev = float("inf")
    resultado = None
    iteraciones = 0
    error_lh = float("inf")
    for vuelta in range(1, MAX_ITERACIONES_PDA + 1):
        iteraciones = vuelta
        for nid in consumos:
            copia.nodos[nid].demanda_m3s = demanda[nid]
        resultado = _simular(copia, carpeta, ruta_cli, conservar_archivos)
        if not resultado.ok:
            return resultado
        objetivo = {
            nid: _caudal_segun_presion(red.nodos[nid], copia.nodos[nid].presion, p_req)
            for nid in consumos
        }
        error = max((abs(objetivo[k] - demanda[k]) for k in consumos), default=0.0)
        error_lh = error * 3_600_000.0
        if error_lh < TOLERANCIA_PDA_LH:
            demanda = objetivo
            break
        if error > error_prev:
            relajacion = max(0.1, relajacion * 0.5)
        elif relajacion < 0.9:
            relajacion = min(0.9, relajacion * 1.1)
        error_prev = error
        demanda = {
            k: max(0.0, demanda[k] + relajacion * (objetivo[k] - demanda[k])) for k in consumos
        }
    convergio = error_lh < TOLERANCIA_PDA_LH

    # los resultados de la copia pasan a la red de verdad
    for nid, n in red.nodos.items():
        c = copia.nodos[nid]
        n.presion, n.carga = c.presion, c.carga
        n.caudal_emitido_m3s = demanda[nid] if nid in demanda else c.caudal_emitido_m3s
    for tid, t in red.tramos.items():
        c = copia.tramos[tid]
        t.caudal_m3s, t.velocidad, t.hf = c.caudal_m3s, c.velocidad, c.hf
        t.hf_continua, t.hf_local_m = c.hf_continua, c.hf_local_m
        t.grad_hidraulico = c.grad_hidraulico

    minimos = presiones_minimas_distintas(red)
    con_curva = emisores_con_curva(red)
    mensajes = [m for m in resultado.mensajes if "autocompensantes" not in m]
    texto_min = ", ".join(f"{m:g}" for m in minimos)
    if convergio:
        if minimos:
            mensajes.append(
                tr("PDA con la presión mínima de cada emisor ({texto_min} m): EPANET resolvió la red {iteraciones} veces hasta que el caudal de cada emisor dejó de cambiar. Con una sola presión para toda la red habría que haber usado {max_minimos:g} m para todos.").format(texto_min=texto_min, iteraciones=iteraciones, max_minimos=max(minimos))
            )
        if con_curva:
            mensajes.append(
                tr("Caudal de {join_con_curva} según la curva del fabricante: EPANET resolvió la red {iteraciones} veces y el plugin repartió el caudal con la curva, que EPANET no sabe leer.").format(join_con_curva=', '.join(con_curva), iteraciones=iteraciones)
            )
    else:
        mensajes.append(
            tr("WARNING: el reparto PDA por emisor no terminó de asentarse en {max_iteraciones_pd} pasadas (último cambio {error_lh:.3f} L/h). Los resultados son aproximados; revise los emisores sin presión suficiente.").format(max_iteraciones_pd=MAX_ITERACIONES_PDA, error_lh=error_lh)
        )
    return ResultadoEpanet(True, resultado.motor, mensajes, resultado.ruta_inp,
                           resultado.ruta_rpt)


def _pistas(red: Red) -> List[str]:
    """Qué mirar cuando EPANET se niega y no dice por qué.

    «Error 200: one or more errors in input file» es literalmente todo lo que da
    el motor: ni la sección, ni el elemento. Casi siempre es una válvula mal
    conectada, y eso sí lo sabemos comprobar nosotros, así que se añade a
    continuación del error en vez de dejar al usuario a solas con el número.
    """
    from . import revision as rev

    try:
        problemas = [p for p in rev.revisar(red) if p.bloquea]
    except Exception:  # noqa: BLE001  la pista nunca puede tumbar el cálculo
        silenciado()
        return []
    if not problemas:
        return []
    return ["Puede que sea esto: " + p.titulo + ". " + p.detalle for p in problemas[:3]]


# ---------------------------------------------------------------------------
# Implementaciones por motor
# ---------------------------------------------------------------------------


def _correr_wntr(red: Red, ruta_inp: str, ruta_rpt: str) -> List[str]:
    import wntr

    wn = wntr.network.WaterNetworkModel(ruta_inp)
    sim = wntr.sim.EpanetSimulator(wn)
    res = sim.run_sim(file_prefix=os.path.splitext(ruta_inp)[0])

    presion = res.node["pressure"].iloc[0]
    carga = res.node["head"].iloc[0]
    demanda = res.node["demand"].iloc[0]
    caudal = res.link["flowrate"].iloc[0]
    velocidad = res.link["velocity"].iloc[0]

    for nid, n in red.nodos.items():
        if nid in presion.index:
            n.presion = float(presion[nid])
            n.carga = float(carga[nid])
            n.caudal_emitido_m3s = float(demanda[nid])
    for tid, t in red.tramos.items():
        if tid in caudal.index:
            t.caudal_m3s = float(caudal[tid])
            t.velocidad = float(velocidad[tid])
            if t.nodo_ini in carga.index and t.nodo_fin in carga.index:
                _asignar_hf(
                    t,
                    float(carga[t.nodo_ini]),
                    float(carga[t.nodo_fin]),
                    red.parametros,
                )

    return inp_mod.errores_rpt(ruta_rpt)


class _SalidaPorHilo:
    """`sys.stdout` que solo se queda con lo que escribe un hilo.

    `contextlib.redirect_stdout` cambia la salida de todo el proceso: con el
    cálculo en segundo plano se habría tragado lo que la consola de Python de
    QGIS, u otro complemento, escribiera mientras tanto en el hilo principal.
    """

    def __init__(self, original, hilo: int):
        self.original = original
        self.hilo = hilo
        self.texto: List[str] = []

    def write(self, s):
        if threading.get_ident() == self.hilo:
            self.texto.append(s)
            return len(s)
        return self.original.write(s) if self.original is not None else len(s)

    def flush(self):
        if self.original is not None and threading.get_ident() != self.hilo:
            self.original.flush()

    def __getattr__(self, nombre):
        return getattr(self.original, nombre)


@contextmanager
def _consola_de_este_hilo():
    salida = _SalidaPorHilo(sys.stdout, threading.get_ident())
    sys.stdout = salida
    try:
        yield salida
    finally:
        if sys.stdout is salida:
            sys.stdout = salida.original


@contextmanager
def _warnings_de_epyt():
    """Los warnings de epyt, sin tragarse los de nadie más.

    `warnings.catch_warnings` también es de todo el proceso: lo que no venga
    de epyt se vuelve a mostrar tal cual.
    """
    propios: List = []
    with warnings.catch_warnings(record=True) as capturados:
        warnings.simplefilter("always")
        yield propios
    for w in capturados:
        # la carpeta del paquete, no cualquier archivo que se llame parecido
        if "/epyt/" in (w.filename or "").replace("\\", "/").lower():
            propios.append(w)
        else:
            warnings.showwarning(w.message, w.category, w.filename, w.lineno)


def _correr_epyt(red: Red, ruta_inp: str, ruta_rpt: str) -> List[str]:
    from epyt import epanet as _epanet

    # epyt no lanza excepciones con los errores del toolkit: los emite como
    # warnings. Si se silencian (display_warnings=False), un INP que EPANET
    # rechaza con «Error 200» pasa como cálculo correcto y sin mensajes.
    # Se capturan todos y se devuelven con la misma forma que las líneas del
    # RPT de los otros motores («Error 200: ...», «WARNING: ...»), que es lo
    # que `simular()` mira para decidir si el cálculo vale.
    mensajes: List[str] = []

    def _recoger(capturados) -> None:
        for w in capturados:
            texto = str(w.message).strip()
            if not texto:
                continue
            if not texto.lower().startswith(("error", "warning")):
                texto = f"WARNING: epyt: {texto}"
            if texto not in mensajes:
                mensajes.append(texto)

    def _hay_error() -> bool:
        return any(m.lower().startswith("error") for m in mensajes)

    def _recoger_informe(texto: str) -> None:
        """Errores del RPT que epyt imprime al abrir un archivo defectuoso.

        Son los que nombran al culpable («Error 219: illegal valve connection
        to tank node R2...») y el warning solo trae el genérico «Error 200».
        Se añade también la línea del INP que EPANET cita debajo.
        """
        lineas = [ln.strip() for ln in texto.splitlines()]
        for i, ln in enumerate(lineas):
            if not ln.lower().startswith(("error", "warning")):
                continue
            if ln.endswith(":") and i + 1 < len(lineas) and lineas[i + 1]:
                ln = f"{ln} {' '.join(lineas[i + 1].split())}"
            if ln not in mensajes:
                mensajes.append(ln)

    d = None
    try:
        with _warnings_de_epyt() as capturados, _consola_de_este_hilo() as consola:
            # loadfile=True: epyt abre el archivo sin leer de antemano todas
            # las propiedades de la red. Esa lectura previa no hace falta aquí
            # y revienta con una red sin ningún nudo de consumo (dos depósitos
            # unidos por una conducción). Sin display_msg=False, epyt escribe
            # su cabecera y su DOI en la consola de QGIS en cada cálculo.
            try:
                d = _epanet(
                    ruta_inp, display_msg=False, display_warnings=True, loadfile=True
                )
            except TypeError:  # versiones antiguas de epyt sin esos argumentos
                d = _epanet(ruta_inp)
            except SystemExit as exc:
                # epyt llama a sys.exit() si no encuentra el archivo; eso no es
                # una Exception y, sin atraparlo aquí, cerraría QGIS entero
                raise RuntimeError(
                    f"epyt no pudo abrir el archivo de la red (código {exc.code})"
                ) from None
        _recoger_informe("".join(consola.texto))
        _recoger(capturados)
        if _hay_error():
            return mensajes

        # solo lo que se usa: pedirlo todo obliga a epyt a armar StateStr, que
        # revienta con estados que no conoce (una FCV que no da el caudal)
        with _warnings_de_epyt() as capturados:
            res = d.getComputedHydraulicTimeSeries(
                "Pressure", "Head", "Demand", "Flow", "Velocity"
            )
        _recoger(capturados)
        if _hay_error():
            return mensajes

        ids_nodos = list(d.getNodeNameID())
        ids_tramos = list(d.getLinkNameID())
        presion = res.Pressure[0]
        carga = res.Head[0]
        demanda = res.Demand[0]
        caudal = res.Flow[0]
        velocidad = res.Velocity[0]

        for i, nid in enumerate(ids_nodos):
            n = red.nodos.get(nid)
            if n is None:
                continue
            n.presion = float(presion[i])
            n.carga = float(carga[i])
            n.caudal_emitido_m3s = float(demanda[i]) / 1000.0
        for i, tid in enumerate(ids_tramos):
            t = red.tramos.get(tid)
            if t is None:
                continue
            t.caudal_m3s = float(caudal[i]) / 1000.0
            t.velocidad = float(velocidad[i])
    finally:
        if d is not None:
            try:
                d.unload()
            except Exception:  # noqa: BLE001
                silenciado()
                pass

    _recalcular_hf(red)
    return mensajes


# ---------------------------------------------------------------------------
# epyt sin importar epyt: su biblioteca de EPANET, directamente
# ---------------------------------------------------------------------------

#: Usar la biblioteca que trae epyt con ctypes, sin importar epyt. Importar
#: epyt arrastra numpy, matplotlib y pandas: medido en Windows con QGIS 4.2,
#: 11 s la primera vez de cada sesión, que parecían un cuelgue del cálculo. La
#: biblioteca es la misma, así que los resultados también.
EPYT_DIRECTO = True

# constantes de la API de EPANET 2.2 / 2.3 (epanet2_enums.h)
_EN_NODECOUNT, _EN_LINKCOUNT = 0, 2
_EN_DEMAND, _EN_HEAD, _EN_PRESSURE = 9, 10, 11
_EN_FLOW, _EN_VELOCITY = 8, 9
_EN_MAXID = 31

_biblioteca_cargada = None


def biblioteca_epyt() -> str:
    """La ruta de la biblioteca de EPANET que trae epyt, sin importarlo; o ""."""
    import glob
    import sys

    try:
        spec = importlib.util.find_spec("epyt")
    except (ImportError, ValueError, AttributeError):
        return ""
    if not (spec and spec.submodule_search_locations):
        return ""
    base = os.path.join(list(spec.submodule_search_locations)[0], "libraries")
    if sys.platform.startswith("win"):
        patron = "win/epanet2.dll"
    elif sys.platform == "darwin":
        patron = "mac/libepanet2.dylib"
    else:
        patron = "glnx/libepanet2.so"
    rutas = glob.glob(os.path.join(base, patron))
    return rutas[0] if rutas else ""


def _cargar_biblioteca(ruta: str):
    global _biblioteca_cargada
    if _biblioteca_cargada is not None and _biblioteca_cargada[0] == ruta:
        return _biblioteca_cargada[1]
    import ctypes

    lib = ctypes.CDLL(ruta)
    # la API por proyecto de EPANET 2.2: el valor sale en un double
    for nombre in ("EN_createproject", "EN_deleteproject", "EN_open", "EN_solveH",
                   "EN_close", "EN_getcount", "EN_getnodeid", "EN_getlinkid",
                   "EN_getnodevalue", "EN_getlinkvalue"):
        getattr(lib, nombre).restype = ctypes.c_int
    _biblioteca_cargada = (ruta, lib)
    return lib


def _correr_epyt_rapido(red: Red, ruta_inp: str, ruta_rpt: str) -> List[str]:
    """Con la biblioteca de epyt por ctypes; si algo falla, con epyt de siempre."""
    ruta = biblioteca_epyt() if EPYT_DIRECTO else ""
    if ruta:
        try:
            return _correr_dll(red, ruta, ruta_inp, ruta_rpt)
        except (OSError, AttributeError) as exc:
            mensajes = _correr_epyt(red, ruta_inp, ruta_rpt)
            return mensajes + [tr("WARNING: la biblioteca de EPANET no se pudo usar directamente ({exc}); se usó epyt.").format(exc=exc)]
    return _correr_epyt(red, ruta_inp, ruta_rpt)


def _correr_dll(red: Red, ruta_dll: str, ruta_inp: str, ruta_rpt: str) -> List[str]:
    """Corre el INP con la biblioteca de EPANET y vuelca los resultados."""
    import ctypes

    lib = _cargar_biblioteca(ruta_dll)
    ph = ctypes.c_void_p()
    codigo = lib.EN_createproject(ctypes.byref(ph))
    if codigo:
        raise OSError(f"EN_createproject devolvió {codigo}")
    mensajes: List[str] = []
    abierto = False
    try:
        codigo = lib.EN_open(ph, ruta_inp.encode("mbcs" if os.name == "nt" else "utf-8"),
                             ruta_rpt.encode("mbcs" if os.name == "nt" else "utf-8"), b"")
        if codigo > 100:
            lib.EN_close(ph)
            return _mensajes_rpt(ruta_rpt) or [tr("Error {codigo}: EPANET no pudo abrir la red.").format(codigo=codigo)]
        abierto = True
        codigo = lib.EN_solveH(ph)
        if codigo > 100:
            mensajes.append(tr("Error {codigo}: EPANET no pudo resolver la red (revise que esté conectada y que haya una fuente).").format(codigo=codigo))
            return mensajes
        cuenta = ctypes.c_int()
        valor = ctypes.c_double()
        texto = ctypes.create_string_buffer(_EN_MAXID + 2)

        lib.EN_getcount(ph, _EN_NODECOUNT, ctypes.byref(cuenta))
        for i in range(1, cuenta.value + 1):
            lib.EN_getnodeid(ph, i, texto)
            n = red.nodos.get(texto.value.decode("utf-8", "replace"))
            if n is None:
                continue
            lib.EN_getnodevalue(ph, i, _EN_PRESSURE, ctypes.byref(valor))
            n.presion = valor.value
            lib.EN_getnodevalue(ph, i, _EN_HEAD, ctypes.byref(valor))
            n.carga = valor.value
            lib.EN_getnodevalue(ph, i, _EN_DEMAND, ctypes.byref(valor))
            n.caudal_emitido_m3s = valor.value / 1000.0

        lib.EN_getcount(ph, _EN_LINKCOUNT, ctypes.byref(cuenta))
        for i in range(1, cuenta.value + 1):
            lib.EN_getlinkid(ph, i, texto)
            t = red.tramos.get(texto.value.decode("utf-8", "replace"))
            if t is None:
                continue
            lib.EN_getlinkvalue(ph, i, _EN_FLOW, ctypes.byref(valor))
            t.caudal_m3s = valor.value / 1000.0
            lib.EN_getlinkvalue(ph, i, _EN_VELOCITY, ctypes.byref(valor))
            t.velocidad = valor.value
    finally:
        if abierto:
            lib.EN_close(ph)
        lib.EN_deleteproject(ph)

    _recalcular_hf(red)
    return mensajes + [m for m in _mensajes_rpt(ruta_rpt) if m not in mensajes]


def _mensajes_rpt(ruta_rpt: str) -> List[str]:
    """Errores y avisos del RPT, con la línea del INP que EPANET cita debajo.

    «Error 219: illegal valve connection to tank node R2 in [VALVES] section:»
    solo dice dónde; la línea siguiente dice quién («V1  N1  R2 ...»).
    """
    try:
        with open(ruta_rpt, "r", encoding="utf-8", errors="replace") as fh:
            lineas = [ln.strip() for ln in fh]
    except OSError:
        return []
    salida: List[str] = []
    for i, ln in enumerate(lineas):
        if not ln.lower().startswith(("error", "warning")):
            continue
        if ln.endswith(":") and i + 1 < len(lineas) and lineas[i + 1]:
            ln = f"{ln} {' '.join(lineas[i + 1].split())}"
        if ln not in salida:
            salida.append(ln)
    return salida


def _correr_owa(red: Red, ruta_inp: str, ruta_rpt: str) -> List[str]:
    import epanet.toolkit as tk

    ph = tk.createproject()
    try:
        tk.open(ph, ruta_inp, ruta_rpt, "")
        tk.solveH(ph)

        for i in range(1, tk.getcount(ph, tk.NODECOUNT) + 1):
            n = red.nodos.get(tk.getnodeid(ph, i))
            if n is None:
                continue
            n.presion = tk.getnodevalue(ph, i, tk.PRESSURE)
            n.carga = tk.getnodevalue(ph, i, tk.HEAD)
            n.caudal_emitido_m3s = tk.getnodevalue(ph, i, tk.DEMAND) / 1000.0

        for i in range(1, tk.getcount(ph, tk.LINKCOUNT) + 1):
            t = red.tramos.get(tk.getlinkid(ph, i))
            if t is None:
                continue
            t.caudal_m3s = tk.getlinkvalue(ph, i, tk.FLOW) / 1000.0
            t.velocidad = tk.getlinkvalue(ph, i, tk.VELOCITY)
    finally:
        try:
            tk.close(ph)
            tk.deleteproject(ph)
        except Exception:  # noqa: BLE001
            silenciado()
            pass

    _recalcular_hf(red)
    return inp_mod.errores_rpt(ruta_rpt)


def _correr_cli(red: Red, exe: str, ruta_inp: str, ruta_rpt: str) -> List[str]:
    proc = subprocess.run(
        [exe, ruta_inp, ruta_rpt],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    mensajes = inp_mod.errores_rpt(ruta_rpt)
    if proc.returncode != 0 and not mensajes:
        mensajes.append(tr("ERROR: EPANET devolvió código {proc_returncode}. {proc_stderr_400}").format(proc_returncode=proc.returncode, proc_stderr_400=proc.stderr[:400]))
    datos = inp_mod.leer_rpt(ruta_rpt)
    inp_mod.aplicar_resultados(red, datos)
    return mensajes


def _asignar_hf(t, carga_ini: float, carga_fin: float, p=None) -> None:
    """Pérdida del tramo a partir de las cargas de sus extremos.

    En una bomba la carga sube en vez de bajar, así que se guarda en negativo
    —la ganancia— y sin gradiente hidráulico, que ahí no significa nada. Con
    `abs()` una bomba de 50 m aparecía como 50 m de pérdida.

    EPANET devuelve la pérdida **total** del tramo, así que la parte local se
    reconstruye aquí para poder separarla: por su K si el tramo la tiene, y si
    no, deshaciendo el porcentaje a tanto alzado que se escribió como longitud
    equivalente (ver `inp.longitud_equivalente`). Así el gradiente que se
    publica es el de fricción con los dos motores, y `hf` sigue siendo el total.
    """
    if t.es_bomba:
        t.hf = -abs(carga_fin - carga_ini)
        t.grad_hidraulico = None
        t.velocidad = None
        t.hf_continua = t.hf_local_m = None
        return
    total = abs(carga_ini - carga_fin)
    t.hf = total
    t.hf_continua, t.hf_local_m = _partir_hf(t, total, p)
    t.grad_hidraulico = (
        1000.0 * t.hf_continua / t.longitud_hidraulica if t.longitud_hidraulica else 0.0
    )


def _partir_hf(t, total: float, p) -> tuple:
    """(continua, local) a partir de la pérdida total que devolvió EPANET."""
    if p is None or not getattr(p, "incluir_perdidas_locales", False):
        return total, 0.0
    if t.k_local > 0:
        d = t.tuberia.di_m if t.tuberia is not None else 0.0
        local = hyd.hf_local(t.caudal_m3s or 0.0, d, t.k_local) if d > 0 else 0.0
        local = min(local, total)          # no puede pasarse del total
        return total - local, local
    from .red import factor_locales

    factor = factor_locales(p, t)
    continua = total / (1.0 + factor) if factor > -1.0 else total
    return continua, total - continua


def _recalcular_hf(red: Red) -> None:
    """Completa hf y gradiente a partir de las cargas de los nodos."""
    for t in red.tramos.values():
        ni = red.nodos.get(t.nodo_ini)
        nf = red.nodos.get(t.nodo_fin)
        if ni and nf and ni.carga is not None and nf.carga is not None:
            _asignar_hf(t, ni.carga, nf.carga, red.parametros)
