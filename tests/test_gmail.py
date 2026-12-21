import hashlib
import io
import json
from uuid import uuid4
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent import desk, gmail
from agent.desk import status


class GmailTest(unittest.TestCase):
    def setUp(self):
        self.name = 'test-gmail'
        gmail.STATES.pop(self.name, None)

    def tearDown(self):
        gmail.STATES.pop(self.name, None)

    def test_device_actions_route_to_correct_container(self):
        uid = str(uuid4())
        name = 'gg-' + uid
        def post(action):
            data = json.dumps({'action':action,'id':uid,'resolution':'1080x1920'}).encode()
            handler = Mock(headers={'Content-Length':str(len(data))}, path='/rpc', rfile=io.BytesIO(data))
            desk.Handler.do_POST(handler)
            return handler.reply
        with patch.object(desk,'lifecycle',return_value={'running':True}) as lifecycle, \
             patch.object(gmail,'schedule') as schedule:
            post('start').assert_called_once_with({'running':True})
            lifecycle.assert_called_once_with('start',name,'1080x1920',False)
            schedule.assert_called_once_with(name)
        with patch.object(desk,'containers',return_value={name:'running'}), \
             patch.object(gmail,'available',return_value=True), patch.object(gmail,'handle') as handle:
            for action in ('gmail-install','gmail-open'):
                post(action)
                handle.assert_called_with(name,action)

    def test_home_cell_respects_widgets_search_and_full_screen(self):
        self.assertEqual(gmail.home_cell('No result found.',4,4),(2,3))
        self.assertEqual(gmail.home_cell('Row: 0 cellX=0, cellY=2, spanX=3, spanY=2',4,4),(3,3))
        self.assertIsNone(gmail.home_cell('Row: 0 cellX=0, cellY=1, spanX=4, spanY=3',4,4))
        with self.assertRaises(gmail.GmailError):
            gmail.home_cell('failed to load layout',4,4)

    def test_home_icon_is_added_only_once(self):
        activity = gmail.PACKAGE + '/.ConversationListActivityGmail'
        grid = 'Row: 1 name=4_by_4, rows=4, cols=4, preview_count=1, is_default=true'
        exists = 'Row: 0 _id=6'
        absent = 'No result found.'
        with patch.object(gmail,'shell',side_effect=[activity,grid,absent,absent,'',exists,activity,grid,exists]) as run:
            gmail.add_home_icon(self.name)
            gmail.add_home_icon(self.name)
            inserts = [c.args for c in run.call_args_list if 'insert' in c.args]
            self.assertEqual(len(inserts),1)
            self.assertIn('cellX:i:2',inserts[0])
            self.assertIn('cellY:i:3',inserts[0])
            self.assertIn('component='+activity+';end',' '.join(inserts[0]))

    def test_first_install_and_removal(self):
        with patch.object(gmail,'available',return_value=True), patch.object(gmail,'install') as install, \
             patch.object(gmail,'add_home_icon') as add:
            install.side_effect=['installed','missing']
            gmail.worker(self.name,False)
            gmail.worker(self.name,False)
            add.assert_called_once_with(self.name)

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
