# Resolve the paths used by the installer, diagnostics and removal.
mount_profile() {
    local profile=$1 remote=${2:-}
    case "$profile" in
        legacy)
            UNIT=drivebridge-rclone.service
            MOUNT_PATH=GoogleDrive
            CACHE_PATH=.cache/rclone-vfs
            ;;
        account)
            [[ $remote =~ ^[A-Za-z0-9_-]{1,200}$ ]] || { echo 'Nombre de conexión inválido.'; return 1; }
            UNIT="drivebridge-rclone-$remote.service"
            MOUNT_PATH="GoogleDrives/$remote"
            CACHE_PATH=".cache/gdrivebridge/$remote"
            ;;
        *)
            echo 'Tipo de montaje inválido.'
            return 1
            ;;
    esac
    UNIT_FILE="$HOME/.config/systemd/user/$UNIT"
    MOUNT_DIR="$HOME/$MOUNT_PATH"
    CACHE_DIR="$HOME/$CACHE_PATH"
}

lock_mount_profile() {
    local lock_dir="$HOME/.local/state/gdrivebridge/locks"
    mkdir -p -m 700 -- "$lock_dir"
    exec {PROFILE_LOCK}>"$lock_dir/$UNIT.lock"
    flock -n "$PROFILE_LOCK" || { echo 'Ya hay una operación en curso para este montaje.'; return 1; }
}

update_mount_bookmark() {
    local action=$1 profile=$2 remote=$3
    flock "$HOME/.local/state/gdrivebridge/locks/bookmarks.lock" \
        python3 - "$action" "$MOUNT_DIR" "$profile" "$remote" <<'PYTHON'
import stat
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

action, mount, profile, remote = sys.argv[1:]
bookmarks = (Path.home() / '.config/gtk-3.0/bookmarks').resolve()
uri = Path(mount).as_uri()
label = 'Google Drive' if profile == 'legacy' else f'Google Drive ({remote})'
entry = f'{uri} {label}'

try:
    with bookmarks.open(encoding='utf-8', newline='') as file:
        original = file.read()
    mode = stat.S_IMODE(bookmarks.stat().st_mode)
except FileNotFoundError:
    original, mode = '', 0o600

if action == 'add':
    if any(line.split(' ', 1)[0] == uri for line in original.splitlines()):
        raise SystemExit(0)
    separator = '' if not original or original.endswith(('\n', '\r')) else '\n'
    updated = f'{original}{separator}{entry}\n'
else:
    # Leave bookmarks for other mounts and manually renamed entries alone.
    updated = ''.join(line for line in original.splitlines(keepends=True)
                      if line.rstrip('\r\n') != entry)

if updated != original:
    bookmarks.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', encoding='utf-8', newline='', dir=bookmarks.parent,
                            prefix='.bookmarks-', delete=False) as file:
        staging = Path(file.name)
        try:
            file.write(updated)
            file.close()
            staging.chmod(mode)
            staging.replace(bookmarks)
        finally:
            staging.unlink(missing_ok=True)
PYTHON
}
