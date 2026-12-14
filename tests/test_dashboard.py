import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from drivebridge import (DriveBridge, DriveQuota, Gio, GLib, Gtk, LEGACY_TARGET, MOUNT_DIR, MountStatus,
                         RECOVERY_DELAY, RECOVERY_STABLE, account_target, query_mount_status, query_quota,
                         request_mount_recovery)
from updates import Release, Version


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        initialized, _ = Gtk.init_check()
        if not initialized:
            raise RuntimeError('Se necesita una sesión GTK de pruebas, por ejemplo xvfb-run.')

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.theme_file = Path(temp) / 'gdrivebridge' / 'theme'
        self.enterContext(patch.object(GLib, 'get_user_config_dir', return_value=temp))
        self.enterContext(patch.object(GLib, 'get_user_runtime_dir', return_value=temp))
        self.settings = Gtk.Settings.get_default()
        old_theme = self.settings.props.gtk_application_prefer_dark_theme
        self.addCleanup(setattr, self.settings.props, 'gtk_application_prefer_dark_theme', old_theme)
        self.settings.props.gtk_application_prefer_dark_theme = False
        with (patch.object(DriveBridge, 'refresh_status'), patch.object(DriveBridge, 'refresh_remotes'),
              patch.object(DriveBridge, 'poll_updates')):
            self.window = DriveBridge()
        self.enterContext(patch.object(self.window, 'run_dashboard_task',
                                       side_effect=lambda task, callback: callback(task())))
        self.enterContext(patch('drivebridge.mount_snapshot', side_effect=self.simulate_mount_snapshot))
        self.quota = self.enterContext(patch('drivebridge.query_quota', return_value=DriveQuota(True)))
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

    def simulate_mount_snapshot(self, names):
        owner = self.window.legacy_owner
        targets = [LEGACY_TARGET, *(account_target(name) for name in names if name != owner)]
        return owner, {target: self.window.mount_statuses.get(target, MountStatus('inactive', 'not-installed', False))
                       for target in targets}

    def show_connections(self, *names):
        result = subprocess.CompletedProcess([], 0, ''.join(name + ':\n' for name in names), '')
        self.window.show_remotes(self.window.remotes_request, result)

    def test_sidebar_opens_all_sections(self):
        expected = ['home', 'accounts', 'mount', 'activity', 'settings']
        self.assertEqual(self.window.pages.get_visible_child_name(), 'home')
        actual = [
            self.window.pages.child_get_property(page, 'name')
            for page in self.window.pages.get_children()
        ]
        self.assertEqual(actual, expected)
        for index, name in enumerate(expected):
            self.window.sidebar.select_row(self.window.sidebar.get_row_at_index(index))
            self.assertEqual(self.window.pages.get_visible_child_name(), name)

    def test_update_shows_banner_and_only_notifies_once(self):
        self.assertEqual(self.window.get_titlebar().get_subtitle(), f'Versión {self.window.local_version}')
        self.assertFalse(self.window.update_banner.get_visible())
        release = Release('v99.0.0', Version.parse('v99.0.0'))
        self.window.notifications = True
        with (patch('drivebridge.available_release', return_value=release) as lookup,
              patch.object(self.window, 'notify_desktop') as notify):
            self.window.update_enabled = False
            self.assertEqual(self.window.poll_updates(), GLib.SOURCE_CONTINUE)
            lookup.assert_not_called()
            self.window.update_button.clicked()
            self.window.update_button.clicked()
            notify.assert_called_once()
        self.assertTrue(self.window.update_banner.get_visible())
        with patch.object(Gtk, 'show_uri_on_window') as open_uri:
            self.window.update_link.clicked()
        self.assertEqual(open_uri.call_args.args[1], release.url)
        self.window.show_update(None)
        self.assertFalse(self.window.update_banner.get_visible())

    def test_dashboard_reconnects_selected_remote(self):
        self.assertFalse(self.window.reconnect_drive.get_sensitive())
        self.show_connections('DriveDePrueba')
        self.assertTrue(self.window.reconnect_drive.get_sensitive())
        self.assertEqual(self.window.home_remote.get_active_text(), 'DriveDePrueba')
        with patch.object(self.window, 'reconnect_existing') as reconnect:
            self.window.reconnect_drive.clicked()
        reconnect.assert_called_once_with()
        self.assertEqual(self.window.name.get_text(), 'DriveDePrueba')
        self.assertEqual(self.window.pages.get_visible_child_name(), 'accounts')

    def test_open_drive_requires_detected_mount(self):
        self.assertFalse(self.window.open_drive.get_sensitive())
        service = subprocess.CompletedProcess([], 0, 'LoadState=loaded\nActiveState=active\n'
                                               'UnitFileState=enabled\nResult=success\n', '')
        mount = subprocess.CompletedProcess([], 0, 'fuse.rclone\n', '')
        with patch('drivebridge.mount_snapshot', side_effect=lambda _: (None, {LEGACY_TARGET: query_mount_status()})):
            with patch('drivebridge.subprocess.run', side_effect=[service, mount]) as run:
                self.window.refresh_status()
            self.assertIn('-M', run.call_args.args[0])
            self.assertTrue(self.window.open_drive.get_sensitive())
            with patch.object(Gtk, 'show_uri_on_window') as open_uri:
                self.window.open_drive.clicked()
            self.assertEqual(open_uri.call_args.args[1], MOUNT_DIR.as_uri())
            with patch('drivebridge.subprocess.run', side_effect=[service, OSError('fallo simulado')]):
                self.window.diagnose_mount()
        self.assertEqual(self.window.pages.get_visible_child_name(), 'activity')
        self.assertFalse(self.window.open_drive.get_sensitive())
        self.assertEqual(self.window.home_status.get_text(), 'Estado desconocido')

    def test_theme_changes_and_saves_preference(self):
        home, settings = self.window.theme_controls
        self.assertEqual(home.get_active_id(), 'system')
        home.set_active_id('dark')
        self.assertEqual(settings.get_active_id(), 'dark')
        self.assertTrue(self.settings.props.gtk_application_prefer_dark_theme)
        self.assertEqual(self.theme_file.read_text(encoding='utf-8'), 'dark\n')
        settings.set_active_id('system')
        self.assertEqual(home.get_active_id(), 'system')
        self.assertFalse(self.settings.props.gtk_application_prefer_dark_theme)
        self.assertEqual(self.theme_file.read_text(encoding='utf-8'), 'system\n')

    def test_storage_tracks_selection_and_ignores_stale_response(self):
        self.quota.side_effect = [DriveQuota(True, 8_400_000_000, 15_000_000_000), DriveQuota(True)]
        self.window.remote.append_text('Personal')
        self.window.remote.append_text('Compartido')
        self.window.remote.set_active(0)
        previous = self.window.quota_request
        self.assertTrue(self.window.quota_bar.get_visible())
        self.assertAlmostEqual(self.window.quota_bar.get_fraction(), 0.56)
        self.assertIn(GLib.format_size(15_000_000_000), self.window.quota_text.get_text())
        self.window.remote.set_active(1)
        self.window.show_quota(previous, DriveQuota(True, 8, 15))
        self.assertFalse(self.window.quota_bar.get_visible())
        self.assertIn('no informa', self.window.quota_text.get_text())
        self.assertEqual([call.args[0] for call in self.quota.call_args_list], ['Personal', 'Compartido'])

    def test_refresh_connections_preserves_selection_and_quota(self):
        self.window.remote.append_text('Personal')
        self.window.remote.set_active(0)
        self.quota.reset_mock()
        result = subprocess.CompletedProcess([], 0, 'Otro:\nPersonal:\n', '')
        with patch('drivebridge.dashboard_command', return_value=result):
            self.window.refresh_remotes()
        self.assertEqual(self.window.remote.get_active_text(), 'Personal')
        self.quota.assert_not_called()
        with patch('drivebridge.dashboard_command', return_value=None):
            self.window.refresh_remotes()
        self.assertEqual(self.window.remote.get_active_text(), 'Personal')

    def test_autostart_for_new_install_is_saved_without_systemctl(self):
        self.window.show_mount_status(MountStatus('inactive', 'not-installed', False))
        with patch('drivebridge.dashboard_command') as command:
            self.window.auto_switch.set_active(False)
        command.assert_not_called()
        self.assertFalse(self.window.auto_preference)
        self.assertEqual((self.window.config_dir / 'autostart').read_text(encoding='utf-8'), 'off\n')
        self.window.remote.append_text('Fixture')
        self.window.remote.set_active(0)
        with patch.object(self.window, 'confirm', return_value=True), patch.object(self.window, 'async_command') as run:
            self.window.install()
        self.assertEqual(run.call_args.args[0][-2:], ['off', 'account'])

    def test_autostart_of_existing_unit_preserves_current_mount(self):
        self.window.show_mount_status(MountStatus('active', 'enabled', True))
        old_mount = self.window.open_drive.get_sensitive()
        after = MountStatus('active', 'disabled', True)
        with patch('drivebridge.dashboard_command', return_value=subprocess.CompletedProcess([], 0)) as command, \
             patch('drivebridge.mount_snapshot', return_value=(None, {LEGACY_TARGET: after})):
            self.window.auto_switch.set_active(False)
        command.assert_called_once_with(['systemctl', '--user', 'disable', 'drivebridge-rclone.service'])
        self.assertFalse(self.window.auto_switch.get_active())
        self.assertEqual(self.window.open_drive.get_sensitive(), old_mount)

    def test_autostart_failure_reloads_actual_state(self):
        before = MountStatus('active', 'enabled', True)
        self.window.show_mount_status(before)
        with patch('drivebridge.dashboard_command', return_value=subprocess.CompletedProcess([], 1)), \
             patch('drivebridge.mount_snapshot', return_value=(None, {LEGACY_TARGET: before})), \
             patch.object(self.window, 'alert') as alert:
            self.window.auto_switch.set_active(False)
        alert.assert_called_once()
        self.assertTrue(self.window.auto_switch.get_active())

    def test_notifies_mount_disconnection_recovery_and_error_once(self):
        with patch.object(self.window, 'notify_desktop') as notify:
            for mounted in (True, False, False, True):
                self.window.show_mount_status(MountStatus('active', 'enabled', mounted))
            for _ in range(2):
                self.window.show_mount_status(MountStatus('failed', 'enabled', False, 'start-limit-hit'))
        self.assertEqual([call.args[0] for call in notify.call_args_list],
                         ['Montaje desconectado', 'Montaje recuperado', 'Límite de arranques alcanzado'])
        self.assertIn('límite de arranques', notify.call_args.args[1])

    def test_waits_before_attempting_recovery_and_does_not_retry_same_failure(self):
        failed_at = 100_000_000
        status = MountStatus('failed', 'enabled', False, 'exit-code', failed_at,
                             mount_free=True, journal_limit=True)
        with patch('drivebridge.time.monotonic', return_value=100 + RECOVERY_DELAY - 1) as clock, \
             patch('drivebridge.request_mount_recovery', return_value='queued') as recovery, \
             patch.object(self.window, 'refresh_status'):
            self.window.show_mount_status(status)
            recovery.assert_not_called()
            clock.return_value += 1
            self.window.show_mount_status(status)
            self.window.show_mount_status(status)
        recovery.assert_called_once_with(failed_at, self.window.recovery_marker_for(LEGACY_TARGET), LEGACY_TARGET)

    def test_recovery_budget_only_rearms_after_stable_mount_or_uninstallation(self):
        marker = self.window.recovery_marker_for(LEGACY_TARGET)
        marker.parent.mkdir()
        marker.write_text('fixture', encoding='utf-8')
        status = MountStatus('active', 'enabled', True, active_since=100_000_000)
        with patch('drivebridge.time.monotonic', return_value=100 + RECOVERY_STABLE - 1) as clock:
            self.window.show_mount_status(status)
            self.assertTrue(marker.exists())
            clock.return_value += 1
            self.window.show_mount_status(status)
            self.assertFalse(marker.exists())
            marker.write_text('fixture', encoding='utf-8')
            self.window.show_mount_status(MountStatus('inactive', 'not-installed', False))
            self.assertFalse(marker.exists())

    def test_notifies_remote_failure_only_if_repeated_and_then_recovery(self):
        self.window.remote.append_text('Fixture')
        self.window.remote.set_active(0)
        request = self.window.quota_request
        with patch.object(self.window, 'notify_desktop') as notify:
            self.window.show_quota(request, DriveQuota(False))
            notify.assert_not_called()
            self.window.show_quota(request, DriveQuota(False))
            self.window.show_quota(request, DriveQuota(False))
            self.window.show_quota(request, DriveQuota(True))
        self.assertEqual([call.args[0] for call in notify.call_args_list],
                         ['Google Drive dejó de responder', 'Acceso a Google Drive recuperado'])

    def test_notifications_use_desktop_bus_and_close_hides(self):
        bus = Mock()
        with patch.object(Gio, 'bus_get') as get_bus, patch.object(Gio, 'bus_get_finish', return_value=bus):
            self.window.notify_desktop('Prueba', 'Mensaje')
            get_bus.assert_not_called()
            self.window.notification_switch.set_active(True)
            self.window.close_window()
            self.assertFalse(self.window.get_visible())
            self.assertFalse(self.window.closed)
            self.window.notify_desktop('Prueba', 'Mensaje', urgent=True)
            get_bus.call_args.args[2](None, None)
        args = bus.call.call_args.args
        self.assertEqual(args[:4], ('org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                                    'org.freedesktop.Notifications', 'Notify'))
        self.assertEqual(args[4].get_type_string(), '(susssasa{sv}i)')
        self.assertEqual(args[4].unpack()[3:5], ('Prueba', 'Mensaje'))
        self.assertEqual(args[4].unpack()[6]['urgency'], 2)
        self.assertEqual((self.window.config_dir / 'notifications').read_text(encoding='utf-8'), 'on\n')
        self.window.exit_application()
        self.assertTrue(self.window.closed)

    def test_switching_accounts_only_exposes_the_selected_mount(self):
        self.window.legacy_owner = 'Anterior'
        self.show_connections('Anterior', 'Otra')
        other = account_target('Otra')
        self.window.show_mount_snapshot(('Anterior', {
            LEGACY_TARGET: MountStatus('active', 'enabled', True),
            other: MountStatus('inactive', 'not-installed', False),
        }))
        self.assertTrue(self.window.open_drive.get_sensitive())
        self.window.home_remote.set_active(1)
        self.assertEqual(self.window.remote.get_active_text(), 'Otra')
        self.assertIn(str(other.cache), self.window.mount_paths.get_text())
        self.assertFalse(self.window.open_drive.get_sensitive())
        self.window.show_mount_status(MountStatus('active', 'disabled', True), other)
        with patch.object(Gtk, 'show_uri_on_window') as open_uri:
            self.window.open_drive.clicked()
        self.assertEqual(open_uri.call_args.args[1], other.path.as_uri())

    def test_autostart_and_removal_target_only_selected_account(self):
        self.show_connections('Primera', 'Segunda')
        self.window.home_remote.set_active(1)
        target = account_target('Segunda')
        self.window.show_mount_status(MountStatus('active', 'enabled', True), target)
        with patch('drivebridge.dashboard_command', return_value=subprocess.CompletedProcess([], 0)) as command:
            self.window.auto_switch.set_active(False)
        command.assert_called_once_with(['systemctl', '--user', 'disable', target.service])
        self.assertTrue(self.window.startup_preference(account_target('Primera')))
        self.assertFalse(self.window.startup_preference(target))
        with patch.object(self.window, 'confirm', return_value=True), patch.object(self.window, 'async_command') as run:
            self.window.uninstall()
        self.assertEqual(run.call_args.args[0][-3:], ['--yes', '--account', 'Segunda'])

    def test_failure_in_unselected_account_uses_its_own_recovery_budget(self):
        self.show_connections('Primera', 'Segunda')
        target = account_target('Segunda')
        first_marker = self.window.recovery_marker_for(account_target('Primera'))
        first_marker.parent.mkdir()
        first_marker.touch()
        status = MountStatus('failed', 'enabled', False, 'start-limit-hit', 1, mount_free=True)
        with patch('drivebridge.time.monotonic', return_value=100), \
             patch('drivebridge.request_mount_recovery', return_value='queued') as recovery, \
             patch.object(self.window, 'refresh_status'), patch.object(self.window, 'notify_desktop') as notify:
            self.window.show_mount_status(status, target)
        recovery.assert_called_once_with(1, self.window.recovery_marker_for(target), target)
        self.assertIn('Segunda', notify.call_args.args[1])
        self.assertEqual(self.window.remote.get_active_text(), 'Primera')


class MountRecoveryTests(unittest.TestCase):
    def test_systemd_can_report_exit_code_even_after_start_limit(self):
        service = subprocess.CompletedProcess([], 0,
            'LoadState=loaded\nActiveState=failed\nUnitFileState=enabled\nResult=exit-code\n'
            'InactiveEnterTimestampMonotonic=120000000\nStartLimitBurst=5\nNRestarts=5\n', '')
        mount = subprocess.CompletedProcess([], 1, '', '')
        for timestamp, expected in [(120_020_000, True), (105_000_000, False)]:
            record = ('{"__MONOTONIC_TIMESTAMP": "%d", "MESSAGE": '
                      '"drivebridge-rclone.service: Start request repeated too quickly."}' % timestamp)
            journal = subprocess.CompletedProcess([], 0, record, '')
            with self.subTest(timestamp=timestamp), patch('drivebridge.dashboard_command',
                    side_effect=[service, mount, journal]) as command:
                status = query_mount_status()
            self.assertEqual(status.limit_hit, expected)
            self.assertTrue(status.mount_free)
            self.assertIn('--boot', command.call_args.args[0])

    def test_recovery_is_reserved_once_even_if_a_new_application_attempts_it(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'private' / 'mount-recovery'
            status = MountStatus('failed', 'enabled', False, 'start-limit-hit', 42, mount_free=True)
            with patch('drivebridge.query_mount_status', return_value=status), \
                 patch('drivebridge.dashboard_command',
                       return_value=subprocess.CompletedProcess([], 0)) as command:
                self.assertEqual(request_mount_recovery(42, marker), 'queued')
                self.assertEqual(request_mount_recovery(42, Path(str(marker))), 'already-attempted')
            self.assertEqual([call.args[0] for call in command.call_args_list], [
                ['systemctl', '--user', 'reset-failed', 'drivebridge-rclone.service'],
                ['systemctl', '--user', 'start', '--no-block', 'drivebridge-rclone.service'],
            ])

    def test_recovery_preserves_existing_mount_and_skips_obsolete_requests(self):
        occupied = MountStatus('failed', 'enabled', False, 'start-limit-hit', 42)
        changed = MountStatus('failed', 'enabled', False, 'start-limit-hit', 84, mount_free=True)
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'mount-recovery'
            for status in (occupied, changed):
                with self.subTest(status=status), patch('drivebridge.query_mount_status', return_value=status), \
                     patch('drivebridge.dashboard_command') as command:
                    self.assertEqual(request_mount_recovery(42, marker), 'changed')
                    command.assert_not_called()
            self.assertFalse(marker.exists())

    def test_systemctl_failure_still_consumes_the_attempt(self):
        status = MountStatus('failed', 'enabled', False, 'start-limit-hit', 42, mount_free=True)
        with tempfile.TemporaryDirectory() as folder, \
             patch('drivebridge.query_mount_status', return_value=status), \
             patch('drivebridge.dashboard_command',
                   return_value=subprocess.CompletedProcess([], 1)) as command:
            marker = Path(folder) / 'mount-recovery'
            self.assertEqual(request_mount_recovery(42, marker), 'start-error')
            self.assertEqual(request_mount_recovery(42, marker), 'already-attempted')
            command.assert_called_once()


class QuotaTests(unittest.TestCase):
    def test_quota_uses_real_total_and_combined_usage(self):
        result = subprocess.CompletedProcess([], 0, '{"total": 150, "used": 70, "other": 14, "free": 66}', '')
        with patch('drivebridge.dashboard_command', return_value=result) as command:
            quota = query_quota('Fixture')
        self.assertEqual(quota, DriveQuota(True, 84, 150))
        command.assert_called_once_with(['rclone', 'about', '--json', '--ask-password=false',
                                         '--', 'Fixture:'], timeout=20)

    def test_incomplete_quotas_and_failures(self):
        cases = [
            ('{}', '', 0, DriveQuota(True)),
            ('{"used": 0, "other": 0}', '', 0, DriveQuota(True, 0)),
            ('{"used": 10, "total": 50}', '', 0, DriveQuota(True, 10, 50, True)),
            ('{"total": 50, "free": 25}', '', 0, DriveQuota(True, 25, 50)),
            ('{"used": false, "total": -1}', '', 0, DriveQuota(True)),
            ('invalid', '', 0, DriveQuota(None)),
            ('', "remote doesn't support about", 1, DriveQuota(None)),
            ('', 'network failure', 1, DriveQuota(False)),
        ]
        for stdout, stderr, code, expected in cases:
            with self.subTest(stdout=stdout, stderr=stderr), patch('drivebridge.dashboard_command',
                    return_value=subprocess.CompletedProcess([], code, stdout, stderr)):
                self.assertEqual(query_quota('Fixture'), expected)
