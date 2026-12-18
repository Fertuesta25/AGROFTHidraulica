# Historial de cambios de AGROFT Riego

Las entradas más recientes también van en `metadata.txt`, que es lo que muestra el gestor de complementos de QGIS.




## 0.141.1

- **Corregido: la reductora en una sola rama.** Con el hidrante al centro, la decisión de dónde poner la válvula dependía de que el dimensionado de las dos ramas hubiese salido; cuando no salía, la reductora iba al arranque de una sola rama y la otra colgaba del hidrante sin regular. En el proyecto de ejemplo, la verificación de la red daba 184 laterales por encima de su clase con la red parada (43.5 m frente a los 40.8 m del PE PN 4). Ahora, si del hidrante salen dos ramas del portalateral, va siempre una sola válvula antes de que el agua se reparta. Una prueba comprueba que, con la red parada, ningún lateral pasa de la consigna.
- **El botón del panel lo trae al frente.** Si el panel de AGROFT Riego comparte pestañas con otros (Procesos, Estilo de capas…) y está detrás, el botón ya no lo cierra: pasa su pestaña al frente. Solo si ya se está viendo, el botón lo cierra.

## 0.141.0

- **Reductora de presión a la entrada del portalateral.** Al dibujar un portalateral, el plugin pone a su entrada la PRV que en campo regula la subunidad, en vez de dejar solo el hidrante. Su consigna sale de la propia subunidad: se calcula sola, con su entrada a carga fija y dos pasadas, y se le pide la presión que necesita la entrada, con la misma regla que «Reguladoras» (la mínima del emisor más el margen en los autocompensantes). Después «Reguladoras» y «Ubicar válvulas» la pueden ajustar con la red entera.
- Dónde va: con el hidrante al inicio o al final, en el primer medio metro del portalateral. Con el hidrante al centro, una sola válvula antes de que el agua se reparta: en el último medio metro de la tubería que llega. Si no llega ninguna, en un tramo corto perpendicular al portalateral que sale hacia afuera, por el lado sin laterales (en un portalateral por el lindero, fuera de la subunidad): en su extremo queda la toma, donde engancha la tubería que se dibuje después, y las ramas no se tocan. Si el hidrante está en medio de una tubería que sigue, la válvula baja de ella y las dos ramas arrancan a su salida.
- El proyecto de ejemplo de 6 ha también lleva su reductora en cada subunidad.
- Con la reductora puesta, la entrada **deja de ser un hidrante**: sus nodos pasan a uniones. Lo que se ve es la válvula, y el metrado no cuenta además un hidrante en la misma toma.
- **Borrar la red de una subunidad** se lleva también su válvula de entrada (no las del cabezal ni las que alimentan otra cosa) y los nodos que quedan sueltos; la secundaria y el polígono se quedan.
- **El panel recuerda dónde estaba**: su lado de la ventana, si iba suelto y con qué paneles compartía pestañas, y al abrir QGIS vuelve ahí. La primera vez se pone en pestaña con los paneles que ya hay a la derecha. Al tomar una herramienta de dibujo (portalateral, lateral, tubería, subunidad…) el panel se abre solo si estaba cerrado, y se trae al frente si estaba detrás de otra pestaña.
- En el grupo *Portalateral*, **En la entrada:** «Reductora de presión (PRV)» (por omisión) o «Solo hidrante», como hasta ahora.
- Comprobado con la red calculada: a la salida de la válvula queda la consigna y el emisor más desfavorecido recibe su presión mínima más el margen, con el hidrante en los tres sitios y con la tubería que llega, que sigue o que todavía no existe.

## 0.140.0

- **Vista previa del portalateral.** Con la digitalización de QGIS, mientras se traza el portalateral se pintan los laterales que van a salir, ya medidos contra el lindero de la subunidad (los del lado sin subunidad no aparecen), y un cuadro morado donde cae el hidrante. La tecla H lo pasa del inicio al centro y al final, y la vista previa lo sigue en el siguiente movimiento del ratón. Sale de la misma planificación que el generador (`vista_portalateral`), así que lo que se ve es lo que se dibuja: una prueba compara el número de laterales y el hidrante con los generados, con el hidrante en los tres sitios.
- El contador del portalateral dice ahora los laterales exactos, no el máximo.

## 0.139.0

- **La digitalización de QGIS pasa a ser la forma normal de dibujar.** La casilla «Dibujar con la digitalización de QGIS» viene marcada; desmarcándola vuelven las herramientas del plugin, que se mantienen por ahora.
- **Lo que va saliendo, mientras se dibuja.** Con la digitalización de QGIS, el portalateral dice su largo, las salidas, los laterales (el máximo, si van en automático) y dónde va el hidrante; el lateral, sus emisores y el caudal; la tubería, su largo; la subunidad y el fundo, su área. Va en la barra de estado y en el recuadro junto al cursor, con las teclas.
- **Autoensamblado.** La capa de referencia del panel («Enganchar también a») entra en el autoensamblado de QGIS, y el fundo engancha a todas las capas visibles, como con la herramienta del plugin.
- **Recordatorio de guardar.** Con la digitalización de QGIS las capas quedan en edición. Al soltar la herramienta, si hay cambios sin guardar, un aviso en la barra de mensajes lo dice con un botón «Guardar ahora».

## 0.138.0

- **Digitalización de QGIS en todas las herramientas de dibujo.** La casilla «Dibujar con la digitalización de QGIS» sale ahora en un grupo propio, *Digitalización*, en la página de cada herramienta, y vale para todas: lateral, portalateral, tubería de conducción, bomba, válvula, subunidad, fundo, emisor, reservorio y tanque. Las líneas se digitalizan sobre `red_tramos`, los nodos sobre `red_nodos` y los polígonos sobre su capa (`riego_sectores`, `riego_lotes`); al terminar, el trazo va al mismo generador de siempre.
- La bomba y la válvula terminan solas al segundo clic, como con las herramientas del plugin. En el portalateral, la tecla H sigue cambiando el hidrante (inicio, centro, final).
- Marcar o desmarcar la casilla con una herramienta en uso la cambia al momento (el tanque y la válvula, que piden antes sus datos, cambian la próxima vez). Con la casilla marcada se apagan la longitud por vértice y el dibujo a medida de la subunidad, que en QGIS hacen la distancia y el ángulo del panel de digitalización avanzada; para seguir el borde de una subunidad vecina está el trazado (T).
- **Del diseño agronómico al dibujo, aunque falte la ETo.** El marco entre líneas, los laterales por línea y su separación, el emisor y la separación entre emisores no dependen del clima: al aceptar el diseño agronómico con «aplicar al dibujo» pasan al panel aunque el cálculo del agua todavía no salga (por ejemplo, sin ETo). Y un botón nuevo, **Traer del diseño agronómico**, en los grupos del portalateral y del lateral, los vuelve a poner en cualquier momento. El emisor se busca también por su nombre en el catálogo.
- **Corregido:** al guardar la capa de subunidades después de dibujar una (con la digitalización de QGIS la capa queda en edición), la subunidad cambiaba de identificador interno y el panel decía «La subunidad elegida ya no está en la capa»; el portalateral salía entonces sin recortar y con laterales a los dos lados. Ahora la subunidad se reconoce por su nombre.

## 0.137.0

- **Prueba: dibujar con la digitalización de QGIS.** En el grupo *Dibujo a medida (tipo CAD)* hay una casilla nueva, «Dibujar con la digitalización de QGIS (prueba)». Encendida, la tubería de conducción se dibuja con la herramienta de captura de QGIS, como en AGROFT Caseta: panel de digitalización avanzada (distancia, ángulo, X/Y, paralela, perpendicular), trazado sobre otras capas, arcos y el autoensamblado del proyecto. Al terminar, el trazo va al mismo generador que con la herramienta del plugin, así que la tubería, sus nodos y sus atributos salen iguales. Los arcos se pasan a tramos rectos. Está apagada por omisión y, si QGIS no deja crear la herramienta, se vuelve a la del plugin.

## 0.136.0

- **Proyecto de ejemplo.** *Proyecto → Proyecto de ejemplo (6 ha)* abre un proyecto nuevo (QGIS pregunta antes si guardar el que está abierto) y dibuja un fundo de 6 ha dividido en cuatro subunidades de 1,5 ha, cada una en su propio turno: reservorio, bomba con su curva, matriz de PVC, una secundaria por subunidad y el portalateral con el hidrante al centro, laterales a ambos lados y goteros autocompensados de 1,6 L/h cada 0,5 m, sobre un terreno con pendiente suave. Se guarda como `ejemplo_6ha.gpkg` y `ejemplo_6ha.qgz` en la carpeta elegida; con F9 se ven los cuatro turnos. No se reparte ningún archivo binario: el ejemplo se dibuja con los mismos generadores que usa el usuario.
- **EPANET opcional, mejor explicado.** *Proyecto → Motor EPANET (opcional)* y un botón **Instalar EPANET…** en el panel Resultados (solo cuando no hay motor) abren una ventana que dice que el plugin funciona sin instalar nada, para qué conviene `epyt` (mallas, PSV y FCV, DDA frente a PDA, EPANET 2.3 para la memoria), dónde ejecutar el comando y lo trae listo para copiar, con un botón para volver a buscar el motor. El plugin no instala nada por su cuenta.
- El plugin deja de ser **experimental**.

## 0.135.1

El repositorio de complementos de QGIS bloqueó la 0.135.0: su escaneo de seguridad (Bandit) marcó 16 hallazgos. Ninguno era un riesgo real en este plugin, pero el escaneo no distingue, así que se quitaron todos.

- La importación del clima desde Excel lee el .xlsx sin analizador de XML (`xml.etree`), con expresiones regulares sobre las pocas etiquetas que hacen falta. Da exactamente lo mismo que antes, comprobado con libros de openpyxl, del propio plugin y uno escrito a mano con prefijos de espacio de nombres, texto en línea y celdas vacías.
- El escritor de .xlsx escapa los textos con su propia función, sin `xml.sax`.
- Las descargas (NASA POWER) usan solo la red de QGIS; se quita el respaldo con `urllib`, que fuera de QGIS nunca se usaba.
- Ya no se lanza un ejecutable de consola de EPANET con `subprocess`. Los motores son `epyt` (el recomendado), `owa-epanet` o `wntr` si están instalados, y si no, el solver interno.
- Los bloques `except` que solo hacían `pass` o `continue` se reescribieron (`contextlib.suppress` o una asignación explícita).
- Una prueba nueva impide volver a introducir esos imports o esos bloques.
- Revisión de Qt6 del repositorio: marcaba 13 nombres cortos de enumerados (`Qt.NoPen`, `QPainter.Antialiasing`, `QgsUnitTypes.RenderMillimeters`…). Todos eran el camino de respaldo para QGIS 3, detrás de la forma nueva; ahora se piden con `getattr`, así el chequeo no los confunde con usos en QGIS 4. Nada cambia al dibujar.
- Calidad (Flake8): fuera los imports de `tr` repetidos y las variables llamadas `l`, que se confunden con el 1. Era informativo, pero ya no queda ninguno de los 85 avisos.

## 0.135.0

El plugin pasa a llamarse **AGROFT Riego** (antes AGROFT Hidráulica).

- Cambia el nombre en todo lo que se ve: el gestor de complementos, el panel, la barra y el menú, la caja de Procesos, el buscador de QGIS, la pestaña del registro de mensajes, los títulos de las tareas, la memoria de cálculo, el plano y la cabecera del .INP.
- No cambia la carpeta interna, `agroft_hidraulica`: es la identidad del plugin, y de ella cuelgan los ajustes guardados (idioma, modo avanzado) y los datos que cada proyecto guarda. Los proyectos hechos con versiones anteriores se abren igual.

## 0.134.0

Preparado para el repositorio oficial de complementos de QGIS.

- La ficha del plugin (`description` y `about` en `metadata.txt`) pasa al inglés, que es lo que lee la gente en plugins.qgis.org, con una línea en español al final. Nombra la dependencia opcional `epyt` y cómo instalarla, como pide el repositorio.
- Etiquetas de búsqueda ampliadas: drip irrigation, sprinkler, irrigation design, water hammer, pump.
- Fuera la marca `supportsQt6`: QGIS 4 ya no la reconoce y el repositorio pide quitarla. El plugin sigue en la lista de QGIS 4 por `qgisMaximumVersion=4.99`.
- La huella de la caché de turnos usa SHA1 con `usedforsecurity=False`. No es criptografía, solo sirve para saber si la red cambió, pero sin esa marca el escaneo de seguridad del repositorio la toma como fallo grave y bloquea la versión.
- El zip se arma sin carpetas ni archivos ocultos (`.github`, `.gitignore`, `.ruff_cache`) ni las pruebas.

## 0.133.0

Inglés, tercera entrega: los informes y las tablas.

- Salen en inglés los informes de Verificaciones: revisión de la red, presión nominal, golpe de ariete (estimado y simulado), clases de tubería, válvula de alivio, comparación de protecciones, variador, cabezal, succión y NPSH, subunidades, turnos, reguladoras, lavado, costos, optimización y la comparación DDA/PDA. También el informe de la ADT y la selección de bombas. El catálogo llega a 3355 frases.
- Las tarjetas del resumen y las celdas de texto de las tablas se traducen al mostrarse. El dato no cambia: «cumple», «parada de la bomba BB1» o «Pérdida en la red» siguen en español en las capas y en lo que se guarda con el proyecto, así que un proyecto calculado en un idioma se abre igual en el otro.
- Corregido: con el plugin en inglés, la revisión de subunidades tras calcular con el solver interno se hacía con el criterio de EPANET, porque reconocía el motor por su rótulo traducido. Venía de la 0.132.0.
- Sigue en español: los nombres de los componentes dentro del informe de texto de la ADT, algunos rótulos cortos dentro de frases (tipo de protección, nombre de un filtro), el diseño agronómico por dentro (avisos y resumen), los formularios y leyendas de las capas, y los documentos (memoria, plano, metrado, DXF).

## 0.132.0

Inglés, segunda fase.

- Las ventanas del plugin salen en inglés: diseño agronómico, turnos, dividir el fundo, siembra, bombas y su catálogo, emisores, costos, plano, válvulas, exportar a CAD y a EPANET, y las demás. Son unas 1 800 frases nuevas en `i18n/en.json`, que pasa de 751 a 2 611.
- Los textos van traducidos desde que se crean (`tr()` en el código) y no solo en el repaso al abrir la ventana: lo que una ventana escribe después, al marcar una casilla o mover un valor, también sale en inglés. Las frases con cifras son plantillas: `tr("Turno {n}").format(n=…)`.
- En inglés salen también las cabeceras de las tablas de resultados, lo que se pinta en los diagramas de presiones, en el de la red matriz, en el perfil y en las curvas de la bomba, las ayudas de las herramientas de dibujo en la barra de estado, los nombres de los pasos de Ctrl+Z y los mensajes del panel.
- La tabla del clima del diseño agronómico buscaba sus columnas por el título, así que en inglés dejaba de leerlas. Ahora cada cabecera guarda su título en español como clave y enseña el traducido.
- Sigue en español, para las fases siguientes: los informes de verificación (presión nominal, ariete, clases, alivio), las tarjetas y celdas de texto del resumen, los formularios y leyendas de las capas, la memoria de cálculo, el plano y el metrado. Los nombres de capas, campos y valores no se traducen nunca.

## 0.131.1

- Terminología del inglés ajustada a la de los textos de riego: «mainline» para la conducción y la matriz (antes «mains» y «main line»), «pumping unit» para el grupo de bombeo y «power supply frequency» para la frecuencia de la red eléctrica. «TDH» se confirma para la ADT.
- Glosario español → inglés en `i18n/GLOSARIO.md`, para que las fases siguientes usen siempre la misma palabra.

## 0.131.0

- **Inglés, primera fase: la interfaz.** El plugin sale en español si QGIS está en español y en inglés en cualquier otro idioma. En Parámetros del proyecto, abajo, «Idioma / Language» permite forzar uno u otro (Auto, Español, English); el cambio se aplica al reiniciar QGIS o recargar el complemento.
- **Qué sale en inglés en esta fase:** el menú y sus submenús, la barra con sus ayudas, el buscador, el panel con todas sus pestañas (rótulos, botones, ayudas emergentes, desplegables), los Parámetros del proyecto y la pestaña Estado con el siguiente paso. Son unas 750 frases.
- **Qué sigue en español por ahora:** los mensajes del panel, los informes de las verificaciones, los demás diálogos, la memoria, el plano y el metrado. Van en las fases siguientes. Lo que no tiene traducción sale en español, nunca en blanco.
- **Lo que no se traduce nunca:** los nombres de las capas y de sus campos, y los valores que guardan. Un proyecto hecho en español se abre igual con el plugin en inglés.
- Cómo está hecho: `core/i18n.py` (`tr()` con el español como clave y el catálogo en `i18n/en.json`) y `gui/idioma.py`, que traduce la interfaz ya construida recorriendo sus controles. Los desplegables se traducen solo donde la opción se reconoce por su dato, no por su texto.

## 0.130.0

- **Las válvulas de alivio se ven.** Capa «Válvulas de alivio» en Resultados ▸ Verificación, con el símbolo de los esquemas (válvula en ángulo con su muelle), el tarado rotulado y, en la tabla, la cota, la presión de marcha del nudo y la de la red parada sin la válvula. Acompaña al zoom como las ventosas. Se rehace sola cuando cambia el parámetro y al abrir el proyecto, y desaparece si se borran.
- **En el perfil de la conducción.** Si el nudo está en el recorrido, la válvula sale sobre la tubería con su tarado, y la leyenda la nombra.
- Aviso si un tarado escrito a mano no deja margen sobre la presión de marcha del nudo: la válvula se abriría regando.

## 0.129.0

- **Válvula de alivio.** Botón nuevo «Válvula de alivio…» en Verificaciones (modo avanzado) y en el menú de Verificación. Busca en qué nudo de la conducción conviene ponerla: aquel donde la marcha llega con poca presión y la red parada con mucha. El tarado no se elige: es el más bajo que no se abre regando, la mayor presión de marcha del nudo en cualquier turno más el 10 por ciento (o 3 m). Elige hasta dos, de una en una, la que más metros de tubería saca de apuros cada vez, y dice cuántas tuberías siguen sobre su clase y lo que se ahorra en cambio de clase. Si ninguna sirve, lo dice y explica por qué.
- **Las válvulas quedan en los parámetros del proyecto.** En Parámetros del proyecto → Ariete y ventosas hay un campo «Válvulas de alivio», con el nudo y el tarado de cada una («M=45; N2=38»). Lo llena la propuesta al aceptarla, o se escribe a mano. Con él, la red parada de «Verificar red», «Presión nominal y ariete…», «Subir de clase…», el perfil y la memoria no deja que ese nudo pase del tarado. Aguas arriba de la válvula se supone, del lado seguro, la presión de cierre de la bomba. Un nudo que no existe o un valor mal escrito se ignoran y el informe lo avisa.
- No entra en la simulación del golpe de ariete: la válvula de alivio solo cuenta para la red parada.

## 0.128.0

- **Corregido: la red parada con variador.** La presión con la bomba en cierre se calculaba siempre a la velocidad nominal, aunque el proyecto fuera con variador: la red entera, compuesta de los turnos, guarda la bomba a 60 Hz. Con variador la bomba sube a la altura de cierre de la velocidad a la que iba (H0·n²). Ahora se toma el turno que más rápido la hace girar. Vale para «Presión nominal y ariete…», «Verificar red», «Subir de clase…», el perfil y la memoria. El informe dice además cuántas tuberías pasarían su clase a velocidad nominal, por si el variador puede ir en by-pass.
- **Cierre de válvula con varios turnos.** Se muestra el del turno que menos holgura deja en su tramo más ajustado, no el de mayor presión.
- **Precios sin recalcular.** Al cargar o cambiar precios, las redes ya calculadas toman el precio de hoy del catálogo: el metrado, «Costos y energía», la optimización, la propuesta de clase y la memoria los usan al momento. Solo cambia el precio; nada hidráulico.

## 0.127.0

- **Pruebas de imagen del perfil y de los diagramas.** 32 escenas (el perfil con y sin MDE, con calderín y con ventosas y purgas; el lateral y el portalateral; la subunidad en cada tema, en ladera, telescópica y autocompensante; la red matriz en plano y en 3D, llana y en ladera) se dibujan de verdad y se les piden propiedades: que no salgan en blanco, que lleven sus colores, que las variantes se distingan y que dos pasadas den lo mismo. Una de ellas vuelve a poner adrede el sombreado del perfil como estaba mal en la 0.119.0 y comprueba que la prueba lo ve.
- **Orden interno, con esa red debajo.** La exportación a EPANET (415 líneas) queda en ocho funciones; el diagrama de la red matriz (464) en nueve y la presentación de la subunidad (485) en ocho. El .INP se comparó texto por texto en 32 redes y las 32 escenas, píxel por píxel, antes y después: idénticos. Quedan 24 funciones de más de 150 líneas (eran 30); la simulación del transitorio se deja como está a propósito.
- `metadata.txt` lleva la página, el repositorio y el registro de incidencias del plugin en GitHub.

## 0.126.1

- El paso de imagen de la autoprueba fallaba en «la ventosa no acompaña al zoom». El símbolo estaba bien: era la prueba, que dibujaba sin la escala del mapa (el lienzo de QGIS la pone solo; un dibujo suelto, no) y comparaba de lejos una imagen con las ventosas vecinas dentro. Ahora dibuja con la escala y con una ventosa sola.

## 0.126.0

- **Modo básico y avanzado.** El panel y «Parámetros del proyecto» arrancan en básico: lo esencial para diseñar una red. La casilla «Avanzado» (al pie del panel y del diálogo) enseña también lo de especialista. En básico se ocultan, en Verificaciones, «Simular el ariete», «Comparar protecciones», «Subir de clase», «Reguladoras» y «DDA y PDA», que siguen en el menú y en el buscador; y en los parámetros, la temperatura del agua, las pérdidas locales de los laterales, el reparto de la carga y el margen de los autocompensantes, el reajuste de consignas, la presión mínima del transitorio, el cierre de las subunidades, la inercia del grupo, tres criterios de ventosas y la frecuencia de la red. Ocultar no es desactivar: si alguno tiene un valor distinto del de fábrica, el diálogo lo avisa. La elección se recuerda entre sesiones.
- **Símbolos que acompañan al zoom.** Ventosas, purgas, válvulas y bombas crecen al acercarse y se achican al alejarse, suavemente y entre un mínimo (0.55) y un máximo (1.5) de su tamaño; a 1:10 000 miden lo de siempre. Vale para las capas que el plugin estiliza a partir de ahora: al volver a ubicar las ventosas o a calcular la red.
- **Pruebas de imagen.** La autoprueba (Proyecto → Autoprueba del plugin en este QGIS) tiene un paso nuevo que dibuja de verdad, fuera de pantalla, las tres ventosas, la purga, una válvula y una bomba, y mide la tinta: que estén, que el relleno distinga las tres clases, que la ventosa suba y la purga cuelgue, que el marcador quede por encima de una tubería dibujada después y que todo acompañe al zoom. También comprueba que la capa de ventosas no salga vacía.
- **Orden interno.** La memoria de cálculo (una función de 480 líneas) queda en catorce, una por apartado; la construcción del panel, en doce métodos, uno por grupo. Sin cambios en el resultado: la memoria se comparó carácter por carácter con la anterior en 24 casos.

## 0.125.0

- **Golpe de ariete: cada tramo contra su clase.** La estimación comparaba la mayor presión de la conducción con la clase más baja, que casi nunca están en el mismo tramo: una conducción con C-7.5 arriba y C-5 abajo daba aviso aunque ningún tramo pasara la suya. Ahora busca el tramo con menos holgura entre su presión de marcha y su clase, y el aviso lo nombra. La tabla cambia la columna «PN» por «Tramo más ajustado».
- **Cuánto hay que alargar el cierre.** Si el cierre de válvula pasa la clase, el aviso dice con cuántos segundos cabe (Michaud sobre la holgura de ese tramo).
- **El calderín por columna rígida, como lo que es.** Se presenta como predimensionado y tope («hasta…»), explica por qué queda varias veces por encima y remite a «Simular el ariete». En el perfil, sin simulación, el rótulo es «calderín (sin simular)» y no lleva ese volumen.
- **Factor sobre los precios referenciales.** Junto al botón de «Costos de tubería» hay un multiplicador: por encima de 1 para acercarse al precio instalado, por debajo para el descuento del proveedor.
- El zip del complemento ya no lleva la carpeta de pruebas.

## 0.124.0

- **Corregido: «Presión nominal y ariete…» con riego por turnos.** El informe trabajaba sobre la red entera, que después de calcular por turnos guarda las presiones del último turno y no es un estado que exista. De ahí salían dos errores: la presión de trabajo de cada tubería era la del último turno, no la mayor, y el calderín «no se podía dimensionar» aunque cada turno sí lo permitía. Ahora la presión de trabajo es la mayor que le toca a cada tubería en cualquier turno, y cada maniobra del golpe de ariete es la del turno que peor la deja, con el turno entre paréntesis. Lo mismo en «Verificar red», en el perfil de la red entera y en la memoria.
- Si ya se pasó «Simular el ariete», el informe dice el calderín simulado junto al predimensionado por columna rígida.

## 0.123.0

- **Precios referenciales de PVC.** En «Costos de tubería» hay un botón «Precios referenciales (Perú)» que llena todo el PVC del catálogo en soles por metro. De 63 a 110 mm en C-7.5 y C-10 son precios de lista al público (Conecsa, tubería Pavco PVC-U UF, diciembre de 2026); el resto se estima por peso con la tabla de un fabricante, a unos 9.3 soles por kilo, que es lo que dan esos seis precios. Son de la tubería sola, sin accesorios, zanja ni mano de obra, y quedan editables para poner encima la cotización real.
- Corregido: «Subir de clase…» restaba el precio que tenía la tubería al calcular la red. Si los precios se cargaban después, el cambio parecía costar la tubería entera. Ahora compara con el precio de hoy del catálogo.

## 0.122.0

- **Clase de tubería: subir donde no cumple.** Botón nuevo «Subir de clase…» en Verificaciones (y en el menú de Verificación). Para cada tubería que trabaja por encima de su presión nominal propone la clase más baja del catálogo, en el mismo material y diámetro nominal, que sí aguanta. Se elige contra qué: la marcha (el turno que más carga cada tramo), la marcha y la red parada, o además el golpe de ariete simulado. Da el resumen por tubería (tramos, metros, cuánto se pasa), el costo de más con los precios del catálogo y cuánto se estrecha el paso, y puede aplicarla a la capa (Ctrl+Z la deshace). Si ninguna clase del catálogo alcanza, lo dice.
- **El variador, en la memoria y en el plano.** El escenario con variador (rpm, Hz y presiones por turno) va a la memoria de cálculo si se pidió; si el cálculo es con variador y no se pidió, van al menos los Hz y las rpm de cada turno. En el plano, el cuadro de programación de riego lleva esa línea.
- La propuesta de clase también va a la memoria.
- `metadata.txt` lleva solo las últimas versiones del historial (pesaba 31 KB); el completo sigue en este archivo.

## 0.121.1

- **Lo revisado también se guarda con el proyecto.** La verificación de la red, la presión nominal y el golpe de ariete (con su tiempo de cierre), el programa de riego y la memoria quedan en el mismo archivo junto al GeoPackage y se reponen al abrir: el panel Estado ya no vuelve a «sin verificar» y «pendiente» tras cada reinicio. El informe de presión nominal y golpe de ariete se rehace solo con la red repuesta.
- En el panel Estado, lo que viene de otro día dice su fecha («el 10/12 a las 08:16»).

## 0.121.0

Segunda revisión general: lo que afectaba a resultados en uso.

- **La estimación del golpe de ariete ya no da presiones imposibles.** Salían −27 o −34 m, que no existen: por debajo de la presión de vapor el agua se vaporiza. Ahora la mínima se queda en la presión de vapor del sitio (con la cota de la fuente y la temperatura del agua) y dice «separación de columna». Con ventosas, el tope es −1 m, el mismo con que se juzga la simulación (antes −0.5 m, que la simulación ya no usaba).
- **Ventosas y golpe de ariete simulado se guardan con el proyecto.** Van en `<red>_extras.json`, junto al GeoPackage, y se reponen al abrir (si la red no cambió), con la capa de ventosas en el mapa, la envolvente de cada turno y el calderín simulado. Con variador se reponen también los Hz y las rpm de cada turno. Antes había que volver a pasar «Ventosas y purgas» y «Simular el ariete» tras cada reinicio.
- **La simulación en segundo plano trabaja sobre copias** de las redes de los turnos: recalcular mientras simula ya no puede cruzarse con ella.
- **La capa de ventosas lleva el campo «clase»**, y de él sale el símbolo (antes, del texto de la descripción).
- **Perfil de la conducción:** el DN de cada ventosa va pegado a su símbolo (a la derecha, a la izquierda o encima) y, si no hay sitio, no se pone; antes subía hasta quedar lejos o sobre otra. Botón nuevo **Guardar imagen…**, que saca el perfil como se ve a un PNG al doble de resolución.

## 0.120.7

- **La válvula lleva su volante.** El símbolo de las válvulas de la red (las de las subunidades entre ellas) tenía solo el corbatín; ahora lleva el vástago y la T de arriba, como en los esquemas y como la purga.

## 0.120.6

- **Bombas y válvulas siempre por encima de las tuberías.** En la capa de tramos, el marcador de la bomba y el de la válvula se pintan en un nivel de símbolos posterior al de las líneas, en todas las simbologías del plugin (diámetros, velocidades, turnos, presentación y plano). Antes una tubería dibujada después podía taparlos y había que arreglarlo a mano en *Niveles de símbolos*.

## 0.120.5

- **Símbolos de ventosas y purgas más pequeños en el mapa** (unos dos tercios del tamaño anterior): a la escala de una finca se montaban unos sobre otros y tapaban la red.

## 0.120.4

- **Las ventosas y purgas vuelven a salir en el mapa.** Desde la 0.120.0 la capa «Ventosas y purgas» se publicaba vacía: el nombre nuevo de la ventosa («Ventosa combinada (triple efecto) anti-golpe», 43 letras) no cabía en su campo de 40 y la capa en memoria rechazaba todas las entidades. El campo es ahora de 80, los textos se recortan a lo que quepa y, si alguna entidad no entra, se anota en el registro en vez de callarlo.

## 0.120.3

- **La purga con el símbolo de los esquemas de válvulas:** los dos triángulos enfrentados en vertical, solo en contorno, y el volante a un lado.

## 0.120.2

- **El símbolo de la purga va en vertical:** los dos triángulos se enfrentan de arriba abajo, en la bajada de la purga, en el mapa y en el perfil.

## 0.120.1

- **La purga vuelve a llamarse purga** (en la 0.120.0 pasó a «válvula de drenado») y lleva el símbolo de válvula de la figura de la AWWA M51: dos triángulos enfrentados, colgando de su vástago bajo la tubería, en el mapa y en el perfil. Las ventosas siguen siendo ventosas, con su clase.

## 0.120.0

- **Válvulas de aire con la simbología de la AWWA M51.** Cada ventosa lleva ahora su clase y su símbolo: ○ expulsora de aire, ● de admisión y expulsión, ◐ combinada, sobre su vástago. Así salen en la capa «Ventosas y purgas» del mapa (con su leyenda), en el perfil de la conducción y en la tabla del informe.
- **La clase la pide el sitio**, con la tabla de la norma: descarga de la bomba y subida que se suaviza, admisión y expulsión; punto alto, principio y fin de un tramo horizontal y bajada que se acentúa, combinada; tramos largos horizontales o de bajada, expulsora; subida larga, admisión y expulsión. Se añaden como sitios el principio y el fin de un tramo horizontal.
- **El metrado las cuenta por clase** (son piezas distintas), y la purga pasa a llamarse válvula de drenado.
- **En el golpe de ariete solo cuentan las que dejan entrar aire:** una expulsora tiene solo el orificio pequeño de salida y no protege del vacío, así que ya no entra en la simulación.

## 0.119.1

- **El sombreado de presión del perfil asienta sobre el terreno.** Su borde de abajo era la recta entre las cotas de los nodos, y con el terreno del MDE dibujado encima quedaban huecos blancos y trozos grises entre los dos. Ahora sigue la misma línea de terreno que se dibuja.

## 0.119.0

- **Perfil de la conducción más legible.** Una franja bajo el eje dice qué tubería lleva cada trecho (material, diámetro y clase). Sobre la línea van la presión con que arranca la conducción y lo que quita cada válvula o el cabezal. Al pasar el ratón sale una guía con la distancia, la cota, la carga, la presión, la tubería, el caudal y la velocidad de ese punto. El eje vertical tiene más marcas y su título.
- **Rótulos que no se pisan.** Los de las ventosas y el calderín se apartan entre sí (en la salida de la bomba se montaban uno sobre otro) y el de la presión mínima va bajo la línea, donde no lo cruza la de red parada.
- **El calderín del perfil** lleva el volumen simulado cuando se simuló (antes siempre el de la columna rígida, varias veces mayor) y dice cuál de los dos es.
- **Cifras en tres renglones:** recorrido, en marcha, y parada y golpe, con la tubería y lo que quita cada válvula.

## 0.118.0

- **Perfil de la conducción por turno.** Con cuatro turnos, clase, red parada y golpe de ariete en el mismo dibujo, no se leía. Ahora la ventana trae un desplegable: cada turno tiene su perfil, de la fuente a su emisor más exigente y por su propio camino, con su línea piezométrica y su golpe de ariete (se guarda la envolvente simulada de cada turno, no solo la del peor). Se abre en el turno crítico. «Todos los turnos» sigue estando, y en él cada turno se enciende y se apaga con su casilla de color.
- **El perfil y los diagramas se ponen al día.** Si están abiertos al recalcular o al simular el ariete, se rehacen con lo nuevo; el perfil conserva el turno elegido.
- **Al marcar o desmarcar «Con variador de frecuencia»** con los turnos ya calculados, el plugin pregunta si los recalcula en el momento: presiones, bomba, perfil y diagramas quedan con el variador sin más pasos. Los perfiles y el diagrama de la red matriz dicen la frecuencia y las rpm de cada turno.

## 0.117.0

- **Escenario con variador de frecuencia: rpm, Hz y presiones por turno.** Botón nuevo en Cálculo ▸ Bomba y en el menú de Cálculo. Pone lado a lado la bomba a velocidad fija y con variador en cada turno: el giro, las rpm y los Hz que se programan, la altura y la potencia al eje, y las presiones de trabajo que quedan (salida de la bomba, máxima de la red, mínima en los emisores y tramos sobre la clase de su tubería). Trabaja sobre copias: no cambia el cálculo del proyecto, esté o no marcada la casilla «Con variador».
- **Frecuencia de la red** (60 o 50 Hz) en la herramienta Bomba, junto a la casilla del variador.

## 0.116.0

Segunda parte de la revisión general: el transitorio y la interfaz.

- **La bomba se para con la inercia del grupo.** Hasta ahora el caudal caía en línea recta en el tiempo de Mendiluce. Ahora el grupo se frena de verdad: la energía del giro (rodete, eje y rotor) se la lleva el agua que la bomba sigue impulsando, la curva se escala con la velocidad que queda y la retención cierra cuando ya no alcanza la presión de la línea. Hacen falta la curva y las rpm de la bomba (de la ficha o del nombre); sin ellas sigue la rampa de Mendiluce. La inercia se da en *Parámetros ▸ Ariete y ventosas ▸ Inercia del grupo de bombeo* o se estima con las fórmulas de Thorley.
- **El volante de inercia se dimensiona directamente**: es inercia que se suma a la del grupo, y la comparación de protecciones da los kg·m² y el disco de acero equivalente, simulados. Antes se estimaba con I ≈ P·T/ω².
- **El transitorio es más del doble de rápido.** Los puntos corrientes de la malla (sin ventosa, tanque ni cavidad) se resuelven sin pasar por la rutina general. Con el cierre rápido de la retención, la búsqueda del calderín en la uva baja de más de dos minutos a unos diez segundos.
- **Filas alternas legibles en el tema oscuro.** Con Windows en modo oscuro las tablas pintaban una fila sí y otra no de azul marino, como si estuvieran seleccionadas.
- **Ayudas emergentes** en unos cuarenta botones y casillas del panel que no decían nada al pasar el ratón; los botones que lanzan una acción de la barra heredan su descripción.
- La celeridad se deja con la fórmula de pared delgada a propósito: la de pared gruesa da menos celeridad en el polietileno, y la de siempre queda del lado seguro.

## 0.115.0

Resultado de la revisión general del plugin.

- **Temperatura del agua.** Nuevo parámetro en *Parámetros ▸ Modelo hidráulico* (20 °C por omisión). Cambia la viscosidad de Darcy-Weisbach (a 10 °C el agua es un 30 % más viscosa y los laterales pierden unos pocos por ciento más; a 30 °C, menos), se exporta a EPANET en «Viscosity» y fija la presión de vapor del golpe de ariete. Hazen-Williams no depende de ella. Al cambiarla se lleva también a la de la línea de succión.
- **El golpe de ariete cuenta la altitud.** La presión atmosférica y la de vapor eran las del nivel del mar; ahora son las del sitio, con la cota de la fuente como altitud (la misma que usa el NPSH). A 3 000 m la columna se separa a −6.9 m y no a −10.1 m, y el aire del calderín parte de 7.15 m de atmósfera, no de 10.33. A nivel del mar la presión de vapor pasa de −9.8 a −10.1 m, que es la del agua a 20 °C.
- **«Simular el ariete» corre en segundo plano**, como la comparación de protecciones: QGIS ya no se queda parado mientras busca el calderín.
- **Los errores atrapados dejan rastro.** Unos 140 sitios seguían adelante en silencio cuando algo fallaba; ahora anotan la traza en el registro de mensajes de QGIS, pestaña «AGROFT Hidráulica», como información y una sola vez por sitio.
- **Una sola gravedad** (9.80665) en todo el plugin: ariete, transitorio, variador, cabezal y la potencia al eje usaban 9.81.

## 0.114.0

- **Subunidades que se cierran al perder presión.** Nuevo parámetro en *Parámetros del proyecto ▸ Ariete y ventosas*: si las subunidades tienen válvula hidráulica que cierra sin presión o goteros antidrenantes, márquelo y ponga su presión de cierre (3 m por omisión). En la simulación la subunidad descarga con la presión que sobra por encima de la de cierre, así que se apaga suave y la conducción no se vacía por ella tras la parada. Separa el golpe de ariete del vaciado de la línea.
- **Ventosas con el modelo de Wylie y Streeter.** El aire entra por el orificio grande (50 mm) y sale por el chico (5 mm), con flujo subsónico o sónico y gas ideal isotermo; la bolsa se resuelve con la masa de aire conservada. Antes la ventosa fijaba la presión y el resultado dependía del tamaño de la malla; ahora más ventosas no empeoran la mínima.
- La comparación de protecciones dice si se simuló con las subunidades abiertas o cerrando.

## 0.113.1

- **Comparar protecciones, corregido con la uva.** El tanque unidireccional y el volante de inercia se prueban ahora junto con las ventosas ubicadas. Tras la parada la línea se vacía por las subunidades más bajas y, en una conducción que sube, el extremo alto queda en vacío aunque la bomba se frene en 50 s: eso no es golpe de ariete y lo resuelven las ventosas, que van siempre. Antes el volante «no cumplía» por ese vacío final.
- Dos ventosas a uno o dos puntos de la malla de cálculo se estorbaban (la simulación las veía como una sola bolsa de aire que oscilaba) y empeoraban la mínima: ahora con una basta.
- Las rpm de la bomba, si la curva no las trae, se toman de su nombre («… 1770 rpm»), para estimar el volante.
- El turno crítico, a igual presión mínima, es el de más puntos con separación.

## 0.113.0

**Comparar protecciones contra el golpe de ariete** (Verificación ▸ Verificaciones ▸ «Comparar protecciones…»). Simula la parada de la bomba por corte de luz, turno por turno, con tres protecciones además de la línea sin protección y de las ventosas ya ubicadas:

- **Más ventosas**: anti-golpe en la zona donde la presión baja de cero, cada vez más juntas (150, 100, 75, 50 y 30 m) hasta que la mínima no pase de −1 m.
- **Tanque unidireccional**: depósito abierto con retención en la segunda mitad de la línea, con la lámina hasta 6 m sobre el terreno y 3 m por debajo de la piezométrica de marcha. Se prueba en varios puntos (y en el más alto), se queda el mejor y se dimensiona con un 50 por ciento más del agua que entrega.
- **Volante de inercia**: el tiempo de parada más corto, en veces el de ida y vuelta de la onda, con el que se cumple el criterio; la inercia a añadir (I ≈ P·T/ω²) y un disco de acero equivalente.

La simulación por características admite ahora tanques unidireccionales, un tiempo de parada impuesto y ventosas por su distancia a la bomba.

## 0.112.1

- **«Con variador» donde se encuentra.** La casilla del variador de frecuencia solo aparecía en el panel con la herramienta Bomba activa, así que era difícil de hallar. Ahora también está en Cálculo ▸ Bomba, junto a la ADT y la curva; las dos casillas son la misma opción y se guardan con el proyecto. Al cambiarla, el plugin recuerda que hay que volver a calcular los turnos.

## 0.112.0

- **DDA y PDA por turno (corregido).** Con turnos repartidos, la comparación calculaba la red con todas las subunidades abiertas a la vez: en la uva pedía 244.6 L/s (los cuatro turnos) a una bomba y una matriz hechas para 61.2 L/s, y salía un 46 % de agua sin entregar y presiones de −164 m que en campo no existen. Ahora cada turno se calcula con solo sus subunidades (y las de otros fundos que riegan a la misma hora), como el cálculo por turnos. El resultado es un renglón por turno (pedido, entregado en PDA, lo que falta y las presiones mínimas) y el detalle por subunidad del turno crítico (★). Sin turnos, se compara todo abierto y se avisa. La memoria de cálculo lleva la tabla por turno.

## 0.111.1

- **Corregido: QGIS se cerraba** al abrir en el diseñador un plano con el plano pequeño de turnos. El mapa grande y el de turnos sobrecargaban a la vez el estilo de las mismas capas (tramos y subunidades) y, al dibujarse los dos en paralelo, QGIS caía en `QgsMapLayerStyle::writeToLayer`. El plano de turnos usa ahora sus propias capas, «Plano · turnos» y «Plano · matriz»: otra instancia de las mismas tablas (no se copia ni se cambia nada en el GeoPackage), con su estilo propio, apagadas en el grupo del plano de obra.

## 0.111.0

Plano del proyecto, más compacto y con membrete.

- **Cuadros compactos** (casilla, marcada por omisión): la programación de riego con un renglón por turno, las subunidades como «S01 a S08» y, si sus válvulas difieren, el rango de área y caudal; cultivo y emisor en una línea debajo. El diseño hidráulico deja en una línea lo que es igual en todas las subunidades (longitudes, F, caudales, q, ΔH) y lleva en el cuadro solo lo que cambia, en dos columnas si es largo. Los nombres «S01-1» pasan a «S01» cuando no hay otro portalateral en la subunidad.
- **Plano pequeño de turnos**: las subunidades con el color vivo de su turno y la matriz en gris, junto a los cuadros, con una leyenda de las subunidades y el caudal de cada turno.
- **Membrete académico**: institución, escuela, programa, proyecto, curso, docente, título del plano, integrantes, fecha, escala y lámina, con el logo que se elija. Se guarda en el proyecto. Bajo la escala gráfica va el sistema de referencia.
- Si el diseño agronómico no nombra el emisor, el cuadro toma el más usado en la red, con su ficha del catálogo.

## 0.110.0

Exportar .INP con opciones.

- **Qué parte de la red**: completa, hasta los portalaterales (cada lateral como consumo en su entrada) o solo la matriz (cada subunidad como consumo en la salida de su válvula, que conserva su consigna).
- **Qué turno**: todas las subunidades a la vez o solo las de un turno, recortadas como en el cálculo por turnos.
- Los consumos concentrados usan el caudal calculado de cada emisor si la red está calculada; si no, el nominal. Los avisos dicen cuántos nodos quedan y cuánto caudal se concentró.
- **Todos los turnos en un archivo**: simulación de período extendido con un patrón por turno, la hora de inicio y la duración de la programación; las demandas compartidas por dos turnos van en `[DEMANDS]` y los goteros con `[EMITTERS]` se abren y cierran con `[CONTROLS]`.
- El nombre del archivo propuesto dice lo exportado (`red_matriz_T3.inp`, `red_matriz_turnos.inp`).

## 0.109.0

Plano del proyecto: cuadros de **programación de riego** y **diseño hidráulico**, como en las láminas de proyecto.

- **Programación de riego**: por turno, las subunidades con el área y el caudal de su válvula; el área, la velocidad de aplicación (m³/h·ha) y el caudal del turno; el cultivo y el emisor; el volumen (m³/ha·día y m³/día) y el tiempo de riego; y el total del proyecto. Sale del reparto de turnos.
- **Diseño hidráulico**: por subunidad, longitud y F de Christiansen del lateral y del portalateral, caudal y pérdida de carga de cada uno, q medio del emisor, H mínima, ΔH admisible, presión a la entrada del lateral y en la válvula. Sale de la revisión de subunidades de la red calculada.
- Van bajo el mapa si caben con letra de 5.5 a 7 pt sin quitarle más de un tercio de altura; si no, en hojas más de la misma composición, con su cajetín y la lámina renumerada.
- El diálogo del plano tiene una casilla para cada cuadro.

## 0.108.0

Turnos de riego: tres criterios para agrupar las unidades, además de igualar el caudal.

- **Presión parecida**: junta las de exigencia parecida (cota más alta de sus emisores más 1.5 m por cada 100 m de conducción desde la fuente), para que las curvas del sistema de los turnos queden juntas.
- **Un turno por ramal**: cada turno sale, en lo posible, de un solo ramal de la conducción.
- **Repartir entre ramales**: cada turno toma un poco de cada ramal, para que las secundarias lleven menos caudal.
- El ramal es el tramo por el que sale del primer punto donde la conducción se divide; sin división, las opciones de ramal se desactivan. La tabla muestra la exigencia y el ramal de cada unidad, y el resumen lo que dio el criterio.
- **La sugerencia «cabría en N turnos»** ya no prueba un reparto por cada unidad: empieza en el máximo de turnos que pueden caber en la jornada. Con 150 unidades pasaba de más de un minuto a medio segundo.

## 0.107.0

QGIS 4.4.

- **Autoprueba en QGIS 4.4.0** (Qt 6.11.1, PyQt 6.12, Python 3.12, epyt 2.3.5.4, numpy 2.5, pandas 3.1): todos los pasos pasan, también las herramientas de mapa.
- **Leyenda del plano**: QGIS 4.4 avisa que `setAutoUpdateModel` está obsoleto; ahora se usa `setSyncMode(Manual)` donde existe (QGIS 4) y el viejo en 3.x. Era el único uso de API obsoleta que encontró la autoprueba.
- **La autoprueba cuenta la API obsoleta**: un paso nuevo, «API de QGIS obsoleta», lista los avisos de obsolescencia que salen de archivos del plugin mientras corre (archivo, línea y mensaje). No es un fallo, pero es lo que la versión siguiente de QGIS puede quitar.

## 0.106.0

- **NPSH requerido de la bomba de la red.** La capa de tramos guarda de la bomba solo la curva H-Q (campo «curva») y el nombre: el NPSH requerido, el rendimiento, las rpm y la marca se perdían al insertarla, y el gráfico de NPSH solo podía dibujar el disponible. Ahora la ADT, el punto de funcionamiento, el NPSH y los turnos completan la curva con la del catálogo del mismo nombre (de fábrica o importado), siempre que la H-Q coincida a menos de un 3 %: si se cambiaron los puntos, ya no es la del catálogo y no se completa. El gráfico de NPSH dibuja así el requerido y el margen en el caudal de funcionamiento.

## 0.105.0

- **El NPSH en su propio gráfico.** Debajo de las curvas de la bomba, con el mismo eje de caudal para leerlos juntos y su propia escala de alturas (unos pocos metros que antes quedaban aplastados contra el eje). Marca el caudal de funcionamiento y el margen que queda ahí (disponible − requerido), en rojo si es menor de 0.5 m. Al pasar el ratón, los dos NPSH y el margen a cada caudal. Sin datos de NPSH no se muestra.

## 0.104.0

- **Curvas de la bomba: el nombre de la bomba va de título**, arriba y centrado, en el color de su curva. Antes iba al final de la curva y se montaba con las del sistema.

## 0.103.0

Lo que encontró la verificación del «Proyecto_ejemplo»: «4 tramos apuntan a un nodo que no existe» (V4, V9, M181, M459) y, por eso, «236 nodos no conectados a la fuente».

- **Ubicar válvulas con dos portalaterales que salen juntos del mismo hidrante.** Los de L1-S4 y L1-S5 salen de P04 por la misma zanja. El corte de la segunda válvula caía sobre la salida de la primera, se reusaba ese nodo y se le cambiaba el nombre: la válvula V4 y el portalateral M181 se quedaban apuntando a «P04-L1-S4», que ya no existía (igual en P09 con L1-S9 y L1-S10). Ahora cada válvula tiene su propio nodo de salida, aunque caigan en el mismo punto.
- **Sanear topología respeta lo que ya está bien.** Antes volvía a enganchar todos los tramos al nodo más cercano, y con dos nodos en el mismo punto (las salidas de dos válvulas del mismo hidrante, o la unión de un portalateral y el final del lateral vecino) un tramo podía pasar al que no era. Ahora una referencia buena (el nodo existe y está en el extremo) no se toca.
- **Sanear topología vuelve a poner los nodos borrados** con el nombre al que apuntan sus tramos, en el extremo del tramo y con la cota del nodo que haya en ese punto. Es lo que arregla un proyecto que ya tenga el fallo de arriba.

## 0.102.0

- **Colores de los turnos sólidos y vivos.** La capa de subunidades y el área regada por portalateral se pintan por turno con relleno sólido (antes translúcido) y borde del mismo tono más oscuro, con una paleta de doce colores vivos. Es la misma en la presentación por turnos y en la vista previa de «Dividir el fundo»: un turno tiene el mismo color en todas partes.

## 0.101.0

- **Los turnos aplicados pasan al diseño agronómico.** Al aplicar un reparto con otro número de turnos (o con otra jornada), el diseño agronómico los toma: quedan fijados y se rehacen la superficie y el caudal por turno; si el reparto vuelve a los que caben en la jornada, el diseño vuelve a «los que quepan». Con turnos por fundo no se toca.
- **Diseño agronómico: Turnos fijos.** En Sistema y operación, «Turnos: Fijar» y el número. La tabla dice cuántos cabrían en la jornada y avisa si los fijados no caben.

## 0.100.0

Ventana Turnos de riego.

- **La jornada sale del diseño agronómico** aceptado (antes, de las horas de bombeo de Costos y energía, 8 h por defecto). Debajo se ve lo que dice el diseño: jornada, turnos y horas por turno, intervalo; y si se cambia aquí, que el reparto usa la de aquí.
- **Lo que decide el reparto lo rehace al momento.** Cambiar el número fijado de turnos (de 9 a 4), el caudal disponible, el objetivo o «Seguir el orden» ya no pide pulsar «Repartir automáticamente». Al marcar «Fijar el número de turnos» se parte de los turnos de ahora; al desmarcarlo vuelven los que pida el objetivo. Con el objetivo «el menor caudal», la jornada y el ciclo también rehacen el reparto.
- El número fijado empieza en los turnos del diseño agronómico y, si con el caudal disponible salen otros, el resumen lo dice.

## 0.99.0

- **Tuberías por la misma zanja.** Una matriz que corre junto al portalateral (y los finales de los laterales de la subunidad vecina en esa línea) ya no salen en *Verificar red* como «nodos encima de una tubería que no está partida» ni como «nodos que ocupan el mismo punto». Y *Sanear topología*, que partía la tubería en cada uno de esos nodos, ya no une la matriz al portalateral en cada lateral. Siguen saliendo, y se arreglan, las conexiones que sí faltan: un nodo suelto, un hidrante, una válvula o una fuente sobre la tubería, la cabecera de un portalateral o una tubería de conducción que llega de través sobre la conducción, y el arranque de un lateral sobre un portalateral. Un nodo cuyas tuberías van todas a lo largo de la de abajo (menos de 10°) es de otra tubería en la misma zanja.

## 0.98.0

- **Borrar la red de una subunidad.** Herramienta nueva en Trazado («Borrar la red de una subunidad»): clic dentro del polígono y, tras confirmar, se borran sus portalaterales, sus laterales y sus emisores. Se queda lo que llega a la subunidad (secundaria, válvula o hidrante de entrada, este aunque no le llegue nada todavía) y el polígono. Se resalta lo que se va a borrar al pasar el ratón, y se deshace con Ctrl+Z.
- Qué es de la subunidad: los tramos cuyo campo `subunidad` es el nombre del polígono o, sin ese dato, cuyo punto medio cae dentro; y se borra entera cada subunidad hidráulica (lo que cuelga de una cabecera) con la mayor parte de su largo ahí, así que un portalateral que corre por la calle se va con sus laterales, y lo que sale del mismo hidrante hacia la vecina se queda.

## 0.97.0

- **Diseño agronómico: filtrar el gotero.** Encima del desplegable del gotero, «Modelo» (la línea del emisor sin el caudal, con cuántos tiene) y «Buscar» (todas las palabras escritas: «508 0.75», «16 mm»). El elegido no se pierde al filtrar y, al reabrir un diseño, el modelo es el de su emisor.

## 0.96.0

Cintas de goteo Rivulis T-Tape y Ro-Drip, de sus fichas.

- **Catálogo de tuberías.** Materiales «Rivulis T-Tape» (16, 22, 29 y 35 mm; paredes de 4 a 15 mil) y «Rivulis Ro-Drip» (16 y 22 mm; 5 a 10 mil), con la presión máxima de cada pared y diámetro. El diámetro interior es el nominal (la ficha no lo da aparte).
- **Catálogo de emisores.** 125 goteros, uno por marca, serie y caudal («Rivulis T-Tape 508 (16 mm) 0.75 L/h»), con las separaciones que se fabrican. Presión nominal 0.55 bar, mínima 0.30, máxima la de la pared. k y x ajustados a la tabla de caudal a 0.55, 0.80 y 1.00 bar de cada ficha; CV 0.03 supuesto.
- **Metrado.** Los rollos de la cinta, por diámetro y pared.
- **Catálogos guardados en proyectos de antes.** Reciben las cintas al abrirse. Los catálogos llevan ahora el número de lo que trajo la fábrica, así que las que se borren a propósito no vuelven.

## 0.95.0

Resumen del diseño agronómico.

- **En bloques, en el panel.** La pestaña Agronomía ordena el diseño aceptado como el cuadro de un expediente: proyecto y cultivo, necesidades de agua, suelo, características agronómicas, operación y emisor seleccionado.
- **Cifras nuevas.** Velocidad de aplicación (mm/h y m³/ha·h), área mojada por emisor, solape entre bulbos (Pizarro), lámina fácilmente aprovechable, tiempo total de riego por día, pérdidas por percolación, número de subunidades y, del emisor, k, x, rango de presión, CV y la tubería lateral.
- **Tipo de suelo** en Cultivo y suelo (desplegable editable con las texturas), solo informativo.
- **Plano del proyecto.** Casilla «Cuadro de diseño agronómico»: el resumen corto va en una columna entre el mapa y la leyenda, con la letra ajustada a la altura del mapa (entre 5 y 7.5 puntos). El papel automático cuenta con esa columna y sube de hoja si el cuadro no cabe con la letra mínima.
- **Memoria de cálculo.** El diseño agronómico sale en una tabla por bloque.

## 0.94.0

Diseño agronómico ▸ Sistema y operación.

- **El gotero trae su separación.** Los emisores del catálogo guardan las separaciones con que se fabrican (las de la Rivulis Hydro PC y PCND: 0.15, 0.20, 0.30, 0.40, 0.50, 0.60, 0.75 y 1.00 m, de la tabla de longitudes de su ficha). Al elegir una línea de goteo se pone la de fábrica más cercana a la de ahora y se puede escoger otra o escribirla.
- **Emisores por planta calculados.** «Según la separación»: entre plantas ÷ separación, por lateral de la fila, sin redondear (2 m ÷ 0.30 m = 6.67). El caudal por planta y por hectárea, el área mojada y la separación que pasa al panel salen de ahí. «A mano» es lo de antes. Un diseño guardado con una línea de goteo cuya separación (la de la cuenta) es de fábrica se abre ya según la separación, con el mismo resultado; los demás, a mano.
- **Catálogo de emisores.** Campo nuevo «Separaciones de fábrica (m)». Los catálogos guardados en proyectos de antes toman las de Rivulis por el nombre.
- La tabla de resultados muestra los emisores por planta del diseño además de los mínimos.

## 0.93.0

Dividir el fundo en subunidades, tercera tanda.

- **Turnos al partir.** Con el diseño agronómico aceptado, el turno de cada subunidad nueva se escribe en el campo `turno`, en el orden de la numeración: consecutivos (las vecinas riegan juntas) o alternados (T1, T2, T3, T1…). La vista previa colorea las subunidades por turno y dice la superficie de cada uno. Si el número de subunidades no es múltiplo de los turnos, se avisa.
- **Diseñar en seguida.** «Al terminar, diseñar las subunidades nuevas» abre el Diseño automático con las recién creadas ya marcadas, y sus laterales van en la dirección del reparto en vez de la que se adivinaría del polígono. Hace falta la fuente en la red.
- **Carreteras en la vista previa.** Se ponen antes de aceptar: «Dibujar…» aparta la ventana para trazarlas y vuelve con ellas restadas en la vista previa; «Elegir…» las toma de una capa; «Quitar» las borra. Antes se pedían después de aceptar y no se veían.
- **Carretera que parte el fundo, con superficies iguales.** Una rejilla para todo el fundo dejaba subunidades a caballo de la carretera, en dos piezas (de 0.04 y 0.27 ha en el «Proyecto_ejemplo»). Ahora cada parte se reparte aparte, con las subunidades que le tocan de modo que la mayor sea lo menor posible (reparto de D'Hondt): iguales dentro de cada parte y, entre partes, con la diferencia que obliga repartir números enteros. El resumen da la superficie por subunidad, no por pieza.
- **Superficies iguales con calles.** Las calles paralelas se comen más en las columnas con más filas, y la columna de un fundo irregular no es un rectángulo: las subunidades salían hasta un 6 % distintas (en el fundo en L de las pruebas). Ahora el peso de cada columna se corrige con lo que de verdad le quedó, y la diferencia baja del 0.2 %.

## 0.92.0

Dividir el fundo en subunidades, segunda tanda.

- **Subunidades por turno.** Con el diseño agronómico aceptado, la ventana propone el número de subunidades como turnos × subunidades por turno, con las justas para que ninguna válvula pase del caudal máximo por válvula (nuevo campo, 10 L/s por omisión). La primera vez se aplica sola, con superficies iguales; el botón «Usar» la vuelve a poner. En la uva, con válvulas de 8 L/s, salen 32 subunidades (8 por turno) de 1.5 ha y 7.6 L/s.
- **Largo máximo del lateral.** Se calcula con el emisor y la separación del panel, la manguera más gruesa de las finas y la parte de la tolerancia de presión que va al lateral (en terreno plano), y se puede corregir. Con el portalateral al centro la subunidad puede medir dos laterales a lo largo de la línea; por el borde, uno. El reparto (rejilla, franjas e iguales) no elige cortes que lo pasen y, si alguna subunidad lo pasa igual, se avisa.
- **Dirección automática.** Dos clics en el mismo punto, sin trazar línea, toman la dirección de las líneas de siembra del fundo o, si no hay, de su lado más largo. La ventana tiene un desplegable para pasar de una a otra.
- **Numerar desde la fuente.** S1 la subunidad más cercana al reservorio, tanque o bombeo, y después en zigzag por filas.
- **Varias carreteras.** Al dibujarlas se pregunta si hay otra tras cada una; de una capa se toman todas las seleccionadas (o todas, hasta 50). Corregido de paso: las vías de una capa en otro CRS que la red se usaban sin transformar.

## 0.91.0

Dividir el fundo en subunidades, revisado.

- **Tope al fundir (error).** La ventana prometía que ninguna subunidad saldría mayor que la entera, pero al fundir un retal con su vecina no había tope. En el fundo de prueba, con los retales al 50 %, una subunidad salía de 1.08 ha cuando la entera medía 0.77 ha (un 40 % más). Ahora la subunidad que recibe un retal no pasa de la entera más el **tope al fundir**, un 15 % por omisión y ajustable en la ventana. El retal se une a la vecina sana con la que queda menor, no a la mayor, y así los tamaños se igualan. Si no cabe en ninguna vecina, se queda como subunidad propia y se avisa.
- **Metros de verdad (error).** Con la capa en Web Mercator (EPSG:3857) o en grados, el reparto se medía en la capa: en el «Proyecto_ejemplo» el fundo de 5.95 ha figuraba con 6.12 ha y cada subunidad salía un 3 % mayor, con separaciones y anchos de calle un 1 % largos. Ahora el reparto se hace en la zona UTM del fundo y las subunidades vuelven a la capa. La superficie que muestra la ventana es la del elipsoide.
- **Vista previa.** Mientras se cambian las opciones, la ventana calcula el reparto de verdad y lo dibuja en el mapa: cuántas subunidades salen, de qué tamaño, cuántos retales se funden, los que no y las que salen como tiras. Antes había que aceptar y deshacer. Pedir 8, 12 o 20 daba 9, 13 o 23 sin que la ventana lo dijera; ahora se ve antes.
- **Superficies iguales.** Una casilla nueva mueve los cortes para que todas las subunidades midan lo mismo, con el número pedido exacto (o el fundo entre la superficie pedida). En el fundo de prueba, la rejilla regular daba piezas de 0.33 a 0.74 ha. Vale con rejilla y con franjas, y con calles. Con separación fija no, porque ahí los cortes los fija la separación.
- **Aviso de tiras.** Si alguna subunidad sale más de 4 veces más larga que ancha (en el fundo de prueba, las franjas paralelas daban de 10 a 14 veces), la ventana y los mensajes lo dicen.

## 0.90.1

- **La superficie a regar sale del fundo.** En el diseño agronómico (Sistema y operación ▸ Operación), junto a «Superficie a regar» hay un desplegable con su origen: **Fundo** (el de entrada, con su área entre paréntesis), **Subunidades de riego** o **Escrita a mano**. Antes se tomaba el área de las subunidades y, si aún no había, 1 ha.
  - Con un origen de capa, la superficie se vuelve a medir cada vez que se abre la ventana: si redibuja el fundo, el diseño agronómico usa la nueva.
  - Si teclea otra superficie, el origen pasa a «Escrita a mano» y se respeta al volver a abrir.
  - Los diseños guardados antes de esta versión: si su superficie era la de una capa (o la hectárea por omisión), pasan a esa capa; si la habían tecleado, queda a mano.
  - El área se mide sobre el elipsoide del proyecto, así que también vale con capas en grados o en Web Mercator (antes era el área plana en el CRS de la capa).

## 0.90.0

- **El emisor se elige en el diseño agronómico.** En la pestaña Sistema y operación, el grupo Emisores empieza con **«Gotero del catálogo»** (o «Microaspersor del catálogo» en microaspersión), con los emisores de ese tipo del catálogo de emisores.
  - Al elegir uno se pone su caudal nominal y, en un microaspersor, el diámetro mojado de su ficha (dos veces el radio). En un gotero el bulbo depende del suelo, así que el diámetro mojado sigue siendo suyo.
  - Al aceptar, ese emisor queda elegido en el panel para dibujar. Antes el plugin buscaba después el de caudal más parecido, con un 15 % de tolerancia, y podía tomar otro modelo del mismo caudal (un Gotero AC 1.6 en lugar del Rivulis Hydro PC 1.6).
  - Si teclea otro caudal, el desplegable vuelve a «(escribir el caudal a mano)», para que el nombre no prometa un caudal que no tiene. Sin emisor elegido, todo sigue como antes.
  - Al cambiar de goteo a microaspersión, el desplegable muestra los del nuevo tipo.
  - La elección se guarda en el proyecto con el resto del diseño agronómico.

## 0.89.1

- **Sin aviso al abrir un proyecto que no es de riego.** Al abrir cualquier proyecto, el plugin intenta recuperar los resultados de los turnos guardados, y para eso buscaba las capas de la red con la misma función que usan las herramientas: si no estaban, mostraba en rojo «No encontré las capas de la red. Use «Crear capas del proyecto…»», aunque el proyecto no tuviera nada que ver con riego (un mapa de vulnerabilidad, por ejemplo). Ahora esa recuperación las busca sin decir nada y, si no están, no hace nada. El aviso sigue saliendo cuando usted pide algo que necesita la red (calcular, verificar, dibujar…).

## 0.89.0

- **Catálogo Hidrostal ISO 2858** (bombas de eje libre, 60 Hz), del catálogo versión C: 25 modelos de 32-125 a 200-400, con todos sus impulsores (3 a 5 diámetros) a sus dos velocidades (unas 1750 y 3500 rpm los pequeños, 1150 y 1750 rpm desde el 65-315, y el 150-400 también a 870 rpm), y en las dos ejecuciones del catálogo: caja de fierro fundido con recubrimiento cerámico (la estándar) y caja de acero inoxidable o bronce sin recubrimiento (« inox» al final del nombre: sus curvas son otras y rinden menos). Son 406 curvas: «Hidrostal 65-200 Ø224 3540 rpm».
  - El catálogo no trae tablas, solo gráficos. Los gráficos del PDF son vectoriales, así que las curvas se tomaron de las coordenadas de los trazos y no a ojo: 12 puntos por curva H-Q, de cierre a final de curva.
  - **Rendimiento**: los cruces de cada curva con las isolíneas del gráfico (unos 6 a 20 puntos por curva). Los rótulos dibujados como trazos se leyeron con OCR; los puntos que rompen la forma de colina se descartan. El máximo guardado es el de la isolínea más alta que corta la curva, un poco por debajo del «%» impreso.
  - **NPSH requerido**: la curva del gráfico (una por velocidad), para todos los impulsores. Falta donde el gráfico no la trae (200-400) o su eje no tiene texto (80-250 a 1155 rpm).
  - No traen motor: la selección de bombas de la ADT las ordena por la potencia al eje que piden (más un 10 %), mezcladas con las Pedrollo por la de su motor, y la tabla lo dice («eje 61.9»). Al insertar una se avisa de que el motor lo elige usted.
- **Bombas por marca.** Cada bomba lleva su marca: Pedrollo, Hidrostal, Honda o la que usted le ponga.
  - Catálogo de bombas (Elementos): columna **Marca** y un desplegable para ver una sola, con cuántas tiene cada una. El filtro también busca en la marca.
  - Ventana de la ficha técnica: campo **Marca**, y el desplegable del catálogo agrupado por marca («Con el plugin · Hidrostal»).
  - El CSV de importar y exportar lleva la columna `marca`.
- Al abrir en la ficha técnica una curva con el rendimiento o el NPSH en otros caudales que la H-Q (las Hidrostal), esos caudales entran como filas, con la altura de la curva en ese punto: antes ese rendimiento se perdía al editarla.

## 0.88.0

- **Catálogo de bombas a la vista**, en la pestaña Elementos (sin herramienta activa). Hasta ahora solo se veía en el desplegable de la ficha técnica.
  - Una tabla con todas: las 64 de fábrica (63 Pedrollo F y la motobomba Honda) y las suyas, con origen, motor, altura a caudal cero, caudal máximo, rendimiento máximo y número de puntos. Se ordena por cualquier columna y se filtra («F 80», «55 kW», «suya»).
  - Al elegir una, su curva H-Q y su ficha (fuente, rendimiento, si trae NPSH).
  - **Nueva…** abre la ventana de la ficha técnica en blanco; **Editar…** abre la elegida en esa ventana y guarda los cambios (si le cambia el nombre, reemplaza la anterior); **Duplicar** hace una copia suya; **Quitar** la borra, con confirmación. Las de fábrica no se modifican ni se borran (vuelven con cada versión del plugin): «Editar una copia…» y «Duplicar» crean una suya para cambiarla.
  - **Usar al dibujar** la pone como curva de la próxima bomba que dibuje.
  - **Importar CSV…** y **Exportar CSV…** (modelo;q_ls;h_m;eficiencia;kw, con coma decimal): se exportan sus bombas, se corrigen en una hoja de cálculo y se vuelven a importar.
  - Sus bombas se siguen guardando en `bombas.json`, en su perfil de QGIS, y son las mismas que usa la selección de bombas de la ADT.

## 0.87.4

- **Pestaña Bomba sin «Detalle».** El bloque de texto al pie repetía casi todo lo que la pestaña ya muestra: el desglose (tabla), el formato del curso (desplegable), el gráfico (en ASCII), el NPSH (línea bajo el gráfico) y las bombas que sirven (tabla); la ADT por turno está en la pestaña Turnos. Se retira de la pestaña. Lo único que solo estaba ahí sube arriba, bajo el título: potencia al eje y del motor y energía anual, y el aviso si la bomba queda holgada o corta («daría 69.34 L/s, un 13 % más…»). El informe en texto sigue disponible con **Informe completo de la ADT…**, en una ventana que no bloquea y con «Copiar», y la memoria de cálculo no cambia.

## 0.87.3

- **Gráfico de la bomba** (Cálculo ▸ Bomba), rehecho:
  - Ejes con marcas a pasos redondos (25 L/s, 25 m…), rejilla y títulos «Q (L/s)» y «H (m)»; antes solo decía el máximo de cada eje.
  - Una curva del sistema por turno, cada una con su color y su nombre al final («T1»…); la del turno de diseño, entera y gruesa, y las demás discontinuas. Antes eran cuatro líneas iguales casi superpuestas.
  - **Punto de diseño** (□, lo que pide la red: caudal del turno y ADT) y **punto de funcionamiento** (●, donde la curva de la bomba corta la del sistema), cada uno con su recuadro y líneas guía a los ejes. El de funcionamiento añade rendimiento, potencia al eje y cuánto caudal de más o de menos da la bomba. En la uva: diseño 61.2 L/s · 62.3 m y funcionamiento 69.3 L/s · 71.0 m (η 76 %, 63.5 kW, +13 %): antes solo salía el segundo y no se entendía frente a la ADT del título.
  - El nombre de la bomba sobre su curva y, al pasar el ratón, la altura de la bomba y de cada sistema a ese caudal.
  - Más alto (250 px) y con nombre para el lector de pantalla.

## 0.87.2

- **Válvula de alivio en la red parada.** Una sostenedora (PSV) que desagua a un depósito funciona como válvula de alivio: con la bomba en cierre se abre y la presión a su entrada no pasa de su tarado. La presión estática (verificar red, presión nominal, perfil de la conducción) ya lo tiene en cuenta; antes la ignoraba y avisaba como si no estuviera. Comprobado con EPANET en la uva: tarada a 70 m a la salida del cabezal, desagua unos 14 L/s con la bomba en cierre y deja la entrada de la conducción en 70 m en vez de 77.6 m; regando no se abre.

## 0.87.1

Correcciones en «Verificar red».

- **Presión nominal en marcha.** La revisión traía del último cálculo los caudales de los tramos pero no la presión de los nodos, así que solo comparaba cada tubería con la presión de la red parada y callaba que algunas pasan su clase también regando. Ahora trae la presión de trabajo (con turnos, la mayor de todos ellos; solo en nodos con la misma cota). En la uva aparecen así las tuberías PVC C-5 (51 m) que junto a la bomba trabajan a 62-66 m.
- **Hidrante compartido.** Las salidas de dos válvulas que cuelgan del mismo hidrante (dos subunidades en un hidrante, como las dibuja «Ubicar válvulas») están en el mismo punto a propósito: ya no salen como «nodos que ocupan el mismo punto». Un punto digitalizado dos veces sigue saliendo.

## 0.87.0

Fase 5 de la reorganización: las capas en grupos y la página Presentación como navegador de vistas.

- **Grupos del plugin**, de arriba abajo: **Presentación** (capas temporales), **Resultados** con los subgrupos *Turnos de riego*, *Red completa* y *Verificación* (ventosas, reguladoras sugeridas), **Plano de obra**, **Red** (red_nodos, red_tramos, subunidades, área regada, fundo, plantas, calles), **Base** (el MDE y las capas CAD) y **Catálogos**. Sin prefijo en los nombres: cada grupo lleva una propiedad interna, así se reconoce aunque se renombre y no se confunde con un grupo del usuario que se llame igual.
- **Proyecto ▸ Ordenar capas** ordena un proyecto ya hecho: adopta los grupos de versiones anteriores («Resultados» pasa a *Resultados ▸ Red completa*, «Turnos de riego» entra en Resultados, «Catálogo de tuberías» pasa a Catálogos), lleva la red a Red y el MDE elegido en el panel, la capa de referencia y las capas DXF/DWG a Base. Las demás capas del usuario no se tocan.
- **Proyectos nuevos ordenados** desde «Crear capas del proyecto». Cada grupo que el plugin rehace (resultados, turnos, plano, presentación, ventosas) va a su sitio, y una capa nueva de la red (fundo, área regada…) entra sola en Red si el proyecto ya está ordenado; dentro de Red se respeta el orden que haya puesto el usuario. Al rehacer un grupo, los grupos del plugin de versiones anteriores se adoptan y se colocan también (las capas sueltas no se mueven hasta pedir «Ordenar capas»), para que no convivan dos «Resultados».
- **Vistas del proyecto** en Salidas ▸ Presentación: *Diseño*, *Resultados · <capa>* (presión, velocidad, pérdida, caudal, emisores), *Turno n · presión / velocidad* y *Plano de obra*, con ◀ ▶ para pasar de una a otra. Cada vista enciende lo suyo, deja la base y las subunidades de fondo y apaga lo demás del plugin (la red se apaga en las de resultados, que son vistas de las mismas tablas).
- **Temas de mapa de QGIS.** Cada vista elegida se guarda como tema con su nombre (se puede desactivar), y «Crear los temas de todas las vistas» los hace de una vez: quedan en el proyecto, se eligen desde el panel Capas y el plano puede tener un mapa por turno. Tras recalcular conviene volver a crearlos, porque las capas de resultados son nuevas.
- Lo que antes se llamaba «Qué mostrar» en Presentación es ahora «Presentación rotulada (capas temporales)», sin cambios por dentro.

## 0.86.1

- **Orden del tabulador.** Se revisó control por control con una prueba que recorre la cadena de foco de cada pestaña y de cada herramienta. Había saltos hacia arriba en las páginas de lateral, portalateral y tubería (de la capa de referencia, abajo, al primer campo, arriba), porque los grupos se crean en un orden y se colocan en otro, y el «?» quedaba al final. Ahora Tab va de las pestañas al «?», recorre la página de arriba abajo y de izquierda a derecha y termina en Mensajes; se rehace al cambiar de pestaña o de herramienta. Los diálogos (parámetros, agronomía) ya seguían el orden de lectura por columnas y no se tocaron.

## 0.86.0

Fase 4 de la reorganización de la interfaz: ventanas que no bloquean el mapa, ayuda por etapa y accesibilidad.

- **Sin bloquear el mapa.** El perfil longitudinal, el perfil de la conducción, la lista de la revisión de la red y el reparto de turnos se abren ahora como ventanas que dejan seguir usando el mapa, como ya lo hacía el diagrama de presiones. Se pueden tener varios perfiles abiertos para compararlos; la revisión reemplaza a la anterior; pedir turnos con la ventana ya abierta la trae al frente.
- **Turnos.** «Aceptar» sigue el reparto como antes. Si la red se editó con la ventana abierta, el reparto se aplica a la red de ese momento y se avisa.
- **Ayuda «?»** en la esquina de las pestañas del panel: qué se hace en la etapa abierta, los pasos y sus herramientas con su atajo. La ventana no bloquea y cambia de texto al cambiar de pestaña.
- **Lector de pantalla.** Las pestañas sin texto conservan su nombre accesible («4. Cálculo: …»), los botones de etapa de la barra se anuncian con su etapa y cada tarjeta de resultados se lee entera («Presión mínima: 12.0 m, en E1633»). Una prueba exige nombre o tooltip a todo botón sin texto del panel y de la barra.
- Al descargar o recargar el plugin se cierran estas ventanas.

## 0.85.2

- **Pestaña Estado:** el siguiente paso va debajo de la lista del estado del proyecto, como cierre de lo que falta.

## 0.85.1

- **Pestaña Estado.** El siguiente paso y la lista del estado del proyecto dejan la cabecera del panel y van en su propia pestaña, la primera, como Agronomía y las demás. Las pestañas de etapa ganan unos 120 px de alto y el panel se abre en Estado.

## 0.85.0

Fase 3 de la reorganización de la interfaz: un solo panel con pestañas por etapa.

- **Seis pestañas**, en el orden de la barra y del menú: Agronomía, Trazado, Elementos, Cálculo, Verificación y Salidas. Los paneles *AGROFT Resultados* y *Presentación de la red* desaparecen como paneles aparte: sus páginas están en Cálculo (Resumen, Emisores, Tramos, Subunidades, Turnos, Bomba, con el motor EPANET arriba), Verificación (Válvulas, Verificaciones) y Salidas (Presentación, Costos, Informes).
- **Pestañas compactas:** solo la pestaña abierta lleva su nombre; las demás, su icono (el de la barra) y el nombre en el tooltip. Así las seis caben en un panel lateral.
- **Arriba, el siguiente paso**, siempre a la vista; la lista del estado del proyecto se despliega con «▸ Estado del proyecto» y se recuerda.
- **Mensajes al pie**, en una franja que se abre y se cierra («▸ Mensajes (n)» con los no leídos), en vez de una columna al costado que estrechaba el panel.
- **La herramienta activa** enseña sus opciones en Trazado (subunidad, lateral, portalateral, tubería, fundo) o en Elementos (bomba, emisor suelto), y el panel salta a esa pestaña. Sin herramienta, Trazado tiene el MDE y los parámetros del proyecto, y Elementos accesos a bomba, reservorio, tanque, válvula, predimensionar e insertar bomba.
- **Agronomía** resume el diseño agronómico aceptado (ETc, necesidades, CU y K, lámina, tiempo de riego, turnos) y lo abre con un botón.
- **Al calcular o pedir un informe** el panel salta a la pestaña y la página donde va (Bomba tras la ADT, Verificaciones tras el ariete, Informes tras el metrado). La revisión de fundos y subunidades va ahora a Verificaciones.
- **Informes sin la rejilla de botones** que repetía el menú (metrado, memoria, plano, exportar…): quedan las etiquetas del plano y el último informe.
- **Presentación** sigue igual por dentro; su botón «Cerrar» pasa a «Quitar capas», porque la página ya no se cierra.
- «Panel de resultados» pasa a llamarse «Resultados del cálculo» (Ctrl+F9): abre el panel en Cálculo ▸ Resumen, y lo oculta si ya estaba ahí.

## 0.84.1

- **Barra solo con iconos desplegables**, como QGISRed: con los nombres medía unos 950 px y en una pantalla normal Salidas, Proyecto y Buscar quedaban tras «»». Ahora mide unos 540 px. El nombre de cada etapa sale en el tooltip, con su atajo.
- **Cálculo, Verificación, Salidas y Proyecto** llevan el icono de su etapa y el clic abre el menú. **Agronomía, Trazado y Elementos** siguen repitiendo con el clic la última acción elegida (el icono la muestra) y abren el menú con la flecha.
- Los nombres siguen disponibles en *Proyecto ▸ Nombres de las etapas en la barra*, ahora desactivados por omisión.

## 0.84.0

Fase 2 de la reorganización de la interfaz: la barra por etapas.

- **Un botón por etapa**, en el orden del curso: Agronomía, Trazado, Elementos, Cálculo, Verificación, Salidas y Proyecto. Su menú es el mismo submenú del menú principal, así que cada herramienta sigue en un solo lugar. Desaparecen los menús Edición y Análisis de la barra: sus herramientas están en Trazado, Verificación y Salidas.
- **El clic repite la última acción** elegida en la etapa, y el icono la muestra (al empezar: subunidad, bomba, calcular con EPANET, perfil de la conducción, presentación). Si es una herramienta del mapa, el botón queda hundido mientras está activa. El nombre del botón no cambia.
- **Sueltos**, junto a Trazado: lateral, portalateral y tubería. Al final, **Buscar**, que abre el buscador de QGIS con «ag ».
- **Alt+1 … Alt+7** abren ahora el menú bajo su botón (si la barra está oculta, donde está el ratón).
- **Barra más corta:** *Proyecto ▸ Nombres de las etapas en la barra* deja solo los iconos; se recuerda entre sesiones.
- Los avisos que citaban «Calcular ▸» o «Fundo y subunidades de riego ▸» nombran ahora la etapa («Cálculo ▸ Turnos de riego», «Trazado ▸ Dibujar fundo»). La guía de uso describe la barra, el buscador, los atajos y lo que hay en cada etapa.

## 0.83.0

Fase 1 de la reorganización de la interfaz: menús por etapa, buscador y atajos. La barra de herramientas y los paneles no cambian todavía.

- **Menú por etapas.** El menú «AGROFT Hidráulica» era una lista de 78 entradas. Ahora tiene un submenú por etapa del diseño, en el orden del curso: 1. Agronomía, 2. Trazado, 3. Elementos y diámetros, 4. Cálculo, 5. Verificación, 6. Salidas, y Proyecto al final. Cada herramienta está en una sola etapa (costos y optimizar en Salidas; verificar la red abre Cálculo).
- **Buscador.** Las herramientas salen en el buscador de QGIS (Ctrl+K): «ag perfil», «ag ariete» o solo «turnos», sin importar las tildes. Cada resultado dice su etapa y su atajo; Enter la ejecuta. «Buscar una herramienta…», primera entrada del menú, abre el buscador con «ag ».
- **Atajos**, registrados en Configuración ▸ Atajos de teclado (se pueden cambiar allí) y elegidos entre los libres de QGIS 4.2:

  | Atajo | Acción |
  | --- | --- |
  | Alt+1 … Alt+6, Alt+7 | Menú de la etapa (o de Proyecto) donde está el ratón |
  | Alt+0 | Panel de AGROFT Hidráulica |
  | Ctrl+Alt+S / L / K / J | Dibujar subunidad, lateral, portalateral, tubería |
  | Shift+F9 | Verificar red |
  | F9 | Calcular con EPANET |
  | Ctrl+F9 | Panel de resultados |
  | F8 | Perfil de la conducción (ruta crítica) |

  F5 (Actualizar) y Ctrl+Shift+A (Medir áreas) son de QGIS, por eso no se usan. El atajo sale también en el tooltip de cada botón.

## 0.82.42

Mejoras.

- **ADT en el formato del curso.** La misma ADT ordenada como en la hoja de cálculo: presión de trabajo (ajuste aguas abajo de la válvula = emisor + lateral + portalateral + desnivel válvula→emisor), arco de riego, matriz por fricción, matriz por accesorios, cabezal, desnivel de la válvula sobre el agua y margen. Va al final del informe de la ADT y en la pestaña Bomba, con el desplegable «Desglose». En la uva: 14.03 + 1.50 + 16.46 + 1.65 + 9.00 + 16.72 + 2.97 = 62.34 m, la misma ADT que el desglose del plugin y que la hoja de cálculo (62.35 m).
- **Pestaña Válvulas** en el panel Resultados: cada válvula de subunidad con la presión de su turno aguas arriba (lo que llega de la matriz) y aguas abajo (el ajuste), la pérdida propia del arco, lo que quita la reguladora y el giro de la bomba en ese turno (con variador, menor que 1). Doble clic la busca en el mapa.
- **Pérdidas locales en laterales.** En Parámetros, «En los laterales» admite un porcentaje propio (por omisión, «igual que el resto»). En un lateral los accesorios son las inserciones de los emisores; 0 % si esa pérdida ya va en otra parte. Lo usan EPANET (longitud equivalente), el solver interno, el lavado y la memoria.
- **Niples.** Los tramos de conducción de 1 m o menos no se marcan por velocidad alta ni cuentan para la velocidad máxima de los turnos y del resumen: su pérdida es despreciable (en la uva, Q-Q1 y M-M2 a 2.7 m/s).
- **Diseño agronómico, convenio «CU × (1 − K)».** Nb = Nn / (CU · (1 − K)), K = máx(1 − Ea; LR) (Keller y Bliesner; Monge Redondo): el lavado aprovecha la percolación en vez de sumarse. Los otros dos convenios siguen como estaban.
- **Panel Presentación:** botón «Guardar imagen del mapa…», a doble resolución, con los rótulos.
- **Cálculo por turnos más rápido.** La red de cada turno se copia sin `deepcopy` (de 2.4 s a 0.17 s por turno), las capas de cada turno se copian por índice de campo, el largo máximo del lateral se reutiliza entre subunidades iguales y los resultados guardados se escriben en columnas (720 kB en vez de 2.1 MB). En la uva, el cálculo de los cuatro turnos tarda unos 35 s; con solo las dos primeras medidas tardaba 44 s.
## 0.82.41

Correcciones de errores.

- **Los resultados por turno sobreviven a cerrar QGIS.** Al calcular por turnos se escriben en un archivo al lado del GeoPackage (`<gpkg>_turnos.json`). Al abrir el proyecto, o al recargar el plugin, se reponen sin calcular si la red y el reparto son los mismos (se comparan topología, longitudes, diámetros, cotas, curva de la bomba, emisores y parámetros de pérdida): vuelven las capas de cada turno, el resumen, la ADT, la pestaña Bomba y el estado «Cálculo hidráulico» del panel Diseño. Si la red cambió, se avisa y se pide recalcular.
- **Capas de turno vacías.** El grupo «Turnos de riego» son capas en memoria: el proyecto las guardaba y volvían sin elementos. Ahora se rehacen con los resultados guardados o, si no los hay, se quita el grupo y se avisa. Lo mismo con el grupo «Presentación».
- **Caudal del resumen.** Con turnos, la tarjeta decía «Caudal total 244.6 L/s» (la suma de los cuatro turnos). Ahora dice «Caudal del turno 61.2 L/s», con el turno y, aparte, lo que pediría todo abierto.
- **ADT con el cálculo por turnos.** La pestaña Bomba quedaba en «Sin ADT todavía» hasta pedir «Calcular ADT». Ahora se calcula sola al terminar el cálculo por turnos.
- **Panel Presentación.** Se pone al día solo al terminar un cálculo o al reponer los turnos guardados.
- **Diseño agronómico.**
  - Al abrir la ventana sin clima salía en rojo «La ETo tiene que ser positiva». Ahora pide los datos que faltan, sin error.
  - La CE del agua y del extracto admiten tres decimales (0.672 dS/m se guardaba como 0.67).
  - El intervalo máximo entre riegos en riego localizado usa la lámina fácilmente aprovechable del suelo mojado (LFA × P). Antes tomaba todo el suelo: en la uva daba 8.2 días en vez de 2.8.
- Limpieza: fuera los archivos de respaldo (`.bak`) y algunas importaciones y variables sin uso.
## 0.82.40

- **Panel «Presentación de la red».** Nueva acción en el menú Análisis y botón en el panel Resultados. Dos modos, y cada cambio se aplica al momento:
  - **Red matriz, con rótulos:** solo la conducción (matriz, secundaria, impulsión y bomba), sin laterales ni portalaterales. El desplegable de turno deja ver solo los tramos por los que pasa agua en ese turno; con «Todos», los rótulos dan el máximo de los turnos (y la menor presión en los nudos). Rótulo a elegir en las tuberías (velocidad, caudal, pérdida por km, pérdida del tramo, diámetro, longitud o nombre) y en los nudos (presión, cota, carga o nombre), con o sin unidad. El grosor de la línea va con el diámetro.
  - **Turnos de riego por color:** subunidades, portalaterales y laterales con el color de su turno, y la matriz en gris sin rótulos (se puede apagar). Con un turno elegido se ve solo ese turno, y la matriz que lo alimenta en un tono oscuro de su color. Opción de rotular cada subunidad con su turno («S24  T3»).
- Los turnos de cada tramo de la matriz salen de la topología (el camino de la fuente a la válvula de cada subunidad), así que el filtro funciona sin calcular. Sin cálculo, el caudal y la velocidad se sacan de la demanda de las subunidades (red ramificada); presión, carga y pérdidas salen del cálculo por turnos («Calcular turnos» en el mismo panel).
- Las capas son de memoria, en el grupo «Presentación»: no tocan `red_tramos` ni `red_nodos`. La opción «Ocultar las demás capas» apaga mientras tanto la red, las subunidades y los grupos de resultados, turnos y plano, y «Cerrar» los deja como estaban.
## 0.82.36

- **Velocidad heredada al cambiar de bomba.** Si la bomba dibujada va con la velocidad bajada (`vel_bomba` < 1) y así no llega a la ADT pero a plena velocidad sí, la ADT lo avisa en rojo y dice qué hacer. Pasaba al cambiar de bomba sin tocar el giro: en la uva, la curva anterior iba al 90 % y con la F 100/250B a ese giro los goteros bajaban a 5 m (mínimo 7.65), así que las subunidades no cumplían; a plena velocidad cumplen todas.

## 0.82.35

- **Un solo factor de Christiansen.** Con Darcy-Weisbach, el predimensionado de laterales (verificación y largo máximo) y la pérdida rápida con salidas múltiples usaban la fórmula cerrada de Christiansen con m = 2, mientras que el lateral equivalente de la red suma la pérdida tramo a tramo con el factor de fricción de cada trozo. Ahora los tres usan el mismo cálculo tramo a tramo (`factor_christiansen_metodo`); con Hazen-Williams sigue la fórmula cerrada con m = 1.852, que es exacta. Los largos máximos de lateral bajan alrededor de un 3 % (del lado seguro): un Hydro PC 2.2 L/h de 20 mm a 1 m pasa de 444 a 430 m (la ficha de Rivulis da 492 m).

## 0.82.34

- **Plano de obra.** «Plano del proyecto…» rotula la red como un plano de obra:
  - **tuberías** (conducción, matriz, secundaria y portalaterales): diámetro en mm/clase-longitud, «110/5-151m», sin la unidad del diámetro (el exterior: el PVC de 4" sale como 110), paralelo a la tubería; el de un portalateral, del lado de su subunidad. Un rótulo por tramo: la tubería se corta en cada ramal (válvula, derivación o cambio de diámetro), no en cada lateral; un tramo tan corto que su rótulo no cabe suma su largo al tramo vecino del mismo diámetro;
  - **válvulas**: en un triángulo, la presión aguas abajo de la válvula (la de entrada a la subunidad, del turno en que riega), y encima el número «V-1» en rojo. El triángulo va siempre en la esquina inferior derecha de la subunidad, igual en todas, venga el agua por donde venga: 10.75 mm de papel hacia la izquierda por el lado de abajo y 10 mm hacia dentro. Se coloca antes que los rótulos de tuberías, que son los que se corren para no montarse con él;
  - **subunidades**, en su centro: el turno en un rectángulo («T-I»), el área («1.5 has»), el caudal en un círculo («7.64 l/s») y el número de laterales;
  - **laterales**: con una flecha que señala uno de ellos, el emisor, diámetro/clase/caudal del emisor (L/h)/separación y el largo («Rivulis Hydro PC 1.6 L/h · 16/35/1.6/0.50 M · 100 M»). En los laterales agrupados (un nudo por lateral que representa n goteros) se da el caudal y la separación de cada gotero.
- **Sin montarse.** Cada rótulo se coloca probando varias posiciones y se queda con la que menos se monta con lo ya puesto y menos tuberías cruza, sin salirse de su subunidad. Los rótulos quedan en las capas «Plano · rótulos» y «Plano · flechas» (tablas `plano_rotulos` y `plano_guias` del GeoPackage): se pueden mover a mano antes de imprimir; al volver a armar el plano se rehacen.
- **Hoja automática.** El papel por omisión es «Automático»: la hoja más chica (A4 a A0) en la que cabe la red y la subunidad típica mide al menos 45 mm, para que su bloque de rótulos quepa dentro. Los textos tienen tamaño fijo en el papel (1.9 a 2.8 mm), así que se leen impresos a cualquier escala. Ejemplos: pastos 1.7 ha en A4 a 1:1250; uva 48 ha en A2 a 1:2500.
- **Detalle de los laterales:** siempre a la izquierda del bloque del centro de la subunidad y cerca de él (a un tercio del camino hacia el borde), con el texto a la izquierda de su lateral; la flecha va sobre el lateral señalado, paralela a él, con la punta hacia su final.
- **Grosor y color por diámetro:** cada diámetro de tubería (material, clase y nominal) lleva un color propio y un grosor en proporción a su diámetro interior, de 1.2 mm el mayor a 0.35 mm el menor, y una línea en la leyenda («Ø 4" PVC C-5»). Los laterales van finos (0.13 mm) en verde suave; no se dibujan los emisores ni las uniones. La leyenda muestra solo lo que hay en el mapa, con letra de 8 pt. Todo esto se aplica solo al mapa y a la leyenda de la composición: las capas de trabajo conservan su estilo.
- **Rótulos centrados en su punto:** los rótulos girados (el detalle de los laterales, las tuberías) se centran en su punto con posición y alineación definidas por datos; antes QGIS los giraba desde otra esquina y un texto largo quedaba corrido a lo largo.
- **Límite de las subunidades** en el plano: línea fina (0.25 mm), discontinua y en verde grisáceo suave.
- Las capas «Plano · rótulos» y «Plano · flechas» van en el grupo «Plano de obra».
- El mapa del plano muestra solo la red, las subunidades, el fundo y los rótulos (sin la foto ni las capas de resultados), y el cuadro de tuberías lleva la clave de los rótulos.

## 0.82.33

- **Radio de mojado.** Nueva acción en el menú Análisis y botón en el panel Resultados: muestra u oculta, alrededor de cada aspersor o microaspersor, el círculo que moja según el radio del catálogo de emisores (a la presión nominal, sin viento), semitransparente para que el solape se vea más oscuro y los rincones secos queden a la vista. Es la misma capa de nodos filtrada a los emisores con un símbolo generado, así que se guarda con el proyecto, sigue a la red cuando se redibuja y borrarla no toca ningún dato. Los goteros, sin radio, no se dibujan. Si se cambia un radio en el catálogo, se ve al volver a pedirla.

## 0.82.32

- **Motobombas.** Nuevo catálogo de bombas movidas por motor de combustión, para parcelas sin red eléctrica. Trae la Honda MAPH-13/3G de alta presión (motor GX390 de 13 HP a 3600 rpm, bocas de 3", 3.7 L/h de gasolina), con la curva leída del gráfico de la ficha de Coronel Import (±1 m); los extremos coinciden con la tabla: 69 m de descarga máxima y 58 m³/h. Aparece en el catálogo de bombas, en «Bombas que sirven» de la ADT y en «Elegir e insertar bomba».
- **Selección con el acelerador.** Una motobomba no se descarta porque a plena marcha sobre: se evalúa al giro con el que el turno más exigente recibe justo su caudal (nunca menos del 70 por ciento) y se dice a cuántas rpm ponerla. La ventana de insertar trae la columna «Giro», y la bomba se inserta con ese giro en `vel_bomba`, así que EPANET calcula ya con el acelerador ajustado.
- **Carga del motor.** Como la ficha de una motobomba no trae el rendimiento, se compara la potencia hidráulica del punto con la del motor: por encima de la mitad se avisa de que irá a plena carga o no llegará. En el proyecto de pastos con 3 turnos salía 55 por ciento (aviso); con 4 turnos, 41 por ciento al 91 por ciento de giro.
- La MCMH-13/2G multietapa de la misma casa no se incluye: su gráfico tiene el eje de alturas mal rotulado y no coincide con la tabla.

## 0.82.31

- **Diseño automático y «Diseñar subunidades» en aspersión.** El lateral se limitaba siempre a la manguera de goteo (DI hasta 17.6 mm) cuando no se elegía un diámetro: con aspersores de 1 m³/h no cabía y salían subunidades partidas. Con emisores de tipo aspersor ya no hay tope y el lateral se dimensiona por la tolerancia (PE 40 mm en el proyecto de pastos).

## 0.82.30

- **Aspersores sobre estaca.** En el catálogo de emisores, cada modelo puede llevar su montaje: altura de la boquilla sobre el lateral y el microtubo que los une (largo, diámetro interior y K de los conectores). Las presiones del emisor siguen siendo las de la boquilla, como en la ficha; para el cálculo el plugin usa el mismo emisor visto desde el lateral: presión nominal, mínima y máxima subidas con la altura y la pérdida del microtubo (Darcy-Weisbach, PE liso) a ese caudal, y q = k·H^x reajustado a la presión del lateral. Así el cálculo, la variación admisible de la subunidad, la ADT y el dimensionado de laterales y portalaterales cuentan la estaca sin tocar nada más. Ejemplo: VYR-802 AG con boquilla de 4 mm a 3 bar (1030 L/h) sobre estaca de 1.3 m con 1.5 m de microtubo de 13 mm: 2.43 m más en el lateral (33.0 m en vez de 30.6). La ventana del catálogo muestra la cuenta y la memoria de cálculo la explica.
- **Diseño agronómico en aspersión.** Se elige el aspersor del catálogo, que pone su caudal y su diámetro mojado; se da el viento medio y, si el marco pasa de la separación máxima (60 % del diámetro mojado hasta 2 m/s de viento, 50 % hasta 4 m/s y 40 % con más), sale un aviso. El tiempo de cambio de postura explica que en un sistema fijo va en 0.

## 0.82.29

- **Exportar a AutoCAD (.dxf).** Nueva acción en el menú Análisis y en el panel Resultados. Abre una ventana con una casilla por cada cosa y escribe un DXF (AutoCAD R12, lo abren AutoCAD, BricsCAD, ZWCAD, LibreCAD y QCAD) con las coordenadas del proyecto, en metros, y una capa por cosa:
  - tuberías por tipo (`RIEGO_CONDUCCION`, `RIEGO_MATRIZ`, `RIEGO_SECUNDARIA`, `RIEGO_PORTALATERAL`, `RIEGO_LATERAL`) siguiendo su traza, con el diámetro y la clase rotulados a lo largo (`RIEGO_TXT_DIAMETROS`; en los laterales, solo si se pide);
  - válvulas, bomba, cabezal y fuente como bloques (`VALVULA`, `BOMBA`, `CABEZAL`, `FUENTE`) girados con la tubería, con su nombre (S17-V17);
  - subunidades en una capa por turno (`RIEGO_SUBUNIDADES_T1`…), cada turno de un color, con su nombre y su turno; el turno sale de las válvulas que riegan en cada uno, o del campo `turno` de la capa;
  - emisores (bloque `EMISOR`) y curvas de nivel cada metro, con las maestras cada 5 m rotuladas (del MDE o de las cotas de los nudos, dentro de las subunidades).
  
  Se puede exportar toda la red, solo un turno o solo lo seleccionado en el mapa (tramos, nudos y subunidades), y elegir la altura del texto y el tamaño de los símbolos (se proponen según el tamaño de la red). El archivo se propone junto al proyecto, con su nombre.

## 0.82.28

- **Subunidad (tema Presentación): presión en las esquinas y válvula.** Además de Ho, se rotula la presión en las demás esquinas de la superficie (final del primer lateral, entrada y final del último), salvo que ya haya un rótulo cerca, como cuando hmín o Hmáx caen en una de ellas. Al comienzo del portalateral se dibuja el símbolo de la válvula de la subunidad.

## 0.82.27

- **Red matriz: sin rótulos de carga repetidos.** Cuando dos válvulas salen del mismo nudo (V25 y V26, V27 y V29 en el turno 4 de la uva) o una válvula queda junto a la derivación que la alimenta con la misma carga (V28, V30, V32), se pone un solo rótulo. Las válvulas conservan cada una su número abajo.

## 0.82.26

- **Red matriz: curvas de nivel más limpias.** La cota de cada curva maestra va girada en la dirección de la curva y sin fondo blanco; la curva se interrumpe donde va el número. Con una malla de colores, las curvas y sus cotas van en blanco; con el verde sombreado y en el plano, en marrón. Los nombres de las subunidades del turno van en azul, con un halo blanco fino para que se lean sobre cualquier color.

## 0.82.25

- **Red matriz: malla de colores de la topografía.** Junto a «Vista» hay un selector «Color»: «Verde sombreado» (como hasta ahora) o una malla pintada con una rampa degradada según la cota del terreno, con las mismas rampas que la superficie de presiones de la subunidad (Viridis, Rojo a azul, Magma, Azules, Terreno). La rampa va de la cota más baja a la más alta de las subunidades del turno, lleva algo de sombra para que se lea el relieve y se explica con una barra de cotas (m s. n. m.) bajo la leyenda. Funciona en «Terreno 3D» y también en «Plano». Necesita el terreno (MDE o cotas de los nudos). Las rampas pasaron a `gui/lienzo.py`, compartidas por las dos pestañas.

## 0.82.24

- **Red matriz: título en dos líneas.** «Línea de cargas de la red matriz» arriba y «Turno T3, 220.2 m³/h» debajo; el dibujo empieza más abajo para que la caja de la ADT no se monte sobre el título.

## 0.82.23

- **Red matriz: cotas con un decimal.** Las cotas del terreno en la matriz (vista Terreno 3D) se rotulan con un decimal (407.0 en vez de 407.04).

## 0.82.22

- **Red matriz: símbolo de cota y menos rótulos.** Las cotas del terreno en la matriz fuera de las subunidades (vista Terreno 3D) llevan el símbolo de cota de los planos: triángulo invertido con la punta en el punto, raya encima y el valor sobre la raya; la leyenda lo incluye como «Cota del terreno». Se quitó la marca del nivel del agua de la fuente. Las curvas de nivel solo se rotulan en las maestras, cada 5 m, en las dos vistas.

## 0.82.21

- **Red matriz sobre el terreno en 3D.** Junto al turno hay un selector «Vista»: «Plano» (como hasta ahora) o «Terreno 3D». En 3D las subunidades del turno se dibujan sobre el relieve, tomado del MDE elegido en el panel o, sin él, de las cotas de los nudos, suavizado (filtro 1-2-1 de dos pasadas) y sombreado con luz del noroeste. La matriz, las válvulas y las curvas de nivel van apoyadas en el terreno; la presión es la línea punteada del suelo a la línea de cargas, a la misma escala vertical. En la matriz que pasa fuera de las subunidades se rotulan las cotas del terreno (m s. n. m.) y al pie de la ADT se marca el nivel del agua de la fuente. La vista elegida se recuerda y también la toma «Guardar imagen…».
- **Cotas de las curvas de nivel.** En las dos vistas cada curva lleva su cota (las maestras, en negrita), sin pisarse entre ellas.
- El dibujo de la pestaña se guarda en memoria y solo se rehace al cambiar de turno, de vista o de tamaño.

## 0.82.20

- **Red matriz: solo lo que trabaja en el turno.** Ya no se dibuja la matriz que no lleva agua en ese turno (antes en gris) ni la barra azul de lo que deja cada reductora; la leyenda pierde «Sin caudal» y «Reductora». El encuadre se ajusta a la tubería en servicio y a las subunidades del turno.

## 0.82.19

- **Red matriz: carga, solo el turno y leyenda completa.** Los rótulos vuelven a dar la carga sobre el agua de la fuente: sobre cada válvula la que le llega, y en las esquinas de la línea la de ese nudo. Se dibujan solo las subunidades del turno, con las curvas de nivel recortadas a ellas (si ninguna se reconoce, todas en gris). La leyenda incluye la línea roja punteada: la presión, del terreno a la línea de cargas.

## 0.82.18

- **Red matriz: rótulos más simples.** Las presiones van sin la «P» delante («46.0 m»). En las esquinas, arriba la carga sobre el agua de la fuente y debajo la presión en metros. Donde empieza la matriz, a la salida del cabezal, solo la carga, como en la 0.82.16.

## 0.82.17

- **Pestaña «Red matriz», más limpia.** Las válvulas se dibujan con su símbolo (dos triángulos con el vástago) en lugar de una X, con su número debajo («V05»). Sobre cada válvula, en la línea de cargas, va solo la presión aguas arriba («P 46.0 m»). En las esquinas de la línea (derivaciones y quiebres de más de 25°) se rotulan la carga sobre el agua y la presión. La leyenda va con textos cortos (ADT, Línea de cargas, Terreno, Matriz, Sin caudal, Reductora, Válvula, Subunidad, Curvas de nivel) y se quitó la escala vertical, que el dibujo ganó de ancho.

## 0.82.16

- **Línea de cargas de la red matriz.** La ventana «Diagrama de presiones» tiene una cuarta pestaña, «Red matriz», después de «Subunidad». Dibuja en perspectiva el campo (las subunidades, en verde las que riegan en el turno; las curvas de nivel cada metro, con las maestras cada 5 m rotuladas; la matriz, en azul la que lleva agua y en gris la parada) y, sobre él, la línea de cargas medida desde el nivel del agua en la fuente: en el cabezal la ADT de la bomba y lo que se pierde en el filtrado, y desde ahí va bajando hasta cada válvula, donde se rotula lo que llega y lo que deja la reductora («S17-V17 49.0 → 24.3»). En cada nudo se ve el terreno sobre el agua (barra marrón) y la presión es lo que queda entre el terreno y la línea. Un recuadro da la composición de la ADT (desnivel, presión del emisor, cabezal, matriz, válvula, dentro de la subunidad y margen) que suma lo que pide la bomba. Con turnos se elige el turno (★ el crítico, el de la ADT de diseño); sin turnos, la red calculada. Las curvas salen del MDE elegido en el panel o, sin él, de las cotas de los nudos, y solo dentro de las subunidades. «Copiar datos» y «Guardar imagen…» toman esta pestaña también.

## 0.82.15

- **Nombres de subunidad en la tabla de turnos.** Cuando el proyecto no tiene polígonos de subunidad (las subunidades salen de las válvulas), la columna «Subunidades» de la pestaña Turnos y el cronograma mostraban el id interno del nodo de cabecera, «SU-N2399». Ahora muestran el nombre de subunidad y válvula, «S21-V41», como el resto del plugin. La selección en el mapa sigue funcionando por id.

## 0.82.14

- **Turnos con una matriz que sigue más allá de la última subunidad.** Al calcular un turno se quitan las subunidades que no riegan y la tubería que solo las sirve. La punta de una matriz sin nada delante (el final de la línea de 593 m en el proyecto de 50 ha) no tiene subunidad propia: cuando la última válvula no regaba, el nodo de esa válvula se iba con ella y la punta quedaba suelta, y el cálculo paraba con «4 de 437 nodos no están conectados a la fuente» en todos los turnos. Ahora esa punta, que no lleva agua, se quita también. Un emisor suelto sigue dando error, como debe.

## 0.82.13

- **«V máx» de la tabla de turnos, solo en tuberías.** Las válvulas y las bombas ya no entran: la velocidad en el cuerpo de una reductora de 2" con 7.64 L/s (3.9 m/s) salía igual en todos los turnos y tapaba la de las tuberías, que es la que hay que revisar. La pérdida de la válvula sigue contando como siempre.

## 0.82.12

- **Margen de seguridad de la ADT en porcentaje.** Parámetros del proyecto → Bombeo y ADT: al lado del valor se elige «% de la ADT» o «metros». En porcentaje se aplica sobre la ADT calculada (ADT = suma de componentes × 1.05 con 5 %), como en los libros de cálculo; en metros se suma como antes. Un proyecto nuevo empieza con 5 %; los guardados antes de esta versión siguen con su margen en metros hasta que se cambie. La memoria de cálculo dice cuál se usó.

## 0.82.11

- **ADT con reductoras: manda el emisor que más le pide a la bomba.** Con una reductora por subunidad ajustada a su necesidad, todos los emisores quedan en su presión de diseño y el «de menor margen» salía casi al azar: la ADT de cada turno seguía la ruta a ese emisor y no a la subunidad que de verdad manda. Ahora el punto crítico es el consumo con mayor cota + presión requerida + pérdida dentro del lateral + pérdidas desde la fuente. Sin reductoras es el mismo de antes (el de menor margen).
- **De la reductora cuenta su pérdida propia:** la de su curva de pérdida a su caudal (2.85 m en una Bermad de 2" con Kv 52 a 7.64 L/s). Antes se descontaba entera, también lo que pierde el cuerpo de la válvula abierta, que la bomba sí tiene que vencer.
- En el proyecto de uva de 48 ha la ADT por turno pasa de 50.3, 37.5, 56.2 y 32.5 m a 61.1, 61.8, 63.8 y 40.7 m, con S04, S16, S24 y S31 como subunidades que mandan, igual que en la hoja de cálculo.

## 0.82.10

- **Consignas de las reductoras sin redondear.** La presión de ajuste es la que necesita la subunidad (más 0.5 m solo si el emisor no compensa), al centímetro hacia arriba; antes se redondeaba al medio metro y quedaba hasta 0.5 m por encima. Vale para «Reguladoras», el reajuste automático tras calcular y el diálogo de válvulas.
- El reajuste automático cambia una consigna si se mueve 5 cm o más (antes, 25 cm).

## 0.82.9

- **Presión de diseño del emisor escrita en el nodo.** La revisión de subunidades (y con ella el reajuste de las consignas de las reductoras) usa la presión de diseño del campo `p_req` del emisor cuando el proyectista puso otra que la nominal, igual que ya lo hacía la ADT. Antes la limitaba a la nominal de la ficha: un Rivulis Hydro PC que regula desde 7.65 m, diseñado a 12 m, quedaba en 10.2 m (1 bar). Sin `p_req` escrita, todo sigue igual: mínimo de compensación más el margen, sin pasar de la nominal.

## 0.82.8

- **Leyenda de diámetros corta:** «Ø90/5-80m», es decir diámetro, clase (sin la «C-») y largo del tramo; el largo va sin decimales si es entero.
- **hm en la gráfica:** la presión media de todos los goteros se marca en rojo sobre la superficie, en el gotero más cercano a ella, con su vertical punteada debajo como hmín y Hmáx. Sale del texto de abajo a la derecha, donde queda el caudal.

## 0.82.7

- **La tubería se corta en el rótulo:** el nombre de cada tramo del portalateral (Ø90, Ø75…) ya no lleva fondo; la línea se interrumpe justo alrededor del texto, como las curvas de nivel en sus cotas.

## 0.82.6

- **El diámetro va sobre la tubería:** el rótulo de cada tramo del portalateral (Ø90, Ø75…) se escribe encima de la línea, cortándola como las cotas cortan las curvas de nivel, con el texto del color de su tramo. Si un tramo es más corto que su rótulo, no se pone.
- La leyenda de diámetros tiene la línea más corta para que el texto no se corte en ventanas angostas.

## 0.82.5

- **Superficie translúcida** en el tema Presentación: se pinta en una capa aparte y se pone encima con un 82 por ciento de opacidad, así se ven el suelo y las curvas por debajo sin que se marquen los bordes de las celdas.
- Las verticales punteadas de **hmín y Hmáx van debajo de la superficie**; las de Ho y hol, que están al frente, siguen encima.
- Los diámetros a lo largo del portalateral (Ø90) tienen el **tamaño de las cotas de las curvas de nivel, en negrita**.

## 0.82.4

- **Rótulo corto del diámetro.** En el diagrama de presiones el DN se escribe Ø110, Ø90, Ø75, Ø63 (a lo largo de la tubería, en los tramos del lateral y del portalateral y en el texto); la leyenda de la subunidad dice «Portalateral Ø90 mm».

## 0.82.3

- **Diámetros en mm en el diagrama de presiones.** Las tuberías que el catálogo da en pulgadas (PVC 4", 3", 2 1/2", 2") se muestran con su DN, el diámetro exterior: DN 110 mm, DN 90 mm, DN 75 mm, DN 63 mm, como en los planos. Vale para las tres pestañas (los tramos del lateral y del portalateral, el nombre a lo largo de la tubería y la leyenda de la subunidad) y para el texto de abajo. Las que ya van en mm (PE 16 mm) no cambian, y el catálogo sigue igual.

## 0.82.2

- **Diagrama de presiones, tema Presentación:** el diámetro de cada tramo del portalateral se escribe en paralelo a la tubería, del lado de afuera; donde cambia queda solo el círculo, sin la caja con la hilera.
- Los rótulos Ho, hmín, Hmáx y hol son más chicos y más pegados a su punto, y el dibujo usa más espacio de la ventana.

## 0.82.1

- **QGIS no se cierra al pintar el diagrama.** El lienzo del lateral, del portalateral y de la subunidad no pinta si su ventana se está cerrando o el pintor no pudo empezar: pintar sin dispositivo daba un *access violation* en `_malla` y cerraba QGIS.
- Las pruebas de ventanas del diagrama se saltan dentro de un QGIS abierto (solo corren en pantalla falsa).

## 0.82.0

- **Diagrama de presiones, pestaña Subunidad: tema «Presentación (limpio)»**, el que se abre por omisión. La superficie de presiones lisa con la rampa Viridis (sin malla), el suelo con las curvas de nivel y su cota, el portalateral al frente con el grosor y el color de cada diámetro y el punto donde cambia, el lateral medio en naranja y solo cuatro rótulos en caja: Ho, hmín, Hmáx y hol. A la derecha, los diámetros, la barra de colores de la presión en el gotero y, abajo, hm y el caudal. Los temas anteriores (Líneas y las mallas) siguen en la lista. La rampa Viridis tiene más paradas.
- **Nombres como en el proyecto:** las subunidades se muestran como «S24-V24» (subunidad y válvula que la alimenta) en el diagrama de presiones y en la tabla de subunidades. El identificador interno no cambia.
- **Cálculo hidráulico más rápido:** el calderín antiariete ya no busca una tobera diferencial cuando la conducción trabaja por encima de su clase en marcha (no hay tobera que lo arregle), y la oscilación se corta cuando la columna se queda quieta. En un proyecto de 48 ha bajó de unos 3 minutos a unos 36 s con los mismos resultados.

## 0.81.0

- **Parámetros del proyecto, reordenados.** La sección *Cálculo* (catorce controles mezclados) se parte en *Modelo hidráulico* (emisor, demanda, PDA, pérdida de carga y locales), *Criterios de diseño* (velocidades, uniformidad, reparto, margen de los autocompensantes y reajuste de consignas) y la protección antiariete, que pasa con las ventosas a *Ariete y ventosas*. *Bombeo y cabezal* se separa en *Bombeo y ADT* y *Cabezal*. Las secciones siguen el orden en que se diseña, cada una lleva una línea que dice para qué sirve y se desplaza si es larga; el diálogo abre más ancho para que el cabezal quepa entero.
- **Panel Diseño:** el lateral y el portalateral separan lo que se dibuja de su tubería (*Tubería del lateral*, *Tubería del portalateral*); con el portalateral, el lateral y su tubería van plegados.
- El margen de seguridad de la ADT dice en su ayuda lo que hace. Lo que se guarda en el proyecto no cambia.
- 2180 pruebas.

## 0.80.0

- **Memoria de cálculo al día con el plugin.** Nuevas secciones: *Cabezal de riego* (pérdida por equipo limpio y sucio, costo por metro, batería de filtros de arena), *Bomba con variador de velocidad* y, en el golpe de ariete, el *transitorio simulado* (turno por turno, el peor con su envolvente y el calderín resultante). En los criterios, la presión exigida a los autocompensantes, el reajuste de consignas y la protección antiariete.
- El variador y el transitorio se borran al volver a calcular: eran de la red anterior.
- **Actualizar la memoria** (Análisis y pestaña Informes): reescribe la memoria en el archivo donde se guardó, sin preguntar. La ruta se guarda en el proyecto. Tras un cálculo nuevo, Mensajes avisa una vez y el tablero de Estado la marca como desactualizada.
- 2174 pruebas.

## 0.79.0

- **El cabezal de la red, al día con el panel.** Antes de cada cálculo se rehace la curva de la válvula del cabezal (la GPV que pone *Insertar bomba*) con los equipos del panel, sucios y con la succión, al mismo caudal de diseño. Si cambia en más de 0.3 m se escribe en la capa de tramos y se avisa con el valor de antes y el de ahora. En un caso real la red perdía 26.4 m en el cabezal y el panel 13.3 m.
- **Revisar el cabezal…** (Análisis y botón en Costos): pérdida de cada equipo limpio y sucio al caudal de diseño, kWh y costo al año de cada metro de pérdida, consejos (bomba inyectora en lugar de venturi o pérdida fija, lavar antes, poner caudal de referencia a los filtros, red desfasada) y la batería de filtros de arena por diámetro a 60 m/h como máximo, con al menos dos tanques.
- 2169 pruebas.

## 0.78.0

GOLPE DE ARIETE SIMULADO. *Análisis ▸ Golpe de ariete: simular la parada de la bomba…* y botón en Verificaciones: método de las características sobre la conducción principal (unos 200 trozos, celeridad de Korteweg, rozamiento del cálculo), con la bomba que se para en el tiempo de Mendiluce, las derivaciones como orificios, separación de columna por cavidad de vapor donde no hay protección, ventosas anti-golpe (aire a −0.5 m que luego se comprime) y calderín politrópico. Presión máxima y mínima punto a punto, dónde se separa la columna, agua que le queda al calderín. Con turnos simula cada turno y presenta el peor; con calderín, busca el más chico que, simulado, sirve en todos los turnos (no se vacía ni baja de la presión mínima del transitorio), partiendo del mayor de la columna rígida. La envolvente simulada pasa al perfil de la conducción. Verificado contra Joukowsky en una parada instantánea. ARREGLO: el predimensionado del calderín por columna rígida se caía con un número complejo cuando probaba un volumen de aire muy chico. 2161 pruebas.

## 0.77.0

VARIADOR Y OTROS FABRICANTES. *Análisis ▸ Bomba con variador de velocidad…*: energía de la bomba turno por turno a velocidad fija (lo que da su curva; lo que sobra lo quitan las reductoras) y con variador (la velocidad justa para la ADT de cada turno, leyes de semejanza, mínimo 36 Hz, 3 por ciento de pérdida del variador), con las horas de riego al año: kWh, ahorro en dinero y años de retorno si se da el costo del variador; avisa si en un turno falta bomba o si el variador llega a su mínimo. *Análisis ▸ Importar curvas de bombas (CSV)…*: curvas de cualquier fabricante (modelo, q_ls, h_m, y eficiencia, kw, marca si las hay) al catálogo del usuario, que ahora entra en la selección de bombas de la ADT y en *Elegir e insertar bomba* junto a las Pedrollo. 2151 pruebas.

## 0.76.0

CÁLCULO SOLO POR TURNOS. Con turnos repartidos o guardados, *Calcular con EPANET* y *Calcular (solver interno)* calculan solo los turnos: la red con todas las subunidades abiertas a la vez, que no se riega nunca, ya no se simula antes (su resultado se descartaba). El caudal «si regaran todas a la vez» sale de la suma de los turnos. La etiqueta dice el motor y, si los turnos usaron otro, cuál. Si los turnos fallan, se calcula la red entera como antes. MÁS RÁPIDO: cada turno copia solo la parte de la red que riega (copiar la red entera costaba 1.4 s por turno); la forma de la pérdida de los laterales equivalentes se guarda por caudal en vez de calcularse para cada uno de los 2 752 laterales; las capas de los turnos leen el GeoPackage una vez y no ocho. En el caso de 48 ha, de unos 36 s a unos 19 s con los mismos resultados. 2142 pruebas.

## 0.75.1

PERFIL DE LA CONDUCCIÓN, LECTURA. La leyenda va debajo del gráfico, en filas, y ya no tapa la línea de la clase ni las de los turnos; las etiquetas de los turnos que terminan en el mismo sitio se apilan; la del mínimo no se sale del marco. ARREGLO: la «caída de carga total» del perfil suma lo que da la bomba; con bombeo salía negativa. 2139 pruebas.

## 0.75.0

PERFIL DE LA CONDUCCIÓN. *Análisis ▸ Perfil de la conducción (ruta crítica)* y botón en el panel Resultados: de la fuente al emisor más exigente del turno crítico, con la **piezométrica de cada turno** (la crítica más gruesa, con ★), la **red parada con la bomba en cierre**, la **envolvente del golpe de ariete** por parada de bomba con la protección elegida (y raya roja donde baja del terreno), **lo que aguanta la clase** de cada tubería y las **ventosas, purgas y calderín**. Cada capa se apaga con su casilla y el eje se ajusta. El perfil de un clic lleva lo mismo con la red calculada. 2139 pruebas.

## 0.74.0

TURNOS GUARDADOS EN EL PROYECTO. El reparto en turnos se guarda en el .qgz (qué subunidad va en qué turno, la unidad y las opciones del horario: caudal, jornada, hora de inicio, tiempo de cambio, días, por fundo). Al abrir el proyecto, el primer cálculo, *Predimensionar* o el *Programa de riego* lo rehacen con las subunidades de las capas, con su horario; el campo `turno` editado a mano manda sobre lo guardado y se avisa cuántos cambiaron. El panel de estado muestra los turnos guardados. *Turnos de riego* deja los turnos vigentes para los cálculos aunque no se calcule turno por turno en el momento. 2134 pruebas.

## 0.73.0

AGRANDAR LA CONDUCCIÓN POR PRESIÓN. *Calcular ▾ Agrandar la conducción por presión…*: con la red calculada por turnos y la bomba que hay, sube el diámetro de los tramos de conducción del camino de cada subunidad que no llega a su presión (mínimo de compensación más el margen, en su turno), eligiendo cada vez el que más déficit quita por sol (o por volumen de tubería, sin precios), sin pasar de clase ni de material y sin dejar un tramo más chico que el de aguas abajo. Muestra la propuesta, la aplica si se acepta y vuelve a calcular. Lo que no arregla ni el mayor diámetro se dice como altura de bomba que falta. Con una reductora a la entrada cuenta lo que falta **antes** de la válvula: si la válvula está rebajando, lo que falta es consigna, no tubo. *Optimizar diámetros* usa ya el margen del proyecto. 2129 pruebas.

## 0.72.0

PROTECCIÓN ANTIARIETE. Panel Diseño, **Protección antiariete**: ninguna, ventosas trifuncionales anti-golpe, calderín antiariete o las dos, y la **presión mínima en el transitorio** (2 m). El **calderín** se dimensiona por columna rígida, integrando la oscilación con el rozamiento de la conducción (aire politrópico n = 1.2, 20 por ciento de reserva; sin rozamiento coincide con Vibert): volumen, aire en marcha y en la peor depresión, la sobrepresión al volver la columna y, si pasa la clase, la tobera diferencial que hace falta; con ventosas, donde hay ventosa la presión no baja de −0.5 m. La parada de bomba da ya las presiones protegidas; sin protección, el aviso sugiere el calderín que haría falta. *Ventosas y purgas* pone siempre la de la **salida de la bomba** aunque el cabezal esté en medio (antes no salía), con dispositivo anti-golpe, y a cada ventosa un **DN orientativo** según su tubería, que va a la capa, a la tabla y al metrado. 2121 pruebas.

## 0.71.1

ADT Y MARGEN CON EL EMISOR MÁS DESFAVORABLE. El margen de presión de cada turno y el punto crítico de la ADT usaban la presión a la entrada del lateral equivalente, no la de su peor emisor (un caso real: 11.6 m en el nodo, 7.5 m en el emisor). Ahora usan la del emisor, y la ADT suma la *Pérdida dentro del lateral*. Lo que rebaja una reductora en la ruta al punto crítico ya no cuenta en la ADT: es presión que sobra, y contarla hacía depender la ADT de la consigna. El mensaje del reajuste de consignas ya no dice que se deshace con Ctrl+Z (el recálculo guarda la capa): da los valores de antes. 2107 pruebas.

## 0.71.0

REAJUSTE DE CONSIGNAS. Después de cada cálculo, cada reductora (PRV) a la entrada de una subunidad pasa a la consigna que deja el emisor más desfavorable en su **mínimo de compensación más el margen del proyecto** (2 m por omisión), redondeada al medio metro, y se vuelve a calcular con ellas (dos veces como mucho). Se escribe en el campo `consigna` de la capa de tramos y el mensaje dice el valor de antes y el nuevo; si aguas arriba no llega ni la consigna, se avisa. Se desactiva en el panel Diseño. La revisión de subunidades y *Reguladoras* usan el mismo margen: la entrada necesaria de un autocompensante ya no es la que lo deja justo en su mínimo, y su consigna ya no suma 0.5 m aparte. 2105 pruebas.

## 0.70.0

PRESIÓN DE LOS AUTOCOMPENSANTES. La ADT, el margen de presión de cada turno y la elección del turno crítico exigían a un gotero autocompensante su presión **nominal** (15 m en un gotero que regula desde 7): salía un margen de −7.46 m mientras la revisión de subunidades decía que todas cumplían, y la ADT sobredimensionaba la bomba. Ahora se le exige el **mínimo de compensación más un margen**, sin pasar de la nominal: parámetro nuevo *Margen sobre la compensación* (2 m por omisión). Si el campo `p_req` tiene otra presión escrita a mano, manda esa; los que no compensan siguen con la nominal. MENSAJES: el turno crítico se dice una sola vez al calcular, y con turnos de igual caudal se dice «los 4 turnos llevan el mismo caudal» en vez de nombrar uno. 2102 pruebas.

## 0.69.4

COLORES DE LOS RESULTADOS POR TURNOS. El recuadro «Resultados por turnos» del resumen y la fila del turno crítico en la pestaña Turnos se leen bien con el tema oscuro de QGIS: antes eran un fondo rosado claro con letra blanca encima. Los colores fijos de los informes (rojo, verde, ámbar y los fondos resaltados) se cambian a su versión para fondo oscuro al mostrarlos; el recuadro es ahora una tabla, porque el visor no pintaba el fondo ni el borde de un bloque. 2095 pruebas.

## 0.69.3

ARREGLO: TURNOS AL REINICIAR. Los turnos repartidos vivían solo en la sesión: al reiniciar QGIS o reinstalar el complemento, *Calcular* volvía a abrir todas las subunidades a la vez (−398 m con 244.6 L/s) hasta abrir otra vez *Turnos de riego*. Ahora, si no hay turnos en la sesión y las capas tienen el campo `turno` con dos o más turnos, el cálculo y *Predimensionar* los leen solos, como al abrir *Turnos de riego*, y lo avisan. 2094 pruebas.

## 0.69.2

TURNO CRÍTICO POR CAUDAL Y PRESIÓN. El turno crítico ya no es el de menor presión a secas: es el que más le pide al cabezal, el de mayor **caudal por ADT** (la altura para que su emisor más exigente tenga la presión requerida), el mismo turno de diseño de *Calcular ADT*. Sin datos de bombeo, el de menor margen sobre la presión requerida. En un caso real de cuatro turnos de 61.2 L/s, la presión más baja salía en T4 pero el que pedía más altura era T2; ahora se marca T2 y el mensaje avisa que la presión más baja está en otro turno. La tabla de turnos suma las columnas Margen, ADT y Q·ADT. 2093 pruebas.

## 0.69.1

PREDIMENSIONAR POR TURNOS. Con turnos repartidos, *Predimensionar* da a cada tramo el diámetro para el **mayor caudal que lleva en algún turno** (con los turnos simultáneos abiertos), no para todas las subunidades a la vez: en un caso real la matriz salía de 18" para 244.6 L/s cuando un turno lleva 61.2 L/s. El mensaje dice el turno mayor y su caudal; si las subunidades tienen turno en la capa pero no hay turnos repartidos en la sesión, avisa. 2087 pruebas.

## 0.69.0

RESULTADOS POR TURNOS. Con turnos repartidos, el cálculo ya no presenta la red con todas las subunidades abiertas a la vez, que no se riega nunca (un caso real daba −398 m con 244.6 L/s, cuatro veces el caudal de un turno): calcula cada turno y publica una red en la que cada emisor, lateral y portalateral lleva la presión y el caudal **de su turno**, y la conducción la del turno que **más caudal** le hace pasar. Así salen bien las capas, el panel, la revisión de subunidades, las pérdidas, la presión nominal y el golpe de ariete. El **turno crítico** se resalta con ★ y fondo rojo en la tabla de turnos, en el resumen y en los mensajes; la tarjeta de caudal da el del turno mayor. 2084 pruebas.

## 0.68.0

TURNOS EDITADOS EN QGIS. *Turnos de riego* arranca con los turnos del campo `turno` de la capa cuando los hay (por subunidad, de la capa de subunidades; por portalateral, de «Área regada por portalateral» o, si no, del de su subunidad cuando es uno solo) en vez de repartir de nuevo, y respeta sus números (T1, T2, T4 siguen siendo esos). Botón **Leer los turnos de la capa** para volver a ellos; *Repartir automáticamente* los rehace; lo que quede sin turno se avisa. *Diseño automático*: opción de usar el turno de cada subunidad para dimensionar la matriz. Antes, por portalateral, el turno de la capa no se leía nunca. 2079 pruebas.

## 0.67.0

DISEÑO AUTOMÁTICO. *Fundo y subunidades ▸ Diseño automático…*: con las subunidades y la fuente, diseña de una vez las subunidades marcadas (la mejor opción de *Diseñar subunidades*, con el hidrante del lado de la fuente) y la **matriz** que une la fuente con todos los hidrantes **por los linderos**, sin cruzar las plantaciones: un grafo con los bordes de los polígonos, cruces de calle entre subunidades vecinas y el árbol más corto por él (Steiner, heurística de Takahashi y Matsumoto). Los diámetros de la matriz, con el caudal disponible repartido en turnos: **económico** (tubería más energía por turno) con bombeo y precios, por velocidad si no; aguas abajo nunca crece. Un solo Ctrl+Z lo deshace. *Diseñar subunidades* ahora guarda el caudal de cada hidrante. 2074 pruebas.

## 0.66.0

CONFIGURAR EMISORES. *Edición ▸ Configurar emisores…* (y los botones **Configurar emisores…** del grupo Catálogos del panel Diseño y **Aplicar a…** junto al emisor de los laterales): cambia el emisor de lo ya dibujado según el **tipo de riego**, goteo, microaspersión o aspersión, que filtra el catálogo y muestra la ficha del modelo. Se aplica a las **subunidades marcadas** (una o varias, con *Todas*, *Ninguna* y *Las seleccionadas en el mapa*), a los **emisores seleccionados** o a **todo el proyecto**; dice cuántos cambian y avisa si cambia el tipo de riego, porque no se redibuja la separación ni el trazado. ARREGLO: la agrupación de emisores sale del campo `n_emis`; un nodo de un solo emisor con el caudal cambiado ya no se multiplicaba al cambiar de modelo. 2059 pruebas.

## 0.65.1

DIAGRAMA DE LA SUBUNIDAD, TEMA LÍNEAS: otro ángulo, visto desde más arriba (más fondo en el suelo y menos altura de presiones), para que la superficie no se aplaste contra el suelo y se distingan los laterales y las curvas de nivel. 2055 pruebas.

## 0.65.0

TEMAS PARA LA SUBUNIDAD. En la pestaña *Subunidad* del *Diagrama de presiones*, un selector **Tema**: *Líneas* (como los textos de riego) o la superficie de presiones como **malla coloreada con una rampa**: Viridis, Rojo a azul (rojo = presión baja), Magma, Azules o Terreno. La malla tiene una fila por lateral (hasta 40) y 24 divisiones a lo largo, se pinta de atrás hacia delante y se ve más desde arriba para que no quede de canto. La leyenda lleva la barra de colores con la presión mínima y máxima; el lateral medio, hm, Ho, hmín y Hmáx siguen encima, y las cotas de las curvas no se ponen donde las tapa la malla. El tema elegido se recuerda y *Guardar imagen…* lo usa. 2055 pruebas.

## 0.64.1

DIAGRAMA DE LA SUBUNIDAD: sin el rótulo de diámetro y largo de la tubería, que en la perspectiva estorbaba; sigue en las pestañas *Lateral crítico* y *Portalateral* y en el texto de abajo. 2051 pruebas.

## 0.64.0

DIAGRAMA DE LA SUBUNIDAD MÁS CLARO: los rótulos (Ho, hol, hm, hmín, Hmáx, los caudales, las cotas de las curvas y las tuberías) ya no se pisan: cada uno busca el sitio libre más cercano a su punto, con una línea fina hasta él si se aleja, y las cotas de las curvas ceden su sitio. Van sobre fondo blanco con borde de su color, así se leen aunque pase una línea por detrás. A la derecha, una leyenda **«Donde:»** explica Ho, Hmáx, hol, hm, hmín, los caudales, los laterales, las curvas de nivel y la fracción de la tubería; reemplaza las líneas de texto de arriba. 2050 pruebas.

## 0.63.4

DIAGRAMAS DE PRESIONES: los rótulos de la presión a la entrada (P₀/γ) y al final (Pₙ/γ) del lateral y del portalateral van en negrita. 2049 pruebas.

## 0.63.3

DIAGRAMAS DE PRESIONES: el diámetro y el largo de la tubería van en dos líneas, como una fracción: el nominal arriba, una raya y el largo abajo (3" sobre 8.5 m). En el lateral y el portalateral, sobre cada trozo de la tubería dibujada; en la subunidad, cada trozo del portalateral junto a su barra y los laterales bajo el final del de delante, en lugar de la leyenda. El largo lleva un decimal. 2049 pruebas.

## 0.63.2

DIAGRAMAS DE PRESIONES: la tubería se rotula solo con diámetro nominal y largo, por ejemplo `3"/48 m`, en el título, sobre la tubería dibujada y en la leyenda de la subunidad; un telescópico, `3"/9 m + 2 1/2"/42 m + 2"/98 m`. El detalle (material, clase, diámetro interior) sigue en el texto de abajo y en *Copiar datos*. 2049 pruebas.

## 0.63.1

DIAGRAMA DE LA SUBUNIDAD: con caudales iguales (gotero autocompensante en su rango), «qmáx = qm = qmín» va en la leyenda de arriba y no sobre el dibujo, donde tapaba los laterales; en el suelo queda solo «qm». **Hmáx**, cuando no está en la entrada, lleva su punto de referencia: el punto en la superficie y su vertical punteada hasta el emisor, en morado. **hmín** lleva la misma referencia, en azul. 2049 pruebas.

## 0.63.0

SUBUNIDAD MÁS LEGIBLE Y CON CURVAS DE NIVEL. En la pestaña *Subunidad* del *Diagrama de presiones* se resaltan **5 laterales** (el primero, el último, el de hol y el de la presión mínima entre ellos) y otros **4 van transparentes**; el resto, solo en planta. El **lateral medio**, el de hol, va en naranja y **hm se marca sobre él**, como en la figura de los textos. En el suelo, las **curvas de nivel cada 1 m** con su cota (con terreno casi llano, cada 0.5, 0.25 o 0.1 m), leídas de las cotas de los laterales: explican por qué la presión sube o baja. 2048 pruebas.

## 0.62.1

DIAGRAMAS DE PRESIONES CON LA TUBERÍA: el lateral y el portalateral llevan su largo y su diámetro (material, nominal, clase y diámetro interior) en el título, sobre la tubería dibujada y en el texto de abajo; un portalateral telescópico muestra cada diámetro con su largo y una marca donde cambia. La pestaña *Subunidad* lo da en una leyenda arriba, y *Copiar datos* lo incluye. 2043 pruebas.

## 0.62.0

DIAGRAMA DE LA SUBUNIDAD. Tercera pestaña del *Diagrama de presiones*, como la figura de los textos de riego: el portalateral en diagonal, sus laterales con los emisores y, encima, la superficie de presiones (la curva de cada lateral y los bordes de entradas y finales), con **Ho = Hmáx** a la entrada, **hol** en el lateral de presión media del portalateral, **hm** con su vertical roja y **hmín**, y en el suelo **qmáx**, **qm** y **qmín**. Con gotero autocompensante dice qmáx = qm = qmín. Los laterales salen al lado del portalateral que les toca; con muchos, 10 llevan curva y el resto va en planta. *Copiar datos* da un lateral por fila. 2040 pruebas.

## 0.61.1

DIAGRAMA DE PRESIONES EN DOS PESTAÑAS: el lateral crítico y el portalateral van cada uno en su pestaña, con toda la altura de la ventana, que ahora es más baja. *Copiar datos* y *Guardar imagen…* toman la pestaña abierta. 2036 pruebas.

## 0.61.0

DIAGRAMA DE PRESIONES. Nuevo botón *Diagrama de presiones…* en la pestaña Resumen del panel Resultados: dos gráficas como las de los textos de riego, una del **lateral crítico** (el del emisor de menor presión de la subunidad) y otra del **portalateral** que lo alimenta. Llevan la tubería con sus salidas, la línea de presiones con P₀/γ a la entrada y Pₙ/γ al final, la recta de P₀ y la caída ΔP entre ellas, hr₁ y hr₂, la presión media (hm en el lateral, hol en el portalateral), el caudal de cada tramo (n·q … q) y, abajo, el caudal de cada salida, que con un gotero autocompensante sale plano aunque la presión baje. Un lateral equivalente se despliega en sus N emisores. Se elige la subunidad (la crítica primero), se copian los datos y se guardan las dos gráficas en PNG. 2036 pruebas.

## 0.60.3

GOLPE DE ARIETE CON CABEZAL EN LA RED: la conducción que se analiza atraviesa el cabezal de riego (la GPV que pone *Elegir e insertar bomba* entre la bomba y la matriz). Antes se cortaba en él y salía «No hay conducción que analizar» aunque la matriz tuviera tubería de material conocido. Otra válvula en medio (una reductora, por ejemplo) sigue cortando la conducción. 2021 pruebas.

## 0.60.2

TRES AVISOS DEL CÁLCULO MÁS CLAROS. EMISORES: el aviso de que se escaló la curva q = k·H^x ya no cuenta los nodos que agrupan varios emisores iguales (caso real: 688 laterales equivalentes de 200 goteros de 1.6 L/h daban el aviso en cada cálculo sin haber cambiado nada); solo los que cambian el caudal de cada emisor. PÉRDIDAS: el cabezal (una pérdida de verdad) y las válvulas reguladoras (la presión que sobra, quitada a propósito) van por separado en el registro y en la tabla del resumen; antes se sumaban como «válvulas». UBICAR VÁLVULAS: sin propuesta de *Reguladoras*, la consigna de la reductora y de la sostenedora es lo que necesita la subunidad más 0.5 m, redondeado a medio metro, como en *Reguladoras*; con la consigna justa el emisor crítico quedaba en su mínimo. 2019 pruebas.

## 0.60.1

VERIFICAR RED: los codos (la tubería gira más de 10°) y los puntos altos o bajos del perfil (más de 0.5 m fuera de la recta entre sus vecinos) ya no cuentan como «nodos de paso». Ahí el nodo guarda la cota y la presión de la esquina, donde va un anclaje, una ventosa o un desagüe; unir los tramos los perdía. Caso real: los cinco nodos de paso de una matriz eran sus cinco codos a 90°. 2017 pruebas.

## 0.60.0

UBICAR VÁLVULAS EN LAS SUBUNIDADES. *Análisis ▸ Ubicar válvulas en las subunidades…* (y un botón en Verificaciones): una fila por subunidad con la presión que le llega y la que necesita; se elige el tipo (PRV reductora, PSV sostenedora, PBV rompedora, FCV limitadora de caudal) y la consigna, y cada válvula va a la entrada de su subunidad, en el primer medio metro de su portalateral, una por subunidad aunque compartan hidrante. Después calcula con EPANET. ARREGLOS que inflaban la presión de entrada en *Reguladoras* (un caso real daba 46 a 64 m de sobra y eran 4 a 22): el solver interno, que calcula los turnos de una red ramificada, tomaba como abierta la GPV del cabezal; y las redes de los turnos no se rehacían al recalcular la red, así que tras cambiar la bomba seguían con la vieja. Ahora se rehacen solas. 2015 pruebas.

## 0.59.6

VERIFICAR RED: un «nodo de paso» es solo el que junta dos tramos de la misma tubería (mismo tipo, material y diámetro). El último nodo de cada portalateral, de donde sale el último lateral, salía como nodo de paso y el aviso proponía «Unir tramos», que habría juntado un portalateral con un lateral; tampoco cuenta ya un cambio de diámetro de una tubería telescópica. 2005 pruebas.

## 0.59.5

HIDRANTE CON DOS VÁLVULAS. Cuando de un hidrante salen dos portalaterales hacia dos subunidades distintas (según el campo `subunidad` de sus tramos), son dos subunidades con su válvula cada una («SU-P02-S05» y «SU-P02-S06»), no una: así cuentan el metrado (dos válvulas), los turnos por portalateral, el lavado (cada una con su caudal), la holgura del optimizador y las reguladoras (una por subunidad, delante de lo suyo). Las dos ramas de un portalateral con el hidrante al centro, en la misma subunidad, siguen siendo una. VERIFICAR RED: «nodos que ocupan el mismo punto» se mide a 5 cm y no con lo que mide un píxel con el zoom (a 1:4200 eran 21 cm y salían cientos de avisos falsos), y se miran también las celdas vecinas, que dejaban pasar nodos a 1 cm a los dos lados de un borde. 2003 pruebas.

## 0.59.4

AUTOENSAMBLADO A UNA CAPA DE REFERENCIA CON CUALQUIER HERRAMIENTA. El selector «Enganchar también a» (la capa de referencia: el plano del CAD, el catastro) valía para todas las herramientas pero solo se veía al dibujar la subunidad; al trazar la matriz sobre el plano del CAD no había dónde elegirlo. Ahora es un grupo propio, «Capa de referencia», que sale con la tubería de conducción, el portalateral, el lateral, la subunidad y el fundo, y su lista se pone al día al abrir la herramienta. 1995 pruebas.

## 0.59.3

ESTADO DEL PROYECTO: sin subunidades, la fila «Subunidades de riego» ofrece las tres formas de tenerlas como enlaces (dividir el fundo, dibujar, copiar de otra capa), y *Siguiente paso* lleva un segundo botón, «Copiar subunidades de otra capa…». Antes solo llevaba a dividir el fundo. 1994 pruebas.

## 0.59.2

Con *Dibujar fundo*, el botón *Copiar de otra capa…* del panel Diseño abría la ventana de copiar subunidades: el grupo de dibujo es el mismo para el fundo y para la subunidad. Ahora el grupo se titula «Dibujo del fundo», el botón copia fundos y *Ordenar y numerar* (que es de subunidades) se oculta. 1992 pruebas.

## 0.59.1

Una capa propia llamada «Fundo» (o «Subunidades de riego») ya no se toma por la del plugin: el nombre nuevo de la leyenda solo cuenta si la capa sale de la tabla del plugin en el GeoPackage, o si está en memoria con sus campos. Caso real: el proyecto de uva tiene su propia capa «Fundo» con el lindero del terreno, y la 0.59.0 la reconocía como la capa de fundos del plugin. 1991 pruebas.

## 0.59.0

FUNDO, SUBUNIDADES DE RIEGO Y TURNOS. El plugin habla ahora con los términos del diseño: el **fundo** es el polígono del proyecto (antes «predio» o «lote»), la **subunidad de riego** es el polígono que se riega con una válvula y lleva su portalateral (antes «sector»), y el **turno** agrupa varias subunidades que se riegan a la vez. Cambian menús, ventanas, mensajes, tablas, informes, formularios y documentación; el reparto de turnos es «por subunidad» o «por portalateral (área regada)». Las tablas del GeoPackage conservan sus nombres (`riego_sectores`, `riego_lotes`) para que los proyectos anteriores abran igual; en la leyenda las capas nuevas se ven como «Subunidades de riego», «Fundo» y «Área regada por portalateral», y el plugin reconoce una capa por cualquiera de sus nombres o por la tabla de la que sale. 1989 pruebas.

## 0.58.0

ELEGIR E INSERTAR LA BOMBA. *Calcular ▸ Elegir e insertar bomba…* lista las bombas del catálogo que sirven, una a medida por el punto de diseño y la del panel, con su punto de funcionamiento; la pone entre la fuente y la primera tubería (o le cambia la curva a la que ya hay) y vuelve a calcular con EPANET y la ADT. El cabezal va en la red como válvula GPV con su curva de pérdida (filtros sucios, fertirriego, válvulas, medidor y succión), para que EPANET vea lo mismo que la ADT; la ADT ya no lo suma dos veces. *Usar esta bomba*, en la pestaña Bomba, también la inserta si no hay ninguna. ARREGLO: el rendimiento de la bomba iba al .INP como número y EPANET rechazaba el archivo entero («Error 206»); ahora va como curva de rendimiento. 1979 pruebas.

## 0.57.0

RED PARTIDA POR NODOS ENCIMA DE UNA TUBERÍA. Caso real (uva, 48 ha): la matriz se dibujó de un tirón y los hidrantes se colgaron después de nodos que quedaron encima de la línea sin partirla; seis de ocho subunidades sin agua. *Sanear topología* ahora parte cada tubería en los nodos que tiene encima, usando esos nodos. *Partir tramo* sobre un nodo existente usa ese nodo en vez de crear otro encima. Al calcular, el aviso de nodos no conectados dice la causa con nombre («N6, N5, N4 sobre C3») y *Verificar red* lo lista como error con el salto a cada nodo. *Predimensionar* con la red partida da un solo aviso con los tramos sin caudal en vez de uno por tramo, y ya no dice que «no cambió ninguno» como si estuvieran bien. 1962 pruebas.

## 0.56.1

La tabla de pérdidas de carga cabe en el panel: encabezados cortos, cada celda en una línea y las unidades y los nombres completos en la nota (en el panel de resultados los títulos y los nombres se partían a mitad de palabra). Probada en QGIS 4.2.2 con el proyecto de prueba: las pérdidas hasta el emisor crítico suman 4.53 m, igual que la caída de carga desde la fuente. 1950 pruebas.

## 0.56.0

RESUMEN DE PÉRDIDAS DE CARGA POR TIPO DE TUBERÍA. Al calcular (con EPANET o con el solver interno) el resumen trae una tabla de laterales, terciarias (portalaterales) y conducción (secundaria, matriz e impulsión): longitud, pérdida máxima entre la fuente y un emisor (en laterales, el lateral que más pierde de su entrada a su final), pérdida hasta el emisor con menos presión con su porcentaje, velocidad y gradiente máximos. Las válvulas del camino van aparte y se dice cuánto es de pérdidas locales. El registro de mensajes lleva una línea con el reparto. 1950 pruebas.

## 0.55.0

DARCY-WEISBACH Y SIN PÉRDIDAS LOCALES POR OMISIÓN. Los proyectos nuevos calculan con Darcy-Weisbach (Swamee-Jain), que vale para cualquier diámetro y caudal, y sin pérdidas locales; se activan en Parámetros, y el porcentaje solo se edita con ellas activadas. Los proyectos guardados conservan lo que tenían. También en los algoritmos de Procesos. LATERAL EQUIVALENTE CON DARCY-WEISBACH: el factor de Christiansen y el perfil de presiones se calculan con la fórmula real y no con un exponente fijo; con 1.75 la presión final del lateral salía hasta 6 cm alta (el exponente efectivo ronda 1.98 en un lateral de 13.6 mm). 1939 pruebas.

## 0.54.1

CORRECCIONES TRAS PROBAR EL BLOQUE 3 EN QGIS 4.2.2 CON EL PROYECTO DE PRUEBA. OPCIONES PARA MOJAR: ya no propone un diámetro mojado menor que el actual como «emisor que moje más», y el título dice más, menos o mismos emisores según el caso. GRAVEDAD: si lo que falta es menos que el cabezal sucio, la red y el margen juntos, lo dice y propone una bomba pequeña de esa altura en vez de solo «hace falta bomba». TURNOS: el aviso de bomba lejos de su mejor punto se da solo si se pierden más de 5 puntos de rendimiento, y dice si parece grande o chica. 1936 pruebas.

## 0.54.0

DISENO: MOJAR MAS, GRAVEDAD Y TURNOS CON OBJETIVO. AREA MOJADA: los emisores mas juntos que su diametro mojado mojan una franja, no la suma de sus circulos (antes el porcentaje crecia sin limite al juntarlos); nuevos campos Laterales por fila y Entre los dos laterales, que pasan al dibujo. OPCIONES PARA MOJAR MAS: compara lo de ahora con mas emisores, dos laterales por fila y el diametro mojado que haria falta, con caudal por hectarea, emisores y metros de lateral por hectarea, y lleva la elegida a la ventana. La uniformidad usa los emisores por planta del diseno, no los minimos. GRAVEDAD: con la fuente por encima del punto critico la ADT dice si alcanza sin bomba y cuanto sobra, o cuanto falta y si lo resolverian tuberias mas grandes. TURNOS: objetivo del reparto, el menor caudal que quepa en la jornada o el mejor rendimiento de la bomba. 1933 pruebas.

## 0.53.0

ROBUSTEZ. EPANET AL INSTANTE: con epyt instalado el plugin ya no importa epyt sino que usa por ctypes la biblioteca de EPANET que trae dentro; importar epyt (numpy, pandas, matplotlib) tardaba 11 s la primera vez de cada sesion en Windows. Mismos resultados (precision doble) y los mismos mensajes de error con la linea culpable; si la biblioteca no carga, se usa epyt como antes. SECTORES CON EL MISMO ID: nueva accion Sector, Separar sectores con el mismo id, que da a cada pieza el suyo (L1-S7a, L1-S7b) y vuelve a medir su area; la revision la sugiere. CAPAS DE LA RED: se buscan solas al recargar el plugin y al abrir un proyecto, no solo al usar una herramienta (la altitud sugerida salia 0 m). MEMORIA: los tramos en orden natural (M2 antes que M10). La prueba de tiempos que fallaba en la suite completa mide el mejor de tres. Probados en QGIS 4.2.2 el metrado, la memoria en PDF, el plano y optimizar con el proyecto de prueba. 1920 pruebas.

## 0.52.1

ETO COMO CROPWAT, AJUSTADA CON LAS 57 ESTACIONES. La variante Penman-Monteith como CROPWAT de la 0.51 se habia deducido solo con La Molina; probada con las 57 estaciones de Peru no era la mejor. Ahora calcula con la temperatura media tanto la presion de saturacion como la real (ea = HR por e de Tmed) y toma Rso = 0.75 Ra: en 672 meses queda a 0.05 mm/d de media de la ETo de CLIMWAT (95 % de los meses a menos de 0.17), frente a 0.10 de la anterior. FAO-56 da de media un 5 % mas que CLIMWAT (de -4 a +16 % segun la estacion). 1916 pruebas.

## 0.52.0

ESTACIONES DE CLIMWAT DE PERU DENTRO DEL PLUGIN. El plugin trae las 57 estaciones de CLIMWAT 2.0 de Peru (clima y lluvia) en datos/climwat_peru; Estaciones CLIMWAT las lista por distancia al sitio junto con las de una carpeta propia, y si una suya se llama igual manda la suya. Revision de datos dudosos: medias mensuales de viento por encima de 10 m/s, humedades fuera de rango o T max menor que la minima se marcan en la lista y se avisan al abrir; es el caso de Cajamarca, con 15 a 31 m/s de viento en CLIMWAT. Se lee el separador de miles que CLIMWAT escribe a veces (1.296.0). 1916 pruebas.

## 0.51.0

CLIMA: LA ETO DE CROPWAT, NASA POWER CORREGIDO, ESTACIONES Y COMPARAR FUENTES. ETO DE CROPWAT: la diferencia con CLIMWAT (2.79 frente a 2.66 mm/d en La Molina) es de criterio: FAO-56 calcula la presion de saturacion con la T max y la minima y CROPWAT con la media, que da menos ETo. Nuevo metodo Penman-Monteith como CROPWAT, que reproduce la ETo de CLIMWAT con 0.08 mm/d de diferencia como mucho; el aviso de importacion da las dos cifras. ARREGLO NASA POWER: la 0.50 pedia T2M_MAX y T2M_MIN, que son la maxima y la minima absolutas del mes, y la amplitud termica y la ETo salian infladas; ahora pide el promedio de las diarias (T2M_MAX_AVG, T2M_MIN_AVG). Ademas se pueden elegir los anos (desde 1981). ESTACIONES CLIMWAT: lista las estaciones de una carpeta por distancia al sitio, con altitud y desnivel, y las pinta en el mapa. COMPARAR FUENTES: ETo y lluvia mes a mes de la tabla actual, estaciones, NASA POWER y archivos, con el mismo metodo, y lleva la elegida a la tabla. 1910 pruebas.

## 0.50.1

INTERFAZ: TABLA DEL CLIMA LEGIBLE Y COLORES PARA EL TEMA OSCURO. Las columnas de la tabla del clima ya no se estiran a la fuerza: cada una es tan ancha como su titulo y, si no caben, aparece la barra horizontal (con las ocho de Penman-Monteith los titulos quedaban cortados). Descontar la lluvia efectiva va en su propia fila. Los textos de ayuda y de aviso de las ventanas (diseno agronomico, bomba, turnos, diseno de subunidades, siembra, elementos, perfil) usaban grises y colores pensados para fondo blanco y casi no se leian con el tema oscuro; ahora cambian con el tema. 1892 pruebas.

## 0.50.0

CLIMA DE NASA POWER CON EL PUNTO ELEGIDO EN EL MAPA. En el diseno agronomico, el boton NASA POWER descarga para cualquier coordenada el promedio mensual (2001-2025) de temperatura maxima y minima, humedad, viento a 2 m, radiacion solar y lluvia, y pasa el metodo a Penman-Monteith. Las coordenadas se escriben o se eligen con un clic en el mapa: la ventana se cierra, se hace clic y vuelve con el clima de ese punto (Esc vuelve sin descargar); si hay MDE, la altitud se toma de el. La descarga usa la red de QGIS y su proxy. Avisa cuando la celda de NASA (unos 50 km) esta a mas de 300 m de la altitud del sitio. La tabla de Penman-Monteith suma la columna Radiacion, que manda sobre la insolacion si esta. Probado contra la API real desde QGIS 4.2.2. 1891 pruebas.

## 0.49.0

CLIMA DE CLIMWAT 2.0 Y DE CLIMATE ENGINE. En el diseno agronomico, Importar archivo lee tambien las estaciones de CLIMWAT 2.0 tal como las exporta para CROPWAT: el archivo de clima (.pen o .pem: altitud, latitud, T max, T min, humedad, viento en km/dia, insolacion, radiacion y ETo) y el de lluvia (.cli o .cro: ETo, lluvia y lluvia efectiva); al abrir uno se junta el otro si esta al lado con el mismo nombre, y el metodo pasa a Penman-Monteith. El aviso compara la ETo media de CLIMWAT con la que calcula el plugin. Lee el CSV de Climate Engine (por ejemplo TerraClimate): suma cada mes, promedia todos los anos del archivo, deja la lluvia en mm/mes y la ETo en mm/dia y toma la latitud del titulo. Probado con los archivos de La Molina y de TerraClimate en QGIS 4.2.2. 1876 pruebas.

## 0.48.4

PRIMERA REVISION EN QGIS 4 CON EL PROYECTO DE PRUEBA. Se recorrieron casi todas las acciones de la barra en QGIS 4.2.2 sobre una copia de un proyecto real, con herramientas activas y cerrando resultados en medio: ningun cierre ni error. ARREGLO: al cancelar el dialogo del tanque o de la valvula, o si una herramienta no llegaba a activarse, el boton se apagaba pero la herramienta anterior (por ejemplo la bomba) seguia en el mapa y el siguiente clic la usaba; ahora se suelta. El aviso de catalogo escrito al configurar formularios ya no sale como advertencia. 1863 pruebas.

## 0.48.3

ARREGLO: QGIS SE CERRABA AL PULSAR CERRAR CAPAS DE RESULTADOS. Al activar una herramienta de dibujo, el plugin guardaba una copia de la configuracion de autoensamblado para devolverla despues. Si mientras tanto se cerraban capas (las de resultados, por ejemplo), esa copia seguia apuntando a ellas y al devolverla QGIS leia memoria ya liberada y se cerraba. Ahora se guarda lo general en valores y cada capa por su id, y al devolverla se parte de la configuracion vigente del proyecto, que QGIS ya limpio. 1862 pruebas.

## 0.48.2

ARREGLO: SUBUNIDADES MAL DIBUJADAS CON UN SECTOR PARTIDO. Si varios poligonos de riego_sectores tienen el mismo id (lo que deja la herramienta de partir objetos de QGIS, que copia los atributos), la capa de subunidades recortaba cada subunidad contra el ultimo de esos poligonos: unas quedaban en una tira del lindero y otras se metian en la vecina. Ahora cada subunidad se recorta a los poligonos donde caen sus emisores. Revisar predios y sectores avisa de los ids repetidos, y el area de un sector partido es la de todas sus piezas. 1861 pruebas.

## 0.48.1

ARREGLO: ESC NO FUNCIONABA AL DIBUJAR EL PORTALATERAL. El portalateral, el lateral y las demas herramientas de dibujo sin medida no tomaban el teclado al activarse: si se venia de tocar el panel (por ejemplo, elegir el hidrante), Esc, Retroceso, Intro y H se quedaban en el panel. Ahora toman el foco del mapa al activarse y con cada clic, como ya lo hacian la tuberia y el sector. Ademas, Esc con nada dibujado suelta la herramienta, como Terminar. 1861 pruebas.

## 0.48.0

INTERFAZ: PASOS CON UN CLIC, TECLAS JUNTO AL CURSOR E ICONOS. ESTADO DEL PROYECTO: cada paso se abre con un clic en su nombre, y la lista suma predios, turnos, programa de riego y memoria; con mas de un sector, el siguiente paso tras la presion nominal son los turnos. TECLAS JUNTO AL CURSOR: al dibujar lateral, portalateral, linea de referencia, bomba o valvula, un recuadro junto al cursor dice lo que se dibuja y las teclas (H y el hidrante en el portalateral, Mayus en la referencia, Retroceso, Intro, Esc); se apaga en Parametros del proyecto. PANEL: con el portalateral, el grupo del lateral va plegado y se abre con un clic; Dibujar predio o lote ensena la capa de referencia. ICONOS propios para predio, subunidad y programa de riego. 1860 pruebas.

## 0.47.0

VALVULA POR SUBUNIDAD, PROGRAMA DE RIEGO Y REVISION DE PREDIOS. METRADO: una valvula a la entrada de cada subunidad, del diametro de su portalateral, hidraulica o manual segun el panel (Portalateral, Valvula de la subunidad), o ninguna; donde ya hay una dibujada no se cuenta otra; pasa tambien a la memoria. PROGRAMA DE RIEGO (menu Calcular): guarda en Excel un renglon por turno con dia, hora de inicio y fin, caudal, area, lo que hay que abrir y sus hidrantes, y la presion minima si se calculo; una hoja con cada valvula y su turno, y otra con el resumen y los avisos. REVISAR PREDIOS Y SECTORES (menu Sector): sectores que se superponen, que salen de su predio o no estan en ninguno, que dicen un predio y caen en otro, predios que se pisan, subunidades que riegan en dos sectores y emisores fuera de todo sector. 1857 pruebas.

## 0.46.0

CAPA DE SUBUNIDADES, TURNOS SIMULTANEOS Y AJUSTES. CAPA DE SUBUNIDADES (menu Sector): dibuja en riego_subunidades el area que riega cada subunidad, con nombre, sector, predio, hidrante, emisores, caudal y area, recortada a su sector; los turnos usan esa area y, al repartir por subunidades, la capa se rehace con el turno de cada una y se pinta por turno. TURNOS SIMULTANEOS: con turnos por predio, el plan da el caudal que corre a la vez en el momento mas cargado y el calculo turno por turno abre juntos los turnos que coinciden en el horario. AJUSTES: Sectorizar un predio y Turnos de riego en la barra; Proyecto, Crear capa de predios, que pasa los poligonos de la capa riego_predio de la 0.43; formulario con alias para los predios; en Disenar las subunidades se puede dejar el hidrante solo al extremo o solo al centro. 1852 pruebas.

## 0.45.0

HIDRANTE AL INICIO, AL FINAL O AL CENTRO DEL PORTALATERAL. En el panel Diseno, Hidrante elige donde va la entrada del portalateral, y al dibujar la tecla H la cambia (la barra de estado dice cual esta puesta). Al final es el mismo portalateral alimentado desde la otra punta, con izquierda y derecha medidas en el sentido del dibujo. Al centro salen dos ramas del mismo hidrante, cada una dimensionada con su caudal, y el corte cae entre dos lineas de cultivo para que las salidas no se muevan; si el trazo es muy corto, el hidrante va al inicio. Si donde va el hidrante ya hay un nodo o una tuberia, el portalateral cuelga de ella. El panel Resultados muestra el dimensionado de cada rama. 1850 pruebas.

## 0.44.2

ARREGLO: NO SE PODIA GUARDAR RIEGO_SECTORES. Al sectorizar un predio que venia de un plano con cotas (Z), o cuando un sector quedaba en varias piezas, el GeoPackage rechazaba al guardar todos los sectores nuevos: el tipo de geometria no es compatible con la capa actual. Ahora toda geometria se ajusta a su capa antes de escribirse: sin Z ni M si la capa no las tiene, solo superficies en una capa de poligonos y partida en piezas si la capa es de tipo simple. Un sector partido en dos por un camino se escribe como S3a y S3b, igual que las calles y las lineas de siembra; un sector, predio o lote dibujado que quede en varias piezas guarda la mayor; lo copiado de otra capa se parte. Comprobado en QGIS 3.34 con un predio en U con cotas: antes fallaba al guardar con el mismo error y ahora guarda. 1841 pruebas.

## 0.44.1

AUTOENSAMBLADO EN PREDIOS Y EN LAS DEMAS CAPAS. La capa riego_lotes engancha siempre, como la red y los sectores. Al dibujar un predio o lote se engancha ademas a todas las capas encendidas en el mapa (catastro, caminos, drenes, hitos), solo en la parte visible y sin las capas apagadas. La casilla Enganchar tambien a las demas capas del panel hace ahora lo mismo con todas las herramientas del plugin: antes solo tocaba el autoensamblado del proyecto, que el plugin no usa por los cierres de QGIS 4. 1840 pruebas.

## 0.44.0

PREDIO = LOTE, Y TURNOS POR SUBUNIDADES. Corrige el modelo de la 0.43: predio y lote son lo mismo, asi que hay una sola capa, riego_lotes, y desaparece riego_predio. El orden queda predio, sectores (unidades de riego), subunidades (cada portalateral con sus laterales) y turnos. En el menu Sector: Dibujar predio o lote y Copiar predios o lotes de otra capa. Sectorizar parte el predio sin borrarlo, como en la 0.43. TURNOS: por defecto se reparten las subunidades, cada una con su sector y su predio, y un turno puede juntar subunidades de uno o mas sectores; su caudal es el de sus emisores y se llaman como su sector seguido de 1, 2. Repartir sectores enteros sigue disponible. El campo turno de cada sector lista los turnos en que riega (T1, T3) y el calculo por turno cierra las subunidades que no riegan. Con varios predios, Turnos por predio reparte cada uno con su propio horario. 1837 pruebas.

## 0.43.0

PREDIO Y LOTES COMO BASE DE LA SECTORIZACION Y LOS TURNOS. Dos capas nuevas en el GeoPackage, riego_predio y riego_lotes (nombre, predio, cultivo, area), que un proyecto anterior crea solas la primera vez. En el menu Sector: Dibujar predio, Dibujar lote (con longitud, azimut y autoensamblado; el lote toma el predio en que cae y avisa si sale de el) y Copiar predio o lotes de otra capa. SECTORIZAR parte el lote donde empieza la linea y el lote se queda: los sectores llevan su nombre en el campo lote y se llaman como el lote seguido de S1, S2; volver a sectorizarlo reemplaza solo los suyos. Un sector dibujado a mano dentro de un lote tambien lleva su nombre, y los de antes se ubican por posicion. TURNOS: con varios lotes, la casilla Turnos por lote reparte cada lote en sus propios turnos y con su propio horario, y el cronograma los muestra como A - T1; desmarcada, todo el predio comparte caudal y horario. La autoprueba sectoriza dos lotes y reparte sus turnos. 1834 pruebas.

## 0.42.1

EL ANGULO TRAZADO CONSERVA SUS DECIMALES. La direccion marcada en el mapa se redondeaba al decimal del campo (57.2346 grados quedaba en 57.2), y en 300 m de lateral eso desvia unos 10 cm. Ahora los campos de direccion de Disenar las subunidades, Sectorizar un lote y Lineas y plantas del cultivo muestran cuatro decimales y, mientras no se escriba otro valor a mano, el calculo y el dibujo usan el angulo trazado con todos los suyos; lo escrito a mano sigue mandando. La barra de estado y el mensaje del panel tambien muestran cuatro decimales. 1821 pruebas.

## 0.42.0

DIRECCION DE LOS LATERALES TRAZADA EN EL MAPA. En Disenar las subunidades del sector, el boton Trazar en el mapa cierra un momento la ventana para marcar la direccion con dos clics sobre una calle, un camino, un dren o un lindero, con el autoensamblado a la capa de referencia y a la red y Mayus para ajustar a multiplos de 15 grados; la ventana vuelve con la direccion puesta y el resto como estaba, y Esc o cambiar de herramienta vuelve sin tocar nada. El campo se llama ahora Direccion de los laterales y al lado se ve el rumbo del portalateral. Cambiar la direccion borra las opciones ya calculadas. La autoprueba abre tambien el diseno agronomico, pega una tabla de CROPWAT y cambia la unidad del viento, y comprueba la herramienta de trazar. 1820 pruebas.

## 0.41.0

CLIMA DESDE CROPWAT O EXCEL Y VIENTO EN m/s, km/dia O km/h. En la pestaña Clima del diseño agronomico: PEGAR (CROPWAT / EXCEL) lee la tabla copiada de la pantalla Monthly ETo Penman-Monteith de CROPWAT (o la de lluvia) o de una hoja de calculo, con titulos en ingles o castellano, fila de unidades, nombres de meses, fila del promedio y coma decimal; toma tambien la latitud y la altitud de la estacion y elige el metodo segun los datos. IMPORTAR EXCEL / CSV lee .xlsx, .csv y .txt. La ETo de CROPWAT queda guardada y aparece con el metodo La escribo yo. El viento se escribe en m/s, km/dia o km/h; al cambiar la unidad se convierten los valores, la unidad se guarda con el proyecto y la ventana avisa si el viento parece estar en otra unidad. La insolacion en porcentaje se pasa a horas. 1817 pruebas.

## 0.40.0

DISENO DE SUBUNIDADES, OPTIMIZACION DE DIAMETROS, METRADO MAS COMPLETO Y AUTOPRUEBA. DISENAR LAS SUBUNIDADES DEL SECTOR (menu Sector): parte el sector en franjas a lo largo de las lineas de cultivo, con el portalateral por el borde o por el centro de cada franja, alimentado por un extremo o por el centro, y busca el menor numero de franjas y de subunidades con que el lateral (con un tope de diametro) y el portalateral telescopico cumplen; compara las opciones con sus diametros, metros y costo, y dibuja la elegida con sus laterales en un solo Ctrl+Z. OPTIMIZAR DIAMETROS DE LA RED (menu Analisis): elige todos los diametros de la conduccion a la vez, por el metodo de Labye discreto, con la presion que pide la entrada de cada subunidad en cada turno; por gravedad, la menor inversion; con bombeo, el menor costo anual entre tuberia y energia. METRADO: tees reductoras, codos en los quiebres dentro de un tramo, tubos y rollos comerciales y las uniones entre rollos. AUTOPRUEBA (menu Proyecto): dibuja, deshace, calcula, optimiza, disena, abre los dialogos y arma un plano en un GeoPackage temporal, y da un informe con trazas para enviar si algo falla en esta version de QGIS; corre tambien en la bateria con QGIS 3.34. Ademas, una prueba busca en el codigo lo que Qt 6 y QGIS 4 quitaron, y un flujo de GitHub corre todo con las imagenes oficiales de QGIS 4 y 3.44. 1799 pruebas.

## 0.39.2

ARREGLO: LA RED SALIA SIN SECTOR. El resumen por sector, las tablas de emisores y tramos, el metrado y las subunidades leian el sector solo del campo subunidad, que el dibujo de laterales y portalaterales nunca llenaba, asi que una red dibujada dentro de sus sectores salia entera como (sin sector). Ahora lo que se dibuja dentro de un sector lleva su nombre en ese campo, y lo que no lo tiene (lo ya dibujado) se ubica por su posicion en la capa de sectores: el nodo por su punto y el tramo por su punto medio, aunque la capa de sectores este en otro sistema de coordenadas. Ubicar 20 000 emisores tarda una decima de segundo con QGIS 3.34. 1768 pruebas.

## 0.39.1

CAMBIAR DIAMETROS MAS RAPIDO. Deshacer un cambio de tuberia en miles de tramos tardaba mas de un minuto, porque QGIS deshace el bufer de edicion valor a valor y ese tiempo crece con el cuadrado; ahora las escrituras grandes van por el proveedor con su propio comando de deshacer, y con 15 000 tramos escribir tarda 0.5 s y deshacer 0.3 s, con Ctrl+Z, rehacer y Descartar ediciones intactos (comprobado con QGIS 3.34 y GeoPackage). Ademas, en las herramientas que se usan con un clic, la red ya no se lee dos veces (unos 2 s menos en una red grande), el indice espacial y el arbol se guardan mientras la herramienta esta activa en vez de rehacerse a cada movimiento del raton, la red guardada se pone al dia tras cambiar tuberias sin releerla, y el resaltado de la terciaria pasa de 0.37 s a 0.004 s. 1765 pruebas.

## 0.39.0

CAMBIAR EL DIAMETRO DE LOS LATERALES Y LINEA RIVULIS HYDRO PC. Nueva herramienta en Edicion: clic en un lateral ya dibujado y se elige si el cambio va a ese lateral, a todos los de su subunidad o a todos los de la red con la misma tuberia. Con el material, la clase y la conexion del emisor, una tabla compara todos los diametros: cuantos laterales cumplen, velocidad, perdida y variacion de presion del peor contra su admisible y el largo maximo. Viene elegido el menor que cumple con todos; se escribe solo en los tramos que cambian, en un solo Ctrl+Z. CATALOGO: la linea de goteo Rivulis Hydro PC / PCND de su ficha (12, 16, 17 y 20 mm, paredes de 35 a 47 mil, 3.0 o 3.5 bar) y sus goteros autocompensantes, Hydro PC de 1.05 a 3.6 L/h e Hydro PCND de 1.05 a 3.75 L/h. Con pared de 40 mil y terreno plano, el largo maximo del plugin cae a menos de un 11 por ciento del de la ficha. 1762 pruebas.

## 0.38.0

PERDIDAS EN LAS SUBUNIDADES Y REDIMENSIONAR LA TERCIARIA. SUBUNIDADES: la tabla, el detalle de cada fila y la memoria dan siempre, cumpla o no, la perdida de carga (friccion y locales) del lateral mas desfavorable, de su entrada a su emisor mas alejado, y la del portalateral, de la cabecera al ultimo lateral, cada una con su desnivel. REDIMENSIONAR TERCIARIA: nueva herramienta en Edicion; clic en un portalateral ya dibujado y se resalta el camino desde la cabecera. El dialogo da cada tramo con su caudal colgado, su desnivel y la tuberia que tiene; propone el telescopico optimo o el diametro unico con la carga admisible del portalateral, el material y el PN, y cualquier fila se cambia a mano. Ensena velocidad, perdida y acumulada, avisa si la velocidad se pasa o el diametro crece aguas abajo, y escribe solo los tramos que cambian, en un solo Ctrl+Z. 1753 pruebas.

## 0.37.0

CATALOGO DE EMISORES: ANADIR, MODIFICAR Y QUITAR. Nuevo dialogo en Parametros, Catalogos, Emisores, y en el boton Editar junto al emisor del lateral. Lista con Nuevo, Duplicar y Quitar (no deja quitar uno en uso). Datos del emisor: nombre, tipo, caudal, presiones minima, nominal y maxima, radio, CV y costo. ECUACION: se escribe tal como viene en la ficha (q = 0.68*H^0.5, 0,68*h^0,5, Q = 1.2*H^(0.46), raiz de H, o un numero solo para un autocompensante), en L/h, L/s, m3/h o gph y en m.c.a., bar, kPa, psi o kgf/cm2; el plugin la pasa a L/h y metros y ensena k y x, que tambien se tocan a mano. CURVA: la tabla del fabricante en la otra pestana, pegada en sus unidades, y Ajustar a la curva saca k y x por minimos cuadrados con su R2. Al guardar, los emisores dibujados toman el nombre, el caudal y la presion nominal nuevos, conservando la agrupacion, en un solo Ctrl+Z. 1736 pruebas.

## 0.36.1

ARREGLO: QGIS SE CERRABA CON ERROR AL SALIR. Al cerrar QGIS despues de dibujar con el plugin aparecia el aviso de que agroft_hidraulica habia tumbado QGIS (access violation en QObject::disconnect). QGIS borra las capas antes de descargar los complementos, y el enlace que une el Ctrl+Z de nodos y tramos desconectaba senales de capas ya borradas. Ahora cada capa avisa al enlace cuando se va a borrar y este la suelta sin tocarla; al descargar solo desconecta las que siguen vivas. Reproducido y comprobado con QGIS 3.34 real, con capas leidas de un proyecto. 1715 pruebas.

## 0.36.0

SECTOR CON LONGITUD Y AZIMUT. Dibujar sector de riego tiene ahora lo que ya tenia la tuberia de conduccion: Longitud por lado en el panel, o la medida tecleada sobre el mapa con Intro, y el azimut ajustado a multiplos de 15 grados con Mayus. En el grupo Dibujo del sector se puede dejar el ajuste siempre encendido, sin Mayus, y cambiar el paso. Ctrl suelta longitud y azimut para cerrar en una esquina que no cae redonda. La medida tecleada respeta el ajuste de azimut, tambien en la tuberia. Un vertice movido por el ajuste ya no sigue el borde que habia enganchado. 1712 pruebas.

## 0.35.0

PORTALATERAL DESDE EL CENTRO DE UN TRAMO. El autoensamblado engancha tambien al punto medio de cada segmento, marcado con un triangulo; va detras del vertice y del cruce y delante del resto del segmento. Se apaga en Parametros del proyecto, seccion Autoensamblado. Ademas, un portalateral que arranca sobre la red queda conectado a ella: si el primer clic cae en un nodo cuelga de ese nodo (una union pasa a hidrante), y si cae a media tuberia, por ejemplo en su centro, la tuberia se parte alli con un nodo hidrante. Antes el portalateral llevaba siempre su propio hidrante de cabecera y quedaba suelto. Todo es un solo Ctrl+Z. Probado tambien con QGIS 3.34 real. 1706 pruebas.

## 0.34.0

VARIOS LATERALES POR LINEA DE CULTIVO. En el portalateral, Laterales por linea (de 1 a 8) y la separacion entre los laterales de una linea: de cada linea de cultivo salen esos laterales, centrados en la linea y cada uno con su propia salida en el portalateral, que se dimensiona con todos. Sirve para doble linea de goteo o varias mangueras por hilera. La separacion del portalateral pasa a llamarse separacion entre lineas. Si los laterales de una linea se juntarian con los de la vecina, se avisa. 1693 pruebas.

## 0.33.0

SECTOR CON LINEAS Y PLANTAS. Nueva herramienta en el boton Sector: se dibuja el lindero con autoensamblado (red, sectores vecinos, lineas y plantas ya trazadas y la capa de referencia), siguiendo los bordes compartidos y sin solapes; al cerrarlo se guarda como sector y se abre el marco de plantacion con el marcado, con las lineas en la direccion del primer lado dibujado, que se puede corregir. Todo es un solo Ctrl+Z. 1687 pruebas.

## 0.32.1

ARREGLO: LAS LINEAS Y PLANTAS DEL CULTIVO NO ENGANCHABAN. El enganche del plugin solo leia los nodos, los tramos y los sectores. Ahora lee tambien las capas de lineas de siembra y de plantas, alrededor de lo que se ve en el mapa y de nuevo al moverlo, porque pueden ser decenas de miles de plantas; un lateral se dibuja sobre la linea de siembra y un emisor cae en la planta. Entran tambien en el autoensamblado de QGIS. Se puede apagar en Parametros del proyecto, seccion Dibujo. 1686 pruebas.

## 0.32.0

SECTORES: ENGANCHE, BORDES COMPARTIDOS, COPIAR Y ORDENAR. DIBUJAR SECTOR: engancha tambien a otra capa de lineas o poligonos (catastro, lotes, caminos), leida alrededor de lo que se ve aunque este en otro sistema de coordenadas; dos clics seguidos sobre el borde de un mismo sector copian los vertices de en medio, asi el sector nuevo comparte el lindero exacto con el vecino; y al cerrar se le quita lo que pisa a otros sectores. COPIAR SECTORES DE OTRA CAPA: trae los poligonos de otra capa como sectores, todos o los seleccionados, con nombre y cultivo desde un campo, un sector por parte de los poligonos multiples, y en el orden que se elija. ORDENAR Y NUMERAR: nuevo campo orden, desde un campo de la capa o por posicion (filas de norte a sur, serpentina, columnas, distancia a la fuente), con giro de las filas; renombra S01, S02 en ese orden. Las listas y los turnos siguen ese orden, y los turnos pueden regar sectores seguidos. Probado tambien con QGIS 3.34 real. 1685 pruebas.

## 0.31.0

OPERACION Y PLANO. TURNOS EN EL CICLO DE RIEGO: el reparto puede ocupar varios dias, el intervalo entre riegos del diseno agronomico; lo que no cabe en la jornada pasa al dia siguiente, el cronograma dice el dia de cada turno y, si el riego no cabe, el plugin busca con cuantos turnos y que caudal cabria. LAVADO DE LATERALES: con el final abierto a 0.3 m/s, presion que necesita la entrada de cada lateral, comparada con la de riego, y en cuantos grupos lavar para no pedir mas que el caudal de la subunidad. CABEZAL: cada filtro, valvula y medidor con su perdida limpio a su caudal y lo que se ensucia hasta el lavado; la ADT va con el cabezal sucio y avisa de lo que sube el caudal recien lavado; fertirriego con perdida fija, venturi o bomba inyectora. REGULADORAS: valvula reductora con consigna y diametro a la entrada de cada subunidad con presion de mas, la red calculada con ellas y una capa con su ubicacion. PLANO: composicion de impresion con planta a escala normalizada, leyenda, cuadro de tuberias, norte, escala grafica, cajetin y perfil hasta el nodo critico, probada con QGIS 3.34 real. Ademas, los criterios de las ventosas en Parametros y el MDE leido por teselas. 1662 pruebas.

## 0.30.0

DISENAR LA SUBUNIDAD, CURVA DEL FABRICANTE, COSTOS Y ENERGIA. SUBUNIDADES: tras cada calculo se revisa cada subunidad (lo que cuelga de un hidrante: portalateral y laterales) contra la variacion de caudal admisible. La tolerancia se pasa a presion con el exponente del emisor y se reparte entre lateral y portalateral, 55 y 45 por ciento por defecto, cambiable en Parametros. Se comprueba la variacion de caudal que resulta con la ley de cada emisor, tambien con demanda fija; la presion de entrada que necesita la subunidad; y cuanto podria medir el lateral con su diametro. Nueva pestana Subunidades en el panel Resultados y seccion en la memoria. El lateral se dimensiona ahora con su parte y no con la admisible entera. CURVA Q-H: cada emisor del catalogo puede llevar la tabla presion-caudal de su ficha, que se pega desde Excel o un PDF; el caudal sale de ella en el solver, en el reparto PDA con EPANET, en el dimensionado y en la revision de subunidades, y el dialogo dice entre que presiones regula. COSTOS Y ENERGIA: precios por metro de cada tuberia, tarifa, horas, tasa y vida util en Parametros; inversion, energia al ano, costo anual equivalente y el diametro economico de cada tramo de la conduccion, contando la energia solo cuando el tramo esta en la ruta critica de cada turno. Aplicar los economicos los pone en la capa con Ctrl+Z. Nueva pestana Costos. Ademas: al leer la red, el precio del catalogo manda sobre el que la capa guardo al dibujar, para que un precio nuevo llegue a los tramos ya dibujados; y el indice del catalogo que completa cada tramo ya no se rehace a cada tramo cuando el catalogo del proyecto y el de norma se alternan. 1625 pruebas.

## 0.29.1

ARREGLO: LA PRESION NOMINAL Y EL GOLPE DE ARIETE NO VEIAN LA CLASE DE LA TUBERIA. La capa de tramos guarda material, clase, nominal y diametro interior, pero no la presion nominal ni el diametro exterior, y al leer la red se rellenaban con cero y con el interior. Asi la verificacion decia que ninguna tuberia tenia clase conocida y el golpe de ariete no encontraba espesor de pared, aunque el tramo dijera PE 80 PN 8. Ahora cada tramo se completa con su ficha del catalogo, buscada por material, clase y nominal (tambien con el texto relleno del formulario, PN 08.0 o 050 mm); lo editado en la capa manda. Fuera del catalogo, la presion nominal se lee del texto de la clase. 1582 pruebas.

## 0.29.0

FINCAS GRANDES, AVISOS VISIBLES, VENTOSAS Y PURGAS. LATERAL EQUIVALENTE: en Modelo del lateral, cada lateral puede ser un solo tramo con un nodo al final que lleva todos sus emisores; la perdida se calcula con la longitud hidraulica F por L, con el factor de Christiansen calculado tramo a tramo (vale con el primer emisor a media separacion y con laterales recortados). Con demanda fija da la misma presion que el modelo emisor a emisor, y con emisores por presion difiere centimetros; una subunidad de 9 000 emisores pasa de 9 121 nodos a 181. Tras calcular se reconstruye el perfil de presiones de cada lateral equivalente, y la minima (a mitad de camino en un lateral que baja) manda en el estado del emisor y en el resumen. Las tablas, la uniformidad y el metrado cuentan los emisores reales de cada nodo, tambien los agrupados de antes, que se contaban como uno. AVISOS: los errores salen tambien en la barra de mensajes de QGIS, y los avisos cuando el panel no se ve. VENTOSAS Y PURGAS: nueva accion que recorre la conduccion desde la fuente sobre el perfil del MDE y propone ventosas en puntos altos, a la salida de la bomba, en cambios de pendiente y cada 500 m, y purgas en puntos bajos y finales ciegos; deja una capa en el grupo Resultados y entra en el metrado y la memoria. 1579 pruebas.

## 0.28.0

LA SUCCION SE CALCULA Y EL NPSH SE COMPRUEBA EN CADA TURNO. LINEA DE SUCCION: en Parametros del proyecto, seccion Succion y NPSH, la succion se describe como un tubo con sus accesorios: diametro interior, longitud, material, valvula de pie con canastilla, codos de 90 grados, reduccion excentrica y valvula de compuerta, altura del eje sobre el agua (negativa si la bomba esta ahogada) y temperatura del agua; la altitud sale de la cota de la fuente. La perdida en la succion ya no es un numero fijo: se calcula con el caudal de cada turno, con la formula de perdida del proyecto, y entra asi en la ADT. Sigue pudiendo teclearse a mano. NPSH: Calcular ADT compara el NPSH disponible con el requerido de la curva en el punto de funcionamiento de la bomba en cada turno, porque la bomba cavita en el turno mas holgado, donde da mas caudal, y no en el de diseno; manda el punto de menos margen, con el mismo criterio de 0.5 m o 30 por ciento del requerido. Avisa si la succion pasa de 1.5 m/s o si el eje esta a mas de 6 m sobre el agua. En el panel Resultados, pestana Bomba, el grafico lleva las curvas de NPSH disponible y requerido y el margen; la memoria de calculo tiene la seccion Succion y NPSH; y la ventana de la ficha tecnica arranca con la succion del proyecto. 1552 pruebas.

## 0.27.1

PREDIMENSIONAR DICE LO QUE HACE, Y LOS MATERIALES YA NO SE CAMBIAN SOLOS. Al abrir o cerrar un proyecto, los desplegables de material de la conduccion y del portalateral volvian a la primera opcion, PE riego, porque no llevan dato y todas sus opciones se guardaban igual; con PE riego no hay diametros de conduccion y el predimensionado salia de cualquier material. Ahora se guardan con su nombre. Predimensionar dice cuantos tramos cambiaron de diametro, con sus ids, o que no cambio ninguno porque ya tenian el que pide la velocidad; antes, en ese caso, parecia que no hacia nada. Su ventana cuelga de la ventana principal y no del panel, que puede estar oculto detras del panel Resultados. Y un fallo dentro de cualquier accion de la barra se dice en Mensajes y queda en el Registro de mensajes de QGIS, pestana AGROFT Hidraulica, en vez de quedar en silencio. 1532 pruebas.

## 0.27.0

PREDIMENSIONAR ELIGIENDO QUE TUBERIAS. Predimensionar por velocidad pregunta ahora que se dimensiona: la tuberia de conduccion (matriz, secundaria e impulsion), los portalaterales y los laterales, con cuantos tramos tiene cada grupo y el material y la clase que se usaran. En goteo y microaspersion los laterales salen sin marcar, porque son manguera de 16 o 17 mm elegida de antemano y dimensionarlos por velocidad daria el diametro mas chico del catalogo; ademas son miles de tramos y dejarlos fuera hace el proceso mucho mas rapido. En aspersion salen marcados. El sistema se toma del diseno agronomico o, si no lo hay, del emisor que mas se repite. Lo elegido se recuerda y se guarda en el proyecto. El material y la clase salen de lo elegido en el panel para cada herramienta; antes se buscaba PE y PVC a secas, y con los catalogos ISO 4427 el diametro podia salir de cualquier material. El algoritmo de Procesos lleva el mismo parametro. 1529 pruebas.

## 0.26.3

PREDIMENSIONAR Y CALCULAR YA NO CONGELAN QGIS. Desde la 0.21 los resultados se escribian por el bufer de edicion, valor a valor: cada uno era un comando de deshacer y una senal que QGIS atendia, y con 9 000 tramos y diez campos eran cien mil. Ahora los resultados del calculo (presion, caudal, velocidad, perdidas, estado del emisor) van directo al proveedor en una sola llamada, salvo lo que el bufer tenga pendiente para ese mismo elemento y campo. El diametro elegido al predimensionar sigue yendo al bufer, para que Ctrl+Z lo deshaga, pero solo en los tramos donde cambia. Solo se escribe lo que cambia: volver a calcular sin tocar nada no escribe nada. Y las escrituras grandes en el bufer (el diametro de miles de tramos, los emisores de un portalateral) se hacen con las senales de la capa calladas y un solo aviso al final, que ademas hace que QGIS rehaga su indice de enganche. Los atributos se leen sin geometria. 1519 pruebas.

## 0.26.2

ARREGLO: EL GRAFICO DE LA BOMBA FALLABA AL PINTARSE. En el panel Resultados, pestana Bomba, una variable local del dibujo se llamaba igual que el modulo de colores del tema oscuro y lo tapaba; QGIS escribia UnboundLocalError en el registro cada vez que el grafico se repintaba. Se renombro, y una prueba pinta ahora el grafico a mano para que un error asi no vuelva a quedar escondido en paintEvent. 1510 pruebas.

## 0.26.1

EL PORTALATERAL YA NO CONGELA QGIS, Y EL PANEL RESULTADOS CABE. TELESCOPICO RAPIDO: con salidas cada 2 m (60 o mas segmentos) la programacion dinamica del portalateral telescopico acumulaba cientos de etiquetas por estado y tardaba casi un minuto. Ahora poda con dos cotas, la carga que falta y el costo que falta, y parte de una buena solucion inicial por relajacion lagrangiana; da el mismo optimo, comprobado contra la fuerza bruta, en menos de un segundo. Con 212 salidas y la clase de tuberia elegida, 0.1 s. PANEL RESULTADOS: cada pestana se desplaza por dentro, asi que acoplado bajo otros paneles ya no se sale por abajo; y el dimensionado del portalateral se escribe en el panel sin traerlo al frente, para no tapar el panel Diseno mientras se dibuja. TEMA OSCURO: los textos secundarios, los mensajes, los enlaces, las marcas del estado y el grafico de la bomba tienen su color para tema claro y para tema oscuro; antes el gris sobre gris casi no se leia. 1509 pruebas.

## 0.26.0

LOS RESULTADOS EN SU PROPIO PANEL, CON TABLAS QUE LLEVAN AL MAPA. PANEL RESULTADOS: acoplado junto al panel Diseno y con siete pestanas. Resumen: presion minima con enlace al emisor, uniformidad de emision, emisores fuera de banda con enlace a todos y caudal total, mas una tabla por sector con caudal, presiones extremas, variacion de presion, UE y emisores fuera de banda. Emisores y Tramos: una fila por elemento, que se ordena por cualquier columna (por numero, y los ids como se leen: E2 antes que E10), se filtra por texto, por sector y con Solo problemas, y lleva al elemento con doble clic; Seleccionar en el mapa selecciona lo que se ve y Exportar CSV lo guarda para Excel en castellano. Turnos: sectores, area, caudal, horario, ADT y potencia de cada turno, con el de diseno marcado. Bomba: desglose de la ADT, curva de la bomba con la del sistema y el punto de funcionamiento, y las bombas del catalogo que cumplen; Usar esta bomba pone la curva en el panel Diseno y en la bomba dibujada, con Ctrl+Z, y rehace la ADT. Verificaciones: presion nominal, golpe de ariete y DDA contra PDA. Informes: motor, etiquetas del plano, capas de resultados, metrado, memoria y .INP. Se abre solo al calcular y con Analisis, Panel de resultados. MENSAJES CON ENLACES: los ids de la red que salen en un mensaje son enlaces que llevan al elemento. Las tablas aguantan 50 000 emisores: se ordenan y filtran en menos de un segundo. 1504 pruebas.

## 0.25.0

LA BARRA POR FAMILIAS Y EL PANEL DISENO. BARRA: de veinte iconos del mismo verde a diez botones, cada familia con su color: dibujo en azul (Sector, Lateral, Portalateral, Tuberia), elementos en turquesa (bomba, reservorio, tanque, valvula, emisor), calculo en naranja y los menus de texto Proyecto, Edicion y Analisis. Sector, Elementos y Calcular son botones con desplegable: un clic repite la ultima accion elegida y el boton ensena la herramienta en curso. Verificar, Predimensionar, Calcular, Turnos, ADT y Comparar DDA y PDA pasan al boton Calcular. PANEL DISENO: el panel cambia con la herramienta activa y ensena solo lo que esa herramienta usa (el lateral, el portalateral con su lateral, la tuberia con el dibujo a medida, la curva de la bomba), con un boton Terminar. Sin herramienta ensena el estado del proyecto (capas, MDE, sectores, red, verificacion, calculo, ADT, presion nominal) y el siguiente paso con su boton. PARAMETROS DEL PROYECTO: los criterios de calculo, los datos de bombeo y el cabezal, el autoensamblado y los catalogos se mudan a un dialogo con secciones, en el menu Proyecto; Cancelar devuelve lo que habia y todo se sigue guardando en el .qgz. La pestana Resultados junta el motor, las etiquetas, el resumen y la ADT. De paso: al cerrar el proyecto se suelta la herramienta de dibujo y se olvidan los resultados del anterior, y una comparacion DDA y PDA que termina despues ya no se cuela en la memoria del proyecto nuevo. 1479 pruebas.

## 0.24.0

LOS PARAMETROS DEL DISENO VIAJAN EN EL PROYECTO. Hasta ahora lo que se tecleaba para disenar vivia solo en la memoria del plugin: al cerrar QGIS se perdia, y al abrir el proyecto en otra computadora se calculaba con los valores por omision sin que nadie lo notara. Ahora se guarda dentro del .qgz, como una entrada del proyecto: los criterios de calculo (modelo de emisor y de demanda, metodo de perdidas, velocidad maxima, variacion admisible, perdidas locales), el lateral, el portalateral y la tuberia de conduccion con su material, clase y diametro, la bomba con su curva (tambien el rendimiento y el NPSH de la ficha tecnica), los datos de bombeo y del cabezal, el MDE elegido, el diseno agronomico con su clima, las opciones de sectorizar y de siembra, el tanque y la valvula por omision, el tiempo de cierre del golpe de ariete y el desperdicio del metrado. Un catalogo de tuberias o de emisores cargado de un archivo viaja tambien, para que el proyecto no dependa de ese archivo; los de fabrica no se guardan. Al abrir el proyecto todo vuelve a su sitio y el diseno agronomico aceptado se recalcula; al cerrarlo, el panel vuelve a los valores de un proyecto nuevo, y un proyecto de antes de esta version se abre con esos valores, no con los del proyecto anterior. Abrir un proyecto no lo deja marcado con cambios: solo se escribe cuando algo cambia de verdad. Lo que ya no existe (un diametro que salio del catalogo) se avisa en Mensajes y no impide abrir el proyecto. 1449 pruebas.

## 0.23.0

LA BOMBA SALE DEL TURNO MAS EXIGENTE, Y CADA EMISOR CON SU PRESION. ADT POR TURNO: con los turnos calculados, Calcular ADT toma la de cada turno sobre su propia red recortada y elige como turno de diseno el que mas potencia pide a la bomba (caudal por altura), no el de mas caudal ni el de mas altura por separado; muestra la tabla de todos los turnos y el caudal y la altura maximos. SELECCION DE BOMBA: las electrobombas Pedrollo serie F que cumplen en todos los turnos, cruzando cada curva con la resistente de cada turno: dan el caudal en el mas justo, no se pasan de un 30 por ciento en el mas holgado y su motor aguanta; ordenadas por potencia. Van al panel y a la memoria de calculo. PDA POR EMISOR: EPANET fija una sola presion requerida para toda la red; cuando hay emisores con minimos distintos, el plugin resuelve la red en DDA y reparte el caudal con la ley de cada emisor hasta que no cambia (cinco o seis pasadas), y coincide con el solver interno dentro de 0.01 L/h; vale tambien para redes con mallas. 1425 pruebas.

## 0.22.0

COMO TRABAJA CADA EMISOR. ESTADO EN EL MAPA: cada emisor guarda el porcentaje de su caudal nominal que entrega (q_pct) y su estado frente a su banda de presion (estado_em: bajo minimo, en rango, sobre maximo); la capa Estado de los emisores los pinta en rojo, naranja o verde y reemplaza a la de emisores por debajo de su presion, que solo miraba un lado. SOBRE EL MAXIMO: aviso tras cada calculo cuando un emisor pasa de su presion maxima, con el peor caso y los afectados. UNIFORMIDAD DE EMISION: la de Keller y Karmeli, con el CV de fabricacion del catalogo y los emisores por planta del diseno agronomico, para goteros y microaspersores; con autocompensantes es la que dice algo, porque el CU hidraulico sale 100 %. COMPARAR DDA Y PDA: la misma red por demanda y dependiente de la presion, con el caudal que falta por sector; en segundo plano y en la memoria de calculo. 1409 pruebas.

## 0.21.1

LAS VALVULAS CON SU NOMBRE EN CASTELLANO. La lista de tipos de valvula, el formulario de atributos, el metrado y los avisos usan ahora el nombre completo de cada valvula, con la sigla de EPANET delante: PRV (Valvula Reductora de Presion), PSV (Valvula de Mantenimiento de Presion), FCV (Valvula de Control de Caudal), PBV (Valvula Rompedora de Presion), TCV (Valvula de Regulacion por Estrangulamiento), GPV (Valvula de Proposito General) y PCV (Valvula de Control Posicional). Van en el orden en que las presenta EPANET, no en el orden interno del plugin. 1383 pruebas.

## 0.21.0

OCHO MEJORAS DE UNA VEZ. PRESION NOMINAL: cada tuberia se compara con la presion de su clase en marcha y con la red parada y la bomba en cierre, que es la presion que nadie mira y la que revienta la parte baja de una finca con desnivel; sale en Verificar y tras cada calculo. GOLPE DE ARIETE: celeridad de Korteweg por material, Joukowsky o Michaud segun la maniobra sea rapida o lenta, y tiempo de parada de la bomba por Mendiluce, sobre la conduccion principal; avisa si pasa la clase de la tuberia o si la depresion baja a riesgo de cavitacion. METRADO: tuberias por material, clase y diametro, emisores, valvulas, bombas y accesorios estimados por la topologia y los angulos del dibujo (tees, codos, reducciones, conectores y finales de lateral), por sector y con costo; se guarda en .xlsx, escrito sin dependencias, o en .csv para Excel en espanol. MEMORIA DE CALCULO: criterios, diseno agronomico, red, resultados, turnos, ADT, presion nominal, golpe de ariete y metrado en PDF u ODT, que Word abre y deja editar. CTRL+Z: las ediciones del plugin pasan por el bufer de edicion de QGIS; cada accion es un solo paso de deshacer con su nombre, y deshacer en la capa de nodos deshace tambien en la de tramos. Antes de calcular se guardan las ediciones pendientes. SEGUNDO PLANO: EPANET corre en una tarea de QGIS y el mapa sigue respondiendo. PROCESOS: cinco algoritmos en la caja de Procesos (calcular, predimensionar, presion y ariete, metrado, memoria) para lotes y el modelador. Y EL CODIGO, ORDENADO: plugin.py pasa de 3140 lineas a un esqueleto de 500, con las acciones repartidas por tema en acciones/; el historial completo de cambios se muda a CHANGELOG.md. 1380 pruebas, que pasan igual con epyt que con owa-epanet.

## 0.20.2

EPANET CON EPYT YA NO SE CALLA LOS ERRORES. epyt, que es el motor que el plugin recomienda en Windows, no lanza excepciones cuando EPANET se queja: emite warnings de Python, y el plugin los tenia apagados. El resultado era el peor posible: un archivo que EPANET rechazaba con Error 200 salia como calculo correcto, sin un solo mensaje, y ninguno de sus avisos (una valvula que no alcanza a dar su caudal, una red que no llega a equilibrarse) llegaba nunca al panel. Ahora se recogen todos y se muestran con la misma forma que con owa-epanet o el ejecutable. Tambien se recoge el error concreto que epyt imprime en la consola de QGIS, el que nombra al culpable (Error 219: valvula mal conectada a V1...), que antes solo veia quien tuviera abierta la consola de Python. TRES FALLOS DE EPYT QUE TUMBABAN EL CALCULO. Pedirle la serie hidraulica completa lo obligaba a traducir el estado de cada tramo a texto, y esa traduccion reventaba con una FCV que no da su caudal: ahora se piden solo presion, carga, demanda, caudal y velocidad, que es lo que se usa. Al abrir el archivo, epyt leia de antemano las propiedades de toda la red y esa lectura reventaba sin ningun nudo de consumo, como en dos depositos unidos por una conduccion: ahora abre el archivo sin esa lectura, que ademas no hacia falta. Y si epyt no encuentra el archivo llama a sys.exit(), que no es una excepcion comun y podia cerrar QGIS entero: ahora se convierte en un fallo del calculo. LAS PRUEBAS PASAN POR EPYT. Como la deteccion prefiere owa-epanet, en una maquina con los dos la suite nunca probaba epyt, y por eso nada de esto salio antes. tests/test_motor_epyt.py fuerza epyt en cada caso. De paso, las pruebas de siembra del ciclo de vida se saltan si falta shapely en vez de dar 19 errores. 1249 pruebas, que pasan igual con epyt que con owa-epanet.

## 0.20.1

LOS DOS ICONOS, SIN LA DIAGONAL. «Sectorizar un lote» y «Lineas y plantas del cultivo» llevaban encima, en diagonal y en naranja, la linea de referencia que se dibuja para usarlos. Tenia su logica, porque es el gesto con el que se maneja la herramienta, pero a 24 pixeles esa diagonal no se lee como una linea de referencia: se lee como la barra de «prohibido», que es justo lo contrario de lo que dice un boton que sirve. Quedan el lindero con su rejilla y el lindero con sus plantas, que es lo que cada herramienta produce. De paso, las plantas del icono de siembra se corrieron un poco hacia adentro: la de la derecha se salia del lindero por dos decimas de milimetro, que a tamano de barra se veia como un borron sobre el marco. 1239 pruebas.

## 0.20.0

EL MARCO DE PLANTACION, EN UNO, VARIOS O TODOS LOS SECTORES. La ventana trae ahora arriba la LISTA DE SECTORES CON CASILLAS, con la superficie, el cultivo y el retiro de cada uno, marcado el del primer clic y con botones «Todos» y «Ninguno». Sembrar la finca entera es un caso tan normal como sembrar un lote, y obligar a repetir el gesto veinte veces era la forma mas segura de que nadie lo usara. La cuenta de abajo sigue a lo marcado, asi que antes de aceptar se ve cuantas plantas salen en total. DOS MANERAS DE REPARTIR EL REPLANTEO, a elegir en la ventana. REJILLA CONTINUA: un solo replanteo sobre el marco que envuelve a todos los sectores elegidos, y cada uno se queda con el trozo que le toca, de modo que las filas siguen de largo de un lote al siguiente y solo las corta el lindero; es la linea de vista que uno espera al mirar una palmera a doscientos metros, y lo que se ve en una plantacion con calles internas. CADA SECTOR DESDE SU LINDERO: cada uno mide sus distancias al borde desde su propio lindero, para lotes independientes con caminos por medio. LO QUE TRAE CADA SECTOR MANDA sobre lo de la ventana: si en la capa dice que se retiran 3 m del lindero es porque alli hay un dren o un camino, y eso no lo sabe quien teclea un numero para toda la finca; igual con el cultivo. El retiro y el cultivo de la ventana valen para los sectores que no traigan nada guardado. Cada linea y cada planta llevan el SECTOR al que pertenecen, que es de donde salen luego el hidrante y el turno, y la densidad que vuelve al diseno agronomico es la del CONJUNTO: todas las plantas contadas entre todas las hectareas elegidas, de modo que un lote con mucho retiro baja la media, que es lo que tiene que pasar cuando lo que se calcula es el caudal de la bomba. EL AREA DE LA DENSIDAD ES LA DEL SECTOR ENTERO y no la sembrada: el hidrante riega el sector, no solo la parte plantada, y si se descontara el retiro la densidad volveria a ser la del marco y el retiro dejaria de verse en el caudal. DE PASO, DOS ARREGLOS DE RENDIMIENTO QUE VENIAN DE ANTES. La cuenta previa ya no replantea: saber cuantas plantas caben es una division, y hacerla aparte permite decir que un marco no cabe ANTES de reservar memoria. Un marco de cinco kilometros con cinta de riego da cincuenta millones de posiciones, y construirlas para luego decir que son demasiadas eran cinco segundos y dos gigas, que dentro de QGIS no es un aviso sino un cuelgue; la misma prueba que lo comprueba tardaba eso y ahora tarda milesimas. Y de una rejilla continua solo se construye lo que cae dentro de cada lindero, asi que el camino entre dos lotes no se replantea para tirarlo despues y dos huertos a un kilometro no disparan el tope por la superficie que hay entre ellos. La cuenta rapida se contrasta contra el replanteo en decenas de combinaciones de marco, separacion y distancia al borde: son dos caminos al mismo numero y si se separan, la ventana prometeria una cosa y el mapa daria otra. UN FALLO VIEJO QUE DESTAPO LA PRUEBA NUEVA: cuando el primer clic no cae dentro de ningun sector se busca el sector BAJO EL TRAZO, y a esa busqueda se le pasaban puntos de QGIS donde espera pares de numeros, asi que reventaba con «object is not subscriptable» justo en el caso que esa rama existe para resolver. Estaba asi en Sectorizar desde la 0.14.0 y nunca salto porque nadie empieza la linea fuera del lote a proposito. Ahora, ademas, el trazo fuera de todo sector ya no es un error: la ventana se abre igual, sin nada marcado, y los sectores se eligen en la lista. 1239 pruebas, 45 mutaciones comprobadas de lo nuevo.

## 0.19.0

LINEAS Y PLANTAS DEL CULTIVO. Nueva herramienta en la barra. El marco de plantacion es el plano que se lleva al campo —por donde van las lineas, a que distancia queda cada planta y cuantas hay de verdad— y el riego se dibuja encima: el lateral va por la linea de plantas y el gotero al pie de cada una, asi que tenerlo en el proyecto ahorra medirlo dos veces. Se dibuja con dos clics una LINEA DE REFERENCIA dentro del sector, como en Sectorizar, y todo el marco sale paralelo a ella; la ventana pide marco (rectangular o tresbolillo), separacion entre lineas, separacion entre plantas, y las dos distancias al borde. LAS DOS DISTANCIAS VAN POR SEPARADO porque son dos cosas distintas: una se mide a traves de las filas y la otra a lo largo de ellas, y en un marco de 9 x 7.8 obligarlas a coincidir descuadra una de las dos; vienen a media separacion, que es lo que se replantea en campo. La ventana ensena la cuenta ANTES de hacerla —«hasta 1 480 plantas en 37 lineas»— y va con «hasta» a proposito: es la cuenta del marco entero y el lote nunca llena su rectangulo. Del tresbolillo se dice tambien lo que NO hace: con las mismas dos separaciones no mete mas plantas, la densidad es identica y lo que cambia es la distancia entre vecinas de filas contiguas; el boton «Tresbolillo equilatero» pone la separacion entre filas en sen(60) por la separacion entre plantas, la cuenta que todo el mundo hace a mano y casi nadie recuerda (9 m entre plantas piden 7.79 entre filas). Se escriben dos capas en el mismo GeoPackage, riego_lineas_siembra y riego_plantas, y cada una se puede apagar: con cien mil plantas, la capa de lineas sola ya sirve para replantear y pesa mil veces menos. EL RECORTE LO HACE GEOS y el retiro del sector se aplica ENCOGIENDO el poligono, que es lo que de verdad significa «a tantos metros del borde» en un lote que no es un rectangulo. LAS PLANTAS NO SE PRUEBAN UNA A UNA contra el poligono: serian cien mil pruebas de punto en poligono y no hacen falta, porque la linea ya esta recortada y cada trozo dice entre que distancias hay terreno, asi que basta comparar numeros —en una finca de treinta hectareas, un segundo en vez de varios minutos—. La PRUEBA si las comprueba una a una con shapely: el atajo tiene que dar el mismo resultado que la pregunta directa. EL PUENTE CON AGRONOMIA VA EN LOS DOS SENTIDOS: la ventana abre con el marco que ya haya puesto en Agronomia, y al sembrar le devuelve la DENSIDAD REALMENTE CONTADA. No es cosmetico: en un lote irregular el recorte se come mas del diez por ciento de lo que promete el marco, y esa cifra multiplica al caudal por planta, o sea al caudal de la bomba. La dosis de cada planta no cambia, porque su marco sigue siendo el mismo; lo que cambia es cuantas hay que regar a la vez. La ventana lo dice —«86 plantas/ha contadas en el plano (el marco daria 100)»— y lo olvida en cuanto alguien cambia el marco a mano: unas plantas contadas con 10 x 10 no describen un 9 x 9. De paso, la ventana de Agronomia YA NO SE VACIA AL CERRARSE, clima incluido: rellenar doce meses de lluvia para que se borren al cerrar es de las cosas que hacen que un calculo se haga una sola vez. UN FALLO VIEJO QUE DESTAPO LA PRUEBA NUEVA: cuando el primer clic no cae dentro de ningun sector se busca el sector BAJO EL TRAZO, y a esa busqueda se le pasaban QgsPointXY donde espera pares de numeros, asi que reventaba con «object is not subscriptable» en vez de encontrar el lote. Estaba asi en Sectorizar desde la 0.14.0 y nunca salto porque solo ocurre empezando la linea justo fuera del lindero. 1207 pruebas, 19 mutaciones comprobadas de lo nuevo.

## 0.18.0

DOS ARREGLOS DEL CALCULO, DE CARA A LAS CINTAS DE RIEGO. PRIMERO: la perdida de la conexion del emisor se calculaba SIEMPRE con Hazen-Williams aunque el proyecto estuviera en Darcy-Weisbach. En una cinta de 16 mm con emisores cada 10 cm daba 6.92 m donde Darcy-Weisbach da 7.67, un 10 % de menos, y sobre todo metia dos leyes de friccion distintas dentro de la misma suma, que no se sostiene. Ahora sigue al metodo del proyecto, y la longitud equivalente se puede pasar a mano cuando el fabricante la publique, en vez de quedarse con la de la tabla. A las separaciones de una cinta esto no es un detalle: con 0.10 m equivalentes por emisor cada 10 cm, el lateral se comporta como si midiera el DOBLE, y en una cinta de 60 m la perdida pasa de 2.33 a 3.93 m y el CU de 96.7 a 93.5 %. SEGUNDO: AVISO CUANDO HAZEN-WILLIAMS SE QUEDA FUERA DE RANGO. Se ajusto con agua en tuberias de abastecimiento, turbulentas y de diametro grande; en un lateral el Reynolds baja tanto que se separa de Darcy-Weisbach, y lo hace POR DEBAJO. Medido sobre una cinta de 13.8 mm: a Re 51 000 coinciden, a Re 13 900 da un 11 % menos, a Re 3 800 un 22 % menos y en laminar franco un 67 % menos. Ese es el lado peligroso, porque una perdida subestimada es una presion de entrada subestimada. El aviso sale en dos sitios: al verificar un lateral, con su propio caudal, y al verificar la red ya calculada, listando las tuberias y nombrando la peor con su desvio. Se avisa por el DESVIO REAL y no por el diametro, con un umbral del 10 %: una tuberia de 32 mm a buena velocidad no merece ruido, la misma con el caudal de un lateral si. Nunca bloquea el calculo. UN HALLAZGO AL PROBARLO: el desvio NO es monotono con el caudal. El peor caso no esta en el caudal mas pequeno sino en la banda de transicion, entre Re 2300 y 4000, donde el plugin interpola entre laminar y turbulento; mas abajo vuelve a dispararse. La primera version de la prueba exigia monotonia, o sea una propiedad que el modelo no tiene, y hubo que corregir la prueba y no el codigo. La prueba de que la conexion sigue al metodo se hace por una PROPIEDAD y no repitiendo la formula: con el mismo caudal y diametro, el tramo recto y las conexiones se multiplican por exactamente el mismo factor al cambiar de formula, asi que la perdida total con Darcy tiene que ser la de Hazen-Williams por ese factor. Si las conexiones se quedaran atras, el cociente saldria menor. 1141 pruebas, 82 mutaciones comprobadas.

## 0.17.3

LA FLECHA, SOLO EN LAS TUBERIAS. Una bomba y una valvula son tramos en EPANET, pero en el plano son dos nodos casi pegados con su propio simbolo encima —el circulo y el corbatin—, asi que la flecha les caia justo sobre el icono y tapaba lo unico que los identifica. Ahora la capa de sentido del flujo las deja fuera; el sentido en esos dos elementos se lee en la tuberia que entra y en la que sale. EL FILTRO SE COMPRUEBA EJECUTANDOLO: no es una expresion de QGIS sino el subsetString de la capa, que resuelve el proveedor —SQLite en un GeoPackage—, asi que la prueba lo corre con SQLite sobre una tabla de tramos de mentira en vez de mirar si la cadena «parece» correcta. Eso destapo el fallo clasico de SQL antes de que llegara al mapa: «NULL NOT IN (…)» no es cierto, es NULL, de modo que un tramo SIN TIPO —los hay en proyectos de versiones anteriores y en lo que se dibuja a mano— se habria quedado sin flecha sin que nadie entendiera por que. Lleva su guardia y una prueba. Los dos tipos excluidos se contrastan ademas contra el enumerado del modelo, para que no se separen si algun dia cambia. 1119 pruebas, 73 mutaciones comprobadas.

## 0.17.2

CORRECCION: LA FLECHA NO SEGUIA LA DIRECCION DE LA TUBERIA. Salia girada un cuarto de vuelta respecto del tramo, y en los tramos con caudal negativo, un cuarto de vuelta MAS media vuelta. La causa es un convenio que di por supuesto: una «linea de marcadores» le pasa al simbolo el angulo del tramo medido DESDE EL ESTE, no desde el norte. El dardo se dibujo apuntando hacia arriba, que es el angulo cero de un marcador suelto, y sobre una linea eso son 90 grados de mas. Se ve en el propio QGIS: su punta de flecha de fabrica —la forma ArrowHead— esta definida apuntando a +x, y es por esto. Ahora el dardo se dibuja APUNTANDO A LA DERECHA y queda alineado con la tuberia; la media vuelta del caudal negativo sigue como estaba. La prueba de la forma, que lee el SVG generado en vez de fiarse de la intencion, pasaba con el dardo hacia arriba porque comprobaba justo lo que yo creia correcto: ahora exige que la punta sea el vertice mas a la derecha y que este en el eje horizontal, y se comprobo volviendo a poner el dibujo de la 0.17.1 para ver que falla. 1113 pruebas, 68 mutaciones comprobadas.

## 0.17.1

LA FLECHA DEL SENTIDO, CON PUNTA DE DARDO. La punta de flecha pasa a ser un dibujo propio del plugin y no la forma de fabrica de QGIS: un DARDO CON LA COLA ENTRANTE, dos barbas y una muesca hacia el centro, al modelo que paso el usuario. La muesca es lo que hace que la figura se lea como un sentido y no como un triangulo suelto, y le da ademas un eje claro cuando gira con la tuberia. Va en el verde azulado del modelo y a 3 mm, con el contorno oscuro fino que ya llevan los demas simbolos: sobre la copa de una palma, que es de ese mismo verde, el contorno es lo unico que la separa del fondo. El dardo se dibuja en resources/simbolos/flecha.svg, lo genera gen_simbolos.py como los demas simbolos del mapa, y lleva los colores como param(fill) y param(outline) para poder recolorearlo sin duplicar el archivo. APUNTA HACIA ARRIBA a proposito, que es el angulo cero de QGIS, y si en alguna version saliera girada hay una sola constante que corregir (GIRO_BASE_FLECHA), no una expresion que rehacer. Si faltara el SVG se cae a la punta de fabrica: la simbologia nunca puede impedir ver el sentido del flujo. La forma se comprueba leyendo el SVG que se genera y no la intencion del codigo: que la punta sea el vertice mas alto, que este en el eje, que las dos barbas queden simetricas, que la muesca quede POR ENCIMA de ellas —si no, es un triangulo— y que el dibujo quede centrado en el lienzo, porque QGIS ancla el simbolo en el centro y descentrado no caeria en el medio del tramo. 1113 pruebas, 64 mutaciones comprobadas.

## 0.17.0

CUADRO FLOTANTE CON LA MEDIDA, JUNTO AL CURSOR. Al dibujar la tuberia de conduccion aparece ahora un cuadro pegado al cursor con lo que se esta tecleando, el AZIMUT del segmento en curso y, en cuanto hay mas de un tramo, el TOTAL acumulado. Es la entrada dinamica de un CAD: el numero se lee donde esta mirando el ojo, que es la punta del cursor, y no en la barra de estado, a un palmo y en letra pequena; con la mano en el raton y el numero en la otra punta de la pantalla, teclear una medida obliga a mirar dos sitios a la vez. La linea grande cambia sola: lo tecleado si hay algo a medio escribir, la medida fija si esta puesta, y si no, lo que mide el segmento. Debajo, el recordatorio de las teclas, que tambien cambia con lo que se puede hacer en ese momento. EL CUADRO NO RECIBE NI TECLADO NI RATON: las teclas las sigue capturando la herramienta del mapa, que es donde ya estaban probadas; robar el foco habria sido la forma mas rapida de romper Esc y Retroceso, que es lo que se usa para corregirse. Junto al borde del lienzo se da la vuelta en vez de quedar medio cortado, que es justo cuando se dibuja hacia fuera del mapa. Al terminar el trazo se esconde y al soltar la herramienta se desmonta: un cuadro huerfano encima del mapa no se podria cerrar de ninguna forma. AL ACTIVAR LA HERRAMIENTA EL FOCO DEL TECLADO PASA AL LIENZO: si el usuario venia de teclear en el panel, las cifras se quedaban alli y teclear sobre el mapa no hacia nada, que es el tipo de fallo que se achaca a que «no funciona». DOS HUECOS DE LOS DOBLES DE PRUEBA, los dos del mismo tipo —el doble contestaba menos que el original y dejaba pasar codigo rendido en silencio—: el lienzo simulado era un QObject donde QGIS tiene un QWidget, asi que ningun widget podia colgar de el; y al QgsMapTool simulado le faltaba activate(), que el de verdad si tiene. 1110 pruebas, 59 mutaciones comprobadas.

## 0.16.2

EL DIBUJO A MEDIDA, DONDE SE VE, Y TECLEANDO LA DISTANCIA SOBRE EL MAPA. En la 0.16.0 «Longitud por vertice» quedo al final del grupo «Tuberia de conduccion», tres grupos mas abajo en la pestana Dibujo: estaba, pero no lo encontraba nadie. Ahora tiene su PROPIO GRUPO, «Dibujo a medida (tipo CAD)», el primero de la pestana, con las teclas explicadas debajo. Y sobre todo: LA DISTANCIA SE PUEDE TECLEAR MIENTRAS SE DIBUJA, que es como se trabaja en AutoCAD y lo que de verdad se estaba pidiendo. Con la herramienta de conduccion activa se apunta la direccion con el raton, se escriben los metros y se pulsa INTRO: el vertice cae a esa distancia exacta, sin preparar nada antes. La medida tecleada manda sobre la del panel y se queda para los clics siguientes; teclear otra la cambia y teclear 0 e Intro la suelta. Mientras hay algo a medio escribir, RETROCESO borra cifras y ESC descarta lo escrito, en vez de quitar el ultimo vertice y cancelar el dibujo: perder el trazo entero por corregir una cifra seria intolerable. Sin nada tecleado, las dos teclas siguen haciendo lo de siempre. Se admite coma y punto decimal, porque en el teclado numerico esta la coma. Al terminar el trazo se olvida lo tecleado y vuelve a mandar el panel, que es lo que esta a la vista. UN HUECO DE LOS DOBLES DE PRUEBA: el lienzo simulado devolvia None en scene(), donde QGIS devuelve una escena, y eso hacia reventar limpiar() en cuanto el trazo tenia marcadores, o sea siempre. 1091 pruebas, 47 mutaciones comprobadas.

## 0.16.1

LAS ETIQUETAS, EN LA PESTANA DE ANALISIS DEL PANEL. En la 0.16.0 quedaron solo en el menu Analisis de la BARRA, y se habian pedido en la PESTANA de analisis del panel, que es donde se mira despues de calcular: es el momento en que uno quiere ver los numeros sobre el mapa. Ahora el panel trae un grupo «Etiquetas del plano» con tres cosas: una linea que dice lo que hay puesto («Tramos: Caudal (L/s), Velocidad (m/s); nodos: Presion; con flechas de sentido»), la casilla de la FLECHA DEL SENTIDO, que se aplica al momento porque es lo que mas se enciende y se apaga y no puede costar abrir una ventana, y el boton «Elegir que se etiqueta...», que abre la misma ventana que el menu: dos puertas, un solo sitio que mantener. La entrada del menu sigue donde estaba. Dos detalles que salieron al cablearlo: la casilla NO reemite cuando el plugin la pone al reflejar lo guardado (si no, cada cambio se aplicaria dos veces), y el resumen solo pone en mayuscula la primera letra, porque capitalize() dejaba «caudal (l/s)» donde dice «Caudal (L/s)». 1079 pruebas, 39 mutaciones comprobadas.

## 0.16.0

ETIQUETAS SOBRE EL PLANO, FLECHA DE SENTIDO Y DIBUJO A MEDIDA. Tres cosas pedidas desde el campo. ETIQUETAS (Analisis > Etiquetas y sentido del flujo...): se escriben los numeros encima de los elementos del grupo Resultados, que es como se revisa un plano de verdad; hasta ahora eso solo estaba en la tabla de atributos y habia que pinchar elemento por elemento. En las tuberias: id, caudal, velocidad, longitud, diametro comercial, diametro interior, perdida de carga, gradiente y material. En los nodos: id, presion, carga piezometrica, cota, demanda, caudal emitido y presion nominal del emisor. Vienen marcados caudal y velocidad en las tuberias y presion en los nodos, letra de 7 puntos con HALO BLANCO, las dos cosas ajustables. Van sobre las capas del grupo y no sobre las de diseno: el plano con el que se dibuja se queda limpio. Se aplican sobre el grupo ya publicado SIN REHACERLO, porque rehacerlo pierde lo que el usuario tenga encendido, y se vuelven a poner solas en cada calculo. Se recuerdan entre proyectos, en el perfil de QGIS: son una costumbre de quien dibuja, no un dato del riego. UN DATO QUE FALTA NO BORRA LA ETIQUETA ENTERA: en QGIS el operador || devuelve NULL si alguno de sus lados es NULL, asi que una tuberia sin velocidad calculada dejaria de ensenar tambien su caudal, y en pantalla eso se lee como «aqui no pasa agua»; cada dato va en su propio condicional y las piezas se juntan quitando antes las vacias. El caudal se etiqueta en MAGNITUD: el signo lo dice la flecha. La expresion esta a la vista en la ventana y se puede copiar al editor de etiquetas de la capa, para quien quiera otro redondeo o otra unidad. FLECHA DE SENTIDO: el «Flow arrow» de EPANET, una punta de flecha en el punto medio de cada tramo, en SU PROPIA CAPA del grupo y encima de la que se este mirando, de modo que el sentido se ve sin cambiar de vista. Gira con la linea y, con caudal NEGATIVO, se le suman 180 grados, que es el caso en el que leer el signo en la tabla se presta a equivocarse; el giro va por propiedad definida por datos, asi que se recalcula en cada calculo sin tocar el estilo. La capa lleva filtro: solo los tramos con caudal, porque una flecha sobre un tramo cerrado diria que por ahi va agua. LONGITUD FIJA AL DIBUJAR LA CONDUCCION: en el panel, «Longitud por vertice»; con 0 se dibuja a pulso como siempre, y con un numero cada clic deja un tramo de esa longitud EXACTA en la direccion del raton, que es el dibujo de replanteo: la direccion se apunta y la medida la pone el numero. El primer vertice es libre y se engancha, porque es el que ancla la conduccion a la fuente; CTRL libera un vertice y devuelve el enganche, que hace falta para cerrar en un nodo que ya existe porque un hidrante no cae a una distancia redonda; MAYUS ajusta la direccion a multiplos de 15 grados, la misma tecla y el mismo paso que en la linea de referencia de Sectorizar. Con la restriccion activa el enganche se descarta en los vertices restringidos a proposito: si un nodo a 12 pixeles pudiera ganarle a los 100 m pedidos, la longitud dejaria de ser fija sin que se viera en pantalla. Las cuentas de azimut pasan de core.sectorizar a core.geometria, que es de donde las usan ahora las dos herramientas: duplicar la conversion en dos modulos es la forma mas segura de que un dia dejen de coincidir. VERIFICACION: la expresion de las etiquetas se comprueba evaluandola APARTE, con un interprete de format_number, concat, coalesce y los arrays escrito de la documentacion de QGIS, en vez de preguntarle al propio codigo que texto sale; y hay una prueba que exige que cada campo del catalogo EXISTA en la capa, porque un nombre mal escrito no da error en QGIS, da una etiqueta vacia y eso se confunde con «no hay dato». Los dobles de prueba llevan ahora el etiquetado y los simbolos con los mismos nombres de metodo que QGIS: el codigo envuelve esas llamadas en try —una etiqueta no puede tumbar el plugin—, asi que un doble al que le falte un metodo haria que la prueba pasara viendo como el codigo se rinde en silencio. 1074 pruebas, 33 mutaciones comprobadas.

## 0.15.1

LINEAS MAS FINAS EN LA VISTA DE DIAMETROS. El grosor de la linea se calcula ahora con el diametro dividido entre 3: coalesce(scale_linear("di_mm"/3, 10, 300, 0.3, 3.0), 0.5). Cambia dos cosas. La primera, que se ve: sobre una ortofoto una linea de 3 mm tapa la parcela que hay debajo, y con el diametro en bruto una matriz de 315 mm salia asi. La segunda no se veia y era peor: el dominio de la escala acaba en 300, asi que TODA tuberia de mas de 300 mm interiores salia con el mismo grosor maximo. El catalogo llega a 475 mm, de modo que 315, 355, 400 y 450 se pintaban iguales, y justo en la matriz, que es donde interesa ver por donde va el grueso del caudal, el grosor dejaba de decir nada. Dividiendo entre 3 el dominio cubre hasta 900 mm y el catalogo entero se distingue. Las dos expresiones de ancho, la del diametro y la del caudal, pasan a ser constantes con nombre (EXPR_ANCHO_DIAMETRO, EXPR_ANCHO_CAUDAL) para poder comprobarlas: las pruebas evaluan la misma cadena que se le entrega a QGIS con un scale_linear escrito aparte segun su documentacion, acotado al dominio, en vez de preguntarle al propio codigo cuanto mide la linea. Se fija tambien lo que protege el coalesce: un tramo sin diametro interior, una valvula por ejemplo, devuelve NULL, y una propiedad definida por datos que devuelve NULL pinta grosor cero, o sea invisible. 991 pruebas.

## 0.15.0

CALLES Y CARRETERA AL SECTORIZAR. La ventana pide ahora, opcionalmente, el ancho de las calles en los dos sentidos —las que corren en la direccion de la linea y las que la cruzan— y las descuenta de los sectores. LA SUPERFICIE QUE SE PIDE ES LA DEL SECTOR SEMBRADO, sin la calle: es la que manda para la dosis y para el caudal del hidrante, y es la que se lee en la etiqueta del plano, asi que la rejilla se separa lo necesario para que, quitadas las calles, quede lo pedido. Las calles solo se comen media anchura a cada lado de los cortes INTERIORES: el borde del marco no es una calle, es el lindero. LAS CALLES SE GUARDAN EN SU PROPIA CAPA (riego_calles, en el mismo GeoPackage) con tipo, direccion, ancho, largo y superficie: sirve para el metrado de afirmado y para trazar la matriz por ellas. Se puede desactivar. El total de superficie es la UNION y no la suma, porque dos calles que se cruzan comparten el cuadrado del cruce: sumarlas lo contaba dos veces. CARRETERA PRINCIPAL: se puede trazar sobre el mapa al aceptar la ventana, o tomar de una capa de lineas ya cargada (con la opcion de usar solo lo seleccionado, porque una capa de vias puede traer media region). Se resta del lote ANTES de la rejilla, de modo que los sectores nacen ya a cada lado y no partidos despues, y se guarda como una calle mas. Su corredor se hace con extremos planos y juntas a inglete: con las juntas redondeadas de fabrica, un cruce deja triangulitos de sector que en el campo no existen. UN FALLO QUE DESTAPO LA CARRETERA: el marco de la rejilla se medía sobre la parte MAYOR del lote, asi que en cuanto la carretera lo partia en dos, media finca se quedaba sin una sola celda —sin error, sin aviso, simplemente faltaba la mitad—. Ahora se miden todas las partes; un lote con dos cuerpos separados por una quebrada tenia el mismo problema desde el principio. Ademas, el reparto de la rejilla pasa a buscarse directamente sobre la SUPERFICIE del sector en vez de sobre un numero de celdas: con calles habia que iterar y con una rejilla de numeros enteros la iteracion NO CONVERGE, se queda oscilando entre 8x5, 7x6 y 13x3 y devuelve la que toque al agotar las vueltas. La forma se juzga tambien sobre el sembrado: una celda de 88x200 parece pasable en bruto y deja un sector de 80x192, y la calle no se riega. 984 pruebas.

## 0.14.2

CORRECCION: SALIA UN PEINE, NO UNA CUADRICULA. Pidiendo sectores de 1.5 ha en un lote grande salian 37 tiras de unos 20 m de ancho por 500 de largo. Cada una medía 1.5 ha —el area SI se respetaba— pero aquello no era una cuadricula. La culpa la tiene una promesa que hice en la version anterior: «el numero pedido se respeta EXACTAMENTE». Al arreglar la superficie, ese numero dejo de ser el que teclea el usuario y paso a ser una cuenta derivada —cuantas celdas del tamano pedido caben en el marco—, y respetar EXACTAMENTE una cuenta derivada obliga a factorizarla. En su lote salian justo 46 celdas, y 46 solo se factoriza como 2x23: el unico reparto exacto era 23x2, tiras de 50 x 300 m. AHORA LA FORMA MANDA SOBRE EL NUMERO. Solo se admiten repartos cuya celda quede dentro de una relacion de lados de 2.5 —un sector de 1.5 ha puede ir de 78x195 m a 195x78, holgura de sobra— y entre esos se elige el que mas se acerque al numero pedido. El mismo caso da ahora 9x5: sectores de 128 x 120 m. Cuando el reparto exacto da celdas razonables se sigue respetando: ocho sectores en un lote de 400x200 siguen siendo ocho, 4x2 de 100x100. Lo que ya no se hace es respetarlo A COSTA DE LA FORMA, y la ventana lo dice: «unos 30 sectores», no 30. Un 5 % de diferencia en la cuenta se absorbe en los turnos; un sector de veinte metros de ancho no se riega. Ademas se quito un candidato del buscador que resulto no cambiar el resultado en ninguno de 2 793 casos repartidos por siete marcos distintos: era codigo muerto y lo delato una mutacion. 953 pruebas.

## 0.14.1

CORRECCION: «SUPERFICIE POR SECTOR» NO RESPETABA LA SUPERFICIE, y ademas fallaba por EXCESO, que es el lado peligroso. Pidiendo sectores de 1.5 ha en un lote de 45.44 ha salian sectores interiores de 1.9. El motivo: se calculaba cuantos sectores tocaban —45.44 entre 1.5 son 30— y se partia el MARCO en 30 celdas. Pero el marco es el rectangulo que envuelve al lote y un lote irregular no lo llena: con el lote ocupando el 80 % del marco, cada celda salia a 1.9 ha y solo el PROMEDIO daba 1.5. Sobre el plano se leian 1.9 donde se habian pedido 1.5, y un hidrante dimensionado para 1.5 ha se queda corto. Ahora se fija la SUPERFICIE DE LA CELDA y de ahi salen los cortes: del lote se saca cuanto mide un sector, del marco cuantas celdas caben. Cada sector entero mide lo pedido, los del borde menos, y NINGUNO MAS. Lo mismo con «numero de sectores»: la celda pasa a ser el lote entre ene, asi que el numero de sectores que salen se acerca al pedido en vez de quedarse corto. En un lote que llena su marco —un rectangulo alineado con la linea— no cambia nada, y hay una prueba que lo fija. LA DIRECCION SE PUEDE TECLEAR: la ventana trae ahora el AZIMUT de la linea dibujada, en grados desde el norte, y se puede corregir a mano; si sabe que la calle de palmas va a 37.4°, escribirlo vale mas que cualquier pulso. Al dibujar la linea, la barra de estado ensena el azimut y la longitud en vivo, y MANTENIENDO MAYUS el trazo se ajusta a multiplos de 15° sin cambiar de longitud. Libre por omision y ajustado con Mayus, y no al reves: la direccion de una calle de palmas es la que sea, no un angulo redondo. El enganche del plugin sigue funcionando en esta herramienta, asi que tambien se puede clavar la linea a dos nodos existentes. 949 pruebas.

## 0.14.0

SECTORIZAR: partir un lote en sectores de riego con una rejilla. Nueva herramienta en la barra. Se dibuja con dos clics una LINEA DE REFERENCIA —la direccion de las palmas, el camino, el dren— empezando dentro del lote que se quiere partir, y toda la rejilla sale paralela a ella: el calculo se hace en un sistema girado en el que esa linea es el eje, de modo que los sectores salen alineados con lo que hay en el campo y no con el norte, que casi nunca sirve. EL TAMANO lo fija uno de tres criterios, a elegir en la ventana: numero de sectores (se respeta EXACTAMENTE: ocho son ocho, no nueve porque nueve cuadre mejor), superficie por sector, o separacion entre cortes —y en ese caso la linea dibujada ES uno de los cortes, asi que se pone donde se quiera respetar el camino—. Los cortes pueden ir en los dos sentidos (rejilla) o en uno solo (franjas paralelas o perpendiculares a la linea); con rejilla, el reparto entre filas y columnas se elige para que los sectores salgan lo mas cuadrados posible, porque partir solo en un sentido da laterales larguisimos y presiones desiguales. LOS RETALES DEL BORDE se funden con el sector contiguo por debajo de un porcentaje ajustable (25 % de fabrica): un recorte de 0.2 ha no merece un hidrante. La referencia es la celda MAYOR y no la mediana, porque recortar solo puede quitar superficie: la mayor es la que el lindero no toco. Los sectores se numeran por filas para que S1 caiga siempre en el mismo sitio, heredan cultivo y retiro del lote, y el original se borra (hay casilla para conservarlo). EL RECORTE contra el lindero lo hace GEOS via QgsGeometry.intersection y no un recorte escrito a mano: Sutherland-Hodgman funciona con poligonos convexos y devuelve figuras con puentes en los concavos SIN AVISAR, y un lote de riego rara vez es convexo. Las pruebas del recorte usan shapely, que por dentro es el mismo GEOS, y comprueban la invariante que lo resume todo: la suma de los sectores es el lote, con lindero en L y con la linea girada. 933 pruebas.

## 0.13.9

EL RESERVORIO YA NO ES EL PUNTO DE MENOR PRESION DEL PERFIL. El pie del perfil longitudinal decia siempre «presion minima 0.00 m en R1», y no era un fallo de calculo: en una fuente la presion ES cero, porque el agua esta en su superficie libre, no porque falte carga. Pero al meterla en el saco tapaba el unico dato que se va a mirar ahi —cuanta presion queda en el punto peor servido de la ruta— con un cero que se sabe de antemano y que ademas parece una alarma. Ahora las fuentes —reservorio, tanque, bombeo y cualquier nodo con carga fija— quedan fuera del maximo y del minimo, y si la ruta no tuviera mas que fuentes se dan igual, que es mejor que no decir nada. 866 pruebas.

## 0.13.8

AVISO CUANDO LOS METROS DEL MAPA NO SON METROS DEL SUELO. La 0.13.7 hizo que el plugin funcione con el proyecto y las capas en distinto CRS, pero faltaba lo otro: que un CRS PROYECTADO no garantiza que sus metros sean reales. Con UTM en su zona la deformacion no pasa del 0.1 % y no se nota; con WEB MERCATOR (EPSG:3857), que es el sistema de los mapas base y por eso el que sale por omision en muchisimos proyectos, la deformacion es 1/cos(latitud): en Tarapoto un 0.65 %, en Lima un 2.2 %, en Madrid un 30 %. Eso aqui no es un detalle cartografico: la perdida de carga va con la LONGITUD y la dosis con la SUPERFICIE, asi que una conduccion «de 2000 m» dibujada en 3857 sobre Tarapoto mide 1987 m en el campo y los sectores salen un 1.3 % de mas, sin que nada parezca mal. Ahora se avisa al activar una herramienta y al verificar la red, con la cuenta hecha —cuantos metros reales son mil metros dibujados y cuantos metros cuadrados una hectarea— y proponiendo la zona UTM que corresponde. LA COMPROBACION ES MEDIDA, NO UNA LISTA DE SISTEMAS PROHIBIDOS: se compara la distancia plana con la distancia real sobre el elipsoide (inversa de Vincenty), de modo que tambien caza una zona UTM equivocada o una proyeccion que nadie haya previsto. La distancia geodesica se contrasta en las pruebas contra pyproj —que implementa Karney y no Vincenty: dos caminos distintos al mismo numero— y el factor de Web Mercator contra su formula cerrada sobre el elipsoide, que NO es 1/cos(lat): esa es la de la esfera y en Madrid ya se separa un 0.18 %, que es justo por lo que a 3857 se le llama pseudo-Mercator. 863 pruebas.

## 0.13.7

EL LIENZO Y LAS CAPAS PUEDEN ESTAR EN DISTINTO CRS, y el plugin no lo tenia en cuenta. El raton entrega coordenadas del LIENZO —el CRS del proyecto— y la red vive en el de sus capas. Mientras coinciden no se nota nada; en cuanto el usuario cambia el CRS del proyecto, o carga las capas en otro, cada clic cae a cientos de kilometros de la tuberia que tiene debajo: no se puede elegir el tramo, no se resalta nada al pasar el raton, y lo que se dibuja se escribe donde no es. Y NO HAY NINGUN ERROR, porque las dos coordenadas son numeros perfectamente validos. Ahora la conversion se hace en el unico sitio por el que pasan todas: el punto entra convertido al CRS de la red, el resaltado vuelve convertido al del lienzo para poder pintarlo, y la TOLERANCIA del clic —que se mide en pixeles— tambien se convierte, porque con ella se compara contra la geometria de la capa. Cuando los dos CRS no coinciden se avisa al activar la herramienta, diciendo cual es cual. EL MENSAJE DEL CLIC PERDIDO LLEVA AHORA LOS NUMEROS: «la mas cercana (T1) esta a 812 344.20 m y la tolerancia del clic es 0.27 m», y si esa distancia es disparatada nombra los dos CRS. «Acerquese un poco mas» valia igual para un clic torpe y para una red a ochocientos kilometros, que es como no decir nada. ADEMAS: si el indice espacial no devuelve candidatos —no da error, simplemente no devuelve nada— ahora se recorre la capa entera en vez de dar el clic por perdido. Y un doble de prueba nuevo para las transformaciones de coordenadas, con ESCALA ademas de desplazamiento: uno que solo trasladara dejaria sin probar todo lo que convierte distancias. 850 pruebas.

## 0.13.6

CORRECCION: EL PLUGIN SE QUEDABA CON UNA VISTA DE RESULTADOS CREYENDO QUE ERA red_nodos. Ninguna herramienta respondia ni resaltaba nada: ni el perfil longitudinal dejaba elegir el tramo, ni se sombreaba la ruta al pasar el raton. La causa: `buscar_capas` identificaba las capas de la red POR SU FIRMA DE CAMPOS ademas de por el nombre, y las vistas del grupo «Resultados» son la misma tabla del mismo GeoPackage con los mismos campos —esa es su gracia, no duplican ni un dato—, asi que pasaban por capa de diseno. Mientras el plugin conserva las capas que ya tenia da igual; el dia que las vuelve a buscar se queda con una vista. Y UNA DE ELLAS LLEVA FILTRO: «Emisores por debajo de su presion minima» solo deja pasar los emisores que no llegan, de modo que en una red sin emisores no tiene NI UN ELEMENTO. Con esa capa por red_nodos el plugin ve una red vacia, sin fuente y sin ruta posible, y todas las herramientas de senalar se quedan mudas. Ahora el NOMBRE manda sobre la firma —red_nodos es red_nodos aunque haya seis vistas suyas—, y se descarta cualquier capa que lleve filtro o que cuelgue de los grupos que crea el plugin («Resultados» y «Turnos de riego»), incluidas las copias por turno. Lo mismo en la busqueda de la capa de sectores. DOS FALLOS DE LOS DOBLES DE PRUEBA, que son la razon de que esto no se cazara antes: `geometryType()` contestaba «punto» a TODAS las capas, asi que ninguna prueba podia ejercitar el codigo que distingue nodos de tramos por su geometria; y al arbol de capas le faltaba `findLayer`, de modo que la comprobacion del grupo habria pasado de largo sin quejarse. Los dos corregidos. 840 pruebas.

## 0.13.5

CORRECCION: «RuntimeError: wrapped C/C++ object of type QgsVectorLayer has been deleted». Cualquier herramienta que necesitara las capas —el perfil longitudinal, el dibujo, el calculo— moria con ese error si QGIS ya habia destruido la capa que el plugin tenia guardada: pasa al cerrar el proyecto y abrir otro, al quitar red_nodos o red_tramos del panel de capas, o al recargar el plugin. La comprobacion era `if self.capa_nodos and self.capa_tramos`, y preguntar por la verdad de un envoltorio cuyo objeto de C++ ya no existe no da False: lanza RuntimeError, y la herramienta muere ahi sin llegar a hacer nada. Ahora se pregunta con `vivo()`, que consulta a sip SIN TOCAR el objeto, y si la capa esta muerta se sueltan las referencias y se vuelven a buscar en el proyecto, de modo que la herramienta se recupera sola en vez de fallar. El mismo arreglo en el muestreador del MDE, que miraba «is None» —cosa que una capa destruida no cumple— antes de pedirle el CRS. La capa de sectores ya se comprobaba bien desde hacia versiones; estas dos se habian quedado fuera. LA PRUEBA USA UN OBJETO SIP DE VERDAD, BORRADO DE VERDAD (sip.delete), no una imitacion: es la unica forma de que el doble falle como falla el original. 836 pruebas.

## 0.13.4

EL PERFIL DECIA «LA RED TODAVIA NO TIENE RESULTADOS» DESPUES DE CALCULAR. El perfil longitudinal reconstruye la red desde las capas al pinchar el tramo, y `construir_red` lee el MODELO —cotas, diametros, emisores— pero NO los resultados, que los escribe el calculo. Asi que el perfil salia siempre con el terreno solo y sin linea piezometrica, con un aviso que ademas culpaba al usuario de no haber calculado. Los resultados si estaban: escritos en los campos presion, carga, q_ls, v_ms, hf_m y j_mkm de las propias capas. Nueva funcion `leer_resultados`, el camino de vuelta de `volcar_resultados`, que el perfil llama antes de armarse. Se leen de LA CAPA y no de la red que quedo en memoria a proposito: asi el perfil tambien funciona al abrir el proyecto al dia siguiente, sin recalcular. Un campo vacio se queda en None y no en 0.0, porque cero metros de presion es un resultado y no una ausencia. UN DOBLE QUE NO FALLABA COMO EL ORIGINAL, otra vez: `QgsFeature` indexa por nombre Y POR INDICE —f["carga"] y f[17]—, y el doble de las pruebas solo aceptaba el nombre, devolviendo None para el indice sin quejarse. El codigo que lee por indice —lo natural cuando ya se pidio indexOf() una vez— parecia leer campos vacios y la prueba lo daba por bueno. Corregido el doble, que es donde estaba el fallo. 834 pruebas.

## 0.13.3

LA VALVULA NO SUMA METROS. En el resumen, «Longitud total» daba 2169.2 m donde el metrado decia 2000.0: la diferencia eran los 169.2 m del TRAZO DE LA VALVULA. Una valvula se dibuja con dos clics —hacen falta dos nodos— y de ahi le queda una longitud de dibujo, pero en EPANET la valvula es un PUNTO: no tiene longitud, no se compra por metros y no sale en el metrado. El resumen la sumaba y el metrado no, asi que los dos numeros del mismo panel no cuadraban y ninguno estaba visiblemente mal, que es la peor forma de estar mal; una valvula trazada larga sobre la ortofoto anadia cientos de metros de tuberia inexistente. La fila pasa a llamarse «Longitud de TUBERIAS», cuenta solo tuberia y cuadra con el metrado, y debajo se dice cuantas bombas y valvulas hay para que su ausencia no parezca un olvido. EL PERFIL LONGITUDINAL tenia el mismo fallo: avanzaba los metros dibujados de la valvula, cuando la bomba ya se dibujaba —bien— como un salto vertical sin avanzar. Ahora las dos son un salto vertical en la misma abscisa. Ademas, cuatro mensajes al usuario seguian ofreciendo «PRV, PSV, PBV, FCV, TCV o GPV» sin la PCV que anadio la 0.13.1: corregidos en la barra, el generador, la validacion y el constructor. Y una trampa de las propias pruebas, anotada donde toca: importar los dobles de QGIS como «dobles_qgis» y como «agroft_hidraulica.tests.dobles_qgis» crea DOS modulos con estado propio, y las pruebas del catalogo vaciaban una copia mientras las capas usaban la otra; fallaba solo en la suite entera y solo segun el orden. 830 pruebas.

## 0.13.2

EL EJEMPLO DE LOS DOS DEPOSITOS, Y DOS FALLOS QUE DESTAPO. Al intentar reproducir el clasico «flujo por gravedad entre dos depositos» —dos laminas de agua a distinta cota unidas por una conduccion— salieron tres cosas. (1) FALLO GRAVE: la valvula estaba entrando en las comprobaciones de TUBERIA, asi que la revision le exigia diametro interior de catalogo y longitud, DOS ERRORES BLOQUEANTES, a un elemento que en EPANET no tiene ni lo uno ni lo otro. Cualquier red con una valvula dibujada no se podia calcular. La 0.13.0 ya lo habia arreglado al escribir el INP, pero no en la revision. Ahora la valvula se salta esas dos comprobaciones y hay una prueba que ademas verifica que a la TUBERIA se le siguen pidiendo, para que el arreglo no apague la comprobacion entera. (2) EL SOLVER INTERNO DEVOLVIA CERO EN SILENCIO. No es un fallo de calculo: acumula consumos de las hojas a la fuente, y entre dos niveles fijos el caudal no lo mandan los consumos sino la diferencia de cotas. Pero callarlo es lo peor que se puede hacer, porque un cero parece un resultado. Ahora avisa de las dos causas por separado —«esta fuente esta unida a otra: eso solo lo resuelve EPANET» y «ningun nodo consume agua»— y la revision las da antes de calcular, con las fuentes senaladas para ir a verlas. Se distingue entre fuentes UNIDAS entre si y fuentes INDEPENDIENTES, que son casos distintos y hasta ahora recibian el mismo aviso, ademas equivocado: decia que el caudal «se reparte entre todas segun sus cargas», cosa que este solver no hace. EPANET si lo resuelve, y se comprueba contra una formula de Hazen-Williams escrita a mano en la propia prueba —no contra el modulo del plugin, que si estuviera mal coincidiria consigo mismo—: 49.2 L/s en el caso de 40 m de desnivel y 1000 m de PVC de 152 mm. (3) LA LONGITUD DEL INP NO ES LA DEL DIBUJO y no estaba dicho en ninguna parte: se escribe mayorada un 10% como longitud equivalente por accesorios, que es correcto para diseno de riego y hace que un ejemplo de manual NO DE EL MISMO NUMERO (51.8 L/s con los 1000 m, 49.2 con los 1100). Ahora el propio .INP lo lleva escrito como comentario encima de [PIPES], con como desactivarlo. ADEMAS: las dos conexiones que EPANET rechaza —una PRV, PSV o FCV colgada directamente de un reservorio o tanque, y dos reguladoras compartiendo el nodo de aguas abajo— pasan a ser problemas localizables en el mapa y entran en «Verificar red», que no las miraba; y cuando el motor responde «Error 200: one or more errors in input file», que es literalmente todo lo que dice, el plugin anade a continuacion que valvula es la sospechosa. Comprobado contra el motor real que la PRV pegada al deposito lo rompe y que la TCV pegada NO: la prohibicion es solo de las reguladoras. 826 pruebas.

## 0.13.1

FALTABA LA PCV, Y AL AÑADIRLA SALIO UN FALLO DE LA GPV. La lista tenia seis tipos de valvula y EPANET 2.3 tiene SIETE: faltaba la PCV (de posicion), cuya consigna es el porcentaje de apertura. Añadida, con una prueba que fija los siete nombres a mano y los contrasta contra el propio motor, porque las pruebas que recorren el enumerado recorren lo que haya y con seis pasaban igual. AL PROBAR LOS SIETE CONTRA EPANET DE VERDAD salio un fallo que llegó a la 0.13.0: la GPV se escribia con la consigna como NUMERO, y en el INP la consigna de una GPV no es un numero sino el NOMBRE DE SU CURVA de perdida, asi que EPANET rechazaba EL ARCHIVO ENTERO con «Error 200: one or more errors in input file» y el usuario solo veia que el motor no calculaba. Se colo porque las pruebas de la GPV pasaban solo por el solver interno; ninguna llevaba el archivo hasta el motor. Ahora hay una que recorre los siete tipos y los resuelve con EPANET. CURVAS DE VALVULA: la GPV y la PCV llevan curva, que se escribe como «x,y; x,y; …» —en la GPV caudal (L/s) y perdida (m), en la PCV porcentaje de apertura y coeficiente K—, se guarda en el campo curva_val de la capa y se escribe en [CURVES]. Cada tipo la referencia distinto, y averiguarlo hizo falta probar contra el motor porque las notas de version no lo detallan: la GPV lleva el nombre de la curva EN LA COLUMNA DE LA CONSIGNA y la PCV lleva la apertura en la consigna y la curva en UNA COLUMNA MAS. Una GPV sin curva se rechaza en la validacion, y si aun asi llega al INP se OMITE con aviso en vez de romper el archivo. AVISO HONESTO SOBRE LA PCV: en las pruebas contra EPANET 2.3.5 una PCV leida del .INP no llego a producir perdida salvo cerrada del todo (0 %), ni con la curva asociada —que si queda asociada, comprobado por la API—. No se si es por la version del motor, por algo mas que haga falta en el archivo o por otra razon, y se prefiere decirlo a inventar una explicacion: la ventana de la valvula lo avisa. 809 pruebas.

## 0.13.0

TANQUES, VALVULAS Y SIMBOLOS NUEVOS. La red tiene ya los mismos elementos que EPANET: junction, reservoir, TANK, pipe, pump y VALVE. TANQUE: se coloca de un clic, pide niveles y diametro y enseña el volumen util calculado. Los niveles van medidos DESDE EL FONDO y la cota del nodo es la del fondo, que es el convenio de la seccion [TANKS] del INP; la carga es cota + nivel inicial. En el calculo estacionario se comporta como una carga fija en su nivel inicial, igual que EPANET en una simulacion de un solo periodo. Va a [TANKS] y NO aparece ni en [JUNCTIONS] ni en [RESERVOIRS]: repetir un nodo en dos secciones hace que EPANET no abra el archivo. VALVULA: pasa a ser un TRAMO, no un nodo, que es lo que es en EPANET. Dos clics sobre la tuberia que regula, los seis tipos (PRV, PSV, PBV, FCV, TCV, GPV) con consigna, diametro y K, escritos en [VALVES]. La consigna cambia de unidad con el tipo —m.c.a. en la reductora, L/s en la limitadora, K en la estranguladora— y el sufijo del cuadro se reescribe al cambiar el tipo: poner «m» fijo seria invitar a teclear 20 metros donde tocan 20 L/s. Como no es tuberia, no se le exigen longitud ni diametro interior —era lo que hacia imposible dibujarla—, no suma metros ni costo, y cerrada se escribe en [STATUS], porque la linea de [VALVES] no tiene columna de estado. EL SOLVER INTERNO resuelve tres de los seis y coincide con EPANET hasta el milimetro: PRV (recorta la carga al techo cota + consigna, o abierta si no llega), PBV y TCV. PSV, FCV y GPV se calculan ABIERTAS y SE AVISA, porque es el caso mas peligroso del plugin: con una FCV de 2 L/s en una red que pide 5, el solver interno da 101.79 m y EPANET −3 229 053 m, y el numero creible es el equivocado. El aviso de la FCV es un ERROR, lleva los dos caudales dentro, y hay una prueba que comprueba que los dos motores se SEPAREN: si coincidieran, el aviso sobraria. Se comprueban ademas antes de escribir el INP las dos cosas que EPANET rechaza: una PRV/PSV/FCV colgada de un reservorio, tanque o bombeo, y dos reguladoras al mismo nodo de aguas abajo. SIMBOLOS: los elementos se dibujan ahora con SVG propios (resources/simbolos, generados por gen_simbolos.py) al estilo de QGISRED —tanque = recipiente abierto, reservorio = triangulo invertido, valvula = corbatin, bomba = circulo con triangulo—, con trazo negro y grueso para que se lean a 3 mm sobre una ortofoto y con los colores como param(fill)/param(outline). La leyenda los nombra como los nombra EPANET (Reservoir, Tank, Junction) para poder revisar el plano y el .INP en paralelo. La bomba y la valvula llevan el simbolo en su punto medio, que es como los dibuja EPANET y lo unico que las hace visibles siendo tramos tan cortos. Si falta un SVG se cae a la forma simple: la simbologia nunca puede impedir trabajar. 796 pruebas.

## 0.12.0

CATALOGO DE ELECTROBOMBAS PEDROLLO SERIE F. Vienen con el plugin las 63 curvas de la serie F (centrifugas normalizadas EN 733, monobloque, 60 Hz, 3450 min-1) en seis cuerpos: F 32, F 40, F 50, F 65, F 80 y F 100. Se eligen en «Curva de la bomba desde ficha tecnica»: el desplegable va ahora en dos secciones —Mis bombas y Con el plugin— y con una casilla para filtrar escribiendo («F 50/250», «5.5 kW», «65 30 kw»; busca por palabras sueltas en el nombre y en la ficha). De cada modelo se guarda la curva H-Q punto a punto tal como la imprime el fabricante, la potencia del motor, el diametro de las bocas y si tiene version monofasica. Las de fabrica NO se escriben en el archivo del usuario: se anaden desde el codigo en cada arranque, porque copiarlas congelaria la transcripcion y una correccion no llegaria nunca a quien ya las tuviera guardadas; y una bomba suya con el mismo nombre manda sobre la de fabrica. NO trae rendimiento ni NPSH como curva: Pedrollo solo los publica como grafico, y leerlos con una regla daria numeros que parecen medidos y no lo son. Si trae el rendimiento MAXIMO de cada familia, que va impreso como numero, y con el se hace una comprobacion de un solo sentido al calcular la ADT: la potencia del punto de trabajo calculada con el mejor rendimiento posible es una cota inferior de la real, asi que si ni asi cabe en el motor, seguro que no cabe. LO QUE DESTAPO EL CATALOGO: EPANET rechaza con «Error 227: invalid head curve for pump» cualquier curva cuya altura no baje en TODOS los tramos, y una tabla de fabricante viene redondeada a media unidad, asi que tiene tramos planos («44, 44, 44, 42»): 43 de las 63 eran rechazadas por el motor. Dos cambios, que valen para cualquier ficha tecleada: (1) el validador ya no rechaza los tramos planos —eso era buen consejo para una curva escrita a mano y un disparate para una tabla de catalogo—; ahora rechaza que la altura vuelva a subir despues de haber bajado, y que no baje en ningun tramo; (2) al escribir el INP la curva se hace estrictamente decreciente, y de dos maneras segun el caso: el tramo plano viene del redondeo y se baja UN MILIMETRO, pero la subida inicial es real —hay rodetes cuyo maximo no esta en el cierre— y ahi no se baja nada, se QUITAN los puntos anteriores al maximo, porque bajar el pico del F 80/250A de 89.5 a 88.5 m seria contarle a EPANET una bomba que no es. El catalogo guardado no se toca. VERIFICACION: el propio catalogo imprime los datos dos veces —tabla de detalle y tabla resumen, en paginas distintas— y se han tecleado por separado para poder compararlas; salieron dos discrepancias del PROPIO catalogo (F 32/250A y F 65/200A, con mas caudal maximo en el resumen que en el detalle) y hay una prueba que vigila que sigan siendo esas dos. Ademas se comprueba que el eje de caudales cuadre en m3/h y en l/min, y las 63 curvas se resuelven con EPANET real. 737 pruebas.

## 0.11.0

TURNOS DE RIEGO POR SECTORES (Analisis > Turnos de riego por sectores...). Una red casi nunca riega entera a la vez, asi que se parte en turnos y de ahi salen las dos cifras que mandan en el resto del proyecto: el caudal de diseno, que es el del turno mas exigente y no el de toda la superficie, y el horario. Se fija el caudal disponible y salen los turnos que hagan falta para no pasarse, equilibrados; o se fija el numero de turnos y solo se equilibra el caudal. El reparto es determinista y reproducible —los mismos datos dan siempre el mismo reparto, y cambiar el orden de la capa no cambia el proyecto—: dos arranques (primer ajuste decreciente y «a la que menos lleva») mejorados con busqueda local que minimiza la suma de cuadrados de las cargas. La tabla de sectores se edita: el reparto automatico no sabe que el sector 7 esta al otro lado del rio, asi que se propone y usted decide, y cada cambio rehace el cronograma al momento. Al aplicar se escribe el campo «turno» de la capa de sectores y se pinta por turno. CALCULO TURNO POR TURNO: cada turno se resuelve con la red recortada a los sectores que riegan y se lleva su propia capa de presiones y velocidades en el grupo «Turnos de riego», que es lo que revela que un turno de menos caudal deje sin presion un sector lejano. Para recortar NO se mira que cae dentro del poligono —por un sector puede cruzar la matriz que alimenta a los demas—: la regla es topologica, un nodo es de un sector si TODOS los emisores que cuelgan de el son de ese sector. Y el sector no se cierra, se quita: cerrar el tramo de entrada dejaria nodos con demanda y sin camino al agua, que es lo que hace fallar a EPANET con «unconnected node». Dos gazapos que salieron al escribir las pruebas: la cota del numero minimo de turnos dividia el caudal total incluyendo los sectores que no caben en ninguno, y daba tres donde bastaban dos; y el reparto arrancaba solo del primer ajuste decreciente, que necesita un turno de mas en casos tan corrientes como 4+4+3+3+3+3 en turnos de 10. 685 pruebas.

## 0.10.4

CORRECCION: en un proyecto ya hecho, el desplegable de diametros seguia enseñando la descripcion larga y en orden alfabetico aunque la 0.10.3 ya generaba etiquetas cortas y ordenadas. Las tablas del catalogo se quedan escritas en el GeoPackage del usuario, y «asegurar el catalogo» daba por bueno cualquiera que tuviera las tres tablas: comprobaba que ESTABAN, no que dijeran lo mismo que genera esta version. Ahora se compara el contenido —cuenta de filas y etiquetas, que es lo que se ve y lo que ordena— y se reescriben si no coinciden; «Mejorar formularios de edicion» las rehace siempre. Ademas, al reescribir se quitan antes las capas cargadas: sin eso, registrar_catalogo veia que ya habia una capa con ese nombre, no añadia la nueva, y en el proyecto se quedaban las viejas. Con esto la etiqueta pasa a ser solo el diametro (040 mm, 110 mm, 500 mm; en PVC 110 mm · 4") y la lista sale de menor a mayor. 611 pruebas.

## 0.10.3

CORRECCION: los diametros del desplegable salian en orden alfabetico —110, 125, ..., 250, 280, 315, 355, 40, 400, 450, 50, 500, 63— en vez de por tamano. El error era mio de suposicion: el widget Value Relation de QGIS SIEMPRE ordena, por la clave o por el valor mostrado, y no existe «respetar el orden de las filas», que es lo que yo daba por hecho al escribirlas ya ordenadas. Ahora la lista se ordena por el valor y el valor lleva delante el diametro exterior relleno con CEROS —016 mm, 063 mm, 110 mm, 500 mm—, con la llamada en pulgadas detras en el PVC (110 mm · 4"). Las clases igual, con la presion rellena dentro del nombre: PN 03.2, PN 07.5, PN 12.5, que tambien salian alfabeticas. El relleno es con ceros y no con espacios porque QGIS compara con localeAwareCompare y ahi un espacio delante puede tener peso ignorable segun la intercalacion. 604 pruebas.

## 0.10.2

Desplegables encadenados: el catalogo, como tablas del GeoPackage. El catalogo se escribe ahora dentro del propio GeoPackage —cat_materiales, cat_clases y cat_tuberias, sin geometria— y los tres campos del formulario son widgets Value Relation que las leen filtrando por lo elegido encima: al poner PE 100 desaparecen las clases que esa resina no tiene y al fijar la clase la lista de diametros se queda con los que existen en ella, de modo que ya no se puede componer una tuberia que no esta en catalogo. Son tres tablas y no una porque un Value Relation lista una entrada por fila y no sabe quitar repetidos: con una sola tabla de 413 filas, el desplegable de material saldria con «PVC» repetido mas de cien veces. Las tablas se escriben al CREAR LAS CAPAS y, para un proyecto anterior, la primera vez que se pulsa «Mejorar formularios de edicion»; van en un grupo colapsado y se rehacen enteras en cada escritura. El diametro interior sigue saliendo de la expresion con map(), que no mira ninguna capa, para que se rellene aunque las tablas no esten cargadas; si faltan, los tres campos caen en listas fijas y se sigue trabajando. Toda busqueda de capas del plugin descarta las tablas del catalogo por nombre, porque viven en el mismo GeoPackage que la red. 600 pruebas.

## 0.10.1

La tuberia se elige en el formulario, y el diametro interior se rellena solo. En el formulario de atributos de red_tramos, material, clase de presion y diametro nominal pasan a ser desplegables sacados del catalogo, y de los tres sale el DIAMETRO INTERIOR, que es el unico que manda en la hidraulica: antes habia que teclearlo, y teclear 21.0 donde tocaba 20.4 no da ningun error, da un calculo creible y equivocado. Va como valor por omision que se reevalua al editar, no como campo de solo lectura, asi que se rellena solo al elegir la tuberia y se puede seguir escribiendo a mano cuando no es de catalogo; y si la combinacion no existe deja el valor que hubiera en vez de borrarlo. Por dentro es una expresion con un map() literal de las 413 ternas, sin mirar otra capa: se descarto la tabla de catalogo con Value Relation —mas idiomatica y con desplegables encadenados— porque depende de que la tabla este cargada y de como resuelva cada version de QGIS el @parent dentro de un valor por omision, y eso no se puede comprobar sin QGIS delante. La expresion generada SI se comprueba: una prueba la evalua para las 413 tuberias con un interprete minimo del subconjunto que usa. Los desplegables van por tamano y no por texto, que pondria 10" entre 1" y 12". 584 pruebas.

## 0.10.0

Catalogo de tuberias de norma: PVC, PE 80 y PE 100, con su clase de presion. 413 diametros en cuatro familias: PVC NTP-ISO 4422 (C-5, C-7.5, C-10, C-15; de 1/2" a 18"), PE 80 y PE 100 NTP-ISO 4427:2008 (PN 3.2 a PN 25; DN 16 a 500) y el PE de riego de pared delgada para laterales. En el panel se elige MATERIAL y PRESION NOMINAL antes del diametro, y tanto el desplegable como el dimensionamiento automatico se quedan dentro de esa clase: no tiene sentido proponer una PN 25 cuando lo comprado es PN 10. PE 80 y PE 100 son la misma tuberia con distinta resina —el espesor depende solo del DN y de la SDR—, asi que la tabla se guarda una vez indexada por SDR y la presion se deriva del material: un DN 63 SDR 11 tiene 51.4 mm de paso en las dos y se vende como PN 12.5 en PE 80 y PN 16 en PE 100. El PE de riego va aparte a proposito: la 4427 es tuberia de presion y su DN 16 deja 12 mm de paso, mientras que un lateral de goteo de 16 ronda 13.8. La transcripcion se verifica con relaciones de la propia norma —en PVC, DE-2e=DI en las 58 filas; en PE, los 155 espesores que comparten las dos tablas a igual SDR—. CORRECCION: el portalateral telescopico podia salir mas caro que el de diametro unico, que es imposible. El frente de Pareto se recortaba cortando por la cola, y como va ordenado por perdida creciente eso dejaba las soluciones de tuberia mas gorda y descartaba las baratas; con dos clases de PVC nunca se desbordaba y no se veia, con cuatro si. Ahora se ralea repartido conservando los dos extremos. 573 pruebas.

## 0.9.3

Iconos mas finos, con juego de grosores. El trazo de la tarjeta era demasiado gordo y el motivo era un error de bulto: se engordaba el dibujo en la misma proporcion en que se encogia, para que llegara a pantalla con los 2 px del estilo de linea, pero esos 2 px lo eran sobre un lienzo de 24 y dentro de la tarjeta el glifo mide 16, asi que el trazo pasaba del 8% del dibujo al 13%. Ahora el grosor se fija EN PIXELES DE PANTALLA y son dos: 1.50 px el sujeto —la tuberia, el emisor, la marca— y 1.00 px el contexto —el terreno, el marco, la hoja—, con 1.77 para lo que en el dibujo original ya iba reforzado. Esa diferencia hace el trabajo que en el estilo de linea hacia el color, y lo hace mejor que la opacidad sola: una linea al 55% sobre un color saturado se ve sucia, una linea fina se ve fina. El glifo ademas respira un poco mas (68% de la tarjeta en vez del 60%). 561 pruebas.

## 0.9.2

Iconos nuevos, al modo de RedRiego. Cada boton es ahora una tarjeta de esquinas redondeadas con el glifo calado en claro; el verde (#0D6B3F) y la tinta (#E6F7EE) estan muestreados de una captura de la barra de RedRiego, no elegidos a ojo. Con una diferencia: RedRiego tiene diez botones y AGROFT treinta, y una barra entera de un solo color deja de tener color, asi que la tarjeta se tine segun el menu —verde el dibujo, azul Proyecto, ambar Edicion, morado Analisis—. Los dibujos son los mismos de siempre, repintados por gen_iconos.py: la jerarquia que hacia el color la hace ahora la opacidad, y los velos de relleno se quitan porque un velo claro bajo un trazo claro es niebla. Los dos estilos siguen vivos y comparten los dibujos: «python3 resources/gen_iconos.py linea» devuelve el anterior. 559 pruebas.

## 0.9.1

La perdida de carga, separada, y aviso de gradiente. NUEVO: cada tramo guarda ahora hf_c_m (perdida por friccion), hf_l_m (por accesorios) y hf_m (el total, que es la suma), y j_mkm pasa a ser el GRADIENTE DE FRICCION, 1000*hf_c_m/longitud. Antes iban juntas y j_mkm no cuadraba con las tablas ni con un calculo a mano: en un tramo de 72 m y 21 mm la friccion son 90.9 m/km y el campo mostraba 100.0, porque llevaba dentro el 10% de accesorios. Los dos campos se anaden solos a un red_tramos anterior la primera vez que se calcula. CORRECCION: el porcentaje de perdidas locales a tanto alzado NO llegaba al .INP, asi que la misma red daba resultados distintos con el solver interno y con EPANET; ninguna prueba lo veia porque todas las comparaciones contra EPANET apagaban las perdidas locales. Ahora se escribe como longitud equivalente —hf*(1+f) = hf(L*(1+f)) es una igualdad, y es como se ha mayorado siempre en riego— y los dos motores coinciden. NUEVO: al calcular y en «Verificar red» se avisa de las tuberias con un gradiente alto PARA SU TIPO (lateral 150, portalateral 80, secundaria 40, matriz e impulsion 30 m/km). Hace falta porque el control de velocidad no basta: la velocidad crece con D^-2 y el gradiente con D^-5, asi que una matriz con diametro de lateral puede ir a 1.24 m/s —por debajo del maximo— perdiendo 91 m/km. 554 pruebas.

## 0.9.0

«Ajustar longitud» deja elegir por que extremo se ancla. Estirar es escalar por el propio eje: uno de los dos extremos se queda fijo y el otro se mueve, y cual de los dos decide que parte de la red se desplaza. El dialogo ofrece ahora tres: (1) ANCLAR AGUAS ARRIBA, lo de siempre y lo que sigue viniendo marcado —el arranque no se toca y el final avanza arrastrando en bloque lo que cuelga—; (2) ANCLAR EL FINAL, EN BLOQUE —el final se queda y se mueve el arranque y con el toda la red hacia la fuente; es el reflejo exacto del anterior, ninguna tuberia cambia de longitud sin pedirlo, a cambio la fuente se desplaza en el mapa—; y (3) ANCLAR EL FINAL, ABSORBIENDO —solo se mueve el arranque y la tuberia inmediatamente por encima se estira o se acorta para seguirlo, asi que la fuente, el portalateral y los demas laterales quedan donde estan; el mensaje dice que tuberia cambio y cuanto—. Absorber sale apagado si por encima del arranque solo esta la fuente, y se niega si el cambio obligara al arranque a cruzar al otro lado de su vecino, porque la tuberia de arriba se doblaria sobre si misma: eso no se ve en la longitud —una tuberia de 0 a -5 mide 5 m igual que una de 0 a 5— sino en el signo del producto escalar. 533 pruebas.

## 0.8.4

CORRECCION: «Ajustar longitud del tramo» fallaba siempre con «TypeError: Point geometry cannot be converted to a polyline. Only single line or curve types are permitted.». El lector de geometria de gis/edicion.py solo sabia leer polilineas, pero se le llama con las dos cosas —la traza de un tramo y la posicion de un nodo se escalan con la misma homotecia—, asi que reventaba en su primera linea util, la que lee el nodo de arranque. Ahora lee las dos, y los sitios que esperan un nodo usan un lector propio que lo dice. La causa de que no lo cazaran las pruebas era el doble de geometria: devolvia sus puntos fuese cual fuese el tipo, cosa que PyQGIS no hace. Al exigirle el tipo, seis pruebas fallaron con el mismo rastro del usuario. 520 pruebas.

## 0.8.3

Autoensamblado al partir tramos, y a los cruces. «Partir tramo» no enganchaba a nada, y era a proposito: con las reglas del enganche general manda el vertice, asi que el clic se iria al nodo del extremo y partir en un extremo no parte nada. Ahora lleva su propio enganche, que solo mira puntos sobre la misma tuberia que se va a partir: el CRUCE con otra tuberia o con el lindero de un sector —dos lineas que se cruzan sin nodo se ven tocarse en el mapa pero no estan conectadas—, un NODO suelto que quedo encima de la linea, y un CODO de la propia tuberia. Los extremos quedan fuera, gana el mas cercano al clic, y si no hay nada dentro de la tolerancia se corta donde se pincho. La cruz del cursor sale del mismo calculo que atiende al clic, lleva un rombo alrededor cuando el punto viene enganchado, y al terminar el mensaje dice con que se engancho. Los cruces son ademas un punto de enganche del dibujo normal, con prioridad entre el vertice y el segmento; solo se cruzan entre si las lineas proximas al cursor, que es exacto y evita el coste cuadratico. Nuevas geo.corte_segmentos y geo.intersecciones: tocarse cuenta como cruzarse (una lateral que muere sobre el portalateral), y dos lineas colineales solapadas no dan punto, porque su interseccion es un tramo entero. 515 pruebas.

## 0.8.2

CORRECCION IMPORTANTE: QGIS 4.0 se cerraba en seco al dibujar un sector. No era una excepcion de Python sino una violacion de acceso en C++ (QgsSnappingUtils::prepareIndex -> QgsPointLocator -> QgsCoordinateTransform -> QgsCoordinateReferenceSystem::operator==): al construir su indice de enganche, QGIS compara el CRS de una capa que la configuracion del proyecto todavia nombra pero que ya no existe. Contra eso un try/except no sirve de nada, asi que las herramientas del plugin han dejado de llamar a snapToMap(). El dibujo engancha igual, porque quien engancha es el indice propio del plugin sobre red_nodos, red_tramos y riego_sectores. Ademas, la configuracion del proyecto se guarda contra ese mismo caso: solo se escriben capas vivas, registradas en el proyecto, validas y con CRS, y al restaurar se purgan las que hayan desaparecido mientras dibujaba. Queda la casilla «Usar tambien el autoensamblado de QGIS» —Parametros, Autoensamblado— apagada de fabrica, para quien lo necesite; el indice del plugin manda igual. «Comprobar autoensamblado» ahora explica que el dibujo no depende de la configuracion del proyecto.

## 0.8.1

CORRECCIONES. Partir un tramo y repetir un lateral fallaban con «UNIQUE constraint failed: red_tramos.fid»: al duplicar un elemento se copiaba tambien el fid, que es la clave primaria del GeoPackage. Pedir una accion de ventana (Repetir lateral, Verificar red...) dejaba corriendo la herramienta anterior, asi que el siguiente clic en el mapa lo atendia «Borrar lateral». Las herramientas de senalar —borrar, invertir, partir, unir, perfil— ahora resaltan bajo el cursor el elemento que van a tocar. NUEVO: los resultados del analisis van a un grupo de capas «Resultados» con una capa por magnitud (presion, velocidad, gradiente, caudal y emisores por debajo de su presion); las capas de diseno conservan su simbologia de diametros y tipos de nodo.

## 0.8.0

Diseno agronomico: del cultivo al caudal del emisor. ETo por Penman-Monteith FAO-56, Hargreaves-Samani o escrita mes a mes; las cuatro formulas clasicas de coeficiente de localizacion mas la regla de Pizarro; fraccion de lavado segun el sistema; dosis, tiempo de riego, area humedecida y turnos que caben en la jornada; goteo, microaspersion y aspersion con su comprobacion de pluviometria contra la infiltracion del suelo. Al aceptar, el caudal del emisor y las separaciones pasan a la pestana Dibujo. El mes de diseno es el de mayor necesidad NETA (ETc localizada menos lluvia efectiva), no el de mayor ETc: en clima humedo no son el mismo mes. La radiacion extraterrestre y Penman-Monteith se contrastan contra refet, y Hargreaves contra pyet.

## 0.7.0

Ficha tecnica de la bomba: una ventana con la tabla del fabricante —caudal, altura, rendimiento y NPSH requerido— que se teclea o se pega tal cual, en L/s, m3/h, gpm, bar, psi o pies, con el grafico redibujandose mientras se escribe. Marca el punto de mejor eficiencia y la franja 70-120% donde conviene trabajar, calcula el NPSH disponible con la altitud y la temperatura del agua y avisa de cavitacion, y guarda la bomba en un catalogo del perfil de QGIS que sirve para otros proyectos. CORRECCION: bomba.py usaba g = 9.81 y hidraulica.py 9.80665; ahora hay una sola gravedad.

## 0.6.0

Barra de herramientas: las acciones salen del panel y pasan a una barra propia con 26 iconos; el panel se queda con los parametros. Cinco herramientas nuevas: repetir un lateral N veces a lo largo del portalateral (partiendolo donde toca y recortando al sector), borrar el lateral completo de un clic, invertir el sentido de un tramo, partir una tuberia insertando un nodo, y unir los dos tramos de un nodo de paso. «Verificar red» lista los problemas de topologia y datos y lleva a cada uno en el mapa. «Perfil longitudinal» dibuja el terreno y la linea piezometrica desde la fuente hasta el tramo señalado, con la presion minima marcada, y exporta a CSV.

## 0.5.2

Formularios por tipo. CORRECCION: las pestanas salian apiladas como cajas de grupo; desde QGIS 3.32 el contenedor nace siendo caja de grupo y hay que pedirle que sea pestana. Ahora el formulario ensena solo lo que aplica al elemento: Tuberia en los tramos de tuberia y Bomba en los de bomba, Consumo solo en emisores e hidrantes, Origen del agua solo en reservorio y bombeo. Los pares cortos (nodo inicial/final, presion/carga, caudal/velocidad) van en fila, y fid sale del formulario.

## 0.5.1

El enganche ya no depende de la configuracion del proyecto: cada herramienta (lateral, portalateral, tuberia, sector, bomba, emisor y reservorio) engancha contra la geometria de las capas del plugin, y el indice se relee tras cada dibujo. Un vertice dentro de la tolerancia manda sobre cualquier segmento. Corregido vivo(), que descartaba objetos que no eran de sip.

## 0.5.0

Edicion de la red: cambiar el emisor (modelo o caudal) de un sector entero, ajustar la longitud de un tramo estirandolo y arrastrando lo que cuelga, y formularios de atributos legibles con alias, unidades, desplegables y pestanas. CORRECCION: el calculo ignoraba el campo q_nom_lh, asi que agrupar emisores dejaba la red con N veces menos caudal.

## 0.4.0

Bombas: la bomba se dibuja como un tramo entre succion e impulsion, con su curva H-Q (un punto, tres puntos o catalogo) y velocidad. Sale en [PUMPS] y [CURVES] del .INP, el solver interno la resuelve igual que EPANET, y la pestana ADT cruza su curva con la del sistema para dar el punto de funcionamiento. Iconos propios para reservorio, bombeo y bomba.

## 0.3.2

CORRECCION: el autoensamblado de la 0.3.1 no llegaba a activarse. QgsSnappingConfig no expone constructor de copia a Python y la excepcion quedaba convertida en un aviso. Ahora se verifica que la configuracion quede aplicada, hay un plan B y un boton «Comprobar autoensamblado».

## 0.3.1

El autoensamblado se activa solo al usar las herramientas de dibujo, sobre las capas del plugin, y se restaura al cambiar de herramienta. Marcador de enganche bajo el cursor.

## 0.3.0

Sectores de riego: nueva capa «riego_sectores» y herramienta para dibujarlos. Los laterales se recortan al lindero del sector y el lado se decide solo cuando el portalateral va por el borde. Retiro del borde configurable.

## 0.2.4

En Windows se recomienda epyt en vez de owa-epanet: owa no publica ruedas y pip intenta compilarlo. Corregida la lectura de la version del motor y silenciada la salida de epyt.

## 0.2.3

Boton «Comprobar» para volver a buscar el motor tras instalarlo, y las instrucciones de instalacion correctas para QGIS en Windows.

## 0.2.2

Corregido un AttributeError al calcular con el solver interno en modo PDA. Nuevas pruebas que ejercitan el analisis completo a traves del plugin.

## 0.2.1

Soporte de EPANET 2.3: se prefiere owa-epanet/epyt (2.3.5) sobre wntr (2.2). Corregido el criterio de convergencia, que con caudales de goteo daba hasta 58% de error. Arreglada la ruta owa-epanet, que nunca habia funcionado.

## 0.2.0

Modelo de demanda DDA/PDA de EPANET 2.2 seleccionable. Corregida una perdida de precision del 1% al escribir los caudales en el .INP. El solver interno ahora converge con amortiguamiento adaptativo. Caracterizado y avisado el sesgo del modo PDA con emisores pequenos.

## 0.1.10

El resumen avisa cuantos emisores trabajan bajo su presion minima y marca el CU impuesto por demanda fija. Explica la divergencia entre motores.

## 0.1.9

CORRECCION IMPORTANTE: en modo dependiente de la presion, los emisores autocompensantes quedaban sin consumo en el .INP y EPANET devolvia caudal y perdidas nulas. El resumen ahora es el mismo con los dos motores.

## 0.1.8

Declarada la compatibilidad con QGIS 4 (qgisMaximumVersion). Retirados los enlaces de ejemplo.

## 0.1.7

Panel de mensajes plegable a la derecha, con contador y copia al portapapeles.

## 0.1.6

Diagnóstico del portalateral: distingue falta de diámetro, desnivel o carga. Banda de regulación en emisores autocompensantes.

## 0.1.5

La detección del motor EPANET ya no importa wntr: abrir el panel dejó de congelar QGIS.

## 0.1.4

Nueva herramienta de tubería de conducción. Mensajes de validación accionables. Sanear topología asigna ids.

## 0.1.3

unload() desconecta las señales del proyecto: se acabó el RuntimeError al recargar.

## 0.1.2

Pestañas desplazables: el panel ya no aplasta a los demás paneles de QGIS.

## 0.1.1

Compatibilidad con Qt6 / QGIS 4 mediante una capa de resolución de enumerados.

## 0.1.0

Primera versión.
