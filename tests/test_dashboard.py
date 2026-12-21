import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from drivebridge import (APP_NAME, GOOGLE_CLOUD_API_URL, GOOGLE_CLOUD_PERSONAL_URL,
                         DriveBridge, Gio, GLib, Gtk, RECOVERY_DELAY, RECOVERY_STABLE)
from mounts import DriveQuota, LEGACY_TARGET, MOUNT_DIR, MountStatus, account_target, query_mount_status, query_quota, request_mount_recovery
from oauth import OAuthSession, create_drive_remote, drive_access_error, read_desktop_credentials
from updates import Release, Version
from visual_guide import STEPS


class CredentialsTests(unittest.TestCase):
    def test_reports_success_when_rclone_exits_after_closing_pty(self):
        rclone = f'''#!{sys.executable}
import os, sys, time
if sys.argv[1] == "config":
    os.write(1, b"OAuth complete\\n")
    for fd in (0, 1, 2):
        os.close(fd)
    time.sleep(0.25)
'''
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / 'rclone'
            executable.write_text(rclone, encoding='utf-8')
            executable.chmod(0o700)
            with patch.dict(os.environ, {'PATH': folder + os.pathsep + os.environ['PATH']}):
                self.assertIsNone(OAuthSession().run('Fixture', False, False, Mock()))

    def test_manual_oauth_reports_google_consent_and_uses_the_existing_drive_choice(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            browser = root / 'xdg-open'
            stamp = root / 'browser-opened'
            browser.write_text(f'#!/bin/sh\ntouch "{stamp}"\n', encoding='utf-8')
            browser.chmod(0o700)
            rclone = root / 'rclone'
            rclone.write_text(f'''#!{sys.executable}
import subprocess,sys
print("Use auto config?\\ny/n>", end="", flush=True)
assert sys.stdin.readline().strip() == "y"
subprocess.run(["xdg-open", "http://127.0.0.1:53682/auth?state=fixture"], check=True)
print("http://127.0.0.1:53682/auth?state=fixture", flush=True)
print("Got co", end="", flush=True)
print("de", flush=True)
print("Configure this as a Shared Drive?\\ny/n>", end="", flush=True)
assert sys.stdin.readline().strip() == "n"
''', encoding='utf-8')
            rclone.chmod(0o700)
            session = OAuthSession()
            events = []
            def notify(event, value):
                events.append((event, value))
                if event == 'shared-drive':
                    session.send('n')
            with patch.dict(os.environ, {'PATH': folder + os.pathsep + os.environ['PATH']}):
                self.assertIsNone(session.run('Fixture', True, None, notify))
            self.assertFalse(stamp.exists())
            self.assertEqual([event for event, _ in events], ['link', 'consent-received', 'shared-drive'])

    def test_pinpoints_disabled_api_without_returning_raw_oauth_output(self):
        result = subprocess.CompletedProcess([], 1, '', 'SERVICE_DISABLED fixture-output')
        with patch('oauth.dashboard_command', return_value=result):
            self.assertEqual(drive_access_error('Fixture'),
                             'Habilita Google Drive API en el paso 3. Después pulsa Verificar acceso.')

    def test_excludes_web_clients_and_oversized_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'oauth.json'
            path.write_text('{"web": {}}', encoding='utf-8')
            with self.assertRaises(ValueError):
                read_desktop_credentials(path)
            path.write_bytes(b' ' * 65_537)
            with self.assertRaises(ValueError):
                read_desktop_credentials(path)

    @unittest.skipUnless(shutil.which('rclone'), 'Se necesita rclone para probar la configuración.')
    def test_creates_private_remote_without_credentials_in_argv(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'rclone.conf'
            with patch.dict(os.environ, {'RCLONE_CONFIG': str(config)}):
                with patch('oauth.subprocess.Popen', wraps=subprocess.Popen) as popen:
                    self.assertTrue(create_drive_remote('Fixture', 'fixture-client', 'fixture-value', 'drive.readonly'))
                    self.assertNotIn('fixture-value', ' '.join(popen.call_args.args[0]))
                self.assertFalse(create_drive_remote('Fixture', 'another-client', 'another-value', 'drive'))
                result = subprocess.run(['rclone', 'config', 'dump'], capture_output=True, check=True)
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            remote = json.loads(result.stdout)['Fixture']
            self.assertEqual(remote['client_secret'], 'fixture-value')
            self.assertEqual(remote['scope'], 'drive.readonly')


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

    def test_visual_guide_loads_each_illustration_and_preserves_the_current_step(self):
        self.window.open_visual_guide()
        guide = self.window.visual_guide
        self.assertTrue(self.window.guide_panel.get_reveal_child())
        self.assertIs(guide.get_toplevel(), self.window)
        self.assertFalse(guide.previous.get_sensitive())
        self.assertEqual(guide.title_label.get_text(), 'Crea tu cliente Personal')

        for index, step in enumerate(STEPS):
            self.assertEqual(guide.selector.get_active(), index)
            self.assertIn(step.title, guide.title_label.get_text())
            self.assertEqual(guide.instruction.get_text().splitlines(), [
                f'{number}. {instruction}'
                for number, instruction in enumerate(step.instructions, 1)
            ])
            self.assertIsNotNone(guide.picture.get_pixbuf(), step.image)
            guide.next.clicked()

        self.assertFalse(self.window.guide_panel.get_reveal_child())
        self.window.open_visual_guide()
        self.assertIs(self.window.visual_guide, guide)
        self.assertEqual(guide.selector.get_active(), len(STEPS) - 1)
        guide.previous.clicked()
        self.assertEqual(guide.selector.get_active(), len(STEPS) - 2)
        guide.back.clicked()
        self.assertFalse(self.window.guide_panel.get_reveal_child())

    def test_accounts_has_the_only_guide_button_beside_the_connection_heading(self):
        def guide_buttons(widget):
            if isinstance(widget, Gtk.Button) and widget.get_label() == 'Guía visual':
                return [widget]
            if isinstance(widget, Gtk.Container):
                return [button for child in widget.get_children() for button in guide_buttons(child)]
            return []

        self.show_connections()
        self.assertEqual(guide_buttons(self.window.pages.get_child_by_name('home')), [])
        self.assertEqual(guide_buttons(self.window.get_titlebar()), [])
        self.window.pages.set_visible_child_name('accounts')
        guide, = guide_buttons(self.window.pages.get_child_by_name('accounts'))
        title, _guide = guide.get_parent().get_children()
        self.assertEqual(title.get_text(), 'Conectar una cuenta')
        self.assertTrue(guide.get_style_context().has_class('drivebridge-guide-action'))
        with patch('drivebridge.webbrowser.open') as browser:
            guide.clicked()
            self.assertTrue(self.window.guide_panel.get_reveal_child())
            self.assertEqual(self.window.visual_guide.selector.get_active(), 0)
            browser.assert_not_called()

    def test_guide_starts_at_personal_and_only_launches_google_on_click(self):
        with patch('drivebridge.webbrowser.open', return_value=True) as browser:
            self.window.open_visual_guide()
            guide = self.window.visual_guide
            self.assertEqual(guide.action.get_label(), 'Abrir modo Personal')
            browser.assert_not_called()
            guide.action.clicked()
            browser.assert_called_once_with(GOOGLE_CLOUD_PERSONAL_URL)
            self.assertEqual(guide.selector.get_active(), 0)
        with (patch('drivebridge.webbrowser.open', return_value=False) as browser,
              patch.object(self.window, 'alert') as alert):
            guide.action.clicked()
            browser.assert_called_once_with(GOOGLE_CLOUD_PERSONAL_URL)
            self.assertIn(GOOGLE_CLOUD_PERSONAL_URL, alert.call_args.args[0])
            self.assertEqual(guide.selector.get_active(), 0)

    def test_guide_stays_open_in_accounts_and_mount(self):
        self.window.open_visual_guide()
        guide = self.window.visual_guide
        for step_id, section in (('09-autorizar', 'accounts'), ('12-montar', 'mount')):
            index = next(i for i, step in enumerate(STEPS) if step.image == step_id)
            guide.selector.set_active(index)
            guide.action.clicked()
            self.assertTrue(self.window.guide_panel.get_reveal_child())
            self.assertEqual(self.window.pages.get_visible_child_name(), section)
            self.assertEqual(guide.selector.get_active(), index)
            self.assertFalse(self.window.guide_resume.get_visible())
        guide.back.clicked()
        self.assertTrue(self.window.guide_resume.get_visible())
        self.assertEqual(self.window.pages.get_visible_child_name(), 'mount')
        self.window.guide_resume.get_children()[-1].clicked()
        self.assertTrue(self.window.guide_panel.get_reveal_child())
        guide.selector.set_active(len(STEPS) - 1)
        guide.next.clicked()
        self.assertFalse(self.window.guide_panel.get_reveal_child())
        self.assertFalse(self.window.guide_resume.get_visible())
        self.assertEqual(self.window.accounts_guide.get_label(), 'Guía visual')

    def test_existing_drive_choice_uses_spanish_buttons_and_updates_status(self):
        window = self.window
        window.open_visual_guide()
        window.follow_guide_authorization('10-permisos')  # Browsing other steps is not interrupted.
        guide = window.visual_guide
        consent_index = next(i for i, step in enumerate(STEPS) if step.image == '10-permisos')
        guide.selector.set_active(consent_index)
        for response, value in ((Gtk.ResponseType.YES, 'n'), (Gtk.ResponseType.NO, 'y')):
            with self.subTest(response=response):
                window.oauth_session = Mock()
                window.oauth_session.cancelled.is_set.return_value = False
                window.busy = True
                window.offer_link('http://127.0.0.1:53682/auth?state=fixture')

                def choose(dialog):
                    self.assertIsNone(window.latest_url)
                    self.assertFalse(window.open_btn.get_visible())
                    self.assertIn('Permiso de Google recibido', window.credential_status.get_text())
                    self.assertEqual(guide.selector.get_active(), consent_index + 1)
                    self.assertEqual(dialog.get_widget_for_response(Gtk.ResponseType.YES).get_label(),
                                     'Mi unidad personal')
                    return response

                with patch.object(Gtk.MessageDialog, 'run', choose):
                    window.present_drive_type_question()
                window.oauth_session.send.assert_called_once_with(value)

        window.show_auth_result('Fixture', None)
        window.finish()
        self.assertIn('Cuenta autorizada', window.credential_status.get_text())
        self.assertEqual(guide.selector.get_active(), consent_index + 2)
        self.assertFalse(window.cancel_oauth_button.get_visible())

    def test_guide_import_and_project_specific_api(self):
        self.window.open_visual_guide()
        guide = self.window.visual_guide
        import_index = next(i for i, step in enumerate(STEPS) if step.image == '06-importar')
        guide.selector.set_active(import_index)
        with patch.object(self.window, 'import_desktop_credentials', return_value=True) as importer:
            guide.action.clicked()
            importer.assert_called_once_with()
            self.assertEqual(guide.selector.get_active(), import_index + 1)
            self.assertTrue(self.window.guide_panel.get_reveal_child())
        with (patch('drivebridge.webbrowser.open', return_value=True) as browser,
              patch.object(self.window, 'alert') as alert):
            guide.action.clicked()
            alert.assert_called_once()
            browser.assert_not_called()
            self.window.oauth_project = 'fixture-project'
            guide.action.clicked()
            browser.assert_called_once_with(GOOGLE_CLOUD_API_URL + '?project=fixture-project')
            self.assertEqual(guide.selector.get_active(), import_index + 2)

    def test_name_and_import_desktop_oauth_json_from_accounts(self):
        self.assertEqual(APP_NAME, 'GDrive Linux')
        self.assertEqual(self.window.get_titlebar().get_title(), APP_NAME)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'oauth.json'
            path.write_text(json.dumps({'installed': {
                'client_id': 'fixture.apps.googleusercontent.com', 'client_secret': 'fixture-value',
                'project_id': 'fixture-drive',
            }}), encoding='utf-8')
            dialog = Mock()
            dialog.run.return_value = Gtk.ResponseType.ACCEPT
            dialog.get_filename.return_value = str(path)
            with patch.object(Gtk.FileChooserNative, 'new', return_value=dialog):
                self.window.import_desktop_credentials()
        self.assertEqual(self.window.client_id.get_text(), 'fixture.apps.googleusercontent.com')
        self.assertEqual(self.window.client_secret.get_text(), 'fixture-value')
        self.assertFalse(self.window.client_secret.get_visibility())
        self.assertIn('Credenciales cargadas', self.window.credential_status.get_text())
        with patch('drivebridge.webbrowser.open') as open_url:
            self.window.open_drive_api()
            open_url.assert_called_once_with(GOOGLE_CLOUD_API_URL + '?project=fixture-drive')
            open_url.reset_mock()
            self.window.client_id.set_text('otro.apps.googleusercontent.com')
            self.window.open_drive_api()
            open_url.assert_called_once_with(GOOGLE_CLOUD_API_URL)

    def test_empty_dashboard_guides_to_accounts_and_mount_selects_authorized_remote(self):
        self.show_connections()
        self.assertTrue(self.window.home_setup.get_visible())
        self.assertFalse(self.window.home_account_card.get_visible())
        self.show_connections('Anterior', 'Nueva')
        self.assertFalse(self.window.home_setup.get_visible())
        self.assertTrue(self.window.home_account_card.get_visible())
        with patch.object(self.window, 'refresh_remotes'):
            self.window.show_auth_result('Nueva', None)
        self.assertTrue(self.window.continue_mount_button.get_visible())
        self.window.continue_to_mount()
        self.assertEqual(self.window.pages.get_visible_child_name(), 'mount')
        self.assertEqual(self.window.remote.get_active_text(), 'Nueva')

    def test_update_shows_banner_and_only_notifies_once(self):
        self.assertEqual(self.window.get_titlebar().get_subtitle(), f'Versión {self.window.local_version}')
        self.assertFalse(self.window.update_banner.get_visible())
        self.assertFalse(self.window.update_link.get_visible())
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
        self.assertTrue(self.window.update_link.get_visible())
        with patch.object(Gtk, 'show_uri_on_window') as open_uri:
            self.window.update_link.clicked()
        self.assertEqual(open_uri.call_args.args[1], release.url)
        self.window.show_update(None)
        self.assertFalse(self.window.update_banner.get_visible())
        self.assertFalse(self.window.update_link.get_visible())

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

    def test_connection_snapshots_gtk_settings_before_background_lookup(self):
        window = self.window
        window.name.set_text('Fixture')
        window.client_id.set_text('fixture-client')
        window.client_secret.set_text('fixture-secret')
        window.auth_mode.set_active_id('manual')
        window.shared_drive.set_active(True)
        self.assertEqual(window.drive_type.get_active_id(), 'shared')
        with (patch.object(window, 'run_dashboard_task') as work,
              patch('drivebridge.dashboard_command') as cli,
              patch('drivebridge.create_drive_remote', return_value=True),
              patch('drivebridge.OAuthSession.run', return_value=None) as oauth,
              patch('drivebridge.drive_access_error', return_value=None)):
            window.create_connection()
            cli.assert_not_called()
            window.shared_drive.set_active(False)
            window.auth_mode.set_active_id('browser')
            _, read_done = work.call_args.args
            read_done(subprocess.CompletedProcess([], 0, '', ''))
            authorize, done = work.call_args.args
            done(authorize())
        self.assertEqual(oauth.call_args.args[:3], ('Fixture', True, True))

    def test_open_drive_requires_detected_mount(self):
        self.assertFalse(self.window.open_drive.get_sensitive())
        service = subprocess.CompletedProcess([], 0, 'LoadState=loaded\nActiveState=active\n'
                                               'UnitFileState=enabled\nResult=success\n', '')
        mount = subprocess.CompletedProcess([], 0, 'fuse.rclone\n', '')
        with patch('drivebridge.mount_snapshot', side_effect=lambda _: (None, {LEGACY_TARGET: query_mount_status()})):
            with patch('oauth.subprocess.run', side_effect=[service, mount]) as run:
                self.window.refresh_status()
            self.assertIn('-M', run.call_args.args[0])
            self.assertTrue(self.window.open_drive.get_sensitive())
            self.assertTrue(self.window.open_mount_button.get_visible())
            self.assertEqual(self.window.mount_state.get_text(), 'Montado')
            self.assertEqual(self.window.install_mount_button.get_label(), 'Actualizar montaje')
            with patch.object(Gtk, 'show_uri_on_window') as open_uri:
                self.window.open_drive.clicked()
            self.assertEqual(open_uri.call_args.args[1], MOUNT_DIR.as_uri())
            with patch('oauth.subprocess.run', side_effect=[service, OSError('fallo simulado')]):
                self.window.diagnose_mount()
        self.assertEqual(self.window.pages.get_visible_child_name(), 'activity')
        self.assertFalse(self.window.open_drive.get_sensitive())
        self.assertFalse(self.window.open_mount_button.get_visible())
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
            with self.subTest(timestamp=timestamp), patch('mounts.dashboard_command',
                    side_effect=[service, mount, journal]) as command:
                status = query_mount_status()
            self.assertEqual(status.limit_hit, expected)
            self.assertTrue(status.mount_free)
            self.assertIn('--boot', command.call_args.args[0])

    def test_recovery_is_reserved_once_even_if_a_new_application_attempts_it(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'private' / 'mount-recovery'
            status = MountStatus('failed', 'enabled', False, 'start-limit-hit', 42, mount_free=True)
            with patch('mounts.query_mount_status', return_value=status), \
                 patch('mounts.dashboard_command',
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
                with self.subTest(status=status), patch('mounts.query_mount_status', return_value=status), \
                     patch('mounts.dashboard_command') as command:
                    self.assertEqual(request_mount_recovery(42, marker), 'changed')
                    command.assert_not_called()
            self.assertFalse(marker.exists())

    def test_systemctl_failure_still_consumes_the_attempt(self):
        status = MountStatus('failed', 'enabled', False, 'start-limit-hit', 42, mount_free=True)
        with tempfile.TemporaryDirectory() as folder, \
             patch('mounts.query_mount_status', return_value=status), \
             patch('mounts.dashboard_command',
                   return_value=subprocess.CompletedProcess([], 1)) as command:
            marker = Path(folder) / 'mount-recovery'
            self.assertEqual(request_mount_recovery(42, marker), 'start-error')
            self.assertEqual(request_mount_recovery(42, marker), 'already-attempted')
            command.assert_called_once()


class QuotaTests(unittest.TestCase):
    def test_quota_uses_real_total_and_combined_usage(self):
        result = subprocess.CompletedProcess([], 0, '{"total": 150, "used": 70, "other": 14, "free": 66}', '')
        with patch('mounts.dashboard_command', return_value=result) as command:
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
            with self.subTest(stdout=stdout, stderr=stderr), patch('mounts.dashboard_command',
                    return_value=subprocess.CompletedProcess([], code, stdout, stderr)):
                self.assertEqual(query_quota('Fixture'), expected)
