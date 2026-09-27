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
