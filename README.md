# GDrive Linux

<img src="assets/gdrivebridge-linux.png" alt="Logotipo de GDrive Linux" width="72">

Monta Google Drive como una carpeta de Ubuntu y abre tus archivos desde Nautilus. GDrive Linux es una aplicación de terceros que utiliza rclone y systemd de usuario. El instalador se ha probado en **Ubuntu 26.04 con GNOME**.

![Inicio de GDrive Linux con Google Drive montado y conexión automática activada](docs/images/0.4.0-13/inicio.png)

## Instalar la versión estable

1. Descarga [gdrivebridge-linux_0.4.0-13_all.deb](https://github.com/link2825/DriveBridge-Linux/releases/download/v0.4.0-13/gdrivebridge-linux_0.4.0-13_all.deb).
2. En **Descargas**, abre el archivo con el instalador de paquetes de Ubuntu y pulsa **Instalar**. Si tu escritorio no ofrece un instalador de paquetes, abre Terminal en la carpeta donde guardaste el archivo y ejecuta:

   ```bash
   sudo apt install ./gdrivebridge-linux_0.4.0-13_all.deb
   ```

3. Abre **GDrive Linux** desde el menú de aplicaciones. En **Inicio**, pulsa **Configurar Google Drive**.
4. En **Cuentas**, pulsa **Guía visual**, junto a **Conectar una cuenta**, y sigue los pasos numerados. El permiso de Google se concede en tu navegador.
5. Cuando veas **Cuenta autorizada**, pulsa **Ir a Montaje** y después **Instalar y montar**. Al aparecer **Montado**, pulsa **Abrir Google Drive**.

[Manual completo de instalación](docs/INSTALACION.md) · [Notas de la versión y suma de verificación](https://github.com/link2825/DriveBridge-Linux/releases/tag/v0.4.0-13)

## Tu cuenta y tus archivos

- Usa tus propias credenciales de Google Cloud. La guía explica cómo crear un cliente de escritorio en modo Personal, importar el JSON y habilitar Google Drive API. Autoriza con la misma cuenta que creó el cliente. [Pasos de autorización](docs/GOOGLE_CLOUD.md)
- Si ya tienes una conexión de rclone a Drive, selecciónala en **Montaje**. Cada conexión nueva usa una carpeta bajo `~/GoogleDrives/` y su propio servicio de usuario. GDrive Linux admite varias conexiones montadas a la vez.
- En **Inicio**, usa **Conexión automática de esta cuenta** para montar la cuenta seleccionada al iniciar sesión. Antes de cerrar sesión o desmontar, espera a que terminen las subidas de la caché VFS.
- Mantén privados el JSON de Google Cloud y el archivo `rclone.conf`. [Seguridad](SECURITY.md)

[Problemas conocidos](docs/KNOWN_ISSUES.md) · [Contribuir](CONTRIBUTING.md) · [Licencia MIT](LICENSE)
