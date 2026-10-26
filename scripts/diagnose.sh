#!/usr/bin/env bash
set -u
echo '== Versiones =='
rclone version | head -n 2
echo '== Servicio =='
systemctl --user is-enabled drivebridge-rclone.service || true
systemctl --user is-active drivebridge-rclone.service || true
echo '== Montaje =='
findmnt -T "$HOME/GoogleDrive" || true
echo '== Errores recientes (revisar antes de compartir) =='
journalctl --user -u drivebridge-rclone.service -p err -n 10 --no-pager || true
