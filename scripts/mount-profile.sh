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
