# AGROFT Riego

Complemento de QGIS para el diseño hidráulico de redes de riego presurizado.
Se dibuja la red sobre el mapa (laterales con sus emisores, portalaterales,
conducciones, bombas, válvulas y tanques), se calcula con EPANET o con un
solver propio, y el plugin devuelve lo que hace falta para firmar un diseño:
presiones y caudales en cada emisor, diámetros, altura dinámica total,
verificaciones de la tubería, metrado y memoria de cálculo.

Está pensado para riego por goteo, microaspersión y aspersión en fincas
reales: miles de emisores, desnivel, subunidades y turnos. Nació para el diseño
de riego en palma aceitera en la Amazonía peruana, pero no depende del cultivo
ni de la zona.

| | |
|---|---|
| **Versión** | 0.136.0 |
| **QGIS** | 3.28 o posterior (PyQt5) y 4.x (PyQt6) |
| **Motor hidráulico** | EPANET 2.3 vía `epyt` (el recomendado y el probado en QGIS); sin él, solver interno para redes ramificadas |
| **Licencia** | GPL v3 |
| **Pruebas** | Más de 2 600, y una autoprueba que se corre dentro de QGIS |

## Qué hace

**Dibujo de la red**

- Laterales con emisores cada cierta separación, recortados contra el lindero
  de la subunidad.
- Portalaterales de uno o varios diámetros (telescópicos), con sus laterales a
  uno o a los dos lados, y uno o varios laterales por línea de cultivo.
- Conducciones, bombas con su curva H-Q, los siete tipos de válvula de EPANET y
  tanques.
- Dibujo a medida tecleando la distancia, como en un CAD, y autoensamblado de
  los extremos.
- Edición de lo ya dibujado: cambiar los emisores de una subunidad, ajustar
  longitudes, repetir, borrar, invertir, partir y unir tramos.
- Todo se deshace con Ctrl+Z, un paso por acción aunque toque varias capas.
- Los parámetros del diseño se guardan en el proyecto (.qgz) y vuelven al
  abrirlo en cualquier computadora.

**Diseño agronómico, fundo y subunidades**

- ETo por Penman-Monteith, Hargreaves o a mano; Kl, lavado, dosis y turnos. El
  resultado alimenta el dibujo.
- Dividir el fundo en subunidades con una rejilla alineada a una línea de referencia, con
  calles y carretera.
- Subunidades dibujadas con enganche a otra capa (catastro, lotes de la plantación),
  siguiendo el borde de la vecina y sin solapes; o copiados de otra capa, con su nombre y su
  orden desde un campo o puestos solos (filas, serpentina, distancia a la
  fuente), y turnos que pueden seguir ese orden.
- Dibujar las líneas y plantas del cultivo, también al mismo tiempo que la
  subunidad, y devolver al diseño agronómico la densidad contada.
- Turnos de riego que agrupan subunidades (o el área que riega cada portalateral), con cronograma y cálculo turno a turno, en un
  ciclo de varios días; si no cabe en el tiempo, dice con qué caudal cabría.

**Cálculo y dimensionamiento**

- Emisores con caudal fijo o dependientes de la presión (q = k·H^x),
  autocompensantes incluidos, o con la curva presión-caudal del fabricante.
- Lateral equivalente para fincas grandes: un tramo por lateral con el factor
  de Christiansen, sin perder la presión mínima del lateral.
- Modelos de demanda DDA y PDA de EPANET, con la presión mínima de cada
  emisor aunque la red mezcle varios, y comparación entre los dos por subunidad.
- Dimensionamiento por velocidad máxima (eligiendo conducción, portalaterales
  o laterales), por la regla del 20 % de variación de
  presión repartida entre lateral y portalateral, por diámetro económico y con
  reducción telescópica.
- Costos y energía: inversión, energía de bombeo, costo anual equivalente y el
  diámetro económico de cada tramo de la conducción, contando la energía solo
  donde la paga la bomba.
- Catálogos de tubería PVC (NTP-ISO 4422) y PE 80 / PE 100 (NTP-ISO 4427).
- Altura dinámica total desglosada, del turno más exigente si se riega por
  turnos; punto de funcionamiento, NPSH y selección de bomba entre las 63
  electrobombas Pedrollo serie F y las 406 curvas Hidrostal ISO 2858 de eje
  libre del catálogo, organizadas por marca, y la línea de succión con el
  NPSH comprobado en el punto de funcionamiento de cada turno.
- Cabezal de riego equipo a equipo: pérdida limpio a su caudal, lo que se
  ensucia hasta el lavado y el fertirriego por venturi o bomba inyectora.

**Verificaciones**

- Ventosas y purgas sobre el perfil de la conducción, en una capa y en el
  metrado, con los criterios en los parámetros del proyecto.
- Lavado de laterales a 0.3 m/s: presión de entrada necesaria y en cuántos
  grupos lavar.
- Reguladoras de presión a la entrada de las subunidades con presión de más,
  con consigna y diámetro, y la red calculada con ellas.
- Presión nominal de cada tubería en marcha y con la red parada y la bomba en
  cierre.
- Golpe de ariete por parada de bomba y cierre de válvula (Korteweg,
  Joukowsky, Michaud y Mendiluce).
- Estado de cada emisor frente a su banda de presión, en el mapa.
- Uniformidad de emisión de Keller y Karmeli.
- Cada subunidad contra la tolerancia de caudal: variación de presión del
  lateral y del portalateral contra su parte, variación de caudal real,
  presión de entrada que necesita y largo máximo del lateral.
- Revisión de la red antes de calcular, con cada problema localizado en el
  mapa.

**Resultados e informes**

- Grupo de capas de resultados: presión, velocidad, gradiente, caudal, estado
  de los emisores y sentido del flujo, con etiquetas.
- Perfil longitudinal con terreno y línea piezométrica.
- Metrado de materiales en Excel o CSV, por subunidad y con costo.
- Memoria de cálculo en PDF u ODT (se abre en Word).
- Plano del proyecto como composición de impresión de QGIS: planta a escala,
  leyenda, cuadro de tuberías, norte, escala gráfica, cajetín, perfil y los
  cuadros de diseño agronómico, programación de riego y diseño hidráulico.
- Exportación a `.inp` de EPANET.
- Cinco algoritmos en la caja de Procesos, para lotes y el modelador.

## Instalación

1. Descargue el plugin y copie la carpeta `agroft_hidraulica` en la carpeta de
   complementos de su perfil de QGIS. También puede instalarlo desde el zip
   con *Complementos → Administrar e instalar complementos → Instalar a partir
   de ZIP*. Si descarga el repositorio desde GitHub con *Download ZIP*, la
   carpeta que sale lleva el nombre de la rama: renómbrela a
   `agroft_hidraulica` antes de copiarla.
2. Reinicie QGIS y active **AGROFT Riego** en el administrador de
   complementos.
3. Si quiere, instale el motor EPANET (opcional). En Windows, abra el *OSGeo4W Shell*
   del grupo de QGIS en el menú de inicio y ejecute:

   ```
   python -m pip install --user epyt
   ```

   Reinicie QGIS. Sin motor, el plugin funciona igual con su solver interno,
   que resuelve redes ramificadas, que son casi todas las de riego.
   **Proyecto → Motor EPANET (opcional)** explica para qué sirve y trae el
   comando listo para copiar.

El proyecto de QGIS tiene que estar en un **CRS proyectado en metros** (por
ejemplo UTM 18S, EPSG:32718). Los detalles, las alternativas a `epyt` y qué
hacer si algo no carga están en [Instalación y requisitos](docs/instalacion.md).

## Uso rápido

La barra va por familias y el panel **Diseño** enseña las opciones de la
herramienta activa; sin herramienta, dice cómo va el proyecto y cuál es el
siguiente paso.

Para verlo funcionar sin dibujar nada, **Proyecto → Proyecto de ejemplo
(6 ha)** abre un proyecto nuevo con un fundo de 6 ha en cuatro subunidades de
1,5 ha, cada una en su turno, con el reservorio, la bomba, la matriz y el goteo
ya dibujados. Pulse F9 y verá los cuatro turnos calculados.

1. **Proyecto → Crear capas del proyecto.** Genera un GeoPackage con los
   nodos, los tramos y las subunidades de riego.
2. **Cargue el modelo de elevación** y elíjalo en el panel: las cotas se toman
   solas al dibujar. Revise **Proyecto → Parámetros del proyecto**.
3. **Dibuje la subunidad** (el lindero de lo que riega una válvula) y, dentro, **el
   portalateral**: el plugin coloca los laterales y sus emisores con la
   separación y el emisor que haya elegido en el panel.
4. **Ponga el origen del agua** desde **Elementos** (un reservorio o una bomba
   con su curva) y **únalo a la red** con una tubería de conducción.
5. **Calcular → Verificar red** para ver qué falta, **Predimensionar** para
   asignar diámetros y **Calcular con EPANET**. Los resultados aparecen en el
   grupo «Resultados» del mapa y en el panel Resultados, con tablas de
   emisores y tramos que se ordenan, se filtran y llevan al elemento.
6. Cierre con **Calcular → Calcular ADT** (con turnos, la del más exigente, y
   las bombas del catálogo que cumplen) y, en **Análisis**, **Presión nominal y
   golpe de ariete**, **Metrado** y **Memoria de cálculo**.

La guía completa, paso a paso y con cada herramienta, está en
[Guía de uso](docs/uso.md).

## Documentación

| Tema | Qué encontrará |
|---|---|
| [Instalación y requisitos](docs/instalacion.md) | Motor EPANET, requisitos del proyecto, compatibilidad, diagnóstico |
| [Guía de uso](docs/uso.md) | Barra de herramientas, flujo de trabajo, dibujo, edición, deshacer, resultados |
| [Diseño agronómico](docs/agronomia.md) | ETo, Kl, lavado, dosis, turnos y el paso al dibujo |
| [Fundo, subunidades y turnos](docs/sectores-y-turnos.md) | El fundo y las subunidades de riego, dividir el fundo, marco de plantación, turnos |
| [Modelo hidráulico](docs/hidraulica.md) | Catálogos, válvulas y tanques, emisores, DDA y PDA, criterios de dimensionamiento |
| [Bombas](docs/bombas.md) | Curvas, ficha técnica, NPSH y catálogos Pedrollo e Hidrostal |
| [Verificaciones del diseño](docs/verificaciones.md) | Presión nominal, golpe de ariete, estado de los emisores, uniformidad, DDA contra PDA |
| [Metrado y memoria de cálculo](docs/informes.md) | Qué se mide, qué se estima y qué lleva la memoria |
| [Algoritmos de Procesos](docs/procesos.md) | Uso por lotes, en el modelador y desde la consola |
| [Desarrollo](docs/desarrollo.md) | Estructura del código, pruebas y notas técnicas |
| [Historial de cambios](CHANGELOG.md) | Qué cambió en cada versión y por qué |

## Estado del proyecto

Desde la 0.136.0 el plugin deja de ser experimental. El núcleo de cálculo está cubierto por más de
2 600 pruebas, varias contrastadas contra EPANET real y contra `refet` y `pyet`
para la evapotranspiración, y se ha usado en QGIS 4.2 y 4.4 sobre Windows con
redes de más de mil nodos (la autoprueba pasa entera en QGIS 4.4.0 con Qt
6.11, Python 3.12 y epyt 2.3.5.4). En un proyecto real de 48 ha (más de 5 500
nodos, cuatro turnos) el solver interno y EPANET dieron las mismas presiones con
menos de 2 cm de diferencia por emisor. Aun así, los
resultados de un diseño real deben revisarse con criterio de ingeniero antes
de firmarlo.

Dos advertencias prácticas:

- Los diámetros de los catálogos son los de norma, pero cada fabricante
  publica su tabla y hay tolerancias. **Contrástelos con los del proveedor.**
  Los costos vienen en cero: cárguelos antes de usar el criterio económico o
  el metrado con precios.
- El golpe de ariete es una estimación de diseño para elegir la clase de la
  tubería y decidir si hacen falta válvulas de alivio o ventosas. Una
  conducción larga o con perfil accidentado merece un análisis de transitorios.

## Hoja de ruta

- Catálogo de emisores editable: ecuación q = k·H^x escrita como en la ficha, en sus unidades, y curva q-H del fabricante.
- Simulación en período extendido, para sacarle partido real a los tanques.
- PSV, FCV y GPV en el solver interno (hoy se calculan abiertas y se avisa).
- Traducción de la interfaz.

## Pruebas

Las pruebas corren sin QGIS, con dobles de sus clases, y con PyQt5 o PyQt6
para la interfaz:

```sh
cd agroft_hidraulica
python -m pytest tests -q
```

Cada archivo de `tests/` también corre suelto con `python tests/<archivo>.py`.
Qué cubre cada uno está en [Desarrollo](docs/desarrollo.md#pruebas).

## Licencia

AGROFT Riego es software libre: puede redistribuirlo y modificarlo bajo
los términos de la **Licencia Pública General de GNU, versión 3** o posterior,
tal como la publica la Free Software Foundation. Se distribuye con la
esperanza de que sea útil, pero **sin ninguna garantía**. El texto completo
está en [LICENSE](LICENSE).

EPANET, de la EPA de Estados Unidos, es de dominio público, y `epyt`, el paquete que lo trae, tiene
licencia permisiva. Si en el equipo ya están instalados `owa-epanet` o `wntr`, el plugin
también puede usarlos; no hace falta instalarlos.

## Autor

Fernando Tuesta Chichipe · fchichipet@gmail.com
