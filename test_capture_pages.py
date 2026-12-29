import ast
import json
import random
import tempfile
import time
import types
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from capture_code import CAPTURE_SUPPORT_CODE
from macro_model import render_script, validate_steps


class CapturePagesTests(unittest.TestCase):
    def helpers(self):
        namespace = {'time': time, 'Path': Path,
                     'pyautogui': types.SimpleNamespace(failSafeCheck=lambda: None)}
        exec(CAPTURE_SUPPORT_CODE, namespace)
        namespace['stable_screen'] = lambda grab: grab()
        return namespace

    def test_numbered_full_frames_and_last_page_in_both_formats(self):
        page = Image.frombytes('RGB', (120, 1800), random.Random(5).randbytes(120 * 1800 * 3))
        for suffix in ('png', 'jpg'):
            with self.subTest(format=suffix), tempfile.TemporaryDirectory() as directory:
                helpers = self.helpers()
                position = [0]
                def grab():
                    return page.crop((0, position[0], 120, position[0] + 600))
                def scroll():
                    position[0] = min(position[0] + 500, 1200)
                folder = Path(directory) / 'capture'
                verified = []
                def verify_end():
                    verified.append(position[0])
                    return page.crop((0, 1200, 120, 1800))
                files = helpers['capture_screen_series'](grab, scroll, verify_end, folder, suffix)
                self.assertEqual(verified, [1200])
                self.assertEqual(files, [f'{n:03d}.{suffix}' for n in range(1, 5)])
                for name in files:
                    with Image.open(folder / name) as image:
                        self.assertEqual(image.size, (120, 600))
                info = json.loads((folder / 'capture_info.json').read_text())
                self.assertTrue(info['complete'])
                self.assertEqual(position[0], 1200)
                if suffix == 'png':
                    with Image.open(folder / files[-1]) as last:
                        self.assertEqual(last.tobytes(), grab().tobytes())

    def test_single_screen_page(self):
        image = Image.new('RGB', (300, 600), 'white')
        helpers = self.helpers()
        with tempfile.TemporaryDirectory() as directory:
            files = helpers['capture_screen_series'](lambda: image, lambda: None, lambda: image, Path(directory), 'png')
            self.assertEqual(files, ['001.png'])

    def test_stalled_input_is_not_reported_as_complete(self):
        helpers = self.helpers()
        first = Image.new('RGB', (300, 600), 'white')
        end = Image.new('RGB', (300, 600), 'black')
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with self.assertRaises(RuntimeError):
                helpers['capture_screen_series'](lambda: first, lambda: None, lambda: end, folder, 'png')
            self.assertTrue((folder / '001.png').exists())
            self.assertFalse((folder / '002.png').exists())
            info = json.loads((folder / 'capture_info.json').read_text())
            self.assertFalse(info['complete'])
            self.assertEqual(info['reason'], 'scroll_stalled')

    def test_interrupt_keeps_already_saved_images(self):
        helpers = self.helpers()
        first = Image.new('RGB', (300, 600), 'white')
        end = Image.new('RGB', (300, 600), 'black')
        def interrupted():
            raise KeyboardInterrupt
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with self.assertRaises(KeyboardInterrupt):
                helpers['capture_screen_series'](lambda: first, interrupted, lambda: end, folder, 'png')
            self.assertTrue((folder / '001.png').exists())
            self.assertFalse(json.loads((folder / 'capture_info.json').read_text())['complete'])

    def test_animated_small_region_does_not_look_like_new_page(self):
        helpers = self.helpers()
        first = Image.frombytes('RGB', (600, 900), random.Random(2).randbytes(600 * 900 * 3))
        second = first.copy()
        ImageDraw.Draw(second).rectangle((450, 300, 570, 400), fill='red')
        signature = helpers['screen_signature']
        self.assertTrue(helpers['same_screen'](signature(first), signature(second)))

    def test_generated_scripts_and_existing_projects(self):
        self.assertEqual(validate_steps([{'kind': 'current_web_screenshot'}])[0]['format'], 'png')
        for kind in ('current_web_screenshot', 'web_screenshot'):
            step = {'kind': kind, 'format': 'jpg'}
            if kind == 'web_screenshot':
                step.update(url='https://example.com', browser='chrome')
            code = render_script([step])
            ast.parse(code)
            self.assertIn("'jpg'", code)
            self.assertNotIn('full_page=True', code)
            self.assertNotIn('estimate_scroll_shift', code)

    def test_scroll_and_top_actions_generate_expected_keys(self):
        steps = [{'kind': 'scroll', 'amount': -5}, {'kind': 'page_top'}]
        code = render_script(steps)
        self.assertIn('pyautogui.scroll(-5)', code)
        self.assertIn('pyautogui.hotkey("ctrl", "home")', code)
        with self.assertRaises(ValueError):
            validate_steps([{'kind': 'scroll', 'amount': 0}])
        modal = render_script([{'kind': 'current_modal_screenshot', 'format': 'png', 'x': 500, 'y': 400}])
        ast.parse(modal)
        self.assertIn("capture_current_modal(capture_folder, 'png', 500, 400)", modal)


if __name__ == '__main__':
    unittest.main()
