"""Offline Chrome/Edge regression for numbered screen captures.

Uses isolated headless browsers; never controls the user's open tabs.
Run: python -m unittest -v test_browser_capture
"""
import io
import time
import types
import unittest
import json
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from capture_code import CAPTURE_SUPPORT_CODE


PAGE = """<!doctype html><style>
* {box-sizing: border-box} html,body {margin:0; padding:0}
.row {height:137px; padding:18px 8%; border-bottom:3px solid #555; font:20px Arial}
.ad {position:fixed;right:28px;bottom:35px;width:110px;height:70px;
animation:blink .13s infinite alternate;background:#ff00ff}
@keyframes blink {to {background:#00cc55}}
</style><main></main><aside class="ad"></aside><script>
const main = document.querySelector('main');
for(let i=0;i<28;i++) {
 const row=document.createElement('div'); row.className='row';
 row.style.background=`hsl(${(i*71)%360} 45% ${75+(i%5)*3}%)`;
 row.innerHTML=`<b>Unique section ${i}: ${i*751}</b><p>${'Item '+i+' / '.repeat(i%9+1)}</p>`;
 main.append(row);
}
window.addEventListener('wheel', e => {
 e.preventDefault(); window.scrollBy({top:e.deltaY,behavior:'smooth'});
}, {passive:false});
</script>"""


class BrowserCaptureTests(unittest.TestCase):
    def test_multiple_screens_chrome_and_edge(self):
        with sync_playwright() as playwright:
            for channel in ("chrome", "msedge"):
                with self.subTest(browser=channel):
                    browser = playwright.chromium.launch(channel=channel, headless=True)
                    try:
                        page = browser.new_page(viewport={"width": 960, "height": 720})
                        page.set_content(PAGE)
                        helpers = {"time": time, "Path": Path, "pyautogui": types.SimpleNamespace(failSafeCheck=lambda: None)}
                        exec(CAPTURE_SUPPORT_CODE, helpers)
                        def grab():
                            return Image.open(io.BytesIO(page.screenshot())).convert("RGB")
                        # Lazy loading changes the bottom after capture starts.
                        page.evaluate('''() => {
                            let added = false;
                            window.addEventListener('scroll', () => {
                                if (!added && scrollY > 2000) {
                                    added = true;
                                    const row = document.createElement('div');
                                    row.className = 'row'; row.style.background = '#b4dfed';
                                    row.textContent = 'Dynamically loaded final section';
                                    document.querySelector('main').append(row);
                                }
                            });
                        }''')
                        def verify_end():
                            page.keyboard.press('Control+End')
                            return helpers['stable_screen'](grab)
                        positions = []
                        def scroll():
                            positions.append(page.evaluate('scrollY'))
                            page.keyboard.press('PageDown')
                        with tempfile.TemporaryDirectory() as directory:
                            folder = Path(directory)
                            files = helpers['capture_screen_series'](grab, scroll, verify_end, folder, 'png', max_pages=20)
                            last = page.evaluate('scrollY')
                            self.assertEqual(last, 29 * 137 - 720)
                            self.assertGreater(len(files), 1)
                            for a, b in zip(positions, positions[1:] + [last]):
                                self.assertLessEqual(b - a, 720, 'Content skipped between screens')
                            for name in files:
                                with Image.open(folder / name) as image:
                                    self.assertEqual(image.size, (960, 720))
                            self.assertTrue(json.loads((folder / 'capture_info.json').read_text())['complete'])
                            print(f'{channel} current tab: {len(files)} full-screen PNG files, bottom={last}')
                        with tempfile.TemporaryDirectory() as directory:
                            folder = Path(directory)
                            files = helpers['capture_url_pages'](page, folder, 'jpg', max_pages=20)
                            info = json.loads((folder / 'capture_info.json').read_text())
                            self.assertTrue(info['complete'])
                            self.assertEqual(info['positions'][0]['y'], 0)
                            last = info['positions'][-1]
                            self.assertEqual(last['y'] + last['viewport'], last['height'])
                            for a, b in zip(info['positions'], info['positions'][1:]):
                                self.assertLessEqual(b['y'] - a['y'], a['viewport'])
                            for name in files:
                                with Image.open(folder / name) as image:
                                    self.assertEqual(image.format, 'JPEG')
                            print(f'{channel} URL: {len(files)} JPEG files, page height={last["height"]}')
                    finally:
                        browser.close()


if __name__ == '__main__':
    unittest.main()


