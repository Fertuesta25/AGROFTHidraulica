# Instalación y requisitos

Cómo instalar el plugin y el motor EPANET, qué necesita el proyecto de QGIS y qué hacer si algo no carga.

[Volver al README](../README.md) · [Índice de la documentación](README.md)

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

   Reinicie QGIS y pulse *Comprobar* junto a «Motor» en la pestaña
   *Informes* del panel Resultados.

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
   | `epyt` | EPANET **2.3.5** | no se importa (ver abajo) | Rueda pura, funciona en Windows sin más |
   | `owa-epanet` | EPANET **2.3.5** | 0.01 s | **Sin ruedas: se compila**, exige Visual Studio |
   | `wntr` | EPANET 2.2.0 | 2.0 s | Rueda, pero arrastra pandas y scipy |

   En Windows use **`epyt`**: `owa-epanet` no publica ruedas precompiladas, así
   que pip intenta compilarlo y falla con *«Building windows wheels requires
   Microsoft Visual Studio»*. En Linux o macOS con compilador, `owa-epanet` es
   la opción más ligera.

   El plugin los detecta en este orden: `owa-epanet` → `epyt` → `wntr` →
   ejecutable en el PATH, y muestra la versión del motor en la pestaña
   *Informes* del panel Resultados.

   Con `epyt` los errores y avisos de EPANET no llegan como excepciones sino
   como *warnings* de Python, y el detalle del error (el que nombra la válvula
   o el nudo culpable) lo imprime en la consola. Desde la 0.20.2 el plugin
   recoge las dos cosas y las muestra en el panel igual que con los otros
   motores: un archivo que EPANET rechaza ya no pasa como cálculo correcto.
   Como `owa-epanet` va primero en la detección, `tests/test_motor_epyt.py`
   fuerza `epyt` para que ese camino se pruebe en cualquier máquina.

   Desde la 0.53 el plugin ni siquiera importa `epyt`: usa directamente la
   biblioteca de EPANET que trae dentro (`epanet2.dll` en Windows), con ctypes.
   Importar `epyt` arrastra numpy, pandas y matplotlib, y medido en Windows con
   QGIS 4.2 tardaba 11 s la primera vez de cada sesión, que parecía un cuelgue
   del primer cálculo. La biblioteca es la misma, así que los resultados también
   (coinciden hasta la quinta cifra; epyt los devuelve en precisión simple). Si
   la biblioteca no se pudiera cargar, se vuelve a `epyt` como antes.

   Sin motor instalado el plugin usa su **solver interno**, que resuelve redes
   ramificadas —que es lo que son casi todas las redes de riego— y coincide con
   EPANET dentro de 0.02 m de presión en los casos probados. El botón *Calcular
   con EPANET* también acepta `epyt`, `owa-epanet` o el ejecutable `epanet2` si
   están en el PATH.

## Requisitos del proyecto de QGIS

**El proyecto debe estar en un CRS proyectado en metros** (UTM 18S / EPSG:32718
para San Martín y Ucayali). El plugin lo verifica al crear las capas: en
coordenadas geográficas las separaciones y longitudes no serían reales.

## Compatibilidad de versiones

`metadata.txt` declara `qgisMinimumVersion=3.28` y `qgisMaximumVersion=4.99`.
Declarar el máximo es obligatorio para QGIS 4: si no está, QGIS lo deduce como
`<mayor del mínimo>.99` —es decir 3.99— y marca el plugin como incompatible.
Además `supportsQt6=True` es lo que permite que QGIS 4 lo cargue.

Siete pruebas de `TestMetadatos` verifican esto, para que un cambio de versión
no vuelva a dejar fuera a QGIS 4.

## Si algo no carga

Ejecute el diagnóstico en la consola de Python de QGIS —comprueba uno por uno
todos los nombres de Qt y QGIS que usa el plugin, sin necesidad de cargarlo:

```python
ruta = r"C:\Users\Usuario\AppData\Roaming\QGIS\QGIS4\profiles\QGIS 4.0\python\plugins\agroft_hidraulica\diagnostico.py"
exec(open(ruta, encoding="utf-8").read())
```

Imprime la versión de QGIS, Qt y PyQt, y una línea OK/FALLA por cada elemento.
