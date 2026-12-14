import io
import json
import subprocess
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from updates import ReleaseCheckError, Version, available_release


def release(tag, draft=False, prerelease=False):
    return {'tag_name': tag, 'draft': draft, 'prerelease': prerelease}


class UpdateTests(unittest.TestCase):
    def test_preview_can_advance_to_stable_and_skips_drafts_and_current_version(self):
        entries = [release('v0.4.0-rc1', prerelease=True), release('v0.5.0', draft=True),
                   release('v0.4.0-rc2', prerelease=True), release('v0.4.0')]
        with patch('updates.urlopen', return_value=io.BytesIO(json.dumps(entries).encode())):
            self.assertEqual(available_release(Version.parse('0.4.0~rc1-2')).tag, 'v0.4.0')
        with patch('updates.urlopen', return_value=io.BytesIO(json.dumps(entries[:1]).encode())):
            self.assertIsNone(available_release(Version.parse('0.4.0~rc1-2')))

    def test_stable_ignores_previews(self):
        entries = [release('v0.6.0-rc1'), release('v0.5.0', prerelease=True),
                   release('v0.4.1')]
        with patch('updates.urlopen', return_value=io.BytesIO(json.dumps(entries).encode())):
            self.assertEqual(available_release(Version.parse('0.4.0-2')).tag, 'v0.4.1')

    def test_private_repo_uses_authenticated_cli_without_prompting(self):
        denied = HTTPError('https://api.github.com', 404, '', None, None)
        entries = [release('v0.4.0-rc2', prerelease=True)]
        result = subprocess.CompletedProcess([], 0, json.dumps(entries).encode())
        with (patch('updates.urlopen', side_effect=denied),
              patch('updates.subprocess.run', return_value=result) as run):
            update = available_release(Version.parse('0.4.0~rc1-2'))
        self.assertTrue(update.url.endswith('/releases/tag/v0.4.0-rc2'))
        self.assertEqual(run.call_args.kwargs['env']['GH_PROMPT_DISABLED'], '1')

    def test_private_repo_without_cli_shows_access_requirement(self):
        denied = HTTPError('https://api.github.com', 404, '', None, None)
        with (patch('updates.urlopen', side_effect=denied),
              patch('updates.subprocess.run', side_effect=FileNotFoundError),
              self.assertRaisesRegex(ReleaseCheckError, 'GitHub CLI')):
            available_release(Version.parse('0.4.0~rc1-2'))
