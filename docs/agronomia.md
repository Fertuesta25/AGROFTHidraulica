# Diseño agronómico

Del clima y el cultivo al caudal del emisor: ETo, Kl, lavado, dosis, turnos y lo que pasa al dibujo.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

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
separación entre laterales en el panel Diseño (herramientas Lateral y Portalateral). Lo que se dibuja
después ya es el diseño calculado.

### El emisor, del catálogo

En la pestaña Sistema y operación, el grupo Emisores empieza con el **gotero
del catálogo** (o el microaspersor, en microaspersión): los del catálogo de
emisores de ese tipo. Elegir uno pone su caudal nominal y, en un
microaspersor, el diámetro mojado de su ficha; en un gotero el bulbo depende
del suelo y se escribe aparte. Al aceptar, ese mismo emisor queda elegido para
dibujar. Si se teclea otro caudal, el desplegable vuelve a «a mano»: el nombre
de un modelo no puede quedar junto a un caudal que no es el suyo. Sin emisor
elegido, al aceptar se busca en el catálogo el de caudal más parecido (con un
15 % de tolerancia), como hasta la 0.89.

Desde la 0.97, con las cintas el catálogo pasa de cien goteros, así que encima
del desplegable hay un **Modelo** (la línea del emisor sin su caudal: Rivulis
Hydro PC, Rivulis T-Tape, Gotero AC…, con cuántos tiene) y un cuadro **Buscar**
que deja solo los que llevan todas las palabras escritas («508 0.75», «16 mm»).
Filtrar no cambia el emisor elegido: se queda en la lista aunque no pase el
filtro. Al reabrir un diseño, el modelo es el de su emisor.

### La separación entre goteros y los emisores por planta

Desde la 0.94 el gotero trae también su **separación**. Una línea de goteo se
fabrica con unas separaciones fijas (la Rivulis Hydro PC y PCND, de 15 a 100 cm
según su ficha); al elegirla se toma la de fábrica más cercana a la de ahora,
para que cambiar de gotero no cambie de golpe cuántos riegan cada planta, y el
desplegable de al lado deja escoger otra. Un gotero de botón no tiene
separaciones de fábrica: la separación se escribe.

Los **emisores por planta** salen entonces de la cuenta: entre plantas ÷
separación, por cada lateral de la fila. Con plantas a 2 m y goteros a 0.30 m
son 6.67; en una línea continua los goteros no caen a la par de las plantas y no
hace falta redondear, así que el caudal por planta y por hectárea son los de la
línea (q ÷ s por metro de lateral). El desplegable «Según la separación / A
mano» vuelve al modo de antes, en el que se escriben los emisores por planta y
la separación sale al revés. Un diseño guardado antes de la 0.94 se abre según
la separación si su gotero es una línea y la separación que sale de la cuenta es
de fábrica (el resultado no cambia); si no, a mano. Las separaciones de fábrica de cada emisor se editan en el catálogo de
emisores.

### El resumen, en bloques

La pestaña Agronomía del panel muestra el diseño aceptado ordenado como el
cuadro de un expediente: **proyecto y cultivo**, **necesidades de agua** del
mes de diseño, **suelo** (si se llenó; el tipo de suelo se escribe en Cultivo y
suelo), **características agronómicas**, **operación** y **emisor
seleccionado** (con su k, x, rango de presión y CV del catálogo, y la tubería
lateral del panel). Además de lo de antes trae:

- la velocidad de aplicación, caudal por planta ÷ superficie por planta, en
  mm/h y en m³/ha·h;
- el área mojada por emisor (la mojada por planta ÷ emisores, con los solapes
  ya descontados) y el solape entre bulbos, en % del radio como el «a» de
  Pizarro: Se = r·(2 − a/100);
- la lámina fácilmente aprovechable del suelo y el tiempo total de riego por día
  (tiempo de riego × turnos);
- las pérdidas por percolación (1 − Ea) y el número de subunidades dibujadas.

El mismo resumen va a la memoria de cálculo, una tabla por bloque, y al plano
del proyecto en su versión corta (sin las dosis ni el caudal de todo a la vez).

### Los turnos

Sin más, son los que caben en la jornada con el tiempo de riego. Con **Turnos:
Fijar** (Sistema y operación) son los que se escriban, y la superficie y el
caudal por turno salen de ellos; la tabla dice además cuántos cabrían y, si los
fijados no caben, lo avisa. «Turnos de riego» los fija al aplicar un reparto con
otro número.

### La superficie a regar

Junto a «Superficie a regar» se elige de dónde sale: el **fundo** (de entrada,
porque al empezar es lo único dibujado), las **subunidades de riego** o
**escrita a mano**. Si sale de una capa, se mide de nuevo cada vez que se abre
la ventana, sobre el elipsoide del proyecto. Teclear otra cifra la deja a mano.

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

### Traer el clima de CROPWAT o de Excel

En CROPWAT, abra «Monthly ETo Penman-Monteith», seleccione la tabla y cópiela
(Ctrl+C); en la pestaña Clima pulse **Pegar (CROPWAT / Excel)**. Se reconocen
los títulos de CROPWAT («Min Temp», «Max Temp», «Humidity», «Wind», «Sun»,
«Rad», «ETo») y los castellanos de la propia tabla, la fila de unidades, los
meses en inglés o castellano y la fila del promedio, que se salta. Si el texto
trae la latitud y la altitud de la estación, se ponen también. Con temperatura,
humedad, viento e insolación el método pasa solo a Penman-Monteith; con solo
temperaturas, a Hargreaves. La ETo de CROPWAT no se pierde: aparece al elegir
«La escribo yo», para comparar. La tabla de lluvia de CROPWAT («Rain», «Eff
rain») se pega igual y solo llena la columna de lluvia, sin tocar el método.

**Importar archivo…** lee un `.xlsx` (la primera hoja que tenga una tabla de
doce meses), un `.csv` con coma o punto y coma, o un `.txt`. Un `.xls` antiguo
hay que guardarlo como `.xlsx` o copiar y pegar. Si se pegan solo los números,
sin títulos, con siete u ocho columnas se toma el orden de CROPWAT; si no, el
de las columnas que se ven en la tabla.

**Estaciones de CLIMWAT 2.0.** CLIMWAT exporta cada estación en dos archivos
para CROPWAT: el de clima (`.pen` o `.pem`), con la altitud, la latitud y doce
filas de T máx, T mín, humedad, viento en km/día, insolación, radiación y ETo,
y el de lluvia (`.cli` o `.cro`), con la ETo, la lluvia y la lluvia efectiva.
Abra cualquiera de los dos: si el otro está en la misma carpeta con el mismo
nombre, se juntan. Se llenan la latitud, la altitud, el clima y la lluvia, y el
método pasa a Penman-Monteith. El aviso compara la ETo media que trae CLIMWAT
con la que calcula el plugin: con La Molina, 2.66 frente a 2.79 mm/d.

**ETo de CLIMWAT y CROPWAT.** Con los datos de una estación de CLIMWAT, el
Penman-Monteith del plugin da algo más de ETo que la que trae el archivo: en las
56 estaciones de Perú con datos sanos, un 5 % más de media (de -4 a +16 % según
la estación); en La Molina, 2.79 frente a 2.66 mm/d. No es un error de ninguno
de los dos sino de criterio. FAO-56 (ec. 12) calcula la presión de vapor de
saturación con el promedio de e°(Tmáx) y e°(Tmín) y advierte que hacerlo con la
temperatura media subestima la ETo. CROPWAT, por lo que se deduce de sus
resultados, lo calcula todo con la media: es = e°(Tmed), ea = HR·e°(Tmed), y
toma Rso = 0.75·Ra. El método «Penman-Monteith como CROPWAT» hace ese cálculo:
en las 56 estaciones (672 meses) queda a 0.05 mm/d de media de la ETo de CLIMWAT
y el 95 % de los meses a menos de 0.17. Por defecto se usa el de FAO-56; el
aviso de la importación da las dos cifras.

**Biblioteca de estaciones.** El plugin trae las 57 estaciones de CLIMWAT 2.0
de Perú (carpeta `datos/climwat_peru`). **Estaciones CLIMWAT…** las lista de la
más cercana a la más lejana del sitio, con su altitud y el desnivel respecto del
sitio, junto con las de una carpeta propia, si se elige con **Cambiar carpeta…**
(para otros países, o estaciones corregidas: si una suya se llama igual que una
del plugin, manda la suya). La carpeta se recuerda para todos los proyectos.
Las estaciones con datos que no pueden ser medias mensuales se marcan como
«datos dudosos» y avisan al abrirlas: es el caso de Cajamarca, que en CLIMWAT
trae de 15 a 31 m/s de viento.
**Ver en el mapa** añade una capa de puntos con las estaciones. Al elegir una se
importa como si se abriera su archivo, junto con su .cli si está al lado.

**Comparar fuentes.** **Comparar fuentes…** pone lado a lado la ETo y la lluvia,
mes a mes, de la tabla actual y de las que se añadan: estaciones de CLIMWAT,
NASA POWER en el punto del sitio y archivos (Climate Engine, Excel, CSV). La ETo
de todas se calcula con el método de la pestaña y con la latitud y la altitud
del sitio, para que lo que cambie sean los datos y no el cálculo; a una fuente
sin temperaturas se le deja la ETo que traiga. Abajo dice cuánto se separan y en
qué mes. **Usar la fuente elegida** lleva la columna elegida a la tabla.

**Climate Engine.** Descargue la serie de un punto en CSV con la precipitación y
la ET de referencia (por ejemplo de TerraClimate) y ábrala. Se suma cada mes,
por si la serie es diaria, y se promedian todos los años del archivo: la lluvia
en mm/mes y la ETo, que viene como total del mes, en mm/día. La latitud sale
del título de la columna. Como solo trae ETo y lluvia, el método queda en «La
escribo yo». Si quiere otro periodo (los últimos 30 años, por ejemplo),
descárguelo así desde Climate Engine. También reconoce las temperaturas, la
humedad y el viento si vienen en el archivo.

**NASA POWER.** El botón **NASA POWER…** descarga, para un punto cualquiera, el
promedio de cada mes de temperatura máxima y mínima, humedad relativa, viento a
2 m, radiación solar y lluvia, del periodo que NASA tiene calculado (desde 2001)
o, marcando **Elegir los años**, de los años que se quiera desde 1981.
Se escriben la latitud y la longitud, o se pulsa **Elegir en el mapa**: la
ventana se cierra, se hace clic en el mapa y vuelve a abrirse con el clima de
ese punto; Esc vuelve sin descargar. Si hay un MDE elegido en el panel, la
altitud del sitio se toma de él en ese punto. El método pasa a Penman-Monteith
con la radiación de NASA (la columna «Radiación», que si está manda sobre la
insolación). Hace falta internet; la consulta sale por la red de QGIS, con su
proxy.

No es una estación: es una celda de reanálisis de unos 50 km. La respuesta trae
la altitud de la celda, y si se aleja más de 300 m de la del sitio se avisa,
porque las temperaturas y la humedad son las de la celda. En la costa al pie de
los Andes pasa: para La Molina (251 m) la celda está a 1195 m. Ahí conviene
compararla con una estación de CLIMWAT o con datos propios.

**El viento** se escribe en m/s, km/día (lo de CROPWAT) o km/h, a 2 m, según
«Viento en:». Al cambiar la unidad se convierten los valores escritos; al pegar
de CROPWAT la unidad se toma de su fila de unidades. Si con la unidad elegida el
viento pasa de 20 m/s, la ventana avisa de que probablemente está en km/día. La
insolación en % del día se pasa a horas con la N de la FAO-56 (ec. 34).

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

### Emisores juntos mojan una franja, no más

Hasta la 0.53 el área mojada era la suma de los círculos de los emisores. Con
emisores más juntos que su diámetro mojado los círculos se pisan y lo mojado es
una franja continua de ese ancho a lo largo de la fila: poner más emisores ya no
moja más. Ahora se cuenta así, y con dos laterales por fila, dos franjas (que
también se pisan si los laterales van a menos del diámetro). Por eso, con bulbos
de 1.2 m en una palma de 9 × 7.8 m, un lateral por fila no llega al 33 % ni con
los emisores tocándose: la franja son 10.8 m² de los 23 que pide el marco.

**Laterales por fila** (uno, o dos a los lados de la fila) y **Entre los dos
laterales** están en la pestaña Sistema. Los emisores por planta se reparten
entre los dos laterales y, al aceptar, pasan al panel de dibujo como
«Laterales por línea» y su separación.

Cuando no se llega al porcentaje exigido aparece **Opciones para mojar más…**:
compara lo de ahora con más emisores en un lateral, con dos laterales por fila y
con el diámetro mojado que haría falta con los emisores de ahora (más caudal por
emisor o microaspersión, a confirmar con una prueba de campo). De cada opción da
el porcentaje, el caudal por planta, el tiempo de riego, el caudal por hectárea,
los emisores por hectárea y los metros de lateral por hectárea, que es lo que
cuesta. **Usar esta** la lleva a la pestaña Sistema. El diámetro mojado solo se
propone si es mayor que el de ahora.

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
