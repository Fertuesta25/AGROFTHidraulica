# Metrado y memoria de cálculo

El metrado de materiales en Excel o CSV y la memoria de cálculo en PDF u ODT.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

## Metrado de materiales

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

## Memoria de cálculo

*Análisis → Memoria de cálculo…* escribe en **PDF**, **ODT** (Word y
LibreOffice lo abren y dejan editar) o **HTML** todo lo que el plugin sabe de la
red: criterios de diseño, diseño agronómico, descripción de la red y de los
emisores, resultados hidráulicos con las tuberías de conducción y los nodos más
desfavorables, turnos, ADT y potencia, presión nominal, golpe de ariete,
metrado y observaciones. Cada sección aparece solo si hay con qué llenarla. El
título y el responsable salen de *Proyecto → Propiedades → Metadatos*.
