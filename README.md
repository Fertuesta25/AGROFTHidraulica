# AGROFT Hidráulica

Complemento de QGIS para el diseño hidráulico de redes de riego presurizado.
Se dibuja la red sobre el mapa (laterales con sus emisores, portalaterales,
conducciones, bombas, válvulas y tanques), se calcula con EPANET o con un
solver propio, y el plugin devuelve lo que hace falta para firmar un diseño:
presiones y caudales en cada emisor, diámetros, altura dinámica total,
verificaciones de la tubería, metrado y memoria de cálculo.

Está pensado para riego por goteo, microaspersión y aspersión en fincas
reales: miles de emisores, desnivel, sectores y turnos. Nació para el diseño
de riego en palma aceitera en la Amazonía peruana, pero no depende del cultivo
ni de la zona.

| | |
|---|---|
| **Versión** | 0.22.0 (experimental) |
| **QGIS** | 3.28 o posterior (PyQt5) y 4.x (PyQt6) |
| **Motor hidráulico** | EPANET 2.3 vía `epyt`, `owa-epanet` o `wntr`; sin motor, solver interno para redes ramificadas |
| **Licencia** | GPL v3 |
| **Pruebas** | 1 409, que pasan igual con `epyt` que con `owa-epanet` |

## Qué hace

**Dibujo de la red**

- Laterales con emisores cada cierta separación, recortados contra el lindero
  del sector.
- Portalaterales de uno o varios diámetros (telescópicos), con sus laterales a
  uno o a los dos lados.
- Conducciones, bombas con su curva H-Q, los siete tipos de válvula de EPANET y
  tanques.
- Dibujo a medida tecleando la distancia, como en un CAD, y autoensamblado de
  los extremos.
- Edición de lo ya dibujado: cambiar los emisores de un sector, ajustar
  longitudes, repetir, borrar, invertir, partir y unir tramos.
- Todo se deshace con Ctrl+Z, un paso por acción aunque toque varias capas.

**Diseño agronómico y sectores**

- ETo por Penman-Monteith, Hargreaves o a mano; Kl, lavado, dosis y turnos. El
  resultado alimenta el dibujo.
- Sectorizar un lote con una rejilla alineada a una línea de referencia, con
  calles y carretera.
- Dibujar las líneas y plantas del cultivo, y devolver al diseño agronómico la
  densidad contada.
- Turnos de riego por sectores, con cronograma y cálculo turno a turno.

**Cálculo y dimensionamiento**

- Emisores con caudal fijo o dependientes de la presión (q = k·H^x),
  autocompensantes incluidos.
- Modelos de demanda DDA y PDA de EPANET, y comparación entre los dos por
  sector.
- Dimensionamiento por velocidad máxima, por la regla del 20 % de variación de
  presión, por diámetro económico y con reducción telescópica.
- Catálogos de tubería PVC (NTP-ISO 4422) y PE 80 / PE 100 (NTP-ISO 4427).
- Altura dinámica total desglosada, punto de funcionamiento de la bomba, NPSH
  y un catálogo de 63 electrobombas Pedrollo serie F.

**Verificaciones**

- Presión nominal de cada tubería en marcha y con la red parada y la bomba en
  cierre.
- Golpe de ariete por parada de bomba y cierre de válvula (Korteweg,
  Joukowsky, Michaud y Mendiluce).
- Estado de cada emisor frente a su banda de presión, en el mapa.
- Uniformidad de emisión de Keller y Karmeli.
- Revisión de la red antes de calcular, con cada problema localizado en el
  mapa.

**Resultados e informes**

- Grupo de capas de resultados: presión, velocidad, gradiente, caudal, estado
  de los emisores y sentido del flujo, con etiquetas.
- Perfil longitudinal con terreno y línea piezométrica.
- Metrado de materiales en Excel o CSV, por sector y con costo.
- Memoria de cálculo en PDF u ODT (se abre en Word).
- Exportación a `.inp` de EPANET.
- Cinco algoritmos en la caja de Procesos, para lotes y el modelador.

## Instalación

1. Descargue el plugin y copie la carpeta `agroft_hidraulica` en la carpeta de
   complementos de su perfil de QGIS. También puede instalarlo desde el zip
   con *Complementos → Administrar e instalar complementos → Instalar a partir
   de ZIP*. Si descarga el repositorio desde GitHub con *Download ZIP*, la
   carpeta que sale lleva el nombre de la rama: renómbrela a
   `agroft_hidraulica` antes de copiarla.
2. Reinicie QGIS y active **AGROFT Hidráulica** en el administrador de
   complementos.
3. Instale el motor EPANET (recomendado). En Windows, abra el *OSGeo4W Shell*
   del grupo de QGIS en el menú de inicio y ejecute:

   ```
   python -m pip install --user epyt
   ```

   Reinicie QGIS. Sin motor, el plugin funciona igual con su solver interno,
   que resuelve redes ramificadas, que son casi todas las de riego.

El proyecto de QGIS tiene que estar en un **CRS proyectado en metros** (por
ejemplo UTM 18S, EPSG:32718). Los detalles, las alternativas a `epyt` y qué
hacer si algo no carga están en [Instalación y requisitos](docs/instalacion.md).

## Uso rápido

1. **Proyecto → Crear capas del proyecto.** Genera un GeoPackage con los
   nodos, los tramos y los sectores de riego.
2. **Cargue el modelo de elevación** y elíjalo en el panel: las cotas se toman
   solas al dibujar.
3. **Dibuje el sector** (el lindero de la parcela) y, dentro, **el
   portalateral**: el plugin coloca los laterales y sus emisores con la
   separación y el emisor que haya elegido en el panel.
4. **Ponga el origen del agua** (un reservorio o una bomba con su curva) y
   **únalo a la red** con una tubería de conducción.
5. **Análisis → Verificar red** para ver qué falta, **Predimensionar** para
   asignar diámetros y **Calcular con EPANET**. Los resultados aparecen en el
   grupo «Resultados» y en el resumen del panel.
6. Cierre con **Calcular ADT**, **Presión nominal y golpe de ariete**,
   **Metrado** y **Memoria de cálculo**.

La guía completa, paso a paso y con cada herramienta, está en
[Guía de uso](docs/uso.md).

## Documentación

| Tema | Qué encontrará |
|---|---|
| [Instalación y requisitos](docs/instalacion.md) | Motor EPANET, requisitos del proyecto, compatibilidad, diagnóstico |
| [Guía de uso](docs/uso.md) | Barra de herramientas, flujo de trabajo, dibujo, edición, deshacer, resultados |
| [Diseño agronómico](docs/agronomia.md) | ETo, Kl, lavado, dosis, turnos y el paso al dibujo |
| [Sectores, siembra y turnos](docs/sectores-y-turnos.md) | Sectores de riego, sectorizar un lote, marco de plantación, turnos |
| [Modelo hidráulico](docs/hidraulica.md) | Catálogos, válvulas y tanques, emisores, DDA y PDA, criterios de dimensionamiento |
| [Bombas](docs/bombas.md) | Curvas, ficha técnica, NPSH y catálogo Pedrollo |
| [Verificaciones del diseño](docs/verificaciones.md) | Presión nominal, golpe de ariete, estado de los emisores, uniformidad, DDA contra PDA |
| [Metrado y memoria de cálculo](docs/informes.md) | Qué se mide, qué se estima y qué lleva la memoria |
| [Algoritmos de Procesos](docs/procesos.md) | Uso por lotes, en el modelador y desde la consola |
| [Desarrollo](docs/desarrollo.md) | Estructura del código, pruebas y notas técnicas |
| [Historial de cambios](CHANGELOG.md) | Qué cambió en cada versión y por qué |

## Estado del proyecto

El plugin es **experimental**. El núcleo de cálculo está cubierto por 1 409
pruebas, varias contrastadas contra EPANET real y contra `refet` y `pyet` para
la evapotranspiración, y se ha usado en QGIS 4.2 sobre Windows con redes de más
de mil nodos. Aun así, la interfaz necesita más uso dentro de QGIS, y los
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

- Presión requerida por subunidad en PDA, en lugar de una sola para toda la red.
- Curva q-H del fabricante para los emisores autocompensantes.
- Que el caudal del turno más exigente pase solo al cálculo de la ADT y a la
  selección de bomba.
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

AGROFT Hidráulica es software libre: puede redistribuirlo y modificarlo bajo
los términos de la **Licencia Pública General de GNU, versión 3** o posterior,
tal como la publica la Free Software Foundation. Se distribuye con la
esperanza de que sea útil, pero **sin ninguna garantía**. El texto completo
está en [LICENSE](LICENSE).

Los motores hidráulicos que usa (EPANET de la EPA de Estados Unidos, `epyt`, `owa-epanet` y `wntr`) son de dominio
público o tienen licencias permisivas.

## Autor

Fernando Tuesta Chichipe · fchichipet@gmail.com
