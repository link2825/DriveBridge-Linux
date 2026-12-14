#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID != 0 ]] || exit 1
REMOTE="${1:-GoogleDrive}"; MODE="${2:-full}"; SIZE="${3:-10G}"; AUTOSTART="${4:-on}"
[[ $REMOTE =~ ^[a-zA-Z0-9_-]+$ && $MODE =~ ^(full|writes)$ && $SIZE =~ ^[1-9][0-9]*[KMGTP]$ && $AUTOSTART =~ ^(on|off)$ ]] || { echo 'Parámetros inválidos'; exit 1; }
RCLONE=$(type -P rclone) && RCLONE=$(realpath -- "$RCLONE") ||
    { echo 'No se encontró el ejecutable de rclone.'; exit 1; }
[[ $RCLONE != *[$'\r\n']* ]] || { echo 'Ruta de rclone inválida.'; exit 1; }
# systemd interpreta las barras inversas, las comillas y los especificadores %.
RCLONE_UNIT=${RCLONE//\\/\\\\}
RCLONE_UNIT=${RCLONE_UNIT//\"/\\\"}
RCLONE_UNIT=${RCLONE_UNIT//%/%%}
"$RCLONE" listremotes | grep -Fxq "$REMOTE:" || { echo 'Crea primero la conexión en el asistente.'; exit 1; }
# No tocar un montaje previo: evita interrumpir escrituras o duplicar servicios.
if mountpoint -q "$HOME/GoogleDrive"; then echo 'GoogleDrive ya está montado. Conservamos el montaje actual. Cierra documentos y desmonta manualmente antes de sustituirlo.'; exit 1; fi
for unit in rclone-gdrive.service drivebridge-rclone.service; do
 if systemctl --user is-active --quiet "$unit"; then echo "Ya está activo $unit; revisa el montaje antes de continuar."; exit 1; fi
done
mkdir -p "$HOME/GoogleDrive" "$HOME/.cache/rclone-vfs" "$HOME/.config/systemd/user"
[[ -z $(ls -A "$HOME/GoogleDrive") ]] || { echo 'GoogleDrive contiene archivos locales. Muévelos antes de montar.'; exit 1; }
"$RCLONE" lsf "$REMOTE:" --max-depth 1 >/dev/null || { echo 'No hay acceso a Drive. Reautoriza desde el asistente.'; exit 1; }
SERVICE="$HOME/.config/systemd/user/drivebridge-rclone.service"
[[ ! -e $SERVICE ]] || cp -p "$SERVICE" "$SERVICE.bak.$(date +%s)"
cat > "$SERVICE" <<UNIT
[Unit]
Description=Google Drive - Nautilus Drive Integracion
StartLimitIntervalSec=300
StartLimitBurst=5
[Service]
Type=notify
ExecStart=":$RCLONE_UNIT" mount ${REMOTE}: %h/GoogleDrive --config=%h/.config/rclone/rclone.conf --vfs-cache-mode=$MODE --vfs-cache-max-size=$SIZE --vfs-cache-max-age=24h --vfs-write-back=10s --buffer-size=32M --dir-cache-time=24h --poll-interval=1m --cache-dir=%h/.cache/rclone-vfs
ExecStop=/usr/bin/fusermount3 -u %h/GoogleDrive
Restart=on-failure
RestartSec=10
TimeoutStopSec=120
[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
if [[ $AUTOSTART == on ]]; then
    systemctl --user enable --now drivebridge-rclone.service
else
    systemctl --user disable drivebridge-rclone.service
    systemctl --user start drivebridge-rclone.service
fi
mountpoint -q "$HOME/GoogleDrive" || { echo 'Servicio iniciado pero montaje no confirmado. Ejecuta diagnóstico.'; exit 1; }
python3 - <<'PYTHON'
from pathlib import Path
p=Path.home()/'.config/gtk-3.0/bookmarks'; p.parent.mkdir(parents=True,exist_ok=True)
uri=(Path.home()/'GoogleDrive').as_uri(); lines=p.read_text().splitlines() if p.exists() else []
if not any(x.split(' ',1)[0]==uri for x in lines): p.write_text('\n'.join(lines+[uri+' Google Drive'])+'\n')
PYTHON
echo 'Montaje confirmado en ~/GoogleDrive.'
if [[ $AUTOSTART == on ]]; then
    echo 'La conexión automática está activada.'
fi
