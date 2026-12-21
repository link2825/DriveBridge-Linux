# Instalar y conectar GDrive Linux

GDrive Linux monta Google Drive como una carpeta de Ubuntu. Esta guía está pensada para Ubuntu 26.04 con escritorio y un navegador. Necesitas tu cuenta de Google y permisos de administrador de Ubuntu para instalar el paquete. Abre después la aplicación desde tu cuenta normal.

## 1. Instala el paquete

1. Descarga el archivo `gdrivebridge-linux_0.4.0-13_all.deb`.
2. En **Descargas**, abre el archivo con el instalador de aplicaciones de Ubuntu, si está disponible.
3. Pulsa **Instalar**. Si Ubuntu te pide tu contraseña, introdúcela en el aviso del sistema.

![Cómo abrir el paquete de GDrive Linux desde Descargas](guia-visual/01-instalar.svg)

Como alternativa, si lo guardaste con ese nombre en Descargas, abre Terminal y ejecuta lo siguiente.

```bash
cd "$(xdg-user-dir DOWNLOAD)"
sudo apt install ./gdrivebridge-linux_0.4.0-13_all.deb
```

APT instala también las dependencias. Si guardaste el archivo en otra carpeta, abre allí la terminal y ejecuta solo la segunda línea. Busca **GDrive Linux** en el menú de aplicaciones. [Gestión de paquetes en Ubuntu](https://ubuntu.com/server/docs/how-to/software/package-management/)

## 2. Conecta tu cuenta

En **Cuentas**, abre **Guía visual** junto a **Conectar una cuenta** para seguir los pasos con ilustraciones. En los pasos con una acción disponible, usa el botón que aparece debajo de la instrucción. La guía empieza en **Crea tu cliente Personal**. La guía queda arriba de Cuentas y Montaje mientras realizas los pasos. Si pulsas **Ocultar guía**, usa **Volver a la guía** para retomar. La cuenta de las ilustraciones es ficticia. Usa tu cuenta habitual.

![Cuentas en GDrive Linux con el botón Guía visual y los pasos de autorización](images/0.4.0-13/cuentas.png)

Si prefieres hacer el recorrido desde **Cuentas**, usa este orden:

1. En **Inicio**, pulsa **Configurar Google Drive**.
2. En **Cuentas**, pulsa **Crear cliente**. Si Google te pide iniciar sesión, usa la cuenta que contiene tus archivos de Drive.
3. En **Incorporación del modo personal**, busca **Seleccionar proyecto** y deja **Crear un proyecto nuevo** si ya está seleccionado.
4. Abre **Tipo de aplicación** y elige **App de escritorio**.
5. En **Nombre**, deja `personal-mode-app` si ya aparece, o escribe un nombre para identificar el cliente. Lee las condiciones. Si estás de acuerdo, marca la casilla y pulsa **Continuar**. [Modo Personal en Google Cloud](https://support.google.com/cloud/answer/15544987?hl=es)
6. En la confirmación de Google, pulsa **Descargar JSON** y guárdalo en **Descargas**.
7. En GDrive Linux, pulsa **Importar JSON**. En **Selecciona el JSON de Google Cloud**, elige el archivo y pulsa **Importar**.
8. Pulsa **Habilitar API** en GDrive Linux. Cuando el navegador muestre **Google Drive API**, verifica el proyecto y pulsa **Habilitar** si la API todavía está desactivada.
9. En GDrive Linux, deja `GoogleDrive` en **Nombre de la conexión** o escribe otro nombre.
10. Pulsa **Autorizar en Google**. En el navegador, elige la misma cuenta de Google que creó el cliente, revisa los permisos y confirma si estás de acuerdo. [Consentimiento OAuth de aplicaciones de escritorio](https://developers.google.com/identity/protocols/oauth2/native-app)
11. Cuando el navegador muestre **Success!**, vuelve a GDrive Linux. Si aparece **Tipo de unidad de Google Drive**, pulsa **Mi unidad personal** para acceder a tus archivos o **Unidad compartida de Workspace** si corresponde.
12. Espera el mensaje **Cuenta autorizada**. Si el permiso ya se concedió, usa **Verificar acceso** en caso de error.

Para configurar solo lectura, antes de pulsar **Autorizar en Google** abre **Configuración avanzada** y elige **Solo lectura** en **Permisos solicitados a Google**.

## 3. Monta Drive y comprueba el acceso

1. En **Cuentas**, pulsa **Ir a Montaje**.
2. En **Conexión de Google Drive**, verifica que esté seleccionada la conexión que autorizaste.
3. Pulsa **Instalar y montar**.
4. Cuando **Estado del montaje** muestre **Montado**, pulsa **Abrir Google Drive**.
5. En el explorador, abre un archivo de tu Drive y confirma que puedes leer su contenido.
6. En **Inicio**, selecciona tu conexión en **Cuenta** y activa **Conexión automática de esta cuenta** si quieres montar Drive al iniciar sesión.

![Pantalla Montaje de GDrive Linux con el estado Montado y el botón Abrir Google Drive](images/0.4.0-13/montaje.png)

Las conexiones nuevas se montan en `~/GoogleDrives/<conexión>`. Si ya tenías un montaje compatible en `~/GoogleDrive`, se conserva esa ruta.

## 4. Consulta Actividad y Ajustes

Abre **Actividad** para ver el estado del servicio y los eventos del montaje. Revisa el registro antes de compartirlo al pedir ayuda.

![Actividad con el registro de un servicio activo y Google Drive montado](images/0.4.0-13/actividad.png)

En **Ajustes**, puedes cambiar el tema de la aplicación y consultar si hay una versión más reciente.

![Ajustes con el selector de tema y el botón Buscar actualizaciones](images/0.4.0-13/ajustes.png)

## Si te quedas en algún paso

| Lo que ves | Qué hacer |
| --- | --- |
| Inicio muestra **Configurar Google Drive** | Todavía no hay una conexión de rclone para tu usuario de Ubuntu. Inicia el asistente. |
| Google dice que la API está deshabilitada | Vuelve al paso **Habilitar API**, habilítala en el proyecto del cliente y pulsa **Verificar acceso** en la app si aparece. |
| Google indica que la cuenta no puede autorizar | Usa la cuenta que creó el cliente Personal. Es la única que lo puede autorizar. |
| El navegador no abrió el consentimiento | En **Cuentas**, pulsa **Abrir enlace de autorización** cuando aparezca. |
| La conexión existe, pero perdió su permiso | Selecciónala en Inicio y pulsa **Reconectar**. [Guía de OAuth](GOOGLE_CLOUD.md) |
| El permiso se concedió, pero no aparece **Montado** | Abre Montaje, selecciona la cuenta y pulsa **Comprobar acceso** o **Consultar estado**. Revisa **Actividad** si falla. |

Para pedir ayuda, comparte el paso que falló y un mensaje de error revisado. Mantén privados el JSON, `rclone.conf` y cualquier captura con credenciales.
