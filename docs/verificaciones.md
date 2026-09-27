# Verificaciones del diseño

Presión nominal de las tuberías, golpe de ariete, estado de cada emisor, uniformidad de emisión y comparación DDA y PDA.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Presión nominal: en marcha y con la red parada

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

## Comparar DDA y PDA

*Análisis → Comparar DDA y PDA* calcula la red dos veces con EPANET, por
demanda y dependiente de la presión, y da una tabla por sector con el caudal
pedido, el entregado en cada modelo, lo que falta en PDA y la presión mínima
en cada uno. Si el diseño está holgado, las dos coinciden y el plugin lo dice;
si no, el porcentaje que falta mide cuánto le falta a la red y en qué
sectores, que es más informativo que una presión negativa en DDA. Corre en
segundo plano y el resultado entra en la memoria de cálculo.
