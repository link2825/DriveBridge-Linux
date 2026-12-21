"""rclone configuration and desktop OAuth, independent of GTK."""
import base64
import http.client
import json
import os
from pathlib import Path
import pty
from queue import Empty, SimpleQueue
import re
import secrets
import select
import subprocess
import tempfile
from threading import Event
import time

def dashboard_command(argv, timeout=8):
    try:
        return subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None


def create_drive_remote(name, client_id, client_secret, scope):
    """Send configuration to rclone over a short-lived authenticated loopback connection."""
    user = 'drivebridge'
    password = secrets.token_urlsafe(32)
    auth = base64.b64encode(f'{user}:{password}'.encode()).decode('ascii')
    env = dict(os.environ, RCLONE_RC_USER=user, RCLONE_RC_PASS=password)
    argv = ['rclone', 'rcd', '--rc-addr=127.0.0.1:0', '--rc-no-auth=false',
            '--rc-serve=false', '--rc-web-gui=false', '--ask-password=false',
            '--log-level=NOTICE', '--log-file=']
    with tempfile.TemporaryFile() as startup:
        with subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=startup) as process:
            try:
                deadline = time.monotonic() + 8
                while process.poll() is None and time.monotonic() < deadline:
                    log = os.pread(startup.fileno(), 16_384, 0)
                    address = re.search(rb'Serving remote control on http://127\.0\.0\.1:(\d+)/', log)
                    if address:
                        break
                    time.sleep(0.05)
                else:
                    return False

                def call(command, payload):
                    connection = http.client.HTTPConnection('127.0.0.1', int(address[1]), timeout=15)
                    try:
                        connection.request('POST', command, json.dumps(payload), {
                            'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json',
                        })
                        response = connection.getresponse()
                        return json.load(response) if response.status == 200 else None
                    finally:
                        connection.close()

                remotes = call('/config/listremotes', {})
                if not remotes or name in remotes['remotes']:
                    return False
                return call('/config/create', {
                    'name': name, 'type': 'drive',
                    'parameters': {'client_id': client_id, 'client_secret': client_secret, 'scope': scope},
                    'opt': {'nonInteractive': True},
                }) is not None
            finally:
                process.kill()


def read_desktop_credentials(path):
    with open(path, 'rb') as file:
        payload = file.read(65_537)
    if len(payload) > 65_536:
        raise ValueError('El archivo OAuth supera los 64 KiB.')
    data = json.loads(payload)
    installed = data.get('installed') if isinstance(data, dict) else None
    if not isinstance(installed, dict):
        raise ValueError('El JSON debe corresponder a una aplicación OAuth de escritorio.')
    client_id = installed.get('client_id')
    client_secret = installed.get('client_secret')
    if not (isinstance(client_id, str) and client_id.endswith('.apps.googleusercontent.com')
            and isinstance(client_secret, str) and client_secret.strip()):
        raise ValueError('El JSON no contiene las credenciales de escritorio esperadas.')
    project = installed.get('project_id')
    if not isinstance(project, str) or not re.fullmatch(r'[a-z][a-z0-9-]{4,28}[a-z0-9]', project):
        project = None
    return client_id, client_secret, project


def drive_access_error(name):
    result = dashboard_command(['rclone', 'lsf', '--ask-password=false', '--max-depth', '1', '--', name + ':'], 45)
    if result and result.returncode == 0:
        return None
    detail = result.stderr.casefold() if result else ''
    if 'service_disabled' in detail or 'accessnotconfigured' in detail:
        return 'Habilita Google Drive API en el paso 3. Después pulsa Verificar acceso.'
    if 'invalid_grant' in detail:
        return 'Google rechazó el acceso guardado. Pulsa Volver a autorizar para renovar el permiso.'
    return 'No se pudo leer Drive. Comprueba tu conexión y que autorizaste con la cuenta propietaria del cliente.'


class OAuthSession:
    """Own the terminal and child process on one worker thread."""

    def __init__(self):
        self.cancelled = Event()
        self.replies = SimpleQueue()

    def send(self, answer):
        if self.cancelled.is_set() or not re.fullmatch(r'[A-Za-z0-9_-]{1,30}', answer):
            return False
        self.replies.put(answer)
        return True

    def run(self, name, manual, shared, notify):
        with tempfile.TemporaryDirectory(prefix='gdrive-oauth-') as folder:
            env = os.environ.copy()
            if manual:
                # rclone 1.60's reconnect launches xdg-open and has no
                # --auth-no-open-browser flag (only authorize has it).
                Path(folder, 'xdg-open').symlink_to('/bin/true')
                env['PATH'] = folder + os.pathsep + env.get('PATH', os.defpath)
            return self._run(name, env, shared, notify)

    def _run(self, name, env, shared, notify):
        prompt_re = re.compile(r'(?:y/n|yes/no|y/e/d|y/n/d|[0-9]+/[0-9]+)\s*[>:]\s*$', re.I)
        url_re = re.compile(r'http://(?:127\.0\.0\.1|localhost):[0-9]+/auth\?state=[A-Za-z0-9_%.-]+(?=\s)')
        master, slave = pty.openpty()
        process = None
        output, last_url = '', ''
        received, last_prompt = 0, -1
        stopped = consent_received = False
        try:
            process = subprocess.Popen(['rclone', 'config', 'reconnect', name + ':', '--ask-password=false'],
                                       env=env, stdin=slave, stdout=slave, stderr=slave,
                                       start_new_session=True, close_fds=True)
            os.close(slave)
            slave = None
            deadline = time.monotonic() + 600
            while not self.cancelled.is_set() and time.monotonic() < deadline:
                try:
                    answer = self.replies.get_nowait()
                except Empty:
                    pass
                else:
                    os.write(master, (answer + '\n').encode())
                ready, _, _ = select.select([master], [], [], .25)
                if not ready:
                    if process.poll() is not None:
                        break
                    continue
                try:
                    chunk = os.read(master, 4096).decode('utf-8', 'replace')
                except OSError:
                    chunk = ''
                if not chunk:
                    stopped = True
                    break
                received += len(chunk)
                output = (output + chunk)[-16000:]
                for url in url_re.findall(output):
                    if url != last_url:
                        last_url = url
                        notify('link', url)
                if not consent_received and re.search(r'\bGot code\b', output, re.I):
                    consent_received = True
                    notify('consent-received', None)
                prompt = prompt_re.search(output)
                offset = received - len(output)
                if not prompt or offset + prompt.end() == last_prompt:
                    continue
                context_start = max(0, last_prompt - offset)
                context = '\n'.join(output[context_start:prompt.start()].splitlines()[-8:])
                last_prompt = offset + prompt.end()
                if re.search(r'Use\s+auto\s+config|Use web browser to automatically authenticate', context, re.I):
                    # Both UI modes use loopback; manual mode only changes who
                    # opens the link, not the OAuth redirect mechanism.
                    self.send('y')
                elif re.search(r'Configure\s+this\s+as\s+a\s+(?:Shared|Team)\s+Drive', context, re.I):
                    if shared is None:
                        notify('shared-drive', None)
                    else:
                        self.send('y' if shared else 'n')
                else:
                    notify('question', self._question(context, prompt.group().strip()))
            if stopped and not self.cancelled.is_set():
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            if self.cancelled.is_set() or process.poll() is None:
                return 'La autorización no terminó. Puedes volver a intentarla.'
            if process.returncode == 0:
                return None
            if 'client_user_mismatch' in output.casefold():
                return 'Autoriza con la misma cuenta de Google que creó el cliente Personal.'
            return f'rclone terminó la autorización con código {process.returncode}.'
        except OSError:
            return 'No se pudo completar la comunicación con rclone.'
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if slave is not None:
                os.close(slave)
            os.close(master)

    @staticmethod
    def _question(context, options):
        if re.search(r'refresh|token already exists', context, re.I):
            title = '¿Renovar la autorización que ya existe?'
        elif re.search(r'config_team_drive|Shared Drive|Team Drive', context, re.I):
            title = 'Elige la unidad compartida de Google Workspace.'
            # Only numbered menu labels are presented. The full PTY transcript
            # can contain authorization links or credentials and is never shown.
            choices = re.findall(r'^\s*(\d+)[) /-]+([^\r\n]+)$', context, re.M)
            labels = [f'{number} · {label[:140]}' for number, label in choices
                      if not re.search(r'https?://|token|secret|password|GOCSPX|ya29\.', label, re.I)]
            if labels:
                title += '\n' + '\n'.join(labels)
        else:
            title = 'rclone solicita una opción para continuar.'
        return title, options
