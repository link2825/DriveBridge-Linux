#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID != 0 ]] || exit 1
REMOTE="${1:-GoogleDrive}"; MODE="${2:-full}"; SIZE="${3:-10G}"; AUTOSTART="${4:-on}"; PROFILE="${5:-legacy}"
[[ $REMOTE =~ ^[a-zA-Z0-9_-]+$ && $MODE =~ ^(full|writes)$ && $SIZE =~ ^[1-9][0-9]*[KMGTP]$ && $AUTOSTART =~ ^(on|off)$ ]] || { echo 'Parámetros inválidos'; exit 1; }
source "$(dirname -- "$0")/mount-profile.sh"
mount_profile "$PROFILE" "$REMOTE"
lock_mount_profile
RCLONE=$(type -P rclone) && RCLONE=$(realpath -- "$RCLONE") ||
    { echo 'No se encontró el ejecutable de rclone.'; exit 1; }
[[ $RCLONE != *[$'\r\n']* ]] || { echo 'Ruta de rclone inválida.'; exit 1; }
# systemd interpreta las barras inversas, las comillas y los especificadores %.
RCLONE_UNIT=${RCLONE//\\/\\\\}
RCLONE_UNIT=${RCLONE_UNIT//\"/\\\"}
RCLONE_UNIT=${RCLONE_UNIT//%/%%}
"$RCLONE" listremotes | grep -Fxq "$REMOTE:" || { echo 'Crea primero la conexión en el asistente.'; exit 1; }
if [[ -L "$MOUNT_DIR" ]] || mountpoint -q "$MOUNT_DIR"; then
    echo 'La carpeta de montaje ya está montada o es un enlace. Se conserva.'
    exit 1
fi
if systemctl --user is-active --quiet "$UNIT"; then echo "Ya está activo $UNIT."; exit 1; fi
if [[ $PROFILE == legacy ]]; then
    if [[ -e "$HOME/.config/systemd/user/drivebridge-rclone-$REMOTE.service" ]]; then
        echo 'Esta conexión ya tiene un servicio de montaje independiente. Se conserva.'
        exit 1
    fi
    if systemctl --user is-active --quiet rclone-gdrive.service; then
        echo 'Ya está activo rclone-gdrive.service.'
        exit 1
    fi
else
    for legacy_unit in drivebridge-rclone.service rclone-gdrive.service; do
        legacy_exec=$(systemctl --user show --property=ExecStart --value "$legacy_unit" 2>/dev/null || true)
        if [[ $legacy_exec == *" mount $REMOTE: "* ]]; then
            echo 'Esta conexión ya tiene un servicio de montaje legado. Se conserva.'
            exit 1
        fi
    done
    if [[ -L "$HOME/GoogleDrives" || -L "$HOME/.cache/gdrivebridge" || -L "$CACHE_DIR" ]] ||
       mountpoint -q "$HOME/GoogleDrives" || mountpoint -q "$HOME/.cache/gdrivebridge"; then
        echo 'La jerarquía de montaje o caché contiene un enlace o un montaje previo. Se conserva.'
        exit 1
    fi
fi
mkdir -p -- "$MOUNT_DIR" "$CACHE_DIR" "$(dirname -- "$UNIT_FILE")"
[[ -z $(ls -A -- "$MOUNT_DIR") ]] || { echo 'La carpeta de montaje contiene archivos locales. Muévelos antes de montar.'; exit 1; }
"$RCLONE" lsf --max-depth 1 -- "$REMOTE:" >/dev/null || { echo 'No hay acceso a Drive. Reautoriza desde el asistente.'; exit 1; }
[[ ! -L "$UNIT_FILE" ]] || { echo 'Se conserva el enlace de la unidad existente.'; exit 1; }
[[ ! -e $UNIT_FILE ]] || cp -p -- "$UNIT_FILE" "$UNIT_FILE.bak.$(date +%s)"
STAGED_UNIT=$(mktemp -- "$UNIT_FILE.tmp.XXXXXXXX")
trap 'rm -f -- "$STAGED_UNIT"' EXIT
cat > "$STAGED_UNIT" <<UNIT_CONTENT
[Unit]
Description=GdriveBridge Linux - Google Drive ($REMOTE)
StartLimitIntervalSec=300
StartLimitBurst=5
[Service]
Type=notify
ExecStart=":$RCLONE_UNIT" mount ${REMOTE}: "%h/$MOUNT_PATH" "--config=%h/.config/rclone/rclone.conf" --vfs-cache-mode=$MODE --vfs-cache-max-size=$SIZE --vfs-cache-max-age=24h --vfs-write-back=10s --buffer-size=32M --dir-cache-time=24h --poll-interval=1m "--cache-dir=%h/$CACHE_PATH"
ExecStop=/usr/bin/fusermount3 -u "%h/$MOUNT_PATH"
Restart=on-failure
RestartSec=10
TimeoutStopSec=120
[Install]
WantedBy=default.target
UNIT_CONTENT
chmod 644 "$STAGED_UNIT"
mv -- "$STAGED_UNIT" "$UNIT_FILE"
systemctl --user daemon-reload
if [[ $AUTOSTART == on ]]; then
    systemctl --user enable --now "$UNIT"
else
    systemctl --user disable "$UNIT"
    systemctl --user start "$UNIT"
fi
mountpoint -q "$MOUNT_DIR" || { echo 'Servicio iniciado pero montaje no confirmado. Ejecuta diagnóstico.'; exit 1; }
flock "$HOME/.local/state/gdrivebridge/locks/bookmarks.lock" python3 - "$MOUNT_DIR" "$REMOTE" "$PROFILE" <<'PYTHON'
import sys
from pathlib import Path

bookmarks = Path.home() / '.config/gtk-3.0/bookmarks'
bookmarks.parent.mkdir(parents=True, exist_ok=True)
uri = Path(sys.argv[1]).as_uri()
label = 'Google Drive' if sys.argv[3] == 'legacy' else f'Google Drive ({sys.argv[2]})'
lines = bookmarks.read_text().splitlines() if bookmarks.exists() else []
if not any(line.split(' ', 1)[0] == uri for line in lines):
    bookmarks.write_text('\n'.join([*lines, f'{uri} {label}']) + '\n')
PYTHON
printf 'Montaje confirmado en ~/%s.\n' "$MOUNT_PATH"
if [[ $AUTOSTART == on ]]; then
    echo 'La conexión automática está activada.'
fi
