import os
import subprocess
import tempfile
import unittest
from pathlib import Path


INSTALLER = Path(__file__).resolve().parents[1] / 'scripts' / 'install.sh'


@unittest.skipIf(os.geteuid() == 0, 'El instalador debe ejecutarse como usuario no root.')
class InstallerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = root / 'home'
        self.home.mkdir()
        self.config = self.home / 'config %personal.conf'
        self.config.touch()
        self.calls = root / 'calls'
        self.unit = self.home / '.config/systemd/user/drivebridge-rclone.service'
        mocks = root / 'bin %portable'
        mocks.mkdir()
        self.rclone = mocks / 'rclone'
        stubs = {
            'rclone': '''
                if [[ $* == 'config paths --ask-password=false' ]]; then
                    printf 'Config file: %s\n' "$TEST_CONFIG"
                    exit 0
                fi
                if [[ $1 == --config ]]; then
                    [[ $2 == "$TEST_CONFIG" && $3 == --ask-password=false ]] || exit 97
                    shift 3
                fi
                case "$*" in
                    version) printf '%s\n' 'rclone fixture' ;;
                    listremotes) printf '%s\n' Fixture: Cuenta-A: Cuenta-B: ;;
                    'lsf --max-depth 1 -- Fixture:'|'lsf --max-depth 1 -- Cuenta-A:'|\
                    'lsf --max-depth 1 -- Cuenta-B:') exit 0 ;;
                    *) exit 98 ;;
                esac
            ''',
            'journalctl': '''
                printf '%s\n' 'fixture-refresh-secret invalid_grant' 'filename-private.txt'
            ''',
            'mountpoint': '''
                case "$2" in
                    "$HOME/GoogleDrive") test -f "$HOME/fake-mounted" ;;
                    "$HOME/GoogleDrives/"*) test -f "$HOME/fake-${2##*/}" ;;
                    *) exit 98 ;;
                esac
            ''',
            'systemctl': '''
                printf '%s\n' "$*" >> "$TEST_CALLS"
                unit=${@: -1}
                remote=${unit#drivebridge-rclone-}
                case "$*" in
                    '--user is-active --quiet rclone-gdrive.service'|\
                    '--user is-active --quiet drivebridge-rclone.service')
                        test -f "$HOME/fake-mounted" && exit 0
                        exit 3 ;;
                    '--user is-active --quiet drivebridge-rclone-'*)
                        test -f "$HOME/fake-${remote%.service}" && exit 0
                        exit 3 ;;
                    '--user show --property=ExecStart --value drivebridge-rclone.service')
                        if [[ -n ${TEST_LEGACY_REMOTE:-} ]]; then
                            printf 'argv[]=/usr/bin/rclone mount %s: /home/fixture/GoogleDrive\n' "$TEST_LEGACY_REMOTE"
                        fi ;;
                    '--user show --property=ExecStart --value rclone-gdrive.service') exit 0 ;;
                    '--user daemon-reload'|'--user disable drivebridge-rclone'*) exit 0 ;;
                    '--user enable --now drivebridge-rclone.service'|\
                    '--user start drivebridge-rclone.service') touch "$HOME/fake-mounted" ;;
                    '--user enable --now drivebridge-rclone-'*|'--user start drivebridge-rclone-'*)
                        touch "$HOME/fake-${remote%.service}" ;;
                    '--user disable --now drivebridge-rclone-'*)
                        rm -f -- "$HOME/fake-${remote%.service}" ;;
                    *) exit 98 ;;
                esac
            ''',
        }
        for name, body in stubs.items():
            stub = mocks / name
            stub.write_text('#!/bin/bash\n' + body, encoding='utf-8')
            stub.chmod(0o700)
        self.environment = {'HOME': str(self.home), 'PATH': f'{mocks}:/usr/bin:/bin',
                            'TEST_CALLS': str(self.calls), 'TEST_CONFIG': str(self.config)}

    def install(self, *arguments, remote='Fixture'):
        return subprocess.run(['/bin/bash', str(INSTALLER), remote, 'writes', '2G', *arguments],
                              env=self.environment, capture_output=True, text=True, timeout=10)

    def test_default_preserves_automatic_mount_and_start_limits(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('--user enable --now drivebridge-rclone.service',
                      self.calls.read_text(encoding='utf-8'))
        unit = self.unit.read_text(encoding='utf-8')
        escaped_rclone = str(self.rclone).replace('%', '%%')
        self.assertIn(f'ExecStart=":{escaped_rclone}" mount Fixture:', unit)
        self.assertIn(f'"--config={str(self.config).replace("%", "%%")}" --ask-password=false', unit)
        self.assertIn('StartLimitIntervalSec=300\nStartLimitBurst=5\n', unit)
        self.assertIn('RestartSec=10\n', unit)

    def test_manual_mount_starts_once_without_enabling_login(self):
        result = self.install('off')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text(encoding='utf-8').splitlines()
        self.assertEqual(calls[-2:], ['--user disable drivebridge-rclone.service',
                                      '--user start drivebridge-rclone.service'])
        self.assertFalse(any('enable' in call for call in calls))

    def test_reinstall_preserves_mounted_service(self):
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text('existing fixture service\n', encoding='utf-8')
        (self.home / 'fake-mounted').touch()
        result = self.install('off')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ya está montada', result.stdout)
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.unit.read_text(encoding='utf-8'), 'existing fixture service\n')

    def test_invalid_autostart_performs_no_service_operations(self):
        result = self.install('invalid')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Parámetros inválidos', result.stdout)
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.unit.exists())

    def test_unattended_uninstall_refuses_when_confirmation_is_missing(self):
        result = subprocess.run(['/bin/bash', str(INSTALLER.with_name('uninstall.sh'))],
                                input='', env=self.environment, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('requiere confirmación', result.stdout)
        self.assertFalse(self.calls.exists())

    def test_diagnosis_reports_known_categories_without_raw_journal(self):
        result = subprocess.run(['/bin/bash', str(INSTALLER.with_name('diagnose.sh'))],
                                env=self.environment, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Google rechazó el permiso guardado', result.stdout)
        self.assertNotIn('fixture-refresh-secret', result.stdout + result.stderr)
        self.assertNotIn('filename-private.txt', result.stdout + result.stderr)

    def test_two_accounts_mount_independently_with_distinct_caches_and_startup(self):
        self.assertEqual(self.install().returncode, 0)
        legacy_content = self.unit.read_text(encoding='utf-8')
        for remote, mode in (('Cuenta-A', 'on'), ('Cuenta-B', 'off')):
            installed = self.install(mode, 'account', remote=remote)
            self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
            unit = self.unit.with_name(f'drivebridge-rclone-{remote}.service').read_text(encoding='utf-8')
            self.assertIn(f'{remote}: "%h/GoogleDrives/{remote}"', unit)
            self.assertIn(f'"--cache-dir=%h/.cache/gdrivebridge/{remote}"', unit)
            self.assertTrue((self.home / f'fake-{remote}').exists())
        self.assertEqual(self.unit.read_text(encoding='utf-8'), legacy_content)
        calls = self.calls.read_text(encoding='utf-8').splitlines()
        self.assertIn('--user enable --now drivebridge-rclone-Cuenta-A.service', calls)
        self.assertIn('--user start drivebridge-rclone-Cuenta-B.service', calls)
        self.assertNotIn('--user enable --now drivebridge-rclone-Cuenta-B.service', calls)
        bookmarks = self.home / '.config/gtk-3.0/bookmarks'
        removed_uri = (self.home / 'GoogleDrives/Cuenta-A').as_uri()
        other_uri = (self.home / 'GoogleDrives/Cuenta-B').as_uri()
        removed_bookmark = f'{removed_uri} Google Drive (Cuenta-A)'
        user_bookmark = 'smb://fixture/data Archivos compartidos'
        self.assertIn(removed_bookmark, bookmarks.read_text(encoding='utf-8').splitlines())
        with bookmarks.open('a', encoding='utf-8') as file:
            file.write(user_bookmark + '\n')
        result = subprocess.run(['/bin/bash', str(INSTALLER.with_name('uninstall.sh')),
                                 '--yes', '--account', 'Cuenta-A'], env=self.environment,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.home / 'fake-Cuenta-A').exists())
        self.assertTrue((self.home / 'fake-Cuenta-B').exists())
        self.assertTrue((self.home / 'fake-mounted').exists())
        self.assertTrue((self.home / '.cache/gdrivebridge/Cuenta-A').is_dir())
        lines = bookmarks.read_text(encoding='utf-8').splitlines()
        self.assertNotIn(removed_bookmark, lines)
        self.assertIn(f'{other_uri} Google Drive (Cuenta-B)', lines)
        self.assertIn(user_bookmark, lines)

    def test_does_not_duplicate_a_remote_already_configured_in_the_legacy_unit(self):
        self.environment['TEST_LEGACY_REMOTE'] = 'Cuenta-A'
        result = self.install('on', 'account', remote='Cuenta-A')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('montaje legado', result.stdout)
        self.assertFalse((self.home / 'GoogleDrives').exists())
