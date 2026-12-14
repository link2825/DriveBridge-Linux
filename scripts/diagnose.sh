#!/usr/bin/env bash
set -u
rclone version | head -n 2
systemctl --user status drivebridge-rclone.service --no-pager || true
findmnt --mountpoint "$HOME/GoogleDrive" || true
journalctl --user -u drivebridge-rclone.service -n 30 --no-pager || true
echo 'Revisa los registros antes de compartirlos: pueden contener nombres y rutas personales.'
