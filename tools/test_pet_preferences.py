"""Regression tests for the independent Windows desktop pet scripts."""

import ctypes
import io
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parent
BAD_CONFIGS = (None, '{', '[]', '{"preferences":null}', '{"preferences":{}}',
               '{"preferences":{"scale":true}}', '{"preferences":{"scale":"1.0"}}',
               '{"preferences":{"scale":0.9}}')


def load_script(name):
    with patch.object(ctypes, 'windll', SimpleNamespace(user32=object()), create=True):
        return runpy.run_path(str(TOOLS / name))['main']


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.size_main = load_script('pet-size-fix.py')
        self.watcher_main = load_script('pet-boundary.py')
        self.path = Path(self.size_main.__globals__['preferences_path'](folder.name))
        self.path.parent.mkdir(parents=True)
        self.version = 0

    def write_config(self, body):
        if body is None:
            self.path.unlink(missing_ok=True)
        else:
            self.path.write_text(body, encoding='utf-8')
            self.version += 1
            os.utime(self.path, (self.version, self.version))

    def run_cli(self, main, *args):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['script', '--data-dir', str(self.root), *args]):
            with redirect_stdout(output):
                result = main()
        return result, output.getvalue()

    def test_bad_size_config_never_reaches_window_functions(self):
        for body in BAD_CONFIGS:
            self.write_config(body)
            for args in ((), ('--size', 'large'), ('--dry-run',)):
                with self.subTest(body=body, args=args):
                    # Fake user32 has no methods: any native call fails this test.
                    result, output = self.run_cli(self.size_main, *args)
                    self.assertEqual(result, 1)
                    self.assertIn('preferences', output)

    def test_valid_size_keeps_saved_scale(self):
        self.write_config('{"preferences":{"scale":1}}')
        with patch.dict(self.size_main.__globals__, {
            'work_area': lambda: (0, 0, 1920, 1080),
            'find_pet_window': lambda: [],
        }):
            result, output = self.run_cli(self.size_main, '--dry-run')
        self.assertEqual(result, 0)
        self.assertIn('(1580, 440, 280, 540)', output)

    def test_watcher_stands_by_after_valid_config_becomes_invalid(self):
        watcher = self.watcher_main.__globals__
        for body in BAD_CONFIGS:
            with self.subTest(body=body):
                with patch.dict(watcher, {
                    'find_pet_window': lambda: [1],
                    'window_rect': lambda hwnd: (0, 0, 280, 488),
                    'log': lambda message: None,
                }):
                    watcher['PREFS_PATH'] = str(self.path)
                    self.write_config('{"preferences":{"scale":1.0}}')
                    self.assertEqual(watcher['read_scale'](), 1.0)

                    # Invalid config must return before querying or moving the window.
                    self.write_config(body)
                    for _ in range(2):
                        status, output = self.run_cli(self.watcher_main, '--once')
                        self.assertEqual(status, 0)
                        self.assertIn('standing by', output)
                    self.write_config('{"preferences":{"scale":0.5}}')
                    self.assertEqual(watcher['read_scale'](), 0.5)


if __name__ == '__main__':
    unittest.main()
