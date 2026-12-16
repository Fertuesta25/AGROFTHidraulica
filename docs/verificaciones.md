# Verificaciones del diseño

Presión nominal de las tuberías, golpe de ariete, estado de cada emisor, uniformidad de emisión y comparación DDA y PDA.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Presión nominal: en marcha y con la red parada

Cada tubería con clase conocida se compara con su presión nominal
(1 bar = 10.197 m.c.a.) en dos situaciones. **En marcha**, con la mayor de las
presiones calculadas en sus dos extremos. **Parada**, con las válvulas de las subunidades
cerradas y la bomba en cierre: el caudal cae a cero, la bomba sube a su altura
de cierre (la de la curva a Q = 0, escalada por n² si gira a otra velocidad) y
la línea de carga se vuelve horizontal. En la parte baja de una finca con
desnivel esa es, con mucho, la presión más alta que va a ver el tubo, y ningún
cálculo en régimen permanente la muestra. Una reductora (PRV) la limita aguas
abajo y se tiene en cuenta; una rompedora de presión (PBV) descuenta su consigna.

Sale como aviso en *Verificar red* y después de cada cálculo, con los tramos
afectados para ir a verlos en el mapa.

## Golpe de ariete

*Análisis → Presión nominal y golpe de ariete…* pide el tiempo de cierre de las
válvulas y estima dos maniobras sobre la **conducción principal** (desde cada
bomba, o desde cada depósito, siguiendo en cada nudo el tramo de impulsión o
matriz que más caudal lleva):

* **Parada de la bomba**, con el tiempo de Mendiluce, T = C + K·L·v/(g·Hm).
* **Cierre de una válvula** al final, con el tiempo que se indique.

La celeridad sale de Korteweg, a = √(K/ρ)/√(1 + (K/E)·(D/e)), con el módulo del
material (PVC 3.0 GPa, PE 100 1.1 GPa, PE 80 0.8 GPa, PE de riego 0.3 GPa,
acero 207 GPa) y el D/e del espesor, del SDR o de los diámetros. Si la
maniobra dura menos que 2L/a vale Joukowsky (ΔH = a·v/g); si dura más,
Michaud (ΔH = 2·L·v/(g·T)). Avisa cuando la presión de trabajo más la
sobrepresión pasa la clase más débil de la conducción, y cuando la onda de
depresión baja de −8 m (separación de columna, riesgo de aplastar tubería
plástica). Es una estimación de diseño, no un análisis de transitorios.

### Protección antiariete

En *Parámetros del proyecto* → Ariete y ventosas, **Protección antiariete** dice qué protege la conducción
cuando la bomba se para de golpe (un corte de luz):

- **Ventosas trifuncionales anti-golpe**: dejan entrar aire cuando la presión
  baja de la atmosférica, así que donde hay ventosa la presión se queda cerca
  de la atmosférica (algo por debajo, lo que pide el orificio); el aire sale después por un orificio pequeño para que la columna no
  choque al volver. Protegen donde están: *Ventosas y purgas* las ubica (con la
  de la salida de la bomba) y les pone diámetro.
- **Calderín antiariete**: un depósito hidroneumático a la salida de la bomba
  que, al pararse esta, sigue empujando agua y frena la columna poco a poco. Se
  dimensiona por **columna rígida**: se integra la oscilación del agua de la
  conducción contra el aire del calderín (politrópico, n = 1.2), con el
  rozamiento de la conducción, y se busca el menor volumen de aire con el que el
  punto más bajo de la conducción se queda en la **presión mínima en el
  transitorio** (2 m por omisión). Sin rozamiento coincide con el método de
  Vibert. El volumen del depósito es el aire en la peor depresión más un
  20 por ciento de reserva de agua. Al volver la columna comprime el aire: si
  esa sobrepresión pasa la clase de la tubería, se calcula la **tobera
  diferencial** (antirretorno con by-pass a la entrada del calderín) que la
  frena, con su pérdida al caudal de marcha.
- **Calderín y ventosas**, las dos cosas.

Sin protección, el aviso de depresión sugiere el calderín que haría falta. Con
una, el escenario de parada de bomba da ya las presiones protegidas y un
mensaje dice cuánto mide el calderín. Es un predimensionado: confírmelo con el
fabricante o con un cálculo de transitorios. La **válvula antiariete** (de
alivio o anticipadora) es otra cosa: descarga sobrepresiones y no evita la
depresión de una parada de bomba.

### Golpe de ariete simulado

**Análisis → Golpe de ariete: simular la parada de la bomba…** (o *Simular el
ariete…* en la pestaña Verificaciones) simula el transitorio en vez de
estimarlo, por el **método de las características** sobre la conducción
principal (la misma de la estimación), con el turno de más caudal:

- cada tramo se parte en trozos de largo a·Δt (unos 200 en toda la línea) con
  su celeridad y el rozamiento del cálculo en marcha;
- la bomba se para por un corte de luz y **el grupo se frena con su inercia**:
  I·dω/dt = −P/ω, con la potencia que el agua le sigue quitando al giro y la
  curva de la bomba a la velocidad que le queda (leyes de semejanza). Cuando la
  curva ya no alcanza la presión de la línea, la retención cierra y no vuelve a
  abrir. La inercia es la de *Ariete y ventosas → Inercia del grupo de bombeo*
  o, en «Estimar», la de las fórmulas de Thorley con la potencia en el punto de
  mejor eficiencia y las rpm de la ficha (o del nombre de la bomba). Sin rpm no
  se puede, y el caudal cae a cero en línea recta en el tiempo de Mendiluce,
  como hasta la 0.115;
- los ramales que salen de la conducción y su final entregan como un orificio:
  con menos presión sale menos agua;
- sin protección, si la presión llega a la de vapor (−10.1 m a nivel del mar y 20 °C; en altura
  antes: a 3 000 m, −6.9 m, con la cota de la fuente como altitud) se abre una
  cavidad (modelo de cavidad discreta) y, al cerrarse, las columnas chocan:
  la sobrepresión que la estimación no ve;
- con **ventosas anti-golpe** (las de *Ventosas y purgas*, más la de la salida
  de la bomba) entra aire cuando la presión baja de la atmosférica, por un
  orificio de 50 mm, y sale por uno de 5 mm (modelo de Wylie y Streeter: flujo
  subsónico o sónico, gas ideal isotermo, masa de aire conservada);
- si en *Ariete y ventosas* se marca **Las subunidades se cierran al perder
  presión** (válvula hidráulica que cierra sin presión o goteros
  antidrenantes), cada derivación descarga solo con la presión que sobra por
  encima de la de cierre y deja de vaciar la línea tras la parada;
- con **calderín**, el de la protección antiariete, con su aire politrópico.

Con turnos se simula **cada turno** (cada uno lleva el agua por su camino) y se
presenta una tabla con todos y el detalle del peor. Con calderín se instala uno
solo: partiendo del mayor que pide alguno de los turnos por columna rígida, se
busca el **más chico que, simulado, sirve en todos** (no se vacía y la presión
no baja de la mínima del transitorio), y las cifras son con ese volumen. Da la presión máxima y
mínima punto a punto, dónde se separa la columna y el agua que le queda al
calderín en lo peor; si el calderín de la columna rígida **se vacía** (las
derivaciones siguen sacando agua mientras la bomba se para, y eso la columna
rígida no lo cuenta), busca el volumen con el que no se vacía y lo dice. La
envolvente simulada del peor turno reemplaza a la estimada en el **perfil de la
conducción**. No simula los ramales enteros ni
la inercia real de la bomba (que pide su curva de par y su momento de inercia):
para eso, un programa de transitorios completo.

## Estado de los emisores en el mapa

Cada emisor guarda ahora dos resultados más: **`q_pct`**, el porcentaje de su
caudal nominal que entrega de verdad, y **`estado_em`**, dónde cae su presión
frente a su banda de trabajo: *bajo mínimo* (un autocompensante deja de regular
y entrega menos), *en rango* o *sobre máximo* (la regulación ya no está
garantizada y la membrana trabaja forzada). En el grupo «Resultados», la capa
**Estado de los emisores** los pinta en rojo, naranja o verde, así que de un
vistazo se ve qué parte de la subunidad trabaja fuera de banda. Reemplaza a la
antigua «Emisores por debajo de su presión», que solo miraba un lado. Un
proyecto anterior recibe los dos campos nuevos la primera vez que se calcula.

## Aviso por encima de la presión máxima

Después de cada cálculo, si algún emisor pasa de su P máx el panel lo dice con
el peor caso y la lista de afectados, igual que ya hacía con los que no llegan
al mínimo. Es lo que pasa en la cabecera de una subunidad con mucho desnivel,
y la salida suele ser una reductora a la entrada o partir la subunidad.

## Uniformidad de emisión

Con goteros autocompensantes el CU hidráulico sale casi siempre 100 %: todos
entregan lo mismo porque para eso están hechos. Lo que manda entonces es la
variación de fabricación, y eso es lo que mide la uniformidad de emisión de
Keller y Karmeli:

    UE = 100 · (1 − 1.27 · CV / √n) · q mín / q medio

CV es el coeficiente de variación de fabricación del catálogo de emisores, n
los emisores que mojan cada planta (sale del diseño agronómico; sin él se
supone uno, que es lo más exigente) y q mín / q medio la relación entre el
emisor más desfavorecido y el medio. Solo se aplica a goteros y
microaspersores, sale en el resumen con su calificación (más de 90 %
excelente, 80 a 90 % buena, 70 a 80 % aceptable) y en la memoria de cálculo.

## Subunidades y tolerancia de caudal

Una subunidad es lo que cuelga de un mismo punto de entrada: el portalateral
(o los portalaterales) y sus laterales. Se reconoce sola: es el nodo del que
salen portalaterales o laterales y al que el agua no llega por otro de ellos.
Es donde se exige la uniformidad, porque aguas arriba la presión se puede
regular y dentro todo lo que se pierde es diferencia de caudal entre emisores.

Se revisa sola al terminar cada cálculo, y se repite con **Análisis ▾** →
*Subunidades y tolerancia de caudal* (por ejemplo, tras cambiar la tolerancia
o el reparto, que no obligan a recalcular).

**De la tolerancia de caudal a la de presión.** Con q = k·H^x, una variación
relativa de caudal Δq/q pide una de presión ΔH/H = (Δq/q)/x. Con el 10 % y
x = 0.5 sale la regla del 20 %. En un autocompensante la admisible es el ancho
de su banda de regulación. Con la curva del fabricante, x es el de la curva a
la presión nominal.

**El reparto.** La ΔH admisible se reparte entre el lateral y el
portalateral: 55 % y 45 % por defecto (Keller y Karmeli), que se cambia en
*Parámetros del proyecto* → Criterios de diseño → *Parte para el lateral*. El mismo reparto
lo usan el dibujo del portalateral (su carga admisible automática) y el
dimensionado del lateral.

**Qué se comprueba en cada subunidad:**

- La variación de presión de toda la subunidad contra la admisible.
- La del peor lateral y la del portalateral (entre las entradas de sus
  laterales) contra su parte.
- La **variación de caudal** que resulta, calculada con la ley de cada emisor
  (o su curva) a la presión mínima y a la máxima. Esto vale también con
  demanda fija, donde todos los caudales calculados son iguales.
- La presión de entrada y la que necesitaría. En un autocompensante es la que
  pone su mínima en el peor emisor. En uno que no lo es, la que pone su
  nominal en promedio: con más presión da más caudal que el del diseño
  agronómico, y el plugin dice cuánto.
- Con el diámetro y la separación del lateral más largo, cuánto podría medir
  el lateral sin pasarse de su parte.
- Las **pérdidas de carga** del lateral más desfavorable (de su entrada a su
  emisor más alejado) y del portalateral (de la cabecera a la entrada del
  último lateral), cada una con su desnivel. Van siempre en la tabla y en el
  detalle de la fila, cumpla o no la subunidad, porque son lo que hay que mirar
  para rediseñar: la variación de presión es su resultado.

**Qué decide.** Manda la variación de **caudal**, que es lo que pide la
tolerancia. La admisible de presión se deduce a la presión nominal. Si la
subunidad trabaja con presión de más, los caudales varían menos y puede
cumplir con una ΔH mayor. En ese caso se avisa de que, al bajar la entrada a la
nominal, la variación subiría por encima de lo admitido. En un autocompensante,
salirse de la banda sí es un fallo.

Que el lateral gaste más de su parte no hace fallar la subunidad si el
portalateral le deja sitio. Se dice igualmente, con el largo que admitiría el
lateral, porque es la pista para corregir el diseño: acortarlo, alimentarlo
por el centro o subir un diámetro. La tabla está en la pestaña **Subunidades**
del panel Resultados y en la memoria de cálculo.

Si lo que sobra o falta está en el portalateral, **Edición → Redimensionar
terciaria** le cambia la tubería sin volver a dibujarlo (ver
[Redimensionar la terciaria](uso.md#redimensionar-la-terciaria)).

## Clase de tubería: subir donde no cumple

**Subir de clase…** (pestaña Verificaciones, o el menú de Verificación) da el
paso siguiente a «Presión nominal»: para cada tubería que trabaja sobre su
clase, la clase más baja del catálogo que sí aguanta, en el mismo material y el
mismo diámetro nominal. Se elige contra qué presión:

- **en marcha**: la mayor presión de trabajo de cada tramo, en el turno que más
  lo carga;
- **en marcha y con la red parada**: además la estática, con la bomba en cierre;
- **con el golpe de ariete simulado**: además la presión máxima de la
  envolvente, en los tramos de la conducción (hay que haber simulado).

El informe resume por tubería cuántos tramos y metros cambian, hasta cuánto se
pasan hoy y el costo de más con los precios del catálogo, y lista los tramos.
La pared más gruesa va hacia dentro, así que el paso se estrecha y la pérdida
sube algo: al aplicar (se puede deshacer con Ctrl+Z) hay que volver a calcular
la red y la ADT. Si ninguna clase del catálogo alcanza en ese material y
diámetro, lo dice: toca cambiar de material o bajar la presión.

## Ventosas y purgas

Las ventosas ubicadas y el golpe de ariete simulado **se guardan** junto al
GeoPackage (`<red>_extras.json`) y se reponen al abrir el proyecto, mientras la
red sea la misma: no hace falta volver a pasarlos tras reiniciar QGIS.

**Análisis → Ventosas y purgas…** (también en la pestaña Verificaciones del
panel Resultados) recorre la conducción (matriz, secundarias e impulsión)
desde la fuente y propone:

- **ventosa de triple efecto** en cada punto alto, a la salida de la bomba
  (aunque entre la bomba y la conducción esté el cabezal; esa va siempre con
  dispositivo anti-golpe),
  donde la subida se suaviza o la bajada se acentúa (el aire se acumula ahí
  aunque no sea un máximo), en la punta de una línea a la que se llega
  subiendo, y cada 500 m como máximo en los tramos largos;
- **purga** en cada punto bajo y al final de cada línea ciega.

**Clase y símbolo de cada válvula de aire (AWWA M51).** Cada ventosa sale con
la clase que pide su sitio y con el símbolo de la norma, un círculo sobre su
vástago, en el mapa, en el perfil de la conducción y en el informe:

| Símbolo | Clase | Dónde |
|---|---|---|
| ○ | Expulsora de aire: solo saca el aire que se junta con la línea en presión | tramos largos horizontales o de bajada |
| ● | De admisión y expulsión: orificio grande, para llenar, vaciar y el vacío | descarga de la bomba, subida que se suaviza, subida larga |
| ◐ | Combinada (triple efecto): las dos en un cuerpo | punto alto, principio y fin de un tramo horizontal, bajada que se acentúa |

Donde la norma admite dos clases se pone la primera; una combinada vale
siempre en lugar de cualquiera de las otras. En el golpe de ariete simulado
solo cuentan las que dejan entrar aire: la expulsora no protege del vacío.

El perfil se lee del MDE cada 5 m a lo largo del dibujo de cada tramo y se
simplifica con Douglas-Peucker en vertical, con medio metro de tolerancia, para
que el ruido del MDE no siembre ventosas: dos ventosas a menos de 50 m son la
misma. Sin MDE se usan las cotas de los nodos y se avisa, porque un punto alto
a mitad de un tramo largo no se ve.

Cada ventosa lleva un **DN orientativo** según el diámetro interior de su
tubería (hasta 100 mm DN 25, hasta 200 mm DN 50, hasta 350 mm DN 80, hasta
500 mm DN 100, más DN 150 o 200), un paso más a la salida de la bomba, por donde
entra el aire de toda la conducción. El definitivo sale de la curva de admisión
del fabricante. Con la protección antiariete por ventosas, todas salen como
trifuncionales anti-golpe.

El resultado queda en la capa **Ventosas y purgas** del grupo Resultados
(triángulos azules las ventosas, cuadrados naranjas las purgas, con el motivo
de cada una), en una tabla en Verificaciones, en el **metrado** como válvulas
estimadas y en la **memoria de cálculo**.

Los criterios están en *Parámetros del proyecto* → **Ventosas**: el desnivel
que tiene que tener un punto alto para contar (0.5 m; con un MDE SRTM o ALOS
conviene subirlo a 1 o 2 m), el cambio de pendiente que pide ventosa (1 %), la
distancia máxima entre ventosas (500 m) y la separación por debajo de la cual
dos ventosas son la misma (50 m). Se guardan en el proyecto.

## Lavado de laterales

Los goteros se tapan con la arena fina, el limo y el biofilm que se asientan
al final de los laterales, donde el agua va más despacio. Se limpian abriendo
el extremo, y para que el agua arrastre lo depositado tiene que ir al menos a
**0.3 m/s** en el final abierto (ASABE EP405; se cambia en *Parámetros del
proyecto* → Criterios de diseño → *Velocidad de lavado*).

**Análisis ▾** → *Lavado de laterales*, o el botón de Verificaciones, con la
red calculada. Para cada lateral de cada subunidad:

- el caudal de lavado, q = v·A con el diámetro del final del lateral;
- la presión que necesita la entrada: el lateral lleva ese caudal **por todo
  su largo** además del de sus emisores, así que la pérdida se integra tramo a
  tramo (en el lateral equivalente, en veinte trozos), y se suman el desnivel
  y 1 m de la válvula de lavado y la descarga;
- la presión que tiene la entrada regando, para comparar. Durante el lavado
  baja un poco más, porque el portalateral también lleva más agua: la
  comparación es optimista.

Por subunidad se da el peor lateral, el caudal si se lavan todos a la vez y
**en cuántos grupos lavarlos** para no pedir más que el caudal de riego de la
subunidad, que es para el que están hechos el portalateral y la bomba. También
el caudal que hace falta para lavar el final del portalateral. Sale en
Verificaciones y en la memoria de cálculo.

## Reguladoras de presión

**Análisis ▾** → *Reguladoras de presión…*, con la red calculada. Para cada
subunidad a la que le sobran más de 2 m a la entrada, o con emisores por
encima de su presión máxima, se propone una **válvula reductora (PRV)** a la
entrada:

- la **consigna** es la presión de entrada que necesita la subunidad,
  redondeada al medio metro hacia arriba: en un autocompensante, la que deja el
  emisor crítico en su mínima de compensación **más el margen del proyecto**
  (*Margen sobre la compensación*, 2 m por omisión); en uno que no lo es, la
  que deja la media en la nominal, más 0.5 m (ver
  [Subunidades](#subunidades-y-tolerancia-de-caudal));
- el **diámetro**, el menor de las reguladoras de riego corrientes con el que
  el agua no pasa de 2.5 m/s;
- si hay turnos calculados, la presión que llega es la mayor entre los turnos
  en que riega la subunidad, que es la que la válvula tiene que rebajar. Si en
  algún turno no llega ni a la consigna, se avisa: ahí la válvula se queda
  abierta y lo que falta es presión.

Para ver qué cambia, se calcula una **copia** de la red con las válvulas
puestas (el nodo de entrada se duplica y entre los dos va la PRV) y se compara
el caudal medio de los emisores y la presión máxima de cada subunidad, sin y
con válvula. La red de las capas no se toca. Las propuestas quedan en la capa
**Reguladoras sugeridas** del grupo Resultados (rombos morados con el diámetro
y la consigna), en Verificaciones y en la memoria.

### Reajuste automático de las consignas

Con las reductoras ya puestas en la red, después de **cada cálculo** se
reajusta la consigna de cada una a la que necesita su subunidad (la de arriba:
mínima de compensación más el margen, al medio metro) y se **vuelve a calcular**
con las consignas nuevas. Solo se tocan las que cambian 0.25 m o más; el campo
`consigna` de la capa de tramos queda con el valor nuevo y el mensaje dice cuáles
subieron y bajaron, con el valor de antes. Si a una válvula no le llega ni la
consigna nueva en su turno, se queda abierta y se avisa: falta presión aguas
arriba. Si tras dos recálculos sigue habiendo cambios, se avisa y se para. Se
desactiva en *Parámetros del proyecto* → Criterios de diseño, *Reajustar las
consignas de las reductoras tras cada cálculo*.

### Ubicar las válvulas en la red

**Análisis ▾** → *Ubicar válvulas en las subunidades…* (o el botón *Ubicar
válvulas…* de la pestaña Verificaciones) las pone en el diseño. Una fila por
subunidad, con la presión que le llega y la que necesita; las que propuso
*Reguladoras* salen marcadas como reductoras con su consigna. En cada fila se
elige el tipo:

- **PRV, reductora**: no deja pasar más presión que la consigna aguas abajo;
- **PSV, sostenedora**: no deja bajar la presión aguas arriba de la consigna,
  para que una subunidad que tira mucho no deje sin presión a las de arriba;
- **PBV, rompedora**: se come siempre la consigna, en metros;
- **FCV, limitadora de caudal**: no deja pasar más de la consigna, en L/s.

Al cambiar el tipo, la consigna se rellena con un valor con sentido (la
propuesta, la presión que necesita la subunidad, lo que le sobra o su caudal) y
se puede corregir. Cada válvula va **a la entrada de su subunidad**, en el
primer medio metro de su portalateral: con un hidrante que sirve a dos
subunidades salen dos, una delante de cada portalateral. El nodo de salida se
llama como el hidrante y la subunidad («P02-S05»), así las tablas siguen
diciendo «SU-P02-S05». Si la subunidad ya tiene válvula, se le cambian el tipo
y la consigna. Luego se calcula con EPANET; Ctrl+Z lo deshace.

**La presión de los turnos al día.** Las redes de los turnos son copias de la
red del momento en que se calcularon. Hasta la 0.59.6 se quedaban así, y tras
cambiar la bomba la ADT y las reguladoras seguían con la vieja (en un caso
real, 74 m en los hidrantes en vez de 31, y «sobran 58 m» en vez de 15).
Desde la 0.60.0 se vuelven a calcular cada vez que se calcula la red; si la red
cambió tanto que el reparto ya no casa, el plugin pide repetir los turnos.
Además el solver interno, que calcula los turnos de una red ramificada, ya
resuelve la válvula GPV del cabezal con su curva: antes la tomaba como
abierta y en los turnos los filtros no perdían nada.

## Comparar DDA y PDA

*Calcular → Comparar DDA y PDA* calcula la red dos veces con EPANET, por
demanda y dependiente de la presión, y da una tabla por subunidad con el caudal
pedido, el entregado en cada modelo, lo que falta en PDA y la presión mínima
en cada uno. Si el diseño está holgado, las dos coinciden y el plugin lo dice;
si no, el porcentaje que falta mide cuánto le falta a la red y en qué
subunidades, que es más informativo que una presión negativa en DDA. Corre en
segundo plano y el resultado entra en la memoria de cálculo.

**Con turnos**, cada turno se calcula con solo sus subunidades abiertas (y las
de otros fundos que riegan a la misma hora), igual que el cálculo por turnos.
La tabla da un renglón por turno: el caudal pedido, el que entrega en PDA, lo
que falta, las presiones mínimas y la subunidad más baja; debajo, el detalle
por subunidad del turno crítico (★), el que más falta o, si a ninguno le falta,
el de la presión más baja. Sin turnos se compara la red con todo abierto, y el
plugin lo avisa: en un proyecto por turnos eso pediría la suma de los turnos a
una bomba hecha para uno (hasta la 0.111, en la uva, salía un 46 % sin
entregar que en campo no existe).

**Con goteros autocompensantes** PDA es el modelo que mejor los representa: dan
su caudal nominal por encima de la presión requerida (la mínima de
compensación más el margen del proyecto) y lo reducen por debajo. En DDA son
un caudal fijo.


## Comparar protecciones contra el golpe de ariete

**Verificación ▸ Verificaciones ▸ Comparar protecciones…** simula la parada de
la bomba por corte de luz, turno por turno, con cada protección y da una tabla
con la presión mínima de cada turno, los puntos con separación de columna y si
cumple el criterio del proyecto (la presión mínima del transitorio, 2 m por
omisión; con ventosas, −1 m, porque admiten aire al bajar de la atmosférica).

- **Sin protección** y, si las hay, **las ventosas ubicadas**.
- **Más ventosas**: anti-golpe a lo largo de la zona donde la presión baja de
  cero, cada 150, 100, 75, 50 o 30 m, el espaciado más largo que cumple.
- **Tanque unidireccional**: un depósito abierto unido a la línea por una
  retención; cuando la carga baja de su lámina, entrega agua por gravedad. Se
  prueba en la segunda mitad (y en el punto más alto) con la lámina hasta 6 m
  sobre el terreno y siempre 3 m por debajo de la piezométrica de marcha, y se
  dimensiona con un 50 por ciento más del agua que entrega, con 2 m de agua útil.
- **Volante de inercia**: alarga la parada de la bomba. Se busca el tiempo de
  parada más corto (en veces el de ida y vuelta de la onda, 2L/a) que cumple, y
  se da la inercia que hay que añadir al grupo, I ≈ P·T/ω², con un disco de acero
  equivalente: un orden de magnitud para el fabricante del motor.

La búsqueda se hace en el turno más desfavorable sin protección y lo elegido se
comprueba en todos. Corre en segundo plano: con cuatro turnos tarda un par de
minutos. El calderín se compara con **Simular el ariete…** y la protección
«calderín».
