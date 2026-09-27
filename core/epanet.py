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
from .red import Red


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

    # Orden de preferencia: primero los que traen EPANET 2.3 y se importan en
    # milisegundos; wntr queda al final porque arrastra pandas y scipy y solo
    # incluye el motor 2.2.
    info: Optional[MotorInfo] = None
    if _instalado("epanet"):
        info = MotorInfo(True, "owa", "owa-epanet instalado")
    elif _instalado("epyt"):
        info = MotorInfo(True, "epyt", "epyt instalado")
    elif _instalado("wntr"):
        info = MotorInfo(True, "wntr", "wntr instalado (motor EPANET 2.2)")
    elif ruta_cli and os.path.isfile(ruta_cli):
        info = MotorInfo(True, "cli", "ejecutable configurado", ruta_cli)
    else:
        for nombre in _CANDIDATOS_CLI:
            hallado = shutil.which(nombre)
            if hallado:
                info = MotorInfo(True, "cli", f"ejecutable en PATH: {nombre}", hallado)
                break

    if info is None:
        info = MotorInfo(
            False,
            "interno",
            "No se encontró EPANET. Se usará el solver interno, que resuelve "
            "redes ramificadas. Para instalar el motor: abra el «OSGeo4W Shell» "
            "del menú de QGIS y ejecute  python -m pip install --user epyt  "
            "(trae EPANET 2.3.5 ya compilado). Luego reinicie QGIS.",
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
            "Abra el «OSGeo4W Shell» desde el menú de inicio, dentro del grupo de "
            "QGIS, y ejecute:\n"
            "    python -m pip install --user epyt\n"
            "Después reinicie QGIS.\n\n"
            "Use epyt, no owa-epanet: owa-epanet no publica ruedas precompiladas y "
            "pip intenta compilarlo, lo que exige Visual Studio. epyt es Python "
            "puro y trae el binario de EPANET 2.3.5 dentro del paquete.\n\n"
            "Alternativa desde esta misma consola:\n"
            f'    import subprocess; subprocess.run([r"{interprete}", '
            '"-m", "pip", "install", "--user", "epyt"])'
        )
    return (
        "Ejecute en una terminal:\n"
        f"    {interprete} -m pip install --user epyt\n"
        "Después reinicie QGIS. (owa-epanet es más ligero pero se compila desde "
        "el código fuente; epyt trae el binario ya hecho.)"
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
            mensajes = _correr_epyt(red, ruta_inp, ruta_rpt)
        elif motor.clase == "owa":
            mensajes = _correr_owa(red, ruta_inp, ruta_rpt)
        else:
            mensajes = _correr_cli(red, motor.ruta, ruta_inp, ruta_rpt)
    except Exception as exc:  # noqa: BLE001
        fallo = [f"Fallo del motor {motor.clase}: {exc}"]
        return ResultadoEpanet(
            False, motor.clase, avisos + fallo + _pistas(red), ruta_inp, ruta_rpt
        )

    mensajes = avisos + mensajes
    hay_error = any(m.lower().startswith("error") for m in mensajes)
    if hay_error:
        mensajes = mensajes + _pistas(red)
    return ResultadoEpanet(not hay_error, motor.clase, mensajes, ruta_inp, ruta_rpt)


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
                pass

    _recalcular_hf(red)
    return mensajes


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
        mensajes.append(f"ERROR: EPANET devolvió código {proc.returncode}. {proc.stderr[:400]}")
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
        1000.0 * t.hf_continua / t.longitud if t.longitud else 0.0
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
    factor = getattr(p, "factor_perdidas_locales", 0.0)
    continua = total / (1.0 + factor) if factor > -1.0 else total
    return continua, total - continua


def _recalcular_hf(red: Red) -> None:
    """Completa hf y gradiente a partir de las cargas de los nodos."""
    for t in red.tramos.values():
        ni = red.nodos.get(t.nodo_ini)
        nf = red.nodos.get(t.nodo_fin)
        if ni and nf and ni.carga is not None and nf.carga is not None:
            _asignar_hf(t, ni.carga, nf.carga, red.parametros)
