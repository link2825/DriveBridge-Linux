import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from drivebridge import DriveBridge, GLib, Gtk, MOUNT_DIR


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
        self.enterContext(patch.object(Gtk, 'main_quit'))
        self.settings = Gtk.Settings.get_default()
        old_theme = self.settings.props.gtk_application_prefer_dark_theme
        self.addCleanup(setattr, self.settings.props, 'gtk_application_prefer_dark_theme', old_theme)
        self.settings.props.gtk_application_prefer_dark_theme = False
        with patch.object(DriveBridge, 'refresh_status'), patch.object(DriveBridge, 'refresh_remotes'):
            self.window = DriveBridge()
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
        for name in expected:
            self.window.pages.set_visible_child_name(name)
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
        service = subprocess.CompletedProcess([], 0, 'active\n', '')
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
        self.assertIn('estado desconocido', self.window.home_status.get_text())

    def test_theme_changes_and_saves_preference(self):
        settings = self.window.pages.get_child_by_name('settings').get_child().get_child()
        selector = next(child for child in settings.get_children() if isinstance(child, Gtk.ComboBoxText))
        self.assertEqual(selector.get_active_id(), 'system')
        selector.set_active_id('dark')
        self.assertTrue(self.settings.props.gtk_application_prefer_dark_theme)
        self.assertEqual(self.theme_file.read_text(encoding='utf-8'), 'dark\n')
        selector.set_active_id('system')
        self.assertFalse(self.settings.props.gtk_application_prefer_dark_theme)
        self.assertEqual(self.theme_file.read_text(encoding='utf-8'), 'system\n')
