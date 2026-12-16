# Desarrollo

Estructura del código, pruebas y notas sobre la interfaz, para quien quiera leer o modificar el plugin.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Estructura

```
README.md      portada del proyecto
CHANGELOG.md   historial de cambios, versión por versión
LICENSE        GPL v3
docs/          la documentación detallada, un archivo por tema
plugin.py      el esqueleto: estado, carga y descarga, barra y despacho
acciones/      las acciones del plugin, una clase mixin por tema
  proyecto     capas, formularios, sanear, cotas del DEM
  dibujo       herramientas de dibujo y autoensamblado
  edicion      emisores de la subunidad, longitud, repetir, borrar, partir, unir
  lienzo       coordenadas del lienzo y la herramienta de señalar
  sectores     subunidades y fundos, dividir el fundo en subunidades, siembra
  agronomia    diseño agronómico y ficha de la bomba
  analisis     verificar, perfil, turnos, cálculo, resultados, ADT, INP
  informes     presión nominal, golpe de ariete, metrado, memoria
  persistencia parámetros del diseño en el proyecto: leer, escribir, limpiar
  tablero      el panel Diseño: herramienta activa y estado del proyecto
  vista_resultados el panel Resultados: llenarlo, ir al mapa, usar una bomba, enlaces
  economia     subunidades tras calcular, costos y energía, aplicar los económicos
  comun        el paso de deshacer y ayudas compartidas
procesos/      proveedor y algoritmos de la caja de Procesos
compat.py      capa Qt5/Qt6 y QGIS 3/4 (enums, QAction, tipos de campo)
diagnostico.py comprobación de compatibilidad desde la consola de QGIS
core/          Python puro, sin QGIS — todo lo testeable
  catalogo     tuberías y emisores (JSON editable)
  hidraulica   Hazen-Williams, Darcy-Weisbach/Swamee-Jain, Christiansen, CU/DU
  geometria    polilíneas, puntos equidistantes, perpendiculares, polígonos
               (pertenencia, alcance de un rayo dentro de la subunidad, recorte)
  agronomia    del cultivo al caudal del emisor: Kl, lavado, dosis, turnos
  eto          evapotranspiración FAO-56: Hargreaves, Penman-Monteith, radiación
  bomba        curvas H-Q, rendimiento, BEP, leyes de semejanza y punto de trabajo
  bombas_pedrollo las 63 curvas de la serie F (EN 733, 60 Hz), transcritas
  npsh         NPSH disponible: atmósfera, presión de vapor y cavitación
  succion      línea de succión: pérdida con el caudal y NPSH en cada punto
  ventosas     ventosas y purgas sobre el perfil de la conducción
  subunidades  cada subunidad contra la tolerancia de caudal, con el reparto
  terciaria    redimensionar un portalateral ya dibujado: telescópico, único o a mano
  laterales    cambiar el diámetro de laterales dibujados: comparar y elegir
  diseno_subunidad franjas, portalaterales y subunidades de un área, comparadas
  optimizacion diámetros de la conducción elegidos a la vez (Labye discreto)
  lavado       lavado de laterales: presión de entrada y grupos
  reguladoras  PRV a la entrada de las subunidades con presión de más
  cabezal      equipos del cabezal: pérdida limpio, a su caudal, hasta lavar
  plano        papel, escala, disposición, cuadro de tuberías y cajetín
  orden_sectores orden de las subunidades por campo o por posición, nombres y turnos seguidos
  economia     inversión, energía, costo anual y diámetro económico
  clima_importar el clima mensual de CROPWAT, Excel, CSV, CLIMWAT y Climate Engine
  nasa_power   la consulta de NASA POWER (climatología o un periodo) y su respuesta
  estaciones   biblioteca de estaciones de CLIMWAT y comparación de fuentes
  unidades     conversiones para teclear una ficha en las unidades del fabricante
  red          modelo de datos: Nodo, Tramo, Red, validación, topología
  revision     los problemas de la red, uno a uno y con sus culpables
  perfil       series del perfil longitudinal: terreno y línea piezométrica
  solver       solver para redes ramificadas con emisores dependientes de presión
  inp          escritura de .INP y lectura de .RPT
  epanet       detección y ejecución del motor (wntr / epyt / owa / ejecutable)
  dimensionado los cuatro criterios
  turnos       reparto de subunidades en turnos, cronograma y recorte de la red
  sectorizar   rejilla girada, reparto, retales y calles
  siembra      marco de plantación: líneas, plantas y densidad
  etiquetas    qué se etiqueta y la expresión que lo escribe
  red          modelo: nodos (union, emisor, reservorio, tanque…) y tramos
               (tubería, bomba, válvula con sus seis tipos de EPANET)
  adt          altura dinámica total desglosada y selección de bomba
  presiones    presión nominal en marcha y con la red parada
  emisores     estado de cada emisor frente a su banda y uniformidad de emisión
  comparar     la misma red en DDA y en PDA, con el déficit por subunidad
  (epanet)     también el PDA con la presión mínima de cada emisor
  (adt, bomba) ADT por turno y selección de bomba en un catálogo
  ariete       golpe de ariete: Korteweg, Joukowsky, Michaud, Mendiluce
  estado       parámetros del diseño en JSON para el .qgz, con lectura tolerante
  tablas       filas y columnas del panel Resultados, filtro y CSV
  metrado      tuberías, elementos y accesorios por subunidad
  memoria      la memoria de cálculo en HTML
  xlsx         escritor de .xlsx sin dependencias
gis/           puente con QGIS
  deshacer     búfer de edición, pasos de deshacer, pilas enlazadas y escritura rápida de resultados
  tareas       cálculos en segundo plano con QgsTask
  capas        esquema y creación del GeoPackage (nodos, tramos, subunidades, fundos)
  sectores     capa de polígonos ↔ core.geometria: lectura, CRS, dibujo, área
  enganche     enganche propio del plugin + autoensamblado temporal del proyecto
  almacen      catálogos que sobreviven al proyecto (bombas), en el perfil de QGIS
  grupo_resultados los grupos «Resultados» y «Turnos de riego»
  turnos       qué emisor cae en qué subunidad; escribe y pinta el turno
  edicion      cambios masivos: emisores por subunidad, longitud de tramos
  topologia    partir, unir, invertir y repetir sobre las capas
  formularios  formulario de atributos: pestañas, filas, grupos condicionales
  descargas    descargas por internet con la red (y el proxy) de QGIS
  dem          muestreo de cotas y perfiles, por teselas de 256 píxeles
  constructor  capas ↔ modelo, saneamiento de topología
  resultados   volcado de resultados y simbología
  sectorizar   recorte de la rejilla contra el lindero, con GEOS
  siembra      recorte de las líneas de siembra y escritura de las dos capas
  ventosas     perfil de la conducción con el MDE, capas de ventosas y reguladoras
  plano        la composición de impresión del plano
  etiquetas    etiquetado de las capas del grupo Resultados
gui/           interfaz
  barra        catálogo de acciones y barra por familias, con botones desplegables
  herramientas QgsMapTool de dibujo y de señalar
  generadores  polilínea + configuración → nodos y tramos
  dialogos     ventanas de edición, repetición y revisión
  dialogo_agronomia clima, cultivo y sistema; el resultado va al dibujo
  dialogo_bomba ficha técnica: tabla, unidades, BEP, NPSH y catálogo
  dialogo_turnos reparto editable, cronograma y avisos
  dialogo_elementos niveles del tanque y tipo/consigna de la válvula
  dialogo_sectorizar criterio, calles, carretera y azimut
  dialogo_siembra marco, separaciones y distancias al borde
  dialogo_etiquetas qué campos se etiquetan, tamaño, halo y flecha
  cuadro_medida cuadro flotante con la medida junto al cursor
  lienzo       paleta y ejes comunes a todos los gráficos
  perfil       dibujo del perfil con QPainter (sin matplotlib)
  grafico_bomba altura, rendimiento y NPSH en paneles apilados
  grafico_eto  demanda mensual y necesidad neta, con el mes de diseño
  panel        panel Diseño: cambia con la herramienta; mensajes
  dialogo_parametros «Parámetros del proyecto»: aloja controles del panel
  dialogo_predimensionar qué tuberías se predimensionan
  dialogo_catalogo_emisores añadir, modificar y quitar emisores: datos, ecuación y curva
  dialogo_curva_emisor la curva q-H del fabricante, pegada y dibujada
  dialogo_costos precio por metro de cada tubería del catálogo
  dialogo_terciaria redimensionar un portalateral: propuesta y cambios fila a fila
  dialogo_laterales comparar diámetros para uno, la subunidad o los iguales
  dialogo_diseno opciones para dividir un área en subunidades y dibujar la elegida
  dialogo_optimizar optimizar los diámetros de la red
  dialogo_autoprueba el informe de la autoprueba
  dialogo_plano lo que se pregunta antes de armar el plano
  dialogo_sectores copiar subunidades de otra capa, ordenar y numerar
  dock_resultados panel Resultados: pestañas, tablas filtrables, gráfico de la bomba
  estilo       colores para tema claro y oscuro
  exportar     la memoria a PDF, ODT o HTML con Qt
datos/
  climwat_peru/ las 57 estaciones de CLIMWAT 2.0 de Perú (.pen y .cli) y su LEEME
resources/
  iconos/      41 SVG generados por gen_iconos.py: tarjeta teñida por familia
  simbolos/    7 SVG de gen_simbolos.py: lo que se pinta sobre la ortofoto
tests/         2 180 pruebas (núcleo, topología, interfaz, ciclo de vida, enganche)
```

## Pruebas

Son 2 180 y corren sin QGIS: los módulos `qgis.core` y `qgis.gui` se
sustituyen por dobles (`tests/dobles_qgis.py`) que fallan como fallan los
originales, y la interfaz se prueba con PyQt5 o PyQt6 reales en modo
`offscreen`. Varias se contrastan contra el motor EPANET real (se saltan si no
hay motor instalado) y contra `refet` y `pyet` para la evapotranspiración.
Pasan igual con `epyt` que con `owa-epanet`; `tests/test_motor_epyt.py` fuerza
`epyt` para que ese camino se pruebe aunque la máquina tenga los dos.

Lo que los dobles no saben hacer, armar una composición de impresión o leer un
GeoTIFF, lo comprueba `tests/test_qgis_real.py` lanzando
`tests/qgis_real/comprobar.py` con un Python que tenga QGIS (variable
`AGROFT_PYTHON_QGIS`, o el python3 del sistema en Linux con `python3-qgis`); si
no lo hay, se salta. Ahí se comprobó con QGIS 3.34 que el plano se arma, sale a
la escala esperada, se exporta y no se duplica al rehacerlo, y que el MDE por
teselas da exactamente lo mismo que `identify` en 3 000 puntos, con píxeles sin
dato y puntos fuera del raster. `comprobar_sectores.py` copia subunidades de una
capa con polígonos múltiples, los ordena por posición y por campo, quita
solapes y engancha a una capa de referencia en otro SRC.

Para correrlas todas:

```sh
python -m pytest tests -q
```

O un archivo suelto:

```sh
python3 tests/test_core.py          # núcleo de cálculo
python3 tests/test_ciclo_vida.py    # cargar / descargar / recargar el plugin
python3 tests/test_generadores.py   # lo que se escribe en las capas
python3 tests/test_bomba.py         # curvas de bomba, contra EPANET
python3 tests/test_edicion.py       # ediciones masivas y formularios
python3 tests/test_topologia.py     # partir, unir, invertir, repetir, revisar
python3 tests/test_ficha_bomba.py   # unidades, rendimiento, BEP, NPSH, catálogo
python3 tests/test_agronomia.py     # ETo, Kl, dosis, turnos, aspersión
python3 tests/test_enganche.py      # autoensamblado: activar y restaurar
python3 tests/test_turnos.py        # reparto en turnos, cronograma, recorte
python3 tests/test_turnos_gis.py    # qué emisor cae en qué subunidad
python3 tests/test_bombas_pedrollo.py  # la transcripción del catálogo
python3 tests/test_valvulas_tanques.py # tanques, válvulas y el .INP
python3 tests/test_dos_depositos.py # flujo por gravedad entre dos depósitos
python3 tests/test_sectorizar.py    # dividir un fundo: rejilla, reparto y retales
python3 tests/test_sectorizar_gis.py # el recorte contra el lindero, con GEOS
python3 tests/test_siembra.py       # el marco de plantación y su recorte
python3 tests/test_estado_proyecto.py # parámetros guardados en el proyecto
python3 tests/test_panel_diseno.py  # barra por familias, panel Diseño, parámetros
python3 tests/test_resultados.py    # tablas y panel Resultados, enlaces de mensajes
python3 tests/test_telescopico.py   # telescópico contra fuerza bruta, y rápido
python3 tests/test_escritura_rapida.py # resultados al proveedor, señales calladas
python3 tests/test_predimensionar.py # qué tuberías se dimensionan por velocidad
python3 tests/test_succion.py       # línea de succión y NPSH por turno
python3 tests/test_lateral_equivalente.py # un tramo por lateral, contra el detalle
python3 tests/test_ventosas.py      # ventosas, purgas y la barra de QGIS
python3 tests/test_subunidades_costos.py # subunidades, curva q-H, costos y energía
python3 tests/test_catalogo_emisores.py  # catálogo de emisores: ecuación, unidades, curva
python3 tests/test_terciaria.py          # pérdidas en subunidades y redimensionar la terciaria
python3 tests/test_laterales.py          # diámetro de laterales, ficha Rivulis Hydro PC y rapidez
python3 tests/test_sector_de_elementos.py # subunidad de cada elemento, escrita o por posición
python3 tests/test_diseno_subunidad.py   # diseñar las subunidades de un área
python3 tests/test_hidrante_portalateral.py # hidrante al inicio, al final o al centro
python3 tests/test_lotes.py             # fundos, turnos por portalateral y por fundo
python3 tests/test_optimizacion.py       # optimizar los diámetros de la red
python3 tests/test_autoprueba.py         # informe y acción de la autoprueba
python3 tests/test_qgis4_estatico.py     # lo que Qt 6 y QGIS 4 quitaron
python3 tests/test_operacion.py     # ciclo de turnos, lavado, cabezal, reguladoras, plano, MDE
python3 tests/test_sectores_orden.py # orden de subunidades, seguir bordes, copiar y ordenar
python3 tests/test_qgis_real.py     # plano, MDE y subunidades contra QGIS real, si lo hay
python3 tests/test_etiquetas.py     # etiquetas del plano y flecha de sentido
python3 tests/test_escala.py        # ¿los metros del mapa son metros del suelo?
python3 -m pytest tests/ -q         # todo junto
```

Las del reparto en turnos no comprueban la lista concreta que devuelve el
algoritmo hoy —cambiaría con cualquier mejora del equilibrado sin que nada esté
mal— sino **propiedades** que todo reparto correcto cumple: ningún turno se pasa
del caudal, no se pierde ni se duplica una subunidad, el número de turnos no baja de
la cota teórica, y el mismo dato da siempre el mismo reparto aunque se cambie el
orden de entrada.

El recorte de la red se prueba sobre una topología dibujada a propósito para que
la regla ingenua dé mal: la matriz cruza la subunidad A camino de la B, así que
cerrarla «porque está dentro de A» dejaría a B sin agua. Y hay una prueba que
recorre **todos los subconjuntos de turnos posibles** y comprueba que ningún
emisor se quede sin camino a la fuente, que es la propiedad que de verdad
importa y la que caza el error sin tener que adivinar qué nodo se cierra de más.

Dos gazapos que salieron al escribirlas, y que estaban en el código, no en las
pruebas: la cota del número mínimo de turnos dividía el caudal total entre la
capacidad **incluyendo las subunidades que no caben en ningún turno**, y daba tres
donde bastaban dos; y el reparto arrancaba solo del primer ajuste decreciente,
que necesita un turno de más en casos tan corrientes como 4+4+3+3+3+3 en turnos
de 10.

Dos pruebas nuevas de `TestContraEpanet` encienden las **pérdidas locales**, que
todas las demás apagaban, y comparan los dos motores con ellas puestas; otra
comprueba que el desglose continua/local y el gradiente salgan iguales con los
dos. La primera versión de esas pruebas **pasaba sin arreglar nada**: la red de
goteo que usan las demás comparaciones pierde 0.02 m en total, y el 10% de eso
cabe de sobra dentro de la tolerancia de 5 cm. Con microaspersores la pérdida
sube a 11 m, el 10% es más de un metro, y entonces sí falla.

El aviso de gradiente se prueba con un tramo al que se le pone el gradiente a
mano: que una matriz a 100 m/km se avise y un lateral al mismo gradiente no —en
un lateral de 16 mm es lo normal—, que el umbral dependa del tipo, que una bomba
no tenga gradiente, y que sin cálculo previo no se revise nada. Y una prueba más
comprueba que el aviso **llegue al panel**, no se quede en el módulo.

Un guardián nuevo compara los campos de las capas falsas con los del esquema
real. Van escritos a mano —`capas.py` importa `qgis.core`, que no existe todavía
cuando se cargan los dobles— y cuando se quedan atrás no fallan: el volcado de
resultados salta los campos que no encuentra, así que un campo nuevo se
escribiría en el vacío y todas las pruebas seguirían en verde. Pasó con `hf_c_m`
y `hf_l_m`, y por eso ahora hay una prueba que lo mira.

Las cinco pruebas de `TestContraEpanet` escriben un .INP, lo resuelven con
EPANET real y comparan nodo a nodo con el solver interno. Se omiten solas si no
hay motor instalado.

`test_ciclo_vida.py` simula `qgis.core` y `qgis.gui` sobre PyQt, sin QGIS, y
comprueba que `unload()` desconecta las señales del proyecto, que no se acumulan
conexiones al recargar, y que el panel tolera que sus widgets ya estén
destruidos. También **ejercita `correr_analisis` de principio a fin** con los
dos motores y con DDA y PDA, sustituyendo solo las capas de QGIS: sin eso, un
fallo tan simple como usar una variable de la otra rama de un `if` solo aparece
cuando el usuario pulsa el botón. Se omite si no hay PyQt disponible.

`test_generadores.py` sustituye las clases de `qgis.core` por equivalentes mínimas
—punto, geometría, feature, capa— y comprueba **sobre la geometría de los nodos
que realmente se escriben** lo que el usuario ve en el mapa: que ningún emisor
caiga fuera del lindero (cuadrado, trapecio, triángulo y polígono con hueco),
que el lado se decida solo, que dibujar el mismo lindero al revés dé el mismo
resultado, que el retiro deje libre el borde, que el caudal del tramo de
cabecera cuadre con los emisores creados y que sin subunidad el comportamiento
anterior no cambie.

`test_enganche.py` sustituye `QgsSnappingConfig`, `QgsTolerance` y `QgsProject`
por dobles **fieles a PyQGIS**: la configuración se devuelve por valor y no
existe constructor de copia, y `IndividualLayerSettings` distingue su firma
vigente de la obsoleta. Comprueba que el enganche se aplique solo a las capas
del plugin, que restaurar devuelva **exactamente** la configuración previa
—incluida la de las capas ajenas—, que activar dos veces no guarde como
«original» el estado que puso el plugin, que se use la firma de seis argumentos,
que el plan B entre en juego si el modo por capa no surte efecto, y que una
versión de QGIS con otros enumerados avise en vez de reventar. Los dobles de la
0.3.1 eran demasiado complacientes —tenían constructor de copia— y por eso
dejaron pasar el fallo que impedía que el autoensamblado se activara. Cubre
también el enganche propio: que el vértice gane al segmento, que el lindero de una
subunidad sirva para engancharse y que releer recoja lo dibujado después.

Desde la 0.8.2 las capas falsas pueden estar **fuera del proyecto, inválidas o
sin CRS**, que son los tres estados que llevaban al cierre en seco de QGIS 4.0.
Siete pruebas comprueban que ninguna de las tres llegue a la configuración, que
las capas ajenas que ya no están tampoco se toquen, que si no queda ninguna
capa útil se diga en vez de escribir a ciegas, y que `restaurar()` purgue lo que
desapareció mientras dibujaba. En `test_ciclo_vida.py`, otras tres: que las
herramientas **no llamen** a `snapToMap()`, que el índice del plugin mande sobre
el de QGIS aun con la casilla marcada, y que esa casilla nazca apagada y
encienda de verdad el plan B al marcarla. Las tres mutaciones —dejar la casilla
marcada de fábrica, no conectar su señal y quitar la explicación de *Comprobar
autoensamblado*— hacen fallar entre una y dos pruebas.

Los tres anclajes de «Ajustar longitud» se prueban sobre el mismo lateral y el
mismo cambio, para poder compararlos: que anclando arriba se mueva el final y lo
que cuelga, que anclando abajo en bloque se mueva la red hacia la fuente **sin
que ninguna tubería cambie de longitud**, que absorbiendo no se mueva nada más
que el arranque y sí cambie la tubería de encima, que los tres dejen la longitud
pedida, y que llamar sin decir nada siga haciendo lo de siempre. Una prueba más
sube hasta el plugin y comprueba que el anclaje elegido en la ventana **llega a
la geometría**: sin ella, olvidar un argumento en la llamada deja tres opciones
que hacen lo mismo y ninguna prueba de `edicion` se entera, porque allí el
anclaje llega como parámetro. Se comprobó reintroduciendo ese olvido.

`test_edicion.py` trabaja sobre dobles de las capas que **aplican de verdad** los
cambios de atributos y de geometría, así que comprueba el resultado y no que se
haya llamado a un método: que la subunidad alcance solo a sus emisores, que la
agrupación se respete, que estirar un tramo deje la longitud exacta y arrastre lo
que cuelga sin deformarlo, y que el esquema del formulario cubra todos los campos
de las capas —si mañana se añade uno y se olvida en el formulario, la prueba lo
detecta—.

El **diámetro interior derivado** se prueba evaluando la expresión, no leyéndola:
un intérprete mínimo del subconjunto de expresión que usa la traduce a Python y
la ejecuta para las 424 tuberías del catálogo. Además se comprueba que una terna
inexistente no borre lo que hubiera, que las comillas de las pulgadas no rompan
la cadena, y que el valor por omisión se marque para **reevaluarse al editar** y
no solo al crear —si solo se aplicara al crear, cambiar de tubería no cambiaría
el diámetro—. Seis mutaciones lo confirman; una de ellas, quitarle el catálogo a
la llamada del plugin, no la cazaba nada hasta que se añadió la prueba del
eslabón entre el panel y el formulario.

Los formularios se prueban construyéndolos de verdad contra un doble que imita a
QGIS donde importa: **el contenedor nace siendo caja de grupo**, igual que desde
la 3.32. Si se quitara la llamada a `setType(Tab)`, cuatro pruebas fallan. Otras
comprueban que la pestaña de tubería y la de bomba se excluyan, que las
expresiones de visibilidad nombren tipos que existen de verdad en el modelo y que
`fid` no acabe en el formulario.

`test_topologia.py` trabaja sobre esos mismos dobles y comprueba lo que de
verdad importa de cada operación: que partir y volver a unir devuelva la
longitud exacta; que el nodo nuevo caiga sobre la línea aunque se pinche a un
lado; que partir una tubería con codo conserve el codo; que unir se niegue en un
emisor y **no lo borre**; que las copias de un lateral conserven el emisor y su
caudal y no arrastren los resultados del cálculo anterior; que cada copia parta
el portalateral cuando hace falta y se cuelgue de la salida cuando ya existe; y
que la red siga entera después de todo ello.

Cada uno de esos fallos se reintrodujo a mano para comprobar que la prueba lo
caza. Los cinco que se probaron —la abscisa mal medida al partir, el guardián
del emisor al unir, copiar los campos de resultado, una acción de la barra sin
método que la atienda y sacar todas las acciones sueltas a la barra— hacen
fallar entre una y siete pruebas.

`test_ficha_bomba.py` cubre lo que la ficha aporta: que la ida y vuelta entre
unidades no pierda nada, que «12,5» y «12.5» se lean igual, que el BEP se afine
con la parábola en vez de quedarse en el punto tabulado más alto, que el
rendimiento no se extrapole fuera de lo que trae la ficha, que el NPSH
disponible dé 10.33 m al nivel del mar y 6.79 m a 3 400, y que **la misma bomba
con la misma succión pase al nivel del mar y cavite en la sierra**. Otra prueba
comprueba que las curvas guardadas por la 0.6 se sigan abriendo, y otra que la
equivalencia de un bar salga de la misma gravedad que usa el cálculo de pérdida
de carga —cuando se escribió, `bomba.py` usaba 9.81 y `hidraulica.py` 9.80665, y
la prueba lo destapó—.

`test_agronomia.py` contrasta la evapotranspiración contra dos
implementaciones independientes —`refet` y `pyet`, que se saltan si no están
instaladas— y comprueba lo que de verdad decide un diseño: que 1 mm sea 1 L/m²,
que doblar el intervalo doble el tiempo de riego pero **no** el caudal
instantáneo, que los dos convenios de eficiencia den distinto y en la proporción
correcta, que la regla de Pizarro caiga entre el mayor y el menor de los cuatro
Kl, que la aspersión avise cuando la pluviometría pasa de la infiltración, y que
**el mes de diseño sea el de mayor necesidad neta y no el de mayor ETc**.
Cuatro fallos se reintrodujeron a mano —olvidar el Kl, cruzar las fórmulas de
lavado entre sistemas, meter el intervalo en el caudal instantáneo e ignorar la
referencia del área humedecida— y los cuatro hacen fallar alguna prueba.

El enganche de partir se prueba en `test_topologia.py` sobre un portalateral con
codo cruzado por un lateral: que enganche al cruce, al codo y a un nodo suelto
que quedó encima; que gane el más cercano al clic; que con tolerancia cero no
enganche a nada; y que partir por el punto enganchado deje el nodo **exactamente
en el cruce**, que es lo único que de verdad importa. La prueba del guardián de
los extremos hubo que rehacerla: la primera versión ponía un nodo propio junto al
arranque, pero los nodos propios ya se descartan por su id y los codos por su
índice, así que ninguno llegaba a medir la abscisa y quitar el guardián no hacía
fallar nada. Con un **cruce a tres centímetros del arranque** sí: es el único
candidato que puede caer ahí.

Los dobles de las capas llevan el campo **`fid`** y su proveedor lo trata como
lo que es en un GeoPackage: una clave primaria única. Sin eso, los dobles
dejaban pasar la clase de fallo que consiste en duplicar un elemento
arrastrando su clave —el error real era «UNIQUE constraint failed:
red_tramos.fid» al partir un tramo o repetir un lateral—. Al añadir el campo,
dieciséis pruebas empezaron a fallar de golpe.

Los **lectores de geometría** del doble —`asPoint`, `asPolyline`, `asPolygon`—
devolvían la lista de puntos fuese cual fuese el tipo. PyQGIS no: pedirle la
polilínea a un punto lanza «Point geometry cannot be converted to a polyline».
Con el doble complaciente, `edicion._puntos` —que se llama con nodos y con
tramos— pasaba las pruebas leyendo nodos como si fueran líneas, y «Ajustar
longitud» reventaba en QGIS en su primera línea útil. Al exigirle el tipo al
doble, seis pruebas fallaron con el mismo rastro que traía el usuario, y el
lector pasó a resolver los dos casos.

El **índice espacial** de los dobles guardaba cada elemento por su primer
vértice, no por su caja envolvente. Con nodos da igual, y por eso pasó
desapercibido; con líneas no: una tubería que cruza a otra puede arrancar
lejísimos del cruce, y un índice así no la encuentra nunca. Al hacerlo fiel —y
al añadir `QgsRectangle` y un `QgsFeatureRequest` que de verdad filtra por
fid, que hasta entonces eran clases vacías fabricadas al vuelo— el enganche a
cruces pasó de «funciona en las pruebas» a funcionar. Reintroducir el índice
por el primer vértice hace fallar cinco pruebas.

Los **iconos** se prueban contra el propio generador: que todos sean XML válido
—un SVG mal formado no da error, Qt lo descarta y el botón sale vacío, que es lo
que pasó al repintar dejando dos `stroke-opacity` en el mismo elemento—, que
cada uno lleve su tarjeta del color de su grupo, que ninguno conserve un color
del estilo de línea, que el color esté definido para todos, y que **los ficheros
del disco sean exactamente los que produce el script**. Volver al estilo de
línea sin querer hace fallar 94 pruebas.

Dos más vigilan el grosor: que ningún trazo pase de 1.9 px en pantalla y que
convivan un trazo fino y uno grueso con al menos un 30% de diferencia. Los
números van escritos en la prueba y **no leídos del generador**, y eso importa:
la primera versión los leía de `gen_iconos.py`, así que devolver el trazo grueso
de la 0.9.2 movía la prueba con el fallo y las dos seguían en verde.

La barra se prueba en `test_ciclo_vida.py`, contra una barra de Qt real: que no
haya claves repetidas, que **todos los iconos existan en disco**, que cada
acción tenga un método que la atienda y que el despacho no nombre acciones que
ya no están, que las agrupadas no aparezcan además sueltas, que solo una
herramienta quede hundida a la vez, y que al recargar el plugin las acciones de
la instancia anterior ya no disparen nada.

## Probar en QGIS 4

La batería corre con PyQt6 cuando está instalado, pero con dobles de QGIS; las
comprobaciones de `tests/qgis_real` corren con QGIS 3.34, que es Qt 5. Lo que
solo falla en QGIS 4 se cubre de tres maneras:

- `tests/test_qgis4_estatico.py` busca en el código lo que Qt 6 o QGIS 4
  quitaron (`exec_()`, `QVariant`, `QRegExp`, `writeAsVectorFormat`…) y los
  enumerados de Qt sin su clase que no llevan alternativa.
- `autoprueba.py` corre en el QGIS del usuario, desde *Proyecto → Autoprueba
  del plugin en este QGIS*, y da un informe con trazas para enviar. Se corre
  también en la batería, con QGIS 3.34, en `tests/qgis_real/comprobar_autoprueba.py`.
- `.github/workflows/qgis.yml` corre la autoprueba y las comprobaciones con
  las imágenes oficiales de QGIS (la última, que es la 4, y la 3.44) si la
  carpeta del plugin está en un repositorio de GitHub. Desde el entorno de
  desarrollo no se ha podido correr: no tiene acceso a esas imágenes.

## Rendimiento de la interfaz

Abrir el panel no importa ningún motor: solo comprueba con `find_spec` si el
paquete está instalado, lo que tarda menos de un milisegundo. El import de
verdad —`wntr` arrastra pandas, scipy, matplotlib y networkx— se hace la
primera vez que se pulsa *Calcular con EPANET*, con cursor de espera y un aviso
previo, porque puede tardar decenas de segundos y QGIS queda sin responder
mientras carga.

Si detecta el motor y luego lo instala o desinstala, `core.epanet` cachea el
resultado: use `limpiar_cache_motor()` o reinicie QGIS.

**Deshacer escrituras grandes.** En el búfer de edición QGIS crea un comando de
deshacer por valor, y deshacer un paso con N valores tarda del orden de N²:
4 000 valores, 2 s; los 15 000 tramos de los laterales de una red mediana con
dos campos cada uno, 70 s. Desde la 0.39.1, `Escritura.changeAttributeValues`
escribe de golpe en el proveedor, con un comando propio (`_ComandoProveedor`)
en la misma pila, todo lo que no tiene nada pendiente en el búfer: ni es un
elemento nuevo o borrado, ni tiene ese campo editado a mano. El comando guarda
los valores de antes, así que Ctrl+Z, rehacer, *Descartar ediciones* y el
enlace entre capas siguen como siempre. Medido con QGIS 3.34 y un GeoPackage de
15 000 tramos: escribir 0.5 s, deshacer 0.3 s. Lo comprueba
`tests/qgis_real/comprobar_deshacer.py`.

**Herramientas que señalan un elemento.** La red se lee de las capas una vez,
al activar la herramienta, y el clic usa esa misma (antes la leía otra vez:
unos 2 s con 15 000 tramos). El índice espacial de los tramos y el árbol de la
red se guardan mientras la herramienta está activa, en vez de rehacerse a cada
movimiento del ratón. Cambiar tuberías no mueve nada, así que tras aplicar la
red guardada se pone al día en lugar de tirarse. El resaltado de la terciaria
pide solo el camino (`extraer(..., solo_camino=True)`), y el cálculo completo
recorre lo que cuelga de la cabecera una sola vez: de 0.37 s a 0.05 s en una
terciaria de cien salidas con 15 000 emisores.

## Al recargar el plugin

`unload()` desconecta las señales del proyecto, suelta la herramienta de mapa
activa, quita la barra de herramientas y el menú, y destruye el panel. Sin ese
orden, la instancia anterior seguía respondiendo a `layersAdded` y tocaba
widgets ya destruidos:

    RuntimeError: wrapped C/C++ object of type QComboBox has been deleted

Como segunda línea de defensa, los métodos del panel comprueban con
`compat.vivo()` que sus widgets sigan existiendo antes de tocarlos.
