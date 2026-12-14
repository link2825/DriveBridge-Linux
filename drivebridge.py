#!/usr/bin/env python3
"""GdriveBridge Linux — GTK3 desktop integration for Google Drive."""
import os
import pty
import re
import select
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser

GOOGLE_CLOUD_PROJECT_URL = 'https://console.cloud.google.com/projectcreate'
GOOGLE_CLOUD_CREDENTIALS_URL = 'https://console.cloud.google.com/apis/credentials'
GOOGLE_CLOUD_API_URL = 'https://console.cloud.google.com/apis/library/drive.googleapis.com'
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GLib

ROOT = Path(__file__).resolve().parent
SERVICE = 'drivebridge-rclone.service'
APP_NAME = 'GdriveBridge Linux'
MOUNT_DIR = Path.home() / 'GoogleDrive'
THEMES = {'system': 'Automático', 'light': 'Claro', 'dark': 'Oscuro'}
URL_RE = re.compile(r'https?://(?:127\.0\.0\.1|localhost)(?::\d+)?/[^\s\x1b]*|https://accounts\.google\.com/[^\s\x1b]*')

class DriveBridge(Gtk.Window):
    def __init__(self):
        super().__init__(title=APP_NAME)
        self.set_default_size(880, 650)
        self.connect('destroy', self.on_close)
        self.master = None
        self.latest_url = None
        self.busy = False
        self.auth_proc = None
        self.cancel_auth = threading.Event()
        self.awaiting_prompt = False
        self.prompt_key = None
        self.theme_file = Path(GLib.get_user_config_dir()) / 'gdrivebridge' / 'theme'
        self.gtk_settings = self.get_settings()
        self.system_prefers_dark = self.gtk_settings.props.gtk_application_prefer_dark_theme
        self.ui()
        self.refresh_remotes()
        self.refresh_status()

    def ui(self):
        header = Gtk.HeaderBar(title=APP_NAME, show_close_button=True)
        self.set_titlebar(header)
        icon = Gtk.Image.new_from_icon_name('folder-remote-symbolic', Gtk.IconSize.BUTTON)
        header.pack_start(icon)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.add(box)
        self.pages = Gtk.Stack()
        self.pages.set_homogeneous(False)
        sidebar = Gtk.StackSidebar()
        sidebar.set_stack(self.pages)
        sidebar.get_accessible().set_name('Navegación principal')
        box.pack_start(sidebar, False, False, 0)
        box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        box.pack_start(self.pages, True, True, 0)
        self.build_home()
        self.build_connect()
        self.build_mount()
        self.build_logs()
        self.build_settings()

    def section(self, name, title, scroll=True):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=20)
        if scroll:
            container = Gtk.ScrolledWindow()
            container.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            container.add(page)
        else:
            container = page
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
        card = Gtk.Frame()
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=16)
        card.add(content)
        page.pack_start(card, False, False, 0)
        title = self.note(content, '')
        title.set_markup('<span size="x-large" weight="bold">Google Drive</span>')
        self.home_status = self.note(content, 'Montaje: estado desconocido')
        self.home_account = self.note(content, 'Conexión seleccionada: ninguna')
        self.open_drive = self.button(content, 'Abrir Google Drive', self.open_mount)
        self.open_drive.get_style_context().add_class('suggested-action')
        self.open_drive.set_sensitive(False)
        self.reconnect_drive = self.button(content, 'Reconectar', self.reconnect_from_home)
        self.reconnect_drive.set_sensitive(False)
        self.button(content, 'Diagnóstico', self.diagnose_mount)

    def open_mount(self, *_):
        try:
            Gtk.show_uri_on_window(self, MOUNT_DIR.as_uri(), Gtk.get_current_event_time())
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
        self.refresh_status()

    def build_connect(self):
        p = self.section('accounts', 'Cuentas')
        self.note(p, 'Crea una conexión con credenciales OAuth de escritorio propias.')
        self.shared_drive = Gtk.CheckButton(label='Usar unidad compartida de Google Workspace (Shared Drive)')
        p.pack_start(self.shared_drive, False, False, 0)
        self.note(p, 'Sigue los pasos en orden: crea un proyecto, habilita Drive API, configura consentimiento OAuth y genera las credenciales de escritorio.')
        self.button(p, '1. Crear proyecto nuevo en Google Cloud', self.open_google_project)
        self.button(p, '2. Habilitar Google Drive API', self.open_drive_api)
        self.button(p, '3. Configurar consentimiento OAuth', self.open_google_consent)
        self.button(p, '4. Crear Client ID y Client Secret', self.open_google_credentials)
        self.note(p, 'En Google Cloud selecciona «Crear credenciales» → «ID de cliente de OAuth» → «Aplicación de escritorio». Si te lo solicita, configura primero la pantalla de consentimiento y añade tu cuenta como usuario de prueba.')
        self.name = self.field(p, 'Nombre de la conexión', 'GoogleDrive')
        self.name.set_text('GoogleDrive')
        self.client_id = self.field(p, 'Client ID (Google Cloud)', 'ID del cliente OAuth2')
        self.client_secret = self.field(p, 'Client Secret (Google Cloud)', 'Secreto OAuth2', secret=True)
        self.note(p, 'Tus credenciales se guardan únicamente en la configuración local de rclone. No se envían a DriveBridge ni a GitHub.')
        self.build_form(p)
        self.button(p, 'Crear conexión y autorizar en Google', self.create_connection)
        self.button(p, 'Autorizar conexión existente (sin crear otra)', self.reconnect_existing)
        self.note(p, 'Si Google solicita permisos, usa el navegador. En caso de preguntas adicionales de rclone, responde abajo.')
        self.reply = self.field(p, 'Respuesta a rclone (solo si la solicita)', 'Ejemplo: y / n / 1')
        self.button(p, 'Enviar respuesta', self.send_reply)
        self.button(p, 'Cancelar autorización', self.cancel_authorization)
        self.open_btn = self.button(p, 'Abrir enlace de autorización', self.open_link)
        self.open_btn.set_sensitive(False)
        self.progress = Gtk.Spinner()
        p.pack_start(self.progress, False, False, 0)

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
        self.note(inner, 'Ubicación de montaje')
        self.mount_dir = self.field(inner, 'Carpeta de montaje (dentro de tu usuario)', '~/GoogleDrive')
        self.mount_dir.set_text('~/GoogleDrive')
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
        self.note(p, 'Selecciona la conexión autorizada y monta Google Drive en ~/GoogleDrive.')
        self.remote = Gtk.ComboBoxText()
        self.remote.get_accessible().set_name('Conexión de Google Drive')
        self.remote.connect('changed', self.update_selected_remote)
        p.pack_start(self.remote, False, False, 0)
        self.button(p, 'Actualizar conexiones', lambda *_: self.refresh_remotes())
        self.button(p, 'Comprobar acceso a Google Drive', self.check_remote)
        self.button(p, 'Instalar y activar montaje automático', self.install)
        self.button(p, 'Consultar estado', lambda *_: self.refresh_status())
        self.status = self.note(p, 'Estado: pendiente')
        self.button(p, 'Desactivar montaje', self.uninstall)
        self.note(p, 'Antes de desactivar: cierra documentos y espera a que finalicen las subidas pendientes de la caché.')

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
        self.note(page, 'Tema de la aplicación')
        theme = Gtk.ComboBoxText()
        theme.get_accessible().set_name('Tema de la aplicación')
        for mode, label in THEMES.items():
            theme.append(mode, label)
        try:
            saved = self.theme_file.read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError):
            saved = 'system'
        theme.set_active_id(saved if saved in THEMES else 'system')
        self.apply_theme(theme.get_active_id())
        theme.connect('changed', self.save_theme)
        page.pack_start(theme, False, False, 0)

    def apply_theme(self, mode):
        prefer_dark = self.system_prefers_dark if mode == 'system' else mode == 'dark'
        self.gtk_settings.props.gtk_application_prefer_dark_theme = prefer_dark

    def save_theme(self, combo):
        mode = combo.get_active_id()
        self.apply_theme(mode)
        staging = None
        try:
            self.theme_file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=self.theme_file.parent, delete=False) as file:
                staging = Path(file.name)
                file.write(mode + '\n')
            staging.replace(self.theme_file)
        except OSError as error:
            if staging is not None:
                try:
                    staging.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    self.log('No se pudo retirar el archivo temporal del tema: ' + str(cleanup_error))
            self.alert('No se pudo guardar el tema: ' + str(error))

    def update_selected_remote(self, combo):
        remote = combo.get_active_text()
        self.home_account.set_text('Conexión seleccionada: ' + (remote or 'ninguna'))
        self.reconnect_drive.set_sensitive(bool(remote))

    def sanitize(self, s):
        for secret in (self.client_secret.get_text(), self.client_id.get_text()):
            if secret:
                s = s.replace(secret, '[OCULTO]')
        s = re.sub(r'(?i)(client_secret|refresh_token|access_token|token)\s*[:=]\s*\S+', r'\1=[OCULTO]', s)
        return s

    def log(self, s):
        adj = self.log_scroll.get_vadjustment()
        at_bottom = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 45
        b = self.log_view.get_buffer()
        b.insert(b.get_end_iter(), self.sanitize(str(s)) + '\n')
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
        def worker():
            try:
                p = subprocess.run(argv, text=True, capture_output=True, timeout=timeout)
                GLib.idle_add(self.log, (p.stdout + '\n' + p.stderr).strip() or 'Proceso completado')
                if callback:
                    GLib.idle_add(callback, p.returncode == 0)
            except (OSError, subprocess.TimeoutExpired) as e:
                GLib.idle_add(self.log, str(e))
                if callback:
                    GLib.idle_add(callback, False)
        threading.Thread(target=worker, daemon=True).start()

    def refresh_remotes(self):
        selected = self.remote.get_active_text()
        self.remote.remove_all()
        if not shutil.which('rclone'):
            self.log('Falta rclone. Instala: sudo apt install rclone fuse3')
            return
        try:
            p = subprocess.run(['rclone', 'listremotes'], capture_output=True, text=True, timeout=15)
            names = [x[:-1] for x in p.stdout.splitlines() if x.endswith(':')]
            for n in names:
                self.remote.append_text(n)
            if names:
                self.remote.set_active(names.index(selected) if selected in names else 0)
            self.log('Conexiones disponibles: ' + (', '.join(names) if names else 'ninguna'))
        except (OSError, subprocess.TimeoutExpired) as e:
            self.log(str(e))

    def create_connection(self, *_):
        name = self.name.get_text().strip()
        cid = self.client_id.get_text().strip()
        secret = self.client_secret.get_text().strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', name):
            self.alert('Usa un nombre de conexión de letras, números, _ o -.')
            return
        if self.busy:
            self.alert('Ya hay una autorización en curso. Puedes cancelarla con el botón correspondiente.')
            return
        try:
            remotes = subprocess.run(['rclone', 'listremotes'], capture_output=True, text=True, timeout=15).stdout
            exists = name + ':' in remotes.splitlines()
            if exists and not self.confirm('Conexión existente', 'La conexión ya existe. ¿Reintentar su autorización sin modificar las credenciales guardadas?'):
                return
        except (OSError, subprocess.TimeoutExpired) as e:
            self.alert(str(e))
            return
        if not exists and (not cid or not secret):
            self.alert('Introduce Client ID y Client Secret de tu aplicación OAuth de escritorio.')
            return
        if not self.confirm('Crear conexión OAuth', 'rclone guardará las credenciales en ~/.config/rclone/rclone.conf. Durante la creación, los parámetros pueden ser visibles temporalmente a otros procesos del mismo usuario. ¿Continuar?'):
            return
        self.start_auth_session()
        self.log(('Reintentando autorización ' if exists else 'Creando conexión ') + name + ' (credenciales ocultas)')
        def worker():
            try:
                # Do not echo argv; client secret is a command-line parameter during creation.
                if not exists:
                    args = ['rclone', 'config', 'create', name, 'drive',
                            'client_id', cid, 'client_secret', secret, 'scope', self.scope_mode.get_active_id() or 'drive',
                            '--non-interactive']
                    p = subprocess.run(args, capture_output=True, text=True, timeout=45)
                    if p.returncode != 0:
                        GLib.idle_add(self.log, 'No se pudo crear conexión: ' + self.redact(p.stderr[-2000:]))
                        return
                GLib.idle_add(self.log, 'Conexión creada. Iniciando autorización OAuth...')
                GLib.idle_add(self.refresh_remotes)
                self.interactive_auth(name)
            except (OSError, subprocess.TimeoutExpired) as e:
                GLib.idle_add(self.log, 'Error: ' + str(e))
            finally:
                GLib.idle_add(self.finish)
        threading.Thread(target=worker, daemon=True).start()

    def start_auth_session(self):
        self.busy = True
        self.cancel_auth.clear()
        self.progress.start()
        self.latest_url = None
        self.open_btn.set_sensitive(False)

    def reconnect_existing(self, *_):
        if self.busy:
            self.alert('Ya hay una autorización en curso. Cancélala antes de reintentar.')
            return
        name = self.name.get_text().strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', name):
            self.alert('Introduce el nombre de la conexión existente.')
            return
        try:
            p = subprocess.run(['rclone', 'listremotes'], capture_output=True, text=True, timeout=15)
            if name + ':' not in p.stdout.splitlines():
                self.alert('La conexión no existe. Primero debes crearla.')
                return
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.alert(str(exc))
            return
        self.start_auth_session()
        self.log('Iniciando autorización de conexión existente: ' + name)
        def worker():
            try:
                self.interactive_auth(name)
            except Exception as exc:
                GLib.idle_add(self.log, 'Error de autorización: ' + self.redact(str(exc)))
            finally:
                GLib.idle_add(self.finish)
        threading.Thread(target=worker, daemon=True).start()

    def redact(self, text):
        # Avoid printing OAuth authorization codes, secrets, tokens or query parameters.
        text = URL_RE.sub('[ENLACE OAUTH OCULTO]', text)
        return self.sanitize(text)

    def interactive_auth(self, name):
        # rclone uses an interactive terminal. PTY avoids line-buffering and
        # lets us answer its initial 'Use auto config?' prompt automatically.
        master, slave = pty.openpty()
        p = None
        try:
            p = subprocess.Popen(['rclone', 'config', 'reconnect', name + ':'],
                                 stdin=slave, stdout=slave, stderr=slave,
                                 start_new_session=True, close_fds=True)
            os.close(slave)
            slave = -1
            self.master = master
            self.auth_proc = p
            output = ''
            auto_answered = False
            last_url = ''
            last_prompt = ''
            last_handled_at = -1
            started = time.monotonic()
            GLib.idle_add(self.log, 'Esperando solicitud OAuth de rclone…')
            while not self.cancel_auth.is_set() and time.monotonic() - started < 600:
                ready, _, _ = select.select([master], [], [], 0.3)
                if ready:
                    try:
                        chunk = os.read(master, 4096).decode('utf-8', 'replace')
                    except OSError:
                        break
                    if not chunk:
                        break
                    output = (output + chunk)[-16000:]
                    GLib.idle_add(self.log, self.redact(chunk.strip()))
                    # The PTY may split prompts across reads and rclone does not
                    # always finish prompts with a newline. Only inspect the
                    # newest prompt, and handle each prompt once by byte offset.
                    for url in URL_RE.findall(output):
                        url = url.rstrip('.,);')
                        if url != last_url:
                            last_url = url
                            GLib.idle_add(self.offer_link, url)
                    prompt_match = re.search(r'(?:y/n|yes/no|y/e/d|y/n/d|[0-9]+/[0-9]+)\s*[>:]\s*$', output, re.I)
                    if prompt_match and prompt_match.end() != last_handled_at:
                        last_handled_at = prompt_match.end()
                        # Capture the question immediately before this prompt,
                        # not the entire history (which contains older prompts).
                        before = output[:prompt_match.start()]
                        question = before.split('\n')[-7:]
                        context = '\n'.join(question)
                        if re.search(r'Use\s+auto\s+config\s*\?', context, re.I):
                            if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
                                os.write(master, b'y\n')
                                GLib.idle_add(self.log, 'Configuración automática: Sí (sesión gráfica).')
                            else:
                                GLib.idle_add(self.present_question, context + '\ny/n>')
                        elif re.search(r'Configure\s+this\s+as\s+a\s+Shared\s+Drive|Team\s+Drive', context, re.I):
                            answer = 'y' if self.drive_type.get_active_id() == 'shared' else 'n'
                            os.write(master, (answer + '\n').encode())
                            GLib.idle_add(self.log, 'Unidad compartida: ' + ('Sí' if answer == 'y' else 'No (Drive personal)'))
                        else:
                            # Never guess on destructive, security-related or
                            # unknown prompts: show a foreground GTK dialog.
                            GLib.idle_add(self.present_question, context + '\n' + prompt_match.group())
                if p.poll() is not None and not ready:
                    break
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    p.kill()
                GLib.idle_add(self.log, 'Autorización cancelada o tiempo de espera agotado.')
            elif p.returncode == 0 and not self.cancel_auth.is_set():
                # Confirm access before reporting success.
                test = subprocess.run(['rclone', 'lsf', name + ':', '--max-depth', '1'],
                                      capture_output=True, text=True, timeout=45)
                if test.returncode == 0:
                    GLib.idle_add(self.log, 'Autorización y acceso a Google Drive verificados correctamente.')
                    GLib.idle_add(self.alert, 'Google Drive autorizado correctamente. Puedes continuar en «3 · Montaje».')
                else:
                    GLib.idle_add(self.log, 'OAuth terminó, pero no se pudo verificar acceso. Revisa usuario de prueba y permisos.')
            else:
                GLib.idle_add(self.log, 'OAuth terminó con error (código %s).' % p.returncode)
        except (OSError, subprocess.TimeoutExpired) as exc:
            GLib.idle_add(self.log, 'Error OAuth: ' + self.redact(str(exc)))
        finally:
            self.master = None
            self.auth_proc = None
            self.awaiting_prompt = False
            if slave != -1:
                try: os.close(slave)
                except OSError: pass
            try: os.close(master)
            except OSError: pass

    def present_question(self, prompt):
        if not self.busy or self.cancel_auth.is_set() or self.awaiting_prompt:
            return False
        self.awaiting_prompt = True
        dialog = Gtk.Dialog(title='DriveBridge · Respuesta necesaria', transient_for=self,
                            flags=Gtk.DialogFlags.MODAL)
        dialog.add_button('Cancelar autorización', Gtk.ResponseType.CANCEL)
        dialog.add_button('Enviar respuesta', Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        label = Gtk.Label(label='rclone necesita una respuesta para continuar:')
        area.pack_start(label, False, False, 8)
        question = Gtk.Label(label=self.redact(prompt))
        question.set_line_wrap(True)
        area.pack_start(question, False, False, 6)
        entry = Gtk.Entry()
        entry.set_text('y' if 'y/n' in prompt.lower() else '')
        entry.set_activates_default(True)
        area.pack_start(entry, False, False, 8)
        dialog.show_all()
        dialog.present()
        try:
            response = dialog.run()
            if response == Gtk.ResponseType.OK:
                answer = entry.get_text().strip()
                if re.fullmatch(r'[A-Za-z0-9_-]{1,30}', answer) and self.master is not None:
                    os.write(self.master, (answer + '\n').encode())
                    self.log('Respuesta enviada a rclone.')
                else:
                    self.log('Respuesta vacía o no válida.')
            else:
                self.cancel_authorization()
        except OSError as exc:
            self.log('Error al responder: ' + str(exc))
        finally:
            dialog.destroy()
            self.awaiting_prompt = False
        return False

    def cancel_authorization(self, *_):
        if not self.busy:
            self.alert('No hay autorización en curso.')
            return
        self.cancel_auth.set()
        self.log('Cancelando autorización...')
        if self.auth_proc is not None and self.auth_proc.poll() is None:
            self.auth_proc.terminate()

    def offer_link(self, url):
        self.latest_url = url
        self.open_btn.set_sensitive(True)
        self.log('Enlace OAuth detectado. Si el navegador no se abrió, usa «Abrir enlace de autorización».')
        # rclone opens the browser itself; fallback button remains available.
        return False

    def open_google_project(self, *_):
        webbrowser.open(GOOGLE_CLOUD_PROJECT_URL)

    def open_google_consent(self, *_):
        webbrowser.open('https://console.cloud.google.com/auth/overview')

    def open_google_credentials(self, *_):
        webbrowser.open(GOOGLE_CLOUD_CREDENTIALS_URL)

    def open_drive_api(self, *_):
        webbrowser.open(GOOGLE_CLOUD_API_URL)

    def open_link(self, *_):
        if self.latest_url:
            webbrowser.open(self.latest_url)

    def send_reply(self, *_):
        if self.master is None:
            self.alert('No hay preguntas pendientes de rclone.')
            return
        answer = self.reply.get_text().strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,30}', answer):
            self.alert('Responde únicamente con una opción corta (y, n, 1, etc.).')
            return
        try:
            os.write(self.master, (answer + '\n').encode())
            self.reply.set_text('')
            self.log('Respuesta enviada.')
        except OSError as e:
            self.log(str(e))

    def finish(self):
        self.busy = False
        self.progress.stop()
        self.refresh_remotes()
        return False

    def check_remote(self, *_):
        remote = self.remote.get_active_text()
        if not remote:
            self.alert('Selecciona una conexión.')
            return
        self.log('Comprobando conexión a ' + remote + ':')
        self.async_command(['rclone', 'lsf', remote + ':', '--max-depth', '1'], timeout=60)

    def install(self, *_):
        remote = self.remote.get_active_text()
        if not remote:
            self.alert('Selecciona una conexión.')
            return
        mount = self.mount_dir.get_text().strip()
        cache = self.cache_size.get_text().strip().upper()
        mode = self.cache_mode.get_active_id() or 'full'
        if mount != '~/GoogleDrive':
            self.alert('Por seguridad, esta beta solo admite ~/GoogleDrive. La selección de otras carpetas quedará disponible tras validar la integración.')
            return
        if not re.fullmatch(r'[1-9][0-9]*[KMGTP]', cache):
            self.alert('Tamaño de caché inválido. Ejemplo: 10G.')
            return
        if self.confirm('Activar montaje automático', 'Montará ' + remote + ': en ~/GoogleDrive con caché VFS ' + mode + ' (' + cache + ').'):
            self.async_command(['bash', str(ROOT / 'scripts/install.sh'), remote, mode, cache], self._installed, timeout=90)

    def _installed(self, ok):
        self.refresh_status()
        if ok:
            self.log('Montaje automático instalado.')
        return False

    def refresh_status(self):
        try:
            p = subprocess.run(['systemctl', '--user', 'is-active', SERVICE], capture_output=True, text=True, timeout=8)
            state = p.stdout.strip() or 'desconocido'
            mount = subprocess.run(['findmnt', '-rn', '-M', str(MOUNT_DIR), '-o', 'FSTYPE'],
                                   capture_output=True, text=True, timeout=8)
            if mount.returncode not in (0, 1) or mount.stderr.strip():
                self.show_mount_status(state, 'estado desconocido')
                self.log(mount.stderr.strip() or 'No se pudo comprobar el montaje.')
                return
            mounted = mount.returncode == 0 and mount.stdout.strip() == 'fuse.rclone'
            self.show_mount_status(state, 'activo' if mounted else 'no detectado', mounted)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.show_mount_status('desconocido', 'estado desconocido')
            self.log(str(e))

    def show_mount_status(self, service, mount, mounted=False):
        label = f'Servicio: {service} · Montaje: {mount}'
        self.status.set_text(label)
        self.home_status.set_text(label)
        self.open_drive.set_sensitive(mounted)
        self.log(label)

    def uninstall(self, *_):
        if self.confirm('Desactivar montaje', 'Cierra ONLYOFFICE y asegúrate de que todas las escrituras pendientes se han subido.'):
            self.async_command(['bash', str(ROOT / 'scripts/uninstall.sh'), '--yes'], self._installed)

    def on_close(self, *_):
        if self.busy and not self.confirm('Autorización en curso', 'Cerrar cancelará la autorización. ¿Salir?'):
            return True
        if self.busy:
            self.cancel_auth.set()
            if self.auth_proc is not None and self.auth_proc.poll() is None:
                self.auth_proc.terminate()
        Gtk.main_quit()
        return False

if __name__ == '__main__':
    DriveBridge().show_all()
    Gtk.main()
