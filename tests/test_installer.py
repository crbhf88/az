"""Exercise the installer in a disposable site without a database or Redis."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PHP = Path(shutil.which('php') or '/usr/bin/php').resolve()
CGI = shutil.which('php-cgi') or PHP.with_name('php-cgi')


@unittest.skipUnless(Path(CGI).is_file(), 'requires php-cgi')
class InstallerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.setup_dir = self.root / 'storage/app/desk-install'
        self.setup_dir.mkdir(parents=True)
        self.ticket = self.setup_dir / 'ticket'
        self.ticket.write_text(hashlib.sha256(b'test-ticket').hexdigest())
        shutil.copy(Path(__file__).resolve().parents[1] / 'app/Installer.php', self.root)
        (self.root / 'index.php').write_text(
            "<?php require __DIR__.'/Installer.php'; (new App\\Installer(__DIR__))->dispatch();")

    def request(self, endpoint='check', token='test-ticket', https=False):
        env = dict(REQUEST_METHOD='POST', REQUEST_URI='/api/install/' + endpoint,
                   SCRIPT_FILENAME=str(self.root / 'index.php'), REDIRECT_STATUS='200',
                   REMOTE_ADDR='192.0.2.10', CONTENT_TYPE='application/json', CONTENT_LENGTH='2',
                   HTTP_X_INSTALL_TOKEN=token)
        if https:
            env['HTTPS'] = 'on'
        response = subprocess.check_output([CGI, '-n'], env=env, input='{}', text=True)
        headers, body = response.split('\n\n', 1)
        status = next((int(h.split()[1]) for h in headers.splitlines() if h.startswith('Status:')), 200)
        return status, json.loads(body)

    def test_remote_first_install(self):
        for https in (False, True):
            status, body = self.request(https=https)
            self.assertEqual(status, 200)
            self.assertIn('checks', body)
        for endpoint in ('mysql', 'redis', 'finish'):
            # An empty payload reaches input validation, never a live database.
            self.assertEqual(self.request(endpoint)[0], 422)

    def test_http_still_requires_a_fresh_ticket_and_uninstalled_site(self):
        for token in ('', 'wrong'):
            self.assertEqual(self.request(token=token)[0], 403)
        os.utime(self.ticket, (1, 1))
        self.assertEqual(self.request()[0], 403)
        os.utime(self.ticket)
        (self.setup_dir / 'installed.lock').touch()
        for endpoint in ('check', 'mysql', 'redis', 'finish'):
            self.assertEqual(self.request(endpoint)[0], 404)
