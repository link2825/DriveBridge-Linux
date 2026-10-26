#!/usr/bin/env bash
set -Eeuo pipefail
SERVICE="$HOME/.config/systemd/user/drivebridge-rclone.service"
if [[ "${1:-}" != "--yes" ]]; then
  echo 'Cierra documentos y verifica cargas pendientes.'
  read -r -p '¿Detener y eliminar el servicio? [s/N] ' reply
  [[ "$reply" == [sS] ]] || exit 0
fi
systemctl --user disable --now drivebridge-rclone.service || true
rm -f "$SERVICE"
systemctl --user daemon-reload
echo 'Servicio eliminado. No se borraron credenciales, caché ni archivos de Drive.'
