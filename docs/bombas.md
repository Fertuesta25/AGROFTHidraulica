# Bombas

Curvas H-Q, ficha técnica, NPSH y el catálogo de electrobombas Pedrollo serie F.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Bombas

Una bomba es **un tramo**, no un nodo — igual que en EPANET. Va del punto del que
aspira (pozo, cisterna o reservorio, de carga fija) al punto del que arranca la
red, y por eso se dibuja con dos clics. Cada elemento tiene su icono: triángulo
azul el reservorio, pentágono azul oscuro la succión, línea magenta gruesa la
bomba.

**La curva** se define en el panel Diseño al elegir la herramienta Bomba, de las tres formas que
admite EPANET —o tecleando la ficha del fabricante, más abajo—:

| Forma | Cuándo | Qué hace |
|---|---|---|
| Un punto | aún no hay bomba elegida | Cierre a 1.33·H y caudal máximo a 2·Q, la regla de EPANET |
| Tres puntos | catálogo resumido | Ajusta H = h0 − b·Q^c con el algoritmo del motor (`powercurve`) |
| Varios puntos | curva del fabricante | Interpola linealmente entre ellos, como EPANET |

### La ficha técnica

*Curva desde ficha técnica…*, en el panel Diseño con la herramienta Bomba y
también en el menú **Proyecto** de la barra, abre una tabla donde la ficha del fabricante se teclea o se pega tal
como viene, con una fila por punto y cuatro columnas: caudal, altura,
rendimiento y NPSH requerido.

**Las unidades son las de la ficha.** El caudal en L/s, m³/h, L/min, L/h, gpm o
m³/s, y la altura en m, bar, kPa, psi o pies. Al cambiar de unidad la tabla se
reescribe con los valores convertidos, no con los mismos números: pasar de m³/h
a L/s sin convertir dejaría una bomba 3 600 veces más pequeña. Se aceptan la
coma y el punto decimal, porque de dónde se copia la tabla no lo decide el
plugin.

**Pegar la ficha** lee tabuladores (Excel), punto y coma (CSV) o espacios (un
PDF), descarta la fila de cabecera si la hay y rellena la tabla.

**El gráfico se redibuja mientras se escribe**, y es ahí donde se ve un punto
mal tecleado: aparece como un diente en una curva que debería ser suave. Son
tres paneles apilados que comparten el eje de caudal —altura, rendimiento y
NPSH— y no un gráfico con dos escalas verticales: con dos ejes, el punto donde
dos curvas parecen cortarse depende de dónde se decidió empezar cada escala, y
no significa nada. El tercer panel gana algo más, porque el NPSH requerido y el
disponible se miden los dos en metros: comparten escala de verdad y el margen
contra la cavitación se lee como la distancia entre las dos líneas.

**El punto de mejor eficiencia (BEP)** se marca sobre la curva de rendimiento,
con la franja del 70–120% de su caudal sombreada. Fuera de esa franja la
recirculación interna hace vibrar el rodete: se acorta la vida del sello y de
los rodamientos, y sube el consumo por metro cúbico. El BEP no es el punto
tabulado más alto: la ficha da el rendimiento cada pocos m³/h y el máximo real
cae casi siempre entre dos de ellos, así que se ajusta una parábola por los tres
puntos alrededor del mayor —lo mismo que se hace a mano sobre el gráfico del
catálogo—.

**El NPSH disponible** lo calcula el plugin con la altitud, la temperatura del
agua, la altura del eje sobre el nivel del agua y la pérdida en la succión:

    NPSHd = h_atm − h_v − z_s − hf_s

La altitud y la temperatura son las dos correcciones que más se olvidan, y las
dos son locales. La presión atmosférica se saca de la atmósfera estándar
—10.33 m al nivel del mar, 9.16 m a 1 000 m, 6.79 m a 3 400 m— y la presión de
vapor, de la fórmula de Tetens, que es la misma que aparece en el cálculo de la
ETo de la FAO-56, de modo que un proyectista de riego puede comprobarla. Una
bomba elegida con las tablas al nivel del mar cavita en la sierra sin que la
ficha tenga la culpa. El veredicto distingue tres casos: **cavita** si el
disponible no llega al requerido; **margen justo** si sobra menos de 0.5 m o del
30% del requerido —el NPSHr de catálogo corresponde a una caída del 3% de la
altura, así que ahí la bomba ya está cavitando un poco—; y **correcto** por
encima de eso.

### La línea de succión y el NPSH en cada turno

Desde la 0.28 la succión se describe como lo que es, un tubo con sus
accesorios, en **Parámetros del proyecto → Succión y NPSH**: diámetro interior,
longitud, material, válvula de pie con canastilla (K 2.5), codos de 90°
(K 0.9 cada uno), reducción excéntrica (K 0.2), válvula de compuerta (K 0.2),
altura del eje sobre el agua (negativa si la bomba está ahogada) y
temperatura del agua. La altitud se toma de la cota de la fuente. La pérdida
queda como función del caudal:

    hf_s(Q) = J(Q)·L + ΣK · v²/2g

con la fórmula de pérdida del proyecto (Hazen-Williams o Darcy-Weisbach). Si
prefiere teclearla como antes, elija *Pérdida tecleada a mano*.

Con eso, **Calcular ADT**:

- pone en la ADT la pérdida en la succión con el caudal de cada turno, no un
  número fijo;
- calcula el NPSH disponible en el **punto de funcionamiento de la bomba en
  cada turno** y lo compara con el requerido de su curva. La bomba no cavita en
  el punto de diseño: cavita en el turno más holgado, donde da más caudal del
  previsto y la succión pierde más. Manda el punto de menos margen;
- avisa si la succión pasa de 1.5 m/s o si el eje está a más de 6 m sobre el
  agua, que es lo que una centrífuga aspira en la práctica.

En el panel Resultados, pestaña Bomba, el gráfico lleva además las curvas de
NPSH disponible y requerido, y debajo el margen en el punto más justo. La
memoria de cálculo tiene su sección *Succión y NPSH*, y la ventana de la ficha
técnica arranca con la altura del eje, la temperatura y la pérdida de la
succión del proyecto.

Las curvas Pedrollo del catálogo no traen el NPSH requerido (ver más abajo): con
ellas se da el NPSH disponible y se pide copiar el requerido de la ficha.

**El catálogo de bombas** guarda la ficha con su marca y modelo en el perfil de
QGIS, no en el proyecto, así que la bomba tecleada hoy está disponible en el
proyecto de la semana que viene. Se elige del desplegable y se carga con un
clic.

Con variador de frecuencia, el rendimiento se consulta en los puntos homólogos
—los de igual Q/n— y el NPSHr escala con n², que son las hipótesis habituales de
las leyes de semejanza. Dejan de valer para reducciones fuertes de velocidad,
donde el rendimiento real cae.

Debajo del formulario se ve en todo momento el cierre, el caudal máximo y la
ecuación ajustada. Una curva que no baja, o dos puntos con el mismo caudal, se
rechazan antes de dibujar nada.

La **velocidad** (variador de frecuencia) escala la curva por semejanza: la
altura con n² y el caudal con n. El campo **nivel dinámico** es la profundidad
del agua bajo el terreno en el punto de succión, y se guarda como carga fija de
ese nodo.

En el **.INP** la bomba sale en `[PUMPS]` con `HEAD`, su curva en `[CURVES]` y la
eficiencia en `[ENERGY]`. El solver interno la resuelve también: en vez de
restar pérdida, suma la altura de la curva, y guarda esa ganancia en `hf` con
signo negativo, igual que la reporta EPANET.

**Punto de funcionamiento.** La pestaña *Bomba* del panel Resultados separa la altura estática —desnivel,
presión de operación, margen— de las pérdidas, que crecen con Q². Con eso traza
la curva resistente del sistema, la cruza con la de la bomba y dice qué caudal y
qué altura va a dar de verdad la bomba instalada, que casi nunca es el punto de
diseño. Si se aparta más de un 10 %, avisa de si la bomba queda holgada
—trabajando a la derecha de su óptimo, con más consumo y riesgo de cavitación—
o corta. La curva y el sistema se dibujan en caracteres, para verlo de un
vistazo:

```
   62.8 m ┤
         │*************
         │             *****
         │                  ****  ..
         │                     ...**
         │                 ....     ***
         │       ......                   **
    0.0 m ┤                                           ***
         └──────────────────────────────────────────────
          0                                    40.0 L/s
          *  bomba      .  sistema
```

La referencia de todo esto es el propio EPANET: diez pruebas contrastan el
solver interno contra el motor real sobre una red con bomba, con las tres formas
de curva y con variador. Coinciden hasta el milímetro; así se cazó un despiste
en las leyes de semejanza que solo aparecía con velocidad distinta de la
nominal.

### Presión exigida a los emisores autocompensantes

La ADT lleva la presión de operación del emisor más desfavorable. En un emisor
**autocompensante** no es su nominal: entrega su caudal en todo el rango de
compensación, así que se le exige el **mínimo del rango más un margen**
(*Margen sobre la compensación*, en los parámetros del proyecto, 2 m por
omisión), sin pasar de la nominal. Un gotero que regula de 7 a 40 m con
nominal de 15 m pide 9 m. Lo mismo vale para el margen de presión de cada turno
y para elegir el turno crítico. Si un emisor tiene escrita a mano otra presión
requerida (campo `p_req` distinta de la nominal), manda esa. Los emisores que
no compensan siguen pidiendo su nominal.

El punto crítico se elige por la presión del **emisor más desfavorable** que
representa cada nodo: en un lateral equivalente, el nodo es la entrada del
lateral y lo que se pierde hasta su peor emisor entra en la ADT como *Pérdida
dentro del lateral*. Lo que rebaja una **reductora** (PRV) en la ruta al punto
crítico no cuenta: es presión que sobra y se quita a propósito, y si faltara la
válvula se abriría; la ADT ya no depende de la consigna.

### Selección de bomba por turnos

Después de la ADT, el panel propone las electrobombas del catálogo Pedrollo
serie F que sirven. Cada modelo se cruza con la curva resistente de **cada**
turno (o de la red entera, si no hay turnos), y se queda solo si:

- en el turno más justo da al menos el caudal de diseño, con un 3 % de
  tolerancia, que es lo que se pierde al leer una curva de catálogo;
- en el turno más holgado no se pasa más de un 30 %, porque una bomba que casi
  siempre trabaja lejos de su punto óptimo gasta más y cavita antes;
- su motor aguanta todos esos puntos, comprobado con el rendimiento máximo de
  la ficha.

Se ordenan por potencia del motor, que es lo que se paga dos veces: al
comprarla y en la factura de luz. A igual potencia, primero la que queda más
cerca del caudal justo. Para cada una se ve el caudal que daría en el turno más
justo y lo que le sobra en el más holgado. Si ninguna cumple, el panel lo dice
y sugiere las salidas habituales: dos bombas en paralelo, un variador o
repartir los turnos de forma más pareja. El NPSH y el rendimiento en el punto
de trabajo hay que comprobarlos en la ficha del modelo elegido.

### Variador de velocidad

**Análisis → Bomba con variador de velocidad…**, con la red calculada (por
turnos, si los hay) y la bomba dibujada con su curva. Para cada turno compara:

- **a velocidad fija**: la bomba da la altura de su curva con el caudal del
  turno (la que salió en el cálculo) y lo que sobra lo quitan las reductoras de
  las subunidades;
- **con variador**: la velocidad justa para dar la ADT del turno, por las leyes
  de semejanza (H = n²·H(Q/n), rendimiento de la curva en Q/n), sin bajar de
  36 Hz (60 por ciento de la velocidad), con un 3 por ciento de pérdida en el
  propio variador.

Con las horas que riega cada turno al año (duración del turno por los días de
riego, entre los días del ciclo) da los kWh de cada caso, el ahorro en energía y
en dinero con la tarifa del proyecto y, si se teclea el costo del variador, en
cuántos años se paga. Avisa cuando en un turno ni a velocidad plena llega (falta
bomba, no sobra) y cuando el variador llega a su mínimo y aún sobra (la bomba es
grande para ese turno). Sin curva de rendimiento en la ficha supone el
rendimiento del proyecto en todos los puntos, y lo dice. El informe va a la
pestaña Costos.

**Escenario con variador: rpm, Hz y presiones por turno.** El botón de ese
nombre en Cálculo ▸ Bomba (o en el menú de Cálculo) pone lado a lado la bomba a
velocidad fija y con variador en cada turno, sin tocar el cálculo del proyecto
(trabaja sobre copias de los turnos calculados):

- *lo que se programa en el variador*: caudal y ADT del turno, giro en por
  ciento, **rpm** (las de la ficha, o las del nombre de la bomba, por el giro) y
  **Hz** (la frecuencia de la red, 60 o 50 Hz en la herramienta Bomba, por el
  giro), la altura que da la bomba y la potencia al eje en los dos casos;
- *las presiones de trabajo*: a la salida de la bomba, la máxima de la red, la
  mínima en los emisores y cuántos tramos trabajan por encima de la clase de su
  tubería, a velocidad fija y con variador.

Sirve para ver si el variador saca a la conducción de la sobrepresión en marcha
y qué consigna lleva cada turno. El informe va a Verificaciones.

**Calcular con el variador.** Lo de arriba es un informe de energía; para que el
cálculo de los turnos se haga con el variador, marque **Con variador de
frecuencia** en Cálculo ▸ Bomba (la misma casilla está en el panel con la
herramienta Bomba activa) y vuelva a calcular los turnos. Cada turno se resuelve
a la velocidad que da justo su ADT: las presiones, la línea de cargas, el
informe de la bomba y el golpe de ariete salen con esa velocidad. Ojo con el
ariete: un corte de luz apaga también el variador y la bomba se para igual que
sin él; lo que el variador evita son los golpes de las paradas y arranques
normales, con sus rampas.

### Curvas de otros fabricantes

**Análisis → Importar curvas de bombas (CSV)…** lee un CSV con una fila por
punto de la curva: `modelo`, `q_ls` (L/s) y `h_m` (m), y si las hay
`eficiencia` (en por ciento o en fracción), `kw` (motor) y `marca`. El
separador puede ser punto y coma (con coma decimal), coma o tabulador, y los
nombres de columna admiten variantes («Caudal (L/s)», «Altura (m)»…). Las
curvas van al catálogo de bombas del usuario (el mismo de *Ficha de la bomba*,
que se guarda fuera del proyecto) y entran en la selección de bombas de la ADT
y en *Elegir e insertar bomba*, junto a las Pedrollo; si un modelo tiene el
mismo nombre que uno de fábrica, manda el suyo. Las filas que no sirven se
saltan con un aviso.

### Elegir la bomba e insertarla en la red

Desde la 0.58.0, **Calcular ▾** → *Elegir e insertar bomba…* lleva la bomba de
la ADT a la red, para volver a calcular con EPANET con ella puesta. La ventana
lista:

- las bombas del catálogo que sirven (las mismas de la selección de arriba);
- una bomba **a medida** por el punto de diseño, con la regla de EPANET para una
  curva de un punto (cierre a 1.33 veces la altura, caudal máximo al doble):
  sirve para ver las presiones antes de tener el modelo;
- la curva del panel Diseño, si hay una.

De cada una se ve el caudal y la altura en su punto de funcionamiento con la
curva de la red, y cuánto se aparta del caudal de diseño.

**Dónde va.** Entre la fuente y la primera tubería: los primeros 2 m de la
tubería que sale de la fuente pasan a ser la bomba (BB1) y la tubería conserva
su nombre. Si la red ya tiene una bomba pegada a la fuente, se le cambia la
curva en vez de poner otra. Si hay varias fuentes o de la fuente salen varias
tuberías, el plugin no adivina: lo dice, y la bomba se dibuja a mano.

**El cabezal en la red.** Marcado por omisión, justo después de la bomba va el
cabezal como una **válvula de propósito general (GPV)** de 1 m (CAB1), con su
curva de pérdida contra el caudal: filtros sucios, fertirriego, válvulas,
medidor y la succión, hasta 1.6 veces el caudal de diseño. Sin ella EPANET no
sabe que hay filtros y las presiones salen tan altas como la pérdida del
cabezal. Con ella, la ADT ya no suma el cabezal ni la succión aparte (van
dentro de la pérdida en la red, y lo dice), así que la ADT es la misma con el
cabezal en la red o fuera. Los equipos con pérdida fija pierden lo mismo a
cualquier caudal; en la curva suben de 0 a ese valor en el primer cuarto del
caudal de diseño, que es lo único que admite una curva que empieza en cero.

**Y se calcula.** Con *Calcular con EPANET al insertarla* (marcado), corre el
cálculo con la bomba y, al terminar, la ADT, que ahora dice dónde trabaja la
bomba puesta. Ctrl+Z deshace la inserción.

En la pestaña *Bomba* del panel Resultados, **Usar esta bomba** hace lo mismo
con la bomba elegida de la lista: si no hay ninguna bomba en el mapa, la
inserta con el cabezal; si hay una, le cambia la curva. En los dos casos vuelve
a calcular con EPANET y rehace la ADT.

**Rendimiento en el .INP.** Hasta la 0.57 el rendimiento de cada bomba se
escribía en [ENERGY] como un número, y EPANET pide ahí el nombre de una curva:
rechazaba el archivo entero con «Error 206». Ahora va como curva de
rendimiento (la de la ficha si la trae, escalada a su máximo; si no, una
constante). Solo afecta al informe de energía de EPANET, no a las presiones.

### El cabezal de riego

En *Parámetros del proyecto* → Cabezal, cada equipo del cabezal
(filtro de arena, de malla o anillas, hidrociclón, válvulas, medidor) lleva:

- la **pérdida limpio**, tal como la da la ficha;
- **a qué caudal**: con un caudal, la pérdida crece con su cuadrado, que es
  como se comporta un filtro o una válvula, y cada turno ve la suya; en
  «cualquiera» se toma fija;
- **hasta lavar**: lo que se deja ensuciar antes del retrolavado, la
  diferencial a la que salta el presostato (3 a 5 m en arena, 2 a 4 m en
  malla y anillas).

**Por gravedad.** Si la fuente está más alta que el punto crítico, la ADT dice si
el agua llega sin bomba: si sale cero o negativa, la gravedad basta y sobra eso
(con el cabezal sucio y el margen ya contados). Si sale positiva, eso es lo que
falta, y se compara con lo que se pierde en la red hasta el punto crítico: si
falta menos que esas pérdidas, tuberías más grandes en la ruta crítica bastarían
(Optimizar diámetros sin la bomba). Si falta más pero menos que lo que suman el
cabezal sucio, las pérdidas de la red y el margen, lo dice: con filtros de menos
pérdida y un margen menor podría llegar muy justo, y lo seguro es una bomba
pequeña de esa altura. Si falta más que todo eso, hace falta bomba, la fuente
más arriba o una presión de operación menor.

La ADT se calcula con los filtros **sucios**, porque es así como trabaja la
bomba justo antes de cada lavado. Con el cabezal recién lavado la bomba ve esa
carga de menos y da más caudal que el de diseño; el plugin lo dice, porque es
en ese punto donde hay que mirar el NPSH.

El fertirriego se conecta de tres maneras: **pérdida fija** en metros,
**venturi en la línea**, que necesita perder una fracción de la presión de
entrada para succionar (20 a 35 % según el modelo; si deja pasar
P·(1 − f), pierde P_salida·f/(1 − f)), o **bomba inyectora**, que no pierde
nada en la línea.

Los valores por defecto (arena 2 + 3 m, malla 1 + 2 m, fertirriego 2 m,
válvulas 2 m y medidor 1 m) dan la misma ADT que las versiones anteriores.

**La válvula del cabezal en la red, siempre al día.** *Insertar bomba* pone el
cabezal en la red como una válvula de propósito general (GPV) con la curva de
pérdida de los equipos de ese momento. Antes, si después se cambiaban los
equipos en el panel, la red seguía con la curva vieja. Ahora, antes de cada
cálculo, el plugin rehace la curva con el cabezal del panel (sucio, con la
succión) al mismo caudal de diseño; si difiere en más de 0.3 m la escribe en el
tramo y lo dice en Mensajes con el valor de antes y el de ahora.

**Revisar el cabezal…** (Análisis, o el botón en la pestaña Costos) muestra al
caudal de diseño, el del turno que más lleva:

- lo que pierde cada equipo limpio y sucio, y la succión;
- cuánto cuesta cada metro de pérdida al año: ρ·g·Q·1 m / η por las horas de
  bombeo de los turnos (con el ciclo y los días de riego al año), y lo que
  cuesta cada equipo;
- consejos: el fertirriego fijo o con venturi frente a una bomba inyectora, lavar
  con menos diferencial, los equipos sin caudal de referencia (su pérdida no
  cambia con el caudal) y si la válvula de la red no coincide con el panel;
- la **batería de filtros de arena** que pide el caudal: para cada diámetro
  corriente (20 a 48″), el menor número de tanques, al menos dos para poder
  retrolavar uno con el agua de los otros, con una velocidad de filtración de
  60 m/h como máximo (con agua muy cargada conviene 40 a 50 m/h). La pérdida de
  la batería elegida sale de la ficha del fabricante: póngala en el filtro de
  arena con su caudal de referencia.

## Catálogo Hidrostal ISO 2858 (eje libre)

Del catálogo «Bomba centrífuga ISO 2858», versión C, de Hidrostal, a 60 Hz: 25
modelos (32-125 a 200-400) con todos sus impulsores a sus dos velocidades, en
las dos ejecuciones que trae el catálogo:

- **caja de fierro fundido con recubrimiento cerámico** (la estándar), por
  ejemplo «Hidrostal 65-200 Ø224 3540 rpm»;
- **caja de acero inoxidable o bronce sin recubrimiento**, con « inox» al final
  del nombre. Sus curvas son otras y rinden menos.

Son 406 curvas, con la marca «Hidrostal» para verlas juntas en el catálogo.

**De dónde salen los números.** El catálogo no tabula las curvas: solo las
dibuja. Pero el PDF es vectorial, así que se tomaron las coordenadas de los
trazos del propio archivo y se pasaron a L/s y m con las marcas numeradas de
cada eje; no hay lectura a ojo ni de píxeles. Se comprobó superponiendo los
puntos a las páginas, y con las leyes de semejanza entre las dos velocidades
de cada impulsor.

- La curva H-Q va con 12 puntos de cierre a final de curva.
- El **rendimiento** son los cruces de la curva con las isolíneas del gráfico,
  con el valor de cada isolínea. Parte de los rótulos están dibujados como
  trazos y se leyeron con OCR; un rótulo mal leído rompería la forma de colina
  de η(Q), así que esos puntos se descartan. El máximo guardado es el de la
  isolínea más alta que corta la curva: el verdadero queda algo por encima.
  Ojo: en algunos gráficos (65-160, por ejemplo) las isolíneas de los
  impulsores pequeños llegan más alto que el «%» impreso junto al grande; se
  respeta lo que dibuja el gráfico.
- El **NPSH requerido** es la única curva de NPSH de cada gráfico y se aplica a
  todos sus impulsores. Falta en el 200-400 (el gráfico no la trae) y en el
  80-250 a 1155 rpm (su eje está dibujado sin texto).
- No llevan motor (`potencia_kw` = 0). La selección por ADT las ordena por la
  potencia al eje del peor turno más un 10 %, y el motor lo elige usted.

Contraste siempre con la ficha vigente de Hidrostal antes de firmar.

## Catálogo de electrobombas Pedrollo

El plugin trae las **63 curvas de la serie F de Pedrollo** —centrífugas
normalizadas EN 733, monobloque, 60 Hz, 3450 min⁻¹— en seis cuerpos: F 32, F 40,
F 50, F 65, F 80 y F 100. Se eligen en *Curva de la bomba desde ficha técnica*,
en el desplegable de catálogo, que ahora va en dos secciones —**Mis bombas** y
**Con el plugin**— y con una casilla para filtrar escribiendo: `F 50/250`,
`5.5 kW`, `65 30 kw`. El filtro busca por palabras sueltas en el nombre y en la
ficha, así que no hace falta que vayan seguidas.

De cada modelo se guarda la curva H-Q punto a punto tal como la imprime el
fabricante, la potencia del motor (kW y HP), el diámetro de las bocas y, para
las seis que la tienen, la existencia de versión monofásica 220 V.

Las de fábrica **no se escriben en su archivo de bombas**: se añaden desde el
código en cada arranque. Si se copiaran, una corrección de la transcripción no
llegaría nunca a quien ya las tuviera guardadas, porque su archivo ganaría
siempre. Sus bombas mandan sobre las de fábrica del mismo nombre: quien teclee su
propia F 32/160C —de 50 Hz, por ejemplo— verá la suya.

### Lo que no trae, y por qué

Pedrollo publica el **rendimiento y el NPSH requerido solo como gráficos**:
curvas de isorrendimiento dibujadas sobre la H-Q y una curva de NPSH sin
tabular. Leer puntos de un gráfico con una regla y meterlos aquí daría números
que parecen medidos y no lo son, así que no se hace. Para el NPSH hay que ir a
la ficha del fabricante y teclearlo en la ventana.

Lo que sí va impreso como número es el **rendimiento máximo de cada familia**
(«η = 62 %»), y con él se hace una comprobación de un solo sentido: la potencia
que pide el punto de trabajo calculada con el mejor rendimiento posible es una
cota **inferior** de la real, así que si ni siquiera así cabe en el motor, seguro
que no cabe. Sale al calcular la ADT.

Esa comprobación lleva un margen del 10 %, y no es un margen de seguridad sino
la precisión de los datos: el rendimiento viene con dos cifras (±0.7 %) y la
altura redondeada a media unidad (hasta ±1.6 % en las bombas pequeñas). Sin él
saltaba en la F 40/125B, cuyo punto medio pide un 69.74 % teniendo la familia un
máximo impreso del 69 %. No es un error del catálogo: es que 69 son 69, no 69.00.

### Cómo se verificó la transcripción

Tres contrastes independientes, ninguno de los cuales es «volver a leerla».

1. **El catálogo se contradice consigo mismo, y eso se aprovecha.** Pedrollo
   imprime los mismos datos dos veces: la tabla de detalle de cada familia, con
   la curva punto a punto, y una tabla resumen con el rango de caudal y de altura
   de los 63 modelos. Están en páginas distintas y se han tecleado por separado;
   una prueba las compara. Para pasarla habría que haberse equivocado dos veces
   en el mismo sitio y del mismo modo.

   Aparecieron **dos discrepancias del propio catálogo**: a la F 32/250A el
   resumen le da 550 l/min de caudal máximo y la tabla de detalle termina en 500;
   a la F 65/200A, 2600 contra 2500. En los dos casos la altura coincide. Manda
   la de detalle, que es la que trae la curva, y hay una prueba que comprueba que
   las discrepancias sigan siendo esas dos: una tercera sería un error de tecleo.

2. **El eje de caudales, en dos unidades.** El catálogo da cada columna en m³/h
   y en l/min. Se transcriben las dos y se comprueba que
   m³/h · 1000/60 = l/min, con un litro de tolerancia porque el catálogo redondea
   (50 m³/h son 833.33 l/min y se imprimen como 833).

3. **EPANET.** Las 63 curvas se escriben en un .INP y se resuelven con el motor
   real, y de cuatro modelos se comprueba además que la altura que devuelve
   EPANET en un punto tabulado sea la de la tabla. Eso cierra de una vez la
   transcripción, la conversión de unidades y la reparación monótona.

Hay un cuarto contraste, más flojo pero que cruza cuatro tablas distintas: que la
potencia que pide el punto medio de cada curva quepa en el motor que le pone el
fabricante. Con números de tres cifras solo cazaría un error gordo —una coma
decimal fuera de sitio en los kW o en una altura—, que es justo lo que se cuela
al teclear 63 filas.

### Lo que destapó el catálogo: EPANET y los tramos planos

**EPANET rechaza con «Error 227: invalid head curve for pump» cualquier curva
cuya altura no baje en todos los tramos.** Y una tabla de fabricante viene
redondeada —Pedrollo da las alturas de media en media unidad—, así que tiene
tramos planos por todas partes: «44, 44, 44, 42». De las 63 curvas, **43 eran
rechazadas por el motor**.

Eso obligó a dos cambios que van más allá de Pedrollo y valen para cualquier
ficha que se teclee:

- **El validador ya no rechaza los tramos planos.** Antes exigía que la altura
  bajase en todos los tramos y decía «una curva de bomba tiene que ser
  decreciente». Es buen consejo para una curva escrita a mano y un disparate
  para una tabla de catálogo. Ahora lo que se rechaza es que la altura **vuelva a
  subir después de haber bajado**, que no lo hace ninguna bomba, y que no baje en
  ningún tramo, que tampoco. Una subida al principio es real: hay rodetes cuyo
  máximo no está en el cierre.
- **Al escribir el INP la curva se hace estrictamente decreciente**, y de dos
  maneras distintas según el caso. El tramo plano viene del redondeo, así que el
  punto se baja **un milímetro**: dos órdenes de magnitud menos que la resolución
  de la tabla y tres menos que la tolerancia con que el fabricante la garantiza
  (EN ISO 9906 grado 3B). La subida inicial, en cambio, es real, y ahí no se baja
  nada: se **quitan** los puntos anteriores al máximo. Bajar el pico del
  F 80/250A de 89.5 a 88.5 m sería contarle a EPANET una bomba que no es; empezar
  la curva en el máximo solo pierde un punto de la rama ascendente, donde ninguna
  bomba se hace trabajar.

El catálogo guardado no se toca: la reparación devuelve una copia y los números
del fabricante se conservan tal como están impresos.
