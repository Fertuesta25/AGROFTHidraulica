# Sectores, siembra y turnos

Sectores de riego, sectorizar un lote, líneas y plantas del cultivo, y turnos de riego con su cronograma.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Sectores de riego

Un sector es la unidad que se opera junta: su lindero decide **hasta dónde llega
cada lateral** y, cuando el portalateral se traza por el borde, **de qué lado
salen**. Se guarda en la capa de polígonos `riego_sectores` (campos `id`,
`nombre`, `cultivo`, `turno`, `area_ha`, `retiro_m`, `notas`).

Sirve cualquier capa de polígonos del proyecto que tenga `id`, `nombre` y
`area_ha`; también se puede dibujar dentro del plugin, y el área en hectáreas se
calcula sola.

**Qué cambia al dibujar un portalateral con un sector activo:**

- El largo del panel pasa a ser un **máximo**. Cada lateral se mide contra el
  lindero por separado: en una parcela irregular unos salen de 90 m y otros de
  40, sin recortar nada a mano.
- **Laterales: automático** decide el lado por el sector. Portalateral por el
  lindero → laterales solo hacia adentro. Portalateral por el medio de la
  parcela → a los dos lados. Izquierda y derecha se siguen midiendo en el
  sentido en que usted dibuja, pero ya no hace falta pensarlo.
- Las salidas del portalateral que no alcanzan a poner ni un emisor dentro del
  sector se omiten, y el portalateral termina en la última que sí riega.
- El **caudal de cada tramo** se acumula con los emisores que de verdad se
  crearon, no con un largo nominal. Con laterales desiguales, esto es lo que
  hace que el telescópico salga bien.
- Todos los laterales de la subunidad comparten diámetro, dimensionado sobre el
  **más largo**. Un mosaico de diámetros sería correcto en el papel e imposible
  de comprar.
- El **retiro del borde** deja libre la calle, el dren o el cerco. El valor del
  panel manda; si está en cero se usa el `retiro_m` guardado en el propio sector.

El sector también recorta un lateral suelto dibujado a mano: se corta en el
lindero y avisa cuántos metros de los dibujados sobrevivieron. Un lateral que
empieza fuera del sector no se genera.

El desplegable *Sector* tiene tres modos: **Automático** busca el sector bajo el
trazo (probando el punto medio y los extremos, y con 5 m de tolerancia para el
trazo hecho justo por el lindero); **(ninguno)** vuelve al largo fijo de siempre;
o se elige un sector por nombre. Si el sector está en otro CRS que la red, se
transforma antes de recortar.

Los huecos del polígono cuentan: un lateral que apunta a una isla de bosque o a
un reservorio dentro de la parcela se detiene en su borde.

## Sectorizar un lote

Un lote no se riega entero: se parte en sectores que se riegan por turnos, y de
ese reparto salen el caudal de diseño y el horario. Hacerlo a mano con la
digitalización de QGIS es media tarde y sale torcido.

**La dirección la pone usted.** Se dibuja con dos clics una línea de referencia
—la calle de palmas, el camino, el dren— empezando *dentro* del lote que quiere
partir, y toda la rejilla sale paralela a ella. El cálculo se hace en un sistema
girado en el que esa línea es el eje, así que los sectores quedan alineados con
lo que hay en el campo y no con el norte, que casi nunca sirve.

El tamaño lo fija uno de tres criterios:

| Criterio | Qué hace | Papel de la línea |
|---|---|---|
| Número de sectores | El sector entero mide *lote ÷ N* | Solo la dirección |
| Superficie por sector | El sector **entero** mide lo pedido | Solo la dirección |
| Separación entre cortes | Cortes cada tantos metros | **La línea es un corte** |

Lo que se pide es siempre el tamaño del **sector entero**, no un promedio. Los
del borde salen menores; **ninguno mayor**. Esa asimetría es deliberada: el
sector manda el caudal del hidrante, y equivocarse por exceso deja el hidrante
corto.

Costó una versión aprenderlo. Hasta la 0.14.1, pedir sectores de 1.5 ha en un
lote de 45.44 ha daba interiores de **1.9**: se calculaba cuántos sectores
tocaban —30— y se partía el **marco** en 30 celdas. Pero el marco es el
rectángulo que envuelve al lote, y un lote irregular no lo llena: con el lote
ocupando el 80 % del marco, cada celda salía a 1.9 y solo el *promedio* daba
1.5. Ahora se fija la superficie de la celda y de ahí salen los cortes: del lote
se saca cuánto mide un sector, del marco cuántas celdas caben.

### La forma manda sobre el número

Solo se admiten repartos cuya celda quede dentro de una relación de lados de
**2.5** —un sector de 1.5 ha puede ir de 78×195 m a 195×78, holgura de sobra
para adaptarse a un lote alargado— y entre esos se elige el que más se acerque
a lo pedido. Cuando el reparto exacto da celdas razonables se respeta: ocho
sectores en un lote de 400×200 siguen siendo ocho, 4×2 de 100×100.

Esa prioridad se aprendió por las malas. La 0.14.1 prometía respetar el número
**exactamente**, y funcionaba mientras ese número era el que tecleaba el
usuario. Al corregir la superficie por sector dejó de serlo: pasó a ser una
cuenta derivada —cuántas celdas del tamaño pedido caben en el marco— y respetar
exactamente una cuenta derivada obliga a factorizarla. En un lote real salían
justo **46** celdas, y 46 solo se factoriza como 2×23: el único reparto exacto
era 23×2, tiras de 50 × 300 m. Sobre la ortofoto se veía un peine.

Un 5 % de diferencia en la cuenta se absorbe en los turnos; un sector de veinte
metros de ancho no se riega. Por eso la ventana dice «unos 30 sectores» y no
«30»: el número es un objetivo, no un contrato, y decirlo es parte de no
sorprender a nadie.

Los cortes pueden ir en los dos sentidos (rejilla) o en uno solo, en franjas
paralelas o perpendiculares a la línea.

### La dirección, con precisión

Dibujar a pulso vale para empezar, pero no para un plano. Tres ayudas:

- Al trazar la línea, la barra de estado enseña el **azimut y la longitud** en
  vivo.
- **Manteniendo Mayús**, el trazo se ajusta a múltiplos de 15° sin cambiar de
  longitud. Libre por omisión y ajustado con Mayús, y no al revés: la dirección
  de una calle de palmas es la que sea —37.4°, no 45°—, así que forzar el
  múltiplo estorbaría casi siempre.
- La ventana trae el **azimut escrito y editable**. Si sabe que las palmas van a
  37.4°, tecléelo: la rejilla sale exacta y el pulso deja de importar. El punto
  de arranque no se mueve, que es lo que ancla los cortes cuando se corta por
  separación fija.

El enganche del plugin funciona también aquí, así que la línea se puede clavar a
dos nodos que ya existan.

### Calles

Opcionalmente se pide el ancho de las calles en los dos sentidos —las que
corren en la dirección de la línea y las que la cruzan— y se descuentan de los
sectores. **La superficie que se pide es la del sector sembrado**, sin la
calle: es la que manda para la dosis y para el caudal del hidrante, y es la que
se lee en la etiqueta del plano, así que la rejilla se separa lo necesario para
que, quitadas las calles, quede lo pedido.

Las calles solo se comen media anchura a cada lado de los cortes **interiores**.
El borde del marco no es una calle: es el lindero, y descontar allí media calle
dejaría los sectores del borde separados del alambre por una calle que no
existe.

Se guardan en su propia capa —`riego_calles`, en el mismo GeoPackage— con tipo,
dirección, ancho, largo y superficie, porque se miden: metros de afirmado,
superficie que deja de sembrarse, y por dónde puede ir la matriz. El total es la
**unión** y no la suma: dos calles que se cruzan comparten el cuadrado del
cruce, y sumarlas lo contaba dos veces.

### La carretera principal

Se puede trazar sobre el mapa al aceptar la ventana, o tomar de una capa de
líneas ya cargada —con la opción de usar solo lo seleccionado, porque una capa
de vías puede traer media región—. Se resta del lote **antes** de la rejilla, de
modo que los sectores nacen ya a cada lado y no partidos después, y se guarda
como una calle más.

Su corredor se construye con extremos planos y juntas a inglete. Con las juntas
redondeadas que trae `buffer` de fábrica, un cruce deja triangulitos de sector
entre dos calles que en el campo no existen.

Añadirla destapó un fallo que llevaba ahí desde el principio: el marco de la
rejilla se medía sobre la parte **mayor** del lote. En cuanto la carretera lo
partía en dos, media finca se quedaba sin una sola celda — sin error y sin
aviso, simplemente faltaba la mitad. Un lote con dos cuerpos separados por una
quebrada tenía el mismo problema.

### Los retales del borde

La rejilla es **regular**: los sectores interiores salen todos idénticos y los
del borde son los recortes que deja el lindero. Un recorte de 0.2 ha no merece
un hidrante, así que por debajo de un porcentaje ajustable (25 % de fábrica) se
funde con el sector contiguo, con el mayor de sus vecinos.

La referencia para decidir qué es un retal es la celda **mayor** y no la
mediana: recortar contra el lindero solo puede quitar superficie, nunca
añadirla, así que la mayor es una celda que el lindero no tocó. Con la mediana
—que fue el primer intento— un lote con muchos bordes tiene ya un recorte por
mediana, el umbral se hunde y no se funde nada.

Los sectores se numeran por filas para que S1 caiga siempre en el mismo sitio,
heredan el cultivo y el retiro del lote, y el original se borra al partirlo (hay
casilla para conservarlo).

### Por qué el recorte lo hace GEOS

Cortar cada celda contra el lindero se le deja a `QgsGeometry.intersection`. Un
recorte escrito a mano —Sutherland y Hodgman, que es lo que uno escribiría—
funciona con polígonos convexos y devuelve figuras con puentes en los cóncavos
**sin avisar**, y un lote de riego rara vez es convexo: tiene la mordida de una
quebrada, un camino que lo cruza, a veces un hueco.

El reparto de trabajo es el mismo que con EPANET: la decisión en Python y
probada aparte, la geometría fina en la biblioteca que está para eso. Las
pruebas del recorte usan **shapely**, que por dentro es el mismo GEOS que usa
QGIS, y comprueban la invariante que lo resume todo —la suma de los sectores es
el lote— con lindero en L y con la línea girada.

## Líneas y plantas del cultivo

Botón *Líneas y plantas del cultivo*, en la barra.

El marco de plantación es el plano que se lleva al campo: por dónde van las
líneas, a qué distancia queda cada planta y cuántas hay de verdad. El riego se
dibuja sobre él —el lateral va por la línea de plantas y el gotero al pie de
cada una—, así que tenerlo en el proyecto ahorra medirlo dos veces.

Se dibuja con dos clics una **línea de referencia** dentro del sector que quiere
sembrar, igual que en *Sectorizar*: esa línea marca la dirección de las filas y
todo el marco sale paralelo a ella. Luego la ventana pide lo de siempre —marco,
separación entre líneas, separación entre plantas y las dos distancias al
borde— y enseña la cuenta **antes** de hacerla: «Marco de 9 × 7.8 m: 142
plantas/ha. Hasta 1 480 plantas en 37 líneas». Va con «hasta» a propósito,
porque esa es la cuenta de los marcos enteros y un lote nunca llena su
rectángulo.

### Uno, varios o todos los sectores

Arriba del todo, la ventana trae **la lista de sectores con casillas**, con su
superficie, su cultivo y su retiro; viene marcado el del primer clic y hay dos
botones, *Todos* y *Ninguno*. Sembrar la finca entera es un caso tan normal como
sembrar un lote, y obligar a repetir el gesto veinte veces habría sido la forma
más segura de que nadie lo usara. La cuenta de abajo sigue a lo marcado, así que
antes de aceptar se ve cuántas plantas van a salir en total.

Dos maneras de repartir el replanteo entre los sectores elegidos:

| Rejilla | Qué hace | Cuándo |
|---|---|---|
| **Continua** | Un solo replanteo sobre el marco que envuelve a todos; cada sector se queda con el trozo que le toca | Una plantación con calles internas: las filas siguen de largo y solo las corta el lindero |
| **Cada sector desde su lindero** | Cada uno mide sus distancias al borde desde su propio lindero | Lotes independientes, con caminos por medio, que se siembran por separado |

La diferencia se ve en el primer camino: con la rejilla continua, las plantas
del lote de enfrente caen en la **prolongación** de las del anterior, y esa es la
línea de vista que uno espera al mirar una palmera a doscientos metros. Con la
otra, cada lote vuelve a empezar la cuenta y las filas quedan desfasadas.

**Lo que trae cada sector manda.** Si en la capa dice que se retiran 3 m del
lindero, es porque allí hay un dren o un camino, y eso no lo sabe quien teclea un
número para toda la finca; igual con el cultivo. El retiro y el cultivo de la
ventana valen para los sectores que no traigan nada guardado.

La densidad que se devuelve al diseño agronómico es la del **conjunto**: todas
las plantas contadas entre todas las hectáreas de los sectores elegidos. Un lote
con mucho retiro baja la media, que es justo lo que tiene que pasar cuando lo que
se está calculando es el caudal de la bomba.

| Dato | Qué es |
|---|---|
| Marco | Rectangular o tresbolillo |
| Entre líneas | Separación entre filas de siembra |
| Entre plantas | Separación dentro de la fila |
| A la primera línea | Del lindero a la primera fila |
| A la primera planta | Del lindero a la primera planta de cada fila |
| Retiro del borde | Franja que se deja sin sembrar, todo alrededor |

Las dos distancias de arranque van **por separado** porque son dos cosas
distintas: una se mide a través de las filas y la otra a lo largo de ellas, y en
un marco de 9 × 7.8 obligarlas a coincidir descuadra una de las dos. Vienen
puestas a media separación, que es lo que se replantea en campo cuando nadie ha
dicho otra cosa.

**Tresbolillo.** Las líneas alternas se corren media separación y cada planta
queda en el hueco de las dos de al lado. Conviene decir lo que *no* hace: con
las mismas dos separaciones **no mete más plantas**; la densidad es idéntica, lo
que cambia es la distancia real entre vecinas de filas contiguas, que es mayor.
El botón *Tresbolillo equilátero* pone la separación entre filas en sen(60°) por
la separación entre plantas, que es la cuenta que todo el mundo hace a mano y
casi nadie recuerda: 9 m entre plantas piden 7.79 entre filas para que cada una
quede a la misma distancia de sus seis vecinas.

Se escriben dos capas en el mismo GeoPackage: `riego_lineas_siembra` (con
sector, cultivo, marco, largo y cuántas plantas le tocaron) y `riego_plantas`
(sector, cultivo, línea y orden dentro de la línea). **Cada línea y cada planta
llevan el sector al que pertenecen**, que es de donde salen luego el hidrante y
el turno. Cada una se puede apagar en
la ventana; con cien mil plantas, la capa de líneas sola ya sirve para
replantear y pesa mil veces menos.

### El recorte manda, y no se prueba planta por planta

El marco se traza sobre el rectángulo girado que envuelve al sector y después se
**recorta contra el lindero con GEOS**, que es quien sabe de lotes cóncavos, con
huecos y en varias partes. El `retiro_m` del sector se aplica encogiendo el
polígono, que es lo que de verdad significa «a tantos metros del borde» en un
lote que no es un rectángulo.

Las plantas **no** se prueban una a una contra el polígono. Serían cien mil
pruebas de punto en polígono y no hacen falta: la línea ya está recortada, así
que cada trozo que quedó dice exactamente entre qué distancias hay terreno, y
basta comparar números. En una finca de treinta hectáreas eso es la diferencia
entre un segundo y varios minutos. La prueba, en cambio, sí las comprueba una a
una con shapely: el atajo tiene que dar el mismo resultado que la pregunta
directa, y si algún día dejara de darlo, se vería.

La cuenta previa tampoco replantea nada: saber cuántas plantas caben es una
división, y hacerla aparte permite decir que un marco no cabe **antes** de
reservar memoria para él. Un marco de cinco kilómetros con cinta de riego da
cincuenta millones de posiciones: construirlas para luego decir que son
demasiadas eran cinco segundos y dos gigas, que dentro de QGIS no es un aviso
sino un cuelgue. Por lo mismo, de una rejilla continua solo se construye lo que
cae dentro de cada lindero: el camino que hay entre dos lotes no se replantea
para tirarlo después, y dos huertos a un kilómetro no disparan el tope por la
superficie que hay entre ellos.

### El puente con el diseño agronómico

Va en los dos sentidos. La ventana **abre con el marco que ya tenga puesto en
Agronomía** —teclearlo dos veces es la forma más segura de que un día no
coincidan— y, al sembrar, le devuelve la **densidad realmente contada**: plantas
por hectárea del sector, no la división del marco.

La diferencia no es cosmética. En un lote irregular el recorte se come más del
diez por ciento de lo que promete el marco, y esa cifra multiplica al caudal por
planta: es el caudal por hectárea, o sea el de la bomba. La dosis de cada planta
no cambia, porque su marco sigue siendo el mismo y el suelo que explora también;
lo que cambia es cuántas hay que regar a la vez.

La ventana de Agronomía lo dice cuando está usándola —«86 plantas/ha **contadas
en el plano** (el marco daría 100)»— y la olvida en cuanto alguien cambia el
marco a mano: unas plantas contadas con 10 × 10 no describen un 9 × 9, y seguir
usándolas sería mentir con un número preciso.

De paso, esa ventana **ya no se vacía al cerrarse**: vuelve a abrirse con lo que
se tecleó, clima incluido. Rellenar doce meses de lluvia para que se borren al
cerrar es de las cosas que hacen que un cálculo se haga una sola vez.

## Turnos de riego

*Análisis → Turnos de riego por sectores…*

Una red casi nunca riega entera a la vez: no habría caudal para tanto. Se parte
en **turnos** —grupos de sectores que sí riegan juntos— que se van sucediendo
dentro de la jornada. De ahí salen las dos cifras que mandan en el resto del
proyecto:

- el **caudal de diseño**, que ya no es el de toda la superficie sino el del
  turno más exigente: es lo que se le pide a la bomba y lo que dimensiona la
  matriz;
- el **horario**, que dice si el riego cabe en las horas disponibles.

### El reparto

Se fija el **caudal disponible** —el de la fuente o el de la bomba— y salen los
turnos que hagan falta para no pasarse, equilibrados entre sí. También se puede
marcar *Fijar el número de turnos* y entonces manda el número —el que sale del
diseño agronómico, por ejemplo— y el caudal solo se reparte lo mejor posible.

Es el problema clásico de repartir en cajas con capacidad, que es NP-duro: no se
busca el óptimo sino un reparto bueno, **reproducible y explicable**. Se prueban
dos arranques —primer ajuste decreciente y «a la que menos lleva»— y se mejoran
con una búsqueda local que minimiza la suma de cuadrados de las cargas, que baja
a la vez el pico y la dispersión. Todo determinista: los mismos datos dan siempre
el mismo reparto, y cambiar el orden de la capa no cambia el proyecto.

Los dos arranques hacen falta. El primer ajuste no consigue meter seis sectores
de 4, 4, 3, 3, 3 y 3 L/s en dos turnos de 10 —llena el primero con 4+4 y deja un
3 fuera— aunque 4+3+3 y 4+3+3 quepan de sobra.

Un sector que solo ya se pasa del caudal disponible se lleva su turno, porque no
hay otra, y se avisa de que hay que partirlo o subir el caudal.

### La tabla se edita

El reparto automático no sabe que el sector 7 está al otro lado del río ni que la
caseta de válvulas de los sectores 2 y 3 es la misma. Se propone, y usted decide:
la columna **Turno** de la tabla es editable y cada cambio rehace el cronograma al
momento, con sus avisos. *Repartir automáticamente* vuelve a empezar.

Al aplicar se escribe `T1`, `T2`… en el campo `turno` de la capa de sectores y se
le pone un color por turno, así que el reparto sobrevive a cerrar QGIS y se vuelve
a leer al abrir el diálogo.

### El cronograma

La duración de un turno es la del **sector más lento** del grupo: riegan a la vez
y el turno no acaba hasta que acaba el último. Entre un turno y el siguiente se
deja el *tiempo de cambio* —maniobra de válvulas, o cambio de postura en
aspersión—; después del último no, porque ese cambio ya es el de la jornada
siguiente. Si la suma se pasa de la jornada, se dice cuántas horas faltan y qué
tocar.

### El cálculo turno por turno

Marcando *Calcular la red turno por turno*, cada turno se resuelve con la red
**recortada** a los sectores que riegan, y cada uno se lleva su propia capa de
presiones y de velocidades en el grupo «Turnos de riego». Es lo que revela que un
turno de menos caudal deje sin presión un sector lejano, cosa que el cálculo de
la red entera no puede enseñar.

Para recortar **no vale mirar qué cae dentro del polígono**. Por un sector puede
cruzar la matriz que alimenta a los demás, y cerrarla dejaría medio proyecto sin
agua. La regla que se usa es topológica: *un nodo pertenece en exclusiva a un
sector si todos los emisores que cuelgan de él son de ese sector*. Así la matriz
que cruza queda fuera —aguas abajo tiene emisores de varios sectores— y el ramal
que entra al sector queda dentro. Un sector alimentado por dos ramales sale bien
igual, porque la regla no supone que haya una sola entrada. Y un emisor suelto que
no cae en ningún sector impide cerrar la tubería que lo alimenta, que es lo
correcto: si se cerrara, se quedaría sin agua en todos los turnos menos uno sin
que nadie lo hubiera pedido.

El sector no se cierra: **se quita**. Cerrar el tramo de entrada dejaría colgando
nodos con demanda y sin camino al agua, que es justo lo que hace fallar a EPANET
con «unconnected node»; quitándolos, la red del turno es una red normal y los dos
motores la resuelven sin trato especial. Se elige motor por turno: el solver
interno si el recorte es ramificado —recortar puede dejar ramificada una red que
entera tenía mallas— y EPANET si no.

Las capas de cada turno son **copias en memoria**, no vistas del GeoPackage. Dos
vistas de la misma tabla enseñarían los mismos números, y lo que hay que comparar
son resultados distintos sobre los mismos elementos.
