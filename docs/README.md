# Documentación de AGROFT Riego

[Volver al README](../README.md)

| Documento | Contenido |
|---|---|
| [Instalación y requisitos](instalacion.md) | Cómo instalar el plugin y el motor EPANET, qué necesita el proyecto de QGIS y qué hacer si algo no carga. |
| [Guía de uso](uso.md) | La barra de herramientas, el flujo de trabajo, el dibujo y la edición de la red, y las capas de resultados. |
| [Diseño agronómico](agronomia.md) | Del clima y el cultivo al caudal del emisor: ETo, Kl, lavado, dosis, turnos y lo que pasa al dibujo. |
| [Fundo, subunidades y turnos](sectores-y-turnos.md) | El fundo y las subunidades de riego, dividir el fundo en subunidades, líneas y plantas del cultivo, y turnos de riego con su cronograma. |
| [Modelo hidráulico](hidraulica.md) | Tuberías, válvulas y tanques; emisores y modelos de demanda; criterios de dimensionamiento y por qué el solver interno y EPANET pueden no coincidir. |
| [Bombas](bombas.md) | Curvas H-Q, ficha técnica, NPSH y el catálogo de electrobombas Pedrollo serie F. |
| [Verificaciones del diseño](verificaciones.md) | Presión nominal de las tuberías, golpe de ariete, estado de cada emisor, uniformidad de emisión y comparación DDA y PDA. |
| [Metrado y memoria de cálculo](informes.md) | El metrado de materiales en Excel o CSV y la memoria de cálculo en PDF u ODT. |
| [Algoritmos de Procesos](procesos.md) | Los cinco algoritmos de la caja de Procesos, para lotes, el modelador y la consola de Python. |
| [Desarrollo](desarrollo.md) | Estructura del código, pruebas y notas sobre la interfaz, para quien quiera leer o modificar el plugin. |

El [historial de cambios](../CHANGELOG.md) explica, versión por versión, qué
se cambió y por qué. Muchas decisiones de diseño están contadas ahí con más
detalle que en estas páginas.
