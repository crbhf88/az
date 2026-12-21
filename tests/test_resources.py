import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import desk


class ResourcesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'limits.json'
        self.values = dict(max_running=3, memory_mib=2048, cpus=2, min_available_mib=1200)
        for key, value in [('LIMIT_FILE', self.file), ('CORES', 4)]:
            mock = patch.object(desk, key, value)
            mock.start()
            self.addCleanup(mock.stop)
        for key, value in [('total_mb', 8000), ('memory_mb', 1200), ('containers', {}), ('docker', '')]:
            mock = patch.object(desk, key, return_value=value)
            setattr(self, key, mock.start())
            self.addCleanup(mock.stop)

    def test_persistence_validation(self):
        self.assertEqual(desk.resources()['limits'], desk.DEFAULTS)
        desk.resources(values=self.values)
        self.assertTrue(self.file.exists())
        self.assertEqual(desk.overview([])['limit'], 3)
        for invalid in [dict(max_running=0), dict(cpus=5), dict(cpus=True), dict(extra=2),
                        dict(min_available_mib=511), dict(memory_mib=8001), dict(memory_mib='2048')]:
            with self.assertRaises((desk.Problem, ValueError)):
                desk.resources(values={**self.values, **invalid})
        self.assertEqual(desk.limits(), self.values)
        self.docker.assert_not_called()

    def test_malformed_settings_block_start_until_repaired(self):
        self.file.write_text('broken')
        self.assertTrue(desk.resources()['warning'])
        self.assertEqual(desk.overview([])['limit'], 0)
        with self.assertRaises(desk.Problem):
            desk.lifecycle('start', 'new', '720x1280')
        self.assertFalse(desk.resources(values=self.values)['warning'])

    def test_full_or_low_memory(self):
        desk.resources(values=self.values)
        for count, available, reason in [(3, 2000, '上限'), (1, 1199, '内存')]:
            self.containers.return_value = dict.fromkeys(range(count), 'running')
            self.memory_mb.return_value = available
            result = desk.lifecycle('create', 'new', '720x1280', True)
            self.assertFalse(result['running'])
            self.assertIn(reason, result['reason'])
            with self.assertRaisesRegex(desk.Problem, reason):
                desk.lifecycle('start', 'new', '720x1280')
        self.docker.assert_not_called()

    @patch.object(desk.network, 'cleanup')
    def test_creation_and_cold_start(self, cleanup):
        desk.resources(values=self.values)
        desk.lifecycle('create', 'new', '720x1280')
        args = self.docker.call_args_list[1].args
        self.assertEqual(args[args.index('--memory')+1], '2048m')
        self.assertEqual(args[args.index('--cpus')+1], '2')
        self.containers.return_value = {'old': 'exited'}
        desk.lifecycle('start', 'old', '720x1280')
        self.docker.assert_any_call('update', '--memory', '2048m', '--memory-swap', '4096m', '--cpus', '2', 'old')
        self.docker.assert_called_with('start', 'old')
        self.docker.reset_mock()
        self.containers.return_value = {'old': 'running'}
        desk.lifecycle('start', 'old', '720x1280')
        self.assertNotIn('update', [c.args[0] for c in self.docker.call_args_list])
