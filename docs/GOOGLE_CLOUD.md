# Configuración de Google Cloud OAuth

1. Crea o selecciona un proyecto en Google Cloud Console.
2. Habilita Google Drive API en **APIs y servicios**.
3. Configura Google Auth Platform: nombre de aplicación, correo de soporte y audiencia **Externa** para una cuenta personal.
4. Mientras la aplicación esté en modo **Prueba**, añade la cuenta que iniciará sesión en **Usuarios de prueba**.
5. Crea un cliente OAuth de tipo **Aplicación de escritorio** y descarga el JSON de credenciales. No lo subas a GitHub.
6. En `rclone config`, elige `drive` y copia `client_id` y `client_secret` del JSON cuando se soliciten. Selecciona el alcance de Drive necesario y autoriza desde el navegador.
7. Para cuentas personales, responde **No** a la pregunta de unidad compartida, salvo que realmente utilices una unidad compartida de Google Workspace.

**Nota:** no es necesario publicar la aplicación OAuth para usarla como usuario de prueba. Si Google exige verificación para uso público, revisa sus requisitos vigentes antes de cambiar el estado. La cuota API puede variar por proyecto y método; un cliente propio no elimina todos los límites.

## Enlaces directos

1. [Crear proyecto](https://console.cloud.google.com/projectcreate)
2. [Habilitar Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com)
3. [Pantalla de consentimiento OAuth](https://console.cloud.google.com/auth/overview)
4. [Crear credenciales OAuth](https://console.cloud.google.com/apis/credentials)

Selecciona el proyecto creado en la barra superior de Google Cloud antes de continuar con los pasos 2 a 4.
