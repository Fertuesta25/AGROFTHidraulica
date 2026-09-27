# Bombas

Curvas H-Q, ficha técnica, NPSH y el catálogo de electrobombas Pedrollo serie F.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Bombas

Una bomba es **un tramo**, no un nodo — igual que en EPANET. Va del punto del que
aspira (pozo, cisterna o reservorio, de carga fija) al punto del que arranca la
red, y por eso se dibuja con dos clics. Cada elemento tiene su icono: triángulo
azul el reservorio, pentágono azul oscuro la succión, línea magenta gruesa la
bomba.

**La curva** se define en la pestaña *Dibujo* del panel, de las tres formas que
admite EPANET —o tecleando la ficha del fabricante, más abajo—:

| Forma | Cuándo | Qué hace |
|---|---|---|
| Un punto | aún no hay bomba elegida | Cierre a 1.33·H y caudal máximo a 2·Q, la regla de EPANET |
| Tres puntos | catálogo resumido | Ajusta H = h0 − b·Q^c con el algoritmo del motor (`powercurve`) |
| Varios puntos | curva del fabricante | Interpola linealmente entre ellos, como EPANET |

### La ficha técnica

*Curva desde ficha técnica…* —en el panel, y también en el menú **Proyecto** de
la barra— abre una tabla donde la ficha del fabricante se teclea o se pega tal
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

**Punto de funcionamiento.** La pestaña *ADT* separa la altura estática —desnivel,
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
