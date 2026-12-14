#!/usr/bin/env bash
set -Eeuo pipefail
zenity --question --text='Cierra documentos y comprueba que finalizaron las subidas. ¿Retirar el montaje automático?' || exit 0
systemctl --user disable --now drivebridge-rclone.service
if mountpoint -q "$HOME/GoogleDrive"; then echo 'No se pudo desmontar; se conserva la unidad.'; exit 1; fi
rm -f "$HOME/.config/systemd/user/drivebridge-rclone.service"
systemctl --user daemon-reload
echo 'Se conservaron credenciales, caché y archivos.'
