# Fundo, subunidades y turnos

El fundo, las subunidades de riego y los turnos; dibujar subunidades, dividir el fundo en subunidades, líneas y plantas del cultivo, y turnos de riego con su cronograma.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Los términos

El modelo va de arriba abajo:

- El **fundo** es el polígono que delimita el proyecto: el terreno que se
  maneja junto. Un proyecto puede tener más de uno, cada uno con su caudal
  disponible.
- Dentro del fundo están las **subunidades de riego**. Cada subunidad se riega
  con una válvula y lleva su portalateral con sus laterales.
- Un **turno de riego** agrupa varias subunidades que se riegan a la vez. Un
  fundo de 32 subunidades puede regarse, por ejemplo, en cuatro turnos de ocho
  subunidades.

Hasta la 0.58 el plugin llamaba «sector» a la subunidad y «predio» o «lote» al
fundo. Los proyectos hechos con esas versiones abren igual: las tablas del
GeoPackage conservan sus nombres (`riego_sectores` para las subunidades,
`riego_lotes` para los fundos), y en la leyenda las capas nuevas se ven como
«Subunidades de riego» y «Fundo». La capa que el plugin calcula desde la red
(`riego_subunidades`) se ve como «Área regada por portalateral».

El plugin reconoce sus capas por la tabla del GeoPackage de la que salen, así
que puede renombrarlas en la leyenda. Una capa propia que se llame igual, por
ejemplo un «Fundo» con el lindero del terreno en otro GeoPackage, no se toma
por la del plugin.

## El fundo, las subunidades y los turnos en el proyecto

El orden es de arriba abajo:

- El **fundo** va en la capa `riego_lotes`, con su nombre, cultivo y área.
- Dentro del fundo están las **subunidades de riego**, en `riego_sectores`.
  Cada una guarda en su campo `lote` el fundo del que salió.
- Cada subunidad lleva su **portalateral** con los laterales que cuelgan de su
  misma entrada (hidrante o válvula). Un hidrante puede servir a dos
  subunidades, con una válvula cada una: si de él salen dos portalaterales
  hacia subunidades distintas, el plugin los cuenta como dos subunidades
  («SU-P02-S05» y «SU-P02-S06»), con su válvula en el metrado, su caudal y su
  turno. Si las dos ramas van a la misma subunidad (el hidrante al centro del
  portalateral), es una sola.
- Un **turno de riego** junta las subunidades, de uno o más fundos, que se
  abren a la vez.

**Fundo y subunidades ▾ → Área regada por portalateral** dibuja en `riego_subunidades` el
área que riega cada portalateral, con su nombre (S1-1, S1-2), subunidad, fundo,
hidrante, emisores, caudal y área. Se rehace desde la red cada vez: no se
dibuja a mano. Como cada subunidad lleva un solo portalateral, lo normal es que
esa área coincida con ella. La forma sale de los laterales: se cierran los
huecos entre ellos y se amplía media separación hacia fuera, la franja que
riega el lateral del borde, y se recorta al polígono de la subunidad en que
caen sus emisores. Si una subunidad se partió con la herramienta de QGIS, las
piezas quedan con el mismo id y cuentan como una sola subunidad; **Revisar
fundos y subunidades** lo avisa, y si eran subunidades distintas **Fundo y subunidades ▾
→ Separar subunidades con el mismo id** da a cada pieza el suyo (L1-S7a,
L1-S7b…, de norte a sur y de oeste a este) y vuelve a medir su área, que la
herramienta de QGIS deja copiada de la pieza original. Se deshace con Ctrl+Z.
La separación se mide en la propia área regada, así que vale también con dos
laterales por línea. Los turnos usan esa área en vez de estimarla por número
de emisores.

**Fundo y subunidades ▾ → Dibujar fundo** dibuja como la subunidad: un clic por vértice,
clic derecho para cerrar, longitud tecleada, Mayús para el azimut y
autoensamblado. **Copiar fundos de otra capa…** los trae del catastro, del
plano del fundo o de un shapefile, con el nombre y el cultivo desde los campos
que elija. Un proyecto nuevo trae la capa; en uno anterior se crea sola la
primera vez.

**Autoensamblado.** La capa de fundos engancha siempre, como la red y las
subunidades. Al dibujar un fundo se engancha además a todas las capas
encendidas en el mapa (catastro, caminos, drenes, hitos), leyendo solo la parte
que se ve y dejando fuera las apagadas. Con la casilla *Enganchar también a las
demás capas* del panel pasa lo mismo con todas las herramientas de dibujo.

Con fundos, **Dividir el fundo en subunidades** parte el fundo donde empieza la
línea de referencia y el fundo **se queda**: las subunidades llevan su nombre y
se llaman, si no se pone otro prefijo, como el fundo seguido de S1, S2…, para
no chocar con las de otro fundo. Volver a dividir el mismo fundo ofrece
reemplazar las subunidades que ya tenía, sin tocar las de los demás. Una
subunidad dibujada a mano dentro de un fundo también lleva su nombre, y una que
no lo tenga se ubica por su posición.

## Subunidades de riego

Una subunidad es lo que se abre con una válvula: su lindero decide **hasta
dónde llega cada lateral** y, cuando el portalateral se traza por el borde,
**de qué lado salen**. Se guarda en la capa de polígonos `riego_sectores`
(campos `id`, `nombre`, `cultivo`, `turno`, `area_ha`, `retiro_m`, `notas` y,
desde la 0.32, `orden`).

Sirve cualquier capa de polígonos del proyecto que tenga `id`, `nombre` y
`area_ha`; también se puede dibujar dentro del plugin, y el área en hectáreas se
calcula sola.

**Qué cambia al dibujar un portalateral con una subunidad activa:**

- El largo del panel pasa a ser un **máximo**. Cada lateral se mide contra el
  lindero por separado: en una parcela irregular unos salen de 90 m y otros de
  40, sin recortar nada a mano.
- **Laterales: automático** decide el lado por la subunidad. Portalateral por el
  lindero → laterales solo hacia adentro. Portalateral por el medio de la
  parcela → a los dos lados. Izquierda y derecha se siguen midiendo en el
  sentido en que usted dibuja, pero ya no hace falta pensarlo.
- Las salidas del portalateral que no alcanzan a poner ni un emisor dentro de
  la subunidad se omiten, y el portalateral termina en la última que sí riega.
- El **caudal de cada tramo** se acumula con los emisores que de verdad se
  crearon, no con un largo nominal. Con laterales desiguales, esto es lo que
  hace que el telescópico salga bien.
- Todos los laterales de la subunidad comparten diámetro, dimensionado sobre el
  **más largo**. Un mosaico de diámetros sería correcto en el papel e imposible
  de comprar.
- El **retiro del borde** deja libre la calle, el dren o el cerco. El valor del
  panel manda; si está en cero se usa el `retiro_m` guardado en la propia
  subunidad.

La subunidad también recorta un lateral suelto dibujado a mano: se corta en el
lindero y avisa cuántos metros de los dibujados sobrevivieron. Un lateral que
empieza fuera de la subunidad no se genera.

El desplegable *Subunidad* tiene tres modos: **Automático** busca la subunidad
bajo el trazo (probando el punto medio y los extremos, y con 5 m de tolerancia
para el trazo hecho justo por el lindero); **(ninguna)** vuelve al largo fijo de
siempre; o se elige una subunidad por nombre. Si la subunidad está en otro CRS
que la red, se transforma antes de recortar.

Los huecos del polígono cuentan: un lateral que apunta a una isla de bosque o a
un reservorio dentro de la parcela se detiene en su borde.

### Dibujar una subunidad junto a otra

*Dibujar subunidad de riego* engancha a los vértices y bordes de la red y de las
subunidades que ya están. En el panel, el grupo **Capa de referencia** añade
otra capa a la que engancharse, y el grupo **Dibujo de la subunidad**, las
demás opciones:

- **Enganchar también a** (grupo *Capa de referencia*): otra capa de puntos,
  líneas o polígonos del proyecto, como el plano del CAD con la red principal,
  los linderos del catastro, los lotes de la plantación o los caminos. Se lee
  solo la parte que rodea lo que se ve en el mapa, aunque esté en otro sistema
  de coordenadas, y se vuelve a leer al mover el mapa. Así un catastro entero
  no frena el dibujo. Desde la 0.59.4 el grupo sale también con la tubería de
  conducción, el portalateral, el lateral y el fundo, y vale para todas: así
  se traza la matriz encima de la del plano del CAD.
- **Seguir el borde entre dos clics**: si dos clics seguidos caen sobre el
  borde de la misma subunidad (o del mismo polígono de la capa de referencia),
  se copian todos los vértices que hay entre ellos, por el camino más corto. La
  subunidad nueva comparte el lindero exacto con la vecina, sin huecos ni
  astillas, aunque el borde tenga cien vértices. El lado que cierra el
  polígono también lo sigue. Si una vez no se quiere, basta un clic fuera del
  borde.
- **Quitar lo que pise a otras subunidades**: al cerrar el polígono se le resta
  lo que se superpone a las subunidades existentes. Un emisor no puede ser de
  dos subunidades, y el reparto en turnos contaría dos veces su caudal. Si la
  resta parte el polígono, queda el trozo mayor y se avisa.
- **Longitud por lado**: cada lado mide eso, y la dirección la pone el ratón.
  También se puede teclear la medida sobre el mapa mientras se dibuja y
  pulsar Intro, como en un CAD: el vértice cae a esa distancia hacia donde
  apunta el cursor. Teclear 0 vuelve al dibujo libre.
- **Ajustar el azimut a múltiplos de 15°** (el paso se cambia): cada lado sale
  en una dirección redonda desde el norte, 0°, 15°, 30°, sin pulsar nada.
  Apagado, la dirección es libre y **Mayús** la ajusta mientras se mantiene
  pulsada. El cuadro junto al cursor enseña la medida y el azimut del lado.

**Ctrl** suelta la longitud y el azimut para ese clic: hace falta para cerrar
en una esquina o un nodo que no cae a distancia ni ángulo redondos, y entonces
vuelve el enganche. Un vértice que el ajuste movió fuera del borde enganchado
no cuenta para *Seguir el borde*.

### Copiar subunidades de otra capa

**Fundo y subunidades ▾** → *Copiar subunidades de otra capa…*, o el botón del grupo
Dibujo de la subunidad. Trae como subunidades de riego los polígonos de otra
capa: los lotes de la plantación, las parcelas del catastro, un shapefile del
topógrafo.

- Todos, o solo los seleccionados.
- El **nombre** y el **cultivo** pueden salir de un campo de la capa de
  origen; sin campo, cada subunidad se llama por su número (S01, S02…).
- Se pasan al sistema de coordenadas de la capa de subunidades. Las geometrías
  inválidas se corrigen.
- Un polígono de varias partes da una subunidad por parte (o, si se pide, solo
  la mayor).
- Se pueden añadir a las que hay o reemplazarlas.
- El **orden** sale de un campo de la capa de origen (el número de lote, por
  ejemplo) o de la posición, como en *Ordenar*.
- Al terminar se avisa si algún par de subunidades se superpone.

Todo se deshace con Ctrl+Z.

### El orden de las subunidades

**Fundo y subunidades ▾** → *Ordenar y numerar subunidades…* pone el campo `orden` de cada
subunidad y, si se pide, la renombra en ese orden (con prefijo y número de
inicio; los números llevan ceros, S01…S12, para que también se ordenen bien
como texto). Se puede cambiar también el `id`, pero si ya se repartieron
turnos, después hay que repartirlos de nuevo. El orden puede salir:

- **de un campo de la capa**, leído como se lee: S2 antes que S10, los números
  como números y lo vacío al final;
- **filas de norte a sur**, cada una de oeste a este, como se lee un plano;
- **en serpentina**: filas alternando el sentido, que es como se recorre el
  campo para abrir y cerrar válvulas;
- **columnas de oeste a este**, cada una de norte a sur;
- **de la más cercana a la más lejana a la fuente** de la red;
- **como están en la capa**.

Las filas se pueden **girar**: en una plantación con las calles a 30°, con un
giro de 30° las filas de subunidades siguen las calles. Dos subunidades van en
la misma fila si sus centros, medidos en perpendicular a la fila, no se separan
más de la mitad del alto típico de una subunidad. Cualquier modo se puede
invertir.

El orden es el de la lista de subunidades del panel, el de la ventana de turnos
y, si se pide, el de los turnos mismos (ver más abajo).

### Diseñar las subunidades de un área

**Fundo y subunidades ▾** → *Diseñar subunidades…* propone
en cuántas subunidades dividir el área elegida y dónde va el portalateral de
cada una, con su propia válvula, en lugar de dibujar y luego verificar. Toma
del panel Diseño el emisor y su separación, la de las líneas, los laterales por
línea, el material del lateral y el del portalateral.

- **La dirección de los laterales** es el rumbo de las filas del cultivo, en
  grados desde el norte y en sentido horario (de 0 a 180°, porque 57° y 237° son
  la misma línea); al lado se ve el del portalateral, perpendicular. *Tomarlo
  del área* lo saca de las líneas de siembra que haya dentro del área o, si no
  hay, de su lado más largo. *Trazar en el mapa…* cierra un momento la ventana
  para marcarlo con dos clics sobre una calle, un camino, un dren o un lindero,
  con el autoensamblado a la capa de referencia y a la red y Mayús para ajustar
  a múltiplos de 15°; la ventana vuelve con la dirección puesta y lo demás como
  estaba. Esc vuelve sin cambiar nada. El campo muestra cuatro decimales, y
  mientras no se escriba otro valor se usa el ángulo trazado con todos los
  suyos. Al cambiar la dirección se borran las opciones calculadas, que eran
  para la de antes.
- **El lateral, como mucho**: el diámetro más grueso que se quiere instalar (por
  defecto, el mayor de unos 17 mm interiores). Sin tope, el dimensionado llega a
  mangueras de 32 o 40 mm con tal de cumplir, que nadie instala.

El área se parte en **franjas** a lo largo de las líneas, y cada franja lleva
su portalateral, perpendicular a ellas: **por el borde** (laterales hacia un
lado, del ancho de la franja) o **por el centro** (hacia los dos lados, de la
mitad). Se busca el menor número de franjas con el que el lateral más largo
cumple su parte de la variación de presión, y una alternativa con una franja
más. Cada portalateral se prueba alimentado **por un extremo** o **por el
centro** (dos ramas desde el mismo hidrante), telescópico, y se parte en el
menor número de subunidades con el que cumple la suya. Con modelo de elevación
cuentan los desniveles.

La tabla compara las opciones: si cumple, subunidades, lateral más largo y su
tubería con su ΔH contra la admisible, diámetros del portalateral, metros de
cada tubería y el costo (o el material, sin precios). Viene primero la que
cumple y cubre el área al menor costo. *Dibujar la opción elegida* traza todos
sus portalaterales con sus laterales y emisores, en un solo Ctrl+Z; las dos
ramas de un portalateral alimentado por el centro cuelgan del mismo hidrante.
Después hay que conectar cada hidrante a la red con una tubería.

## Dividir el fundo en subunidades

Un fundo no se riega entero: se parte en subunidades que se agrupan en turnos,
y de ese reparto salen el caudal de diseño y el horario. Hacerlo a mano con la
digitalización de QGIS es media tarde y sale torcido.

**La dirección la pone usted.** Se dibuja con dos clics una línea de referencia
(la calle de palmas, el camino, el dren) empezando *dentro* del fundo que
quiere partir, y toda la rejilla sale paralela a ella. El cálculo se hace en un
sistema girado en el que esa línea es el eje, así que las subunidades quedan
alineadas con lo que hay en el campo y no con el norte, que casi nunca sirve.

El tamaño lo fija uno de tres criterios:

| Criterio | Qué hace | Papel de la línea |
|---|---|---|
| Número de subunidades | La subunidad entera mide *fundo ÷ N* | Solo la dirección |
| Superficie por subunidad | La subunidad **entera** mide lo pedido | Solo la dirección |
| Separación entre cortes | Cortes cada tantos metros | **La línea es un corte** |

Lo que se pide es siempre el tamaño de la **subunidad entera**, no un promedio.
Las del borde salen menores, y la que recibe un retal no pasa de la entera más el
**tope al fundir** (15 % por omisión). Esa asimetría es deliberada: la subunidad
manda el caudal del hidrante, y equivocarse por exceso deja el hidrante corto.
Hasta la 0.90.1 la fusión no tenía tope: con los retales al 50 %, una subunidad
salía un 40 % mayor que las demás. Ahora un retal se une a la vecina sana con la
que queda menor y solo si cabe; el que no cabe en ninguna se queda como
subunidad propia y se avisa.

### Superficies iguales

Con «superficies iguales» los cortes ya no van igualmente espaciados: se mueven
para que **todas las subunidades midan lo mismo**, y una franja sale más ancha
donde el fundo es más estrecho. Se cortan primero las columnas, cada una con la
superficie de sus subunidades, y luego cada columna en sus filas (que no tienen
por qué alinearse de una columna a otra). Sale justo el número pedido, o el
fundo entre la superficie pedida. Es lo que conviene cuando cada turno tiene que
llevar el mismo caudal. Con separación fija no se puede: ahí los cortes los fija
la separación.

### Del diseño agronómico: subunidades por turno

Con el diseño agronómico aceptado, la ventana muestra sus turnos y el caudal por
hectárea, y propone el número de subunidades: **turnos × subunidades por turno**,
con las subunidades por turno justas para que ninguna válvula pase del **caudal
máximo por válvula** (10 L/s por omisión). En la uva: 48 ha en 4 turnos a
5.09 L/s·ha son 61 L/s por turno; con válvulas de 8 L/s salen 8 por turno, 32
subunidades de 1.5 ha y 7.6 L/s. La primera vez se aplica sola, con superficies
iguales; después, el botón «Usar» la vuelve a poner.

### El largo del lateral

Los laterales corren a lo largo de la línea de referencia, así que la subunidad
no puede medir por ahí más de lo que admite un lateral. La ventana lo calcula
con el emisor y la separación del panel, la manguera más gruesa de las finas
(hasta 17.6 mm de diámetro interior) y la parte de la tolerancia de presión que
va al lateral, en terreno plano, y se puede corregir. Con el portalateral al
centro la subunidad puede medir dos laterales; por el borde, uno. Los repartos
que pasan del largo no se eligen; si alguna subunidad lo pasa igual (con
separación fija, o en franjas), se avisa.

### La dirección y los números

Dos clics en el mismo punto, sin trazar línea: la dirección sale de las líneas
de siembra que haya en el fundo o, si no hay, de su lado más largo. En la
ventana se puede pasar de una a otra.

«Numerar desde la fuente» pone S1 en la subunidad más cercana al reservorio,
tanque o bombeo de la red y sigue en zigzag por filas, como va la tubería.

### Varias carreteras

Al dibujarlas, al terminar cada una se pregunta si hay otra. De una capa de
líneas se toman todas las seleccionadas (o todas, hasta 50), y se pasan del CRS
de esa capa al de la red (antes se usaban tal cual). Desde la 0.93 se ponen
antes de aceptar y entran en la vista previa.

### Turnos al partir y diseño en seguida

Con el diseño agronómico aceptado, «Turnos al partir» escribe el turno de cada
subunidad nueva en el campo `turno`, con los turnos del diseño agronómico y en el
orden de la numeración: **consecutivos** (las vecinas riegan juntas) o
**alternados** (T1, T2, T3, T1…, que reparte el caudal por toda la matriz). La
vista previa colorea cada subunidad con su turno. Si el número de subunidades no
es múltiplo de los turnos, se avisa. El horario se sigue poniendo en «Turnos de
riego».

«Al terminar, diseñar las subunidades nuevas» abre el Diseño automático con las
subunidades recién creadas ya marcadas, y sus laterales van en la dirección del
reparto (no en la que se adivinaría del polígono). Hace falta la fuente en la red.

### Carreteras en la vista previa

Las carreteras se ponen antes de aceptar: «Dibujar…» aparta la ventana, se traza
cada carretera (clic derecho para terminar, y se pregunta si hay otra) y la
ventana vuelve con ellas restadas en la vista previa; «Elegir…» las toma de una
capa de líneas. «Quitar» las borra. Con superficies iguales, si una carretera
parte el fundo, cada parte se reparte por separado (ninguna subunidad queda a
caballo de la carretera): iguales dentro de cada parte y, entre partes, con la
diferencia que obliga repartir números enteros.

### Vista previa y metros de verdad

La ventana calcula el reparto mientras se cambian las opciones y lo dibuja en
el mapa, con cuántas subunidades salen, de qué tamaño, los retales que no se
pudieron fundir y las que salen como tiras (más de 4 veces más largas que
anchas). Nada se escribe hasta aceptar.

Si la capa está en grados o en Web Mercator (EPSG:3857), el reparto se hace en
la zona UTM del fundo y las subunidades vuelven a la capa: la superficie, la
separación y el ancho de las calles son metros sobre el terreno. Hasta la 0.90.1
se medía en la capa, y en Web Mercator cada subunidad salía un 3 % mayor a 8° de
latitud (más cuanto más lejos del ecuador).

Costó una versión aprenderlo. Hasta la 0.14.1, pedir subunidades de 1.5 ha en
un fundo de 45.44 ha daba interiores de **1.9**: se calculaba cuántas
subunidades tocaban (30) y se partía el **marco** en 30 celdas. Pero el marco es
el rectángulo que envuelve al fundo, y un fundo irregular no lo llena: con el
fundo ocupando el 80 % del marco, cada celda salía a 1.9 y solo el *promedio*
daba 1.5. Ahora se fija la superficie de la celda y de ahí salen los cortes: del
fundo se saca cuánto mide una subunidad, del marco cuántas celdas caben.

### La forma manda sobre el número

Solo se admiten repartos cuya celda quede dentro de una relación de lados de
**2.5** (una subunidad de 1.5 ha puede ir de 78×195 m a 195×78, holgura de
sobra para adaptarse a un fundo alargado) y entre esos se elige el que más se
acerque a lo pedido. Cuando el reparto exacto da celdas razonables se respeta:
ocho subunidades en un fundo de 400×200 siguen siendo ocho, 4×2 de 100×100.

Esa prioridad se aprendió por las malas. La 0.14.1 prometía respetar el número
**exactamente**, y funcionaba mientras ese número era el que tecleaba el
usuario. Al corregir la superficie por subunidad dejó de serlo: pasó a ser una
cuenta derivada —cuántas celdas del tamaño pedido caben en el marco— y respetar
exactamente una cuenta derivada obliga a factorizarla. En un fundo real salían
justo **46** celdas, y 46 solo se factoriza como 2×23: el único reparto exacto
era 23×2, tiras de 50 × 300 m. Sobre la ortofoto se veía un peine.

Un 5 % de diferencia en la cuenta se absorbe en los turnos; una subunidad de
veinte metros de ancho no se riega. Por eso la ventana dice «unas 30
subunidades» y no «30»: el número es un objetivo, no un contrato, y decirlo es
parte de no sorprender a nadie.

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
corren en la dirección de la línea y las que la cruzan— y se descuentan de las
subunidades. **La superficie que se pide es la de la subunidad sembrada**, sin
la calle: es la que manda para la dosis y para el caudal del hidrante, y es la
que se lee en la etiqueta del plano, así que la rejilla se separa lo necesario
para que, quitadas las calles, quede lo pedido.

Las calles solo se comen media anchura a cada lado de los cortes **interiores**.
El borde del marco no es una calle: es el lindero, y descontar allí media calle
dejaría las subunidades del borde separadas del alambre por una calle que no
existe.

Se guardan en su propia capa —`riego_calles`, en el mismo GeoPackage— con tipo,
dirección, ancho, largo y superficie, porque se miden: metros de afirmado,
superficie que deja de sembrarse, y por dónde puede ir la matriz. El total es la
**unión** y no la suma: dos calles que se cruzan comparten el cuadrado del
cruce, y sumarlas lo contaba dos veces.

### La carretera principal

Se puede trazar sobre el mapa al aceptar la ventana, o tomar de una capa de
líneas ya cargada —con la opción de usar solo lo seleccionado, porque una capa
de vías puede traer media región—. Se resta del fundo **antes** de la rejilla,
de modo que las subunidades nacen ya a cada lado y no partidas después, y se
guarda como una calle más.

Su corredor se construye con extremos planos y juntas a inglete. Con las juntas
redondeadas que trae `buffer` de fábrica, un cruce deja triangulitos de
subunidad entre dos calles que en el campo no existen.

Añadirla destapó un fallo que llevaba ahí desde el principio: el marco de la
rejilla se medía sobre la parte **mayor** del fundo. En cuanto la carretera lo
partía en dos, media finca se quedaba sin una sola celda — sin error y sin
aviso, simplemente faltaba la mitad. Un fundo con dos cuerpos separados por una
quebrada tenía el mismo problema.

### Los retales del borde

La rejilla es **regular**: las subunidades interiores salen todas idénticas y
las del borde son los recortes que deja el lindero. Un recorte de 0.2 ha no
merece un hidrante, así que por debajo de un porcentaje ajustable (25 % de
fábrica) se funde con la subunidad contigua, con la mayor de sus vecinas.

La referencia para decidir qué es un retal es la celda **mayor** y no la
mediana: recortar contra el lindero solo puede quitar superficie, nunca
añadirla, así que la mayor es una celda que el lindero no tocó. Con la mediana
—que fue el primer intento— un fundo con muchos bordes tiene ya un recorte por
mediana, el umbral se hunde y no se funde nada.

Las subunidades se numeran por filas para que S1 caiga siempre en el mismo
sitio, heredan el cultivo y el retiro del fundo, y el original se borra al
partirlo (hay casilla para conservarlo).

### Por qué el recorte lo hace GEOS

Cortar cada celda contra el lindero se le deja a `QgsGeometry.intersection`. Un
recorte escrito a mano —Sutherland y Hodgman, que es lo que uno escribiría—
funciona con polígonos convexos y devuelve figuras con puentes en los cóncavos
**sin avisar**, y un fundo de riego rara vez es convexo: tiene la mordida de una
quebrada, un camino que lo cruza, a veces un hueco.

El reparto de trabajo es el mismo que con EPANET: la decisión en Python y
probada aparte, la geometría fina en la biblioteca que está para eso. Las
pruebas del recorte usan **shapely**, que por dentro es el mismo GEOS que usa
QGIS, y comprueban la invariante que lo resume todo (la suma de las subunidades
es el fundo) con lindero en L y con la línea girada.

## Líneas y plantas del cultivo

Botón *Líneas y plantas del cultivo*, en la barra.

### Dibujar la subunidad y sembrarla de una vez

**Fundo y subunidades ▾** → *Subunidad con líneas y plantas* hace las dos cosas en un solo
gesto:

1. Se dibuja el lindero de la subunidad con la misma herramienta que *Dibujar
   subunidad de riego* y con el mismo autoensamblado: la red, las subunidades
   vecinas, las líneas y plantas que ya existan y la capa de referencia del
   panel. También sigue los bordes compartidos y quita los solapes.
2. Al cerrar el polígono, se guarda como subunidad de riego.
3. Se abre la ventana del marco de plantación con esa subunidad marcada.

La dirección de las líneas es la del **primer lado** que se dibuja, así que
conviene empezar por un lado paralelo a las líneas de siembra: una calle o el
borde de la plantación. Si no, el ángulo se corrige en la ventana. Al aceptar,
se trazan dentro las líneas y las plantas.

Todo es un solo Ctrl+Z. Si se cancela la ventana del marco, la subunidad queda
guardada sin sembrar.

### Desde una línea de referencia

El marco de plantación es el plano que se lleva al campo: por dónde van las
líneas, a qué distancia queda cada planta y cuántas hay de verdad. El riego se
dibuja sobre él —el lateral va por la línea de plantas y el gotero al pie de
cada una—, así que tenerlo en el proyecto ahorra medirlo dos veces.

Se dibuja con dos clics una **línea de referencia** dentro de la subunidad que
quiere sembrar, igual que en *Dividir el fundo en subunidades*: esa línea marca
la dirección de las filas y todo el marco sale paralelo a ella. Luego la
ventana pide lo de siempre (marco, separación entre líneas, separación entre
plantas y las dos distancias al borde) y enseña la cuenta **antes** de
hacerla: «Marco de 9 × 7.8 m: 142 plantas/ha. Hasta 1 480 plantas en 37
líneas». Va con «hasta» a propósito, porque esa es la cuenta de los marcos
enteros y una subunidad nunca llena su rectángulo.

### Una, varias o todas las subunidades

Arriba del todo, la ventana trae **la lista de subunidades con casillas**, con
su superficie, su cultivo y su retiro; viene marcada la del primer clic y hay
dos botones, *Todos* y *Ninguno*. Sembrar el fundo entero es un caso tan normal
como sembrar una subunidad, y obligar a repetir el gesto veinte veces habría
sido la forma más segura de que nadie lo usara. La cuenta de abajo sigue a lo
marcado, así que antes de aceptar se ve cuántas plantas van a salir en total.

Dos maneras de repartir el replanteo entre las subunidades elegidas:

| Rejilla | Qué hace | Cuándo |
|---|---|---|
| **Continua** | Un solo replanteo sobre el marco que envuelve a todas; cada subunidad se queda con el trozo que le toca | Una plantación con calles internas: las filas siguen de largo y solo las corta el lindero |
| **Cada subunidad desde su lindero** | Cada una mide sus distancias al borde desde su propio lindero | Subunidades independientes, con caminos por medio, que se siembran por separado |

La diferencia se ve en el primer camino: con la rejilla continua, las plantas
de la subunidad de enfrente caen en la **prolongación** de las de la anterior,
y esa es la línea de vista que uno espera al mirar una palmera a doscientos
metros. Con la otra, cada subunidad vuelve a empezar la cuenta y las filas
quedan desfasadas.

**Lo que trae cada subunidad manda.** Si en la capa dice que se retiran 3 m del
lindero, es porque allí hay un dren o un camino, y eso no lo sabe quien teclea un
número para todo el fundo; igual con el cultivo. El retiro y el cultivo de la
ventana valen para las subunidades que no traigan nada guardado.

La densidad que se devuelve al diseño agronómico es la del **conjunto**: todas
las plantas contadas entre todas las hectáreas de las subunidades elegidas. Una
subunidad con mucho retiro baja la media, que es justo lo que tiene que pasar
cuando lo que se está calculando es el caudal de la bomba.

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
subunidad, cultivo, marco, largo y cuántas plantas le tocaron) y `riego_plantas`
(subunidad, cultivo, línea y orden dentro de la línea). **Cada línea y cada
planta llevan la subunidad a la que pertenecen**, que es de donde salen luego
el hidrante y el turno. Cada una se puede apagar en la ventana; con cien mil
plantas, la capa de líneas sola ya sirve para replantear y pesa mil veces
menos.

### El recorte manda, y no se prueba planta por planta

El marco se traza sobre el rectángulo girado que envuelve a la subunidad y
después se **recorta contra el lindero con GEOS**, que es quien sabe de
polígonos cóncavos, con huecos y en varias partes. El `retiro_m` de la
subunidad se aplica encogiendo el polígono, que es lo que de verdad significa
«a tantos metros del borde» en un terreno que no es un rectángulo.

Las plantas **no** se prueban una a una contra el polígono. Serían cien mil
pruebas de punto en polígono y no hacen falta: la línea ya está recortada, así
que cada trozo que quedó dice exactamente entre qué distancias hay terreno, y
basta comparar números. En un fundo de treinta hectáreas eso es la diferencia
entre un segundo y varios minutos. La prueba, en cambio, sí las comprueba una a
una con shapely: el atajo tiene que dar el mismo resultado que la pregunta
directa, y si algún día dejara de darlo, se vería.

La cuenta previa tampoco replantea nada: saber cuántas plantas caben es una
división, y hacerla aparte permite decir que un marco no cabe **antes** de
reservar memoria para él. Un marco de cinco kilómetros con cinta de riego da
cincuenta millones de posiciones: construirlas para luego decir que son
demasiadas eran cinco segundos y dos gigas, que dentro de QGIS no es un aviso
sino un cuelgue. Por lo mismo, de una rejilla continua solo se construye lo que
cae dentro de cada lindero: el camino que hay entre dos subunidades no se
replantea para tirarlo después, y dos huertos a un kilómetro no disparan el
tope por la superficie que hay entre ellos.

### El puente con el diseño agronómico

Va en los dos sentidos. La ventana **abre con el marco que ya tenga puesto en
Agronomía** —teclearlo dos veces es la forma más segura de que un día no
coincidan— y, al sembrar, le devuelve la **densidad realmente contada**: plantas
por hectárea de la subunidad, no la división del marco.

La diferencia no es cosmética. En una subunidad irregular el recorte se come más
del diez por ciento de lo que promete el marco, y esa cifra multiplica al caudal
por planta: es el caudal por hectárea, o sea el de la bomba. La dosis de cada
planta no cambia, porque su marco sigue siendo el mismo y el suelo que explora
también; lo que cambia es cuántas hay que regar a la vez.

La ventana de Agronomía lo dice cuando está usándola —«86 plantas/ha **contadas
en el plano** (el marco daría 100)»— y la olvida en cuanto alguien cambia el
marco a mano: unas plantas contadas con 10 × 10 no describen un 9 × 9, y seguir
usándolas sería mentir con un número preciso.

De paso, esa ventana **ya no se vacía al cerrarse**: vuelve a abrirse con lo que
se tecleó, clima incluido. Rellenar doce meses de lluvia para que se borren al
cerrar es de las cosas que hacen que un cálculo se haga una sola vez.

## Turnos de riego

*Calcular → Turnos de riego…*

Una red casi nunca riega entera a la vez: no habría caudal para tanto. Se parte
en **turnos** (grupos de subunidades que sí riegan juntas) que se van
sucediendo dentro de la jornada. De ahí salen las dos cifras que mandan en el
resto del proyecto:

- el **caudal de diseño**, que ya no es el de toda la superficie sino el del
  turno más exigente: es lo que se le pide a la bomba y lo que dimensiona la
  matriz;
- el **horario**, que dice si el riego cabe en las horas disponibles.

### El reparto

**Qué se reparte.** Con *Repartir: por subunidad*, cada fila de la tabla es una
subunidad dibujada y cada turno abre las válvulas de varias de ellas. Con
*Repartir: por portalateral (área regada)*, cada fila es el área que riega un
portalateral, con su subunidad y su fundo; su caudal es el de sus emisores y su
área, la parte de la subunidad que le toca por número de emisores, y se llama
como su subunidad seguida de 1, 2… (S1-1, S1-2). Como cada subunidad lleva un
solo portalateral, lo normal es que los dos repartos den lo mismo; se separan
cuando una subunidad tiene más de un portalateral, y entonces un turno puede
juntar portalaterales de subunidades distintas. Al aplicar, el campo `turno` de
cada subunidad dice en qué turnos riega (T1, T3), y el cálculo turno por turno
cierra lo que no riega. Por subunidad se pinta por turno la capa de
subunidades; por portalateral se rehace la capa «Área regada por portalateral»
con el turno de cada área y se pinta esa.

**Con varios fundos**, la casilla *Turnos por fundo* reparte cada fundo en sus
propios turnos y con su propio reloj, como si cada uno tuviera su cabezal:
todos arrancan a la hora de arranque y cada uno con el caudal disponible. Los
turnos se numeran seguidos en todo el proyecto y en el cronograma se ven como
«A · T1». Si los fundos comparten cabezal y caudal, desmárquela. Ojo: los
turnos de fundos distintos riegan a la misma hora. El plan dice cuánta agua
corre a la vez en el momento más cargado, que es el caudal de diseño si los
fundos comparten matriz o bomba, y el cálculo turno por turno abre a la vez
los turnos que coinciden en el horario, así que la presión de cada uno ya
cuenta con lo que gastan los demás.

Se fija el **caudal disponible** —el de la fuente o el de la bomba— y salen los
turnos que hagan falta para no pasarse, equilibrados entre sí. También se puede
marcar *Fijar el número de turnos* y entonces manda el número —el que sale del
diseño agronómico, por ejemplo— y el caudal solo se reparte lo mejor posible.
Desde la 0.100 todo lo que decide el reparto lo rehace al momento, sin pulsar
*Repartir automáticamente*: cambiar el número fijado (de 9 a 4 turnos), el caudal
disponible (sin número fijo), el objetivo o *Seguir el orden*. Al marcar *Fijar*
el número parte de los turnos de ahora, así que marcarlo no cambia nada hasta
que se toca; al desmarcarlo vuelven los que pida el objetivo.

La **jornada** sale del diseño agronómico aceptado; sin él, de los parámetros
del proyecto. Debajo se ve lo que dice el diseño (jornada, turnos y horas por
turno, intervalo) y, si aquí se cambia la jornada, que el reparto usa la de
aquí y el diseño agronómico no cambia. Si con el caudal disponible salen otros
turnos que los del diseño, el resumen lo dice.

Al **Aplicar**, el diseño agronómico toma el reparto (desde la 0.101): si tiene
otro número de turnos, quedan fijados en él («Turnos: Fijar» en Sistema y
operación) y se rehacen la superficie y el caudal por turno; si es el que cabe
en la jornada, el diseño vuelve a «los que quepan». Si aquí se cambió la
jornada, también pasa al diseño. El mensaje dice qué cambió. Con «Turnos por
fundo» no se toca, porque cada fundo tiene los suyos.

**Agrupar** (desde la 0.108) dice cómo se juntan las unidades en cada turno,
además de igualar el caudal. El número de turnos es el mismo en todos:

- **Solo igualar el caudal**: lo de siempre.
- **Presión parecida**: junta las de exigencia parecida, para que las curvas del
  sistema de todos los turnos queden juntas y no haya que estrangular con la
  reguladora las que están cerca de la bomba. La exigencia de una unidad es la
  cota más alta de sus emisores más 1.5 m por cada 100 m de conducción desde la
  fuente hasta ella: no es su ADT, que depende del turno, pero ordena bien
  (la que está más alta o más lejos pide más). Las unidades se ordenan por
  exigencia y se parten en tramos seguidos, parejos en caudal.
- **Un turno por ramal**: cada turno sale, en lo posible, de un solo ramal de
  la conducción. Se abre un solo sector, pero ese ramal lleva todo el caudal del
  turno.
- **Repartir entre ramales**: cada turno toma un poco de cada ramal, de modo que
  ninguna secundaria lleve mucho caudal en ningún turno y salga más chica. El
  reparto minimiza a la vez los cuadrados de los caudales de los turnos y los de
  lo que cada ramal lleva en cada turno.

El **ramal** de una unidad es el tramo por el que su agua sale del primer punto
donde la conducción se divide; las que cuelgan antes de esa división son del
«tronco». Si la conducción no se divide, no hay ramales y las dos opciones de
ramal quedan desactivadas. La tabla muestra la exigencia y el ramal de cada
unidad, y el resumen dice lo que dio el criterio: cuánto varía la exigencia
dentro de los turnos, o el mayor caudal que lleva cada ramal en algún turno.
Con *Seguir el orden de las subunidades* marcado manda el orden.

El **Objetivo** del reparto automático puede ser otro:

- **El menor caudal que quepa en la jornada**: tantos turnos como entren en la
  jornada y los días del ciclo, que es la menor punta posible y con ella la
  bomba, el cabezal y la matriz más chicos, a cambio de regar más horas. A igual
  punta se prefieren menos turnos.
- **El mejor rendimiento de la bomba**: el número de turnos cuyo caudal punta
  cae más cerca del punto de mejor rendimiento de la bomba del panel. Necesita
  la curva de rendimientos en la ficha de la bomba; dice el rendimiento con que
  quedaría y avisa si ningún reparto que quepa se acerca. «Acercarse» se mide en
  rendimiento, no en caudal: cerca del mejor punto la curva es plana, y solo se
  avisa si se pierden más de 5 puntos (la bomba es grande o chica para la red).

Los dos respetan el caudal disponible si se da y el tiempo de riego. Con turnos
por fundo cada fundo se reparte por su caudal y el objetivo no se aplica.

Es el problema clásico de repartir en cajas con capacidad, que es NP-duro: no se
busca el óptimo sino un reparto bueno, **reproducible y explicable**. Se prueban
dos arranques —primer ajuste decreciente y «a la que menos lleva»— y se mejoran
con una búsqueda local que minimiza la suma de cuadrados de las cargas, que baja
a la vez el pico y la dispersión. Todo determinista: los mismos datos dan siempre
el mismo reparto, y cambiar el orden de la capa no cambia el proyecto.

Los dos arranques hacen falta. El primer ajuste no consigue meter seis
subunidades de 4, 4, 3, 3, 3 y 3 L/s en dos turnos de 10 (llena el primero con
4+4 y deja un 3 fuera) aunque 4+3+3 y 4+3+3 quepan de sobra.

Una subunidad que sola ya se pasa del caudal disponible se lleva su turno,
porque no hay otra, y se avisa de que hay que partirla o subir el caudal.

**Seguir el orden de las subunidades.** Con esa casilla, cada turno riega
subunidades **seguidas** en el orden de la capa: el turno 1 las primeras, el 2
las que vienen detrás, que es lo práctico cuando las válvulas se abren una tras
otra recorriendo el campo. Con caudal disponible salen los menos turnos
posibles y, con ese número, se reparten lo más parejos que permite el orden.
Con el número de turnos fijado, se parte la lista en ese número de tramos
seguidos con el menor pico posible (partición lineal, comprobada contra la
fuerza bruta).

### La tabla se edita

El reparto automático no sabe que la subunidad 7 está al otro lado del río ni
que la caseta de válvulas de las subunidades 2 y 3 es la misma. Se propone, y
usted decide: la columna **Turno** de la tabla es editable y cada cambio rehace
el cronograma al momento, con sus avisos. *Repartir automáticamente* vuelve a
empezar.

Al aplicar se escribe `T1`, `T2`… en el campo `turno` de la capa de subunidades
y se le pone un color por turno, así que el reparto sobrevive a cerrar QGIS.

### Turnos editados en QGIS

El campo `turno` también se puede cambiar a mano en QGIS (tabla de atributos o
calculadora de campos). Desde la 0.68.0 el diálogo **arranca con los turnos de
la capa** cuando los hay, en vez de repartir de nuevo, y los números se
respetan tal cual (si quedaron T1, T2 y T4, siguen siendo esos). De dónde salen:

- **Por subunidad**: el campo `turno` de la capa de subunidades de riego.
- **Por portalateral**: el campo `turno` de «Área regada por portalateral»; si un
  portalateral no lo tiene ahí, el de su subunidad cuando es uno solo (`T2`). Una
  subunidad con `T1, T3` tiene portalaterales en dos turnos y no se sabe cuál va
  en cuál: esos quedan sin turno.

Lo que quede sin turno no se riega, y el diálogo lo avisa. *Repartir
automáticamente* rehace el reparto; **Leer los turnos de la capa** vuelve a
poner los del campo. `T3`, `3` y `Turno 3` valen igual.

El *Diseño automático* también puede usarlos: con **Usar los turnos del campo
«turno» de las subunidades** marcado, cada hidrante riega en el turno de su
subunidad y la matriz se dimensiona con esos turnos; las subunidades sin turno
se reparten aparte con el caudal disponible.

### Los resultados son los de los turnos

Con los turnos repartidos y calculados, **Calcular con EPANET** (o el solver
interno) ya no presenta como resultado la red con todas las subunidades abiertas
a la vez: esa condición no se riega nunca, la bomba no la puede dar y sale con
presiones absurdas (en un caso real, −398 m con 244.6 L/s, cuatro veces el
caudal de un turno). Desde la 0.69.0 se calcula cada turno y la red que se
publica (capas de resultados, panel, revisión de subunidades, pérdidas,
presión nominal y golpe de ariete) lleva:

- en cada **emisor, lateral y portalateral**, la presión y el caudal **de su
  turno**;
- en la **conducción** que comparten varios turnos, el turno que **más caudal**
  le hace pasar (su condición de diseño) y, en sus nodos, la presión más baja
  de los turnos.

El **turno crítico** es el que demanda **más caudal y más presión** al cabezal:
el de mayor caudal por ADT (Q·ADT, la potencia que le pide a la bomba), con la
ADT de cada turno calculada para que su emisor más exigente tenga la presión
que requiere. Con caudales iguales manda el de mayor ADT; con ADT iguales, el
de más caudal. Es el mismo turno de diseño que usa *Calcular ADT*. No es
siempre el de menor presión: un emisor que pide menos puede quedar más bajo
sin ser el que manda, y cuando no coinciden el mensaje lo dice. Sin datos de
bombeo se elige el de menor margen sobre la presión requerida. La tabla de
turnos muestra el margen, la ADT y Q·ADT de cada uno.

Los turnos repartidos **se guardan en el proyecto** (.qgz): qué subunidad va
en qué turno, la unidad que se reparte (subunidad o portalateral) y las
opciones del horario (caudal disponible, jornada, hora de inicio, tiempo de
cambio, días del ciclo, turnos por fundo). Al abrir el proyecto otra vez, el
primer cálculo, *Predimensionar* o el *Programa de riego* los rehacen con las
subunidades que haya en las capas, y lo dicen en un mensaje; el panel de estado
los muestra como «guardados en el proyecto». Lo que tenga escrito el campo
`turno` de la capa manda sobre lo guardado (es lo que se edita a mano en QGIS);
lo guardado rellena las unidades que no lo tengan. Si lo guardado es de otras
subunidades (se volvieron a dibujar), se usa el campo `turno` y se avisa. Sin
nada guardado ni campo `turno` con dos o más turnos, se calcula la red entera.

El turno crítico se resalta con ★ y fondo rojo (rosado con letra roja oscura en el tema claro, rojo oscuro con letra clara en el oscuro) en la tabla de turnos, en el
recuadro de arriba del resumen y en los mensajes.
La tarjeta de caudal da el del turno que más lleva, y el mensaje dice cuánto
sería con todo abierto. Lo que no tiene turno no riega y queda sin resultado.
Con un solo turno, o sin turnos, se calcula como siempre.

### El cronograma

La duración de un turno es la de la **subunidad más lenta** del grupo: riegan a
la vez y el turno no acaba hasta que acaba la última. Entre un turno y el
siguiente se deja el *tiempo de cambio* —maniobra de válvulas, o cambio de
postura en aspersión—; después del último no, porque ese cambio ya es el de la
jornada siguiente. Si la suma se pasa de la jornada, se dice cuántas horas
faltan y qué tocar.

### El ciclo de riego y el tiempo disponible

Desde la 0.31 el reparto no tiene por qué caber en un solo día. El **ciclo de
riego** es el intervalo entre dos riegos de la misma subunidad: sale del diseño
agronómico (redondeado a días enteros) y se cambia en la ventana de turnos.
Con un ciclo de varios días, cada día se llena hasta la jornada y el turno
que ya no cabe pasa al día siguiente, a la hora de arranque. El cronograma
dice en qué día va cada turno, y el resumen cuántos días del ciclo se usan y
cuántas horas tiene el más cargado.

Si el riego no cabe ni en la jornada ni en los días del ciclo, el plugin
**busca con qué caudal cabría**. Más turnos piden menos caudal pero más horas:
prueba desde el mayor número de turnos hacia abajo y se queda con el primero
que entra en el tiempo, que es el que menos caudal pide. El aviso dice cuántos
turnos y cuántos L/s harían falta, para comparar con lo que da la fuente. Si ni
regando todo junto cabe, lo que falla es la jornada o el tiempo de riego.

Si sobran dos horas o más en la jornada y algún turno junta varias
subunidades, se dice también: con más turnos bajaría el caudal de diseño, y con
él la bomba y la matriz.

Cambiar la jornada, el ciclo, la hora de arranque o el tiempo de cambio
rehace el cronograma al momento, respetando el reparto de la tabla (con el
objetivo «el menor caudal», la jornada y el ciclo rehacen también el reparto,
porque deciden cuántos turnos caben). En el
análisis de costos, cada turno cuenta sus horas una vez por ciclo.

### El programa de riego

*Calcular → Programa de riego…* guarda en Excel lo que necesita el operador.
La hoja **Programa** tiene un renglón por turno, en el orden en que se riega:
día, turno, fundo, hora de inicio y fin, horas, caudal, área, lo que hay que
abrir (las subunidades o, si se repartió por portalateral, las áreas regadas
con sus hidrantes); si se calculó la red turno por turno, también la presión
mínima y el nodo crítico. La hoja **Válvulas** tiene una fila por subunidad o
por área regada con su turno y su horario, para llevarla al campo. La hoja **Resumen**, el plan y
sus avisos.

### Revisar fundos y subunidades

*Fundo y subunidades → Revisar fundos y subunidades* busca lo que hoy aparece tarde, al
repartir turnos o al leer el metrado: subunidades que se superponen (lo más
grave, porque un emisor del solape sería de las dos), subunidades que se salen
de su fundo o no están en ninguno, subunidades cuyo campo `lote` dice un fundo
y caen en otro, fundos que se pisan, portalaterales que riegan en dos
subunidades (su válvula abriría parte de la otra) y emisores fuera de toda
subunidad. El detalle va al panel Resultados, pestaña Informes.

### El cálculo turno por turno

Marcando *Calcular la red turno por turno*, cada turno se resuelve con la red
**recortada** a las subunidades que riegan, y cada uno se lleva su propia capa
de presiones y de velocidades en el grupo «Turnos de riego». Es lo que revela
que un turno de menos caudal deje sin presión una subunidad lejana, cosa que el
cálculo de la red entera no puede enseñar.

Para recortar **no vale mirar qué cae dentro del polígono**. Por una subunidad
puede cruzar la matriz que alimenta a las demás, y cerrarla dejaría medio
proyecto sin agua. La regla que se usa es topológica: *un nodo pertenece en
exclusiva a una subunidad si todos los emisores que cuelgan de él son de esa
subunidad*. Así la matriz que cruza queda fuera (aguas abajo tiene emisores de
varias subunidades) y el ramal que entra a la subunidad queda dentro. Una
subunidad alimentada por dos ramales sale bien igual, porque la regla no supone
que haya una sola entrada. Y un emisor suelto que no cae en ninguna subunidad
impide cerrar la tubería que lo alimenta, que es lo correcto: si se cerrara, se
quedaría sin agua en todos los turnos menos uno sin que nadie lo hubiera
pedido.

La subunidad no se cierra: **se quita**. Cerrar el tramo de entrada dejaría
colgando nodos con demanda y sin camino al agua, que es justo lo que hace fallar
a EPANET con «unconnected node»; quitándolos, la red del turno es una red normal
y los dos motores la resuelven sin trato especial. Se elige motor por turno: el
solver interno si el recorte es ramificado —recortar puede dejar ramificada una
red que entera tenía mallas— y EPANET si no.

Con turnos repartidos (o guardados en el proyecto), *Calcular con EPANET* y
*Calcular (solver interno)* **solo calculan los turnos**: la red con todas las
subunidades abiertas a la vez no se riega nunca, y simularla antes, como se
hacía hasta la 0.75, era trabajo para un resultado que luego se descartaba.
Además, cada turno copia solo la parte de la red que riega (antes copiaba la red
entera y tiraba el resto), la forma de la pérdida de los laterales
equivalentes se calcula una vez por caudal y no una vez por lateral, y las
capas de los turnos leen el GeoPackage una sola vez. En el caso de 48 ha el
cálculo pasó de unos 36 s a unos 19 s, con los mismos resultados. La etiqueta del cálculo dice el motor elegido y, si los turnos se
resolvieron con otro (el solver interno en los recortes ramificados), cuál. Si
los turnos no se pueden calcular, se avisa y se calcula la red entera como
antes.

Las capas de cada turno son **copias en memoria**, no vistas del GeoPackage. Dos
vistas de la misma tabla enseñarían los mismos números, y lo que hay que comparar
son resultados distintos sobre los mismos elementos.

### Del turno más exigente a la bomba

Con riego por turnos la bomba nunca ve la red entera: ve un turno cada vez.
Por eso, si los turnos están calculados, *Calcular ADT* ya no usa la red
completa. Calcula la ADT de cada turno sobre su propia red recortada y toma
como turno de diseño el que más potencia le pide a la bomba, el de mayor
caudal por altura. No basta con el de más caudal ni con el de más altura: un
turno lejano con poco caudal puede pedir más metros y uno cercano con mucho
caudal, más litros, y la bomba tiene que poder con los dos.

El panel muestra la ADT del turno de diseño desglosada, una tabla con la de
todos los turnos y el caudal y la altura máximos que tendrá que dar la bomba.
Debajo van las electrobombas del catálogo que cumplen (ver
[Bombas](bombas.md#selección-de-bomba-por-turnos)). Todo pasa a la memoria de
cálculo. Si se cambia la red después de calcular los turnos, hay que volver a
calcularlos: el panel lo recuerda.

## Turnos y diámetros

*Predimensionar* usa los turnos repartidos: cada tramo de la conducción se
dimensiona con el mayor caudal que lleva en algún turno (con los turnos
simultáneos abiertos también), no con la suma de todas las subunidades.
