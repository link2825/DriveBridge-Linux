# GdriveBridge Linux

<img src="assets/gdrivebridge-linux.png" alt="Logo de GdriveBridge Linux" width="72">

Asistente gráfico GTK3 para integrar **Google Drive con Ubuntu 26.04**, Nautilus y ONLYOFFICE mediante rclone, FUSE y systemd de usuario.

La versión preliminar **0.4.0 RC1** está disponible para Ubuntu. [Descarga y notas de la versión](https://github.com/link2825/DriveBridge-Linux/releases/tag/v0.4.0-rc1).

![Inicio de GdriveBridge Linux con Google Drive montado, su cuota y la conexión automática](docs/images/rc1/inicio.png)

## Instalación

Descarga el paquete Debian de la página de la versión y ejecuta este comando desde la carpeta de descarga.

```bash
sudo apt install ./gdrivebridge-linux_0.4.0.rc1-2_all.deb
```

Abre **GdriveBridge Linux** desde el menú de aplicaciones. Si ya tienes una conexión de rclone, selecciónala en **Inicio**.

1. Para agregar una cuenta, abre **Cuentas** y sigue los pasos de Google Cloud. Habilita Google Drive API y crea credenciales OAuth de tipo **Aplicación de escritorio**. Si el proyecto está en modo Prueba, agrega la cuenta como usuario de prueba. [Guía de Google Cloud](docs/GOOGLE_CLOUD.md)
2. Introduce un nombre de conexión y las credenciales, pulsa **Crear conexión y autorizar en Google** y completa la autorización en el navegador.
3. Elige la conexión en **Montaje** y pulsa **Instalar y montar Google Drive**.
4. Desde **Inicio**, pulsa **Abrir Google Drive** para acceder a tus archivos en Nautilus.

## Varias conexiones

Crea un remoto de rclone con un nombre distinto para cada cuenta. GdriveBridge monta cada nueva conexión en `~/GoogleDrives/<conexión>`, con caché en `~/.cache/gdrivebridge/<conexión>` y una unidad systemd de usuario propia. Desde **Inicio** o **Montaje** puedes seleccionar la cuenta cuya cuota, estado y arranque quieres consultar o configurar.

Las conexiones pueden permanecer montadas simultáneamente. Desactivar una deja las otras en funcionamiento y conserva las credenciales y la caché de la conexión desactivada. Las instalaciones existentes en `~/GoogleDrive` conservan su unidad y su caché. La app identifica el remoto legado y usa `~/GoogleDrives/` para las demás conexiones.

## Panel de Inicio

- **Almacenamiento** consulta la cuota que informa rclone para la conexión seleccionada. Cuando el servidor informa la cuota global de Google se incluye el uso de otros servicios de la cuenta. Las unidades compartidas y las cuentas sin datos de cuota pueden mostrar información parcial.
- **Conexión automática** controla el inicio del servicio systemd al iniciar sesión. Antes de instalar el montaje guarda la preferencia para la instalación. Cambiarla después deja el montaje actual en funcionamiento.
- **Notificaciones** avisa de la desconexión, recuperación y fallos del montaje y de problemas reiterados al consultar Google Drive. Con las notificaciones activadas, cerrar la ventana deja el monitor en segundo plano. El botón **Salir** termina la app y el monitor. Para recibir avisos después de volver a iniciar sesión, abre GdriveBridge Linux.
- **Límite de arranques** se muestra en Inicio y Actividad cuando systemd agota los reintentos. Con la app en ejecución, espera al menos un minuto y solicita un solo arranque de recuperación si el punto de montaje está libre. El intento queda registrado durante la sesión aunque cierres y vuelvas a abrir la app. Tras cinco minutos de montaje estable, o después de retirar el servicio, vuelve a quedar disponible. Si se agota otra vez el límite antes de eso, revisa Actividad y corrige el fallo antes de volver a montar.

## Configuración validada

`--vfs-cache-mode=full --vfs-cache-max-size=10G --vfs-cache-max-age=24h --vfs-write-back=10s --buffer-size=32M --dir-cache-time=24h --poll-interval=1m`

Cada servicio systemd usa `Type=notify` y `Restart=on-failure`. Se inicia con la sesión del usuario si la conexión automática está activada para esa cuenta. Los archivos abiertos desde el punto de montaje se guardan en Drive a través de la caché VFS. Antes de cerrar sesión o desmontar, espera a que finalicen las escrituras pendientes.

## Seguridad

**Nunca publiques** `rclone.conf`, archivos OAuth JSON, tokens, claves, capturas de secretos o registros que los contengan. El instalador no copia credenciales al repositorio. Si se ha mostrado un secreto en público, rótalo en Google Cloud y revoca tokens expuestos. No ejecutes como root.

## Limitaciones

No se garantiza compatibilidad completa con todos los formatos de Microsoft Office ni edición simultánea. Una interrupción de red puede retrasar subidas. La app requiere entorno gráfico y no instala automáticamente ONLYOFFICE. La instalación en otras distribuciones no está validada.

## Archivos

- `drivebridge.py`: asistente gráfico.
- `scripts/install.sh`: crea el servicio systemd.
- `scripts/diagnose.sh`: diagnóstico.
- `scripts/uninstall.sh`: desmontaje y eliminación del servicio.
- `docs/GOOGLE_CLOUD.md`: guía de OAuth.

Licencia MIT. Contribuciones y pruebas bienvenidas.

## Capturas de 0.4.0 RC1

### Cuentas

![Pasos de Google Cloud y formulario de autorización con los campos OAuth vacíos](docs/images/rc1/cuentas.png)

### Actividad

![Registro de actividad con el servicio activo y Google Drive montado](docs/images/rc1/actividad.png)

### Ajustes

![Ajustes de tema y búsqueda automática y manual de actualizaciones](docs/images/rc1/ajustes.png)

Ilustraciones del flujo anterior de [OAuth](docs/images/oauth.png), [montaje](docs/images/mount.png) y [servicio](docs/images/service.png).

## Pendiente: OAuth y reautorización a los siete días

En estado **Prueba** de OAuth externo, los tokens de actualización para permisos de Drive pueden caducar a los siete días. **No está confirmado todavía en esta instalación.** Solicitamos aportaciones para comprobarlo y estudiar el modo Producción y la reautorización segura. Ver [problemas conocidos](docs/KNOWN_ISSUES.md).

**Este paquete es una beta para revisión privada. No se ha publicado en foros.**

## Versión 0.2 — asistente gráfico

El botón **Crear conexión y autorizar en Google** configura un remoto Drive con el OAuth de escritorio del usuario y abre un flujo de autorización mediante `rclone config reconnect`, sin abrir una terminal externa. Cuando rclone muestra un enlace local, pulsa **Abrir enlace de autorización**. Si solicita una respuesta, escríbela en el campo correspondiente.

> **Beta experimental:** el flujo de OAuth aún requiere validación real en Ubuntu 26.04 con una cuenta de pruebas. Los secretos se guardan en `rclone.conf` local y pueden aparecer brevemente en los argumentos del proceso `rclone config create`; no utilices equipos multiusuario no confiables. No compartas logs o capturas sin revisarlos.

Ejecutar: `python3 drivebridge.py`. Dependencias: `sudo apt install python3-gi gir1.2-gtk-3.0 rclone fuse3`.

## Crear credenciales OAuth desde DriveBridge

La pestaña **Conectar Google** incluye enlaces directos a [habilitar Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com) y a [crear credenciales OAuth2](https://console.cloud.google.com/apis/credentials). Selecciona **Aplicación de escritorio** para el ID de cliente OAuth. El usuario debe configurar el consentimiento OAuth y los usuarios de prueba cuando corresponda.


## Versión 0.2.4 Beta — OAuth desde la interfaz

- En una sesión gráfica, DriveBridge responde automáticamente **Sí** a la pregunta inicial `Use auto config?` de `rclone config reconnect`.
- El botón **Autorizar conexión existente** reintenta OAuth sin modificar el remoto ni pedir nuevamente credenciales.
- Si rclone solicita otra respuesta, aparece un diálogo gráfico.
- El navegador se abre desde rclone; si falla, se ofrece un botón para abrir el enlace.
- La aplicación verifica el acceso a Drive antes de anunciar éxito.
- Para cancelar una autorización iniciada manualmente en otra terminal, pulsa `Ctrl+C` allí antes de probar esta versión.

**Estado:** validación estática de Python realizada; pendiente prueba OAuth real en Ubuntu 26.04.


### Versión 0.2.5 Beta — preguntas automáticas

- Contesta automáticamente `y` a **Use auto config?** solo en sesión gráfica.
- Contesta automáticamente `n` a **Shared Drive?** para Drive personal; si se marca la casilla Workspace, contesta `y`.
- Las preguntas desconocidas aparecen en un diálogo y **nunca se contestan automáticamente**.
- La pestaña Actividad dispone de desplazamiento vertical, seguimiento de eventos nuevos y botón **Ir al final**.
- OAuth sigue requiriendo consentimiento del usuario en Google.


## v0.3.0 Beta — Formulario previo a la configuración
La pestaña **2 · Formulario** reúne las decisiones que normalmente requieren respuestas interactivas:
tipo de unidad (personal o compartida), autorización en navegador o manual, permisos
de Drive, caché VFS y tamaño. Se aplican al crear la conexión y al instalar el servicio.
La carpeta de montaje se muestra, pero en esta beta se restringe a `~/GoogleDrive`
para evitar instalaciones inesperadas. La autorización en Google siempre requiere
consentimiento humano. Las preguntas desconocidas de rclone aparecen en un diálogo
interactivo y no se responden arbitrariamente.

**Advertencia de seguridad:** la creación inicial pasa temporalmente Client ID y
Client Secret como argumentos de rclone; usa esta beta solo en equipos de confianza.
