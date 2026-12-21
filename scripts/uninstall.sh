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
    QUESTION='Cierra documentos y comprueba que finalizaron las subidas. ¿Retirar este montaje?'
    if command -v zenity >/dev/null && [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]]; then
        zenity --question --text="$QUESTION" || exit 1
    elif [[ -t 0 ]]; then
        read -r -p "$QUESTION [s/N] " answer
        [[ $answer == [sS] ]] || exit 1
    else
        echo 'La retirada requiere confirmación. Usa una terminal o confirma desde GDrive Linux.'
        exit 1
    fi
fi
lock_mount_profile
[[ -f "$UNIT_FILE" && ! -L "$UNIT_FILE" ]] || { echo 'No se encontró la unidad instalada por GdriveBridge.'; exit 1; }
systemctl --user disable --now "$UNIT"
if mountpoint -q "$MOUNT_DIR"; then echo 'No se pudo desmontar; se conserva la unidad.'; exit 1; fi
rm -- "$UNIT_FILE"
systemctl --user daemon-reload
if ! update_mount_bookmark remove "$PROFILE" "$REMOTE"; then
    echo 'Montaje retirado. No se pudo quitar su marcador de Nautilus.'
fi
echo 'Se conservaron credenciales, caché y archivos.'
