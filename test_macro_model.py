import ast
import sys
import tempfile
import types
import unittest
import threading
import contextlib
import io
import itertools
from pathlib import Path
from unittest.mock import patch

from macro_model import render_script, split_values, validate_steps, validate_structure


class MacroModelTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows global hotkey")
    def test_stop_in_wait_releases_global_hotkey(self):
        from ctypes import windll
        steps = [
            {"kind": "repeat_start", "mode": "forever"}, {"kind": "enter"},
            {"kind": "wait", "seconds": 5}, {"kind": "repeat_end"}, {"kind": "enter"},
        ]
        code = render_script(steps)
        gui = types.ModuleType("pyautogui")
        entered = threading.Event()
        presses = []
        def press(key):
            presses.append(key)
            entered.set()
        gui.press = press
        output = io.StringIO()
        with patch.dict(sys.modules, {"pyautogui": gui}), contextlib.redirect_stdout(output):
            worker = threading.Thread(target=exec, args=(code, {}), daemon=True)
            worker.start()
            self.assertTrue(entered.wait(8))
            self.assertTrue(windll.user32.PostThreadMessageW(worker.native_id, 0x0312, 1, 0))
            worker.join(1)
            self.assertFalse(worker.is_alive())
        self.assertEqual(presses, ["enter"])
        self.assertIn("중지", output.getvalue())
        self.assertTrue(windll.user32.RegisterHotKey(None, 1, 0x4002, ord("C")))
        windll.user32.UnregisterHotKey(None, 1)

    def test_value_separators(self):
        self.assertEqual(split_values("사과, 배, 포도", "comma"), ["사과", "배", "포도"])
        self.assertEqual(split_values("사과 배\n포도", "space"), ["사과", "배", "포도"])
        self.assertEqual(split_values("'사과' '배' '포도'", "quote"), ["사과", "배", "포도"])
        self.assertEqual(split_values("사과/배/포도", "slash"), ["사과", "배", "포도"])
        self.assertEqual(split_values("서울, 강남\n부산, 해운대", "line"), ["서울, 강남", "부산, 해운대"])
        with self.assertRaises(ValueError):
            split_values("사과,,포도", "comma")

    def test_list_repeat_executes_each_value_with_enter(self):
        steps = [
            {"kind": "repeat_start", "mode": "values", "values": ["사과", "배", "포도"]},
            {"kind": "click", "x": 10, "y": 20},
            {"kind": "current_value"},
            {"kind": "enter"},
            {"kind": "repeat_end"},
        ]
        code = render_script(steps)
        ast.parse(code)
        calls = []
        clipboard = types.SimpleNamespace(value="")
        gui = types.ModuleType("pyautogui")
        gui.click = lambda **kwargs: calls.append(("click", kwargs["x"], kwargs["y"]))
        gui.hotkey = lambda *keys: calls.append(("paste", clipboard.value))
        gui.press = lambda key: calls.append(("press", key))
        clip = types.ModuleType("pyperclip")
        clip.copy = lambda value: setattr(clipboard, "value", value)
        with patch.dict(sys.modules, {"pyautogui": gui, "pyperclip": clip}), patch("time.sleep"):
            exec(compile(code, "<test>", "exec"), {})
        self.assertEqual(calls, [
            ("click", 10, 20), ("paste", "사과"), ("press", "enter"),
            ("click", 10, 20), ("paste", "배"), ("press", "enter"),
            ("click", 10, 20), ("paste", "포도"), ("press", "enter"),
        ])

    def test_count_repeat_and_invalid_current_value(self):
        code = render_script([{"kind": "repeat_start", "mode": "count", "count": 4}, {"kind": "enter"}, {"kind": "repeat_end"}])
        ast.parse(code)
        with self.assertRaises(ValueError):
            validate_structure([{"kind": "current_value"}])

    def test_screenshot_is_saved_beside_script(self):
        code = render_script([{"kind": "screenshot"}])
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "macro.py"
            saved = []
            image = types.SimpleNamespace(save=lambda path: saved.append(Path(path)))
            gui = types.ModuleType("pyautogui")
            gui.screenshot = lambda: image
            with patch.dict(sys.modules, {"pyautogui": gui}), patch("time.sleep"):
                exec(compile(code, "<test>", "exec"), {"__file__": str(script)})
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].parent, script.parent / "captures")


if __name__ == "__main__":
    unittest.main()
