"""Exercise the installer in a disposable site without a database or Redis."""
import hashlib
import json
import os
from pathlib import Path
import pwd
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
        (self.root / 'deploy').mkdir()
        self.prepare = self.root / 'deploy/prepare-install.php'
        shutil.copy(Path(__file__).resolve().parents[1] / 'deploy/prepare-install.php', self.prepare)
        shutil.copy(Path(__file__).resolve().parents[1] / 'app/Installer.php', self.root)
        (self.root / 'index.php').write_text(
            "<?php require __DIR__.'/Installer.php'; (new App\\Installer(__DIR__))->dispatch();")

    def request(self, endpoint='check', token='test-ticket', https=False, **process):
        env = dict(REQUEST_METHOD='POST', REQUEST_URI='/api/install/' + endpoint,
                   SCRIPT_FILENAME=str(self.root / 'index.php'), REDIRECT_STATUS='200',
                   REMOTE_ADDR='192.0.2.10', CONTENT_TYPE='application/json', CONTENT_LENGTH='2',
                   HTTP_X_INSTALL_TOKEN=token)
        if https:
            env['HTTPS'] = 'on'
        response = subprocess.check_output([CGI, '-n'], env=env, input='{}', text=True, **process)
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
        status, body = self.request()
        self.assertEqual(status, 403)
        self.assertIn('已过期', body['message'])
        os.utime(self.ticket)
        (self.setup_dir / 'installed.lock').touch()
        for endpoint in ('check', 'mysql', 'redis', 'finish'):
            self.assertEqual(self.request(endpoint)[0], 404)
        result = subprocess.run([PHP, self.prepare], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)

    def test_missing_ticket(self):
        self.ticket.unlink()
        status, body = self.request()
        self.assertEqual(status, 403)
        self.assertIn('未找到', body['message'])

    @unittest.skipUnless(os.geteuid() == 0, 'requires root to reproduce legacy permissions')
    def test_root_repair_and_web_user_rotation(self):
        try:
            www = pwd.getpwnam('www')
        except KeyError:
            self.skipTest('requires the www deployment user')
        web = dict(user=www.pw_uid, group=www.pw_gid, extra_groups=[])
        self.root.chmod(0o755)
        self.setup_dir.chmod(0o700)
        self.ticket.chmod(0o600)
        status, body = self.request(**web)
        self.assertEqual(status, 403)
        self.assertIn('无法读取', body['message'])
        first = subprocess.check_output([PHP, self.prepare], text=True).splitlines()[-1]
        for path, mode in [(self.setup_dir, 0o700), (self.ticket, 0o600)]:
            self.assertEqual(path.stat().st_uid, www.pw_uid)
            self.assertEqual(path.stat().st_mode & 0o777, mode)
        self.assertEqual(self.request(token=first, **web)[0], 200)
        second = subprocess.check_output([PHP, self.prepare], text=True, **web).splitlines()[-1]
        self.assertEqual(self.request(token=first, **web)[0], 403)
        self.assertEqual(self.request(token=second, **web)[0], 200)
