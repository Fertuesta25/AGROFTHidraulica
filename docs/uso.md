# Guía de uso

La barra de herramientas, el flujo de trabajo, el dibujo y la edición de la red, y las capas de resultados.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## La barra de herramientas y el menú

Desde la 0.84 la barra va por etapas del diseño, en el orden del curso, y el menú
*Complementos → AGROFT Riego* tiene un submenú por etapa con las mismas
acciones:

```
[Panel] │ [Agronomía ▾] │ [Trazado ▾] [Lateral] [Portalateral] [Tubería] │ [Elementos ▾] │ [Cálculo ▾] │ [Verificación ▾] │ [Salidas ▾] │ [Proyecto ▾] │ [Buscar]
```

Desde la 0.84.1 los botones llevan solo icono con desplegable, como QGISRed; el
nombre de la etapa sale al dejar el ratón encima. **Agronomía**, **Trazado** y
**Elementos** repiten con un clic la última acción elegida en su menú (el icono
la muestra, y si es una herramienta del mapa el botón queda hundido mientras
está activa); la flecha abre el menú. **Cálculo**, **Verificación**, **Salidas** y
**Proyecto** llevan el icono de la etapa y el clic abre el menú. Lateral,
portalateral y tubería van sueltos porque se usan con la mano en el ratón.
*Proyecto → Nombres de las etapas en la barra* añade los nombres junto a los
iconos, si hay sitio.

**Buscar una herramienta.** En el buscador de QGIS (Ctrl+K, abajo a la
izquierda) escriba «ag » y parte del nombre: «ag perfil», «ag ariete», «ag
turnos». Sin el prefijo también salen, mezcladas con lo demás de QGIS. Las tildes
no importan. El botón *Buscar* de la barra abre el buscador con «ag » ya escrito.

**Atajos de teclado.** Se cambian en *Configuración → Atajos de teclado*.

| Atajo | Acción |
|---|---|
| Alt+1 … Alt+6, Alt+7 | Menú de la etapa (o de Proyecto), bajo su botón |
| Alt+0 | Panel de AGROFT Riego |
| Ctrl+Alt+S / L / K / J | Dibujar subunidad, lateral, portalateral, tubería |
| Shift+F9 | Verificar red |
| F9 | Calcular con EPANET |
| Ctrl+F9 | Resultados del cálculo (panel en Cálculo) |
| F8 | Perfil de la conducción (ruta crítica) |

| Etapa | Contiene |
|---|---|
| **1. Agronomía** | Diseño agronómico |
| **2. Trazado** | Dibujar fundo · Copiar fundos de otra capa · Dibujar subunidad de riego · Dividir el fundo en subunidades · Líneas y plantas del cultivo · Subunidad con líneas y plantas · Copiar subunidades de otra capa · Ordenar y numerar subunidades · Separar subunidades con el mismo id · Revisar fundos y subunidades · Diseñar subunidades · Diseño automático (portalaterales, laterales y matriz) · Dibujar lateral · Dibujar portalateral · Dibujar tubería de conducción · Configurar emisores (goteo, microaspersión, aspersión) · Ajustar longitud del tramo · Repetir lateral · Borrar lateral completo · Borrar la red de una subunidad · Invertir sentido del tramo · Partir tramo · Unir tramos en un nodo · Redimensionar terciaria (portalateral) · Área regada por portalateral |
| **3. Elementos y diámetros** | Dibujar bomba · Colocar reservorio · Colocar tanque · Dibujar válvula · Colocar emisor suelto · Muestrear cotas en los nodos · Comprobar autoensamblado · Predimensionar por velocidad · Cambiar diámetro de laterales · Agrandar la conducción por presión · Elegir e insertar bomba · Curva de la bomba desde ficha técnica · Importar curvas de bombas (CSV) |
| **4. Cálculo** | Verificar red · Calcular con EPANET · Calcular (solver interno) · Turnos de riego · Calcular ADT · Programa de riego · Comparar DDA y PDA · Bomba con variador de velocidad · Resultados del cálculo |
| **5. Verificación** | Perfil longitudinal · Perfil de la conducción (ruta crítica) · Subunidades y tolerancia de caudal · Lavado de laterales · Radio de mojado de los aspersores · Presión nominal y golpe de ariete · Golpe de ariete: simular la parada de la bomba · Ventosas y purgas · Reguladoras de presión · Ubicar válvulas en las subunidades · Revisar el cabezal |
| **6. Salidas** | Presentación de la red (filtro por turno y rótulos) · Capas de resultados · Etiquetas y sentido del flujo · Cerrar las capas de resultados · Costos y energía · Optimizar diámetros de la red · Plano del proyecto · Metrado de materiales · Memoria de cálculo · Actualizar la memoria · Exportar .INP · Exportar a AutoCAD (.dxf) |
| **Proyecto** | Panel de AGROFT Riego · Parámetros del proyecto · Crear capas del proyecto · Crear capa de subunidades · Crear capa de fundos · Sanear topología (nodo_ini / nodo_fin) · Mejorar formularios de edición · Autoprueba del plugin en este QGIS |

Los botones que dejan el ratón esperando un clic en el mapa se quedan hundidos
mientras están activos, y solo uno a la vez. Al pasar a cualquier herramienta de
QGIS se sueltan y el autoensamblado vuelve a como estaba.

El panel se abre y se cierra con el primer botón de la barra.

## Autoprueba en su versión de QGIS

**Proyecto → Autoprueba del plugin en este QGIS** hace, en un GeoPackage
temporal y sin tocar su proyecto, lo mismo que se hace al usar el plugin:
dibuja una subunidad colgada de una matriz, la deshace y la rehace en las dos
capas, escribe y deshace miles de valores, calcula (con EPANET si está), revisa
las subunidades, redimensiona la terciaria y los laterales, saca el metrado,
optimiza, diseña los portalaterales de una subunidad y los dibuja y deshace, abre los diálogos, activa las
herramientas de mapa y el autoensamblado y arma un plano. Al terminar lo borra
todo.

El informe dice, paso por paso, si pasó y cuánto tardó, y de lo que falló, la
traza completa. Con *Copiar el informe* se envía tal cual: lleva la versión de
QGIS, de Qt y de Python. Es la forma de saber si algo falla en una versión de
QGIS distinta de aquellas en que se probó el plugin.

## El panel AGROFT Riego

Desde la 0.85 hay un solo panel, con la pestaña Estado y una pestaña por etapa (las mismas de la
barra y del menú, con el mismo icono; solo la pestaña abierta lleva su nombre).
Los antiguos paneles *AGROFT Resultados* y *Presentación de la
red* son ahora páginas de estas pestañas.

| Pestaña | Contiene |
|---|---|
| **Estado** | La lista de cómo va cada etapa (un clic en un paso lo abre) y, debajo, el siguiente paso con su botón. Es la pestaña con la que se abre el panel |
| **Agronomía** | El diseño agronómico aceptado (ETc, necesidades, lámina, tiempo de riego, turnos) y el botón para abrirlo |
| **Trazado** | Las opciones de la herramienta de dibujo activa (subunidad, lateral, portalateral, tubería, fundo); sin herramienta, el MDE y los parámetros del proyecto |
| **Elementos** | Las opciones de la bomba o del emisor suelto al dibujarlos; sin herramienta, accesos a bomba, reservorio, tanque, válvula, predimensionar e insertar bomba, y el **catálogo de bombas** (las de fábrica: Pedrollo F, Hidrostal ISO 2858 y la motobomba Honda, y las suyas, con su marca y un desplegable para ver una sola: ver su curva, nueva, editar, duplicar, quitar, usar al dibujar, importar y exportar CSV) |
| **Cálculo** | El motor EPANET y las páginas Resumen · Emisores · Tramos · Subunidades · Turnos · Bomba |
| **Verificación** | Válvulas · Verificaciones (presión nominal, ariete, ventosas, lavado, reguladoras, revisión de fundos) |
| **Salidas** | Presentación (filtro por turno y rótulos) · Costos · Informes (etiquetas del plano y el último informe, como el metrado) |

Abajo, la franja
**▸ Mensajes (n)** abre y cierra los mensajes. El botón **?** de la esquina abre la ayuda de la
pestaña abierta (qué se hace en la etapa y con qué herramientas); la ventana no
bloquea y sigue a la pestaña.

Desde la 0.86 el perfil, la revisión de la red, el reparto de turnos y el
diagrama de presiones se abren sin bloquear el mapa: se puede mover, acercar y
seleccionar con ellos abiertos. Al calcular o pedir un informe, el
panel salta solo a la pestaña donde va el resultado.

## Las capas del proyecto

Desde la 0.87 las capas del plugin van en grupos, del más pasajero arriba al más
estable abajo:

| Grupo | Contiene |
|---|---|
| **Presentación** | Las capas en memoria de Salidas ▸ Presentación; se quitan solas |
| **Resultados** | *Turnos de riego* (un subgrupo por turno), *Red completa* (presión, velocidad, pérdida, caudal, emisores, flechas) y *Verificación* (ventosas y purgas, reguladoras sugeridas) |
| **Plano de obra** | Rótulos y flechas del plano |
| **Red** | red_nodos, red_tramos, subunidades, área regada, fundo, plantas, calles: lo que se edita |
| **Base** | El MDE y las capas CAD de referencia |
| **Catálogos** | cat_materiales, cat_clases, cat_tuberias |

*Proyecto ▸ Ordenar capas* lo hace en un proyecto existente; los nuevos nacen
así. Las capas que no son del plugin (salvo el MDE y las CAD, que van a Base) se
quedan donde estén.

En **Salidas ▸ Presentación**, *Vistas del proyecto* pasa de una vista a otra
(Diseño, cada capa de resultados, cada turno, el plano de obra) con ◀ ▶: cada
una enciende lo suyo y apaga lo demás del plugin, y se guarda como **tema de mapa**
de QGIS con su nombre. «Crear los temas de todas las vistas» los hace de una vez
(conviene repetirlo tras recalcular).

## El panel Diseño

> Desde la 0.85 lo que aquí se llama «panel Diseño» es la pestaña **Trazado** (o **Elementos**, con la bomba y el emisor suelto) del panel AGROFT Riego.

El panel **Diseño** cambia con la herramienta activa: al elegir *Lateral* enseña la subunidad, el emisor, la
separación, el material, la clase y el diámetro; con *Portalateral*, además, la
separación entre laterales y el telescópico; con *Tubería*, el tipo, el
material y el dibujo a medida; con *Bomba*, la curva. Las herramientas que
piden sus datos en una ventana (tanque, válvula, dividir el fundo en subunidades, siembra) o que no
tienen opciones (borrar, partir, unir, invertir, perfil) enseñan solo su ayuda.
Con *Dibujar fundo* enseña la capa de referencia y el seguir borde. Con
*Portalateral*, el grupo del lateral va **plegado** («▸ Lateral de riego»): un
clic lo abre y el panel se acuerda. El botón *Terminar* suelta la herramienta.

Mientras se dibuja, un **recuadro junto al cursor** dice lo que se está
dibujando y las teclas de la herramienta: con el portalateral, su largo, sus
salidas, dónde va el hidrante y que **H** lo cambia; con la línea de
referencia, el azimut y que Mayús lo ajusta a 15°; en todas, Retroceso, Intro y
Esc. **Esc** borra lo que se lleva dibujado; con nada a medias, suelta la
herramienta, como *Terminar*. La tubería, la subunidad y el fundo tienen su propio cuadro de medida, con la
longitud y el azimut. Se apaga en *Parámetros del proyecto* → Dibujo →
*Mostrar las teclas junto al cursor al dibujar*.

Sin herramienta activa, el panel enseña el **estado del proyecto**: capas,
modelo de elevación, fundos, subunidades, red dibujada, verificación, cálculo,
ADT, presión nominal, turnos, programa de riego y memoria, cada uno con su
marca (hecho, con avisos o pendiente). **Cada paso se abre con un clic en su
nombre**: lo pendiente va en el color de los enlaces, lo hecho en el del texto
(y un clic en «6 subunidades de riego» las revisa). Mientras no hay
subunidades, su fila ofrece las tres formas de tenerlas: *dividir el fundo*,
*dibujar* o *copiar de otra capa*. Debajo van el desplegable del MDE y el
**siguiente paso**, con el botón que lo hace: crear las capas, el fundo o la
subunidad (con un segundo botón para copiarlas de otra capa), verificar,
calcular, la ADT, la presión nominal, los turnos y, al final, la memoria de
cálculo.

Los resultados van en su propio panel, **Resultados**, que se abre solo al
calcular (ver [El panel Resultados](#el-panel-resultados)).

### Parámetros del proyecto

Lo que se fija una vez y vale para todo el diseño está en **Proyecto ▾** →
*Parámetros del proyecto…* (también con el botón de la página de estado). Desde
la 0.81.0 va en secciones que siguen el orden en que se diseña, cada una con una
línea que dice para qué sirve y con barra propia si es larga:

| Sección | Qué lleva |
|---|---|
| Modelo hidráulico | modelo de emisor y de demanda, presión requerida (PDA), pérdida de carga y pérdidas locales |
| Criterios de diseño | velocidad máxima y de lavado, variación de caudal admisible, parte para el lateral, margen sobre la compensación y reajuste de consignas |
| Bombeo y ADT | nivel dinámico, impulsión, eficiencias y margen de seguridad en la ADT |
| Cabezal | cada equipo con su pérdida limpio, su caudal de referencia y hasta cuánto se ensucia |
| Succión y NPSH | la línea de succión |
| Ariete y ventosas | protección antiariete, presión mínima en el transitorio y criterios de las ventosas |
| Costos y energía | moneda, tarifa, horas, días, tasa y vida útil |
| Dibujo | autoensamblado y enganche |
| Catálogos | tuberías, emisores y precios |

Los cambios se aplican al momento; *Cancelar* devuelve los valores que había al
abrir y *Restaurar valores por defecto* solo toca lo del diálogo.

En el panel Diseño, el lateral y el portalateral separan **lo que se dibuja**
(emisor y separaciones; líneas, lados, hidrante y largo) de **su tubería**
(material, clase, diámetro, telescópico y carga admisible), en grupos aparte.
Con el portalateral, el lateral y su tubería van plegados.
Todo se guarda en el proyecto (ver [Los parámetros se guardan en el
proyecto](#los-parámetros-se-guardan-en-el-proyecto)).

### Los iconos

Desde la 0.9.2 cada botón es una **tarjeta de esquinas redondeadas con el glifo
calado en claro**, al modo de RedRiego: el verde `#0D6B3F` y la tinta `#E6F7EE`
están muestreados de una captura de su barra, no elegidos a ojo.

Con una diferencia. RedRiego tiene diez botones y todos del mismo verde; AGROFT
tiene cuarenta acciones, y una barra entera de un solo color deja de tener
color. Así que la tarjeta se tiñe según la familia de la acción:

| Color | Qué agrupa |
|---|---|
| Azul `#1D5FA8` | Dibujo de la red: subunidad, dividir el fundo, siembra, lateral, portalateral, tubería |
| Turquesa `#0B6E66` | Elementos: bomba, reservorio, tanque, válvula, emisor |
| Naranja `#B4480F` | Cálculo: verificar, predimensionar, calcular, turnos, ADT, comparar |
| Pizarra `#475569` | El panel y el menú **Proyecto** |
| Ámbar `#8A5A12` | El menú **Edición** |
| Morado `#5B2E86` | El menú **Análisis** |

Un botón con desplegable cambia de dibujo al recordar la última herramienta,
pero no de color: por el color se sigue sabiendo qué familia es.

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

Un dibujo que se quitó: *Dividir el fundo en subunidades* y *Líneas y plantas del cultivo*
llevaban encima, en diagonal y en naranja, la línea de referencia que se traza
para usarlos. Tenía su lógica —es el gesto con el que se maneja la
herramienta—, pero a 24 píxeles esa diagonal no se lee como una línea de
referencia: se lee como la barra de «prohibido», que es justo lo contrario de
lo que dice un botón que sirve. Ahora quedan el lindero con su rejilla y el
lindero con sus plantas, que es lo que cada herramienta produce.

## Flujo de trabajo

La página de estado del panel Diseño va diciendo el siguiente paso; este es el
orden completo.

1. **Proyecto ▾** → *Crear capas del proyecto* genera un GeoPackage con
   `red_nodos`, `red_tramos` y `riego_sectores`. (En un proyecto hecho con una
   versión anterior, **Proyecto ▾** → *Crear capa de subunidades* la añade al mismo
   GeoPackage sin tocar lo demás.)
2. Cargue el MDE y elíjalo en la página de estado del panel. Las cotas se
   muestrean automáticamente al dibujar; **Proyecto ▾** → *Muestrear cotas*
   rellena las de los nodos que ya existan.
3. Revise **Proyecto ▾** → *Parámetros del proyecto*: modelo de emisor y de
   demanda, pérdida de carga, velocidad máxima, datos de bombeo.
4. Dibuje la **subunidad de riego** con el botón **Fundo y subunidades**: es el lindero
   de la parcela que riega una válvula, un clic por vértice y clic derecho para
   cerrar. Con una subunidad activa, los laterales dejan de ser todos del mismo
   largo y se cortan en el borde real (ver [Subunidades de riego](sectores-y-turnos.md#subunidades-de-riego)).
5. Elija **Portalateral**: el panel enseña sus opciones y las del lateral.
   Configure el emisor y la separación y trace el portalateral: coloca las
   salidas cada `separación entre líneas`, genera los laterales al lado que
   corresponda, y lo dimensiona, telescópico si está marcado. Con **Laterales
   por línea** en 2, 3 o más (doble línea de goteo, varias mangueras por hilera
   de palma o frutal), de cada línea de cultivo salen esos laterales, separados
   lo que diga *Separación entre laterales de una línea* y centrados en la
   línea: con dos a 2 m, uno va 1 m a cada lado de la hilera. Cada lateral sale
   del portalateral por su propia salida, y el portalateral se dimensiona con
   todos. Si los laterales de una línea ocuparan más que la distancia entre
   líneas, se avisa y no se genera nada. **Lateral** dibuja
   un lateral suelto: clic izquierdo por vértice, clic derecho para terminar, y
   la barra de estado va mostrando la longitud, los emisores y el caudal.
6. Ponga el origen del agua desde **Elementos ▾**. Por **gravedad**,
   *Reservorio*: un clic donde está el espejo de agua, y edite `carga_fija` con
   su cota real. Con **bomba**, *Bomba*: el panel enseña la curva; dos clics,
   succión e impulsión (ver [Bombas](bombas.md)).
7. **Una el origen con la red** con **Tubería**, desde el reservorio o la
   impulsión de la bomba hasta la cabecera del portalateral. Sin este paso el
   origen queda suelto y ningún nodo recibe agua. Los extremos se enganchan al
   nodo que ya exista en ese punto; el plugin activa el autoensamblado por
   usted (ver [Autoensamblado](#autoensamblado)). Si la conducción se replantea
   a medida, ponga los metros en *Longitud por vértice* (ver [Dibujar a
   medida](#dibujar-a-medida-tipo-cad)).
8. **Calcular ▾** → *Verificar red* dice si falta algo antes de calcular;
   *Predimensionar* asigna diámetros por velocidad a las tuberías que elija
   (ver [Predimensionar por velocidad](#predimensionar-por-velocidad)); y *Calcular con
   EPANET* resuelve la red y abre el grupo **Resultados** con la presión, la
   velocidad, el gradiente y el caudal (ver [Las capas de
   resultados](#las-capas-de-resultados)). Las capas de diseño conservan su
   simbología.
9. **Calcular ▾** → *Calcular ADT*, con los datos de bombeo y el cabezal de
   *Parámetros del proyecto*. Luego **Análisis ▾** → *Presión nominal y golpe
   de ariete*, *Revisar el cabezal…* (lo que pierde y cuesta cada equipo, y
   la batería de filtros de arena; ver [Bombas](bombas.md#el-cabezal-de-riego)),
   *Metrado* y *Memoria de cálculo*.

Si edita la red a mano con las herramientas de QGIS, ejecute después
**Proyecto ▾** → *Sanear topología*: asigna id a los elementos que no lo tengan, rellena
`nodo_ini`/`nodo_fin` enganchando los extremos de cada línea al nodo más cercano
y crea los nodos de unión que falten.

Desde la 0.103 **respeta lo que ya está bien**: si un tramo apunta a un nodo que
existe y está en su extremo, no se toca, aunque haya otro nodo en el mismo punto
(las salidas de dos válvulas del mismo hidrante, la unión de un portalateral y
el final del lateral vecino). Y si apunta a un nodo que **ya no existe**, lo
vuelve a poner con ese nombre, en el extremo del tramo y con la cota del nodo
que haya ahí, en vez de engancharlo al vecino.

Desde la 0.57.0, antes de eso **parte las tuberías que tienen un nodo encima**
sin estar partidas en él, usando ese mismo nodo. Es la causa más común de una
red partida: la matriz se dibuja de un tirón y después se cuelgan de ella los
hidrantes o los ramales; en el mapa se ven unidos, pero EPANET solo conecta
una tubería por sus extremos, y todo lo que cuelga de esos nodos se queda sin
agua. Un nodo cuenta como «encima» si está a menos de 5 cm de la línea y no es
uno de sus extremos; las bombas y las válvulas no se parten.

## Mensajes de validación

Antes de calcular, el plugin revisa la red y agrupa los problemas por causa en
lugar de volcar miles de nodos. Los dos más frecuentes:

- *«La fuente (F1) no está conectada a ningún tramo…»* — falta la tubería de
  conducción del paso 7.
- *«N tramo(s) sin nodo inicial o final…»* — geometría dibujada a mano sin
  atributos: ejecute *Sanear topología*.
- *«N de M nodos no están conectados a la fuente…»* — si la causa son nodos
  dibujados encima de una tubería sin partirla, el mensaje siguiente lo dice con
  nombre («N6, N5, N4 sobre C3») y *Verificar red* lo lista como error, con el
  salto a cada nodo. *Sanear topología* lo arregla.

Si la red está partida, *Predimensionar* no puede dar diámetro a los tramos que
no reciben agua: lo dice en un solo aviso, con cuántos son, y no cuenta esos
tramos como «ya tenían el diámetro correcto».

## Los parámetros se guardan en el proyecto

Todo lo que se teclea para diseñar se guarda dentro del proyecto de QGIS
(.qgz), no en el perfil de quien lo usa. Al abrir el proyecto, en esta
computadora o en otra, el panel vuelve tal como quedó:

- los parámetros de cálculo: modelo de emisor y de demanda, pérdida de carga,
  velocidad máxima, variación admisible y pérdidas locales;
- el lateral, el portalateral y la tubería de conducción, con su material,
  clase y diámetro, y el dibujo a medida;
- la bomba con su curva, incluidos el rendimiento y el NPSH de la ficha
  técnica, los datos de bombeo y el cabezal;
- el MDE elegido;
- el diseño agronómico con su clima (si se había aceptado, se recalcula al
  abrir), las opciones de dividir el fundo y de siembra, el tanque y la válvula por
  omisión, el tiempo de cierre del golpe de ariete y el desperdicio del
  metrado;
- los catálogos de tuberías o de emisores cargados desde un archivo, para que
  el proyecto no dependa de ese archivo. Los de fábrica no se guardan.

Lo que se escribe es un cambio del proyecto, así que QGIS pide guardarlo al
cerrar, igual que si se hubiera movido una capa. Abrir un proyecto no lo marca
con cambios. Al cerrarlo, el panel vuelve a los valores de un proyecto nuevo, y
un proyecto hecho con una versión anterior del plugin se abre con esos valores.
Si algo guardado ya no existe (un diámetro que salió del catálogo, por
ejemplo), se avisa en Mensajes y el resto se abre igual.

No viajan con el proyecto las costumbres de quien dibuja: las etiquetas del
plano, el estado del panel de mensajes y el autoensamblado de QGIS, que va
apagado a propósito. Tampoco los resultados: se recalculan.

## Predimensionar por velocidad

**Calcular ▾** → *Predimensionar* da a cada tramo el menor diámetro del
catálogo que no pasa de la velocidad máxima del proyecto. Antes de hacerlo
pregunta qué tuberías se dimensionan, con cuántos tramos tiene cada grupo y el
material y la clase que se usarán, que son los elegidos en el panel Diseño
para esa herramienta:

- **Tubería de conducción**: matriz, secundaria e impulsión.
- **Portalaterales**.
- **Laterales**.

**Con turnos de riego** repartidos (*Turnos de riego*), cada tramo se
dimensiona con el **mayor caudal que lleva en algún turno**, no con todas las
subunidades abiertas a la vez, que no se riega nunca: la matriz común a varias
subunidades queda para el caudal del turno mayor. El mensaje dice cuál es y
cuánto sería todo a la vez. Si las subunidades tienen el campo `turno` en la
capa pero en la sesión no hay turnos repartidos, avisa: abra *Turnos de riego*,
lea los turnos de la capa y vuelva a predimensionar.

En **goteo y microaspersión** los laterales salen sin marcar: son manguera de
16 o 17 mm elegida de antemano, y dimensionarlos por velocidad daría el
diámetro más pequeño del catálogo, porque llevan el caudal de unos pocos
goteros. Además son miles de tramos, así que dejarlos fuera hace el proceso
mucho más rápido. En **aspersión** salen marcados: el lateral es una tubería
de mayor diámetro y los aspersores van más separados. El sistema se toma del
diseño agronómico y, si no lo hay, del emisor que más se repite en la red. Lo
que elija se recuerda y se guarda en el proyecto. Las tuberías que no se
dimensionan conservan la que tienen, y el resumen muestra igual su velocidad.

## Agrandar la conducción por presión

**Calcular ▾** → *Agrandar la conducción por presión…*, con la red calculada
(por turnos, si los hay). Predimensionar elige el diámetro por velocidad, y con
eso una subunidad lejana puede no llegar a su presión aunque su reductora esté
abierta del todo. Esta herramienta, **con la bomba que hay**, solo sube
diámetros:

- el **déficit** de cada subunidad es lo que le falta a su emisor más
  desfavorable (el mínimo de compensación más el margen, en un
  autocompensante) en el turno en que riega;
- agrandar un tramo de conducción al diámetro siguiente de su mismo material y
  clase baja su pérdida con el caudal que lleva en ese turno, y esa presión la
  gana la subunidad (los autocompensantes piden el mismo caudal y la bomba da
  la misma altura);
- se agranda cada vez el tramo que más déficit quita por cada sol (sin precios
  en el catálogo, por cada metro cúbico de tubería de más), hasta que llegan
  todas, y ningún tramo queda más chico que uno de aguas abajo.

Muestra la propuesta en Verificaciones (tramo, diámetro de antes y de después,
costo de más, lo que le faltaba a cada subunidad) y, si se acepta, cambia la
capa de tramos y vuelve a calcular para confirmarla; las reductoras se
reajustan solas. Lo que ni el diámetro mayor del catálogo arregla se dice como
altura de bomba que falta. *Optimizar diámetros de la red…* (Análisis) es otra
cosa: elige todos los diámetros de nuevo, y con bombeo cambia tubería por
energía suponiendo una bomba nueva.

## El panel Resultados

> Desde la 0.85 sus páginas están en las pestañas **Cálculo**, **Verificación** y **Salidas** del panel AGROFT Riego. La pestaña Informes ya no lleva la rejilla de botones (metrado, memoria, plano, exportar…): están en el menú y en la barra, en Salidas.

Desde la 0.26 lo calculado va en un panel propio, acoplado junto al panel
Diseño en pestañas (se puede arrastrar a otro lado). Se abre solo al calcular,
y se muestra u oculta con **Análisis ▾** → *Panel de resultados*. Tiene nueve
pestañas:

| Pestaña | Qué lleva |
|---|---|
| **Resumen** | Cuatro cifras: presión mínima (con enlace al emisor), uniformidad de emisión, emisores fuera de banda (con enlace a todos) y caudal total. Debajo, una tabla por subunidad con el caudal, las presiones extremas, la variación de presión, la UE y los emisores fuera de banda, y el resumen completo del cálculo, con los botones *Calcular ADT*, *Diagrama de presiones…* y *Memoria de cálculo…*. La subunidad de cada elemento sale de su campo `subunidad`, que se llena al dibujar dentro de una subunidad; si está vacío, de su posición en la capa de subunidades |
| **Emisores** | Un emisor por fila: presión, caudal, porcentaje del nominal, banda de trabajo y estado |
| **Tramos** | Un tramo por fila: tubería, longitud, caudal, velocidad, pérdida, gradiente y si la velocidad se sale de los límites del proyecto |
| **Subunidades** | Una subunidad por fila: variación de presión contra la admisible y contra la parte del lateral y del portalateral, pérdida de carga y desnivel del lateral más desfavorable y del portalateral, variación de caudal, UE, presión de entrada y la que necesita, y el largo máximo del lateral. Al elegir una fila se explica qué falla y qué hacer (ver [Subunidades y tolerancia de caudal](verificaciones.md#subunidades-y-tolerancia-de-caudal)) |
| **Turnos** | Los turnos con sus subunidades, área, caudal, horario, ADT y potencia; marca el de diseño |
| **Bomba** | El desglose de la ADT, la curva de la bomba con la del sistema y el punto de funcionamiento, y las bombas del catálogo que cumplen |
| **Costos** | Inversión, energía al año, costo anual equivalente y ahorro posible; la conducción tramo a tramo con su diámetro actual y el económico, y *Aplicar los económicos* (ver [Costos y energía](informes.md#costos-y-energía)) |
| **Verificaciones** | Presión nominal, golpe de ariete y la comparación DDA contra PDA |

**Diagrama de presiones.** Desde la 0.61.0, el botón *Diagrama de presiones…*
de la pestaña Resumen abre dos gráficas como las de los textos de riego, cada
una en su pestaña (desde la 0.61.1): la del **lateral crítico** (el del emisor de menor presión de la subunidad) y otra
del **portalateral** que lo alimenta. Cada una lleva:

- el diámetro nominal y el largo de la tubería: en el título como `3"/8.5 m`, y
  sobre la tubería dibujada en dos líneas, como una fracción (el nominal arriba y
  el largo abajo, desde la 0.63.3); en un portalateral telescópico, cada diámetro con
  su largo y una marca donde cambia. El detalle (material, clase y diámetro
  interior) va en el texto de abajo y en *Copiar datos* (0.63.2);
- la tubería con sus salidas (emisores o laterales) y la línea de presiones
  sobre ella, con P₀/γ a la entrada, Pₙ/γ al final, la recta de P₀ y la caída
  ΔP entre ellas, y hr₁ y hr₂ cuando los tramos se distinguen;
- la presión media, hm en el lateral y hol en el portalateral (la del lateral
  medio), y en el lateral la presión mínima del emisor si cae en el dibujo;
- el caudal de cada tramo, n·q a la entrada hasta q en el último (con muchas
  salidas, solo el primero y el último);
- abajo, el caudal de cada salida. Con un gotero autocompensante es una recta:
  la presión baja a lo largo del lateral igual que con uno que no lo es, pero
  el caudal no.

Un lateral equivalente (un tramo que agrupa N emisores) se despliega en sus N
emisores con la misma fórmula que da su presión mínima. Arriba se elige la
subunidad: la primera, marcada con ★, es la del emisor de menor presión de la
red, y las demás van de menor a mayor presión mínima. El eje de presiones no
empieza en cero (lo marca el corte en la base), para que una caída de medio
metro no sea una raya. *Copiar datos* copia los puntos de la pestaña abierta (nodo, distancia, cota,
presión, caudal del tramo y de la salida) y *Guardar imagen…* guarda su
gráfica en un PNG.

La tercera pestaña, **Subunidad** (desde la 0.62.0), dibuja la subunidad en
perspectiva como la figura de los textos de riego: el portalateral (la
distribuidora o terciaria) en diagonal, sus laterales con los emisores y,
encima, la superficie de presiones. Lleva **Ho = Hmáx** a la entrada (o Ho y
Hmáx aparte, si cuesta abajo la máxima queda en otro sitio), **hol** en el
lateral cuya entrada está a la presión media del portalateral, **hm** (la
presión media de los emisores) con su vertical roja hasta el suelo, **hmín**, y
en el suelo **qmáx**, **qm** y **qmín**. Con gotero autocompensante en su rango
la superficie de presiones sigue cayendo, pero los tres caudales son el mismo y
la leyenda lo dice: qmáx = qm = qmín (fuera del dibujo, para no tapar
los laterales). Hmáx, si no está en la entrada, y hmín llevan su punto de
referencia: el punto en la superficie y su vertical punteada hasta el emisor. Entran los laterales del portalateral
crítico, cada uno al lado que le toca. Desde la 0.63.0 se resaltan cinco (el
primero, el último, el de hol y el de la presión mínima entre ellos), otros
cuatro van transparentes y el resto se ve solo en planta. El lateral medio, el
de hol, va en naranja y hm se marca sobre él, como en la figura. En el suelo van
las curvas de nivel cada 1 m con su cota (con terreno casi llano, cada 0.5, 0.25
o 0.1 m), sacadas de las cotas de los laterales: explican por qué la presión sube
o baja. El diámetro y el largo de la tubería no se rotulan
aquí (desde la 0.64.1): están en las otras dos pestañas y en el texto de abajo. Desde la 0.64.0 los rótulos no se pisan (cada uno
busca el sitio libre más cercano, sobre fondo blanco) y a la derecha una leyenda
«Donde:» explica Ho, Hmáx, hol, hm, hmín, los caudales y las curvas de nivel.
Desde la 0.65.0, arriba se elige el **tema**: *Líneas*, como la figura de los
textos, o la superficie de presiones como malla coloreada con una rampa
(Viridis, Rojo a azul con el rojo en la presión baja, Magma, Azules o Terreno),
con su barra de colores en la leyenda. El tema se recuerda y *Guardar imagen…* lo
usa.
*Copiar datos* da un lateral por fila.

**Pérdidas de carga por tipo de tubería.** Desde la 0.56.0, el resumen del
cálculo (con EPANET o con el solver interno) trae una tabla con tres filas:
laterales, terciarias (portalaterales) y conducción (secundaria, matriz e
impulsión). De cada una da:

- la longitud total;
- la pérdida **máxima**: la mayor suma de ese tipo entre la fuente y un emisor.
  En laterales es el lateral que más pierde de su entrada a su final, aunque
  esté dibujado emisor por emisor; en terciarias, el portalateral hasta su
  salida más lejana;
- la pérdida **hasta el emisor con menos presión**, con su porcentaje. Esa
  suma, más el desnivel, explica la presión de ese emisor, y el porcentaje dice
  dónde conviene actuar: si la conducción se lleva la mitad, agrandar la matriz
  rinde más que tocar los laterales;
- la velocidad y el gradiente de fricción máximos.

Las pérdidas incluyen las locales si están activadas (la nota lo dice). Desde
la 0.60.2 el cabezal y las válvulas reguladoras van en filas aparte: el cabezal
es una pérdida de verdad; lo de las reguladoras es presión que sobraba y que
quitan a propósito. El registro de mensajes lleva una
línea con el mismo reparto. Los caminos son los del árbol que sale de la
fuente: en una red con mallas son el de menos tramos y la suma es aproximada.
| **Informes** | El motor de cálculo, las etiquetas del plano, las capas de resultados, el metrado, la memoria y el .INP |

Las tablas de emisores y de tramos se **ordenan** por cualquier columna (por
número, no por texto), se **filtran** por texto, por subunidad y con la casilla
*Solo problemas*, y un **doble clic** en una fila acerca el mapa al elemento y
lo selecciona. *Seleccionar en el mapa* selecciona todas las filas que se ven,
y *Exportar CSV* guarda exactamente esas filas, con punto y coma y coma decimal
para que Excel en castellano las abra bien.

En la pestaña **Bomba**, *Usar esta bomba* pone la curva de la bomba elegida en
el panel Diseño y, si hay una sola bomba dibujada, también en su campo
`curva` (con Ctrl+Z se deshace). La ADT se rehace al momento con el punto de
funcionamiento de esa bomba; para ver las presiones de la red con ella hay que
volver a calcular.

## Panel de mensajes

Los mensajes viven en un panel lateral plegable, al estilo del panel de ayuda de
los algoritmos de Procesos. Se abre y cierra con el botón *Mensajes* de la
esquina de las pestañas, y el ancho y el estado se recuerdan entre sesiones.

Estando plegado, el botón lleva la cuenta de los mensajes sin leer —*◀ Mensajes
(4)*— y **un error lo abre solo**, para que no quede escondido. Dentro hay
*Copiar*, que vuelca todo al portapapeles: útil para pegar un problema tal cual.

Los **errores** salen además en la barra de mensajes de QGIS, sobre el mapa, y
los **avisos** también cuando el panel está cerrado o los mensajes plegados:
un «No encontré las capas de la red» ya no se pierde detrás de otro panel. Una
lista de avisos sale como uno solo, con la cuenta del resto.

Los ids de la red que salen en un mensaje (*«Presión bajo el mínimo en E812»*)
son **enlaces**: un clic acerca el mapa a ese emisor o tramo y lo selecciona.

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

**Fijándola antes en el panel.** Con la herramienta Tubería, el panel Diseño enseña el grupo *Dibujo a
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
  y el mismo paso que en la línea de referencia de *Dividir el fundo en subunidades*.

Con la restricción activa el enganche se descarta a propósito en los vértices
restringidos. Si un nodo a 12 píxeles pudiera ganarle a los 100 m pedidos, la
longitud dejaría de ser fija sin que se viera en pantalla, y eso es peor que no
tenerla. La barra de estado dice en todo momento qué está restringido, cuántos
tramos van y cuánto suman.

### Por qué el plugin ya no llama a `snapToMap()`

En QGIS 4.0, dibujar una subunidad cerraba el programa en seco. No una excepción de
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
subunidad, bomba, emisor suelto y reservorio. Y lo hacen con su propio índice.

**1. El enganche propio del plugin.** Cada herramienta lleva su propio índice de
la geometría de `red_nodos`, `red_tramos` y `riego_sectores`, y engancha contra
él con geometría de Python puro. No depende de la configuración del proyecto, ni
de que la versión de QGIS acepte los enumerados que se le pasan: si hay un nodo
cerca del cursor, el clic cae sobre el nodo. El índice se relee después de cada
dibujo, así que el segundo lateral se engancha al nodo que acaba de crear el
primero.

Desde la 0.32.1 enganchan también las **líneas y plantas del cultivo**
(`riego_lineas_siembra` y `riego_plantas`): un lateral se dibuja justo sobre la
línea de siembra y un emisor cae en la planta. Como puede haber decenas de miles
de plantas, de esas dos capas se lee solo lo que rodea la vista del mapa, y se
vuelve a leer al moverlo. Se apaga en *Parámetros del proyecto* → Dibujo →
*Enganchar a las líneas y plantas del cultivo*. Las dos capas entran también
en el autoensamblado del proyecto, el de las herramientas de edición de QGIS.

Desde la 0.35.0 engancha también al **centro de cada segmento**, marcado con un
triángulo en vez del recuadro. Sirve sobre todo para el portalateral: empezarlo
en el centro de una tubería la **parte allí** con un nodo hidrante y el
portalateral cuelga de él, conectado a la red. Si el primer clic cae en un nodo,
cuelga de ese nodo (una unión pasa a hidrante; un reservorio o una válvula no
cambian). Lejos de la red, el portalateral lleva su propio hidrante de cabecera
como siempre. Se apaga en *Parámetros del proyecto* → Dibujo →
*Enganchar al centro de los segmentos*.

**Dónde va el hidrante.** En el panel Diseño, *Hidrante* elige si la entrada
del portalateral va al inicio del trazo, al final o al centro; mientras se
dibuja, la tecla **H** pasa de uno a otro y la barra de estado dice cuál está
puesto. Al final es el mismo portalateral alimentado desde la otra punta, y
«solo a la izquierda» o «solo a la derecha» siguen midiéndose en el sentido en
que se dibujó. Al centro salen **dos ramas** del mismo hidrante, cada una
dimensionada con su caudal (la mitad, más o menos), así que el portalateral
queda más fino; el corte cae entre dos líneas de cultivo para que las salidas
no se muevan, y en un trazo de menos de dos separaciones el hidrante vuelve al
inicio. En los tres casos, si donde va el hidrante ya hay un nodo o una
tubería de la red, el portalateral cuelga de ella. Con dos ramas, el panel
Resultados muestra el dimensionado de cada una.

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

### Diseño automático (portalaterales, laterales y matriz)

Con las subunidades dibujadas y la fuente puesta, *Fundo y subunidades ▸ Diseño
automático…* diseña de una vez:

1. **Cada subunidad marcada**: la mejor opción de *Diseñar subunidades* (franjas,
   portalateral por el borde o por el centro, alimentado por un extremo o por el
   centro, lateral y portalateral telescópico dimensionados), con el emisor, los
   marcos y los materiales del panel Diseño y la dirección de las líneas de
   siembra (o la del lado más largo). Con alimentación por un extremo, el
   hidrante va en el extremo **más cercano a la fuente**.
2. **La matriz**, de la fuente a todos los hidrantes, **por los linderos** de las
   subunidades, que es donde van los caminos: no cruza las plantaciones. Los
   bordes de los polígonos forman un grafo; las subunidades separadas por una
   calle se unen por donde la calle se puede cruzar (de vértice a vértice y
   perpendicular al lado de enfrente). La matriz es el árbol más corto que une
   la fuente con los hidrantes por ese grafo (árbol de Steiner, por la
   heurística de Takahashi y Matsumoto).
3. **Los diámetros de la matriz**: con el **caudal disponible** de la fuente, las
   subunidades se reparten en turnos y cada tramo se diseña con el mayor caudal
   que lleva en algún turno. Con bombeo y precios en el catálogo, el diámetro
   **económico** (tubería anualizada más la energía de su pérdida en cada turno);
   sin precios o sin bombeo, el menor que no pasa la velocidad máxima. Aguas
   abajo nunca crece.

En la ventana se marcan las subunidades (las que ya tienen laterales vienen sin
marcar, para no dibujar encima), la fuente, la tubería de la matriz (material y
PN), el caudal disponible y si hay bombeo. Al terminar dice qué opción se
dibujó en cada subunidad, el largo y los diámetros de la matriz y los turnos.
Un solo Ctrl+Z lo deshace todo. Después hay que revisar el trazado y calcular
con EPANET.

### Configurar los emisores (goteo, microaspersión, aspersión)

Cambia el emisor de lo ya dibujado sin volver a trazar los laterales. Se abre
desde *Edición ▸ Configurar emisores…*, desde el botón **Configurar emisores…**
del grupo Catálogos del panel Diseño o desde **Aplicar a…**, junto al emisor de
la herramienta de laterales.

- **Tipo de riego** — goteo, microaspersión o aspersión. Filtra los modelos del
  catálogo y parte del tipo que ya tienen los emisores elegidos. Debajo del
  modelo va su ficha: caudal y presión nominal, rango de trabajo, exponente o si
  es autocompensante, radio mojado.
- **Aplicar a** — las **subunidades marcadas** en la lista (una o varias, con
  *Todas*, *Ninguna* y *Las seleccionadas en el mapa*, que marca las
  seleccionadas en la capa de subunidades), los **emisores seleccionados en el
  mapa** o **todo el proyecto**. El diálogo dice cuántos emisores recibirán el
  cambio y avisa si cambia el tipo de riego (por ejemplo, de goteo a
  microaspersión): se cambia el emisor, no la separación ni el trazado, así que
  si el tipo nuevo pide otra separación hay que volver a dibujar los laterales.

Qué se cambia, de dos formas:

- **Modelo del catálogo** — reemplaza nombre, caudal y presión nominal. Es lo
  coherente, porque la curva q = k·H^x viaja con el modelo.
- **Solo el caudal nominal** — conserva el modelo y el cálculo escala su curva en
  proporción: el mismo emisor con otra boquilla.

Los nodos que **agrupan** varios emisores conservan su proporción: uno que valía
por cinco sigue valiendo por cinco, y el de un lateral equivalente de 200
goteros sigue valiendo por 200. Desde la 0.66.0 eso sale del campo `n_emis`;
un nodo de un solo emisor al que se le cambió el caudal ya no se toma por un
grupo.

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
repetidos, así que con una sola tabla de 424 filas el desplegable de material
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
una expresión con un `map()` literal de las 424 ternas que no mira ninguna capa,
y se mantiene así a propósito: el diámetro se rellena aunque las tablas no estén
cargadas. La alternativa —`aggregate()` sobre `cat_tuberias`— depende de cómo
resuelva cada versión de QGIS el `@parent` dentro de un valor por omisión, y eso
no se puede comprobar sin QGIS delante. El `map()` solo usa funciones del núcleo
y **sí se puede verificar**: una prueba evalúa la expresión generada para las 424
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

Si el arranque del lateral cae dentro de una subunidad, se puede marcar *recortar
cada copia al lindero*: cada una se corta donde la subunidad termina, con el retiro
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

### Borrar la red de una subunidad

**Borrar la red de una subunidad** y un clic dentro del polígono: se borran sus
portalaterales, sus laterales y sus emisores, para volver a trazarla o pasarle
el diseño automático. Se quedan el polígono y lo que llega a la subunidad: la
secundaria, la válvula y el hidrante o el nodo de entrada. Se borran solo las
uniones y los emisores que no tocan ningún otro tramo: el hidrante se queda
aunque la secundaria no esté dibujada todavía. Al pasar el ratón se
resalta lo que se va a borrar; antes de hacerlo dice cuántos portalaterales y
laterales, con sus metros, cuántos nodos y cuántos emisores. Se deshace con
Ctrl+Z.

Es de la subunidad un tramo de portalateral o de lateral cuyo campo
`subunidad` es el nombre del polígono o, si está vacío, cuyo punto medio cae
dentro. Pero se borra entera cada subunidad hidráulica (lo que cuelga de una
cabecera) que tiene ahí la mayor parte de su largo: un portalateral que corre
por la calle, fuera del polígono, se va con sus laterales en vez de quedar
colgando, y lo que sale del mismo hidrante hacia la subunidad vecina se queda.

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
una bomba —en EPANET no es una tubería con longitud—. Si el corte cae sobre un
nodo que ya estaba encima de la tubería, se parte en **ese** nodo y no se crea
otro (hasta la 0.56 quedaban dos nodos superpuestos y lo que colgaba del viejo
seguía sin conectar).

**Partir engancha, y con reglas propias.** No con las del enganche general del
plugin: allí manda el vértice, así que el clic se iría al nodo del extremo y
partir en un extremo no parte nada —esa es la razón por la que hasta la 0.8.2
esta herramienta no enganchaba a nada—. El enganche de partir solo mira puntos
que estén **sobre la misma tubería** que se va a partir:

- el **cruce** con otra tubería o con el lindero de una subunidad. Es el caso que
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

*Verificar red* propone unir solo los nodos que de verdad no hacen nada: dos
tramos de la misma tubería (mismo tipo, material y diámetro) en línea recta y
sin un punto alto o bajo. No cuentan el final de un portalateral donde arranca
el último lateral, un cambio de diámetro, un codo (la tubería gira más de 10°)
ni un nodo cuya cota se aparte más de 0.5 m de la recta entre sus vecinos: ahí
el nodo guarda la cota y la presión de ese punto, donde va un anclaje, una
ventosa o un desagüe.

Las dos son inversas exactas: partir y volver a unir deja la longitud como
estaba.

### Cambiar el diámetro de los laterales

**Edición → Cambiar diámetro de laterales…** y clic en cualquier tramo de un
lateral ya dibujado. El diálogo pregunta a qué se aplica:

- solo a ese lateral;
- a todos los laterales de su subunidad;
- a todos los laterales de la red que llevan la misma tubería.

Luego se elige el material (y la clase, si se quiere) y la **conexión del
emisor**: integrado en la línea para una manguera con goteros integrados, como
la Hydro PC; insertado para goteros pinchados. La tabla compara **todos los
diámetros** de ese material para esos laterales: cuántos cumplen su parte de la
variación de presión, la velocidad máxima, cuánto pierde el peor, su ΔH contra
la admisible y el largo máximo que admitiría el peor con su emisor, separación
y pendiente. Viene elegido el menor diámetro con el que cumplen todos; se puede
elegir otro. *Aplicar a los laterales* escribe la tubería solo en los tramos que
no la tienen ya, en un solo Ctrl+Z; luego hay que volver a calcular.

### Redimensionar la terciaria

**Edición → Redimensionar terciaria (portalateral)…** y clic en cualquier tramo
de un portalateral ya dibujado. Se resalta el camino que se va a tocar: desde la
cabecera, donde el agua llega por algo que no es portalateral, hasta el final o
hasta donde se bifurque. Si se bifurca, la rama que sigue no se toca (se avisa),
pero su caudal sí cuenta en los tramos de arriba.

El diálogo enseña un tramo por fila con su largo, el caudal nominal de todo lo
que cuelga de él, su desnivel, la tubería que tiene y la que se le va a poner,
con la velocidad y la pérdida de cada tramo y la acumulada. Arriba van la
**carga admisible**, que por defecto es la parte del portalateral (45 %) de la
variación admisible de la subunidad, con su emisor, y el material y el PN.

- **Telescópico óptimo**: el de menor costo que cumple la carga y la velocidad,
  con diámetros que no crecen aguas abajo y como mucho los distintos que se
  pidan. Sin precios en el catálogo, el de menos material.
- **Diámetro único**: el menor que cumple en todo el portalateral.
- **Volver a lo que tiene**: deshace lo propuesto en el diálogo.

Cualquier fila se puede cambiar a mano después, por ejemplo para ajustar el
telescópico a los largos de tubo que se compran. El resumen de abajo dice cómo
queda (pérdida, desnivel, carga admisible, costo) y avisa si una velocidad se
pasa o si el diámetro crece aguas abajo. *Aplicar a la red* escribe la tubería
nueva solo en los tramos que cambian, en un solo Ctrl+Z; luego hay que volver a
calcular.

## Deshacer con Ctrl+Z

Las ediciones del plugin ya no se escriben directo en el GeoPackage: pasan por
el búfer de edición de QGIS. Cada acción (dibujar un lateral, borrar, partir,
dividir el fundo en subunidades, predimensionar…) es **un** paso de deshacer con su nombre, aunque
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

**Calcular → Verificar red** revisa la topología y los datos, y abre una lista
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

**Tuberías por la misma zanja.** Una matriz puede ir junto al portalateral, y los
laterales de la subunidad vecina pueden acabar en esa misma línea: en el mapa
quedan unos encima de otros y en el campo no se tocan. Desde la 0.99 ni
*Verificar red* ni *Sanear topología* toman eso por una conexión que falta. Un
nodo encima de una tubería sin partir solo es error si podría ser su
derivación: un nodo suelto; un hidrante, una válvula o una fuente; sobre la
conducción, la cabecera de un portalateral u otra tubería de conducción que
llega de través; sobre un portalateral, el arranque de un lateral o de otro
portalateral. No lo es un emisor (el final de un lateral), un nodo de paso de un
portalateral, ni un nodo cuyas tuberías van todas a lo largo de la de abajo
(menos de 10° entre ellas). Con «nodos que ocupan el mismo punto» pasa lo
mismo: se avisa si uno podría ser la conexión que le falta al otro, o si los
une un tramo de largo cero.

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

### Perfil de la conducción

**Un perfil por turno.** Con turnos calculados, la ventana trae arriba el
desplegable *Perfil de*: cada turno tiene el suyo, de la fuente a su emisor más
exigente y por su propio camino, con su línea piezométrica, su red parada y su
golpe de ariete (la envolvente simulada de ese turno, si se simuló). Se abre en
el turno crítico (★). La última entrada, *Todos los turnos (ruta del crítico)*,
los pone juntos como antes, y ahí cada turno se enciende y se apaga con su
casilla de color. Si el cálculo es con variador, cada turno dice su frecuencia
y sus rpm.

**Para leerlo sin ir a la tabla.** Bajo el eje, una franja dice qué tubería
lleva cada trecho (material, diámetro y clase). Sobre la línea van la presión
con que arranca la conducción y lo que quita cada válvula o el cabezal. Al
pasar el ratón, una guía vertical da la distancia, la cota, la carga, la
presión, la tubería, el caudal y la velocidad de ese punto. Los rótulos de
ventosas y calderín se apartan para no pisarse, y el del calderín dice si su
volumen es el simulado o el de la columna rígida. Las cifras de abajo van en
tres renglones: recorrido, en marcha, y parada y golpe.

**Guardar imagen.** El botón *Guardar imagen…* saca el perfil tal como se ve,
con el turno y las capas elegidos, a un PNG al doble de resolución.

**Se pone al día solo.** Con la ventana abierta, al recalcular (o al simular el
golpe de ariete) el perfil se rehace y conserva el turno elegido. Lo mismo el
diagrama de presiones. Al marcar o desmarcar *Con variador de frecuencia* con
los turnos ya calculados, el plugin ofrece recalcularlos en el momento.

**Análisis → Perfil de la conducción (ruta crítica)**, o el botón *Perfil de la
conducción…* del panel Resultados, dibuja sin clics la ruta de la fuente al
emisor más exigente del **turno crítico**, con todo lo que hace falta para
juzgar la conducción:

- la **línea piezométrica de cada turno**, cada una de un color; la del turno
  crítico, más gruesa y con ★, y la franja de presión debajo de ella;
- la **red parada con la bomba en cierre** (línea discontinua morada): la
  presión estática, la que suele pasar la clase;
- la **envolvente del golpe de ariete** por parada de la bomba (banda roja):
  la piezométrica más la sobrepresión y menos la depresión, en los tramos de la
  conducción, ya con la protección elegida (calderín, ventosas); donde baja del
  terreno hay presión negativa y se marca con una raya roja;
- **lo que aguanta la clase** de cada tubería (punteado granate): el terreno
  más su PN;
- las **ventosas y purgas** ubicadas con *Ventosas y purgas* (con su DN) y el
  calderín, si lo hay.

Cada capa se apaga con su casilla, y el eje vertical se ajusta a lo que queda.
La leyenda va debajo del gráfico, para no tapar ninguna línea.
Debajo, el resumen dice el turno crítico, la presión más alta con la red parada
y la mínima del golpe de ariete. El perfil de un clic con *Perfil longitudinal*
lleva lo mismo cuando la red está calculada.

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

En el panel **Resultados**, pestaña *Informes*, el grupo *Etiquetas del plano* dice lo que hay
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
