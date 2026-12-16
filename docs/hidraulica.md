# Modelo hidráulico

Tuberías, válvulas y tanques; emisores y modelos de demanda; criterios de dimensionamiento y por qué el solver interno y EPANET pueden no coincidir.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Catálogo de tuberías

El catálogo trae **424 diámetros**, en cinco familias, y se elige
material y **clase de presión** antes del diámetro. El desplegable de diámetros
y el dimensionamiento automático se quedan dentro de la clase elegida: no tiene
sentido que el plugin proponga una PN 25 cuando lo que hay comprado es PN 10.

| Material | Norma | Clases | Diámetros |
|---|---|---|---|
| **PVC** | NTP-ISO 4422 | C-5, C-7.5, C-10, C-15 | 1/2" a 18" (DE 20 a 450 mm) |
| **PE 80** | NTP-ISO 4427:2008 | PN 3.2 a PN 25 | DN 16 a 500 mm |
| **PE 100** | NTP-ISO 4427:2008 | PN 4 a PN 25 | DN 16 a 500 mm |
| **PE riego** | — | PN 2.5 y PN 4 | 12 a 40 mm |
| **Rivulis Hydro PC** | ficha del fabricante | 35, 40, 45 y 47 mil (3.0 o 3.5 bar) | 12, 16, 17 y 20 mm |
| **Rivulis T-Tape** | ficha del fabricante | 4 a 15 mil (0.55 a 2.28 bar) | 16, 22, 29 y 35 mm |
| **Rivulis Ro-Drip** | ficha del fabricante | 5 a 10 mil (0.56 a 1.05 bar) | 16 y 22 mm |

El catálogo vive además **dentro del proyecto**, como tres tablas sin geometría
del propio GeoPackage (`cat_materiales`, `cat_clases`, `cat_tuberias`): es lo que
alimenta los desplegables encadenados del formulario de atributos, y se puede
abrir y consultar como cualquier tabla.

**PE 80 y PE 100 son la misma tubería con distinta resina.** El espesor depende
solo del diámetro y de la **SDR** —la relación DN/e—, así que las dos tablas
publican exactamente los mismos espesores; lo único que cambia es cuánta presión
aguanta cada pared, porque la resistencia mínima requerida pasa de 8 a 10 MPa:

    PN = 2·(MRS/C) / (SDR − 1),   con C = 1.25

Un DN 63 SDR 11 tiene 5.8 mm de pared y 51.4 mm de paso en las dos, pero se
vende como **PN 12.5 en PE 80 y PN 16 en PE 100**. Por eso el plugin guarda la
tabla de espesores una sola vez, indexada por SDR, y deriva la presión del
material. Las combinaciones que la norma no publica —PE 100 en SDR 17.6 y en
SDR 6— tampoco están aquí.

El **PE de riego va aparte y a propósito**. La 4427 es tubería de presión: su
DN 16 más fino lleva 2 mm de pared y deja 12 mm de paso, mientras que un lateral
de goteo de 16 mm ronda los 13.8. Mezclarlas daría al lateral 1.8 mm menos de
diámetro interior del real, que en cien metros de lateral no es un detalle.

La **línea de goteo Rivulis Hydro PC / PCND** sale de su ficha (Latinoamérica,
31-08-2022): diámetro interior y exterior por espesor de pared, que es la
clase, y la presión máxima de trabajo, que depende de él (3.0 bar con 35 mil,
3.5 bar con más). Los goteros de esa ficha están en el catálogo de emisores,
como autocompensantes: Hydro PC de 1.05, 1.2, 1.6, 2.2 y 3.6 L/h e Hydro PCND
de 1.05 a 3.75 L/h, con su presión mínima (0.6 o 0.75 bar) y 3.5 bar de
máxima. La ficha no da presión nominal ni CV: se tomó 1 bar y 0.03. Tampoco
modela el plugin el cierre anti-drenante del PCND por debajo de 1 m.

Como comprobación, con pared de 40 mil, terreno plano, Darcy-Weisbach,
goteros integrados y el 55 % de la banda de presión para el lateral, el largo
máximo que calcula el plugin cae a menos de un 11 % del que publica la ficha
(por ejemplo, 16 mm y 1.6 L/h cada 30 cm: 155 m frente a 148 m; cada metro:
357 m frente a 385 m). Una prueba lo vigila.

Las **cintas Rivulis T-Tape y Ro-Drip** salen de sus fichas en inglés (las
265 filas de las tablas de desempeño, rollos cortos incluidos; las mangueras de
cabecera, que no llevan goteros, no). Cada producto, «508-20-500», dice la serie
y el diámetro (5 = 16 mm), la pared en mil (08), la separación entre goteros en
cm (20) y el caudal por 100 m a 0.55 bar (500 L/h); una prueba comprueba que el
código y las columnas digan lo mismo en las 265.

- **Como tubería lateral**, una por marca, diámetro y pared, con la presión
  máxima de la tabla de cada ficha. La ficha da el diámetro nominal y no el
  interior: en una cinta el nominal es el interior, y así se tomó (16, 22, 29 y
  35 mm); el exterior es ese más dos paredes. En el metrado, el rollo más común
  de cada diámetro y pared.
- **Como gotero**, uno por marca, serie y caudal (125), con las separaciones que
  se fabrican de esa serie y ese caudal: «Rivulis T-Tape 508 (16 mm) 0.75 L/h»
  viene cada 10, 15, 20, 25, 30 y 40 cm. Presión nominal 0.55 bar, mínima 0.30
  y máxima la de su pared. Son goteros no compensados: k y x salen por mínimos
  cuadrados de la tabla de caudal a 0.55, 0.80 y 1.00 bar de cada ficha (x
  entre 0.42 y 0.66: baja cuando sube el caudal); los caudales que la tabla no
  trae toman el x interpolado entre sus vecinos. La ficha no da el CV: se tomó
  0.03, como en la Hydro PC.

El largo máximo que da el plugin para una cinta sale entre un 40 y un 55 %
menor que el de la ficha. No es un error de la transcripción sino de criterio:
la ficha da el largo con el 90 % de uniformidad de emisión del lateral solo; el
plugin admite el 10 % de variación de caudal en toda la subunidad y le deja al
lateral el 55 % de ella (el resto es del portalateral). Con «Reparto lateral»
en 100 % la diferencia se acorta, pero el plugin sigue del lado seguro.

### Cómo se verificó la transcripción

Son datos copiados de una tabla impresa, y un dígito mal no da error: da un
cálculo creíble y equivocado. Así que se comprueban con relaciones que la propia
norma obliga a cumplir, y las pruebas las repiten en cada ejecución.

**PVC.** La tabla publica diámetro exterior, interior y espesor, es decir un
número de más. Se transcriben los tres y se comprueba `DE − 2e = DI` en las 58
filas. Calcular el interior a partir del espesor habría sido más corto y habría
dejado la comprobación sin ningún valor: la igualdad se cumpliría sola viniera
el espesor bien o mal leído. Se probó —cambiando un espesor a propósito— y la
prueba seguía en verde; por eso ahora se guardan los dos.

**PE.** La tabla de PE 100 verifica a la de PE 80: los **155 espesores** que
comparten a igual SDR tienen que coincidir uno a uno, y coinciden. Es una
comprobación fuerte porque son dos páginas distintas leídas por separado.
Además, ningún espesor puede quedar por debajo de `DN/SDR` —sería una tubería
que no aguanta su propia presión nominal— y ninguna se etiqueta por encima de lo
que la pared da: la norma redondea la etiqueta hacia abajo (una SDR 21 en PE 80
da 6.4 bar y se vende como PN 6), nunca hacia arriba.

### Un fallo que destapó el catálogo grande

El portalateral telescópico empezó a salir **más caro que el de diámetro
único**, que es imposible: el diámetro único es un caso particular del
telescópico. La causa estaba en el optimizador, no en el catálogo. El frente de
Pareto se recortaba a 400 etiquetas **cortando por la cola**, y como el frente
va ordenado por pérdida creciente, la cabeza son las soluciones de menos pérdida
—las de tubería más gorda y más cara— y la cola las baratas. Al desbordarse, el
algoritmo se quedaba justo con el extremo contrario al que buscaba.

Con dos clases de PVC el frente nunca llegaba a desbordarse y el fallo no se
veía. Con las cuatro series de la ISO 4422 sí. Ahora el frente se **ralea
repartido** conservando los dos extremos, y el tope subió a 1200.

## Tanques y válvulas

Desde la 0.13.0 la red tiene los mismos elementos que EPANET: junction,
reservoir, **tank**, pipe, pump y **valve**. Los dos nuevos se dibujan desde la
barra, con su propio botón.

### El tanque

Un clic donde está el depósito. Antes se piden los niveles y el diámetro, y la
ventana enseña el **volumen útil** calculado —no se teclea, porque es
consecuencia de los otros tres y pedirlo aparte invita a que no cuadren—.

Los niveles van **medidos desde el fondo** y la cota del nodo es la del fondo:
es el convenio de la sección `[TANKS]` del INP, y respetarlo es lo que hace que
el archivo se abra bien en EPANET. La carga del tanque es `cota + nivel inicial`.

**En el cálculo se comporta como una carga fija en su nivel inicial**, que es
exactamente lo que hace EPANET en una simulación de un solo periodo. Los demás
niveles y el diámetro no cambian el resultado de hoy: se guardan porque son el
tanque, porque el .INP los necesita, y porque en cuanto haya simulación en
periodo extendido son justo lo que hace falta.

Un tanque no es un reservorio y no se escribe como tal: va a `[TANKS]` y no
aparece ni en `[JUNCTIONS]` ni en `[RESERVOIRS]`. Repetir un nodo en dos
secciones hace que EPANET no abra el archivo, y hay una prueba que lo vigila.

### La válvula

Dos clics sobre la tubería que regula, porque **en EPANET la válvula es un
tramo, no un nodo**: no está *en* un punto sino *entre* dos, y lo que hace es
imponer una condición del uno al otro. Están los **siete** tipos —PRV, PSV, PBV,
FCV, TCV, GPV y **PCV**— con su consigna, su diámetro y su K de accesorios, y se
escriben en la sección `[VALVES]`. La PCV, de posición, es de EPANET 2.3 en
adelante: su consigna es el **porcentaje de apertura**.

La consigna significa una cosa distinta en cada tipo —m.c.a. en la reductora,
L/s en la limitadora de caudal, un coeficiente K en la estranguladora— así que
**el sufijo del cuadro se reescribe al cambiar el tipo**. Poner «m» fijo sería
invitar a teclear 20 metros donde tocan 20 litros por segundo.

Como no es una tubería, no se le exigen longitud ni diámetro interior —era lo
que hacía imposible dibujarla—, no suma metros al resumen de tuberías ni al
costo, y si está cerrada se escribe en `[STATUS]`, porque la línea de `[VALVES]`
no tiene columna de estado.

### Qué resuelve el solver interno, y qué no

Cada válvula lleva su nombre en castellano con la sigla de EPANET delante: así aparecen en la ventana de la válvula, en el formulario
de atributos y en el metrado.

De los siete tipos, el solver propio resuelve exactamente tres, y **coinciden con
EPANET hasta el milímetro** en las pruebas contra el motor real:

| Tipo | Solver interno |
|---|---|
| **PRV** Válvula Reductora de Presión | Sí. Calcula la carga que habría sin ella y, si supera `cota + consigna`, se la recorta; si no llega, la trata como abierta. Es lo mismo que hace EPANET al ponerla «activa» u «abierta». |
| **PBV** Válvula Rompedora de Presión | Sí: se come la consigna. |
| **TCV** Válvula de Regulación por Estrangulamiento | Sí: la consigna es un coeficiente K de pérdida local corriente. |
| **PSV** Válvula de Mantenimiento de Presión | No. Estrangula en función de lo que pasa aguas arriba. Se calcula abierta. |
| **FCV** Válvula de Control de Caudal | No. Solo puede *recortar* el caudal, y recortarlo obliga a repartir el déficit aguas abajo, que es otro problema. Se calcula abierta. |
| **GPV** Válvula de Propósito General | No. Sigue la curva de pérdida que se le escriba. |
| **PCV** Válvula de Control Posicional | No. La consigna es el % de apertura y la curva la relaciona con el K. |

Las tres que no resuelve **se avisan**, y no como una nota al pie. Es el caso
más peligroso del plugin, porque el resultado *parece* bueno: con una FCV de
2 L/s en una red que pide 5, el solver interno da 101.79 m en el nodo final y
EPANET da **−3 229 053 m**. El número creíble es el equivocado. Por eso el aviso
de la FCV es un **error** y no un aviso, lleva los dos caudales dentro, y hay
una prueba que comprueba que los dos motores se separen: si algún día
coincidieran, el aviso sobraría y habría que quitarlo.

### Las dos que llevan curva, y el fallo que destaparon

La **GPV** y la **PCV** no funcionan con un número: necesitan una curva, que se
escribe en el campo *Curva* como pares «x,y» separados por punto y coma. En la
GPV son caudal (L/s) y pérdida (m); en la PCV, porcentaje de apertura y
coeficiente K. El plugin las escribe en la sección `[CURVES]` del INP y las
referencia desde la válvula.

Cada una se referencia de una manera distinta, y averiguarlo hizo falta probar
contra el motor porque las notas de versión de EPANET no lo detallan:

- **GPV**: la curva va **en la columna de la consigna**. No hay número: ahí va
  el nombre de la curva.
- **PCV**: la consigna es el porcentaje de apertura y la curva va en **una
  columna más**, la octava.

Eso destapó un fallo que llegó a la 0.13.0: la GPV se escribía con la consigna
como número, y EPANET rechazaba **el archivo entero** con «Error 200: one or
more errors in input file». El usuario solo veía que el motor no calculaba, sin
saber por qué. Se coló porque las pruebas de la GPV pasaban únicamente por el
solver interno; ninguna llevaba el archivo hasta el motor. Ahora hay una que
recorre **los siete tipos y los resuelve con EPANET de verdad**, que es la que
faltaba, y una GPV sin curva se rechaza en la validación antes de escribir nada.

Sobre la PCV hay que decir una cosa con precisión: en las pruebas contra EPANET
2.3.5, una PCV leída desde el .INP **no llegó a producir pérdida** salvo cerrada
del todo (apertura 0 %), ni con la curva asociada —que sí queda asociada, se
comprobó por la API—. No sé si es por la versión del motor, por algo más que
haga falta en el archivo o por otra razón, y prefiero decirlo a inventar una
explicación: si va a usar una PCV, revísela en EPANET después de abrir el
archivo. La ventana de la válvula lo avisa.

También se comprueban antes de escribir el INP las dos cosas que EPANET rechaza:
una PRV, PSV o FCV colgada directamente de un reservorio, tanque o bombeo
(«illegal valve connection to tank/reservoir» — ahí la carga ya está impuesta, no
hay nada que regular) y dos reguladoras que acaben en el mismo nodo de aguas
abajo. La estranguladora sí puede ir pegada a un reservorio, y eso también está
probado: la prohibición es de las reguladoras, no de todas las válvulas.

Desde la 0.13.2 esas dos comprobaciones son además **problemas localizables** y
entran en «Verificar red», que no las miraba: llevan dentro el tramo culpable,
así que se salta hasta él en el mapa. Y cuando el motor contesta «Error 200:
one or more errors in input file» —que es literalmente todo lo que dice, sin
sección ni elemento—, el plugin añade a continuación cuál es la válvula
sospechosa.

### Los metros del mapa no siempre son metros del suelo

Un CRS proyectado da coordenadas en metros, y eso invita a creer que la
distancia entre dos puntos es la real. No lo es: toda proyección deforma.

Con **UTM en su zona** la deformación llega como mucho al 0.1 % y no se nota.
Con **Web Mercator (EPSG:3857)** —el sistema de los mapas base de Google y
OpenStreetMap, y por eso el que sale por omisión en muchísimos proyectos— la
deformación es `1/cos(latitud)`: en Tarapoto un 0.65 %, en Lima un 2.2 %, en
Madrid un 30 %.

Aquí eso no es un detalle cartográfico. La pérdida de carga va con la
**longitud** y la dosis con la **superficie**, así que una conducción «de
2000 m» dibujada en 3857 sobre Tarapoto mide **1987 m** en el campo y las
subunidades salen un 1.3 % de más — sin que nada parezca mal. Desde la 0.13.8 se
avisa al activar una herramienta y al verificar la red, con la cuenta hecha y
proponiendo la zona UTM que corresponde.

La comprobación es **medida, no una lista de sistemas prohibidos**: se compara
la distancia plana con la real sobre el elipsoide, de modo que también caza una
zona UTM equivocada o una proyección que nadie haya previsto. La distancia
geodésica se contrasta en las pruebas contra `pyproj`, que implementa Karney y
no Vincenty —dos caminos distintos al mismo número—, y el factor de Web Mercator
contra su fórmula cerrada sobre el elipsoide, que **no** es `1/cos(lat)`: esa es
la de la esfera y en Madrid ya se separa un 0.18 %, que es exactamente por lo
que a 3857 se le llama *pseudo*-Mercator.

### El lienzo y las capas pueden estar en distinto CRS

El ratón entrega coordenadas del **lienzo** —el CRS del proyecto— y la red vive
en el de **sus capas**. Mientras coinciden no se nota nada. En cuanto dejan de
coincidir —el usuario cambia el CRS del proyecto, o carga las capas en otro—
cada clic cae a cientos de kilómetros de la tubería que tiene debajo: no se
puede elegir el tramo, no se resalta nada al pasar el ratón, y lo que se dibuja
se escribe donde no es. Y no hay ningún error, porque las dos coordenadas son
números perfectamente válidos.

Desde la 0.13.7 la conversión se hace en el único sitio por el que pasan todas:
el punto entra convertido al CRS de la red, el resaltado vuelve convertido al
del lienzo para poder pintarlo, y la **tolerancia** del clic —que se mide en
píxeles— también se convierte, porque con ella se compara contra la geometría
de la capa. Al activar una herramienta con los dos CRS distintos se avisa,
diciendo cuál es cuál.

El mensaje del clic perdido lleva ahora los números:

    No hay ninguna tubería bajo el clic. La más cercana (T1) está a
    812 344.20 m y la tolerancia del clic es 0.27 m. Esa distancia es
    disparatada: el proyecto está en EPSG:3857 y las capas en EPSG:32718.

«Acérquese un poco más» valía igual para un clic torpe y para una red a
ochocientos kilómetros, que es como no decir nada.

### Una vista de resultados no es la capa de diseño

Las capas del grupo «Resultados» son *la misma tabla* del mismo GeoPackage
vista con otra simbología: no duplican ni un dato. Eso, que es su virtud, las
hacía indistinguibles de `red_nodos` y `red_tramos` para una búsqueda que
identificaba las capas **por su firma de campos**. Mientras el plugin conserve
las capas que ya tenía no pasa nada; el día que las vuelve a buscar —porque
QGIS destruyó las suyas al cambiar de proyecto— puede quedarse con una vista.

Y una de esas vistas lleva filtro: «Emisores por debajo de su presión mínima»
solo deja pasar los emisores que no llegan, así que en una red sin emisores no
tiene **ni un elemento**. Con ella por `red_nodos`, el plugin ve una red vacía,
sin fuente y sin ruta posible, y todas las herramientas de señalar se quedan
mudas: ni eligen el tramo ni resaltan nada al pasar el ratón.

Desde la 0.13.6 el **nombre manda** sobre la firma de campos, que queda como
respaldo para el proyecto en que alguien renombró la capa; y se descarta
cualquier capa con filtro o que cuelgue de los grupos que crea el plugin
(«Resultados» y «Turnos de riego»), copias por turno incluidas.

Que esto no se cazara antes es culpa de los dobles de prueba, otra vez:
`geometryType()` contestaba «punto» a todas las capas —así que ninguna prueba
podía ejercitar el código que distingue nodos de tramos por su geometría— y al
árbol de capas le faltaba `findLayer`, de modo que la comprobación del grupo
habría pasado de largo sin quejarse. Los dos corregidos antes que el fallo.

### Capas que QGIS ya destruyó

`if capa:` parece inofensivo y no lo es. El plugin guarda las capas de la red
para no buscarlas en cada clic, y QGIS puede destruir el objeto de C++ por
debajo —al cerrar el proyecto y abrir otro, al quitar `red_nodos` del panel de
capas, al recargar el plugin—, dejando en Python un envoltorio huérfano.
Preguntar por su verdad no devuelve `False`: lanza

    RuntimeError: wrapped C/C++ object of type QgsVectorLayer has been deleted

y la herramienta muere ahí sin llegar a hacer nada. Por eso existe
`compat.vivo()`, que se lo pregunta a `sip` **sin tocar el objeto**. Desde la
0.13.5 lo usan también `_asegurar_capas()` y el muestreador del MDE, y cuando la
capa está muerta se sueltan las referencias y se vuelven a buscar en el
proyecto: la herramienta se recupera sola en lugar de fallar.

La prueba de esto usa un objeto sip real borrado con `sip.delete()`, no una
clase que finja estar rota: un doble que no falla como falla el original no
prueba nada.

### El perfil y los resultados que sí estaban

El perfil longitudinal reconstruye la red desde las capas al pinchar el tramo, y
`construir_red` lee el **modelo** —cotas, diámetros, emisores— pero no los
resultados, que los escribe el cálculo. Hasta la 0.13.4 eso dejaba el perfil
siempre con el terreno solo y un aviso —«la red todavía no tiene resultados»—
que además culpaba al usuario de no haber calculado. Los resultados sí estaban:
guardados en los campos `presion`, `carga`, `q_ls`, `v_ms`, `hf_m` y `j_mkm` de
las propias capas. `resultados.leer_resultados()` es el camino de vuelta de
`volcar_resultados()`, y el perfil lo llama antes de armarse. Se leen de la capa
y no de la red que quedó en memoria a propósito: así el perfil funciona también
al abrir el proyecto al día siguiente, sin recalcular.

### La válvula no suma metros

Una válvula se dibuja con **dos clics** —hacen falta dos nodos— y de ahí le
queda una longitud de dibujo. Pero en EPANET la válvula es un **punto**: no
tiene longitud, no se compra por metros y no aparece en el metrado. Hasta la
0.13.3 el resumen la sumaba en «Longitud total» y el metrado no, de modo que
los dos números del mismo panel no cuadraban —una válvula trazada larga sobre
la ortofoto podía añadir cientos de metros de tubería que no existen— y ninguno
de los dos estaba visiblemente mal, que es la peor forma de estar mal. Ahora la
fila se llama **«Longitud de tuberías»**, cuenta solo tubería y cuadra con el
metrado, y debajo se dice cuántas bombas y válvulas hay para que su ausencia no
parezca un olvido. El perfil longitudinal tenía el mismo problema y también está
corregido: la válvula, como la bomba, es un salto vertical en la misma abscisa.

Un fallo más de la misma familia, corregido en la 0.13.2 y que impedía trabajar:
la válvula estaba entrando en las comprobaciones de **tubería**, así que la
revisión le exigía diámetro interior de catálogo y longitud —dos errores
*bloqueantes*— a un elemento que en EPANET no tiene ni lo uno ni lo otro, y
cualquier red con una válvula dibujada no se podía calcular. La 0.13.0 ya lo
había resuelto al escribir el .INP, pero no en la revisión, que es donde el
usuario se topaba con ello.

## Modelo de emisor

Seleccionable por proyecto en *Parámetros del proyecto* (sección Modelo hidráulico):

- **Demanda fija** — cada emisor consume su caudal nominal. Rápido, para
  predimensionar.
- **Dependiente de la presión** — q = k·H^x, resuelto por iteración de punto
  fijo con amortiguamiento. Es el que hay que usar para evaluar uniformidad:
  devuelve CU de Christiansen, DU del cuarto bajo y variación de caudal.

Los goteros autocompensantes (x ≈ 0) entregan su caudal nominal por encima de
`p_min`; por debajo dejan de regular y se aproximan como turbulentos,
q = q_nom·√(P/p_min). EPANET no modela la autocompensación, así que en el .INP
esos emisores van con su caudal nominal como **demanda fija** y el plugin lo
avisa en un solo mensaje agrupado.

### Añadir o modificar un emisor

El catálogo de emisores se edita en *Parámetros del proyecto* → Catálogos →
**Emisores…**, o con el botón **Editar…** junto al emisor del lateral (el
botón **q-H…** abre lo mismo, en la pestaña de la curva). A la izquierda está
la lista: **Nuevo** añade uno con datos de partida, **Duplicar** copia el
elegido (lo más rápido para otra boquilla de la misma familia) y **Quitar** lo
borra, salvo que haya emisores dibujados con él: esos se cambian antes con
*Configurar emisores*.

En **Datos y ecuación** van el nombre, el tipo, el caudal y las presiones
mínima, nominal y máxima, el radio de mojado, el CV de fabricación y el costo.
La **ecuación** se escribe tal como viene en la ficha:

| Se escribe | Se entiende |
|---|---|
| `q = 0.68·H^0.5`, `0,68*h^0,5`, `q=2.1 P**0.48`, `Q = 1.2·H^(0.46)` | k y x |
| `0.95·√H` | x = 0.5 |
| `2.0` | autocompensante, x = 0 |

Debajo se eligen las unidades en que viene: el caudal en L/h, L/s, m3/h o gph
y la presión en m.c.a., bar, kPa, psi o kgf/cm². El plugin la pasa a L/h y
m.c.a. y enseña el k y el x resultantes, que también se pueden tocar a mano.
Una ficha con q = 0.72·P^0.46 en bar queda como q = 0.247·H^0.46 en metros.
*Caudal nominal con la ecuación* pone como nominal lo que da la ecuación a la
presión nominal, y si no casan se avisa.

Al guardar, lo cambiado llega a lo ya dibujado, en un solo Ctrl+Z: un emisor
renombrado cambia de nombre en `red_nodos`, y uno con otro caudal o presión
nominal se los pasa a sus nodos, conservando cuántos emisores agrupa cada uno.

### La curva del fabricante

La raíz cuadrada de arriba es una suposición. Desde la 0.30 cada emisor del
catálogo puede llevar su **curva presión-caudal** medida, en la pestaña
**Curva del fabricante** del mismo diálogo. Se pega la tabla de la ficha
técnica (de **un** emisor, admite coma decimal, tabulador o punto y coma),
diciendo antes en qué unidades viene, y se ve dibujada contra la ecuación y
contra la banda de presión. *Ajustar a la curva* saca de sus puntos el k y el
x de la ecuación, por mínimos cuadrados en logaritmos, con su R².

Con curva, el caudal sale de ella en todo el plugin: el solver interno, el
reparto PDA, el dimensionado del lateral y la revisión de subunidades.

- Entre dos puntos se interpola en línea recta.
- Por debajo del primero, el emisor se trata como un orificio (q ∝ √H).
- Por encima del último, se prolonga con el exponente de su último tramo.
- El exponente x que usa la tolerancia de presión es el **local** de la
  curva a la presión nominal: casi 0 en un autocompensante que regula, 0.5 o
  más en uno que no.

El diálogo dice entre qué presiones regula la curva (±5 % del nominal) y deja
pasar ese rango a la banda del emisor con un botón.

EPANET solo conoce q = k·H^x, así que con curvas el reparto del caudal lo hace
el plugin, como cuando los emisores tienen mínimos distintos: EPANET resuelve
la red con demandas y el plugin las corrige con la curva hasta que dejan de
cambiar. El .INP exportado lleva la fórmula y lo avisa. La curva se guarda en
el catálogo del proyecto, dentro del .qgz.

## Lateral equivalente

En una finca grande, un nodo por gotero son decenas de miles de nodos: QGIS se
vuelve lento al dibujar, al guardar y al calcular. En el panel Diseño, con la
herramienta Lateral o Portalateral, *Modelo del lateral* ofrece **Lateral
equivalente**: cada lateral es un solo tramo, que sigue el dibujo hasta el
último emisor, con un nodo al final que lleva todos sus emisores.

La pérdida se calcula con la **longitud hidráulica F·L**, donde F es el factor
de Christiansen de ese lateral. F se calcula sumando tramo a tramo, así que
vale con el primer emisor a media separación, con un lateral recortado contra
el lindero o con separaciones irregulares, y coincide con la fórmula de
Christiansen y Jensen-Fratini en el caso regular. Con Hazen-Williams la pérdida
es una potencia fija del caudal (m = 1.852) y F sale exacto. Con Darcy-Weisbach
no hay un m fijo, porque el factor de fricción cambia con el Reynolds a lo largo
del lateral: F se calcula sumando con la fórmula real y el caudal nominal (en un
lateral de 13.6 mm con 100 goteros de 2 L/h el exponente efectivo ronda 1.98, y
suponer 1.75 dejaba la presión final 6 cm más alta). La longitud real sigue siendo
la del dibujo, que es la que va al metrado. El factor se guarda en el campo
`f_salidas` del tramo, y el número de emisores en `n_emis` del nodo.

Contra el mismo lateral con un nodo por emisor:

- con demanda fija la presión al final es **la misma** (dentro de milímetros);
- con emisores que dependen de la presión, difiere unos centímetros (2 con
  Hazen-Williams, 4 a 5 con Darcy-Weisbach) y el caudal total en menos de un 3 %;
- en una subunidad de 9 000 emisores, el modelo pasa de 9 121 nodos a 181 y
  generar y calcular se hacen de 0,7 s a 0,04 s, con la misma presión mínima y
  el mismo caudal.

La presión que da el modelo es la del final del lateral. Por eso, después de
calcular se reconstruye el **perfil de presiones** a lo largo de cada lateral
equivalente, con salida uniforme y cota lineal entre sus extremos:

    P(x) = H_entrada − z(x) − hf·(1 − (1 − x)^(m+1))

(con Darcy-Weisbach, la fracción de pérdida acumulada se suma con la fórmula
real en vez de usar el exponente)

En un lateral que baja, la presión mínima queda a mitad de camino y no al
final: el estado del emisor, la presión mínima del resumen y la columna *P mín
lat.* de la tabla de emisores usan ese mínimo. Las tablas, la uniformidad de
emisión y el metrado cuentan los emisores reales del nodo, no uno.

Lo que se pierde es el detalle emisor a emisor en el mapa. Para una subunidad con
mucho desnivel dentro del lateral, o para revisar un lateral concreto, use
*Un nodo por emisor*.

## Modelo de demanda: DDA y PDA

EPANET 2.2 admite dos modelos, y el plugin los expone en *Proyecto → Modelo de
demanda*:

- **DDA** (por demanda) — el nodo recibe su caudal nominal haya o no presión
  para ello; si falta, EPANET lo compensa con presiones negativas. Es la
  verificación clásica: *¿entrega la red el caudal previsto?*
- **PDA** (dependiente de la presión, fórmula de Wagner) — el caudal se reduce
  cuando falta presión. Es lo que ocurre en campo.
- **Automático** (por defecto) — PDA si los emisores se modelan por presión,
  DDA si son de demanda fija.

Con PDA, EPANET usa la misma física que el solver interno: la fórmula de Wagner
con presión mínima 0, presión requerida = `p_min` del emisor y exponente 0.5 es
exactamente el modelo interno de un autocompensante fuera de banda. Contrastado
sobre 400 emisores fuera de banda: coinciden dentro de **0.05 m**.

### Una presión mínima por emisor, no una para toda la red

EPANET fija la presión requerida del PDA una sola vez para toda la red. Si el
proyecto mezcla emisores con mínimos distintos (goteros de 7 m y
microaspersores de 10 m, o dos modelos de autocompensante), cualquier valor
equivoca a alguno: con el mayor, los de mínimo bajo entregan menos de lo que
darían; con el menor, los de mínimo alto entregan más.

Desde la 0.23, cuando hay mínimos distintos el plugin no usa el PDA de EPANET.
Usa EPANET para lo que hace mejor, resolver la red con unas demandas dadas, y
reparte él el caudal con la ley de cada emisor:

1. calcula en DDA con una demanda por consumo, al principio la nominal;
2. con la presión que sale, cada emisor dice cuánto entregaría de verdad, con
   su propia presión mínima (la misma ley del solver interno);
3. corrige la demanda hacia ese caudal y repite, con amortiguación, hasta que
   ningún emisor cambie más de 0.005 L/h.

Suelen bastar cinco o seis pasadas. En redes ramificadas coincide con el
solver interno dentro de 0.01 L/h y 0.01 m, y a diferencia de él vale también
para redes con mallas. El panel dice cuántas pasadas hicieron falta. Con un
solo mínimo en toda la red se sigue usando el PDA de EPANET, que da lo mismo en
una sola pasada. El `.inp` exportado lleva la presión mayor, porque EPANET no
admite otra cosa, y lo avisa.

### El criterio de convergencia importa

El `Accuracy` por defecto de EPANET (0.001) está pensado para caudales de
abastecimiento en L/s. Con emisores de riego se detiene antes de tiempo: medido,
un gotero a 1 m de presión devolvía **0.956 L/h en vez de los 0.605** que exige
Wagner — un 58 % de error. El plugin usa `Accuracy = 1e-6` y 500 iteraciones
(`ParametrosProyecto.precision_epanet`). Con eso, EPANET reproduce Wagner
**exactamente** por debajo de la presión requerida.

### Un sesgo de EPANET que conviene conocer

En modo PDA, EPANET 2.2 **no recorta el caudal en la presión requerida**: por
encima de ella sigue sumando un caudal proporcional a la presión, con una
pendiente interna fija (`1/CBIG` = 1e-8 CFS por pie). Medido contra los motores reales,
constante entre 10 y 100 m de presión:

| Motor | Pendiente residual | Error en un gotero de 1.6 L/h a 20 m |
|---|---|---|
| EPANET 2.2.0 | 9.290e-10 m³/s por metro | +2.7 % |
| EPANET 2.3.5 | 9.290e-11 m³/s por metro | +0.27 % |

La 2.3 lo reduce diez veces (`CBIG` pasó de 1e8 a 1e9), otra razón para
preferir `owa-epanet`.

Para una red de abastecimiento, con caudales en L/s, es invisible. Para riego
por goteo pesa:

Con EPANET 2.2, el error a 20 m sobre distintos emisores:

| Emisor | Error |
|---|---|
| 1.6 L/h | +2.7 % |
| 4 L/h | +1.1 % |
| 16 L/h | +0.27 % |
| 100 L/h | +0.04 % |

El plugin lo calcula según la versión detectada y sobre la red concreta y avisa si supera el 1 %. Es un
artefacto numérico, no un resultado, y es **nulo justo donde importa**: en los
emisores con poca presión. El solver interno no lo tiene.

## Los cuatro criterios de dimensionamiento

| Criterio | Dónde está | Qué hace |
|---|---|---|
| Velocidad admisible | `core.dimensionado.por_velocidad` | Menor diámetro comercial con v ≤ v_max |
| Variación de presión | `core.dimensionado.verificar_lateral` | Christiansen con primera salida a media separación, corrección de Jensen-Fratini y longitud equivalente por conexión del emisor. La "regla del 20%" generalizada al exponente x real: Δp_adm = (Δq/q)/x · p_nom. En emisores autocompensantes (x ≈ 0) el caudal no depende de la presión, así que lo que manda es la banda de regulación: Δp_adm = p_max − p_min. Desde la 0.30 el lateral solo tiene **su parte** (55 % por defecto) y el portalateral el resto; antes el lateral se comparaba con la admisible entera |
| Diámetro económico | `core.economia.analizar` | Mínimo costo anual = CRF·(costo·L) + tarifa·kWh/año, con la energía contada solo cuando el tramo está en la ruta crítica de cada turno. Requiere precios cargados en el catálogo |
| Telescópico | `core.dimensionado.dimensionar_portalateral` | Programación dinámica con frente de Pareto sobre (pérdida, costo), con diámetro no creciente aguas abajo y tope de diámetros distintos. Es el **óptimo exacto**, verificado contra enumeración exhaustiva |

## Temperatura del agua

*Parámetros del proyecto → Modelo hidráulico → Temperatura del agua* (20 °C por
omisión). Darcy-Weisbach calcula el Reynolds con la viscosidad del agua a esa
temperatura (Vogel para la dinámica, Kell para la densidad): 1.31 mm²/s a
10 °C, 1.00 a 20 °C y 0.80 a 30 °C. En un lateral, que trabaja con Reynolds
bajo, el agua de pozo a 10 °C pierde unos pocos por ciento más que a 20 °C, y
la de un reservorio al sol a 30 °C, menos. La misma viscosidad relativa se
escribe en «Viscosity» al exportar a EPANET, así que el motor calcula con la
misma. Hazen-Williams no depende de la temperatura. El golpe de ariete simulado
usa esta temperatura para la presión de vapor, y la cota de la fuente como
altitud para la atmosférica.

## Hasta dónde vale Hazen-Williams

Hazen-Williams se ajustó con agua en tuberías de abastecimiento: régimen
turbulento y diámetros de conducción. En un lateral de riego el Reynolds baja
tanto que la fórmula se separa de Darcy-Weisbach, **y lo hace por debajo**.
Medido sobre una cinta de 13.8 mm interiores, contra Darcy-Weisbach con
Swamee-Jain:

| Reynolds | hf de Hazen-Williams / hf de Darcy-Weisbach |
|---|---|
| 51 000 | 1.00 |
| 25 500 | 0.95 |
| 13 900 | 0.89 |
| 7 700 | 0.83 |
| 3 800 | 0.78 |
| 500 (laminar) | 0.33 |

Ese es el lado peligroso: una pérdida subestimada es una presión de entrada
subestimada, y en campo eso se ve como emisores que no llegan al final del
lateral. Por eso el plugin avisa, en dos sitios y solo cuando el desvío pasa del
10 %, que es el umbral por debajo del cual no merece ruido:

- al **verificar un lateral**, con su propio caudal, antes de dibujar nada;
- al **verificar la red** ya calculada, listando las tuberías afectadas y
  nombrando la peor con su desvío.

No se avisa por el diámetro sino por el desvío real. Una tubería de 32 mm a
buena velocidad está dentro del 10 % y no merece mensaje; la misma tubería con
el caudal de un lateral, sí. El aviso nunca bloquea el cálculo.

Nótese que el desvío **no es monótono** con el caudal. El peor caso no está en
el caudal más pequeño sino en la banda de transición, entre Reynolds 2300 y
4000, donde el plugin interpola entre laminar y turbulento; más abajo, ya en
laminar franco, vuelve a dispararse.

### La conexión del emisor, con el método del proyecto

La pérdida que añade el emisor dentro del tubo se cuenta como longitud
equivalente: 0.23 m para inserción exterior, 0.10 m para integrado en línea,
0.35 m para emisor grande, y lo que diga el fabricante si se pasa a mano. Hasta
la 0.17.3 esa parte se calculaba **siempre con Hazen-Williams**, aunque el
proyecto estuviera en Darcy-Weisbach: en una cinta daba 6.92 m donde
Darcy-Weisbach da 7.67, y sobre todo mezclaba dos leyes de fricción dentro de la
misma suma. Ahora sigue al método del proyecto.

Importa sobre todo en cinta. Con emisores cada 10 cm y 0.10 m equivalentes por
emisor, el lateral se comporta **como si midiera el doble**: en una cinta de
60 m la pérdida pasa de 2.33 a 3.93 m y el CU de 96.7 a 93.5 %. Ese dato del
fabricante pesa más que afinar la rugosidad.

## Cuando el portalateral no se puede dimensionar

El plugin distingue cuál de las tres restricciones bloquea, y lo dice con
números:

- **Falta diámetro** — el caudal de cabecera exige más sección de la que hay en
  el catálogo. Informa el diámetro interno necesario, el mayor disponible, y
  cuánto bajaría alimentando por el centro.
- **El desnivel** — la subida del portalateral consume la carga admisible antes
  de contar la fricción. El portalateral debe seguir la curva de nivel; son los
  laterales los que van a favor de la pendiente.
- **Falta carga** — velocidad holgada pero la pérdida no cabe en el presupuesto.

## Pérdida de carga: continua, local y gradiente

Un tramo pierde carga por dos motivos, y desde la 0.9.0 se guardan por separado:

**Por omisión, desde la 0.55.0, Darcy-Weisbach y sin pérdidas locales.**
Darcy-Weisbach (con Swamee-Jain) vale para cualquier diámetro y caudal, mientras
que Hazen-Williams se sale de su rango en laterales y tuberías chicas, y ahí da
menos pérdida de la real. Las pérdidas locales se activan en *Proyecto ▸
Parámetros* con «Incluir pérdidas locales»; el porcentaje sobre la fricción
solo se puede editar con ellas activadas. Un proyecto guardado conserva lo que
tenía: el cambio solo afecta a los proyectos nuevos.

| Campo | Qué es |
|---|---|
| `hf_c_m` | **Continua**: la fricción a lo largo del tubo, por Hazen-Williams o Darcy-Weisbach |
| `hf_l_m` | **Local**: los accesorios —codos, tes, válvulas—, por su K sumada o por el porcentaje a tanto alzado |
| `hf_m` | El **total**, que es la suma de las dos |
| `j_mkm` | El **gradiente de fricción**: `1000 · hf_c_m / longitud` |

Iban juntas hasta la 0.8.4, y eso hacía que `j_mkm` no cuadrara con las tablas
ni con un cálculo a mano: en un tramo de 72 m con 21 mm de diámetro, la fricción
son 90.9 m/km y el campo mostraba 100.0, porque llevaba dentro el 10% de
accesorios. Ahora cada número es lo que dice ser, y las dos partes suman el
total exactamente.

**Cómo llega el tanto alzado a EPANET.** La K de accesorios EPANET la entiende
tal cual, en la columna MLoss. Un porcentaje sobre la pérdida continua no tiene
casilla donde ponerse, así que se escribe como **longitud equivalente**: la
pérdida es proporcional a la longitud en las dos formulaciones, de modo que

    hf·(1 + f)  =  hf(L·(1 + f))

es una igualdad, no una aproximación. Y es además como se ha mayorado toda la
vida en el diseño de riego: «añada un 10% de longitud por accesorios». Al leer
los resultados, la parte local se reconstruye deshaciendo ese factor, así que el
desglose y el gradiente salen iguales con los dos motores.

Los campos `hf_c_m` y `hf_l_m` se añaden solos a un `red_tramos` de un proyecto
anterior la primera vez que se calcula. Si no se pudieran añadir, el cálculo
funciona igual: solo faltaría el desglose.

## Aviso de gradiente hidráulico

**El control de velocidad no basta.** La velocidad crece con D⁻² y el gradiente
con D⁻⁵, así que una tubería demasiado estrecha para su papel puede ir a 1.24
m/s —cómodamente por debajo del máximo de 1.8— y estar perdiendo 91 m/km. Es
exactamente lo que pasa cuando se dibuja una matriz y se le deja el diámetro por
defecto de un lateral: 7.2 m de pérdida en 72 m de tubería, y ni un aviso.

Por eso, al calcular y en **Verificar red**, se avisa de las tuberías cuyo
gradiente de fricción es alto **para lo que son**:

| Tipo de tramo | Aviso por encima de |
|---|---|
| Lateral | 150 m/km |
| Portalateral | 80 m/km |
| Secundaria | 40 m/km |
| Matriz, impulsión | 30 m/km |

El umbral no puede ser único porque J depende sobre todo del diámetro, y cada
papel en la red tiene el suyo:

```
 DI mm    v=0.5   v=1.0   v=1.5   v=2.0     (m/km, Darcy-Weisbach)
  13.6     32.6   107.8   219.2   364.0     laterales
  21.0     18.6    62.4   127.6   212.5
  35.2      9.7    32.8    67.5   112.8     portalaterales
  57.0      5.3    18.2    37.5    62.9
  90.0      3.0    10.4    21.6    36.3     matriz y conducción
 141.0      1.7     6.1    12.6    21.2
```

Un lateral de 13.6 mm a 1 m/s va a 108 m/km y es un diseño perfectamente normal;
una matriz bien dimensionada no pasa de 20-30. Son **reglas de dedo**, no
normas: el criterio que de verdad manda es el de variación de presión —que entre
el emisor mejor y el peor de una subunidad no haya más del 20% de la presión
nominal—, y ese ya se comprueba al dimensionar. Esto es la red de seguridad para
el caso que la velocidad no delata.

El aviso necesita resultados: sin caudal no hay gradiente. Al calcular sale
solo; en **Verificar red** se usan los del último cálculo, y solo para los
tramos que siguen siendo el mismo —mismo id y mismo diámetro—, porque revisar
con números viejos un tramo que el usuario acaba de cambiar sería dar un
veredicto sobre un diseño que ya no existe.

## Agrupación de emisores

Un lateral de goteo puede tener cientos de emisores. El campo *Agrupar emisores
cada N* junta N emisores en un nodo con caudal N veces mayor. Con N = 1 el
modelo es exacto; con N > 1 se asume que los N agrupados trabajan a la misma
presión, lo que es razonable mientras N·separación sea pequeño frente al largo
del lateral.

## Por qué el solver interno y EPANET pueden no coincidir

Con la red bien dimensionada coinciden dentro de **0.001 m** de presión. Cuando
aparecen presiones negativas divergen, y es esperable:

- **EPANET** hace análisis *por demanda* (DDA): entrega el caudal nominal aunque
  no haya presión para ello, y compensa con presiones absurdamente negativas.
- **El solver interno** recorta el caudal cuando la presión cae, que es lo que
  físicamente ocurre.

Con **emisores autocompensantes** pasa lo mismo en cuanto quedan por debajo de
su presión mínima, aunque las presiones sigan siendo positivas: EPANET les da el
caudal nominal igualmente —y por eso devuelve CU = 100 %, que es el supuesto de
partida y no un resultado—, mientras el solver interno recorta el caudal y da
presiones algo más altas con un CU realista.

Ninguno de los dos está mal: los dos están diciendo que falta presión. El
resumen indica cuántos emisores están fuera de banda y marca el CU como
*impuesto* cuando todos los caudales son iguales por construcción.

Para juzgar **uniformidad**, use el solver interno. Para el **cálculo hidráulico
formal**, EPANET.

### Lo que el solver interno no resuelve, y por qué

Hay un caso en que no es que difiera: es que **no es su problema**. El solver
acumula consumos desde las hojas hasta la fuente, de modo que el caudal lo
mandan los consumos. En el ejemplo clásico del **flujo por gravedad entre dos
depósitos** —dos láminas de agua a distinta cota unidas por una conducción— no
hay ningún consumo: el caudal lo impone la diferencia de nivel, y el solver
devuelve cero. Correctamente, dentro de lo que sabe hacer.

Hasta la 0.13.2 lo devolvía **en silencio**, que es lo peor que se puede hacer,
porque un cero parece un resultado. Ahora la revisión avisa antes de calcular, y
distingue dos cosas que antes recibían el mismo mensaje:

- **Fuentes unidas entre sí** (`fuentes_unidas`): hay más de un nivel fijo en el
  mismo trozo de red. Calcule con EPANET, que sí lo resuelve.
- **Fuentes independientes** (`varias_fuentes`): cada una alimenta su parte, sin
  relación entre ellas. Eso el solver lo hace bien.

El aviso anterior decía que «el caudal se reparte entre todas según sus cargas».
No era cierto de este solver, y era justo el caso en que hacía falta la verdad.

Con EPANET el mismo ejemplo sale: 40 m de desnivel, 1000 m de PVC de 152 mm y
C = 150 dan **49.2 L/s**. La prueba lo compara contra una fórmula de
Hazen-Williams escrita a mano dentro del propio archivo de pruebas, no contra el
módulo de hidráulica del plugin: si los dos estuvieran equivocados de la misma
manera, coincidirían y la prueba no diría nada.

### Y por qué ese número no es el del manual

Con los 1000 m dibujados, la fórmula da 51.8 L/s, no 49.2. La diferencia no es
un error: el .INP lleva la longitud **mayorada un 10 %** como longitud
equivalente por accesorios (ver [Pérdida de carga](#pérdida-de-carga-continua-local-y-gradiente)), así que EPANET calcula con 1100 m.
Es lo correcto para diseño de riego y lo incorrecto para reproducir un ejemplo
de libro, de modo que desde la 0.13.2 el propio archivo lo dice en un comentario
encima de `[PIPES]`, con dónde desactivarlo. Se apaga en **Parámetros del
proyecto → pérdidas locales**.

**Hasta la 0.9.0 había además una divergencia que no era esperable**, y esta sí
era un fallo: el porcentaje de pérdidas locales a tanto alzado no llegaba al
.INP. El solver interno recargaba la pérdida un 10% y EPANET no sabía nada, así
que la misma red daba dos resultados según el botón que se pulsara. Ninguna
prueba lo veía porque todas las comparaciones contra EPANET apagaban las
pérdidas locales: la única parte del cálculo que los dos motores no compartían
era justo la que no se probaba. Ahora se escribe como **longitud equivalente**
(ver [Pérdida de carga](#pérdida-de-carga-continua-local-y-gradiente)), que es una igualdad exacta, y las dos comparaciones nuevas lo
vigilan.
