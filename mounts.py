"""Mount metadata, systemd state, recovery and Google Drive quota."""
from dataclasses import dataclass
import json
from pathlib import Path
import re

from oauth import dashboard_command

SERVICE = 'drivebridge-rclone.service'
MOUNT_DIR = Path.home() / 'GoogleDrive'
SYSTEMCTL = ['systemctl', '--user']
START_LIMIT_MESSAGE = 'Start request repeated too quickly.'


@dataclass(frozen=True)
class MountTarget:
    service: str
    path: Path
    cache: Path
    remote: str | None = None

    @property
    def profile(self):
        return 'account' if self.remote else 'legacy'


LEGACY_TARGET = MountTarget(SERVICE, MOUNT_DIR, Path.home() / '.cache/rclone-vfs')


def account_target(remote):
    return MountTarget(f'drivebridge-rclone-{remote}.service',
                       Path.home() / 'GoogleDrives' / remote,
                       Path.home() / '.cache/gdrivebridge' / remote, remote)


def legacy_remote():
    result = dashboard_command([*SYSTEMCTL, 'show', SERVICE, '--property=ExecStart', '--value'])
    if result and result.returncode == 0:
        match = re.search(r'\smount ([A-Za-z0-9_-]{1,200}):\s', result.stdout)
        if match:
            return match.group(1)
    return None


def mount_snapshot(remotes):
    owner = legacy_remote()
    targets = [LEGACY_TARGET, *(account_target(remote) for remote in remotes if remote != owner)]
    return owner, {target: query_mount_status(target) for target in targets}


@dataclass(frozen=True)
class MountStatus:
    service: str
    startup: str
    mounted: bool | None
    result: str = ''
    failed_at: int = 0
    active_since: int = 0
    mount_free: bool = False
    journal_limit: bool = False

    @property
    def limit_hit(self):
        return self.service == 'failed' and (self.result == 'start-limit-hit' or self.journal_limit)


def journal_reached_start_limit(failed_at, service=SERVICE):
    if not failed_at:
        return False
    entry = dashboard_command(['journalctl', '--user', '--boot', '--unit', service,
                               '--no-pager', '--output=json', '--lines=1',
                               '--grep=Start request repeated too quickly[.]$'])
    if not entry or entry.returncode or not entry.stdout.strip():
        return False
    try:
        event = json.loads(entry.stdout)
        emitted_at = int(event['__MONOTONIC_TIMESTAMP'])
        message = event['MESSAGE']
    except (ValueError, KeyError, TypeError):
        return False
    # El diario puede registrar el aviso justo después de que systemd cambie de estado.
    return (isinstance(message, str) and message.endswith(START_LIMIT_MESSAGE)
            and abs(failed_at - emitted_at) <= 2_000_000)


def query_mount_status(target=LEGACY_TARGET):
    status = dashboard_command([*SYSTEMCTL, 'show', target.service,
                                '--property=LoadState,ActiveState,UnitFileState,Result,'
                                'InactiveEnterTimestampMonotonic,ActiveEnterTimestampMonotonic,'
                                'StartLimitBurst,NRestarts'])
    properties = dict(line.split('=', 1) for line in status.stdout.splitlines()
                      if '=' in line) if status else {}
    startup = ('not-installed' if properties.get('LoadState') == 'not-found'
               else properties.get('UnitFileState') or 'unknown')
    mount = dashboard_command(['findmnt', '-rn', '-M', str(target.path), '-o', 'FSTYPE'])
    mounted = None
    mount_free = False
    if mount and mount.returncode in (0, 1) and not mount.stderr.strip():
        mounted = mount.returncode == 0 and mount.stdout.strip() == 'fuse.rclone'
        mount_free = mount.returncode == 1
    state = properties.get('ActiveState') or 'desconocido'
    result = properties.get('Result', '')
    failed_at = properties.get('InactiveEnterTimestampMonotonic', '')
    active_since = properties.get('ActiveEnterTimestampMonotonic', '')
    failed_at = int(failed_at) if failed_at.isdecimal() else 0
    active_since = int(active_since) if active_since.isdecimal() else 0
    burst, restarts = (properties.get(name, '') for name in ('StartLimitBurst', 'NRestarts'))
    retry_limit = burst.isdecimal() and restarts.isdecimal() and 0 < int(burst) <= int(restarts)
    journal_limit = (state == 'failed' and result != 'start-limit-hit' and retry_limit
                     and journal_reached_start_limit(failed_at, target.service))
    return MountStatus(state, startup, mounted, result, failed_at, active_since, mount_free, journal_limit)


def request_mount_recovery(failed_at, marker, target=LEGACY_TARGET):
    status = query_mount_status(target)
    if not status.limit_hit or status.failed_at != failed_at or not status.mount_free:
        return 'changed'
    try:
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Reserva el intento antes de rearmar systemd, incluso si la app se cierra.
        with marker.open('x', encoding='utf-8') as reservation:
            reservation.write(f'{failed_at}\n')
    except FileExistsError:
        return 'already-attempted'
    except OSError:
        return 'state-error'
    reset = dashboard_command([*SYSTEMCTL, 'reset-failed', target.service])
    if not reset or reset.returncode:
        return 'start-error'
    start = dashboard_command([*SYSTEMCTL, 'start', '--no-block', target.service])
    return 'queued' if start and not start.returncode else 'start-error'


@dataclass(frozen=True)
class DriveQuota:
    reachable: bool | None
    used: int | None = None
    total: int | None = None
    drive_only: bool = False


def query_quota(remote):
    info = dashboard_command(['rclone', 'about', '--json', '--ask-password=false', '--', remote + ':'],
                             timeout=20)
    if not info or info.returncode:
        unsupported = info and "doesn't support about" in info.stderr
        return DriveQuota(None if unsupported else False)
    try:
        data = json.loads(info.stdout)
    except ValueError:
        return DriveQuota(None)
    if not isinstance(data, dict):
        return DriveQuota(None)
    used, other, total, free = (
        value if type(value) is int and 0 <= value < 2**63 else None
        for value in (data.get(key) for key in ('used', 'other', 'total', 'free'))
    )
    if used is not None and other is not None:
        return DriveQuota(True, used + other, total)
    if total and free is not None and free <= total:
        return DriveQuota(True, total - free, total)
    return DriveQuota(True, used, total, used is not None)
