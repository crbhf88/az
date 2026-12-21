import io
import struct
import unittest
from unittest.mock import patch
from agent import keyboard
from uuid import uuid4

from PIL import Image

from agent.desk import device_name, input_args, read_frame


class DeviceTest(unittest.TestCase):
    def test_names(self):
        uid = str(uuid4())
        self.assertEqual(device_name(uid), 'gg-'+uid)
        for wrong in ('other', '../path', uid+' ', None, []):
            with self.assertRaises(ValueError):
                device_name(wrong)

    def test_controls(self):
        self.assertEqual(input_args({'key':'home'}), ['keyevent','3'])
        self.assertEqual(input_args({'key':'tap','x':1,'y':2}), ['tap','1','2'])
        self.assertEqual(input_args({'key':'left'}), ['keyevent','21'])
        self.assertEqual(input_args({'key':'selectAll'}), ['keycombination','113','29'])
        for bad in ({'key':'tap','x':-1,'y':0},{'key':'text','text':'a\nb'},{'key':'invalid'}):
            with self.assertRaises(ValueError):
                input_args(bad)

    def test_text(self):
        for bad in [None, 42, '', '\0', 'a'*1025, '\x1b']:
            with self.assertRaises(keyboard.InputError):
                keyboard.validate(bad)
        with patch.object(keyboard,'shell') as shell:
            keyboard.commit('test',' $abc ')
            self.assertEqual(shell.call_args.kwargs['payload'],b'%s$abc%s\n')
            self.assertNotIn('$abc',str(shell.call_args.args))
        with patch.object(keyboard,'installed',return_value=True), patch.object(keyboard,'shell') as shell:
            shell.return_value = 'COMMITTED'
            keyboard.commit('test','中文😁%s\r\n')
            self.assertEqual(shell.call_args.kwargs['payload'],'中文😁%s\n'.encode())
            self.assertNotIn('中文',str(shell.call_args.args))
            shell.return_value = ''
            with self.assertRaises(keyboard.InputError):
                keyboard.commit('test','中文')

    def test_preview(self):
        raw = struct.pack('<IIII', 540, 960, 1, 1) + bytes(540*960*4)
        frame = Image.open(io.BytesIO(read_frame(io.BytesIO(raw), preview=True)))
        self.assertLessEqual(frame.width, 420)
        self.assertLessEqual(frame.height, 740)
        self.assertAlmostEqual(frame.width/frame.height, 540/960, places=2)

    def test_jpeg(self):
        raw = struct.pack('<IIII', 4, 3, 1, 1) + b'\xff\x00\x00\xff'*12
        frame = Image.open(io.BytesIO(read_frame(io.BytesIO(raw))))
        self.assertEqual(frame.size,(4,3))
        self.assertGreater(frame.getpixel((0,0))[0],240)
        for damaged in (raw[:-1], raw[:3], struct.pack('<IIII',99999,4,1,1)):
            with self.assertRaises(EOFError):
                read_frame(io.BytesIO(damaged))


if __name__ == '__main__':
    unittest.main()
