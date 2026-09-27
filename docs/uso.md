# Guía de uso

La barra de herramientas, el flujo de trabajo, el dibujo y la edición de la red, y las capas de resultados.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## La barra de herramientas

Todo se lanza desde la barra **AGROFT Hidráulica**. El panel acoplable se quedó
con lo que hay que *rellenar* —emisor, separación, diámetros, curva de la bomba,
motor de cálculo, tolerancia del enganche— y la barra tiene lo que hay que
*hacer*. La separación es deliberada: dibujar un lateral requiere seis datos y
un clic, y tenerlos en el mismo sitio obligaba a bajar por el panel para
encontrar el botón.

```
[panel] │ sector  sectorizar  siembra  lateral  portalateral  tubería  emisor  reservorio  tanque  válvula  bomba │ [Proyecto ▾] [Edición ▾] [Análisis ▾]
```

Las once herramientas de dibujo van sueltas, porque son las que se usan con la
mano en el ratón; el resto se agrupa en tres menús para no ocupar media pantalla
de iconos. Todas las acciones están además en *Complementos → AGROFT
Hidráulica*, así que se les puede asignar un atajo de teclado desde
*Configuración → Atajos de teclado*.

| Menú | Contiene |
|---|---|
| **Proyecto** | Crear capas · Crear capa de sectores · Sanear topología · Muestrear cotas · Comprobar autoensamblado · Diseño agronómico · Curva de la bomba desde ficha técnica · Mejorar formularios |
| **Edición de la red** | Cambiar emisores por sector · Ajustar longitud · Repetir lateral · Borrar lateral · Invertir sentido · Partir tramo · Unir tramos |
| **Análisis** | Verificar red · Predimensionar · Turnos de riego por sectores · Calcular (interno) · Calcular con EPANET · Comparar DDA y PDA · Perfil longitudinal · Capas de resultados · Etiquetas y sentido del flujo · Cerrar las capas de resultados · Calcular ADT · Presión nominal y golpe de ariete · Metrado de materiales · Memoria de cálculo · Exportar .INP |

Los botones que dejan el ratón esperando un clic en el mapa —las once de
dibujo, más borrar, invertir, partir, unir y el perfil— se quedan hundidos
mientras están activos, y solo uno a la vez. Al pasar a cualquier herramienta de
QGIS se sueltan y el autoensamblado vuelve a como estaba.

El panel se abre y se cierra con el primer botón de la barra.

### Los iconos

Desde la 0.9.2 cada botón es una **tarjeta de esquinas redondeadas con el glifo
calado en claro**, al modo de RedRiego: el verde `#0D6B3F` y la tinta `#E6F7EE`
están muestreados de una captura de su barra, no elegidos a ojo.

Con una diferencia. RedRiego tiene diez botones y todos del mismo verde; AGROFT
tiene treinta, y una barra entera de un solo color deja de tener color:
encontrar *Perfil longitudinal* pasaría a depender solo de reconocer su dibujo.
Así que la tarjeta se tiñe según el menú al que pertenece la acción:

| Color | Qué agrupa |
|---|---|
| Verde `#0D6B3F` | Las siete herramientas de dibujo, las que van sueltas en la barra |
| Azul `#1D5C8A` | El panel y el menú **Proyecto** |
| Ámbar `#8A5A12` | El menú **Edición de la red** |
| Morado `#5B2E86` | El menú **Análisis** |

Los treinta dibujos no se rehicieron: son los mismos de siempre, repintados por
`gen_iconos.py`. Sobre la tarjeta todo es del mismo tono, así que la jerarquía
que antes hacía el color la hacen ahora **el grosor y, de remate, la opacidad**:

| | En pantalla, icono de 24 px | Qué lleva |
|---|---|---|
| **Grueso** | 1.50 px | El sujeto: la tubería, el emisor, la marca |
| **Con énfasis** | 1.77 px | Lo que en el dibujo original ya iba reforzado |
| **Fino** | 1.00 px, al 78% | El contexto: el terreno, el marco, la hoja |

El grosor se fija **en píxeles de pantalla y no se hereda del dibujo**. La
primera tarjeta hacía lo contrario: engordaba el trazo en la misma proporción en
que encogía el dibujo, para que llegara con los 2 px del estilo de línea. Pero
esos 2 px lo eran sobre un lienzo de 24, y dentro de la tarjeta el glifo mide
16, así que el trazo saltaba del 8% del dibujo al 13% y la barra salía basta.

También se quitan los velos de relleno, porque un velo claro bajo un trazo claro
es niebla: en *Verificar red*, el signo de admiración quedaba blanco sobre un
velo blanco y la lupa se leía como una «Q». Ese icono es el único que se volvió
a dibujar, y al revés —lente maciza y admiración calada en el color de la
tarjeta—, que es el truco de contraste que usa RedRiego.

Los dos estilos siguen vivos y comparten los dibujos, así que cambiar de uno a
otro es una orden:

```sh
python3 resources/gen_iconos.py tarjeta   # el actual
python3 resources/gen_iconos.py linea     # el multicolor sobre transparente
```

Editar un `.svg` a mano no sirve de nada: la siguiente generación lo pisa. Una
prueba compara los ficheros del disco con lo que produce el script y avisa
antes de que eso ocurra.

Un dibujo que se quitó: *Sectorizar un lote* y *Líneas y plantas del cultivo*
llevaban encima, en diagonal y en naranja, la línea de referencia que se traza
para usarlos. Tenía su lógica —es el gesto con el que se maneja la
herramienta—, pero a 24 píxeles esa diagonal no se lee como una línea de
referencia: se lee como la barra de «prohibido», que es justo lo contrario de
lo que dice un botón que sirve. Ahora quedan el lindero con su rejilla y el
lindero con sus plantas, que es lo que cada herramienta produce.

## Flujo de trabajo

1. **Proyecto ▾** → *Crear capas del proyecto* genera un GeoPackage con
   `red_nodos`, `red_tramos` y `riego_sectores`. (En un proyecto hecho con una
   versión anterior, **Proyecto ▾** → *Crear capa de sectores* la añade al mismo
   GeoPackage sin tocar lo demás.)
2. Cargue el MDE y selecciónelo en el desplegable del panel. Las cotas se
   muestrean automáticamente al dibujar; **Proyecto ▾** → *Muestrear cotas*
   rellena las de los nodos que ya existan.
3. En el panel, pestaña **Dibujo**, configure el emisor y la separación; luego
   pulse *Dibujar lateral* en la barra y trace el lateral: clic
   izquierdo por cada vértice, clic derecho para terminar. La barra de estado va
   mostrando la longitud, el número de emisores y el caudal.
4. Antes de la subunidad, dibuje el **sector de riego**: es el lindero de la
   parcela. *Dibujar sector de riego*, un clic por vértice y clic derecho
   para cerrar. Con un sector activo, los laterales dejan de ser todos del mismo
   largo y se cortan en el borde real (ver [Sectores de riego](sectores-y-turnos.md#sectores-de-riego)).
5. Para una subunidad completa, use *Dibujar portalateral*: coloca las salidas
   cada `separación entre laterales`, genera los laterales al lado que
   corresponda, y dimensiona el portalateral —telescópico si está marcado.
6. Ponga el origen del agua. Si riega **por gravedad**, *Reservorio*: un clic
   donde está el espejo de agua, y edite `carga_fija` con su cota real. Si el
   agua la impulsa una **bomba**, defina su curva y use *Dibujar bomba*: dos
   clics, succión e impulsión (ver [Bombas](bombas.md)).
7. **Una el origen con la red**: *Dibujar tubería de conducción*, desde el reservorio o la impulsión de la bomba hasta la cabecera del
   portalateral. Sin este paso el origen queda suelto y ningún nodo recibe agua.
   Los extremos se enganchan al nodo que ya exista en ese punto; el plugin
   activa el autoensamblado por usted (ver [Autoensamblado](#autoensamblado)). Si la conducción se
   replantea a medida, ponga los metros en *Longitud por vértice* (ver
   [Dibujar a medida](#dibujar-a-medida-tipo-cad)).
8. **Análisis ▾** → *Verificar red* dice si falta algo antes de calcular;
   *Predimensionar por velocidad* asigna diámetros a lo que no los tenga; y
   *Calcular* resuelve la red y abre el grupo **Resultados** con la presión, la
   velocidad, el gradiente y el caudal (ver [Las capas de resultados](#las-capas-de-resultados)). Las capas de diseño
   conservan su simbología.
9. Complete los datos de bombeo y el cabezal en la pestaña **ADT** del panel, y
   pulse **Análisis ▾** → *Calcular ADT*.

Si edita la red a mano con las herramientas de QGIS, ejecute después
**Proyecto ▾** → *Sanear topología*: asigna id a los elementos que no lo tengan, rellena
`nodo_ini`/`nodo_fin` enganchando los extremos de cada línea al nodo más cercano
y crea los nodos de unión que falten.

## Mensajes de validación

Antes de calcular, el plugin revisa la red y agrupa los problemas por causa en
lugar de volcar miles de nodos. Los dos más frecuentes:

- *«La fuente (F1) no está conectada a ningún tramo…»* — falta la tubería de
  conducción del paso 7.
- *«N tramo(s) sin nodo inicial o final…»* — geometría dibujada a mano sin
  atributos: ejecute *Sanear topología*.

## Panel de mensajes

Los mensajes viven en un panel lateral plegable, al estilo del panel de ayuda de
los algoritmos de Procesos. Se abre y cierra con el botón *Mensajes* de la
esquina de las pestañas, y el ancho y el estado se recuerdan entre sesiones.

Estando plegado, el botón lleva la cuenta de los mensajes sin leer —*◀ Mensajes
(4)*— y **un error lo abre solo**, para que no quede escondido. Dentro hay
*Copiar*, que vuelca todo al portapapeles: útil para pegar un problema tal cual.

## El panel y los demás paneles de QGIS

Cada pestaña va dentro de un área desplazable, de modo que el panel puede
encogerse hasta 180 px de alto. Si no fuera así exigiría unos 710 px como
mínimo y QGIS comprimiría los demás paneles acoplados —Caja de herramientas de
Procesos, Navegador, Repositorio— hasta dejarlos como pestañas al pie de la
ventana.

Si alguna vez le quedan aplastados, arrastre el borde superior del panel hacia
abajo, o haga clic derecho sobre la barra de pestañas del pie para volver a
mostrar el que necesite. El panel también se puede desacoplar y dejar flotando.

## Dibujar a medida (tipo CAD)

Hay dos formas, y la segunda es la que se parece a AutoCAD.

**Tecleando la medida mientras dibuja.** Con la herramienta *Dibujar tubería de
conducción* activa, apunte la dirección con el ratón, escriba los metros y pulse
**Intro**: el vértice cae a esa distancia exacta. No hay que preparar nada antes.
La medida tecleada se queda puesta para los clics siguientes, teclear otra la
cambia y teclear **0** e Intro la suelta. Mientras escribe, Retroceso borra
cifras y Esc descarta lo escrito, sin tocar el trazo.

Junto al cursor aparece un **cuadro flotante** con lo que se está tecleando, el
azimut del segmento y, en cuanto hay más de un tramo, el total acumulado. Es la
entrada dinámica de un CAD: el número se lee donde está mirando el ojo, que es la
punta del cursor, y no en la barra de estado, a un palmo y en letra pequeña. El
cuadro no recibe el teclado ni el ratón —las teclas las sigue capturando la
herramienta— y se aparta solo cuando el cursor llega al borde del lienzo. Al
activar la herramienta, el foco del teclado pasa al lienzo: si viniera de teclear
en el panel, las cifras se habrían quedado allí.

**Fijándola antes en el panel.** Pestaña **Dibujo**, primer grupo, *Dibujo a
medida (tipo CAD)* → *Longitud por vértice*. Con 0 se dibuja a pulso, como
siempre. Con un número —100 m, la longitud del tubo, la de la estaca— cada clic
deja un tramo de esa longitud **exacta** en la dirección que marque el ratón: la
dirección se apunta, que es lo que el ratón sabe hacer, y la medida la pone el
número. Cinco clics dejan una matriz de 500 m exactos, y el campo `longitud` sale
de la geometría sin corregir nada a mano después.

Va solo en la conducción, que es la que se replantea. El lateral no la necesita:
su medida sale de la separación de emisores, que ya la pone el panel.

Tres detalles que se decidieron pensando en el campo:

* **El primer vértice es libre y se engancha.** Es el que ancla la conducción a
  la fuente o al hidrante, y ahí no hay longitud que restringir todavía.
* **Ctrl libera el vértice**: vuelve el enganche y la longitud la pone el ratón.
  Hace falta para cerrar el último tramo justo en un nodo que ya existe, porque
  un hidrante casi nunca cae a una distancia redonda del vértice anterior.
* **Mayús ajusta la dirección** a múltiplos de 15°, con o sin longitud fija.
  Libre por omisión, porque el trazo de una zanja es el que es; ajustado cuando
  se busca el ángulo redondo o el paralelo exacto a un lindero. Es la misma tecla
  y el mismo paso que en la línea de referencia de *Sectorizar*.

Con la restricción activa el enganche se descarta a propósito en los vértices
restringidos. Si un nodo a 12 píxeles pudiera ganarle a los 100 m pedidos, la
longitud dejaría de ser fija sin que se viera en pantalla, y eso es peor que no
tenerla. La barra de estado dice en todo momento qué está restringido, cuántos
tramos van y cuánto suman.

### Por qué el plugin ya no llama a `snapToMap()`

En QGIS 4.0, dibujar un sector cerraba el programa en seco. No una excepción de
Python —un `try/except` habría bastado— sino una violación de acceso:

```
QgsSnappingUtils::prepareIndex
QgsSnappingUtils::locatorForLayer
QgsPointLocator::QgsPointLocator
QgsCoordinateTransform::transformPolygon
QgsCoordinateReferenceSystem::operator==
```

Se lee de abajo arriba: al construir su índice de enganche, QGIS compara el CRS
de una capa que la configuración del proyecto todavía nombra pero que ya no
existe. El puntero es basura y el proceso se va. Cuando el fallo es del lado de
C++, el intérprete ya no está para atraparlo, así que **la única defensa es no
llamar**: `USAR_ENGANCHE_DEL_PROYECTO` nace en `False` y `buscar_enganche()`
devuelve `None` sin tocar `snappingUtils()`.

Además se guarda la configuración del proyecto contra ese mismo caso, que puede
llegarle por otros caminos. `gis/enganche.py` filtra ahora por `utilizable()`
—capa vectorial viva, **registrada en el proyecto**, válida y con un CRS que se
entiende— antes de escribir nada, y `restaurar()` purga de la configuración
anterior las capas que hayan desaparecido mientras dibujaba. Sin esa purga, el
plugin devolvería al proyecto exactamente la configuración envenenada que lo
cierra.

Para quien lo necesite queda la casilla *Usar también el autoensamblado de
QGIS*, apagada de fábrica. Marcarla vuelve a consultar el de QGIS **como plan
B**: primero manda siempre el índice del plugin, que es el que conoce los nodos
de la red. Si al marcarla QGIS se cierra al mover el ratón, ya sabe cuál era la
causa.

Después de escribir la configuración del proyecto, el plugin **la vuelve a leer y
comprueba que de verdad quedó activa**. Si el modo por capa no surtiera efecto en
alguna versión de QGIS, recurre al modo «todas las capas» y lo dice; si tampoco,
avisa con el estado completo en lugar de callar. Dos detalles de la API que esto
cubre —y que ya costaron una versión— están documentados en `gis/enganche.py`:
`QgsSnappingConfig` no expone constructor de copia a Python (pero
`snappingConfig()` ya devuelve por valor), y el constructor de cuatro argumentos
de `IndividualLayerSettings` toma el enumerado antiguo, donde vértice|segmento
(1|2 = 3) se lee como «solo segmento».

## Autoensamblado

**Todas** las herramientas del plugin enganchan: lateral, portalateral, tubería,
sector, bomba, emisor suelto y reservorio. Y lo hacen con su propio índice.

**1. El enganche propio del plugin.** Cada herramienta lleva su propio índice de
la geometría de `red_nodos`, `red_tramos` y `riego_sectores`, y engancha contra
él con geometría de Python puro. No depende de la configuración del proyecto, ni
de que la versión de QGIS acepte los enumerados que se le pasan: si hay un nodo
cerca del cursor, el clic cae sobre el nodo. El índice se relee después de cada
dibujo, así que el segundo lateral se engancha al nodo que acaba de crear el
primero.

La regla es que **un vértice dentro de la tolerancia manda sobre cualquier
segmento**, porque engancharse al nodo es lo que conecta la red; engancharse al
segmento solo deja el punto encima de la línea. (Ojo con la trampa: un vértice
está *sobre* el segmento, así que por pura distancia el segmento siempre gana o
empata. Comparándolos por distancia, el enganche a nodo no se aplicaría nunca.)

**2. El del proyecto.** Además se enciende el autoensamblado de QGIS sobre esas
tres capas, con vértice y segmento, y se apaga en las demás para no quedarse
pegado a las curvas de nivel o al catastro. Así enganchan las herramientas de
digitalización de QGIS mientras dibuja. Al cambiar de herramienta, cerrar el
panel o descargar el plugin, **su configuración vuelve exactamente a como
estaba**.

Lo que **desde la 0.8.2 ya no ocurre** es que las herramientas del plugin
*consulten* esa configuración en cada movimiento del ratón. El porqué está unas
líneas más abajo. El dibujo engancha igual, porque quien engancha es el índice
propio; lo que se dejó de hacer es preguntarle a QGIS.

Mientras dibuja verá un recuadro magenta cuando engancha el índice del plugin.

En **Proyecto → Autoensamblado** se puede desactivar, cambiar la tolerancia
(12 px por defecto) o extenderlo a todas las capas del proyecto. El botón
*Comprobar autoensamblado* activa el del proyecto en el momento, muestra cómo
quedó capa por capa y recuerda que el dibujo no depende de eso.

## Símbolos del mapa

Los elementos ya no se dibujan con las formas genéricas de QGIS sino con
**símbolos SVG** propios, en `resources/simbolos`, generados por
`resources/gen_simbolos.py`. Van aparte de los iconos de la barra porque son
cosas distintas: un icono de barra se ve siempre a 24 px sobre fondo liso, y un
símbolo de mapa tiene que leerse a 3 mm **encima de una ortofoto**, entre
cientos de puntos.

De ahí las tres decisiones del dibujo: trazo negro y grueso —sobre una foto
aérea lo único que separa la figura del suelo es el contorno—, silueta
reconocible al tamaño mínimo, y los colores como `param(fill)` y
`param(outline)`, que es como QGIS deja recolorear un SVG sin duplicar el
archivo.

Las siluetas siguen el convenio de **QGISRED**: tanque = recipiente abierto con
lámina de agua, reservorio = triángulo invertido, válvula = corbatín, bomba =
círculo con triángulo. EPANET dibuja el reservorio como un rectángulo con una
raya y el tanque como un cilindro sobre pie; son los mismos elementos con otra
silueta, así que **la leyenda los nombra como los nombra EPANET** —«Reservorio
(Reservoir)», «Tanque (Tank)», «Unión (Junction)»— para que el plano y el .INP
se puedan revisar en paralelo.

La bomba y la válvula son tramos muy cortos, dos nodos casi pegados, y una línea
de otro color se pierde a la escala a la que se revisa una red: llevan el
símbolo **en su punto medio**, que además es como los dibuja EPANET. Los nodos
de origen del agua conservan su icono también en las capas de resultados; si se
pintaran por presión como un nodo más, el reservorio se perdería entre los
emisores justo cuando hay que localizarlo.

Si falta un SVG —una instalación a medias, un zip sin la carpeta de recursos— se
cae a la forma simple de siempre. La simbología nunca puede impedir trabajar.

## Editar lo que ya está dibujado

Siete operaciones en **Edición de la red**, para no rehacer una subunidad
entera cada vez que cambia un dato. Las cuatro últimas son herramientas de
clic: se pulsa el botón y luego se señala el elemento en el mapa.

### Cambiar los emisores de un sector

Asigna otro emisor a todos los emisores de un sector, de la selección o de la
red entera. Dos formas:

- **Modelo del catálogo** — reemplaza nombre, caudal y presión nominal. Es lo
  coherente, porque la curva q = k·H^x viaja con el modelo.
- **Solo el caudal nominal** — conserva el modelo y el cálculo escala su curva en
  proporción: el mismo emisor con otra boquilla.

Los nodos que **agrupan** varios emisores conservan su proporción: uno que valía
por cinco sigue valiendo por cinco.

> Al implementar esto salió un fallo de fondo: el cálculo leía el emisor del
> catálogo e **ignoraba el campo `q_nom_lh`**, de modo que «agrupar emisores cada
> N» dejaba cada nodo con el caudal de uno solo y la red se resolvía con N veces
> menos agua de la que consume. Ahora el caudal del atributo manda y la curva se
> escala; si el suyo usaba agrupación, los caudales cambiarán —para bien— al
> recalcular.

### Ajustar la longitud de un tramo

Seleccione en `red_tramos` un tramo, o varios consecutivos, y escriba lo que
deben medir. El trazo se escala por su propio eje, así que los quiebres se
conservan, y el campo `longitud` se actualiza solo.

**Por qué extremo se ancla.** Estirar es escalar: uno de los dos extremos se
queda fijo y el otro se mueve. Cuál de los dos decide qué parte de la red se
desplaza, y en campo hacen falta las tres respuestas, así que el diálogo las
ofrece:

| Anclaje | Se queda | Se mueve | El precio |
|---|---|---|---|
| **Aguas arriba** *(por omisión)* | El arranque y todo lo que hay hacia la fuente | El final, y en bloque lo que cuelga de él | Ninguno. Es lo natural cuando el tramo sale de un sitio fijo —una salida del portalateral, un hidrante— y lo que sobra o falta está en la punta |
| **El final, en bloque** | El final y lo que cuelga de él | El arranque, y con él toda la red hacia la fuente | La fuente o el bombeo se desplazan en el mapa |
| **El final, absorbiendo** | Todo menos el arranque | Solo el arranque; **la tubería de encima se estira o se acorta** para seguirlo | Cambia de longitud una tubería que no se seleccionó. El mensaje dice cuál y cuánto |

Las dos primeras son reflejo una de la otra: ninguna tubería cambia de longitud
sin haberla pedido, solo cambia qué mitad de la red se queda quieta. La tercera
es la que respeta el mapa —la fuente, el portalateral y los demás laterales no
se mueven— a cambio de tocar una tubería vecina.

Absorber no siempre se puede. Si por encima del arranque solo está la fuente, no
hay tubería que absorba nada y la opción sale apagada. Y si el cambio fuese tan
grande que el arranque tuviera que cruzar al otro lado de su vecino —la tubería
de arriba se doblaría sobre sí misma— el plugin se niega y lo explica. Eso no se
detecta por la longitud, porque una tubería de 0 a −5 mide 5 m exactamente igual
que una de 0 a 5; se detecta por el signo del producto escalar, mirando si la
dirección del último tramo se invirtió.

Si lo seleccionado es un lateral que termina en su punta, se ofrece además
**rehacer sus emisores** con la separación actual del panel: se borran los que
había y se reparten sobre la traza nueva. La selección tiene que formar un camino
continuo; si se bifurca o tiene huecos, el plugin lo dice en vez de hacer algo a
medias.

### Formularios de edición

*Mejorar formularios de edición* configura el formulario de atributos **nativo de
QGIS** —el que sale con Identificar y con la tabla de atributos— de las tres
capas: nombres legibles en vez de `c_hw` o `j_mkm`, unidades en cada casilla,
desplegables donde los valores son cerrados (tipo de nodo, tipo de tramo,
material) y los resultados del cálculo en solo lectura.

**La tubería se elige, no se teclea.** En `red_tramos`, los tres campos que la
identifican son desplegables sacados del catálogo —material, clase de presión y
diámetro nominal— y de los tres sale solo el **diámetro interior**, que es el
único que manda en la hidráulica. Antes había que escribirlo a mano, y teclear
21.0 donde tocaba 20.4 no da ningún error: da un cálculo creíble y equivocado.

Va como **valor por omisión que se reevalúa al editar**, no como campo de solo
lectura: el diámetro se rellena solo al elegir la tubería y sigue pudiendo
escribirse a mano cuando no es de catálogo. Y si la combinación elegida no
existe —un PVC en PN 25, pongamos— la expresión **deja el valor que hubiera** en
vez de borrarlo, así que una tubería escrita a mano sobrevive a que se toque
cualquier otro campo.

**Los desplegables están encadenados.** El catálogo se escribe como tablas
dentro del mismo GeoPackage y los tres campos son widgets *Value Relation* que
las leen, filtrando cada uno por lo elegido encima: al poner PE 100 desaparecen
las clases que esa resina no tiene —PN 3.2, PN 7.5— y al fijar la clase, la
lista de diámetros se queda con los que existen en ella. No se puede componer
una tubería que no está en catálogo.

El filtro usa `current_value('material')`, que lee lo que el campo tiene **en el
formulario abierto** y no lo guardado; por eso la lista de abajo se rehace sin
haber aceptado todavía.

**El orden de las listas hay que forzarlo.** El widget *Value Relation* siempre
ordena —por la clave si `OrderByValue` está apagado, por el valor mostrado si
está encendido— y no existe la opción de respetar el orden en que se escribieron
las filas. Como las dos cosas son texto, la primera versión salía en orden
alfabético: `110, 125, 140, …, 250, 280, 315, 355, 40, 400, 450, 50, 500, 63`.

La lista se ordena entonces por el valor, y el valor lleva delante el diámetro
exterior **relleno con ceros**: `016 mm`, `063 mm`, `110 mm`, `500 mm`. En el PVC
se añade además la llamada en pulgadas, que es como se pide en obra:
`110 mm · 4"`. Las clases van igual, con la presión rellena dentro del propio
nombre: `PN 03.2`, `PN 07.5`, `PN 12.5`.

El relleno es con **ceros y no con espacios** por un motivo concreto: QGIS
compara con `localeAwareCompare`, y ahí un espacio delante puede tener peso
ignorable según la intercalación, con lo que el orden volvería a romperse en
unos equipos sí y en otros no. El cero no depende de nada.

**Las tablas caducan, y hay que darse cuenta.** Se quedan escritas en el
GeoPackage del usuario, y una versión nueva del plugin puede cambiar lo que va
dentro sin cambiar los nombres ni el número de tablas. La primera versión daba
por bueno cualquier catálogo con las tres tablas presentes, y el resultado fue
que un proyecto hecho con la versión anterior se quedó con las etiquetas de
antes: el desplegable seguía enseñando la descripción larga, ordenada
alfabéticamente, aunque el plugin ya generase otra cosa.

Ahora se compara el contenido —cuenta de filas y etiquetas, que es lo que se ve
y lo que ordena— y se reescriben si no coinciden. *Mejorar formularios de
edición* las rehace siempre, porque es la acción que significa «deja esto como
debe estar». Y al reescribir se **quitan antes las capas cargadas**: sin eso,
`registrar_catalogo` ve que ya hay una capa con ese nombre, no añade la nueva, y
en el proyecto se quedan las viejas.

Son **tres tablas y no una** por una limitación concreta: un *Value Relation*
lista una entrada por fila de la tabla a la que apunta y no sabe quitar
repetidos, así que con una sola tabla de 413 filas el desplegable de material
saldría con «PVC» repetido más de cien veces. Una tabla por nivel —
`cat_materiales`, `cat_clases`, `cat_tuberias`— deja cada lista con exactamente
las opciones que tiene que ofrecer.

Las tablas se escriben **al crear las capas del proyecto** y, para un proyecto
anterior, la primera vez que se pulsa *Mejorar formularios de edición*. Van en un
grupo colapsado llamado «Catálogo de tuberías», y se rehacen enteras en cada
escritura: media tabla vieja mezclada con media nueva es la forma de acabar
eligiendo una tubería que ya no existe. Como viven en el mismo GeoPackage que la
red, toda búsqueda de capas del plugin las descarta por nombre.

**El número, en cambio, no sale de las tablas.** El diámetro interior lo pone
una expresión con un `map()` literal de las 413 ternas que no mira ninguna capa,
y se mantiene así a propósito: el diámetro se rellena aunque las tablas no estén
cargadas. La alternativa —`aggregate()` sobre `cat_tuberias`— depende de cómo
resuelva cada versión de QGIS el `@parent` dentro de un valor por omisión, y eso
no se puede comprobar sin QGIS delante. El `map()` solo usa funciones del núcleo
y **sí se puede verificar**: una prueba evalúa la expresión generada para las 413
tuberías y la compara con el catálogo, con un intérprete mínimo del subconjunto
que usa (`map`, `map_get`, `coalesce` y `||`). Comprobar que la cadena se escribe
no es lo mismo que comprobar que da el número correcto.

Si las tablas faltan, los tres campos caen en listas fijas con todo el catálogo
—se puede componer una combinación imposible, pero se sigue trabajando— y el
diámetro se sigue rellenando igual. Esas listas van ordenadas por tamaño y no por
texto: como texto, `10"` caería entre `1"` y `12"`, y `100 mm` antes que `16 mm`.

**Pestañas de verdad.** Los campos van en pestañas —Identificación, Tubería,
Bomba, Resultados en los tramos; Identificación, Terreno, Consumo, Resultados en
los nodos—. Hasta la 0.5.1 salían apiladas una debajo de otra, como cajas de
grupo plegables: desde QGIS 3.32 un contenedor **nace** siendo caja de grupo y
hay que pedirle explícitamente que sea pestaña
(`setType(Qgis.AttributeEditorContainerType.Tab)`). Ahora se pide, se relee lo
que QGIS guardó y, si la versión no lo admitió, el plugin lo dice en vez de
dejar el formulario apilado sin explicación.

**Solo lo que aplica al tipo.** Cada grupo lleva una expresión de visibilidad
sobre `tipo`, así que el formulario cambia con el elemento que se está editando:

| Se edita | Aparece | Se oculta |
|---|---|---|
| tramo de tubería | Tubería (material, diámetro, C-H-W, costo, k local) | Bomba |
| tramo de bomba | Bomba (curva H-Q, velocidad, eficiencia) | Tubería |
| nodo emisor | Consumo → Emisor (modelo, caudal nominal, presión) | Origen del agua |
| nodo hidrante | Consumo (demanda) | Emisor, Origen del agua |
| reservorio / bombeo | Terreno → Origen del agua (carga fija) | Consumo |
| unión | Identificación, Terreno, Resultados | Consumo, Origen del agua |

Los pares cortos que se leen juntos —nodo inicial y nodo final, presión y carga,
caudal y velocidad, pérdida y pendiente— van en contenedores de tipo **fila**,
uno al lado del otro. `fid` no entra en el formulario: es la clave del
GeoPackage, no un dato de riego.

Se aplica solo al crear las capas; el botón es para proyectos ya empezados. Como
se guarda en el proyecto, después puede seguir retocándolo desde Propiedades de
la capa.

### Repetir un lateral

Seleccione un lateral en `red_tramos` —basta con un tramo suyo: el plugin
completa el resto— y pulse **Repetir lateral**. Se indica cuántas copias, a qué
espaciamiento y hacia qué lado del portalateral.

Cada copia **parte el portalateral** en el punto que le toca y se cuelga del
nodo que resulta. Eso no es un detalle de implementación: en EPANET no existe la
conexión «a media línea», así que un lateral que solo *pasa por encima* del
portalateral queda desconectado, y el cálculo lo dice después como «nodos
desconectados de la fuente». Si en ese punto ya hay una salida —un portalateral
dibujado con la herramienta correspondiente las tiene cada `separación entre
laterales`— se usa esa y no se parte nada.

Si el arranque del lateral cae dentro de un sector, se puede marcar *recortar
cada copia al lindero*: cada una se corta donde el sector termina, con el retiro
que se indique, y las copias que quedan enteramente fuera no se crean. Es lo que
hace que la herramienta sirva en una parcela irregular y no solo en un
rectángulo.

Cuando el portalateral se acaba, el plugin se detiene y lo dice: no crea
laterales colgando del vacío.

### Borrar un lateral completo

**Borrar lateral completo** y un clic en cualquiera de sus tramos. El plugin
recorre el lateral hacia los dos lados mientras el nodo sea de paso —dos
tuberías— y el vecino sea del mismo tipo, así que se para solo en el
portalateral. Antes de borrar dice cuántos tramos, cuántos metros y cuántos
nodos se lleva, y avisa si del extremo cuelga más red.

**Todas las herramientas de señalar resaltan lo que van a tocar** mientras se
mueve el ratón: borrar pinta el lateral entero, invertir el tramo, partir marca
además el punto de corte sobre la línea, unir enseña los dos tramos que se van a
fundir y el perfil, la ruta completa desde la fuente. Sin ese resaltado, señalar
era a ciegas: no había forma de saber qué lateral se iba a borrar hasta después
de borrarlo. La red se construye una sola vez al activar la herramienta y se
guarda, porque reconstruirla en cada movimiento del ratón dejaría inservible el
mapa de una red de dos mil emisores.

### Invertir el sentido de un tramo

**Invertir sentido del tramo** y un clic. Intercambia `nodo_ini` con `nodo_fin`
y da la vuelta a la geometría, las dos cosas a la vez.

El sentido no es cosmético. El solver reparte el caudal siguiendo el árbol que
sale de la fuente, y la reducción telescópica baja el diámetro hacia aguas
abajo: un tramo dibujado al revés deja esa parte de la red colgando de la nada.

### Partir y unir tramos

**Partir tramo** y un clic sobre una tubería: inserta un nodo ahí y la parte en
dos, repartiendo la longitud y copiando los atributos. Es lo que hace falta para
colgar un hidrante, una válvula o un lateral de una tubería ya dibujada. La cota
del nodo nuevo se interpola entre las de los extremos; si hay MDE, *Muestrear
cotas* la corrige. Se niega si el clic cae sobre un extremo, y se niega a partir
una bomba —en EPANET no es una tubería con longitud—.

**Partir engancha, y con reglas propias.** No con las del enganche general del
plugin: allí manda el vértice, así que el clic se iría al nodo del extremo y
partir en un extremo no parte nada —esa es la razón por la que hasta la 0.8.2
esta herramienta no enganchaba a nada—. El enganche de partir solo mira puntos
que estén **sobre la misma tubería** que se va a partir:

- el **cruce** con otra tubería o con el lindero de un sector. Es el caso que
  más falta hace: dos líneas que se cruzan sin nodo en el cruce se ven tocarse
  en el mapa pero no están conectadas, y el análisis lo dirá más tarde y peor;
- un **nodo suelto** que quedó encima de la línea sin ser suyo. Cortar justo ahí
  es lo que los une; a un palmo, no une nada;
- un **codo** de la propia tubería, para no acabar con dos vértices a diez
  centímetros uno de otro.

Los extremos quedan fuera, gana el candidato más cercano al clic, y si no hay
ninguno dentro de la tolerancia se corta donde se pinchó: el enganche acerca el
corte a un punto notable, nunca impide cortar donde a uno le apetezca. La cruz
del cursor sale del mismo cálculo que atiende al clic —van juntas la vista
previa, el resaltado y el corte—, y lleva un rombo alrededor cuando el punto
viene enganchado. Al terminar, el mensaje dice con qué: «Cortado en el cruce
con «L9»».

Los **cruces** son también un punto de enganche del dibujo normal, con
prioridad entre el vértice y el segmento: el vértice lo dibujó alguien, el cruce
es solo donde dos líneas se pisan, y el segmento es cualquier punto de una
línea. Cruzar todas las líneas con todas sería cuadrático y el mapa se
atascaría en una red con dos mil emisores; no hace falta, porque si el cruce ha
de caer dentro de la tolerancia, las dos líneas pasan por él y por tanto las dos
están dentro de la tolerancia. Filtrando primero por eso quedan dos o tres.

**Unir tramos en un nodo** hace lo contrario: un clic en un nodo de paso y los
dos tramos que se tocan en él pasan a ser uno solo, con el nodo borrado. Se
niega si el nodo consume agua —emisor o hidrante—, porque fundir ahí lo borraría
y la red perdería ese caudal sin avisar; y avisa, sin negarse, si los dos tramos
tenían distinto diámetro.

Las dos son inversas exactas: partir y volver a unir deja la longitud como
estaba.

## Deshacer con Ctrl+Z

Las ediciones del plugin ya no se escriben directo en el GeoPackage: pasan por
el búfer de edición de QGIS. Cada acción (dibujar un lateral, borrar, partir,
sectorizar, predimensionar…) es **un** paso de deshacer con su nombre, aunque
toque varias capas, y las capas quedan en edición como después de cualquier
herramienta de QGIS: se guardan con el botón de siempre.

En QGIS cada capa tiene su propia pila y Ctrl+Z solo actúa sobre la capa
activa. Borrar un lateral toca nodos y tramos; deshacer en una sola dejaría
tramos colgando de nodos que no existen. El plugin vigila las pilas y, al
deshacer o rehacer uno de sus pasos en una capa, hace lo mismo en las demás que
tocó ese paso.

Antes de calcular y de publicar resultados se **guardan** las ediciones
pendientes, porque las capas de resultados leen del GeoPackage y no verían lo
que está en el búfer. El panel lo avisa. Las líneas y plantas de la siembra,
que pueden ser decenas de miles, se escriben directo, sin deshacer.

## Verificar la red

**Análisis → Verificar red** revisa la topología y los datos, y abre una lista
donde cada problema lleva sus culpables. Doble clic en uno y el plugin
selecciona esos elementos y acerca el mapa a ellos: en una red con dos mil
emisores, esa es la diferencia entre un informe y una herramienta.

Distingue lo que **impide calcular** (■) de lo que solo conviene mirar (▲):

| Impide calcular | Aviso |
|---|---|
| La red no tiene fuente | Hay más de una fuente |
| Tramos sin `nodo_ini`/`nodo_fin`, o apuntando a un nodo que no existe | Nodos sin ninguna tubería |
| Tramos que empiezan y acaban en el mismo nodo | La red tiene mallas (el solver interno supone un árbol) |
| Nodos conectados entre sí pero no a la fuente | Dos tuberías entre el mismo par de nodos |
| Tuberías sin diámetro o sin longitud | Nodos que ocupan el mismo punto que otro |
| Bombas sin curva H-Q | Emisores con caudal nominal cero |
| | El campo `longitud` no coincide con lo dibujado |
| | Muchos nodos de paso que no consumen ni derivan |

Las dos últimas necesitan la geometría, así que solo salen desde el plugin; las
demás se comprueban sobre el modelo y se prueban sin QGIS.

## Perfil longitudinal

**Análisis → Perfil longitudinal** y un clic en un tramo: se dibuja el perfil
desde la fuente hasta él, con el terreno y la línea piezométrica. La presión en
un punto depende de todo lo que el agua recorrió para llegar, no del tramo
suelto, así que la ruta se reconstruye subiendo por el árbol hasta la fuente.

La franja azul entre las dos líneas **es** la presión disponible: donde se
estrecha, se acaba. Se marca en rojo el punto de presión mínima, y debajo del
gráfico van el recorrido, el desnivel, las presiones mínima y máxima con el nodo
en que ocurren, y la caída de carga total. La tabla se copia al portapapeles o
se guarda como CSV.

Si hay un MDE seleccionado en el panel, el terreno se muestrea cada 5 m a lo
largo de la traza real; si no, se une la cota de los nodos, que en un lateral
con emisores cada 5 m ya es bastante fiel. Una bomba se dibuja como un salto
vertical, porque no tiene longitud.

Está pintado con QPainter y no con matplotlib a propósito: matplotlib no viene
garantizado con QGIS en Windows, y una dependencia que puede faltar convierte un
gráfico en un error de importación.

## Las capas de resultados

Calcular **no** cambia la simbología de `red_nodos` ni de `red_tramos`. Hasta la
0.8 sí lo hacía, y eso obligaba a elegir entre ver el diseño o ver el resultado,
cuando en una revisión hacen falta los dos. Ahora las capas de diseño conservan
su mapa de diámetros y de tipos de nodo, y los resultados aparecen en un grupo
llamado **Resultados** con una capa por magnitud:

| Capa | Qué enseña |
|---|---|
| Presión en los nodos (m.c.a.) | Presión por colores; la fuente y el bombeo conservan su icono |
| Velocidad en las tuberías (m/s) | Verde entre 0.3 y 1.5; rojo por encima de 2 |
| Pérdida de carga (m/km) | El gradiente hidráulico: dónde se está yendo la presión |
| Caudal (L/s) | Ancho de línea proporcional al caudal |
| Emisores por debajo de su presión | Filtrada: si no se ve nada, es que no hay ninguno |

Son **vistas de las mismas tablas**, no copias: cada capa del grupo se construye
desde el mismo GeoPackage, así que al recalcular se enteran todas y no se
duplica ni un registro. Solo la de presión queda encendida —con las cinco a la
vez el mapa es ilegible—, y al rehacer el grupo se respeta lo que usted tuviera
encendido.

El grupo se rehace entero en cada cálculo, en lugar de actualizarse, para que no
queden capas de una simulación anterior mezcladas con las de esta. *Análisis ▾ →
Capas de resultados* lo rehace a mano, y *Cerrar las capas de resultados* lo
quita del panel: eso no borra ningún dato, los resultados siguen en los campos
de `red_nodos` y `red_tramos`.

### Etiquetas sobre el plano

En el panel, pestaña **Análisis**, el grupo *Etiquetas del plano* dice lo que hay
puesto, trae la casilla de la flecha —que se aplica al momento— y el botón
*Elegir qué se etiqueta…*. Ese botón y la entrada *Análisis ▾ → Etiquetas y
sentido del flujo…* de la barra abren la misma ventana: dos puertas, lo mismo
detrás. Escribe los números encima de los elementos, que es como se revisa un
plano de verdad. Dos columnas de casillas:

| En las tuberías | En los nodos |
|---|---|
| Identificador, caudal (L/s), velocidad (m/s), longitud, diámetro comercial, diámetro interior, pérdida de carga, gradiente, material | Identificador, presión, carga piezométrica, cota, demanda, caudal emitido, presión nominal del emisor |

Vienen marcados **caudal y velocidad** en las tuberías y **presión** en los
nodos: con eso el plano contesta de un vistazo las tres preguntas de siempre. Si
el agua va por donde debe, si la tubería la aguanta y si llega al emisor. La
letra es de 7 puntos con halo blanco, y las dos cosas se pueden cambiar.

Las etiquetas van sobre las capas del grupo **Resultados**, no sobre las de
diseño: el plano con el que se dibuja se queda limpio. Se aplican sobre el grupo
que ya esté publicado, sin rehacerlo, porque rehacerlo perdería lo que usted
tenga encendido; y se vuelven a poner solas en cada cálculo. Se recuerdan entre
proyectos: son una costumbre de quien dibuja, no un dato del riego.

Tres detalles que se decidieron pensando en la lectura del plano:

* **Un dato que falta no borra la etiqueta entera.** En QGIS el operador `||`
  devuelve NULL si alguno de sus lados es NULL, así que una tubería sin velocidad
  calculada dejaría de enseñar también su caudal, y eso en pantalla se lee como
  «aquí no pasa agua». Cada dato va envuelto en su propio condicional y las
  piezas se juntan quitando antes las vacías.
* **El caudal se etiqueta en magnitud.** El signo lo dice la flecha: «-3.2 L/s»
  obliga a recordar en qué sentido se dibujó el tramo, «3.2 L/s» con la flecha
  apuntando aguas abajo no obliga a nada.
* **La expresión está a la vista** en la ventana y se puede copiar al editor de
  etiquetas de la capa. Quien quiera otro redondeo, otra unidad o un texto fijo
  delante, sigue desde ahí.

### El sentido del flujo

La misma ventana trae la casilla de la flecha, que es el *Flow arrow* de EPANET:
una punta de flecha en el punto medio de cada tramo. Va en **su propia capa** del
grupo, «Sentido del flujo», y encima de la que se esté mirando, de modo que el
sentido se ve sin cambiar de vista.

La punta es un **dardo con la cola entrante**: dos barbas y una muesca hacia el
centro. Esa muesca es lo que hace que la figura se lea como un sentido y no como
un triángulo suelto, y además le da un eje claro cuando gira con la tubería. Va
en verde azulado, con un contorno oscuro fino que es lo que la separa del fondo
cuando cae sobre la copa de una palma, que es del mismo verde. El dibujo está en
`resources/simbolos/flecha.svg` y lo genera `gen_simbolos.py`.

El dardo **apunta a la derecha** en el archivo, y no es un detalle de gusto: una
línea de marcadores le pasa al símbolo el ángulo del tramo medido **desde el
este**, que es el motivo de que la propia punta de flecha de fábrica de QGIS
esté definida hacia +x. Dibujada hacia arriba —como salió en la 0.17.1— la
flecha aparece girada un cuarto de vuelta respecto de la tubería.

La flecha gira con la línea y, cuando el caudal sale **negativo**, se le suman
180°. Un caudal negativo significa que el agua va al revés de como se dibujó el
tramo, y es justo el caso en el que leer el signo en la tabla se presta a
equivocarse. El giro va por propiedad definida por datos, así que se recalcula en
cada cálculo sin volver a tocar el estilo.

La capa lleva filtro, y por dos motivos. Solo los tramos **con caudal**: una
flecha sobre un tramo cerrado, o sobre uno que todavía no se ha calculado, diría
que por ahí va agua. Y solo las **tuberías**: una bomba y una válvula son tramos
en EPANET, pero en el plano son dos nodos casi pegados con su propio símbolo
encima —el círculo y el corbatín—, así que la flecha les caería justo sobre el
icono y taparía lo único que los identifica. El sentido ahí se lee en la tubería
que entra y en la que sale.

## EPANET en segundo plano

El cálculo con EPANET corre en una tarea de QGIS (se ve en la barra de tareas,
abajo a la derecha) y el mapa sigue respondiendo. Los resultados se escriben
en las capas cuando la tarea termina. No se pueden lanzar dos cálculos a la
vez; si se lanza otro análisis mientras corre uno, el viejo se descarta.
