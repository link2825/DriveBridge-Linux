# DriveBridge Linux

Aplicación gráfica experimental para montar Google Drive en Linux con rclone, FUSE y systemd de usuario. Pensada para trabajar desde Nautilus y ONLYOFFICE.

> **Estado: beta privada.** Aún no se ha probado de principio a fin en una instalación limpia. No publicar ni distribuir antes de la revisión.

## Requisitos

Ubuntu con Python 3, GTK3, rclone y fusermount3.

```bash
sudo apt install rclone fuse3 python3-gi gir1.2-gtk-3.0
python3 drivebridge.py
```

## Configuración

1. Configura un remoto Google Drive mediante `rclone config`, con tu propio cliente OAuth.
2. Abre DriveBridge y selecciona el remoto.
3. Instala el servicio de montaje.
4. Comprueba que el montaje funciona y prueba lectura/escritura en Nautilus y ONLYOFFICE.

El programa **no debe recibir ni almacenar client secrets ni tokens**. No subir `rclone.conf` al repositorio.

## Pendiente: reautorización a los siete días

Los tokens de actualización de OAuth en modo **Testing/Prueba** pueden caducar a los siete días cuando se solicitan permisos de Drive. No se ha confirmado aún en esta instalación. Se solicitan aportaciones para reproducirlo, evaluar el paso a Producción y diseñar una reautorización segura.

## Evidencia visual

Las imágenes preparadas para documentación son **recreaciones anonimizadas**; no se publican las capturas originales porque pueden contener datos personales o secretos. Se añadirán las capturas revisadas durante la prueba en máquina virtual.

## Licencia

MIT. Consulta [LICENSE](LICENSE).
