"""Escritura de archivos .INP de EPANET y lectura del reporte .RPT.

Puro Python. Trabaja en unidades LPS (caudal en L/s, diámetro en mm, longitud
en m, presión en m.c.a.), que es lo habitual en proyectos de riego en el Perú.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from .hidraulica import viscosidad_relativa
from .red import TIPOS_FUENTE, ModoEmisor, Red, TipoNodo, TipoValvula


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------


def _fmt(v: float, dec: int = 4) -> str:
    return f"{v:.{dec}f}"


# Los caudales de riego por goteo son diminutos en L/s: 1.6 L/h = 0.000444 L/s.
# Con pocos decimales se pierde ~1% del caudal solo al escribir el .INP, y ese
# error se propaga a presiones, pérdidas y uniformidad. Se escriben con
# suficientes decimales para que el redondeo sea despreciable.
DEC_CAUDAL = 9
DEC_COEF = 12

# En modo PDA, EPANET no recorta el caudal justo en la presión requerida: por
# encima de ella sigue añadiendo un caudal proporcional a la presión, con una
# pendiente interna fija (1/CBIG, en CFS por pie de carga). Para una red de
# abastecimiento, con caudales en L/s, es despreciable; para riego por goteo,
# con emisores de 1-4 L/h, puede llegar a varios por ciento.
#
# Medido contra los motores reales, constante entre 10 y 100 m de presión:
#   EPANET 2.2.0 -> 9.290e-10 m3/s por metro  (CBIG = 1e8)
#   EPANET 2.3.5 -> 9.290e-11 m3/s por metro  (CBIG = 1e9, diez veces menor)
PENDIENTE_PDA_22 = 9.290e-10
PENDIENTE_PDA_23 = 9.290e-11


def pendiente_pda(version: str = "") -> float:
    """Pendiente residual del modo PDA según la versión del motor."""
    try:
        mayor, menor = (int(x) for x in version.split(".")[:2])
    except (ValueError, AttributeError):
        return PENDIENTE_PDA_22          # sin saber la versión, la hipótesis prudente
    if (mayor, menor) >= (2, 3):
        return PENDIENTE_PDA_23
    return PENDIENTE_PDA_22


def sesgo_pda(
    q_nominal_m3s: float,
    presion_mca: float,
    presion_requerida: float,
    version: str = "",
) -> float:
    """Error relativo que introduce el modelo PDA de EPANET sobre un emisor.

    Devuelve la fracción de exceso de caudal (0.027 = +2.7%). Es cero mientras
    la presión no supere la requerida.
    """
    if q_nominal_m3s <= 0 or presion_mca <= presion_requerida:
        return 0.0
    return pendiente_pda(version) * (presion_mca - presion_requerida) / q_nominal_m3s


def longitud_equivalente(tramo, p) -> float:
    """Longitud que se escribe en el .INP para este tramo.

    El plugin admite dos formas de contar las pérdidas locales: la suma de las
    K de los accesorios del tramo, o —cuando no se ha detallado ninguna— un
    porcentaje a tanto alzado sobre la pérdida continua, que es como se hace en
    un anteproyecto de riego.

    La primera EPANET la entiende tal cual: va en la columna MLoss. La segunda
    no tiene casilla donde ponerse, y hasta la 0.9.0 sencillamente **no se
    escribía**: el solver interno recargaba la pérdida un 10% y el .INP salía
    sin nada, así que la misma red daba dos resultados distintos según el motor
    elegido. Ninguna prueba lo veía porque todas las comparaciones contra
    EPANET apagaban las pérdidas locales.

    Aquí se escribe como **longitud equivalente**, que es exactamente lo que un
    porcentaje sobre la pérdida continua significa: la pérdida es proporcional
    a la longitud tanto en Hazen-Williams como en Darcy-Weisbach, así que

        hf·(1 + f)  =  hf(L·(1 + f))

    es una igualdad, no una aproximación. Y es además como se ha mayorado toda
    la vida en el diseño de riego: «añada un 10% de longitud por accesorios».
    """
    largo = tramo.longitud_hidraulica
    if not p.incluir_perdidas_locales or tramo.k_local > 0:
        return largo
    from .red import factor_locales

    return largo * (1.0 + factor_locales(p, tramo))


def _lleva_emitter(nodo, modo: ModoEmisor) -> bool:
    """¿Este nodo se representa con un emitter de EPANET?

    Solo en modo dependiente de la presión y solo si el emisor NO es
    autocompensante: EPANET no sabe modelar la regulación, así que un
    autocompensante debe ir como demanda fija. Antes se le ponía demanda 0 y
    tampoco se le escribía el emitter, con lo que el .INP quedaba sin consumo y
    EPANET devolvía caudal y pérdidas nulas en toda la red.
    """
    if modo != ModoEmisor.EMISOR_PRESION:
        return False
    if nodo.emisor is None:
        return False
    return not nodo.emisor.autocompensante


def _curva_rendimiento(tramo):
    """(caudal L/s, rendimiento %) para la curva de rendimiento de la bomba.

    La de la ficha si la trae, escalada al rendimiento indicado en el tramo
    para que su máximo sea ese; si no, una constante hasta el caudal máximo.
    """
    curva = tramo.bomba
    objetivo = 100.0 * tramo.eficiencia_bomba
    puntos = [(q * 1000.0, 100.0 * e) for q, e in sorted(getattr(curva, "rendimientos", []) or [])
              if q > 0 and e > 0]
    if len(puntos) >= 2:
        maximo = max(e for _q, e in puntos)
        return [(q, min(100.0, e * objetivo / maximo)) for q, e in puntos]
    q_max = max(curva.q_max() * 1000.0, 1e-3)
    return [(0.0, objetivo), (q_max, objetivo)]


def escribir_inp(red: Red, ruta: str, titulo: Optional[str] = None, eps=None) -> List[str]:
    """Genera el .INP. Devuelve una lista de avisos (no errores fatales).

    `eps`: un `core.inp_eps.ProgramaEPS` para escribir todos los turnos como
    simulación de período extendido (patrones, demandas por turno y tiempos)."""
    avisos: List[str] = []
    p = red.parametros
    lineas: List[str] = []
    A = lineas.append

    A("[TITLE]")
    A(titulo or p.nombre)
    A(f";Generado por AGROFT RIEGO - modo emisor: {p.modo_emisor.value}")
    A("")

    # cada bloque de secciones, en su función (0.127.0): eran 415 líneas seguidas
    autocompensantes = _inp_nudos(red, p, eps, lineas, avisos)
    bombas, con_curva = _inp_enlaces(red, p, eps, lineas, avisos)
    _inp_demandas(red, p, eps, lineas, avisos)
    _inp_curvas(red, p, eps, lineas, avisos, bombas, con_curva)
    exp_emisor = _inp_emisores(red, p, eps, lineas, avisos)
    _inp_opciones(red, p, eps, lineas, avisos, autocompensantes, exp_emisor)
    _inp_geometria(red, p, eps, lineas, avisos)
    A("[END]")

    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lineas))

    return avisos


def _inp_nudos(red, p, eps, lineas, avisos):
    """Uniones, reservorios y tanques. Devuelve los emisores autocompensantes."""
    A = lineas.append
    # --- JUNCTIONS ---------------------------------------------------------
    A("[JUNCTIONS]")
    A(";ID              Elev        Demand      Pattern")
    autocompensantes = []
    for n in red.nodos.values():
        # todo lo que impone carga va en [RESERVOIRS] o en [TANKS], nunca aquí:
        # repetir un nodo en dos secciones hace que EPANET no abra el archivo
        if n.tipo in TIPOS_FUENTE or n.carga_fija is not None:
            continue
        if n.tipo == TipoNodo.EMISOR and n.emisor is not None:
            if _lleva_emitter(n, p.modo_emisor):
                # el caudal lo genera la sección [EMITTERS]
                demanda_ls = 0.0
            else:
                # EPANET no modela la autocompensación: caudal nominal fijo
                demanda_ls = n.emisor.q_nom_m3s * 1000.0
                if p.modo_emisor == ModoEmisor.EMISOR_PRESION:
                    autocompensantes.append(n.id)
        else:
            demanda_ls = n.demanda_m3s * 1000.0
        patron = ""
        if eps is not None and n.id in eps.demandas:
            por_turno = eps.demandas[n.id]
            if len(por_turno) == 1:
                demanda_ls, patron = por_turno[0]
            else:
                # varias: van en [DEMANDS], que reemplaza a esta
                demanda_ls = 0.0
        A(f" {n.id:<15} {_fmt(n.cota, 4):<11} {_fmt(demanda_ls, DEC_CAUDAL):<11} "
          f"{patron:<10} ;{n.etiqueta}")
    A("")

    curvas = sorted({n.emisor.nombre for n in red.emisores()
                     if n.emisor is not None and n.emisor.tiene_curva})
    if curvas and p.modo_emisor == ModoEmisor.EMISOR_PRESION:
        avisos.append(
            f"{', '.join(curvas)} lleva(n) la curva del fabricante, que el .INP no "
            "puede guardar: en él van con q = k·H^x. El cálculo del plugin sí usa "
            "la curva."
        )

    if autocompensantes:
        avisos.append(
            f"{len(autocompensantes)} emisor(es) autocompensantes (x ~ 0): EPANET no "
            "modela la regulación, así que en el .INP van con su caudal nominal como "
            "demanda fija. Es lo correcto mientras trabajen dentro de su banda de "
            "presión; compruebe en los resultados que ningún emisor quede por debajo "
            "del mínimo."
        )

    # --- RESERVOIRS --------------------------------------------------------
    A("[RESERVOIRS]")
    A(";ID              Head        Pattern")
    for n in red.reservorios():
        A(f" {n.id:<15} {_fmt(n.carga_de_fuente, 3):<11} ;{n.etiqueta}")
    A("")

    # --- TANKS -------------------------------------------------------------
    #
    # Los niveles van medidos desde el fondo y la cota es la del fondo, que es
    # el convenio de EPANET: la carga del tanque es Elev + InitLvl. Un tanque
    # sin niveles definidos se escribiría con ceros y EPANET lo rechazaría, así
    # que se omite y se avisa.
    A("[TANKS]")
    A(";ID              Elev        InitLvl     MinLvl      MaxLvl      Diam        MinVol")
    sin_niveles = []
    for n in red.tanques():
        if n.tanque is None:
            sin_niveles.append(n.id)
            continue
        t = n.tanque
        A(
            f" {n.id:<15} {_fmt(n.cota, 4):<11} {_fmt(t.nivel_inicial, 3):<11} "
            f"{_fmt(t.nivel_min, 3):<11} {_fmt(t.nivel_max, 3):<11} "
            f"{_fmt(t.diametro, 3):<11} {_fmt(t.volumen_min, 3):<11} ;{n.etiqueta}"
        )
    A("")
    if sin_niveles:
        avisos.append(
            f"{len(sin_niveles)} tanque(s) sin niveles definidos quedaron fuera del "
            f"INP: {', '.join(sin_niveles[:5])}. Rellene nivel inicial, mínimo y "
            "máximo y el diámetro en su formulario."
        )
    return autocompensantes


def _inp_enlaces(red, p, eps, lineas, avisos):
    """Tuberías, bombas y válvulas. Devuelve las bombas y las válvulas con curva."""
    A = lineas.append
    # --- PIPES -------------------------------------------------------------
    A("[PIPES]")
    if p.incluir_perdidas_locales and p.factor_perdidas_locales:
        # Que la longitud del INP no sea la del dibujo tiene que estar escrito
        # en el propio archivo: quien compare este cálculo con un ejemplo de
        # manual, o con el metrado, no encontrará el mismo número y merece
        # saber por qué sin tener que leer el código.
        A(
            f";Longitud = la dibujada + {p.factor_perdidas_locales * 100:.0f}% de "
            "longitud equivalente por accesorios (salvo en los tramos con K "
            "propia). Se desactiva en Parámetros del proyecto."
        )
        lat = getattr(p, "factor_locales_lateral", -1.0)
        if lat is not None and lat >= 0:
            A(f";En los laterales: {lat * 100:.0f}% (otro porcentaje para las inserciones "
              "de los emisores).")
    A(";ID              Node1           Node2           Length      Diam        Rough       MLoss   Status")
    for t in red.tuberias():
        if t.tuberia is None:
            avisos.append(f"Tramo {t.id} sin diámetro: se omitió del INP.")
            continue
        rug = t.tuberia.c_hw if p.metodo_perdida == "HW" else t.tuberia.rug_mm
        estado = "Open" if t.abierto else "Closed"
        k = t.k_local if p.incluir_perdidas_locales else 0.0
        largo = longitud_equivalente(t, p)
        A(
            f" {t.id:<15} {t.nodo_ini:<15} {t.nodo_fin:<15} "
            f"{_fmt(largo, 3):<11} {_fmt(t.tuberia.di_mm, 2):<11} "
            f"{_fmt(rug, 4):<11} {_fmt(k, 3):<7} {estado}"
        )
    A("")

    # --- PUMPS -------------------------------------------------------------
    bombas = red.bombas()
    A("[PUMPS]")
    A(";ID              Node1           Node2           Parameters")
    for t in bombas:
        if t.bomba is None or t.bomba.vacia:
            avisos.append(
                f"Bomba {t.id} sin curva: se omitió del INP y la red quedará sin "
                "el aporte de carga que da."
            )
            continue
        parametros = f"HEAD C_{t.id}"
        if abs((t.velocidad_bomba or 1.0) - 1.0) > 1e-9:
            parametros += f" SPEED {t.velocidad_bomba:g}"
        A(f" {t.id:<15} {t.nodo_ini:<15} {t.nodo_fin:<15} {parametros}")
    A("")

    # --- VALVES ------------------------------------------------------------
    #
    # Una válvula es un tramo, no un nodo, y no lleva longitud: EPANET la trata
    # como un elemento puntual entre dos nodos. El diámetro sí lo pide, y de él
    # sale la pérdida menor.
    A("[VALVES]")
    A(";ID              Node1           Node2           Diam        Type    Setting     MLoss")
    sin_tipo, gpv_sin_curva, pcv_sin_curva = [], [], []
    con_curva = []
    for t in red.valvulas():
        if t.valvula is None:
            sin_tipo.append(t.id)
            continue
        diametro = t.diametro_valvula_m * 1000.0
        if diametro <= 0:
            avisos.append(
                f"Válvula {t.id} sin diámetro: se escribió con el de la tubería "
                "que la sigue, y si tampoco lo hay EPANET la rechazará."
            )
        k = t.k_local if p.incluir_perdidas_locales else 0.0
        tiene_curva = len(t.curva_valvula) >= 2
        id_curva = f"CV_{t.id}"

        # La consigna de una GPV NO es un número: es el identificador de su curva
        # de pérdida. Escribir un número ahí hace que EPANET rechace el archivo
        # entero con «Error 200: one or more errors in input file», y el usuario
        # solo ve que «EPANET no calcula». Sin curva, la válvula se omite.
        if t.valvula == TipoValvula.GPV:
            if not tiene_curva:
                gpv_sin_curva.append(t.id)
                continue
            consigna = id_curva
            extra = ""
        elif t.valvula == TipoValvula.PCV:
            # la consigna es el % de apertura y la curva va en una columna más
            consigna = _fmt(t.consigna, 4)
            extra = f"  {id_curva}" if tiene_curva else ""
            if not tiene_curva:
                pcv_sin_curva.append(t.id)
        else:
            consigna = _fmt(t.consigna, 4)
            extra = ""

        if tiene_curva:
            con_curva.append((id_curva, t))
        A(
            f" {t.id:<15} {t.nodo_ini:<15} {t.nodo_fin:<15} "
            f"{_fmt(diametro, 2):<11} {t.valvula.value:<7} "
            f"{consigna:<11} {_fmt(k, 3)}{extra}"
        )
    A("")
    if sin_tipo:
        avisos.append(
            f"{len(sin_tipo)} válvula(s) sin tipo quedaron fuera del INP: "
            f"{', '.join(sin_tipo[:5])}. Elija PRV, PSV, PBV, FCV, TCV, GPV o PCV."
        )
    if gpv_sin_curva:
        avisos.append(
            f"{len(gpv_sin_curva)} válvula(s) GPV sin curva quedaron fuera del INP: "
            f"{', '.join(gpv_sin_curva[:5])}. La consigna de una GPV es el nombre de "
            "su curva de pérdida, no un número: sin ella EPANET rechazaría el "
            "archivo entero, así que se prefiere omitir la válvula."
        )
    if pcv_sin_curva:
        avisos.append(
            f"{len(pcv_sin_curva)} válvula(s) PCV sin curva característica: van al "
            "INP con su porcentaje de apertura, pero sin curva solo cierran del "
            "todo al 0 %."
        )
    return bombas, con_curva


def _inp_demandas(red, p, eps, lineas, avisos):
    """Etiquetas, demandas por turno, estado y patrones."""
    A = lineas.append
    A("[TAGS]")
    A("")
    A("[DEMANDS]")
    if eps is not None:
        A(";Junction        Demand      Pattern")
        for nid, por_turno in eps.demandas.items():
            if len(por_turno) > 1 and nid in red.nodos:
                for q, patron in por_turno:
                    A(f" {nid:<15} {_fmt(q, DEC_CAUDAL):<11} {patron}")
    A("")

    # --- STATUS ------------------------------------------------------------
    #
    # La tubería lleva su estado en la propia línea de [PIPES], pero la bomba y
    # la válvula no tienen esa columna: si están cerradas hay que decirlo aquí.
    # Sin esto, cerrar una válvula en el plugin no cerraba nada en EPANET.
    A("[STATUS]")
    A(";ID              Status")
    for t in list(red.bombas()) + list(red.valvulas()):
        if not t.abierto:
            A(f" {t.id:<15} Closed")
    A("")

    A("[PATTERNS]")
    if eps is not None:
        from .inp_eps import lineas_patrones

        lineas.extend(lineas_patrones(eps))
    A("")


def _inp_curvas(red, p, eps, lineas, avisos, bombas, con_curva):
    """Curvas de bombas y válvulas, controles, reglas y energía."""
    A = lineas.append
    # --- CURVES ------------------------------------------------------------
    A("[CURVES]")
    A(";ID              X-Value     Y-Value")
    for t in bombas:
        if t.bomba is None or t.bomba.vacia:
            continue
        A(f";PUMP: {t.bomba.nombre or t.id}")
        # EPANET rechaza con «Error 227: invalid head curve for pump» cualquier
        # curva que no baje en todos los tramos, y una tabla de catálogo trae
        # tramos planos por puro redondeo. Se bajan unos milímetros aquí, al
        # escribir, y no en el catálogo, que conserva los números del fabricante.
        for q, h in t.bomba.estrictamente_decreciente().ordenada():
            A(f" C_{t.id:<13} {_fmt(q * 1000.0, 4):<11} {_fmt(h, 3)}")
    # Curvas de rendimiento. En [ENERGY] EPANET pide para cada bomba el NOMBRE de
    # una curva de rendimiento, no un número: «Pump BB1 Efficiency 70.0» lo
    # rechazaba con «Error 206: undefined curve» y el archivo entero no corría.
    # Se escribe la curva de la bomba si la trae, y si no una constante.
    for t in bombas:
        if not (t.eficiencia_bomba and t.eficiencia_bomba > 0) or t.bomba is None \
                or t.bomba.vacia:
            continue
        A(f";EFFICIENCY: {t.bomba.nombre or t.id}")
        for q, e in _curva_rendimiento(t):
            A(f" E_{t.id:<13} {_fmt(q, 4):<11} {_fmt(e, 2)}")
    # las de las válvulas van en la misma sección, marcadas con su tipo: en la
    # GPV son (caudal L/s, pérdida m) y en la PCV (% de apertura, coeficiente K)
    for id_curva, t in con_curva:
        A(f";VALVE: {t.etiqueta or t.id} ({t.valvula.value})")
        for x, y in t.curva_valvula:
            A(f" {id_curva:<15} {_fmt(x, 4):<11} {_fmt(y, 4)}")
    A("")

    A("[CONTROLS]")
    if eps is not None and eps.controles:
        from .inp_eps import lineas_controles

        lineas.extend(lineas_controles(eps, red, _fmt))
    A("")
    A("[RULES]")
    A("")

    # --- ENERGY ------------------------------------------------------------
    A("[ENERGY]")
    if bombas:
        A(f" Global Efficiency  {100.0 * p.eficiencia_bomba:.1f}")
        A(f" Global Price       {p.tarifa_energia:g}")
        for t in bombas:
            if t.eficiencia_bomba and t.eficiencia_bomba > 0 and t.bomba is not None \
                    and not t.bomba.vacia:
                A(f" Pump  {t.id:<13} Efficiency  E_{t.id}")
    A("")


def _inp_emisores(red, p, eps, lineas, avisos):
    """Coeficientes de emisor. Devuelve el exponente que va en las opciones."""
    A = lineas.append
    # --- EMITTERS ----------------------------------------------------------
    A("[EMITTERS]")
    A(";Junction        Coefficient")
    exponentes = set()
    for n in red.emisores():
        if not _lleva_emitter(n, p.modo_emisor):
            continue
        # k viene en L/h/m^x  ->  EPANET en LPS necesita L/s/m^x
        coef = n.emisor.k / 3600.0
        exponentes.add(round(n.emisor.x, 4))
        A(f" {n.id:<15} {coef:.{DEC_COEF}f}")
    A("")

    if len(exponentes) > 1:
        avisos.append(
            "EPANET usa un único exponente de emisor para toda la red y el "
            f"proyecto tiene varios ({sorted(exponentes)}). Se usó el promedio; "
            "para un cálculo exacto separe las subunidades por tipo de emisor."
        )
    exp_emisor = sum(exponentes) / len(exponentes) if exponentes else 0.5
    return exp_emisor


def _inp_opciones(red, p, eps, lineas, avisos, autocompensantes, exp_emisor):
    """Opciones de cálculo, tiempos e informe."""
    A = lineas.append
    # --- OPTIONS -----------------------------------------------------------
    A("[OPTIONS]")
    A(" Units              LPS")
    A(f" Headloss           {'H-W' if p.metodo_perdida == 'HW' else 'D-W'}")
    A(" Specific Gravity   1.0")
    A(f" Viscosity          "
      f"{viscosidad_relativa(getattr(p, 'temperatura_agua', 20.0)):.4f}")
    A(f" Trials             {int(p.iteraciones_epanet)}")
    A(f" Accuracy           {p.precision_epanet:g}")
    A(" CHECKFREQ          2")
    A(" MAXCHECK           10")
    A(" DAMPLIMIT          0")
    A(" Unbalanced         Continue 10")
    A(" Pattern            1")
    A(" Demand Multiplier  1.0")
    A(f" Emitter Exponent   {exp_emisor:.4f}")

    modelo = red.modelo_demanda_efectivo()
    if modelo == "PDA":
        p_req = red.presion_requerida_pda()
        A(" Demand Model       PDA")
        A(f" Minimum Pressure   {p.presion_servicio_min:.3f}")
        A(f" Required Pressure  {p_req:.3f}")
        A(f" Pressure Exponent  {p.exponente_pda:.3f}")
        minimos = {
            round(n.emisor.p_min_mca, 3) for n in red.emisores() if n.emisor is not None
        }
        if len(minimos) > 1:
            avisos.append(
                "EPANET define la presión requerida globalmente y el proyecto tiene "
                f"emisores con mínimos distintos ({sorted(minimos)} m). En este "
                f"archivo va la mayor ({p_req:.1f} m), que es el criterio "
                "conservador. Al calcular desde el plugin no hace falta: cada emisor "
                "se resuelve con su propia presión mínima."
            )
        if autocompensantes:
            # el aviso genérico sobra: en PDA el modelo sí reproduce la caída
            avisos[:] = [
                a for a in avisos if "no modela la regulación" not in a
            ]
            avisos.append(
                f"{len(autocompensantes)} emisor(es) autocompensantes resueltos con "
                f"el modelo PDA de EPANET: entregan su caudal nominal por encima de "
                f"{p_req:.1f} m y lo reducen por debajo, igual que el solver interno."
            )
    A(" Quality            None")
    A(" Tolerance          0.01")
    A("")

    A("[TIMES]")
    if eps is not None and eps.duracion_min > 0:
        from .inp_eps import hhmm

        inicio = int(round(eps.inicio_h * 60)) % (24 * 60)
        A(f" Duration           {hhmm(eps.duracion_calculo_min)}")
        A(f" Hydraulic Timestep {hhmm(eps.paso_hidraulico_min)}")
        A(f" Pattern Timestep   {hhmm(eps.paso_patron_min)}")
        A(" Pattern Start      0:00")
        A(f" Report Timestep    {hhmm(eps.paso_hidraulico_min)}")
        A(" Report Start       0:00")
        A(f" Start ClockTime    {inicio // 60}:{inicio % 60:02d}:00")
        A(" Statistic          None")
        avisos.extend(eps.avisos)
    else:
        A(" Duration           0")
        A(" Hydraulic Timestep 1:00")
        A(" Pattern Timestep   1:00")
        A(" Report Timestep    1:00")
        A(" Start ClockTime    0:00:00")
        A(" Statistic          None")
    A("")

    A("[REPORT]")
    A(" Status             Yes")
    A(" Summary            Yes")
    A(" Page               0")
    A(" Nodes              All")
    A(" Links              All")
    A("")


def _inp_geometria(red, p, eps, lineas, avisos):
    """Coordenadas y vértices."""
    A = lineas.append
    # --- COORDINATES -------------------------------------------------------
    A("[COORDINATES]")
    A(";Node            X-Coord         Y-Coord")
    for n in red.nodos.values():
        A(f" {n.id:<15} {n.x:<15.4f} {n.y:<15.4f}")
    A("")
    A("[VERTICES]")
    A("")


# ---------------------------------------------------------------------------
# Lectura del reporte
# ---------------------------------------------------------------------------

_NUM = r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?"


def leer_rpt(ruta: str) -> Dict[str, Dict[str, Dict[str, float]]]:
    """Extrae las tablas de resultados de nudos y líneas de un .RPT.

    Devuelve {"nodos": {id: {...}}, "tramos": {id: {...}}}.
    """
    nodos: Dict[str, Dict[str, float]] = {}
    tramos: Dict[str, Dict[str, float]] = {}
    seccion = None

    with open(ruta, "r", encoding="utf-8", errors="replace") as fh:
        for linea in fh:
            s = linea.rstrip()
            bajo = s.lower()
            if "node results" in bajo:
                seccion = "nodos"
                continue
            if "link results" in bajo:
                seccion = "tramos"
                continue
            if not s.strip() or seccion is None:
                continue
            if set(s.strip()) <= {"-"}:
                continue
            partes = s.split()
            if len(partes) < 4:
                continue
            if not re.match(rf"^{_NUM}$", partes[1]):
                continue          # línea de cabecera
            ident = partes[0]
            try:
                if seccion == "nodos":
                    nodos[ident] = {
                        "demanda_ls": float(partes[1]),
                        "carga": float(partes[2]),
                        "presion": float(partes[3]),
                    }
                else:
                    tramos[ident] = {
                        "caudal_ls": float(partes[1]),
                        "velocidad": float(partes[2]),
                        "grad_hidraulico": float(partes[3]),
                    }
            except (ValueError, IndexError):
                continue

    return {"nodos": nodos, "tramos": tramos}


def aplicar_resultados(red: Red, resultados: Dict[str, Dict[str, Dict[str, float]]]) -> None:
    """Vuelca los resultados leídos del RPT sobre los objetos de la red."""
    for nid, v in resultados.get("nodos", {}).items():
        n = red.nodos.get(nid)
        if n is None:
            continue
        n.presion = v.get("presion")
        n.carga = v.get("carga")
        d = v.get("demanda_ls")
        n.caudal_emitido_m3s = d / 1000.0 if d is not None else None
    for tid, v in resultados.get("tramos", {}).items():
        t = red.tramos.get(tid)
        if t is None:
            continue
        q = v.get("caudal_ls")
        t.caudal_m3s = q / 1000.0 if q is not None else None
        t.velocidad = v.get("velocidad")
        t.grad_hidraulico = v.get("grad_hidraulico")
        if t.grad_hidraulico is not None:
            t.hf = t.grad_hidraulico * t.longitud_hidraulica / 1000.0


def errores_rpt(ruta: str) -> List[str]:
    """Devuelve las líneas de error o advertencia que EPANET dejó en el RPT."""
    salida: List[str] = []
    try:
        with open(ruta, "r", encoding="utf-8", errors="replace") as fh:
            for linea in fh:
                s = linea.strip()
                if s.lower().startswith(("error", "warning")):
                    salida.append(s)
    except OSError:
        pass
    return salida
