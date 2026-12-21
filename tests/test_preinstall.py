import hashlib
import io
import json
from uuid import uuid4
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent import desk, preinstall as apps
from agent.desk import status


class PreinstallTest(unittest.TestCase):
    def setUp(self):
        self.name = 'test-gmail'
        apps.STATES.clear()

    def tearDown(self):
        apps.STATES.clear()

    def test_device_actions_route_to_correct_container(self):
        uid = str(uuid4())
        name = 'gg-' + uid
        def post(action):
            data = json.dumps({'action':action,'id':uid,'resolution':'1080x1920'}).encode()
            handler = Mock(headers={'Content-Length':str(len(data))}, path='/rpc', rfile=io.BytesIO(data))
            desk.Handler.do_POST(handler)
            return handler.reply
        with patch.object(desk,'lifecycle',return_value={'running':True}) as lifecycle, \
             patch.object(apps,'schedule_defaults') as schedule:
            post('start').assert_called_once_with({'running':True})
            lifecycle.assert_called_once_with('start',name,'1080x1920',False)
            schedule.assert_called_once_with(name)
        with patch.object(desk,'containers',return_value={name:'running'}), \
             patch.object(apps,'available',return_value=True), patch.object(apps,'handle_gmail') as handle:
            for action in ('gmail-install','gmail-open'):
                post(action)
                handle.assert_called_with(name,action)

    def test_home_cell_respects_widgets_search_and_full_screen(self):
        self.assertEqual(apps.home_cell('No result found.',4,4),(2,3))
        self.assertEqual(apps.home_cell('Row: 0 cellX=0, cellY=2, spanX=3, spanY=2',4,4),(3,3))
        self.assertIsNone(apps.home_cell('Row: 0 cellX=0, cellY=1, spanX=4, spanY=3',4,4))
        with self.assertRaises(apps.AppError):
            apps.home_cell('failed to load layout',4,4)

    def test_home_icon_is_added_only_once(self):
        activity = apps.GMAIL.package + '/.ConversationListActivityGmail'
        grid = 'Row: 1 name=4_by_4, rows=4, cols=4, preview_count=1, is_default=true'
        exists = 'Row: 0 _id=6'
        absent = 'No result found.'
        with patch.object(apps,'shell',side_effect=[activity,grid,absent,absent,'',exists,activity,grid,exists]) as run:
            apps.add_home_icon(self.name)
            apps.add_home_icon(self.name)
            inserts = [c.args for c in run.call_args_list if 'insert' in c.args]
            self.assertEqual(len(inserts),1)
            self.assertIn('cellX:i:2',inserts[0])
            self.assertIn('cellY:i:3',inserts[0])
            self.assertIn('component='+activity+';end',' '.join(inserts[0]))

    def test_first_install_and_removal(self):
        with patch.object(apps,'available',return_value=True), patch.object(apps,'install') as install, \
             patch.object(apps,'add_home_icon') as add:
            install.side_effect=['installed','missing']
            apps.worker(self.name,False)
            apps.worker(self.name,False)
            add.assert_called_once_with(self.name,apps.GMAIL)

    def test_uninstalled_stays_uninstalled(self):
        with patch.object(apps, 'shell', return_value='yes') as call:
            self.assertEqual(apps.install(self.name, False), 'missing')
            self.assertEqual(call.call_count, 1)

    def test_existing_package_is_preserved(self):
        with patch.object(apps,'shell',side_effect=['', 'package:com.google.android.gm', '']) as call:
            self.assertEqual(apps.install(self.name, False), 'installed')
            self.assertIn('touch', call.call_args.args[-1])

    def test_manual_install_requires_valid_digest_and_checks_package(self):
        with tempfile.TemporaryDirectory() as path, patch.object(apps,'ROOT',Path(path)):
            apk = Path(path)/'gmail.apk'
            apk.write_bytes(b'test-apk')
            with patch.object(apps,'shell',side_effect=['yes','']):
                with self.assertRaises(apps.AppError):
                    apps.install(self.name,True)
            app = apps.App('gmail','Gmail',apps.GMAIL.package,(('gmail.apk',hashlib.sha256(b'test-apk').hexdigest()),))
            with patch.object(apps,'shell',side_effect=['yes','','Success','package:com.google.android.gm']) as call:
                self.assertEqual(apps.install(self.name,True,app), 'installed')
                self.assertIn('install',call.call_args_list[2].args)

    def test_split_commit_abandon_and_tamper(self):
        with tempfile.TemporaryDirectory() as path, patch.object(apps,'ROOT',Path(path)):
            files = []
            for filename in ['base.apk','config.zh.apk']:
                (Path(path)/filename).write_bytes(filename.encode())
                files.append((filename,hashlib.sha256(filename.encode()).hexdigest()))
            app = apps.App('test','Test','example.test',tuple(files))
            created = 'Success: created install session [1234]'
            with patch.object(apps,'shell',side_effect=[created,'Success','Success','Success']) as run:
                apps.install_files(self.name,app)
                self.assertEqual([c.args[3] for c in run.call_args_list],
                                 ['install-create','install-write','install-write','install-commit'])
                self.assertEqual(run.call_args.args[-1],'1234')
            with patch.object(apps,'shell',side_effect=[created,'Success','Failure','Success']) as run:
                with self.assertRaises(apps.AppError):
                    apps.install_files(self.name,app)
                self.assertEqual(run.call_args.args[-2:],('install-abandon','1234'))
            (Path(path)/'config.zh.apk').write_bytes(b'changed')
            with patch.object(apps,'shell') as run:
                with self.assertRaises(apps.AppError):
                    apps.install_files(self.name,app)
                run.assert_not_called()

    def test_default_apps_and_independent_markers(self):
        with patch.object(apps,'schedule') as schedule:
            apps.schedule_defaults(self.name)
            self.assertEqual([call.kwargs['app'].package for call in schedule.call_args_list],
                             ['com.google.android.gm','com.anthropic.claude','com.openai.chatgpt'])
        for app in apps.DEFAULTS:
            with patch.object(apps,'shell',return_value='yes') as run:
                self.assertEqual(apps.install(self.name,False,app),'missing')
                self.assertIn('/'+app.key+'-installed',run.call_args.args[-1])
                self.assertEqual(run.call_count,1)

    def test_concurrent_request(self):
        with patch.object(apps.App,'ready',return_value=True), patch.object(apps.threading,'Thread') as thread:
            self.assertEqual(apps.schedule(self.name), 'installing')
            self.assertEqual(apps.schedule(self.name,True), 'installing')
            thread.assert_called_once()
            apps.schedule(self.name,app=apps.CLAUDE)
            self.assertEqual(thread.call_count,2)

    def test_status_matches_exact_package(self):
        with patch('agent.desk.docker', return_value='package:com.google.android.gms\nrunning'):
            self.assertNotEqual(status(self.name,'running')['gmail'],'installed')
        with patch('agent.desk.docker', return_value='package:com.google.android.gm\nrunning'):
            self.assertEqual(status(self.name,'running')['gmail'],'installed')

    def test_no_arbitrary_activity(self):
        with patch.object(apps,'shell',side_effect=['package:com.google.android.gm','another.app/.Main']):
            with self.assertRaises(apps.AppError):
                apps.handle_gmail(self.name,'gmail-open')
