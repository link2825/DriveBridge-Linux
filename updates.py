"""Version metadata and checks for published GitHub releases."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


REPOSITORY = 'link2825/DriveBridge-Linux'
RELEASES_URL = f'https://github.com/{REPOSITORY}/releases'
RELEASES_API = f'https://api.github.com/repos/{REPOSITORY}/releases'
CHECK_INTERVAL = 24 * 60 * 60
PAGE_SIZE = 50
MAX_PAGES = 4
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
VERSION_PATTERN = re.compile(
    r'v?(\d+)\.(\d+)\.(\d+)(?:[-~]?(alpha|beta|rc)[.-]?(\d+))?(?:-\d+)?',
    re.IGNORECASE | re.ASCII,
)
CHANNELS = {'alpha': 0, 'beta': 1, 'rc': 2, 'stable': 3}


@dataclass(frozen=True, order=True)
class Version:
    number: tuple[int, int, int]
    stage: int
    revision: int = 0

    @classmethod
    def parse(cls, text):
        if not isinstance(text, str) or len(text) > 48:
            return None
        match = VERSION_PATTERN.fullmatch(text.strip())
        if not match:
            return None
        major, minor, patch, channel, revision = match.groups()
        return cls((int(major), int(minor), int(patch)),
                   CHANNELS[channel.lower() if channel else 'stable'], int(revision or 0))

    @property
    def stable(self):
        return self.stage == CHANNELS['stable']


def installed_version(root):
    try:
        text = (root / 'version').read_text(encoding='utf-8').strip()
    except FileNotFoundError:
        try:
            changelog = (root / 'debian' / 'changelog').read_text(encoding='utf-8')
        except (OSError, UnicodeError):
            return None
        match = re.match(r'^[\w+-]+ \(([^()]+)\)', changelog)
        text = match.group(1) if match else ''
    except (OSError, UnicodeError):
        return None
    return text if Version.parse(text) else None


@dataclass(frozen=True)
class Release:
    tag: str
    version: Version

    @property
    def url(self):
        return f'{RELEASES_URL}/tag/{quote(self.tag, safe="")}'


class ReleaseCheckError(Exception):
    """The list of releases could not be checked."""


def release_page(query, use_cli):
    headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    if use_cli:
        command = ['gh', 'api', '--hostname', 'github.com', '--method', 'GET']
        for name, value in headers.items():
            command.extend(['-H', f'{name}: {value}'])
        command.append(f'repos/{REPOSITORY}/releases?{query}')
        try:
            result = subprocess.run(command, check=True, timeout=8, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env={**os.environ, 'GH_PROMPT_DISABLED': '1',
                                         'GH_NO_UPDATE_NOTIFIER': '1'})
        except (OSError, subprocess.SubprocessError):
            raise ReleaseCheckError('Para consultar el repositorio privado, inicia sesión en '
                                    'GitHub CLI con una cuenta que tenga acceso.') from None
        return result.stdout
    headers['User-Agent'] = 'GdriveBridge-Linux'
    with urlopen(Request(f'{RELEASES_API}?{query}', headers=headers), timeout=8) as response:
        return response.read(MAX_RESPONSE_BYTES + 1)


def available_release(current):
    latest = None
    use_cli = False
    try:
        for page in range(1, MAX_PAGES + 1):
            query = f'per_page={PAGE_SIZE}&page={page}'
            try:
                raw = release_page(query, use_cli)
            except HTTPError as error:
                if error.code not in (401, 404):
                    raise
                error.close()
                use_cli = True
                raw = release_page(query, use_cli)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError
            releases = json.loads(raw)
            if not isinstance(releases, list):
                raise ValueError
            for entry in releases:
                if not isinstance(entry, dict) or entry.get('draft') is not False:
                    continue
                tag = entry.get('tag_name')
                version = Version.parse(tag)
                if not version or version <= current:
                    continue
                if current.stable and (not version.stable or entry.get('prerelease') is not False):
                    continue
                if latest is None or version > latest.version:
                    latest = Release(tag, version)
            if len(releases) < PAGE_SIZE:
                break
    except HTTPError as error:
        if error.code in (403, 429):
            message = 'GitHub limitó la consulta. Vuelve a intentarlo más tarde.'
        else:
            message = 'GitHub no devolvió la lista de versiones.'
        error.close()
        raise ReleaseCheckError(message) from None
    except (URLError, OSError, ValueError):
        raise ReleaseCheckError('No se pudo consultar la lista de versiones en GitHub.') from None
    return latest
