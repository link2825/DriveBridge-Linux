#!/usr/bin/env bash
set -Eeuo pipefail
SERVICE="$HOME/.config/systemd/user/drivebridge-rclone.service"
MOUNT="$HOME/GoogleDrive"
REMOTE="${1:-GoogleDrive}"
[[ "$REMOTE" =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Nombre remoto inválido'; exit 1; }
command -v rclone >/dev/null || { echo 'Falta rclone'; exit 1; }
command -v fusermount3 >/dev/null || { echo 'Falta fuse3'; exit 1; }
rclone listremotes | grep -Fxq "${REMOTE}:" || { echo 'Configura primero el remoto'; exit 1; }
mkdir -p "$MOUNT" "$HOME/.cache/rclone-vfs" "$(dirname "$SERVICE")"
if findmnt -rn -T "$MOUNT" -o TARGET | grep -Fxq "$MOUNT"; then echo 'Montaje existente: no se modificó'; exit 1; fi
if [[ -e "$SERVICE" ]]; then cp -p "$SERVICE" "$SERVICE.bak.$(date +%Y%m%d%H%M%S)"; fi
RCLONE="$(command -v rclone)"
FUSE="$(command -v fusermount3)"
cat > "$SERVICE" <<UNIT
[Unit]
Description=DriveBridge - Google Drive con rclone
Wants=network-online.target
After=network-online.target
[Service]
Type=notify
ExecStart=$RCLONE mount ${REMOTE}: %h/GoogleDrive --config=%h/.config/rclone/rclone.conf --vfs-cache-mode=full --vfs-cache-max-size=10G --vfs-cache-max-age=24h --vfs-write-back=10s --buffer-size=32M --dir-cache-time=24h --poll-interval=1m --cache-dir=%h/.cache/rclone-vfs
ExecStop=$FUSE -uz %h/GoogleDrive
Restart=on-failure
RestartSec=10
[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now drivebridge-rclone.service
systemctl --user status drivebridge-rclone.service --no-pager
