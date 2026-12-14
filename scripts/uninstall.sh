#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname -- "$0")/mount-profile.sh"
PROFILE=legacy; REMOTE=''; CONFIRMED=no
while (($#)); do
    case "$1" in
        --yes) CONFIRMED=yes; shift ;;
        --account) PROFILE=account; REMOTE="${2:-}"; shift 2 ;;
        *) echo 'Parámetros inválidos.'; exit 1 ;;
    esac
done
mount_profile "$PROFILE" "$REMOTE"
if [[ $CONFIRMED != yes ]]; then
    zenity --question --text='Cierra documentos y comprueba que finalizaron las subidas. ¿Retirar este montaje?' || exit 1
fi
lock_mount_profile
[[ -f "$UNIT_FILE" && ! -L "$UNIT_FILE" ]] || { echo 'No se encontró la unidad instalada por GdriveBridge.'; exit 1; }
systemctl --user disable --now "$UNIT"
if mountpoint -q "$MOUNT_DIR"; then echo 'No se pudo desmontar; se conserva la unidad.'; exit 1; fi
rm -- "$UNIT_FILE"
systemctl --user daemon-reload
echo 'Se conservaron credenciales, caché y archivos.'
