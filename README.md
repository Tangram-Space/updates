# Tangram Updates

> **Orden vigente 29/11/2026:** AirPlay y Turner se compilan y verifican localmente; el uso anterior de Actions fue una solución temporal por disponibilidad de hardware. GitHub mantiene código, releases y feeds. El único CI autorizado es Digital Momentum, fuera de este repositorio. Se preservan las recetas remotas como referencia, sin autorización de ejecución. Cambiar una solicitud Turner no debe disparar compilación ni publicación remotas. Ver [AGENTS.md](AGENTS.md). Las instrucciones históricas no prevalecen sobre esta orden.

Repositorio público de fuentes y distribución [Tangram-Space/updates](https://github.com/Tangram-Space/updates), compartido por aplicación. AirPlay para macOS 11 o posterior en Intel tiene publicada la **1.3.3, build 7**, con su [paquete firmado y fuentes correspondientes](https://github.com/Tangram-Space/updates/releases/tag/airplay-v1.3.3-b7).

Esta versión añade la búsqueda automática opcional, inicialmente desactivada, y un aviso discreto en el menú. La [compilación nativa 39636510520](https://github.com/Tangram-Space/updates/actions/runs/39636510520) pasó, incluidas las diez variantes de idioma, las firmas y la prueba del actualizador real: persistencia de la preferencia, consulta programada sin ventana ni activación y apertura manual del aviso estándar. También pasaron la [descarga pública sin autenticación](https://github.com/Tangram-Space/updates/actions/runs/39638593652) y la [instalación, reapertura y cierre normal mediante Sparkle](https://github.com/Tangram-Space/updates/actions/runs/39639398879), con salida 0 y guardado de preferencias. Los [informes de la versión](apps/airplay/verification/1.3.3-7/) conservan la evidencia y sus límites. [Uso y estado de AirPlay](apps/airplay/README.md).

## Contenido

| Ruta | Función |
| --- | --- |
| [apps/airplay/source/](apps/airplay/source/) | Modificaciones de UxPlay, recursos, construcción, verificadores, manifiestos y licencias. La selección de dependencias se aísla de Homebrew para mantener coherentes las cabeceras y bibliotecas del SDK. |
| [apps/airplay/source-snapshot.json](apps/airplay/source-snapshot.json) | Identidad y comprobación del snapshot, sin importar el historial privado de desarrollo. |
| [ci/airplay/](ci/airplay/) | Dependencias fijadas, configuración pública, comprobación nativa del actualizador, firma y recolección acotada de artefactos. |
| `.github/workflows/airplay-*.yml` | Cuatro recetas remotas históricas conservadas, no autorizadas para ejecución habitual. No son requisito de compilación local ni del actualizador. |
| [apps/airplay/channel.json](apps/airplay/channel.json) | Identidad de la release publicada, clave pública y estado comprobado del canal. |
| [apps/turner/](apps/turner/) | Canal de Turner y solicitud de versión con el commit exacto del repositorio público de fuentes. |
| [.github/workflows/turner-build.yml](.github/workflows/turner-build.yml) | Receta histórica de compilación y publicación remota; no autorizada para ejecución habitual. Conservar sus comprobaciones de publicación al preparar una alternativa local. |
| [feeds/turner/stable/release.json](feeds/turner/stable/release.json) | Puntero estable de Turner, idéntico al manifiesto de su release. |

## Preparar y publicar AirPlay

### Configuración inicial del canal, ya realizada

AirPlay ya tiene una identidad de firma y un canal estable. La preparación local usa la configuración pública `apps/airplay/UpdateConfig.plist` (en el árbol local del builder, `updates/UpdateConfig.plist`) y la cuenta Sparkle `local.chevy.airplay` del Llavero. El estado efectivo de esa clave en el Mac debe comprobarse antes de firmar. No generar ni rotar la clave para migrar a compilación local. Las entradas de Actions anteriores se conservan como antecedente, no como dependencia ni autorización.

**Publicar una versión nueva no requiere preparar otra clave.** La configuración inicial ya se realizó. `scripts/make-release.sh` delega en `scripts/update_release.py`, que exige que la clave local coincida con la pública existente y no exporta la clave privada. Si la identidad no está disponible o no coincide, detener la firma y reportar el bloqueo. No leer secretos de Actions ni aprovisionarlos de nuevo.

### Mantenimiento de cada versión

1. **Publicar las fuentes revisadas** en `main`, con la versión, el build creciente y los manifiestos correspondientes. La construcción toma ese commit público en un checkout local y se prepara sin instalar ni modificar la app existente.

2. **Preparar y verificar localmente.** Usar `apps/airplay/source/scripts/build-install.sh --build-only` y los controles del bundle, recursos y AppKit. Ejecutar la [comprobación nativa del actualizador](ci/airplay/updater-check/README.md) con el bundle preparado y un directorio de evidencia aislado. Firmar mediante `apps/airplay/source/scripts/make-release.sh` con el archivo Sparkle 2.9.6 fijado, la configuración pública, el bundle, la URL exacta de descarga, un directorio nuevo y el appcast anterior. El script valida la identidad de la clave, el avance de build y las firmas del ZIP y del feed. No instala ni publica. Antes de preparar una nueva release, comprobar las dependencias y la compatibilidad del Mac con el builder Intel.

3. **Revisar los informes y reunir las fuentes correspondientes.** El directorio de release local contiene el ZIP final, `appcast.xml` y `release.json`. Conservar la identidad del commit, hashes, tamaños y resultados, y preparar las fuentes y licencias que corresponden exactamente a ese paquete.

4. **Publicar los archivos finales.** Usar el tag `airplay-v<VERSION>-b<BUILD>`: primero el ZIP firmado y las fuentes correspondientes; después, los bytes exactos de `release/appcast.xml` en `feeds/airplay/stable/appcast.xml`. No editar el XML firmado ni sustituir el ZIP por el paquete previo a la firma.

5. **Comprobar el canal publicado y conservar la evidencia.** Ejecutar el verificador local de disponibilidad anónima contra el directorio de release firmado. Validar la actualización real en el Mac de destino con alcance controlado. El smoke aislado anterior usa un runner efímero: no trasladarlo al perfil personal sin revisar su aislamiento. Registrar los informes reales antes de actualizar [channel.json](apps/airplay/channel.json). No dar por ejecutada una prueba que sólo quedó documentada.

La dirección estable del feed es:

```text
https://raw.githubusercontent.com/Tangram-Space/updates/main/feeds/airplay/stable/appcast.xml
```

El verificador `apps/airplay/source/scripts/verify-published-release.py --release-dir <carpeta-release>` comprueba descargas anónimas e integridad. El [smoke de Sparkle](ci/airplay/update-smoke/README.md) comprueba la transición desde una aplicación de prueba A a la release B real y su reapertura. La [prueba 39639398879 de 1.3.3](https://github.com/Tangram-Space/updates/actions/runs/39639398879) pasó en macOS 15.7.9 Intel: parte de una app A de prueba, instala y reabre el paquete B publicado y observa su cierre normal, salida 0, guardado de preferencias y parada del receptor. La nueva comprobación del actualizador cubre por separado la persistencia del consentimiento, el aviso silencioso y la apertura manual de la interfaz estándar. Ninguno de esos ensayos sustituye la reproducción ni la ejecución en el iMac con Big Sur.

## Preparar y publicar Turner

Turner es el afinador antes llamado Tuner Compact. Sus fuentes permanecen en
[Chevosky/tuner-compact](https://github.com/Chevosky/tuner-compact), rama
`compact-intel`. Comparte este repositorio de distribución con AirPlay y usa
su propio canal:

```text
https://raw.githubusercontent.com/Tangram-Space/updates/main/feeds/turner/stable/release.json
```

Para preparar una versión, publicar primero el código y aumentar su revisión.
Después actualizar [apps/turner/release.json](apps/turner/release.json) con el
SHA completo del commit público, su versión y revisión. En el checkout local
exacto ejecutar las pruebas de Rust y de release y el script existente
[`scripts/build-compact-macos.command`](https://github.com/Chevosky/tuner-compact/blob/compact-intel/scripts/build-compact-macos.command), diseñado para Mac Intel. El script construye y verifica `Turner.app`, ZIP, SHA-256 y `turner-update.json` en una carpeta nueva bajo `compact-builds/`; no publica ni reemplaza la instalación. Conservar también la prueba del actualizador con el paquete real.

La publicación es una operación separada y explícitamente autorizada. Debe comprobar solicitud, revisión, identidad y hash, publicar el ZIP, su SHA-256 y `turner-update.json` en `turner-vVERSION-rREVISION`, verificar que los assets estén completos y sólo entonces avanzar el feed con los mismos bytes del manifiesto, protegido contra cambios concurrentes. Las releases existentes no se sobrescriben y las de Turner no cambian la selección global de latest. La implementación del publicador local con esas garantías todavía debe cotejarse con la receta remota antes de usarla; no se autoriza un nuevo release ni se declara validada la ruta local completa por este cambio documental.

El cliente consulta el feed de Turner y la release indicada por su tag exacto;
rechaza otros identificadores de aplicación, canales y paquetes. El código
de construcción está en el commit de fuentes fijado por la solicitud. La plantilla de workflow remota conserva evidencia y comprobaciones históricas, pero no es requisito para construir localmente. [Detalles del canal y de la migración desde r3](apps/turner/README.md).

Turner conserva un actualizador propio con comprobaciones de identidad,
integridad y compatibilidad. No usa las claves ni la configuración de Sparkle
de AirPlay. Su comprobación HTTPS/SHA-256 confía en este repositorio; no es una
firma independiente del editor ni notarización de Apple.

## Licencias

AirPlay se basa en UxPlay bajo **GPL-3.0-or-later**. Conservar la [licencia principal](apps/airplay/source/LICENSE), los [avisos de terceros](apps/airplay/source/THIRD_PARTY.md) y sus [textos completos](apps/airplay/source/licenses/) junto con las fuentes de cada versión distribuida.

Turner se basa en [themoretheless/tuner](https://github.com/themoretheless/tuner)
bajo **MIT** y conserva CPAL bajo **Apache-2.0**. Ambos textos se incluyen en
el bundle distribuido; las fuentes y el backport acotado de CPAL permanecen
en su repositorio público y commit de versión.
