# Manual: crear un proyecto y configurar OAuth2 en Google Cloud

Este manual documenta las pantallas comprobadas durante la prueba de DriveBridge Linux en Ubuntu. Los nombres de las opciones pueden cambiar cuando Google actualice su consola.

## 1. Crear el proyecto

1. En DriveBridge, pulsa **Crear proyecto nuevo en Google Cloud**.
2. En [Crear proyecto](https://console.cloud.google.com/projectcreate), escribe un nombre descriptivo (por ejemplo, `DriveBridge-test`).
3. Confirma la creación y **selecciona el proyecto nuevo en la barra superior de Google Cloud** antes de continuar.

## 2. Habilitar Google Drive API

1. Abre [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com).
2. Comprueba que el proyecto seleccionado sea el que acabas de crear.
3. Pulsa **Habilitar** si todavía no está habilitada.

## 3. Crear la configuración de Google Auth Platform

1. Abre [Google Auth Platform](https://console.cloud.google.com/auth/overview).
2. Si aparece **Comenzar** o **Crear desarrollo de la marca**, selecciónalo.
3. En **Información de la app**, introduce un nombre descriptivo y el correo de asistencia solicitado. Avanza.
4. En **Público**, selecciona **Usuarios externos** si se usará con cuentas personales de Gmail. **Interno** solo aplica a organizaciones Google Workspace elegibles. Pulsa **Siguiente**.
5. En **Información de contacto**, introduce el correo solicitado para avisos de Google. Pulsa **Siguiente**.
6. En **Finalizar**, lee la política de datos de usuario y marca la casilla de aceptación únicamente si estás de acuerdo.
7. Pulsa **Continuar** y, cuando aparezca, **Crear**.

### Referencia visual de la prueba

- **Pantalla Público:** se muestran las opciones **Interno** y **Usuarios externos**. Para la prueba con Gmail personal se eligió **Usuarios externos**.
- **Pantalla Finalizar:** aparecen completadas **Información de la app**, **Público** e **Información de contacto**, y se solicita aceptar la política de datos antes de **Crear**.

Las capturas originales del usuario no se adjuntan al repositorio porque contienen elementos de sesión y un identificador de proyecto. Solo se publicarán versiones revisadas y anonimizadas.

## 4. Registrar usuarios de prueba

Si la aplicación OAuth permanece en modo **Prueba**, entra en [Google Auth Platform — Público](https://console.cloud.google.com/auth/audience) y agrega el correo de la cuenta Gmail que utilizarás para autorizar rclone como **usuario de prueba**, si Google lo solicita.

**Nota:** el estado Prueba puede provocar que el token de actualización caduque a los siete días cuando se solicitan permisos de Drive. Es un problema abierto que debemos reproducir y resolver antes de considerar la distribución general.

## 5. Crear el Client ID y el Client Secret

1. Abre [Google Auth Platform — Clientes](https://console.cloud.google.com/auth/clients) o [Credenciales](https://console.cloud.google.com/apis/credentials).
2. Selecciona **Crear cliente OAuth**.
3. En tipo de aplicación elige **Aplicación de escritorio**.
4. Asigna un nombre, crea el cliente y copia el **Client ID** y el **Client Secret** únicamente en los campos locales de DriveBridge.
5. **No subas estos datos, ni el archivo JSON descargado, a GitHub.**

## 6. Autorizar y comprobar

1. En DriveBridge, configura el remoto de tipo Google Drive con tus credenciales locales.
2. Completa el consentimiento en el navegador usando una cuenta autorizada.
3. Comprueba que el remoto aparece en la aplicación y que puedes listar carpetas.
4. Instala el montaje y valida la lectura y escritura desde Nautilus y ONLYOFFICE.

**Seguridad:** nunca adjuntes capturas que muestren contraseñas, tokens, client secrets, correos personales, identificadores de sesión o archivos privados.

**Estado:** pasos de Google Auth Platform documentados a partir de las capturas de la máquina virtual. Queda pendiente validar el flujo completo y la persistencia de OAuth.
