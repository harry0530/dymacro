import io
import json
import tempfile
import time
import types
import unittest
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from capture_code import CAPTURE_SUPPORT_CODE


class ModalCaptureTests(unittest.TestCase):
    def test_mouse_scroll_moves_modal_not_page(self):
        html = '''<style>body{height:3000px}.shade{position:fixed;inset:0;background:#8888}
        .modal{position:fixed;left:180px;top:70px;width:600px;height:540px;overflow:auto;background:white}
        .row{height:170px;border-bottom:4px solid black;font:24px Arial}</style>
        <div class=shade></div><div class=modal></div><script>
        document.querySelector('.modal').innerHTML = Array.from({length:18},(_,i)=>
            `<div class=row>Modal section ${i}</div>`).join('');</script>'''
        with sync_playwright() as playwright:
            for channel in ('chrome', 'msedge'):
                with self.subTest(channel=channel):
                    browser = playwright.chromium.launch(channel=channel, headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 960, 'height': 720})
                        page.set_content(html)
                        page.mouse.move(500, 350)
                        namespace = {'time': time, 'Path': Path,
                                     'pyautogui': types.SimpleNamespace(failSafeCheck=lambda: None)}
                        exec(CAPTURE_SUPPORT_CODE, namespace)
                        def grab():
                            return Image.open(io.BytesIO(page.screenshot())).convert('RGB')
                        def scroll():
                            page.mouse.wheel(0, 400)
                        with tempfile.TemporaryDirectory() as directory:
                            folder = Path(directory)
                            files = namespace['capture_screen_series'](grab, scroll, None, folder, 'png', max_pages=20,
                                                                       region=(260, 110, 740, 590))
                            self.assertGreater(len(files), 2)
                            self.assertLessEqual(page.evaluate('scrollY'), 800)
                            self.assertTrue(page.evaluate("""() => { const modal=document.querySelector('.modal');
                                return modal.scrollTop === modal.scrollHeight - modal.clientHeight }"""))
                            self.assertTrue(json.loads((folder/'capture_info.json').read_text())['complete'])
                    finally:
                        browser.close()
