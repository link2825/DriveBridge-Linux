#!/usr/bin/env bash
set -u
trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
printf '%s\n' '========== INICIO DEL RESULTADO =========='
source "$(dirname -- "$0")/mount-profile.sh"
mount_profile "${1:-legacy}" "${2:-}" || exit 1
rclone version | head -n 2
systemctl --user status "$UNIT" --no-pager || true
findmnt --mountpoint "$MOUNT_DIR" || true
journalctl --user -u "$UNIT" -n 30 --no-pager || true
echo 'Revisa los registros antes de compartirlos: pueden contener nombres y rutas personales.'
