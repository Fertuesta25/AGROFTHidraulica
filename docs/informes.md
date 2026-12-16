# Metrado y memoria de cálculo

El metrado de materiales en Excel o CSV y la memoria de cálculo en PDF u ODT.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Metrado de materiales

*Análisis → Metrado de materiales…* pide un porcentaje de desperdicio para la
tubería y guarda un libro **.xlsx** (hoja de totales, hoja por subunidad y notas) o
un **.csv** con punto y coma y coma decimal, que es lo que Excel en español abre
sin asistente. El .xlsx se escribe sin dependencias: QGIS no trae openpyxl en
todas sus instalaciones.

Las tuberías y los elementos (emisores por modelo, válvulas por tipo y
diámetro, bombas, hidrantes, tanques) se miden o se cuentan, así que son
exactos respecto del dibujo. Desde la 0.47 entra también la **válvula de cada
subunidad**, la que la abre y la cierra en su turno: una por subunidad, del
diámetro de su portalateral, hidráulica o manual según el panel Diseño
(Portalateral ▸ Válvula de la subunidad), o ninguna. Donde ya se dibujó una
válvula a la entrada no se cuenta otra. Va marcada como estimada y pasa
también a la memoria de cálculo. Los **accesorios** son una estimación y van
marcados: tees y cruces por el número de tuberías que llegan a un nudo,
reducciones donde cambia el diámetro, codos de 45° o 90° por el ángulo del
dibujo, un conector por cada lateral que sale de un portalateral, un final de
línea por lateral y un tapón en cada extremo ciego. Desde la 0.40, además:

- la **tee reductora** cuando la derivación es menor que la línea
  («Tee reductora PVC 3" × 1"»);
- los **codos dentro de un tramo**: una matriz dibujada con varios vértices es
  un solo tramo entre dos nodos, y cada quiebre de más de 22.5° es un codo;
- las **piezas comerciales**: tubos de 6 m de PVC, rollos de polietileno (de
  100 m hasta 63 mm, de 50 m hasta 110 mm y tiras de 12 m por encima), rollos
  de 400 m del PE de riego y los rollos de fábrica de la Rivulis Hydro PC
  (600, 400, 350 y 300 m según el diámetro);
- las **uniones** entre rollos de polietileno, contadas por tramo continuo: un
  lateral de 450 m con rollos de 400 lleva una, y cien laterales de 100 m,
  ninguna. El PVC empalma por campana y no lleva pieza.

La subunidad de cada elemento sale del campo `subunidad` o, si está vacío, de su
posición en la capa de subunidades.

## Optimizar los diámetros de la red

**Análisis ▾** → *Optimizar diámetros de la red…*. Necesita la red calculada,
con sus subunidades, porque lo que exige es que a la entrada de cada una llegue
la presión que pide la revisión de subunidades, en cada turno calculado.

A diferencia del diámetro económico de *Costos y energía*, que mira cada tramo
por separado, aquí se eligen **todos los tramos a la vez**, que es lo que pide
una red ramificada: subir la matriz alivia a todas las subunidades que cuelgan
de ella, y una secundaria corta hacia una subunidad cercana puede ir más fina
que la larga.

- **Por gravedad** se busca la menor inversión en tubería con la presión como
  restricción.
- **Con bombeo**, el menor costo anual entre tubería (con el factor de
  recuperación de capital) y energía: un metro menos de carga en un turno
  ahorra ρ·g·Q·horas/η al año. La energía se da como cambio respecto de la ADT
  actual.

Es el método de Labye en versión discreta: se parte del menor diámetro que
cumple la velocidad y se sube, de un diámetro comercial en uno, el tramo que
más arregla o ahorra por cada sol invertido; luego se baja lo que se pueda sin
perder nada. Cada tramo se queda en su material y clase. Sin precios en el
catálogo se minimiza el material (D²·L) y, con bombeo, sin pedir más carga a la
bomba que ahora. Por defecto entran la matriz, las secundarias y la impulsión;
los portalaterales se pueden incluir, pero es mejor redimensionarlos con
*Redimensionar terciaria*, que mira la tolerancia de la subunidad.

El diálogo enseña la inversión antes y después, la presión que sobra en la
entrada más exigente (o el cambio de ADT con bombeo) y los tramos que cambian.
*Aplicar a la red* los escribe en un solo Ctrl+Z; luego hay que volver a
calcular la red y la ADT.

## Memoria de cálculo

*Análisis → Memoria de cálculo…* escribe en **PDF**, **ODT** (Word y
LibreOffice lo abren y dejan editar) o **HTML** todo lo que el plugin sabe de la
red: criterios de diseño, diseño agronómico, descripción de la red y de los
emisores, resultados hidráulicos con las tuberías de conducción y los nodos más
desfavorables, turnos, ADT y potencia, presión nominal, golpe de ariete,
metrado y observaciones. Cada sección aparece solo si hay con qué llenarla. El
título y el responsable salen de *Proyecto → Propiedades → Metadatos*.

Desde la 0.80.0 lleva también lo que se fue añadiendo al plugin:

- en los criterios, la presión que se exige a los autocompensantes (la mínima
  de su rango más el margen), si las consignas de las reguladoras se reajustan
  y la protección antiariete con su presión mínima admitida;
- **Cabezal de riego**: la pérdida de cada equipo limpio y sucio al caudal de
  diseño, lo que cuesta cada metro al año y la batería de filtros de arena;
- **Bomba con variador de velocidad**, si se analizó después del último
  cálculo;
- en el golpe de ariete, el **transitorio simulado** (si se corrió *Simular el
  ariete*): el resumen turno por turno, el peor caso con su envolvente y el
  calderín que resultó.

El variador y el transitorio se borran al volver a calcular, porque eran de la
red anterior: la memoria no mezcla resultados de dos cálculos.

**Mantenerla al día.** El plugin recuerda dónde se guardó la memoria (la ruta
viaja con el proyecto). Si después se vuelve a calcular, Mensajes lo dice una
vez, el tablero de Estado la marca como «de antes del último cálculo» y
*Análisis → Actualizar la memoria* (también en la pestaña Informes) la
reescribe en el mismo archivo sin preguntar. No se reescribe sola: si la abrió
en Word y la retocó, se perderían los cambios.

## Costos y energía

**Análisis ▾** → *Costos y energía…*, o la pestaña **Costos** del panel
Resultados. Necesita la red calculada. Con la ADT calculada pone también la
energía total, y con turnos calculados cada turno cuenta sus horas.

**Los datos.** En *Parámetros del proyecto* → *Costos y energía* van la moneda,
la tarifa eléctrica, las horas de riego al día, los días al año, la tasa de
interés y la vida útil. El precio por metro de cada tubería se carga en
*Costos de tubería…*: el catálogo de norma llega sin precios. Se teclean o se
pegan dos columnas de la lista del proveedor, diámetro y precio, sobre el
material y la clase que se ven. Los precios se guardan en el catálogo del
proyecto y los usan también el metrado y la memoria.

**Lo que da:**

- La inversión en tubería y en emisores.
- La energía al año (kWh y costo), con la potencia del motor de la ADT.
- El costo anual equivalente, CRF·inversión + energía, con
  CRF = i(1+i)^n/((1+i)^n − 1).
- El valor presente de la energía de toda la vida útil.

**Diámetro económico.** Para cada tramo de la conducción (matriz, secundaria e
impulsión) se busca, en su mismo material y clase, el diámetro que hace mínimo

    costo anual = CRF · precio · L  +  tarifa · ρ·g·Q·hf(D) / (η_bomba·η_motor) · horas

sin pasar de la velocidad máxima.

La energía se cuenta **solo cuando el tramo está en la ruta crítica**, la que
fija la ADT, y en cada turno con su caudal y sus horas. La pérdida de una rama
que no es crítica no sube la carga de la bomba: la absorbe la presión que sobra
en esa rama. Esos tramos se listan pero no se proponen para cambiar, porque
achicarlos podría volverlos críticos. Tampoco se propone un cambio que ahorre
menos del 2 % del costo anual del tramo.

*Aplicar los económicos* pone esos diámetros en la capa de tramos (Ctrl+Z lo
deshace). Después hay que volver a calcular la red y la ADT, porque las
pérdidas cambian.

Si la red no tiene bombeo, la energía no cuesta y el diámetro económico no
aplica: solo se da la inversión. Ahí lo que limita los diámetros es la presión,
y se diseña con el criterio de la subunidad y el portalateral telescópico.

## Plano del proyecto

**Análisis ▾** → *Plano del proyecto…*, o el botón de la pestaña Informes.
Se pregunta el nombre del proyecto, el proyectista, el papel (A4 a A0
apaisado), el número de lámina y si lleva perfil. El plano queda como una
composición de impresión en el Administrador de composiciones del proyecto y
se abre en el diseñador de QGIS, para retocarlo y exportarlo a PDF como
cualquier otra. Hacerlo de nuevo con el mismo nombre la reemplaza.

La lámina lleva:

- la **planta** de la red, a la escala normalizada más grande en que cabe
  entera (1:500, 1:1000, 1:2500…);
- la **leyenda** con las capas de la red, las subunidades y, si están, las
  ventosas y las reguladoras;
- el **cuadro de tuberías**: longitud por material, clase, diámetro y uso;
- el **norte**, que gira con el mapa, y la **escala gráfica**, con segmentos
  redondos que caben en su sitio;
- el **cajetín**: proyecto, contenido, proyectista, fecha, escala y lámina;
- si la red está calculada y se pide, el **perfil longitudinal** desde la
  fuente hasta el nodo crítico de la ADT, con el terreno del MDE y la línea
  piezométrica. La imagen del perfil se guarda junto al proyecto;
- si hay diseño agronómico aceptado y se marca, el **cuadro de diseño
  agronómico** en una columna entre el mapa y la leyenda: proyecto y cultivo,
  necesidades de agua, suelo, características agronómicas, operación y emisor
  seleccionado, con la letra que le deja caber en la altura del mapa (de 5 a
  7.5 puntos). El papel automático cuenta con esa columna y, si el cuadro no
  cabe con letra de 5 puntos, pasa a la hoja siguiente. Con un papel elegido a
  mano y muy chico el cuadro puede pasar del borde del mapa;
- si hay turnos repartidos y se marca, el **cuadro de programación de riego**:
  por turno (I, II, III…), sus subunidades con el área y el caudal de cada
  válvula, el área y el caudal del turno, la velocidad de aplicación
  (m³/h·ha), el cultivo, el emisor (nombre, caudal y presión nominal del
  catálogo), el volumen de riego (m³/ha·día y m³/día; «por riego» si el ciclo
  es de varios días) y el tiempo de riego, con la fila del total del
  proyecto;
- si la red está calculada y se marca, el **cuadro de diseño hidráulico**: por
  subunidad, su turno y su área, la longitud del lateral más largo y del
  portalateral, el factor F de Christiansen de cada uno (salidas iguales, la
  primera a media separación; m = 1.75 con Darcy-Weisbach y 1.852 con
  Hazen-Williams), el caudal y la pérdida de carga del lateral más
  desfavorable y del portalateral, el caudal medio del emisor, la presión
  mínima, la variación de presión admisible y las presiones a la entrada del
  lateral más desfavorable y en la válvula. Los valores son los de la revisión
  de subunidades de la red calculada (con turnos, la de la composición de los
  turnos).

Con **Cuadros compactos** (marcada por omisión) la programación lleva un
renglón por turno, con las subunidades como «S01 a S08», y el cultivo y el
emisor en una línea debajo; el diseño hidráulico deja en una línea «Comunes a
todas» lo que es igual en todas las subunidades y en el cuadro solo lo que
cambia, en dos columnas si pasa de diez filas. Con **Plano pequeño de turnos**,
a la derecha de los cuadros va un plano de las subunidades con el color de su
turno y la matriz en gris, con la leyenda de cada turno.

**Membrete académico.** En lugar del cajetín simple, un membrete como el de las
láminas de curso: logo, institución, escuela, programa y proyecto; curso,
docente y título del plano; integrantes, fecha, escala y lámina. Los datos se
guardan en el proyecto (hay que guardarlo con Ctrl+S) y vuelven la próxima vez.
La leyenda se acorta para dejarle sitio. Bajo la escala gráfica va el sistema
de referencia del proyecto.

Los dos cuadros van en una franja bajo el mapa (y sobre el perfil) cuando
caben con letra de 5.5 a 7 puntos sin quitarle al mapa más de un tercio de su
altura, apilados o uno junto al otro. Si no caben, van en una hoja más de la
misma composición, con su título y su cajetín; la programación se corta entre
turnos y el diseño entre filas, y si hace falta se añaden más hojas. Con la
lámina «1 de 1» las hojas pasan a numerarse «1 de 2», «2 de 2».

La composición se probó contra QGIS 3.34 real: se arma, la escala es la
esperada, se exporta y al rehacerla no se duplica.


## Exportar el .INP de EPANET

**Salidas ▸ Exportar .INP** pregunta qué parte de la red va al archivo:

- **Red completa**, con cada lateral y cada emisor: lo mismo que calcula el
  plugin.
- **Hasta los portalaterales**: matriz, válvulas y portalaterales (las
  terciarias). Cada lateral se quita y su caudal queda como consumo en el nodo
  del portalateral donde arranca.
- **Solo la matriz**: matriz y válvulas. Cada subunidad se quita entera y su
  caudal queda como consumo en la salida de su válvula, que conserva su
  consigna.

El caudal que se concentra es el que entrega cada emisor en el cálculo, si la
red está calculada y no cambió desde entonces (casilla «Consumos con el caudal
calculado»); si no, el nominal del emisor. Son demandas fijas: con un gotero
que no compensa, EPANET ya no ve cómo baja el caudal cuando baja la presión.
Con autocompensantes la matriz da las mismas presiones que la red completa.

Con turnos repartidos se puede exportar **un turno**: el archivo lleva solo
las unidades que riegan en él (y las de otros fundos que riegan a la misma
hora), como en el cálculo por turnos. Así la red de la uva de 48 ha, de unos
5 500 nodos, se revisa en EPANET con la matriz sola y las ocho válvulas del
turno.

**Todos los turnos en un archivo (período extendido).** EPANET no sabe de
turnos: calcula con las demandas que trae el archivo. Con esta opción el .INP
lleva un patrón por turno, que vale 1 mientras riega y 0 el resto de la
jornada, y cada consumo lleva el de su turno. La simulación empieza a la hora
de inicio de la programación (`Start ClockTime`) y dura hasta que termina el
último turno. En EPANET se elige la hora en la barra de tiempo y se ve la red
de ese turno; la curva de presión de un nudo muestra los escalones del día.

- El paso del patrón es el mayor que cae justo en todos los cambios de turno,
  redondeados al minuto: en la uva, 3:21, un paso por turno. Con tanques, el
  paso hidráulico baja a 15 minutos o menos.
- Un nodo que junta caudal de dos turnos (dos subunidades que comparten
  hidrante, al exportar solo la matriz) lleva una demanda por turno en
  `[DEMANDS]`, cada una con su patrón.
- Los goteros que no compensan, con el modelo de emisor, van en
  `[EMITTERS]`, que no admite patrón: su subunidad se abre y se cierra con
  `[CONTROLS]` sobre el tramo por el que le llega el agua (una reductora vuelve
  a su consigna al abrir). Mientras está cerrada, EPANET avisa de nudos
  desconectados.

El nombre que se propone dice lo exportado: `red_matriz_T3.inp`,
`red_matriz_turnos.inp`.
