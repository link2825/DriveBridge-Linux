import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from drivebridge import DriveBridge, DriveQuota, Gio, GLib, Gtk, MOUNT_DIR, MountStatus, query_quota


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
        self.settings = Gtk.Settings.get_default()
        old_theme = self.settings.props.gtk_application_prefer_dark_theme
        self.addCleanup(setattr, self.settings.props, 'gtk_application_prefer_dark_theme', old_theme)
        self.settings.props.gtk_application_prefer_dark_theme = False
        with patch.object(DriveBridge, 'refresh_status'), patch.object(DriveBridge, 'refresh_remotes'):
            self.window = DriveBridge()
        self.enterContext(patch.object(self.window, 'run_dashboard_task',
                                       side_effect=lambda task, callback: callback(task())))
        self.quota = self.enterContext(patch('drivebridge.query_quota', return_value=DriveQuota(True)))
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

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

    def test_dashboard_reconnects_selected_remote(self):
        self.assertFalse(self.window.reconnect_drive.get_sensitive())
        self.window.remote.append_text('DriveDePrueba')
        self.window.remote.set_active(0)
        self.assertTrue(self.window.reconnect_drive.get_sensitive())
        self.assertIn('DriveDePrueba', self.window.home_account.get_text())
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
        self.assertEqual(run.call_args.args[0][-1], 'off')

    def test_autostart_of_existing_unit_preserves_current_mount(self):
        self.window.show_mount_status(MountStatus('active', 'enabled', True))
        old_mount = self.window.open_drive.get_sensitive()
        after = MountStatus('active', 'disabled', True)
        with patch('drivebridge.dashboard_command', return_value=subprocess.CompletedProcess([], 0)) as command, \
             patch('drivebridge.query_mount_status', return_value=after):
            self.window.auto_switch.set_active(False)
        command.assert_called_once_with(['systemctl', '--user', 'disable', 'drivebridge-rclone.service'])
        self.assertFalse(self.window.auto_switch.get_active())
        self.assertEqual(self.window.open_drive.get_sensitive(), old_mount)

    def test_autostart_failure_reloads_actual_state(self):
        before = MountStatus('active', 'enabled', True)
        self.window.show_mount_status(before)
        with patch('drivebridge.dashboard_command', return_value=subprocess.CompletedProcess([], 1)), \
             patch('drivebridge.query_mount_status', return_value=before), patch.object(self.window, 'alert') as alert:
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
                         ['Montaje desconectado', 'Montaje recuperado', 'Error de montaje'])
        self.assertIn('límite de arranques', notify.call_args.args[1])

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
