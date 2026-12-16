# Algoritmos de Procesos

Los cinco algoritmos de la caja de Procesos, para lotes, el modelador y la consola de Python.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Algoritmos de Procesos

La caja de Procesos tiene un grupo **AGROFT Riego** con cinco algoritmos:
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

*Predimensionar diámetros por velocidad* tiene el parámetro `TUBERIAS`, de
elección múltiple: 0 conducción, 1 portalaterales, 2 laterales. Por omisión,
conducción y portalaterales, que es lo que se hace en goteo.

Usan el catálogo de emisores de fábrica y los parámetros por omisión; el
diseño agronómico, los turnos y la ADT solo entran en la memoria cuando se
genera desde la barra, que es donde están.
