#!/usr/bin/env python3
"""GDrive Linux — GTK3 desktop integration for Google Drive."""
from __future__ import annotations

import http.client
import os
import re
import tempfile
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path

from mounts import LEGACY_TARGET, SYSTEMCTL, account_target, mount_snapshot, query_quota, request_mount_recovery
from oauth import OAuthSession, create_drive_remote, dashboard_command, drive_access_error, read_desktop_credentials
from updates import CHECK_INTERVAL, ReleaseCheckError, Version, available_release, installed_version
from visual_guide import VisualGuide

GOOGLE_CLOUD_PROJECT_URL = 'https://console.cloud.google.com/projectcreate'
GOOGLE_CLOUD_PERSONAL_URL = 'https://console.cloud.google.com/auth/overview/personal'
GOOGLE_CLOUD_CREDENTIALS_URL = 'https://console.cloud.google.com/apis/credentials'
GOOGLE_CLOUD_API_URL = 'https://console.cloud.google.com/apis/library/drive.googleapis.com'
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf, Gio, GLib, Gtk

ROOT = Path(__file__).resolve().parent
APP_LOGO = ROOT / 'assets' / 'gdrivebridge-linux.png'
if not APP_LOGO.is_file():
    APP_LOGO = Path('/usr/share/gdrivebridge-linux/gdrivebridge-linux.png')
APP_NAME = 'GDrive Linux'
APP_ID = 'io.github.link2825.GdriveBridgeLinux'
ACCOUNT_NAME = re.compile(r'[A-Za-z0-9_-]{1,200}')
THEMES = {'system': 'Automático', 'light': 'Claro', 'dark': 'Oscuro'}
QUOTA_INTERVAL = 120
RECOVERY_DELAY = 60
RECOVERY_STABLE = 300
SIDEBAR_ICONS = {
    'home': 'go-home-symbolic', 'accounts': 'system-users-symbolic',
    'mount': 'drive-harddisk-symbolic', 'activity': 'utilities-system-monitor-symbolic',
    'settings': 'emblem-system-symbolic',
}

DASHBOARD_CSS = b'''
@define-color gdrivebridge_accent #1867dc;
.drivebridge-sidebar {
    background-color: mix(@theme_bg_color, @gdrivebridge_accent, 0.11);
    padding: 12px 10px;
}
.drivebridge-sidebar row { border-radius: 8px; }
.drivebridge-sidebar row:selected {
    background-color: mix(@theme_bg_color, @gdrivebridge_accent, 0.28);
    color: @theme_fg_color;
}
.drivebridge-card {
    background-color: @theme_base_color;
    border: 1px solid alpha(@theme_fg_color, 0.2);
    border-radius: 12px;
}
.drivebridge-card > border { border: none; }
.drivebridge-state {
    border-radius: 12px;
    padding: 3px 9px;
    background-color: alpha(@theme_fg_color, 0.08);
}
.drivebridge-state.drivebridge-ready { background-color: alpha(#2eaa62, 0.29); }
.drivebridge-state.drivebridge-warning { background-color: alpha(#d99a28, 0.28); }
.drivebridge-capacity trough, .drivebridge-capacity progress {
    min-height: 9px;
    border-radius: 6px;
}
progressbar.drivebridge-capacity progress, switch.drivebridge-toggle:checked {
    background-image: none;
    background-color: @gdrivebridge_accent;
    border-color: @gdrivebridge_accent;
}
button.drivebridge-primary.suggested-action {
    background-image: none;
    background-color: @gdrivebridge_accent;
    border-color: @gdrivebridge_accent;
    color: white;
}
button.drivebridge-primary.suggested-action:hover {
    background-color: shade(@gdrivebridge_accent, 0.92);
}
button.drivebridge-primary.suggested-action:disabled {
    background-color: alpha(@gdrivebridge_accent, 0.28);
    border-color: transparent;
    color: @theme_fg_color;
}
button.drivebridge-guide-action {
    background-image: none;
    background-color: #08735e;
    border-color: #08735e;
    color: white;
}
button.drivebridge-guide-action:hover {
    background-color: #075f4e;
    border-color: #075f4e;
}
button.drivebridge-guide-action:active {
    background-color: #064d40;
    border-color: #064d40;
}
button.drivebridge-account-action {
    min-height: 32px;
    padding: 2px 14px;
    border-radius: 8px;
}
.drivebridge-account-icon {
    color: @gdrivebridge_accent;
    background-color: alpha(@gdrivebridge_accent, 0.13);
    border-radius: 10px;
    padding: 8px;
}
'''


@dataclass
class MountHistory:
    mounted: bool | None = None
    failed: bool = False
    limited: bool = False
    had_mount: bool = False
    attempted_failure: int = 0


class DriveBridge(Gtk.ApplicationWindow):
    def __init__(self, application=None):
        super().__init__(title=APP_NAME, application=application)
        self.set_default_size(1000, 660)
        self.connect('delete-event', self.close_window)
        self.connect('destroy', self.stop_monitoring)
        self.latest_url = None
        self.busy = False
        self.awaiting_prompt = False
        self.oauth_session = None
        self.config_dir = Path(GLib.get_user_config_dir()) / 'gdrivebridge'
        self.notifications = self.read_preference('notifications', 'off') == 'on'
        self.local_version = installed_version(ROOT)
        self.current_version = Version.parse(self.local_version)
        self.update_enabled = self.read_preference('check-updates', 'on') == 'on'
        self.available_update = None
        self.update_notified = None
        self.update_source = 0
        self.auto_preference = self.read_preference('autostart', 'on') != 'off'
        self.mount_status = None
        self.mount_statuses = {}
        self.mount_histories = {}
        self.legacy_owner = None
        self.remote_names = []
        self.startup_busy = False
        self.mount_actions = set()
        self.recoveries = set()
        self.recovery_dir = Path(GLib.get_user_runtime_dir()) / 'gdrivebridge'
        self.status_busy = False
        self.status_refresh_pending = False
        self.log_next_status = False
        self.monitor_source = 0
        self.closed = False
        self.quota_request = 0
        self.remotes_request = 0
        self.quota_pending = False
        self.last_quota_check = 0
        self.remote_reachable = None
        self.remote_failures = 0
        self.notification_error_logged = False
        self.theme_controls = []
        self.visual_guide = None
        self.accounts_guide = None
        self.gtk_settings = self.get_settings()
        self.system_prefers_dark = self.gtk_settings.props.gtk_application_prefer_dark_theme
        self.ui()
        self.refresh_remotes()
        self.refresh_status()
        self.monitor_source = GLib.timeout_add_seconds(15, self.poll_dashboard)
        self.poll_updates()
        self.update_source = GLib.timeout_add_seconds(CHECK_INTERVAL, self.poll_updates)

    def ui(self):
        header = Gtk.HeaderBar(title=APP_NAME, show_close_button=True)
        header.set_has_subtitle(bool(self.local_version))
        if self.local_version:
            header.set_subtitle(f'Versión {self.local_version}')
        self.set_titlebar(header)
        try:
            icon = Gtk.Image.new_from_pixbuf(
                GdkPixbuf.Pixbuf.new_from_file_at_scale(str(APP_LOGO), 28, 28, True))
            self.set_icon_from_file(str(APP_LOGO))
        except GLib.Error:
            icon = Gtk.Image.new_from_icon_name('folder-remote-symbolic', Gtk.IconSize.BUTTON)
        header.pack_start(icon)
        menu_button = Gtk.MenuButton()
        menu_button.set_image(Gtk.Image.new_from_icon_name('open-menu-symbolic', Gtk.IconSize.BUTTON))
        menu_button.set_tooltip_text(f'Menú de {APP_NAME}')
        menu_button.get_accessible().set_name(f'Menú de {APP_NAME}')
        menu = Gtk.Menu()
        exit_item = Gtk.MenuItem(label='Salir')
        exit_item.connect('activate', self.exit_application)
        menu.append(exit_item)
        menu.show_all()
        menu_button.set_popup(menu)
        header.pack_end(menu_button)

        application_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(application_view)
        self.guide_panel = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.NONE)
        application_view.pack_start(self.guide_panel, False, False, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.guide_resume = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, border_width=10,
                                    no_show_all=True)
        application_view.pack_start(self.guide_resume, False, False, 0)
        self.guide_resume_text = Gtk.Label(xalign=0, wrap=True)
        self.guide_resume.pack_start(self.guide_resume_text, True, True, 0)
        resume_button = self.button(self.guide_resume, 'Volver a la guía', self.open_visual_guide)
        resume_button.get_style_context().add_class('suggested-action')
        self.guide_resume_text.show()
        resume_button.show()
        application_view.pack_start(box, True, True, 0)
        self.pages = Gtk.Stack()
        self.pages.set_homogeneous(False)
        self.sidebar = Gtk.ListBox()
        self.sidebar.set_size_request(156, -1)
        self.sidebar.get_style_context().add_class('drivebridge-sidebar')
        self.sidebar.get_accessible().set_name('Navegación principal')
        self.sidebar.connect('row-selected', self.select_page)
        self.pages.connect('notify::visible-child-name', self.select_sidebar_row)
        box.pack_start(self.sidebar, False, False, 0)
        box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        box.pack_start(self.pages, True, True, 0)
        self.build_home()
        self.build_connect()
        self.build_mount()
        self.build_logs()
        self.build_settings()
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))
        self.css = Gtk.CssProvider()
        self.css.load_from_data(DASHBOARD_CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), self.css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def open_visual_guide(self, *_):
        if self.visual_guide is None:
            actions = {
                '04-personal': ('Abrir modo Personal', self.open_google_personal),
                '06-importar': ('Elegir archivo JSON', self.import_guide_credentials),
                '07-abrir-api': ('Abrir Google Drive API', lambda: self.open_guide_api(advance=True)),
                '08-habilitar-api': ('Abrir Google Drive API', self.open_guide_api),
                '09-autorizar': ('Ir a Cuentas', self.show_guide_accounts),
                '10-permisos': ('Ir a Cuentas', self.show_guide_accounts),
                '15-tipo-unidad': ('Ir a Cuentas', self.show_guide_accounts),
                '11-cuenta': ('Ir a Cuentas', self.show_guide_accounts),
                '12-montar': ('Ir a Montaje', lambda: self.pages.set_visible_child_name('mount')),
                '13-archivo': ('Ir a Montaje', lambda: self.pages.set_visible_child_name('mount')),
                '14-arranque': ('Ir a Inicio', lambda: self.pages.set_visible_child_name('home')),
            }
            self.visual_guide = VisualGuide(actions, self.leave_visual_guide, self.finish_visual_guide)
            self.guide_panel.add(self.visual_guide)
            self.visual_guide.show_all()
        self.guide_panel.set_reveal_child(True)
        self.update_guide_resume()

    def leave_visual_guide(self):
        self.guide_panel.set_reveal_child(False)
        self.guide_resume_text.set_text('Guía visual · ' + self.visual_guide.selector.get_active_text())
        self.update_guide_resume()

    def update_guide_resume(self):
        pending = bool(self.guide_resume_text.get_text()) and not self.guide_panel.get_reveal_child()
        section = self.pages.get_visible_child_name()
        self.guide_resume.set_visible(pending and section not in ('home', 'accounts'))
        if self.accounts_guide is not None:
            self.accounts_guide.set_visible(not self.guide_panel.get_reveal_child())
            label = 'Volver a la guía' if pending else 'Guía visual'
            if self.accounts_guide.get_label() != label:
                self.accounts_guide.set_label(label)
            self.accounts_guide.set_tooltip_text(self.guide_resume_text.get_text() if pending else None)

    def finish_visual_guide(self):
        self.leave_visual_guide()
        self.guide_resume_text.set_text('')
        self.update_guide_resume()

    def show_guide_accounts(self):
        self.pages.set_visible_child_name('accounts')
        self.name.grab_focus()

    def follow_guide_authorization(self, image):
        if self.guide_panel.get_reveal_child():
            self.visual_guide.follow_authorization(image)

    def import_guide_credentials(self):
        if self.import_desktop_credentials():
            self.visual_guide.move(1)

    def open_guide_api(self, advance=False):
        if not self.oauth_project:
            self.alert('Primero importa el JSON para abrir la API en el proyecto correcto.')
            return
        if self.open_drive_api() and advance:
            self.visual_guide.move(1)

    def select_page(self, _sidebar, row):
        if row and self.pages.get_visible_child_name() != row.get_name():
            self.pages.set_visible_child_name(row.get_name())

    def select_sidebar_row(self, pages, _property):
        self.update_guide_resume()
        name = pages.get_visible_child_name()
        for row in self.sidebar.get_children():
            if row.get_name() == name and not row.is_selected():
                self.sidebar.select_row(row)
                break

    def section(self, name, title, scroll=True):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=20)
        if scroll:
            container = Gtk.ScrolledWindow()
            container.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            container.add(page)
        else:
            container = page
        row = Gtk.ListBoxRow(name=name)
        item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, border_width=10)
        item.pack_start(Gtk.Image.new_from_icon_name(SIDEBAR_ICONS[name], Gtk.IconSize.MENU),
                        False, False, 0)
        item.pack_start(Gtk.Label(label=title, xalign=0), True, True, 0)
        row.add(item)
        self.sidebar.add(row)
        self.pages.add_titled(container, name, title)
        return page

    def field(self, page, label, placeholder='', secret=False):
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lab = Gtk.Label(label=label)
        lab.set_xalign(0)
        row.pack_start(lab, False, False, 0)
        entry = Gtk.Entry()
        entry.set_placeholder_text(placeholder)
        entry.set_visibility(not secret)
        entry.get_accessible().set_name(label)
        row.pack_start(entry, False, False, 0)
        page.pack_start(row, False, False, 0)
        return entry

    def button(self, page, label, fn):
        btn = Gtk.Button(label=label)
        btn.connect('clicked', fn)
        page.pack_start(btn, False, False, 0)
        return btn

    def note(self, page, message):
        label = Gtk.Label(label=message)
        label.set_line_wrap(True)
        label.set_xalign(0)
        page.pack_start(label, False, False, 0)
        return label

    def build_home(self):
        page = self.section('home', 'Inicio')
        heading = self.note(page, '')
        heading.set_markup('<span size="xx-large" weight="bold">Inicio</span>')
        self.update_banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
                                     no_show_all=True)
        self.update_banner_text = self.note(self.update_banner, '')
        self.button(self.update_banner, 'Ver versión disponible', self.open_update)
        page.pack_start(self.update_banner, False, False, 0)
        setup = self.dashboard_card(page)
        self.home_setup = setup.get_parent()
        self.home_setup.set_no_show_all(True)
        title = self.note(setup, '')
        title.set_markup('<span size="x-large" weight="bold">Conecta tu Google Drive</span>')
        self.note(setup, 'El asistente te ayuda a configurar el permiso de Google y montar tus archivos en el explorador.')
        setup_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        setup.pack_start(setup_row, False, False, 0)
        connect = self.button(setup_row, 'Configurar Google Drive', lambda *_: self.pages.set_visible_child_name('accounts'))
        for css_class in ('suggested-action', 'drivebridge-primary', 'drivebridge-account-action'):
            connect.get_style_context().add_class(css_class)
        setup.show_all()

        content = self.dashboard_card(page)
        self.home_account_card = content.get_parent()
        self.home_account_card.set_no_show_all(True)
        self.home_account_card.show()
        identity = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        identity.pack_start(Gtk.Image.new_from_icon_name('folder-remote-symbolic', Gtk.IconSize.DND),
                            False, False, 0)
        title = Gtk.Label(xalign=0)
        title.set_markup('<span size="x-large" weight="bold">Google Drive</span>')
        identity.pack_start(title, False, False, 0)
        self.home_status = Gtk.Label(label='Estado desconocido')
        self.home_status.get_style_context().add_class('drivebridge-state')
        identity.pack_start(self.home_status, False, False, 0)
        content.pack_start(identity, False, False, 0)
        account_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        account_row.pack_start(Gtk.Label(label='Cuenta', xalign=0), False, False, 0)
        self.home_remote = Gtk.ComboBoxText()
        self.home_remote.get_accessible().set_name('Cuenta de Google Drive')
        self.home_remote_handler = self.home_remote.connect('changed', self.select_home_remote)
        account_row.pack_start(self.home_remote, True, True, 0)
        content.pack_start(account_row, False, False, 0)
        capacity = self.note(content, '')
        capacity.set_markup('<b>Almacenamiento</b>')
        self.quota_bar = Gtk.ProgressBar(no_show_all=True)
        self.quota_bar.get_style_context().add_class('drivebridge-capacity')
        self.quota_bar.get_accessible().set_name('Uso de almacenamiento')
        content.pack_start(self.quota_bar, False, False, 0)
        self.quota_text = self.note(content, 'Selecciona una conexión para consultar el almacenamiento.')
        actions = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
                              row_spacing=8, column_spacing=8, max_children_per_line=3)
        content.pack_start(actions, False, False, 0)
        self.open_drive = Gtk.Button(label='Abrir Google Drive')
        self.open_drive.connect('clicked', self.open_mount)
        for css_class in ('suggested-action', 'drivebridge-primary'):
            self.open_drive.get_style_context().add_class(css_class)
        self.open_drive.set_sensitive(False)
        actions.add(self.open_drive)
        self.reconnect_drive = Gtk.Button(label='Reconectar')
        self.reconnect_drive.connect('clicked', self.reconnect_from_home)
        self.reconnect_drive.set_sensitive(False)
        actions.add(self.reconnect_drive)
        diagnosis = Gtk.Button(label='Diagnóstico')
        diagnosis.connect('clicked', self.diagnose_mount)
        actions.add(diagnosis)
        content.show_all()

        preferences = self.dashboard_card(page)
        self.auto_switch = self.preference_switch(preferences, 'Conexión automática de esta cuenta', False)
        self.auto_switch.set_sensitive(False)
        self.auto_handler = self.auto_switch.connect('notify::active', self.toggle_startup)
        self.auto_hint = self.note(preferences, 'Consultando el arranque del servicio…')
        self.auto_hint.get_style_context().add_class('dim-label')
        self.notification_switch = self.preference_switch(preferences, 'Notificaciones', self.notifications)
        self.notification_switch.connect('notify::active', self.toggle_notifications)
        preferences.pack_start(Gtk.Separator(), False, False, 0)
        self.theme_row(preferences, 'Tema')

    def dashboard_card(self, page):
        card = Gtk.Frame()
        card.get_style_context().add_class('drivebridge-card')
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=16)
        card.add(content)
        page.pack_start(card, False, False, 0)
        return content

    def preference_switch(self, page, label, enabled):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
        switch = Gtk.Switch(active=enabled)
        switch.get_style_context().add_class('drivebridge-toggle')
        switch.get_accessible().set_name(label)
        row.pack_end(switch, False, False, 0)
        page.pack_start(row, False, False, 0)
        return switch

    def open_mount(self, *_):
        target = self.selected_target()
        if not self.mount_status or self.mount_status.mounted is not True:
            return
        try:
            Gtk.show_uri_on_window(self, target.path.as_uri(), Gtk.get_current_event_time())
        except GLib.Error as error:
            self.alert('No se pudo abrir el montaje: ' + error.message)

    def reconnect_from_home(self, *_):
        remote = self.remote.get_active_text()
        if remote:
            self.name.set_text(remote)
            self.pages.set_visible_child_name('accounts')
            self.reconnect_existing()

    def diagnose_mount(self, *_):
        self.pages.set_visible_child_name('activity')
        self.refresh_status(log_status=True)
        self.refresh_quota(force=True)

    def build_connect(self):
        p = self.section('accounts', 'Cuentas')
        heading_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        p.pack_start(heading_row, False, False, 0)
        heading = self.note(heading_row, '')
        heading.set_markup('<span size="x-large" weight="bold">Conectar una cuenta</span>')
        self.accounts_guide = self.button(heading_row, 'Guía visual', self.open_visual_guide)
        self.accounts_guide.set_valign(Gtk.Align.CENTER)
        self.accounts_guide.set_image(Gtk.Image.new_from_icon_name('help-contents-symbolic', Gtk.IconSize.BUTTON))
        self.accounts_guide.set_always_show_image(True)
        for css_class in ('drivebridge-guide-action', 'drivebridge-account-action'):
            self.accounts_guide.get_style_context().add_class(css_class)
        self.note(p, 'Sigue estos pasos una vez. Usa la misma cuenta de Google al crear el cliente y al autorizar Drive.')
        self.oauth_project = None
        self.authorized_remote = None
        self.access_check_remote = None
        self.pending_mount_remote = None
        setup = self.dashboard_card(p)
        steps = (
            ('network-server-symbolic', '1. Crea tu cliente Personal', 'En Google, elige App de escritorio y descarga el JSON.',
             'Crear cliente', self.open_google_personal),
            ('document-open-symbolic', '2. Importa las credenciales', 'Selecciona el JSON descargado para cargar los datos del cliente.',
             'Importar JSON', self.import_desktop_credentials),
            ('emblem-system-symbolic', '3. Habilita Google Drive API', 'Abre el proyecto del cliente, pulsa Habilitar y vuelve aquí.',
             'Habilitar API', self.open_drive_api),
        )
        button_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        for index, (icon_name, title, detail, action, callback) in enumerate(steps):
            if index:
                setup.pack_start(Gtk.Separator(), False, False, 0)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row_icon = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
            row_icon.get_style_context().add_class('drivebridge-account-icon')
            row_icon.set_valign(Gtk.Align.CENTER)
            row.pack_start(row_icon, False, False, 0)
            description = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            row.pack_start(description, True, True, 0)
            label = self.note(description, '')
            label.set_markup(f'<b>{title}</b>')
            self.note(description, detail).get_style_context().add_class('dim-label')
            button = Gtk.Button(label=action, valign=Gtk.Align.CENTER)
            button.get_style_context().add_class('drivebridge-account-action')
            button.connect('clicked', callback)
            button_width.add_widget(button)
            row.pack_end(button, False, False, 0)
            setup.pack_start(row, False, False, 0)

        connection = self.dashboard_card(p)
        caption = self.note(connection, '')
        caption.set_markup('<b>4. Autoriza tu cuenta</b>')
        self.name = self.field(connection, 'Nombre de la conexión', 'GoogleDrive')
        self.name.set_text('GoogleDrive')
        self.credential_status = self.note(connection, 'Importa el JSON o introduce las credenciales manualmente.')
        self.credential_status.get_style_context().add_class('dim-label')
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        connection.pack_start(actions, False, False, 0)
        self.authorize_button = self.button(actions, 'Autorizar en Google', self.create_connection)
        for css_class in ('suggested-action', 'drivebridge-primary', 'drivebridge-account-action'):
            self.authorize_button.get_style_context().add_class(css_class)
        self.reauthorize_button = self.button(actions, 'Volver a autorizar', self.reconnect_existing)
        self.reauthorize_button.get_style_context().add_class('drivebridge-account-action')
        self.progress = Gtk.Spinner()
        actions.pack_end(self.progress, False, False, 0)
        self.access_check_button = self.button(actions, 'Verificar acceso', self.retry_drive_access)
        self.access_check_button.set_no_show_all(True)
        self.continue_mount_button = self.button(actions, 'Ir a Montaje', self.continue_to_mount)
        self.continue_mount_button.set_no_show_all(True)
        for button in (self.access_check_button, self.continue_mount_button):
            button.get_style_context().add_class('drivebridge-account-action')

        commands = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        connection.pack_start(commands, False, False, 0)
        self.open_btn = self.button(commands, 'Abrir enlace de autorización', self.open_link)
        self.cancel_oauth_button = self.button(commands, 'Cancelar autorización', self.cancel_authorization)
        for button in (self.open_btn, self.cancel_oauth_button):
            button.set_no_show_all(True)

        workspace = Gtk.Expander(label='Google Workspace y proyectos OAuth existentes')
        p.pack_start(workspace, False, False, 0)
        links = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        workspace.add(links)
        self.button(links, 'Crear proyecto en Google Cloud', self.open_google_project)
        self.button(links, 'Configurar consentimiento OAuth', self.open_google_consent)
        self.button(links, 'Abrir clientes OAuth', self.open_google_credentials)
        manual = Gtk.Expander(label='Introducir las credenciales manualmente')
        p.pack_start(manual, False, False, 0)
        fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        manual.add(fields)
        self.client_id = self.field(fields, 'ID de cliente de Google Cloud', 'ID del cliente OAuth2')
        self.client_secret = self.field(fields, 'Secreto de cliente de Google Cloud', 'Secreto OAuth2', secret=True)
        for field in (self.client_id, self.client_secret):
            field.connect('changed', self.clear_imported_project)
        self.shared_drive = Gtk.CheckButton(label='Usar unidad compartida de Google Workspace (Shared Drive)')
        links.pack_start(self.shared_drive, False, False, 0)
        self.build_form(p)
        self.shared_drive.connect('toggled', lambda button: self.drive_type.set_active_id(
            'shared' if button.get_active() else 'personal'))

    def import_desktop_credentials(self, *_):
        dialog = Gtk.FileChooserNative.new('Selecciona el JSON de Google Cloud', self,
                                            Gtk.FileChooserAction.OPEN, 'Importar', 'Cancelar')
        file_filter = Gtk.FileFilter()
        file_filter.set_name('Archivos JSON')
        file_filter.add_pattern('*.json')
        dialog.add_filter(file_filter)
        try:
            if dialog.run() != Gtk.ResponseType.ACCEPT:
                return
            path = dialog.get_filename()
            if not path or not Path(path).is_file():
                raise ValueError
            client_id, client_secret, project = read_desktop_credentials(path)
        except (OSError, ValueError, RecursionError):
            self.alert('Selecciona el JSON que descargaste de un cliente OAuth de escritorio de Google Cloud.')
            return
        finally:
            dialog.destroy()
        self.client_id.set_text(client_id)
        self.client_secret.set_text(client_secret)
        self.oauth_project = project
        self.credential_status.set_text('Credenciales cargadas. Habilita Drive API en el paso 3 y luego autoriza tu cuenta.')
        return True

    def clear_imported_project(self, *_):
        self.oauth_project = None

    def continue_to_mount(self, *_):
        self.pages.set_visible_child_name('mount')
        if self.authorized_remote in self.remote_names:
            self.remote.set_active(self.remote_names.index(self.authorized_remote))
        else:
            self.pending_mount_remote = self.authorized_remote
            self.refresh_remotes()

    def retry_drive_access(self, *_):
        name = self.access_check_remote
        self.access_check_button.hide()
        self.credential_status.set_text('Comprobando el acceso a Google Drive…')
        def checked(error):
            if name == self.access_check_remote and not self.busy:
                self.show_auth_result(name, error)
        self.run_dashboard_task(lambda: drive_access_error(name), checked)

    def show_auth_result(self, name, error):
        self.access_check_remote = name if error else None
        self.authorized_remote = name if error is None else None
        self.access_check_button.set_visible(error is not None)
        self.continue_mount_button.set_visible(error is None)
        self.credential_status.set_text(error or 'Cuenta autorizada. Pulsa Ir a Montaje para conectar tus archivos.')
        self.follow_guide_authorization('11-cuenta')
        if error is None:
            self.refresh_remotes()

    def build_form(self, page):
        """Declarative configuration: collect answers before running rclone."""
        options = Gtk.Expander(label='Configuración avanzada')
        page.pack_start(options, False, False, 0)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        inner.set_border_width(8)
        options.add(inner)
        self.note(inner, 'Tipo de almacenamiento')
        self.drive_type = Gtk.ComboBoxText()
        self.drive_type.append('personal', 'Mi unidad personal de Google Drive')
        self.drive_type.append('shared', 'Unidad compartida de Google Workspace')
        self.drive_type.set_active_id('personal')
        inner.pack_start(self.drive_type, False, False, 0)
        self.drive_type.connect('changed', self.sync_drive_type)
        self.note(inner, 'Autorización OAuth')
        self.auth_mode = Gtk.ComboBoxText()
        self.auth_mode.append('browser', 'Abrir navegador automáticamente (recomendado)')
        self.auth_mode.append('manual', 'Mostrar enlace para autorizar manualmente')
        self.auth_mode.set_active_id('browser')
        inner.pack_start(self.auth_mode, False, False, 0)
        self.note(inner, 'Permisos solicitados a Google')
        self.scope_mode = Gtk.ComboBoxText()
        self.scope_mode.append('drive', 'Lectura y escritura de Google Drive (recomendado)')
        self.scope_mode.append('drive.readonly', 'Solo lectura')
        self.scope_mode.set_active_id('drive')
        inner.pack_start(self.scope_mode, False, False, 0)
        self.note(inner, 'Caché VFS')
        self.cache_mode = Gtk.ComboBoxText()
        self.cache_mode.append('full', 'Completa: compatible con editores como ONLYOFFICE')
        self.cache_mode.append('writes', 'Solo escritura: menor consumo, menor compatibilidad')
        self.cache_mode.set_active_id('full')
        inner.pack_start(self.cache_mode, False, False, 0)
        self.cache_size = self.field(inner, 'Tamaño máximo de caché', '10G')
        self.cache_size.set_text('10G')
        self.note(inner, 'Cuando rclone presente una pregunta desconocida, DriveBridge no asumirá una respuesta: mostrará una ventana interactiva.')
        self.button(inner, 'Aplicar formulario y comenzar autorización', self.apply_form)

    def sync_drive_type(self, *_):
        self.shared_drive.set_active(self.drive_type.get_active_id() == 'shared')

    def apply_form(self, *_):
        self.sync_drive_type()
        if self.auth_mode.get_active_id() == 'browser' and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
            self.alert('No se detectó una sesión gráfica. Selecciona autorización manual.')
            return
        self.log('Preferencias del formulario aplicadas: tipo de unidad, autorización, permisos y caché.')
        self.create_connection()

    def build_mount(self):
        p = self.section('mount', 'Montaje')
        heading = self.note(p, '')
        heading.set_markup('<span size="x-large" weight="bold">Montaje</span>')

        connection = self.dashboard_card(p)
        title = self.note(connection, '')
        title.set_markup('<b>Conexión de Google Drive</b>')
        selector = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        connection.pack_start(selector, False, False, 0)
        self.remote = Gtk.ComboBoxText()
        self.remote.get_accessible().set_name('Conexión de Google Drive')
        self.remote_handler = self.remote.connect('changed', self.update_selected_remote)
        selector.pack_start(self.remote, True, True, 0)
        refresh = self.button(selector, 'Actualizar cuentas', lambda *_: self.refresh_remotes())
        refresh.get_style_context().add_class('drivebridge-account-action')
        self.mount_paths = self.note(connection, '')
        self.mount_paths.set_selectable(True)
        self.mount_paths.get_style_context().add_class('dim-label')
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        connection.pack_start(actions, False, False, 0)
        self.install_mount_button = self.button(actions, 'Instalar y montar', self.install)
        for css_class in ('suggested-action', 'drivebridge-primary', 'drivebridge-account-action'):
            self.install_mount_button.get_style_context().add_class(css_class)
        self.check_mount_button = self.button(actions, 'Comprobar acceso', self.check_remote)
        self.check_mount_button.get_style_context().add_class('drivebridge-account-action')
        self.open_mount_button = self.button(actions, 'Abrir Google Drive', self.open_mount)
        self.open_mount_button.get_style_context().add_class('drivebridge-account-action')
        self.open_mount_button.set_no_show_all(True)
        self.install_mount_button.set_sensitive(False)
        self.check_mount_button.set_sensitive(False)

        status = self.dashboard_card(p)
        state_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        status.pack_start(state_row, False, False, 0)
        title = Gtk.Label(xalign=0)
        title.set_markup('<b>Estado del montaje</b>')
        state_row.pack_start(title, True, True, 0)
        self.mount_state = Gtk.Label(label='Estado desconocido')
        self.mount_state.get_style_context().add_class('drivebridge-state')
        state_row.pack_start(self.mount_state, False, False, 0)
        refresh_state = self.button(state_row, 'Consultar estado', lambda *_: self.refresh_status(log_status=True))
        refresh_state.get_style_context().add_class('drivebridge-account-action')
        self.status = self.note(status, 'Consultando estado del montaje…')
        self.status.get_style_context().add_class('dim-label')
        status.pack_start(Gtk.Separator(), False, False, 0)
        self.note(status, 'Antes de desactivar, cierra los documentos y espera a que terminen las subidas.')
        remove_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        status.pack_start(remove_row, False, False, 0)
        self.remove_mount_button = self.button(remove_row, 'Desactivar montaje', self.uninstall)
        self.remove_mount_button.get_style_context().add_class('destructive-action')
        self.remove_mount_button.get_style_context().add_class('drivebridge-account-action')
        self.remove_mount_button.set_sensitive(False)

    def build_logs(self):
        p = self.section('activity', 'Actividad', scroll=False)
        self.note(p, 'Registro de eventos. Los secretos OAuth se ocultan; revisa cualquier captura antes de compartirla.')
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)
        self.log_scroll = scroll
        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_monospace(True)
        self.log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        scroll.add(self.log_view)
        p.pack_start(scroll, True, True, 0)
        self.button(p, 'Ir al final del registro', self.scroll_log_to_end)
        self.button(p, 'Limpiar registro', lambda *_: self.log_view.get_buffer().set_text(''))

    def build_settings(self):
        page = self.section('settings', 'Ajustes')
        heading = self.note(page, '')
        heading.set_markup('<span size="x-large" weight="bold">Ajustes</span>')

        appearance = self.dashboard_card(page)
        title = self.note(appearance, '')
        title.set_markup('<b>Apariencia</b>')
        self.theme_row(appearance, 'Tema de la aplicación')

        updates = self.dashboard_card(page)
        title = self.note(updates, '')
        title.set_markup('<b>Actualizaciones</b>')
        switch = self.preference_switch(updates, 'Buscar automáticamente', self.update_enabled)
        switch.connect('notify::active', self.toggle_updates)
        updates.pack_start(Gtk.Separator(), False, False, 0)
        self.update_status = self.note(updates, 'Consulta las versiones publicadas en GitHub.')
        self.update_status.get_style_context().add_class('dim-label')
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        updates.pack_start(actions, False, False, 0)
        self.update_button = self.button(actions, 'Buscar actualizaciones', self.check_updates)
        self.update_button.get_style_context().add_class('drivebridge-account-action')
        self.update_link = self.button(actions, 'Ver versión disponible', self.open_update)
        for css_class in ('suggested-action', 'drivebridge-primary', 'drivebridge-account-action'):
            self.update_link.get_style_context().add_class(css_class)
        self.update_link.set_no_show_all(True)

    def toggle_updates(self, switch, _property):
        enabled = switch.get_active()
        if enabled == self.update_enabled:
            return
        if self.write_preference('check-updates', 'on' if enabled else 'off'):
            self.update_enabled = enabled
            self.poll_updates()
        else:
            switch.set_active(self.update_enabled)

    def poll_updates(self):
        if self.update_enabled:
            self.check_updates()
        return GLib.SOURCE_CONTINUE

    def check_updates(self, *_):
        if not self.update_button.get_sensitive():
            return
        if not self.current_version:
            self.update_status.set_text('No se pudo identificar la versión instalada.')
            return
        self.update_button.set_sensitive(False)
        self.update_status.set_text('Buscando actualizaciones…')

        def check():
            try:
                return available_release(self.current_version)
            except ReleaseCheckError as error:
                return error

        self.run_dashboard_task(check, self.show_update)

    def show_update(self, result):
        self.update_button.set_sensitive(True)
        if isinstance(result, ReleaseCheckError):
            self.update_status.set_text(str(result))
            return
        self.available_update = result
        self.update_link.set_visible(result is not None)
        if result is None:
            self.update_banner.hide()
            self.update_status.set_text('No hay una versión publicada más reciente para este canal.')
            return
        message = f'{APP_NAME} {result.tag} está disponible.'
        self.update_status.set_text(message)
        self.update_banner_text.set_text(message)
        for child in self.update_banner.get_children():
            child.show_all()
        self.update_banner.show()
        if self.update_notified != result.tag and self.notifications:
            self.update_notified = result.tag
            self.notify_desktop('Actualización disponible', message)

    def open_update(self, *_):
        if self.available_update is not None:
            try:
                Gtk.show_uri_on_window(self, self.available_update.url, Gtk.get_current_event_time())
            except GLib.Error:
                self.alert('No se pudo abrir la versión en el navegador.')

    def theme_row(self, page, label):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
        theme = Gtk.ComboBoxText()
        theme.get_accessible().set_name('Tema de la aplicación')
        for mode, label in THEMES.items():
            theme.append(mode, label)
        saved = self.read_preference('theme', 'system')
        theme.set_active_id(saved if saved in THEMES else 'system')
        self.theme_controls.append(theme)
        self.theme_mode = theme.get_active_id()
        self.apply_theme(self.theme_mode)
        theme.connect('changed', self.save_theme)
        row.pack_end(theme, False, False, 0)
        page.pack_start(row, False, False, 0)

    def apply_theme(self, mode):
        prefer_dark = self.system_prefers_dark if mode == 'system' else mode == 'dark'
        self.gtk_settings.props.gtk_application_prefer_dark_theme = prefer_dark

    def save_theme(self, combo):
        mode = combo.get_active_id()
        if mode == self.theme_mode:
            return
        if self.write_preference('theme', mode):
            self.theme_mode = mode
        mode = self.theme_mode
        self.apply_theme(mode)
        for control in self.theme_controls:
            control.set_active_id(mode)

    def read_preference(self, name, default):
        try:
            return (self.config_dir / name).read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError):
            return default

    def write_preference(self, name, value):
        staging = None
        try:
            self.config_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=self.config_dir, delete=False) as file:
                staging = Path(file.name)
                file.write(value + '\n')
            staging.replace(self.config_dir / name)
            return True
        except OSError as error:
            if staging is not None:
                try:
                    staging.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    self.log('No se pudo retirar la preferencia temporal: ' + str(cleanup_error))
            self.alert('No se pudo guardar la preferencia: ' + str(error))
            return False

    def update_selected_remote(self, combo):
        remote = combo.get_active_text()
        with self.home_remote.handler_block(self.home_remote_handler):
            self.home_remote.set_active(combo.get_active())
        self.reconnect_drive.set_sensitive(bool(remote))
        self.render_mount_status()
        self.last_quota_check = 0
        self.remote_reachable = None
        self.remote_failures = 0
        self.quota_request += 1
        self.quota_pending = False
        self.quota_bar.hide()
        if remote:
            self.refresh_quota(force=True)
        else:
            self.quota_text.set_text('Selecciona una conexión para consultar el almacenamiento.')

    def select_home_remote(self, combo):
        self.remote.set_active(combo.get_active())

    def selected_target(self):
        remote = self.remote.get_active_text()
        if remote and remote != self.legacy_owner and ACCOUNT_NAME.fullmatch(remote):
            return account_target(remote)
        return LEGACY_TARGET

    def target_label(self, target):
        return target.remote or self.legacy_owner or 'Montaje legado'

    def recovery_marker_for(self, target):
        name = f'mount-recovery-{target.remote}' if target.remote else 'mount-recovery'
        return self.recovery_dir / name

    def run_dashboard_task(self, task, callback):
        def deliver(result):
            if not self.closed:
                callback(result)
            return GLib.SOURCE_REMOVE

        def worker():
            GLib.idle_add(deliver, task())

        threading.Thread(target=worker, daemon=True).start()

    def poll_dashboard(self):
        self.refresh_status()
        if self.get_visible() or self.notifications:
            self.refresh_quota()
        return GLib.SOURCE_CONTINUE

    def refresh_quota(self, force=False):
        remote = self.remote.get_active_text()
        now = time.monotonic()
        if not remote or self.quota_pending or (not force and now - self.last_quota_check < QUOTA_INTERVAL):
            return
        self.quota_pending = True
        self.last_quota_check = now
        self.quota_request += 1
        request = self.quota_request
        if not self.quota_bar.get_visible():
            self.quota_text.set_text('Consultando almacenamiento…')
        self.run_dashboard_task(lambda: query_quota(remote), lambda quota: self.show_quota(request, quota))

    def show_quota(self, request, quota):
        if request != self.quota_request:
            return
        self.quota_pending = False
        if quota.reachable is True:
            if self.remote_reachable is False:
                self.notify_desktop('Acceso a Google Drive recuperado', 'La conexión seleccionada vuelve a responder.')
            self.remote_reachable = True
            self.remote_failures = 0
        elif quota.reachable is False:
            self.remote_failures += 1
            if self.remote_failures == 2 and self.remote_reachable is not False:
                title = 'Google Drive dejó de responder' if self.remote_reachable else 'Google Drive no responde'
                self.notify_desktop(title, 'Revisa la conexión o vuelve a autorizarla desde Cuentas.')
                self.remote_reachable = False
        else:
            self.remote_failures = 0

        self.quota_bar.hide()
        if quota.reachable is False:
            self.quota_text.set_text('No se pudo consultar el almacenamiento.')
        elif quota.used is not None and quota.total and not quota.drive_only:
            self.quota_bar.set_fraction(min(1, quota.used / quota.total))
            self.quota_bar.show()
            self.quota_text.set_text(f'{GLib.format_size(quota.used)} de {GLib.format_size(quota.total)}')
        elif quota.used is not None:
            scope = ' en Drive' if quota.drive_only else ' en uso'
            self.quota_text.set_text(f'{GLib.format_size(quota.used)}{scope} · Cuota total no disponible'
                                     if not quota.total else
                                     f'{GLib.format_size(quota.used)} en Drive · Cuota de {GLib.format_size(quota.total)}')
        elif quota.total:
            self.quota_text.set_text(f'Cuota de {GLib.format_size(quota.total)} · Uso no disponible')
        else:
            self.quota_text.set_text('La conexión no informa su almacenamiento.')

    def toggle_notifications(self, switch, _property):
        enabled = switch.get_active()
        if enabled == self.notifications:
            return
        if self.write_preference('notifications', 'on' if enabled else 'off'):
            self.notifications = enabled
        else:
            switch.set_active(self.notifications)

    def notify_desktop(self, title, message, urgent=False):
        if not self.notifications:
            return

        def report_error():
            if not self.closed and not self.notification_error_logged:
                self.notification_error_logged = True
                self.log('El escritorio no pudo mostrar una notificación.')

        def notify_done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error:
                report_error()

        def bus_ready(_source, result):
            if self.closed or not self.notifications:
                return
            try:
                bus = Gio.bus_get_finish(result)
            except GLib.Error:
                report_error()
                return
            payload = GLib.Variant('(susssasa{sv}i)', (
                APP_NAME, 0, APP_LOGO.as_uri() if APP_LOGO.is_file() else 'folder-remote',
                title, message, [],
                {'urgency': GLib.Variant('y', 2 if urgent else 1)}, -1,
            ))
            bus.call('org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                     'org.freedesktop.Notifications', 'Notify', payload, GLib.VariantType.new('(u)'),
                     Gio.DBusCallFlags.NONE, 5000, None, notify_done)

        Gio.bus_get(Gio.BusType.SESSION, None, bus_ready)

    def log(self, s):
        if self.closed:
            return False
        adj = self.log_scroll.get_vadjustment()
        at_bottom = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 45
        b = self.log_view.get_buffer()
        b.insert(b.get_end_iter(), str(s) + '\n')
        if at_bottom:
            GLib.idle_add(self.scroll_log_to_end)
        return False

    def scroll_log_to_end(self, *_):
        if not self.log_view.get_mapped():
            return False
        b = self.log_view.get_buffer()
        self.log_view.scroll_to_iter(b.get_end_iter(), 0.0, False, 0, 0)
        return False

    def alert(self, msg):
        dialog = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.OK, text=msg)
        dialog.run()
        dialog.destroy()

    def confirm(self, title, detail):
        dialog = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
        dialog.format_secondary_text(detail)
        yes = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        return yes

    def async_command(self, argv, callback=None, timeout=60):
        def completed(result):
            ok = result is not None and result.returncode == 0
            if ok:
                self.log('Operación completada.')
            elif result is None:
                self.log('No se pudo ejecutar la operación o se agotó el tiempo de espera.')
            else:
                self.log(f'La operación terminó con código {result.returncode}.')
            if callback:
                callback(ok)

        self.run_dashboard_task(lambda: dashboard_command(argv, timeout), completed)

    def refresh_remotes(self):
        if self.closed:
            return
        self.remotes_request += 1
        request = self.remotes_request
        self.run_dashboard_task(lambda: dashboard_command(['rclone', 'listremotes', '--ask-password=false'], 15),
                                lambda result: self.show_remotes(request, result))

    def show_remotes(self, request, result):
        if request != self.remotes_request:
            return
        if not result or result.returncode:
            self.log('No se pudieron consultar las conexiones configuradas en rclone.')
            return
        names = list(dict.fromkeys(line[:-1] for line in result.stdout.splitlines()
                                   if line.endswith(':') and ACCOUNT_NAME.fullmatch(line[:-1])))
        self.remote_names = names
        self.home_setup.set_visible(not names)
        self.home_account_card.set_visible(bool(names))
        selected = self.remote.get_active_text()
        preferred = self.pending_mount_remote if self.pending_mount_remote in names else selected
        if preferred == self.pending_mount_remote:
            self.pending_mount_remote = None
        with self.remote.handler_block(self.remote_handler), self.home_remote.handler_block(self.home_remote_handler):
            for combo in (self.remote, self.home_remote):
                combo.remove_all()
                for name in names:
                    combo.append_text(name)
                if names:
                    combo.set_active(names.index(preferred) if preferred in names else 0)
        if selected != self.remote.get_active_text():
            self.update_selected_remote(self.remote)
        self.refresh_status()
        self.log('Conexiones disponibles: ' + (', '.join(names) if names else 'ninguna'))

    def create_connection(self, *_):
        self.begin_connection(existing_only=False)

    def reconnect_existing(self, *_):
        self.begin_connection(existing_only=True)

    def begin_connection(self, existing_only):
        if self.busy:
            self.alert('Ya hay una autorización en curso. Cancélala antes de reintentar.')
            return
        name = self.name.get_text().strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', name):
            self.alert('Usa un nombre de conexión de letras, números, _ o -.')
            return
        # GTK settings are captured on the main thread before any worker starts.
        client_id = self.client_id.get_text().strip()
        client_secret = self.client_secret.get_text().strip()
        scope = self.scope_mode.get_active_id() or 'drive'
        shared = self.drive_type.get_active_id() == 'shared'
        manual = self.auth_mode.get_active_id() == 'manual' or not (
            os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
        session = OAuthSession()
        self.oauth_session = session
        self.busy = True
        self.progress.start()
        self.latest_url = None
        self.open_btn.hide()
        self.cancel_oauth_button.set_sensitive(True)
        self.cancel_oauth_button.show()
        self.authorize_button.set_sensitive(False)
        self.reauthorize_button.set_sensitive(False)
        self.access_check_button.hide()
        self.access_check_remote = None
        self.continue_mount_button.hide()
        self.authorized_remote = None
        self.pending_mount_remote = None
        self.credential_status.set_text('Consultando las conexiones de rclone…')

        def connections_ready(result):
            if session.cancelled.is_set():
                self.credential_status.set_text('Autorización cancelada.')
                self.finish()
                return
            if not result or result.returncode:
                self.credential_status.set_text('No se pudo consultar la configuración de rclone.')
                self.finish()
                return
            exists = name + ':' in result.stdout.splitlines()
            if existing_only and not exists:
                self.credential_status.set_text('La conexión no existe. Primero debes crearla.')
                self.finish()
                return
            if exists and not existing_only and not self.confirm(
                    'Conexión existente', '¿Volver a autorizar esta conexión con sus credenciales guardadas?'):
                self.credential_status.set_text('Autorización cancelada.')
                self.finish()
                return
            if not exists and (not client_id or not client_secret):
                self.credential_status.set_text('Importa el JSON del paso 2 antes de autorizar.')
                self.finish()
                return
            if session.cancelled.is_set():
                self.credential_status.set_text('Autorización cancelada.')
                self.finish()
                return
            instruction = ('Abre el enlace de autorización cuando esté disponible.' if manual
                           else 'Completa el permiso en el navegador y vuelve a esta ventana.')
            self.credential_status.set_text(instruction)
            self.follow_guide_authorization('10-permisos')
            self.run_dashboard_task(lambda: authorize(exists), completed)

        def notify(event, value):
            def deliver():
                if not self.closed and self.oauth_session is session and not session.cancelled.is_set():
                    if event == 'link':
                        self.offer_link(value)
                    elif event in ('consent-received', 'checking-access'):
                        self.latest_url = None
                        self.open_btn.hide()
                        self.credential_status.set_text(
                            'Permiso de Google recibido. Comprobando el acceso a Drive…'
                            if event == 'checking-access' else
                            'Permiso de Google recibido. Terminando la configuración…'
                        )
                    elif event == 'shared-drive':
                        self.present_drive_type_question()
                    elif event == 'question':
                        self.present_question(*value)
                return GLib.SOURCE_REMOVE

            GLib.idle_add(deliver)

        def authorize(exists):
            if session.cancelled.is_set():
                return None, False
            try:
                if not exists and not create_drive_remote(name, client_id, client_secret, scope):
                    return 'No se pudo crear la conexión en rclone.', False
                # Existing profiles keep their current setup unless the user explicitly
                # answers an interactive question about changing it.
                error = session.run(name, manual, None if exists else shared, notify)
                if error is not None:
                    return error, False
                if session.cancelled.is_set():
                    return None, False
                notify('checking-access', None)
                return drive_access_error(name), True
            except (OSError, http.client.HTTPException, ValueError, KeyError):
                return 'No se pudo comunicar con rclone para configurar la conexión.', False

        def completed(result):
            error, access_checked = result
            if session.cancelled.is_set():
                message = 'Autorización cancelada.'
                self.credential_status.set_text(message)
                self.log(message)
            elif access_checked:
                self.show_auth_result(name, error)
                self.log(error or 'Autorización y acceso a Google Drive verificados.')
            else:
                self.credential_status.set_text(error)
                self.log(error)
            self.finish()

        self.run_dashboard_task(
            lambda: dashboard_command(['rclone', 'listremotes', '--ask-password=false'], 15),
            connections_ready)

    def present_drive_type_question(self):
        session = self.oauth_session
        if session is None or session.cancelled.is_set() or self.awaiting_prompt:
            return
        self.awaiting_prompt = True
        self.latest_url = None
        self.open_btn.hide()
        self.credential_status.set_text('Permiso de Google recibido. Elige el tipo de unidad para continuar.')
        self.follow_guide_authorization('15-tipo-unidad')
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
            text='Tipo de unidad de Google Drive',
            secondary_text='Elige Mi unidad personal para los archivos de tu Google Drive. '
                           'Usa la otra opción si tu organización te dio acceso a una unidad compartida.',
        )
        dialog.add_button('Cancelar autorización', Gtk.ResponseType.CANCEL)
        dialog.add_button('Unidad compartida de Workspace', Gtk.ResponseType.NO)
        dialog.add_button('Mi unidad personal', Gtk.ResponseType.YES)
        try:
            answer = dialog.run()
            if self.oauth_session is session and not session.cancelled.is_set():
                if answer in (Gtk.ResponseType.YES, Gtk.ResponseType.NO):
                    session.send('n' if answer == Gtk.ResponseType.YES else 'y')
                    self.credential_status.set_text('Permiso de Google recibido. Terminando la configuración…')
                else:
                    self.cancel_authorization()
        finally:
            dialog.destroy()
            self.awaiting_prompt = False

    def present_question(self, title, options):
        if self.oauth_session is None or self.oauth_session.cancelled.is_set() or self.awaiting_prompt:
            return
        self.awaiting_prompt = True
        dialog = Gtk.Dialog(title=f'{APP_NAME} · Respuesta necesaria', transient_for=self,
                            flags=Gtk.DialogFlags.MODAL)
        dialog.add_button('Cancelar autorización', Gtk.ResponseType.CANCEL)
        dialog.add_button('Enviar respuesta', Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        question = Gtk.Label(label=f'{title}\nOpciones: {options}')
        question.set_line_wrap(True)
        area.pack_start(question, False, False, 8)
        entry = Gtk.Entry(activates_default=True)
        area.pack_start(entry, False, False, 8)
        dialog.show_all()
        try:
            if dialog.run() == Gtk.ResponseType.OK:
                if self.oauth_session and not self.oauth_session.send(entry.get_text().strip()):
                    self.log('Respuesta vacía o no válida.')
            elif self.busy:
                self.cancel_authorization()
        finally:
            dialog.destroy()
            self.awaiting_prompt = False

    def cancel_authorization(self, *_):
        if self.oauth_session is not None:
            self.oauth_session.cancelled.set()
            self.latest_url = None
            self.open_btn.hide()
            self.cancel_oauth_button.set_sensitive(False)
            self.credential_status.set_text('Cancelando autorización…')

    def offer_link(self, url):
        self.latest_url = url
        self.open_btn.show()
        self.log('Enlace de autorización listo. Puedes abrirlo desde Cuentas.')
        return False

    def open_google_project(self, *_):
        webbrowser.open(GOOGLE_CLOUD_PROJECT_URL)

    def open_google_personal(self, *_):
        return self.open_setup_url(GOOGLE_CLOUD_PERSONAL_URL)

    def open_google_consent(self, *_):
        webbrowser.open('https://console.cloud.google.com/auth/overview')

    def open_google_credentials(self, *_):
        webbrowser.open(GOOGLE_CLOUD_CREDENTIALS_URL)

    def open_drive_api(self, *_):
        url = GOOGLE_CLOUD_API_URL
        if self.oauth_project:
            url += '?project=' + self.oauth_project
        return self.open_setup_url(url)

    def open_setup_url(self, url):
        try:
            if webbrowser.open(url):
                return True
        except webbrowser.Error:
            pass
        self.alert('No se pudo abrir el navegador. Copia este enlace y ábrelo en tu navegador:\n' + url)
        return False

    def open_link(self, *_):
        if self.latest_url:
            self.open_setup_url(self.latest_url)

    def finish(self):
        if self.closed:
            return False
        self.busy = False
        self.oauth_session = None
        self.progress.stop()
        self.latest_url = None
        self.open_btn.hide()
        self.cancel_oauth_button.hide()
        self.authorize_button.set_sensitive(True)
        self.reauthorize_button.set_sensitive(True)
        self.refresh_remotes()
        return False

    def check_remote(self, *_):
        remote = self.remote.get_active_text()
        if not remote:
            self.alert('Selecciona una conexión.')
            return
        self.log('Comprobando acceso a Google Drive…')
        self.run_dashboard_task(lambda: drive_access_error(remote),
                                lambda error: self.log(error or 'Acceso a Google Drive verificado.'))

    def install(self, *_):
        remote = self.remote.get_active_text()
        if not remote or not ACCOUNT_NAME.fullmatch(remote):
            self.alert('Selecciona una conexión con un nombre de letras, números, _ o -.')
            return
        target = self.selected_target()
        if target in self.mount_actions or target in self.recoveries:
            return
        cache = self.cache_size.get_text().strip().upper()
        mode = self.cache_mode.get_active_id() or 'full'
        if not re.fullmatch(r'[1-9][0-9]*[KMGTP]', cache):
            self.alert('Tamaño de caché inválido. Ejemplo: 10G.')
            return
        auto = self.startup_preference(target)
        status = self.mount_statuses.get(target)
        if status and status.startup in ('enabled', 'disabled'):
            auto = status.startup == 'enabled'
        if self.confirm('Instalar montaje', f'Montará {remote} en {target.path} con caché VFS {mode} ({cache}).'):
            self.mount_actions.add(target)
            self.async_command(['bash', str(ROOT / 'scripts/install.sh'), remote, mode, cache,
                                'on' if auto else 'off', target.profile],
                               lambda ok: self._installed(target, ok), timeout=90)

    def _installed(self, target, ok):
        self.mount_actions.discard(target)
        self.refresh_status(log_status=True)
        if ok:
            self.log(f'{self.target_label(target)} · Operación de montaje completada.')
        return False

    def refresh_status(self, log_status=False):
        if self.closed:
            return
        self.log_next_status = log_status or self.log_next_status
        if self.status_busy or self.startup_busy:
            self.status_refresh_pending = True
            return
        self.status_busy = True
        self.status_refresh_pending = False
        self.auto_switch.set_sensitive(False)
        remotes = set(self.remote_names)
        selected = self.remote.get_active_text()
        if selected:
            remotes.add(selected)
        names = sorted(name for name in remotes if ACCOUNT_NAME.fullmatch(name))
        self.run_dashboard_task(lambda: mount_snapshot(names), self.show_mount_snapshot)

    def show_mount_snapshot(self, snapshot):
        owner, statuses = snapshot
        self.legacy_owner = owner
        for target, status in statuses.items():
            self.show_mount_status(status, target)
        self.mount_statuses = statuses
        self.status_busy = False
        self.render_mount_status()
        if self.status_refresh_pending:
            self.refresh_status()

    def show_mount_status(self, status, target=LEGACY_TARGET):
        changed = status != self.mount_statuses.get(target)
        self.mount_statuses[target] = status
        if changed or (self.log_next_status and target == self.selected_target()):
            self.log(f'{self.target_label(target)} · {self.mount_status_text(status)}')
        if target == self.selected_target():
            self.log_next_status = False
            self.render_mount_status()
        self.report_mount_change(status, target)
        self.check_mount_recovery(status, target)

    @staticmethod
    def mount_caption(status):
        if status is None:
            return 'Estado desconocido'
        caption = {True: 'Montado', False: 'Sin montaje', None: 'Estado desconocido'}[status.mounted]
        if status.limit_hit:
            caption = 'Límite de arranques'
        elif status.service == 'failed' and not status.mounted:
            caption = 'Error de montaje'
        return caption

    def mount_status_text(self, status):
        if status is None:
            return 'Consultando estado del montaje…'
        label = f'Servicio: {status.service} · Montaje: {self.mount_caption(status).lower()}'
        if status.result and status.result != 'success':
            label += f' · Resultado: {status.result}'
        return label

    def render_mount_status(self):
        target = self.selected_target()
        status = self.mount_statuses.get(target)
        self.mount_status = status
        self.status.set_text(self.mount_status_text(status))
        self.mount_paths.set_text(f'Montaje: {target.path}\nCaché: {target.cache}')
        mounted = status is not None and status.mounted is True
        for label in (self.home_status, self.mount_state):
            label.set_text(self.mount_caption(status))
            context = label.get_style_context()
            context.remove_class('drivebridge-ready')
            context.remove_class('drivebridge-warning')
            if mounted:
                context.add_class('drivebridge-ready')
            elif status and status.service == 'failed':
                context.add_class('drivebridge-warning')
        selected = self.remote.get_active_text() is not None
        self.install_mount_button.set_label('Actualizar montaje' if mounted else 'Instalar y montar')
        self.install_mount_button.set_sensitive(selected)
        self.check_mount_button.set_sensitive(selected)
        self.open_drive.set_sensitive(mounted)
        self.open_mount_button.set_visible(mounted)
        self.remove_mount_button.set_sensitive(
            bool(status and status.startup not in ('not-installed', 'unknown') and target not in self.mount_actions))
        self.update_startup_control()

    def report_mount_change(self, status, target):
        history = self.mount_histories.setdefault(target, MountHistory())
        label = self.target_label(target)
        if status.limit_hit and not history.limited:
            body = f'{label}: systemd agotó el límite de arranques del montaje.'
            if self.recovery_marker_for(target).exists():
                body += ' Ya se usó el intento de recuperación. Consulta Actividad.'
            elif status.failed_at and status.mount_free:
                body += ' La app esperará al menos un minuto antes de intentar recuperarlo una vez.'
            self.notify_desktop('Límite de arranques alcanzado', body, urgent=True)
        elif status.service == 'failed' and not history.failed:
            self.notify_desktop('Error de montaje', f'{label}: falló el servicio de montaje. Consulta Actividad.',
                                urgent=True)
        elif status.mounted is False and history.mounted is True:
            self.notify_desktop('Montaje desconectado', f'{label} ya no está montado.')
        elif status.mounted is True and history.mounted is False and history.had_mount:
            self.notify_desktop('Montaje recuperado', f'{label} vuelve a estar disponible en el escritorio.')
        if status.mounted is True:
            history.had_mount = True
        if status.mounted is not None:
            history.mounted = status.mounted
        if status.service != 'desconocido':
            history.failed = status.service == 'failed'
            history.limited = status.limit_hit

    def check_mount_recovery(self, status, target):
        if target in self.recoveries or target in self.mount_actions:
            return
        history = self.mount_histories[target]
        marker = self.recovery_marker_for(target)
        now = time.monotonic()
        stable = (status.service == 'active' and status.mounted is True and status.active_since
                  and now - status.active_since / 1_000_000 >= RECOVERY_STABLE)
        if stable or status.startup == 'not-installed':
            if marker.exists():
                try:
                    marker.unlink(missing_ok=True)
                except OSError:
                    return
            history.attempted_failure = 0
            return
        if (not status.limit_hit or not status.mount_free or not status.failed_at
                or status.failed_at == history.attempted_failure
                or now - status.failed_at / 1_000_000 < RECOVERY_DELAY
                or marker.exists()):
            return
        history.attempted_failure = status.failed_at
        self.recoveries.add(target)
        self.run_dashboard_task(lambda: request_mount_recovery(status.failed_at, marker, target),
                                lambda result: self.mount_recovery_finished(target, result))

    def mount_recovery_finished(self, target, result):
        self.recoveries.discard(target)
        label = self.target_label(target)
        if result == 'queued':
            self.log(f'{label} · Se solicitó un único arranque de recuperación del montaje.')
        elif result in ('state-error', 'start-error'):
            message = ('No se pudo reservar el intento de recuperación.'
                       if result == 'state-error' else 'Systemd no pudo iniciar la recuperación del montaje.')
            self.log(f'{label} · {message}')
            self.notify_desktop('Recuperación interrumpida', f'{label}: {message}', urgent=True)
        self.refresh_status()

    def startup_preference(self, target):
        if not target.remote:
            return self.auto_preference
        return self.read_preference(f'autostart-{target.remote}', 'on' if self.auto_preference else 'off') != 'off'

    def save_startup_preference(self, target, enabled):
        name = f'autostart-{target.remote}' if target.remote else 'autostart'
        if self.write_preference(name, 'on' if enabled else 'off') and not target.remote:
            self.auto_preference = enabled

    def update_startup_control(self):
        startup = self.mount_status.startup if self.mount_status else 'unknown'
        if startup == 'not-installed':
            enabled = self.startup_preference(self.selected_target())
            hint = 'Esta preferencia se aplicará al instalar el montaje.'
        elif startup in ('enabled', 'disabled'):
            enabled = startup == 'enabled'
            hint = 'Se aplica al iniciar sesión. El montaje actual continúa como está.'
        else:
            enabled = False
            hint = 'El estado de arranque del servicio no se puede modificar desde aquí.'
        with self.auto_switch.handler_block(self.auto_handler):
            self.auto_switch.set_active(enabled)
        self.auto_switch.set_sensitive(not (self.status_busy or self.startup_busy)
                                       and startup in ('enabled', 'disabled', 'not-installed'))
        self.auto_hint.set_text(hint)

    def toggle_startup(self, switch, _property):
        if self.mount_status is None or self.startup_busy or self.status_busy:
            return
        target = self.selected_target()
        startup = self.mount_status.startup
        enabled = switch.get_active()
        if startup == 'not-installed':
            self.save_startup_preference(target, enabled)
            self.update_startup_control()
        elif startup in ('enabled', 'disabled') and enabled != (startup == 'enabled'):
            self.startup_busy = True
            switch.set_sensitive(False)
            self.auto_hint.set_text('Guardando la conexión automática…')
            action = 'enable' if enabled else 'disable'
            self.run_dashboard_task(lambda: dashboard_command([*SYSTEMCTL, action, target.service]),
                                    lambda result: self.startup_changed(target, enabled, result))

    def startup_changed(self, target, enabled, result):
        self.startup_busy = False
        if result and result.returncode == 0:
            self.save_startup_preference(target, enabled)
        else:
            self.alert('No se pudo cambiar el arranque del servicio. Se consultará su estado actual.')
        self.refresh_status(log_status=True)

    def uninstall(self, *_):
        target = self.selected_target()
        if target in self.mount_actions or target in self.recoveries or not self.remove_mount_button.get_sensitive():
            return
        if self.confirm(f'Desactivar {self.target_label(target)}',
                        'Cierra los documentos y comprueba que finalizaron las subidas de esta conexión.'):
            self.mount_actions.add(target)
            args = ['bash', str(ROOT / 'scripts/uninstall.sh'), '--yes']
            if target.remote:
                args.extend(['--account', target.remote])
            self.async_command(args, lambda ok: self._installed(target, ok))

    def close_window(self, *_):
        if self.notifications and not self.busy:
            self.hide()
        else:
            self.exit_application()
        return True

    def exit_application(self, *_):
        if self.busy and not self.confirm('Autorización en curso', 'Cerrar cancelará la autorización. ¿Salir?'):
            return
        if self.oauth_session is not None:
            self.oauth_session.cancelled.set()
        self.destroy()

    def stop_monitoring(self, *_):
        self.closed = True
        if self.oauth_session is not None:
            self.oauth_session.cancelled.set()
        if self.monitor_source:
            GLib.source_remove(self.monitor_source)
            self.monitor_source = 0
        if self.update_source:
            GLib.source_remove(self.update_source)
            self.update_source = 0
        Gtk.StyleContext.remove_provider_for_screen(self.get_screen(), self.css)


def activate(application):
    windows = application.get_windows()
    if windows:
        window = windows[0]
    else:
        window = DriveBridge(application)
        window.show_all()
    window.present()


if __name__ == '__main__':
    app = Gtk.Application(application_id=APP_ID)
    app.connect('activate', activate)
    raise SystemExit(app.run())
