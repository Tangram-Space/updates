# Tangram Updates

Repositorio público de fuentes y distribución [Tangram-Space/updates](https://github.com/Tangram-Space/updates), compartido por aplicación. AirPlay para macOS 11 o posterior en Intel tiene publicada la **1.3.3, build 7**, con su [paquete firmado y fuentes correspondientes](https://github.com/Tangram-Space/updates/releases/tag/airplay-v1.3.3-b7).

Esta versión añade la búsqueda automática opcional, inicialmente desactivada, y un aviso discreto en el menú. La [compilación nativa 39636510520](https://github.com/Tangram-Space/updates/actions/runs/39636510520) pasó, incluidas las diez variantes de idioma, las firmas y la prueba del actualizador real: persistencia de la preferencia, consulta programada sin ventana ni activación y apertura manual del aviso estándar. También pasaron la [descarga pública sin autenticación](https://github.com/Tangram-Space/updates/actions/runs/39638593652) y la [instalación, reapertura y cierre normal mediante Sparkle](https://github.com/Tangram-Space/updates/actions/runs/39639398879), con salida 0 y guardado de preferencias. Los [informes de la versión](apps/airplay/verification/1.3.3-7/) conservan la evidencia y sus límites. [Uso y estado de AirPlay](apps/airplay/README.md).

## Ejecución exclusivamente local

**Orden vigente de dirección (29/11/2026):** GitHub conserva fuentes, documentación, feeds y paquetes finales ya verificados. No ejecuta compilación, QA, firma, preparación ni publicación automatizada. Los cinco YAML remotos de AirPlay y Turner se retiran. Las referencias a runs y fuentes de releases históricas son evidencia y no autorizan una nueva ejecución. Ver [AGENTS.md](AGENTS.md).

## Contenido

| Ruta | Función |
| --- | --- |
| [apps/airplay/source/](apps/airplay/source/) | Modificaciones de UxPlay, recursos, construcción, verificadores, manifiestos y licencias. La selección de dependencias se aísla de Homebrew para mantener coherentes las cabeceras y bibliotecas del SDK. |
| [apps/airplay/source-snapshot.json](apps/airplay/source-snapshot.json) | Identidad y comprobación del snapshot, sin importar el historial privado de desarrollo. |
| [ci/airplay/](ci/airplay/) | Dependencias fijadas, configuración pública, comprobación nativa del actualizador, firma y recolección acotada de artefactos. |
| [apps/airplay/channel.json](apps/airplay/channel.json) | Identidad de la release publicada, clave pública y estado comprobado del canal. |
| [apps/turner/](apps/turner/) | Canal de Turner y solicitud de versión con el commit exacto del repositorio público de fuentes. |
| [feeds/turner/stable/release.json](feeds/turner/stable/release.json) | Puntero estable de Turner, idéntico al manifiesto de su release. |

## Preparar y publicar AirPlay

### Configuración inicial del canal, ya realizada

AirPlay ya tiene una identidad de firma y un canal estable. El archivo público de configuración, el feed firmado y los paquetes publicados se mantienen sin cambios. La clave privada se utiliza exclusivamente desde el Llavero local autorizado que conserve la identidad existente. No generar, rotar, exportar ni solicitar claves por esta transición. No utilizar ni intentar extraer secretos de GitHub. Si la identidad local no está disponible o no coincide con la clave pública del canal, detener la preparación y documentar el bloqueo; no sustituirla.

La ruta local está en [mantenimiento del proyecto AirPlay](apps/airplay/source/docs/UPDATES.md#mantenimiento-local). Los helpers específicos del antiguo runner se conservan como antecedentes técnicos, no como requisito de ejecución.

### Mantenimiento de cada versión

1. **Publicar las fuentes revisadas** en `main`, con la versión, el build creciente y los manifiestos correspondientes. La construcción y las comprobaciones se realizan sobre ese commit en el Mac local compatible, en una salida aislada, sin modificar la app instalada.

2. **Preparar localmente la versión firmada.** Usar los scripts existentes `scripts/build-install.sh --build-only`, `scripts/make-release.sh` y `scripts/update_release.py` del proyecto AirPlay, con el Llavero autorizado y las dependencias fijadas. Verificar la correspondencia de la clave pública antes de firmar, el bundle, AppKit, el actualizador, el ZIP y el appcast con Sparkle 2.9.6, y conservar la comprobación del feed anterior y el build creciente. No omitir controles nativos ni utilizar los helpers antiguos de Actions como reemplazo de la firma local. Las pruebas de instalación/reproducción se ejecutan en el Mac de destino cuando corresponda.

3. **Revisar los informes y reunir las fuentes correspondientes.** El artefacto aprobado contiene `release/` con el ZIP final, `appcast.xml` y `release.json`. Conservar la identidad del commit, hashes, tamaños y resultados, y preparar las fuentes y licencias que corresponden exactamente a ese paquete.

4. **Publicar los archivos finales.** Usar el tag `airplay-v<VERSION>-b<BUILD>`: primero el ZIP firmado y las fuentes correspondientes; después, los bytes exactos de `release/appcast.xml` en `feeds/airplay/stable/appcast.xml`. No editar el XML firmado ni sustituir el ZIP por el paquete previo a la firma.

5. **Comprobar el canal publicado y conservar la evidencia.** Ejecutar localmente el verificador de disponibilidad anónima y el smoke de instalación real con Sparkle contra ese paquete, feed y clave, en una cuenta/entorno de prueba aislado. Registrar los informes por versión y actualizar [channel.json](apps/airplay/channel.json) y la documentación con los resultados reales antes de dar la entrega por comprobada.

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

Para preparar una versión, publicar las fuentes revisadas y aumentar su revisión. Registrar el SHA completo, la versión y la revisión en [apps/turner/release.json](apps/turner/release.json): ese archivo es sólo una solicitud versionada y ya no dispara ninguna ejecución. Validar, probar y compilar el commit exacto en el Mac Intel local (o un entorno local compatible cuya equivalencia esté comprobada), usando las herramientas existentes del repositorio de fuentes.

Sólo después de las comprobaciones locales, un publicador expresamente autorizado puede subir los archivos finales ZIP, SHA-256 y `turner-update.json` en el tag `turner-vVERSION-rREVISION` y avanzar únicamente el feed de Turner con los mismos bytes del manifiesto. Conservar verificación de identidad, arquitectura, compatibilidad y consistencia con la versión; comprobar que el feed no cambió desde su lectura antes de actualizarlo. No sobrescribir releases existentes ni cambiar el latest global. No se autoriza una publicación nueva por este cambio.

El cliente consulta el feed de Turner y la release indicada por su tag exacto;
rechaza otros identificadores de aplicación, canales y paquetes. El código
de construcción está en el commit de fuentes fijado por la solicitud. Las plantillas remotas históricas no se reinstalan. [Detalles del canal y de la migración desde r3](apps/turner/README.md).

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
