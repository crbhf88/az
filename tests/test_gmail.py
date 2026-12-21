import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import gmail
from agent.desk import status


class GmailTest(unittest.TestCase):
    def setUp(self):
        self.name = 'test-gmail'
        gmail.STATES.pop(self.name, None)

    def tearDown(self):
        gmail.STATES.pop(self.name, None)

    def test_uninstalled_stays_uninstalled(self):
        with patch.object(gmail, 'shell', return_value='yes') as call:
            self.assertEqual(gmail.install(self.name, False), 'missing')
            self.assertEqual(call.call_count, 1)

    def test_existing_package_is_preserved(self):
        with patch.object(gmail,'shell',side_effect=['', 'package:com.google.android.gm', '']) as call:
            self.assertEqual(gmail.install(self.name, False), 'installed')
            self.assertIn('touch', call.call_args.args[-1])

    def test_manual_install_requires_valid_digest_and_checks_package(self):
        with tempfile.TemporaryDirectory() as path, patch.object(gmail,'APK',Path(path)/'mail.apk'):
            gmail.APK.write_bytes(b'test-apk')
            with patch.object(gmail,'shell',side_effect=['yes','']):
                with self.assertRaises(gmail.GmailError):
                    gmail.install(self.name,True)
            with patch.object(gmail,'DIGEST',hashlib.sha256(b'test-apk').hexdigest()), \
                 patch.object(gmail,'shell',side_effect=['yes','','Success','package:com.google.android.gm']) as call:
                self.assertEqual(gmail.install(self.name,True), 'installed')
                self.assertIn('install',call.call_args_list[2].args)

    def test_concurrent_request(self):
        with patch.object(gmail, 'APK', Path(__file__)), patch.object(gmail.threading,'Thread') as thread:
            self.assertEqual(gmail.schedule(self.name), 'installing')
            self.assertEqual(gmail.schedule(self.name,True), 'installing')
            thread.assert_called_once()

    def test_status_matches_exact_package(self):
        with patch('agent.desk.docker', return_value='package:com.google.android.gms\nrunning'):
            self.assertNotEqual(status(self.name,'running')['gmail'],'installed')
        with patch('agent.desk.docker', return_value='package:com.google.android.gm\nrunning'):
            self.assertEqual(status(self.name,'running')['gmail'],'installed')

    def test_no_arbitrary_activity(self):
        with patch.object(gmail,'shell',side_effect=['package:com.google.android.gm','another.app/.Main']):
            with self.assertRaises(gmail.GmailError):
                gmail.handle(self.name,'gmail-open')
