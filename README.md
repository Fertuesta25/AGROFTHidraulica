# AGROFT HIDRÁULICA

Plugin de QGIS para el diseño hidráulico de redes de riego presurizado:
laterales con emisores, portalaterales de uno o varios diámetros, análisis con
EPANET, cálculo de la ADT y dimensionamiento de tuberías.

Versión 0.22.0 — esqueleto funcional. Compatible con QGIS 3.28+ (PyQt5) y QGIS
4.x (PyQt6). El núcleo de cálculo está probado (1 409 pruebas: 307 de la
interfaz, la barra, los iconos, los símbolos y el ciclo de vida, 154 del núcleo y
el catálogo, 110 de las ediciones masivas, los formularios y las tablas de
catálogo, 100 de sectorizar (67 del reparto y 33 del recorte contra el lindero),
82 de topología, revisión y perfil, 68 del diseño agronómico y la ETo, 49 del
reparto en turnos, 51 de tanques y válvulas, 49 de las etiquetas del plano, 49
del marco de plantación, 47 de la ficha técnica de la bomba y el almacén, 40 del
catálogo Pedrollo, 39 del autoensamblado, 35 de curvas de bomba, 30 de los
generadores, 28 del ejemplo de los dos depósitos, 15 de los turnos sobre las
capas, 13 de la escala del sistema de coordenadas, 13 del motor epyt
forzado, 24 del metrado, 21 del golpe de ariete, 21 del deshacer, 15 de la
presión nominal, 14 de los algoritmos de Procesos, 10 de la memoria de cálculo
4 de las tareas en segundo plano, 14 del estado de los emisores y la
uniformidad de emisión y 7 de la comparación DDA y PDA).
Diez de ellas
se contrastan contra el motor EPANET real y otras tantas contra `refet` y `pyet`
para la evapotranspiración. La interfaz está completa pero necesita pruebas
dentro de QGIS.

## Novedades de la 0.22: cómo trabaja cada emisor

### Estado de los emisores en el mapa

Cada emisor guarda ahora dos resultados más: **`q_pct`**, el porcentaje de su
caudal nominal que entrega de verdad, y **`estado_em`**, dónde cae su presión
frente a su banda de trabajo: *bajo mínimo* (un autocompensante deja de regular
y entrega menos), *en rango* o *sobre máximo* (la regulación ya no está
garantizada y la membrana trabaja forzada). En el grupo «Resultados», la capa
**Estado de los emisores** los pinta en rojo, naranja o verde, así que de un
vistazo se ve qué parte de la subunidad trabaja fuera de banda. Reemplaza a la
antigua «Emisores por debajo de su presión», que solo miraba un lado. Un
proyecto anterior recibe los dos campos nuevos la primera vez que se calcula.

### Aviso por encima de la presión máxima

Después de cada cálculo, si algún emisor pasa de su P máx el panel lo dice con
el peor caso y la lista de afectados, igual que ya hacía con los que no llegan
al mínimo. Es lo que pasa en la cabecera de una subunidad con mucho desnivel,
y la salida suele ser una reductora a la entrada o partir la subunidad.

### Uniformidad de emisión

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

### Comparar DDA y PDA

*Análisis → Comparar DDA y PDA* calcula la red dos veces con EPANET, por
demanda y dependiente de la presión, y da una tabla por sector con el caudal
pedido, el entregado en cada modelo, lo que falta en PDA y la presión mínima
en cada uno. Si el diseño está holgado, las dos coinciden y el plugin lo dice;
si no, el porcentaje que falta mide cuánto le falta a la red y en qué
sectores, que es más informativo que una presión negativa en DDA. Corre en
segundo plano y el resultado entra en la memoria de cálculo.

## Novedades de la 0.21

### Presión nominal: en marcha y con la red parada

Cada tubería con clase conocida se compara con su presión nominal
(1 bar = 10.197 m.c.a.) en dos situaciones. **En marcha**, con la mayor de las
presiones calculadas en sus dos extremos. **Parada**, con las válvulas de sector
cerradas y la bomba en cierre: el caudal cae a cero, la bomba sube a su altura
de cierre (la de la curva a Q = 0, escalada por n² si gira a otra velocidad) y
la línea de carga se vuelve horizontal. En la parte baja de una finca con
desnivel esa es, con mucho, la presión más alta que va a ver el tubo, y ningún
cálculo en régimen permanente la muestra. Una reductora (PRV) la limita aguas
abajo y se tiene en cuenta; una rompedora de presión (PBV) descuenta su consigna.

Sale como aviso en *Verificar red* y después de cada cálculo, con los tramos
afectados para ir a verlos en el mapa.

### Golpe de ariete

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

### Metrado de materiales

*Análisis → Metrado de materiales…* pide un porcentaje de desperdicio para la
tubería y guarda un libro **.xlsx** (hoja de totales, hoja por sector y notas) o
un **.csv** con punto y coma y coma decimal, que es lo que Excel en español abre
sin asistente. El .xlsx se escribe sin dependencias: QGIS no trae openpyxl en
todas sus instalaciones.

Las tuberías y los elementos (emisores por modelo, válvulas por tipo y
diámetro, bombas, hidrantes, tanques) se miden o se cuentan, así que son
exactos respecto del dibujo. Los **accesorios** son una estimación y van
marcados: tees y cruces por el número de tuberías que llegan a un nudo,
reducciones donde cambia el diámetro, codos de 45° o 90° por el ángulo del
dibujo, un conector por cada lateral que sale de un portalateral, un final de
línea por lateral y un tapón en cada extremo ciego. El sector es el campo
`subunidad` de las capas.

### Memoria de cálculo

*Análisis → Memoria de cálculo…* escribe en **PDF**, **ODT** (Word y
LibreOffice lo abren y dejan editar) o **HTML** todo lo que el plugin sabe de la
red: criterios de diseño, diseño agronómico, descripción de la red y de los
emisores, resultados hidráulicos con las tuberías de conducción y los nodos más
desfavorables, turnos, ADT y potencia, presión nominal, golpe de ariete,
metrado y observaciones. Cada sección aparece solo si hay con qué llenarla. El
título y el responsable salen de *Proyecto → Propiedades → Metadatos*.

### Deshacer con Ctrl+Z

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

### EPANET en segundo plano

El cálculo con EPANET corre en una tarea de QGIS (se ve en la barra de tareas,
abajo a la derecha) y el mapa sigue respondiendo. Los resultados se escriben
en las capas cuando la tarea termina. No se pueden lanzar dos cálculos a la
vez; si se lanza otro análisis mientras corre uno, el viejo se descarta.

### Algoritmos de Procesos

La caja de Procesos tiene un grupo **AGROFT Hidráulica** con cinco algoritmos:
*Calcular la red*, *Predimensionar diámetros por velocidad*, *Presión nominal y
golpe de ariete*, *Metrado de materiales* y *Memoria de cálculo*. Toman las
capas de nodos y tramos y dejan sus resultados en capas o archivos nuevos, sin
tocar las de entrada, así que sirven para correr por lotes, meter en el
modelador o llamar desde la consola:

```python
processing.run("agroft_hidraulica:calcular_red", {
    "NODOS": "red_nodos", "TRAMOS": "red_tramos", "MOTOR": 0,
    "SALIDA_NODOS": "TEMPORARY_OUTPUT", "SALIDA_TRAMOS": "TEMPORARY_OUTPUT",
})
```

Usan el catálogo de emisores de fábrica y los parámetros por omisión; el
diseño agronómico, los turnos y la ADT solo entran en la memoria cuando se
genera desde la barra, que es donde están.

---

## Instalación

1. Copie la carpeta `agroft_hidraulica` en el directorio de plugins de QGIS:

   - Windows: `C:\Users\<usuario>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\`
     (en QGIS 4: `...\QGIS\QGIS4\profiles\<perfil>\python\plugins\`)
   - Linux: `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`
   - macOS: `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`

2. Reinicie QGIS y actívelo en *Complementos → Administrar e instalar complementos*.

3. Motor EPANET (opcional pero recomendado). **En Windows**, abra el
   *OSGeo4W Shell* desde el menú de inicio, dentro del grupo de QGIS, y ejecute:

   ```
   python -m pip install --user epyt
   ```

   Reinicie QGIS y pulse *Comprobar* junto a «Motor EPANET» en la pestaña
   *Análisis*.

   No use `pip.main(...)` ni `sys.executable -m pip` desde la consola de Python
   de QGIS: en Windows `sys.executable` apunta a `qgis-bin.exe`, no al
   intérprete, así que o falla o instala donde QGIS no lo verá. Si prefiere la
   consola de QGIS, use la ruta real del intérprete:

   ```python
   import os, sys, subprocess
   py = os.path.join(sys.prefix, "python.exe")
   subprocess.run([py, "-m", "pip", "install", "--user", "owa-epanet"])
   ```

   **Qué paquete elegir:**

   | Paquete | Motor | Import | Instalación |
   |---|---|---|---|
   | `epyt` | EPANET **2.3.5** | 0.5 s | Rueda pura, funciona en Windows sin más |
   | `owa-epanet` | EPANET **2.3.5** | 0.01 s | **Sin ruedas: se compila**, exige Visual Studio |
   | `wntr` | EPANET 2.2.0 | 2.0 s | Rueda, pero arrastra pandas y scipy |

   En Windows use **`epyt`**: `owa-epanet` no publica ruedas precompiladas, así
   que pip intenta compilarlo y falla con *«Building windows wheels requires
   Microsoft Visual Studio»*. En Linux o macOS con compilador, `owa-epanet` es
   la opción más ligera.

   El plugin los detecta en este orden: `owa-epanet` → `epyt` → `wntr` →
   ejecutable en el PATH, y muestra la versión del motor en la pestaña
   *Análisis*.

   Con `epyt` los errores y avisos de EPANET no llegan como excepciones sino
   como *warnings* de Python, y el detalle del error (el que nombra la válvula
   o el nudo culpable) lo imprime en la consola. Desde la 0.20.2 el plugin
   recoge las dos cosas y las muestra en el panel igual que con los otros
   motores: un archivo que EPANET rechaza ya no pasa como cálculo correcto.
   Como `owa-epanet` va primero en la detección, `tests/test_motor_epyt.py`
   fuerza `epyt` para que ese camino se pruebe en cualquier máquina.

   Sin motor instalado el plugin usa su **solver interno**, que resuelve redes
   ramificadas —que es lo que son casi todas las redes de riego— y coincide con
   EPANET dentro de 0.02 m de presión en los casos probados. El botón *Calcular
   con EPANET* también acepta `epyt`, `owa-epanet` o el ejecutable `epanet2` si
   están en el PATH.

## Requisitos del proyecto de QGIS

**El proyecto debe estar en un CRS proyectado en metros** (UTM 18S / EPSG:32718
para San Martín y Ucayali). El plugin lo verifica al crear las capas: en
coordenadas geográficas las separaciones y longitudes no serían reales.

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
   largo y se cortan en el borde real (ver *Sectores de riego* más abajo).
5. Para una subunidad completa, use *Dibujar portalateral*: coloca las salidas
   cada `separación entre laterales`, genera los laterales al lado que
   corresponda, y dimensiona el portalateral —telescópico si está marcado.
6. Ponga el origen del agua. Si riega **por gravedad**, *Reservorio*: un clic
   donde está el espejo de agua, y edite `carga_fija` con su cota real. Si el
   agua la impulsa una **bomba**, defina su curva y use *Dibujar bomba*: dos
   clics, succión e impulsión (ver *Bombas* más abajo).
7. **Una el origen con la red**: *Dibujar tubería de conducción*, desde el reservorio o la impulsión de la bomba hasta la cabecera del
   portalateral. Sin este paso el origen queda suelto y ningún nodo recibe agua.
   Los extremos se enganchan al nodo que ya exista en ese punto; el plugin
   activa el autoensamblado por usted (ver más abajo). Si la conducción se
   replantea a medida, ponga los metros en *Longitud por vértice* (ver
   *Dibujar a medida* más abajo).
8. **Análisis ▾** → *Verificar red* dice si falta algo antes de calcular;
   *Predimensionar por velocidad* asigna diámetros a lo que no los tenga; y
   *Calcular* resuelve la red y abre el grupo **Resultados** con la presión, la
   velocidad, el gradiente y el caudal (ver más abajo). Las capas de diseño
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

## Diseño agronómico

Hasta la 0.7 el plugin arrancaba con el emisor ya elegido —«goteros de 4 L/h
cada 0.5 m»—, que es justo la **conclusión** del diseño agronómico, no su punto
de partida. *Proyecto ▾ → Diseño agronómico* hace el camino completo:

```
ETo → ETc → ETc localizada → necesidades netas → necesidades totales
    → dosis por planta → tiempo de riego → nº de emisores y caudal
    → turnos que caben en la jornada → caudal del cabezal
```

y al aceptar deja el caudal del emisor, la separación entre emisores y la
separación entre laterales en la pestaña *Dibujo* del panel. Lo que se dibuja
después ya es el diseño calculado.

### La ETo, por tres caminos

| Método | Datos que pide | Cuándo |
|---|---|---|
| La escribe usted | ETo mensual | Ya viene de un balance hídrico o de un estudio validado |
| Hargreaves-Samani (ec. 52) | T máxima y mínima, latitud | Estación rural que solo mide temperatura |
| Penman-Monteith FAO-56 (ec. 6) | T, HR, viento, radiación o insolación | La de referencia, y la que se exige en una tesis |

Las ecuaciones llevan su número de la FAO-56 en el código, para que se puedan
comprobar contra el documento. La radiación extraterrestre coincide **exacto**
con la de `refet`, y Penman-Monteith con ella dentro de 0.002 mm/día en cinco
sitios distintos, de Ucayali a Juliaca. Hargreaves queda dentro del 1% de
`pyet`; la diferencia es que `pyet` usa calor latente variable con la
temperatura y la FAO-56 lo fija en 2.45 MJ/kg.

La presión atmosférica de la ETo sale de la fórmula simplificada de la FAO-56
(ec. 7) y no de la atmósfera estándar que usa el cálculo de NPSH. No es un
descuido: la constante psicrométrica tiene que salir de la misma expresión que
usan CROPWAT y las tablas del manual, o el resultado no cuadraría con el de
nadie.

### El mes de diseño no es el de mayor ETc

Es la corrección de fondo que trae esta versión. El mes que manda es el de
mayor necesidad **neta** —ETc localizada menos lluvia efectiva—, no el de mayor
ETc. En la selva no es el mismo mes:

> En Neshuya la ETo sube en septiembre, pero ese mes llueve 200 mm. El mes que
> de verdad exige riego es agosto, con 95 mm de lluvia y menos ETo.

Y el coeficiente de localización entra en esa elección, porque escala la ETc
pero no la lluvia. El gráfico lo enseña en dos paneles: arriba ETo y ETc,
abajo la necesidad neta con el mes de diseño marcado. La lluvia efectiva se
saca de la lluvia mensual por el método del USDA-SCS, el que trae CROPWAT.

### Coeficiente de localización

Se calculan las cuatro fórmulas clásicas y se enseña la tabla, en vez de
esconder la elección: **Keller y Karmeli** (Kl = P + 0.15(1−P)), **Freeman y
Garzoli** (P + 0.5(1−P)), **Decroix** (0.1 + P) y **Hoare** (P + 0.5·P(1−P)).
Además está la regla de Pizarro —descartar el mayor y el menor y promediar los
dos centrales—, que es la opción por defecto, y la casilla para escribir un Kl a
mano. Con el 65% de área sombreada las cuatro dan entre 0.703 y 0.825: la
diferencia no es despreciable y conviene que se vea.

### Los dos convenios de eficiencia

Hay dos en la literatura y dan resultados distintos, así que se elige
explícitamente:

- **Solo la eficiencia** (FAO, Keller): Nt = Nn / (Ea · (1−LR)).
- **Eficiencia × uniformidad** (Pizarro, Rodrigo López): Nt = Nn / (CU · Ea · (1−LR)).

Elegirlo evita el error clásico de contar la uniformidad dos veces.

### Lavado de sales

La fracción de lavado depende del sistema: en localizado de alta frecuencia el
suelo está casi siempre húmedo y el lavado es más eficiente, LR = CEa/(2·CEe)
(Rhoades); en aspersión, LR = CEa/(5·CEe − CEa) (Ayers y Westcot, FAO-29).

### Área humedecida: sobre el marco o sobre la copa

En cultivos de marco ancho esta elección decide si hacen falta cuatro emisores
o dieciséis, así que está a la vista y no escondida. Referido al marco de
plantación, una palma de 9 × 7.8 m tendría que humedecer 23 m² para llegar al
33%; referido a la proyección de la copa —lo que hacen Keller y Bliesner en
cultivos de marco ancho— la exigencia baja en proporción al área sombreada. El
porcentaje exigido también se puede fijar a mano: en la selva, donde la lluvia
moja el resto del suelo, no tiene el mismo sentido que en la costa.

### Aspersión y microaspersión

En aspersión no hay coeficiente de localización —se moja todo— y la
comprobación que manda es otra: la **pluviometría del sistema** (caudal del
aspersor dividido por el marco de riego, en mm/h) contra la **velocidad de
infiltración básica** del suelo. Si la supera hay encharcamiento y escorrentía,
y el plugin lo dice. El tiempo de cambio de postura entra en la cuenta de
turnos. La microaspersión va aparte del goteo, con su propio diámetro mojado y
su exigencia de área humedecida del 50%.

### Lo que RedRiego no podía hacer

`comprobar_contra_red()` compara el caudal que la red entrega **de verdad** —el
que sale del cálculo hidráulico, con las presiones reales de cada emisor— con
el que el cultivo necesita, y avisa si la subunidad se queda corta o larga. Que
las dos cifras cuadren no es automático, porque los emisores no trabajan todos
a su presión nominal: es justamente lo que la simulación aporta al diseño
agronómico.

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

Los nombres son los de la traducción al castellano de epanet-js, con la sigla
de EPANET delante: así aparecen en la ventana de la válvula, en el formulario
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
2000 m» dibujada en 3857 sobre Tarapoto mide **1987 m** en el campo y los
sectores salen un 1.3 % de más — sin que nada parezca mal. Desde la 0.13.8 se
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

## Catálogo de tuberías

El catálogo trae **413 diámetros** de norma, en cuatro familias, y se elige
material y **clase de presión** antes del diámetro. El desplegable de diámetros
y el dimensionamiento automático se quedan dentro de la clase elegida: no tiene
sentido que el plugin proponga una PN 25 cuando lo que hay comprado es PN 10.

| Material | Norma | Clases | Diámetros |
|---|---|---|---|
| **PVC** | NTP-ISO 4422 | C-5, C-7.5, C-10, C-15 | 1/2" a 18" (DE 20 a 450 mm) |
| **PE 80** | NTP-ISO 4427:2008 | PN 3.2 a PN 25 | DN 16 a 500 mm |
| **PE 100** | NTP-ISO 4427:2008 | PN 4 a PN 25 | DN 16 a 500 mm |
| **PE riego** | — | PN 2.5 y PN 4 | 12 a 40 mm |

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

## Los cuatro criterios de dimensionamiento

| Criterio | Dónde está | Qué hace |
|---|---|---|
| Velocidad admisible | `core.dimensionado.por_velocidad` | Menor diámetro comercial con v ≤ v_max |
| Variación de presión | `core.dimensionado.verificar_lateral` | Christiansen con primera salida a media separación, corrección de Jensen-Fratini y longitud equivalente por conexión del emisor. La "regla del 20%" generalizada al exponente x real: Δp_adm = (Δq/q)/x · p_nom. En emisores autocompensantes (x ≈ 0) el caudal no depende de la presión, así que lo que manda es la banda de regulación: Δp_adm = p_max − p_min |
| Diámetro económico | `core.dimensionado.por_diametro_economico` | Mínimo costo anual = CRF·(costo·L) + tarifa·kWh/año. Requiere precios cargados en el catálogo |
| Telescópico | `core.dimensionado.dimensionar_portalateral` | Programación dinámica con frente de Pareto sobre (pérdida, costo), con diámetro no creciente aguas abajo y tope de diámetros distintos. Es el **óptimo exacto**, verificado contra enumeración exhaustiva |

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

## Modelo de emisor

Seleccionable por proyecto en la pestaña *Proyecto*:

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
equivalente por accesorios (ver más abajo), así que EPANET calcula con 1100 m.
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
—ver más abajo—, que es una igualdad exacta, y las dos comparaciones nuevas lo
vigilan.

## Pérdida de carga: continua, local y gradiente

Un tramo pierde carga por dos motivos, y desde la 0.9.0 se guardan por separado:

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

## Estructura

```
plugin.py      el esqueleto: estado, carga y descarga, barra y despacho
acciones/      las acciones del plugin, una clase mixin por tema
  proyecto     capas, formularios, sanear, cotas del DEM
  dibujo       herramientas de dibujo y autoensamblado
  edicion      emisores del sector, longitud, repetir, borrar, partir, unir
  lienzo       coordenadas del lienzo y la herramienta de señalar
  sectores     sectores, sectorizar un lote, siembra
  agronomia    diseño agronómico y ficha de la bomba
  analisis     verificar, perfil, turnos, cálculo, resultados, ADT, INP
  informes     presión nominal, golpe de ariete, metrado, memoria
  comun        el paso de deshacer y ayudas compartidas
procesos/      proveedor y algoritmos de la caja de Procesos
compat.py      capa Qt5/Qt6 y QGIS 3/4 (enums, QAction, tipos de campo)
diagnostico.py comprobación de compatibilidad desde la consola de QGIS
core/          Python puro, sin QGIS — todo lo testeable
  catalogo     tuberías y emisores (JSON editable)
  hidraulica   Hazen-Williams, Darcy-Weisbach/Swamee-Jain, Christiansen, CU/DU
  geometria    polilíneas, puntos equidistantes, perpendiculares, polígonos
               (pertenencia, alcance de un rayo dentro del sector, recorte)
  agronomia    del cultivo al caudal del emisor: Kl, lavado, dosis, turnos
  eto          evapotranspiración FAO-56: Hargreaves, Penman-Monteith, radiación
  bomba        curvas H-Q, rendimiento, BEP, leyes de semejanza y punto de trabajo
  bombas_pedrollo las 63 curvas de la serie F (EN 733, 60 Hz), transcritas
  npsh         NPSH disponible: atmósfera, presión de vapor y cavitación
  unidades     conversiones para teclear una ficha en las unidades del fabricante
  red          modelo de datos: Nodo, Tramo, Red, validación, topología
  revision     los problemas de la red, uno a uno y con sus culpables
  perfil       series del perfil longitudinal: terreno y línea piezométrica
  solver       solver para redes ramificadas con emisores dependientes de presión
  inp          escritura de .INP y lectura de .RPT
  epanet       detección y ejecución del motor (wntr / epyt / owa / ejecutable)
  dimensionado los cuatro criterios
  turnos       reparto de sectores en turnos, cronograma y recorte de la red
  sectorizar   rejilla girada, reparto, retales y calles
  siembra      marco de plantación: líneas, plantas y densidad
  etiquetas    qué se etiqueta y la expresión que lo escribe
  red          modelo: nodos (union, emisor, reservorio, tanque…) y tramos
               (tubería, bomba, válvula con sus seis tipos de EPANET)
  adt          altura dinámica total desglosada y selección de bomba
  presiones    presión nominal en marcha y con la red parada
  emisores     estado de cada emisor frente a su banda y uniformidad de emisión
  comparar     la misma red en DDA y en PDA, con el déficit por sector
  ariete       golpe de ariete: Korteweg, Joukowsky, Michaud, Mendiluce
  metrado      tuberías, elementos y accesorios por sector
  memoria      la memoria de cálculo en HTML
  xlsx         escritor de .xlsx sin dependencias
gis/           puente con QGIS
  deshacer     búfer de edición, pasos de deshacer y pilas enlazadas
  tareas       cálculos en segundo plano con QgsTask
  capas        esquema y creación del GeoPackage (nodos, tramos, sectores)
  sectores     capa de polígonos ↔ core.geometria: lectura, CRS, dibujo, área
  enganche     enganche propio del plugin + autoensamblado temporal del proyecto
  almacen      catálogos que sobreviven al proyecto (bombas), en el perfil de QGIS
  grupo_resultados los grupos «Resultados» y «Turnos de riego»
  turnos       qué emisor cae en qué sector; escribe y pinta el turno
  edicion      cambios masivos: emisores por sector, longitud de tramos
  topologia    partir, unir, invertir y repetir sobre las capas
  formularios  formulario de atributos: pestañas, filas, grupos condicionales
  dem          muestreo de cotas y perfiles
  constructor  capas ↔ modelo, saneamiento de topología
  resultados   volcado de resultados y simbología
  sectorizar   recorte de la rejilla contra el lindero, con GEOS
  siembra      recorte de las líneas de siembra y escritura de las dos capas
  etiquetas    etiquetado de las capas del grupo Resultados
gui/           interfaz
  barra        catálogo de acciones y barra de herramientas
  herramientas QgsMapTool de dibujo y de señalar
  generadores  polilínea + configuración → nodos y tramos
  dialogos     ventanas de edición, repetición y revisión
  dialogo_agronomia clima, cultivo y sistema; el resultado va al dibujo
  dialogo_bomba ficha técnica: tabla, unidades, BEP, NPSH y catálogo
  dialogo_turnos reparto editable, cronograma y avisos
  dialogo_elementos niveles del tanque y tipo/consigna de la válvula
  dialogo_sectorizar criterio, calles, carretera y azimut
  dialogo_siembra marco, separaciones y distancias al borde
  dialogo_etiquetas qué campos se etiquetan, tamaño, halo y flecha
  cuadro_medida cuadro flotante con la medida junto al cursor
  lienzo       paleta y ejes comunes a todos los gráficos
  perfil       dibujo del perfil con QPainter (sin matplotlib)
  grafico_bomba altura, rendimiento y NPSH en paneles apilados
  grafico_eto  demanda mensual y necesidad neta, con el mes de diseño
  panel        panel acoplable: los parámetros
  exportar     la memoria a PDF, ODT o HTML con Qt
resources/
  iconos/      40 SVG generados por gen_iconos.py: tarjeta teñida por grupo
  simbolos/    7 SVG de gen_simbolos.py: lo que se pinta sobre la ortofoto
tests/         1 409 pruebas (núcleo, topología, interfaz, ciclo de vida, enganche)
```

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

## Si algo no carga

Ejecute el diagnóstico en la consola de Python de QGIS —comprueba uno por uno
todos los nombres de Qt y QGIS que usa el plugin, sin necesidad de cargarlo:

```python
ruta = r"C:\Users\Usuario\AppData\Roaming\QGIS\QGIS4\profiles\QGIS 4.0\python\plugins\agroft_hidraulica\diagnostico.py"
exec(open(ruta, encoding="utf-8").read())
```

Imprime la versión de QGIS, Qt y PyQt, y una línea OK/FALLA por cada elemento.

## Pruebas

```sh
python3 tests/test_core.py          # núcleo de cálculo
python3 tests/test_ciclo_vida.py    # cargar / descargar / recargar el plugin
python3 tests/test_generadores.py   # lo que se escribe en las capas
python3 tests/test_bomba.py         # curvas de bomba, contra EPANET
python3 tests/test_edicion.py       # ediciones masivas y formularios
python3 tests/test_topologia.py     # partir, unir, invertir, repetir, revisar
python3 tests/test_ficha_bomba.py   # unidades, rendimiento, BEP, NPSH, catálogo
python3 tests/test_agronomia.py     # ETo, Kl, dosis, turnos, aspersión
python3 tests/test_enganche.py      # autoensamblado: activar y restaurar
python3 tests/test_turnos.py        # reparto en turnos, cronograma, recorte
python3 tests/test_turnos_gis.py    # qué emisor cae en qué sector
python3 tests/test_bombas_pedrollo.py  # la transcripción del catálogo
python3 tests/test_valvulas_tanques.py # tanques, válvulas y el .INP
python3 tests/test_dos_depositos.py # flujo por gravedad entre dos depósitos
python3 tests/test_sectorizar.py    # partir un lote: rejilla, reparto y retales
python3 tests/test_sectorizar_gis.py # el recorte contra el lindero, con GEOS
python3 tests/test_siembra.py       # el marco de plantación y su recorte
python3 tests/test_etiquetas.py     # etiquetas del plano y flecha de sentido
python3 tests/test_escala.py        # ¿los metros del mapa son metros del suelo?
python3 -m pytest tests/ -q         # todo junto
```

Las del reparto en turnos no comprueban la lista concreta que devuelve el
algoritmo hoy —cambiaría con cualquier mejora del equilibrado sin que nada esté
mal— sino **propiedades** que todo reparto correcto cumple: ningún turno se pasa
del caudal, no se pierde ni se duplica un sector, el número de turnos no baja de
la cota teórica, y el mismo dato da siempre el mismo reparto aunque se cambie el
orden de entrada.

El recorte de la red se prueba sobre una topología dibujada a propósito para que
la regla ingenua dé mal: la matriz cruza el sector A camino del B, así que
cerrarla «porque está dentro de A» dejaría a B sin agua. Y hay una prueba que
recorre **todos los subconjuntos de turnos posibles** y comprueba que ningún
emisor se quede sin camino a la fuente, que es la propiedad que de verdad
importa y la que caza el error sin tener que adivinar qué nodo se cierra de más.

Dos gazapos que salieron al escribirlas, y que estaban en el código, no en las
pruebas: la cota del número mínimo de turnos dividía el caudal total entre la
capacidad **incluyendo los sectores que no caben en ningún turno**, y daba tres
donde bastaban dos; y el reparto arrancaba solo del primer ajuste decreciente,
que necesita un turno de más en casos tan corrientes como 4+4+3+3+3+3 en turnos
de 10.

Dos pruebas nuevas de `TestContraEpanet` encienden las **pérdidas locales**, que
todas las demás apagaban, y comparan los dos motores con ellas puestas; otra
comprueba que el desglose continua/local y el gradiente salgan iguales con los
dos. La primera versión de esas pruebas **pasaba sin arreglar nada**: la red de
goteo que usan las demás comparaciones pierde 0.02 m en total, y el 10% de eso
cabe de sobra dentro de la tolerancia de 5 cm. Con microaspersores la pérdida
sube a 11 m, el 10% es más de un metro, y entonces sí falla.

El aviso de gradiente se prueba con un tramo al que se le pone el gradiente a
mano: que una matriz a 100 m/km se avise y un lateral al mismo gradiente no —en
un lateral de 16 mm es lo normal—, que el umbral dependa del tipo, que una bomba
no tenga gradiente, y que sin cálculo previo no se revise nada. Y una prueba más
comprueba que el aviso **llegue al panel**, no se quede en el módulo.

Un guardián nuevo compara los campos de las capas falsas con los del esquema
real. Van escritos a mano —`capas.py` importa `qgis.core`, que no existe todavía
cuando se cargan los dobles— y cuando se quedan atrás no fallan: el volcado de
resultados salta los campos que no encuentra, así que un campo nuevo se
escribiría en el vacío y todas las pruebas seguirían en verde. Pasó con `hf_c_m`
y `hf_l_m`, y por eso ahora hay una prueba que lo mira.

Las cinco pruebas de `TestContraEpanet` escriben un .INP, lo resuelven con
EPANET real y comparan nodo a nodo con el solver interno. Se omiten solas si no
hay motor instalado.

`test_ciclo_vida.py` simula `qgis.core` y `qgis.gui` sobre PyQt, sin QGIS, y
comprueba que `unload()` desconecta las señales del proyecto, que no se acumulan
conexiones al recargar, y que el panel tolera que sus widgets ya estén
destruidos. También **ejercita `correr_analisis` de principio a fin** con los
dos motores y con DDA y PDA, sustituyendo solo las capas de QGIS: sin eso, un
fallo tan simple como usar una variable de la otra rama de un `if` solo aparece
cuando el usuario pulsa el botón. Se omite si no hay PyQt disponible.

`test_generadores.py` sustituye las clases de `qgis.core` por equivalentes mínimas
—punto, geometría, feature, capa— y comprueba **sobre la geometría de los nodos
que realmente se escriben** lo que el usuario ve en el mapa: que ningún emisor
caiga fuera del lindero (cuadrado, trapecio, triángulo y polígono con hueco),
que el lado se decida solo, que dibujar el mismo lindero al revés dé el mismo
resultado, que el retiro deje libre el borde, que el caudal del tramo de
cabecera cuadre con los emisores creados y que sin sector el comportamiento
anterior no cambie.

`test_enganche.py` sustituye `QgsSnappingConfig`, `QgsTolerance` y `QgsProject`
por dobles **fieles a PyQGIS**: la configuración se devuelve por valor y no
existe constructor de copia, y `IndividualLayerSettings` distingue su firma
vigente de la obsoleta. Comprueba que el enganche se aplique solo a las capas
del plugin, que restaurar devuelva **exactamente** la configuración previa
—incluida la de las capas ajenas—, que activar dos veces no guarde como
«original» el estado que puso el plugin, que se use la firma de seis argumentos,
que el plan B entre en juego si el modo por capa no surte efecto, y que una
versión de QGIS con otros enumerados avise en vez de reventar. Los dobles de la
0.3.1 eran demasiado complacientes —tenían constructor de copia— y por eso
dejaron pasar el fallo que impedía que el autoensamblado se activara. Cubre
también el enganche propio: que el vértice gane al segmento, que el lindero de un
sector sirva para engancharse y que releer recoja lo dibujado después.

Desde la 0.8.2 las capas falsas pueden estar **fuera del proyecto, inválidas o
sin CRS**, que son los tres estados que llevaban al cierre en seco de QGIS 4.0.
Siete pruebas comprueban que ninguna de las tres llegue a la configuración, que
las capas ajenas que ya no están tampoco se toquen, que si no queda ninguna
capa útil se diga en vez de escribir a ciegas, y que `restaurar()` purgue lo que
desapareció mientras dibujaba. En `test_ciclo_vida.py`, otras tres: que las
herramientas **no llamen** a `snapToMap()`, que el índice del plugin mande sobre
el de QGIS aun con la casilla marcada, y que esa casilla nazca apagada y
encienda de verdad el plan B al marcarla. Las tres mutaciones —dejar la casilla
marcada de fábrica, no conectar su señal y quitar la explicación de *Comprobar
autoensamblado*— hacen fallar entre una y dos pruebas.

Los tres anclajes de «Ajustar longitud» se prueban sobre el mismo lateral y el
mismo cambio, para poder compararlos: que anclando arriba se mueva el final y lo
que cuelga, que anclando abajo en bloque se mueva la red hacia la fuente **sin
que ninguna tubería cambie de longitud**, que absorbiendo no se mueva nada más
que el arranque y sí cambie la tubería de encima, que los tres dejen la longitud
pedida, y que llamar sin decir nada siga haciendo lo de siempre. Una prueba más
sube hasta el plugin y comprueba que el anclaje elegido en la ventana **llega a
la geometría**: sin ella, olvidar un argumento en la llamada deja tres opciones
que hacen lo mismo y ninguna prueba de `edicion` se entera, porque allí el
anclaje llega como parámetro. Se comprobó reintroduciendo ese olvido.

`test_edicion.py` trabaja sobre dobles de las capas que **aplican de verdad** los
cambios de atributos y de geometría, así que comprueba el resultado y no que se
haya llamado a un método: que el sector alcance solo a sus emisores, que la
agrupación se respete, que estirar un tramo deje la longitud exacta y arrastre lo
que cuelga sin deformarlo, y que el esquema del formulario cubra todos los campos
de las capas —si mañana se añade uno y se olvida en el formulario, la prueba lo
detecta—.

El **diámetro interior derivado** se prueba evaluando la expresión, no leyéndola:
un intérprete mínimo del subconjunto de expresión que usa la traduce a Python y
la ejecuta para las 413 tuberías del catálogo. Además se comprueba que una terna
inexistente no borre lo que hubiera, que las comillas de las pulgadas no rompan
la cadena, y que el valor por omisión se marque para **reevaluarse al editar** y
no solo al crear —si solo se aplicara al crear, cambiar de tubería no cambiaría
el diámetro—. Seis mutaciones lo confirman; una de ellas, quitarle el catálogo a
la llamada del plugin, no la cazaba nada hasta que se añadió la prueba del
eslabón entre el panel y el formulario.

Los formularios se prueban construyéndolos de verdad contra un doble que imita a
QGIS donde importa: **el contenedor nace siendo caja de grupo**, igual que desde
la 3.32. Si se quitara la llamada a `setType(Tab)`, cuatro pruebas fallan. Otras
comprueban que la pestaña de tubería y la de bomba se excluyan, que las
expresiones de visibilidad nombren tipos que existen de verdad en el modelo y que
`fid` no acabe en el formulario.

`test_topologia.py` trabaja sobre esos mismos dobles y comprueba lo que de
verdad importa de cada operación: que partir y volver a unir devuelva la
longitud exacta; que el nodo nuevo caiga sobre la línea aunque se pinche a un
lado; que partir una tubería con codo conserve el codo; que unir se niegue en un
emisor y **no lo borre**; que las copias de un lateral conserven el emisor y su
caudal y no arrastren los resultados del cálculo anterior; que cada copia parta
el portalateral cuando hace falta y se cuelgue de la salida cuando ya existe; y
que la red siga entera después de todo ello.

Cada uno de esos fallos se reintrodujo a mano para comprobar que la prueba lo
caza. Los cinco que se probaron —la abscisa mal medida al partir, el guardián
del emisor al unir, copiar los campos de resultado, una acción de la barra sin
método que la atienda y sacar todas las acciones sueltas a la barra— hacen
fallar entre una y siete pruebas.

`test_ficha_bomba.py` cubre lo que la ficha aporta: que la ida y vuelta entre
unidades no pierda nada, que «12,5» y «12.5» se lean igual, que el BEP se afine
con la parábola en vez de quedarse en el punto tabulado más alto, que el
rendimiento no se extrapole fuera de lo que trae la ficha, que el NPSH
disponible dé 10.33 m al nivel del mar y 6.79 m a 3 400, y que **la misma bomba
con la misma succión pase al nivel del mar y cavite en la sierra**. Otra prueba
comprueba que las curvas guardadas por la 0.6 se sigan abriendo, y otra que la
equivalencia de un bar salga de la misma gravedad que usa el cálculo de pérdida
de carga —cuando se escribió, `bomba.py` usaba 9.81 y `hidraulica.py` 9.80665, y
la prueba lo destapó—.

`test_agronomia.py` contrasta la evapotranspiración contra dos
implementaciones independientes —`refet` y `pyet`, que se saltan si no están
instaladas— y comprueba lo que de verdad decide un diseño: que 1 mm sea 1 L/m²,
que doblar el intervalo doble el tiempo de riego pero **no** el caudal
instantáneo, que los dos convenios de eficiencia den distinto y en la proporción
correcta, que la regla de Pizarro caiga entre el mayor y el menor de los cuatro
Kl, que la aspersión avise cuando la pluviometría pasa de la infiltración, y que
**el mes de diseño sea el de mayor necesidad neta y no el de mayor ETc**.
Cuatro fallos se reintrodujeron a mano —olvidar el Kl, cruzar las fórmulas de
lavado entre sistemas, meter el intervalo en el caudal instantáneo e ignorar la
referencia del área humedecida— y los cuatro hacen fallar alguna prueba.

El enganche de partir se prueba en `test_topologia.py` sobre un portalateral con
codo cruzado por un lateral: que enganche al cruce, al codo y a un nodo suelto
que quedó encima; que gane el más cercano al clic; que con tolerancia cero no
enganche a nada; y que partir por el punto enganchado deje el nodo **exactamente
en el cruce**, que es lo único que de verdad importa. La prueba del guardián de
los extremos hubo que rehacerla: la primera versión ponía un nodo propio junto al
arranque, pero los nodos propios ya se descartan por su id y los codos por su
índice, así que ninguno llegaba a medir la abscisa y quitar el guardián no hacía
fallar nada. Con un **cruce a tres centímetros del arranque** sí: es el único
candidato que puede caer ahí.

Los dobles de las capas llevan el campo **`fid`** y su proveedor lo trata como
lo que es en un GeoPackage: una clave primaria única. Sin eso, los dobles
dejaban pasar la clase de fallo que consiste en duplicar un elemento
arrastrando su clave —el error real era «UNIQUE constraint failed:
red_tramos.fid» al partir un tramo o repetir un lateral—. Al añadir el campo,
dieciséis pruebas empezaron a fallar de golpe.

Los **lectores de geometría** del doble —`asPoint`, `asPolyline`, `asPolygon`—
devolvían la lista de puntos fuese cual fuese el tipo. PyQGIS no: pedirle la
polilínea a un punto lanza «Point geometry cannot be converted to a polyline».
Con el doble complaciente, `edicion._puntos` —que se llama con nodos y con
tramos— pasaba las pruebas leyendo nodos como si fueran líneas, y «Ajustar
longitud» reventaba en QGIS en su primera línea útil. Al exigirle el tipo al
doble, seis pruebas fallaron con el mismo rastro que traía el usuario, y el
lector pasó a resolver los dos casos.

El **índice espacial** de los dobles guardaba cada elemento por su primer
vértice, no por su caja envolvente. Con nodos da igual, y por eso pasó
desapercibido; con líneas no: una tubería que cruza a otra puede arrancar
lejísimos del cruce, y un índice así no la encuentra nunca. Al hacerlo fiel —y
al añadir `QgsRectangle` y un `QgsFeatureRequest` que de verdad filtra por
fid, que hasta entonces eran clases vacías fabricadas al vuelo— el enganche a
cruces pasó de «funciona en las pruebas» a funcionar. Reintroducir el índice
por el primer vértice hace fallar cinco pruebas.

Los **iconos** se prueban contra el propio generador: que todos sean XML válido
—un SVG mal formado no da error, Qt lo descarta y el botón sale vacío, que es lo
que pasó al repintar dejando dos `stroke-opacity` en el mismo elemento—, que
cada uno lleve su tarjeta del color de su grupo, que ninguno conserve un color
del estilo de línea, que el color esté definido para todos, y que **los ficheros
del disco sean exactamente los que produce el script**. Volver al estilo de
línea sin querer hace fallar 94 pruebas.

Dos más vigilan el grosor: que ningún trazo pase de 1.9 px en pantalla y que
convivan un trazo fino y uno grueso con al menos un 30% de diferencia. Los
números van escritos en la prueba y **no leídos del generador**, y eso importa:
la primera versión los leía de `gen_iconos.py`, así que devolver el trazo grueso
de la 0.9.2 movía la prueba con el fallo y las dos seguían en verde.

La barra se prueba en `test_ciclo_vida.py`, contra una barra de Qt real: que no
haya claves repetidas, que **todos los iconos existan en disco**, que cada
acción tenga un método que la atienda y que el despacho no nombre acciones que
ya no están, que las agrupadas no aparezcan además sueltas, que solo una
herramienta quede hundida a la vez, y que al recargar el plugin las acciones de
la instancia anterior ya no disparen nada.

## Compatibilidad de versiones

`metadata.txt` declara `qgisMinimumVersion=3.28` y `qgisMaximumVersion=4.99`.
Declarar el máximo es obligatorio para QGIS 4: si no está, QGIS lo deduce como
`<mayor del mínimo>.99` —es decir 3.99— y marca el plugin como incompatible.
Además `supportsQt6=True` es lo que permite que QGIS 4 lo cargue.

Siete pruebas de `TestMetadatos` verifican esto, para que un cambio de versión
no vuelva a dejar fuera a QGIS 4.

## Rendimiento de la interfaz

Abrir el panel no importa ningún motor: solo comprueba con `find_spec` si el
paquete está instalado, lo que tarda menos de un milisegundo. El import de
verdad —`wntr` arrastra pandas, scipy, matplotlib y networkx— se hace la
primera vez que se pulsa *Calcular con EPANET*, con cursor de espera y un aviso
previo, porque puede tardar decenas de segundos y QGIS queda sin responder
mientras carga.

Si detecta el motor y luego lo instala o desinstala, `core.epanet` cachea el
resultado: use `limpiar_cache_motor()` o reinicie QGIS.

## Al recargar el plugin

`unload()` desconecta las señales del proyecto, suelta la herramienta de mapa
activa, quita la barra de herramientas y el menú, y destruye el panel. Sin ese
orden, la instancia anterior seguía respondiendo a `layersAdded` y tocaba
widgets ya destruidos:

    RuntimeError: wrapped C/C++ object of type QComboBox has been deleted

Como segunda línea de defensa, los métodos del panel comprueban con
`compat.vivo()` que sus widgets sigan existiendo antes de tocarlos.

## Pendiente

- Catálogos: los diámetros son de norma, pero cada fabricante publica su tabla
  y hay tolerancias: **contrástela con la del proveedor** antes de firmar. Los
  costos vienen en cero: cárguelos antes de usar el criterio económico (el
  panel, pestaña *Proyecto → Catálogos → Exportar*, genera los JSON editables).
- Memoria de cálculo imprimible (datos, tablas, ADT, curva y metrados).
- Golpe de ariete en la impulsión (Joukowsky/Allievi) para justificar la clase
  de tubería.
- Que el caudal del turno más exigente pase solo al cálculo de la ADT y a la
  selección de bomba: hoy se lee del informe y se teclea.
- Simulación en período extendido: es lo único que le saca partido de verdad
  al tanque, que hoy se calcula como una carga fija en su nivel inicial.
- PSV, FCV y GPV en el solver interno; hoy van al .INP y se calculan abiertas.
- Reporte imprimible (memoria de cálculo + metrados).
- Traducción de la interfaz.

## Licencia

Código propio, sin dependencia de epanet-js. Los motores hidráulicos que usa
(EPANET de la USEPA, wntr, epyt, owa-epanet) son de dominio público o con
licencia permisiva.
