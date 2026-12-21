# Autorizar tu cuenta de Google Drive

Para tu propia cuenta, usa **modo Personal**. Google limita ese cliente a la cuenta que lo creó y aplica la renovación OAuth habitual, sin la caducidad de siete días del modo Prueba. Cada persona que instale GDrive Linux crea su propio cliente. [Documentación de Google](https://support.google.com/cloud/answer/15544987?hl=es)

1. En **Cuentas**, pulsa **Crear cliente**.
2. En **Incorporación del modo personal**, busca **Seleccionar proyecto** y deja **Crear un proyecto nuevo** si ya está seleccionado.
3. Abre **Tipo de aplicación** y elige **App de escritorio**.
4. En **Nombre**, deja `personal-mode-app` si ya aparece, o escribe un nombre para identificar el cliente. Lee las condiciones. Si estás de acuerdo, marca la casilla y pulsa **Continuar**.
5. Pulsa **Descargar JSON** y guarda el archivo en **Descargas**.
6. En **Cuentas**, pulsa **Importar JSON**. Selecciona el archivo y pulsa **Importar**.
7. Pulsa **Habilitar API** en GDrive Linux. En la página **Google Drive API**, verifica el proyecto y pulsa **Habilitar** si la API todavía está desactivada.
8. En **Cuentas**, rellena **Nombre de la conexión** y pulsa **Autorizar en Google**.
9. En el navegador, autoriza con la misma cuenta que creó el cliente. Cuando aparezca **Success!**, vuelve a GDrive Linux. Si aparece **Tipo de unidad de Google Drive**, pulsa **Mi unidad personal** o **Unidad compartida de Workspace**, según corresponda.
10. Cuando veas **Cuenta autorizada** en GDrive Linux, pulsa **Ir a Montaje** y luego **Instalar y montar**.
11. En **Inicio**, activa **Conexión automática de esta cuenta** si quieres que el montaje arranque al iniciar sesión.

Mantén privados el JSON, `rclone.conf` y los registros que incluyan datos de OAuth.

## Migrar una conexión anterior de modo Prueba

Un proyecto OAuth de tipo Externo ya configurado no se puede convertir a modo Personal. Crea un cliente Personal en un proyecto nuevo. En el asistente puedes crear una conexión con otro nombre. Si necesitas conservar exactamente el montaje y la caché existentes, actualiza el cliente OAuth del remoto existente de rclone y vuelve a autorizarlo con su misma cuenta. Haz primero un respaldo privado de la configuración y no pegues secretos en la línea de comandos. [Documentación de Google sobre audiencias](https://support.google.com/cloud/answer/15549945?hl=es)

## Google Workspace

Los usuarios que necesiten unidades compartidas o tengan políticas de organización pueden usar sus propios clientes de escritorio autorizados por Workspace. Abre **Google Workspace y proyectos OAuth existentes** en **Cuentas**. [Guía de Google sobre el acceso de aplicaciones](https://support.google.com/a/answer/7281227?hl=es)

## Si la conexión falla

- `SERVICE_DISABLED` indica que hay que habilitar Google Drive API en el proyecto donde se creó el cliente.
- `client_user_mismatch` indica que la cuenta elegida no creó el cliente del modo Personal.
- `invalid_grant` puede indicar que Google revocó el acceso o que caducó un token del antiguo modo Prueba. Si sigues usando un cliente válido, abre **Cuentas** y pulsa **Volver a autorizar**. [Causas de expiración o revocación del token](https://developers.google.com/identity/protocols/oauth2#expiration)
