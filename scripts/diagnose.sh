#!/usr/bin/env bash
set -u
trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
printf '%s\n' '========== INICIO DEL RESULTADO =========='
source "$(dirname -- "$0")/mount-profile.sh"
mount_profile "${1:-legacy}" "${2:-}" || exit 1
rclone version | head -n 1
systemctl --user show "$UNIT" -p LoadState -p ActiveState -p SubState -p UnitFileState -p Result -p NRestarts || true
findmnt --raw --noheadings --mountpoint "$MOUNT_DIR" --output FSTYPE || true
# Recognize fixed signals without ever printing raw service journal lines.
recent=$(journalctl --user -u "$UNIT" -n 30 --no-pager -o cat 2>/dev/null) || recent=''
if grep -qi 'invalid_grant' <<< "$recent"; then
    echo 'OAuth: Google rechazó el permiso guardado.'
fi
if grep -qi 'SERVICE_DISABLED\|accessNotConfigured' <<< "$recent"; then
    echo 'API: la API de Google Drive no está habilitada.'
fi
if grep -qi 'start request repeated too quickly' <<< "$recent"; then
    echo 'systemd: se agotó el límite de arranques.'
fi
