"""Validation, list splitting, and Python generation for Macro Maker."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

KINDS = {"click", "double_click", "screenshot", "web_screenshot", "current_web_screenshot", "current_modal_screenshot", "scroll", "page_top", "wait", "text", "hotkey", "enter", "repeat_start", "repeat_end", "current_value"}
DELIMITERS = {"comma", "space", "quote", "slash", "line"}


def split_values(raw: str, delimiter: str) -> list[str]:
    if delimiter not in DELIMITERS:
        raise ValueError("구분 방식이 올바르지 않습니다.")
    if not raw.strip():
        raise ValueError("반복할 값을 입력하세요.")
    if delimiter == "comma":
        try:
            values = [cell.strip() for row in csv.reader(io.StringIO(raw), skipinitialspace=True, strict=True) for cell in row]
        except csv.Error as error:
            raise ValueError("쉼표로 구분한 값을 읽을 수 없습니다.") from error
    elif delimiter == "space":
        values = raw.split()
    elif delimiter == "line":
        values = [value.strip() for value in raw.splitlines()]
    elif delimiter == "quote":
        matches = re.findall(r"'([^']*)'", raw)
        remainder = re.sub(r"'[^']*'", "", raw)
        values = matches if matches and not remainder.strip(" ,\n\t") else raw.split("'")
        values = [value.strip() for value in values]
    else:
        values = [value.strip() for value in raw.split("/")]
    if not values or any(not value for value in values):
        raise ValueError("비어 있는 값이 있습니다. 구분자 사이의 내용을 확인하세요.")
    return values


def validate_steps(steps: object) -> list[dict]:
    if not isinstance(steps, list):
        raise ValueError("작업 목록 형식이 올바르지 않습니다.")
    validated = []
    for number, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.get("kind") not in KINDS:
            raise ValueError(f"{number}번 작업의 종류가 올바르지 않습니다.")
        kind = step["kind"]
        clean = {"kind": kind}
        if kind in {"click", "double_click"}:
            for axis in ("x", "y"):
                if type(step.get(axis)) is not int:
                    raise ValueError(f"{number}번 작업의 좌표가 올바르지 않습니다.")
                clean[axis] = step[axis]
        elif kind == "wait":
            value = step.get("seconds")
            if type(value) not in {int, float} or not 0 < value <= 3600:
                raise ValueError(f"{number}번 작업의 대기 시간이 올바르지 않습니다.")
            clean["seconds"] = value
        elif kind == "scroll":
            amount = step.get("amount")
            if type(amount) is not int or not -100 <= amount <= 100 or amount == 0:
                raise ValueError(f"{number}번 스크롤 단계는 -100~100 사이의 0이 아닌 정수여야 합니다.")
            clean["amount"] = amount
        elif kind == "current_modal_screenshot":
            if step.get("format", "png") not in {"png", "jpg"} or any(type(step.get(axis)) is not int for axis in ("x", "y")):
                raise ValueError(f"{number}번 모달 캡처 설정이 올바르지 않습니다.")
            clean.update(format=step.get("format", "png"), x=step["x"], y=step["y"])
        elif kind == "text":
            value = step.get("value")
            if not isinstance(value, str) or not value:
                raise ValueError(f"{number}번 작업의 입력할 글자가 없습니다.")
            clean["value"] = value
        elif kind == "web_screenshot":
            browser = step.get("browser")
            url = step.get("url")
            if browser not in {"chrome", "msedge"} or not isinstance(url, str):
                raise ValueError(f"{number}번 웹페이지 캡처 설정이 올바르지 않습니다.")
            url = url.strip()
            parts = urlsplit(url)
            if parts.scheme not in {"http", "https"} or not parts.netloc:
                raise ValueError(f"{number}번 웹페이지 주소는 http:// 또는 https://로 시작해야 합니다.")
            file_format = step.get("format", "png")
            if file_format not in {"png", "jpg"}:
                raise ValueError(f"{number}번 캡처 파일 형식이 올바르지 않습니다.")
            clean.update(browser=browser, url=url, format=file_format)
        elif kind == "current_web_screenshot":
            file_format = step.get("format", "png")
            if file_format not in {"png", "jpg"}:
                raise ValueError(f"{number}번 캡처 파일 형식이 올바르지 않습니다.")
            clean["format"] = file_format
        elif kind == "hotkey":
            keys = step.get("keys")
            if not isinstance(keys, list) or not 1 <= len(keys) <= 4 or any(not isinstance(key, str) or not key for key in keys):
                raise ValueError(f"{number}번 작업의 단축키가 올바르지 않습니다.")
            clean["keys"] = keys[:]
        elif kind == "repeat_start":
            mode = step.get("mode")
            if mode == "forever":
                clean["mode"] = mode
            elif mode == "count":
                count = step.get("count")
                if type(count) is not int or not 1 <= count <= 10000:
                    raise ValueError(f"{number}번 작업의 반복 횟수가 올바르지 않습니다.")
                clean.update(mode=mode, count=count)
            elif mode == "values":
                values = step.get("values")
                if not isinstance(values, list) or not values or len(values) > 10000 or any(not isinstance(value, str) or not value for value in values):
                    raise ValueError(f"{number}번 작업의 반복 값이 올바르지 않습니다.")
                clean.update(mode=mode, values=values[:])
            else:
                raise ValueError(f"{number}번 작업의 반복 방식이 올바르지 않습니다.")
        validated.append(clean)
    return validated


def validate_structure(steps: list[dict]) -> None:
    stack = []
    for number, step in enumerate(steps, 1):
        if step["kind"] == "repeat_start":
            stack.append(step)
        elif step["kind"] == "repeat_end":
            if not stack:
                raise ValueError(f"{number}번 반복 끝에 대응하는 반복 시작이 없습니다.")
            stack.pop()
        elif step["kind"] == "current_value" and not any(item["mode"] == "values" for item in stack):
            raise ValueError(f"{number}번 현재 값 입력은 목록 반복 안에 있어야 합니다.")
    if stack:
        raise ValueError("반복 끝이 빠졌습니다.")


def describe(step: dict) -> str:
    kind = step["kind"]
    if kind in {"click", "double_click"}:
        return f"{'더블 클릭' if kind == 'double_click' else '클릭'}  ({step['x']}, {step['y']})"
    if kind == "screenshot":
        return "전체 화면 캡처 → 실행 파일 폴더/captures"
    if kind == "web_screenshot":
        name = "크롬" if step["browser"] == "chrome" else "엣지"
        return f"웹페이지 여러 장 캡처 · {name} · {step['format'].upper()} · {step['url']}"
    if kind == "current_web_screenshot":
        return f"현재 크롬·엣지 탭 여러 장 캡처 · {step['format'].upper()}"
    if kind == "current_modal_screenshot":
        return f"모달 여러 장 캡처 · ({step['x']}, {step['y']}) · {step['format'].upper()}"
    if kind == "scroll":
        return f"마우스 스크롤 · {'위' if step['amount'] > 0 else '아래'} {abs(step['amount'])}단계"
    if kind == "page_top":
        return "페이지 맨 위로 · Ctrl+Home"
    if kind == "wait":
        return f"{step['seconds']:g}초 기다리기"
    if kind == "text":
        value = step["value"].replace("\n", " ")
        return f"글자 입력  {value[:32]}{'…' if len(value) > 32 else ''}"
    if kind == "hotkey":
        return f"단축키  {' + '.join(step['keys'])}"
    if kind == "enter":
        return "엔터 키"
    if kind == "current_value":
        return "글자 입력 · 이번 목록 값"
    if kind == "repeat_end":
        return "└ 반복 끝"
    if step["mode"] == "forever":
        return "┌ 멈출 때까지 반복 · Ctrl+C로 종료"
    return f"┌ {step['count']}번 반복 시작" if step["mode"] == "count" else f"┌ 목록 반복 시작 · 값 {len(step['values'])}개"


HOTKEY_SUPPORT = '''from ctypes import windll, byref
from ctypes.wintypes import MSG

def check_stop():
    message = MSG()
    if windll.user32.PeekMessageW(byref(message), None, 0x0312, 0x0312, 1):
        raise KeyboardInterrupt

def wait_or_stop(seconds):
    deadline = time.monotonic() + seconds
    while True:
        check_stop()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.04, remaining))
'''


from capture_code import CAPTURE_SUPPORT_CODE


def render_script(steps: list[dict]) -> str:
    steps = validate_steps(steps)
    validate_structure(steps)
    lines = [
        "# Macro Maker에서 생성한 파일입니다.",
        "# 실행 중 마우스를 화면 왼쪽 위 모서리로 옮기면 중단할 수 있습니다.",
        "import time", "from pathlib import Path", "import pyautogui",
    ]
    if any(step["kind"] in {"screenshot", "web_screenshot", "current_web_screenshot", "current_modal_screenshot"} for step in steps):
        lines.append("from datetime import datetime")
    if any(step["kind"] == "web_screenshot" for step in steps):
        lines.append("from playwright.sync_api import sync_playwright")
    if any(step["kind"] in {"text", "current_value"} for step in steps):
        lines.append("import pyperclip")
    if any(step["kind"] in {"current_web_screenshot", "current_modal_screenshot", "web_screenshot"} for step in steps):
        lines.extend(CAPTURE_SUPPORT_CODE.splitlines())
    interruptible = any(step.get("mode") == "forever" for step in steps)
    if interruptible:
        lines.extend(HOTKEY_SUPPORT.splitlines())
    lines += ["", "pyautogui.FAILSAFE = True", "pyautogui.PAUSE = 0.2"]
    body_start = len(lines)
    wait = "wait_or_stop" if interruptible else "time.sleep"
    lines.append(f"{wait}(3)")
    stack: list[tuple[str, str | None]] = []
    repeat_number = 0
    for number, step in enumerate(steps, 1):
        kind = step["kind"]
        if kind == "repeat_end":
            stack.pop()
            lines += ["", "    " * len(stack) + f"# {number}. 반복 끝"]
            continue
        indent = "    " * len(stack)
        label = " ".join(describe(step).splitlines())
        lines += ["", indent + f"# {number}. {label}"]
        if interruptible:
            lines.append(indent + "check_stop()")
        if kind == "repeat_start":
            repeat_number += 1
            if step["mode"] == "forever":
                lines.append(indent + "while True:")
                stack.append(("forever", None))
            elif step["mode"] == "count":
                lines.append(indent + f"for _repeat_{repeat_number} in range({step['count']}):")
                stack.append(("count", None))
            else:
                variable = f"_value_{repeat_number}"
                lines.append(indent + f"for {variable} in {step['values']!r}:")
                stack.append(("values", variable))
            checkpoint = "check_stop()" if interruptible else "pass"
            lines.append(indent + ("    wait_or_stop(0.04)" if step["mode"] == "forever" else "    " + checkpoint))
            continue
        if kind == "click":
            lines.append(indent + f"pyautogui.click(x={step['x']}, y={step['y']})")
        elif kind == "double_click":
            lines.append(indent + f"pyautogui.doubleClick(x={step['x']}, y={step['y']}, interval=0.15)")
        elif kind == "wait":
            lines.append(indent + f"{wait}({step['seconds']!r})")
        elif kind == "scroll":
            lines.append(indent + f"pyautogui.scroll({step['amount']})")
        elif kind == "page_top":
            lines.append(indent + 'pyautogui.hotkey("ctrl", "home")')
        elif kind == "text":
            lines += [indent + f"pyperclip.copy({step['value']!r})", indent + 'pyautogui.hotkey("ctrl", "v")']
        elif kind == "current_value":
            variable = next(name for mode, name in reversed(stack) if mode == "values")
            lines += [indent + f"pyperclip.copy({variable})", indent + 'pyautogui.hotkey("ctrl", "v")']
        elif kind == "enter":
            lines.append(indent + 'pyautogui.press("enter")')
        elif kind == "hotkey":
            args = ", ".join(repr(key) for key in step["keys"])
            lines.append(indent + f"pyautogui.hotkey({args})")
        elif kind == "screenshot":
            lines += [indent + 'folder = Path(__file__).resolve().parent / "captures"', indent + "folder.mkdir(parents=True, exist_ok=True)", indent + 'image_path = folder / f"screenshot_{datetime.now():%Y%m%d_%H%M%S_%f}.png"', indent + "pyautogui.screenshot().save(image_path)"]
        elif kind == "web_screenshot":
            suffix = step["format"]
            lines += [
                indent + 'folder = Path(__file__).resolve().parent / "captures"',
                indent + "folder.mkdir(parents=True, exist_ok=True)",
                indent + 'capture_folder = folder / f"webpage_{datetime.now():%Y%m%d_%H%M%S_%f}"',
                indent + "with sync_playwright() as playwright:",
                indent + f"    browser = playwright.chromium.launch(channel={step['browser']!r}, headless=True)",
                indent + "    try:",
                indent + "        screen = pyautogui.size()",
                indent + "        page = browser.new_page(viewport={'width': screen.width, 'height': screen.height})",
                indent + f"        page.goto({step['url']!r}, wait_until='domcontentloaded', timeout=30000)",
                indent + "        page.wait_for_timeout(1000)",
                indent + f"        capture_url_pages(page, capture_folder, {suffix!r})",
                indent + "    finally:",
                indent + "        browser.close()",
            ]
        elif kind == "current_web_screenshot":
            suffix = step["format"]
            lines += [
                indent + 'folder = Path(__file__).resolve().parent / "captures"',
                indent + "folder.mkdir(parents=True, exist_ok=True)",
                indent + 'capture_folder = folder / f"webpage_{datetime.now():%Y%m%d_%H%M%S_%f}"',
                indent + f"capture_current_tab(capture_folder, {suffix!r})",
            ]
        elif kind == "current_modal_screenshot":
            suffix = step["format"]
            lines += [
                indent + 'folder = Path(__file__).resolve().parent / "captures"',
                indent + 'folder.mkdir(parents=True, exist_ok=True)',
                indent + 'capture_folder = folder / f"modal_{datetime.now():%Y%m%d_%H%M%S_%f}"',
                indent + f"capture_current_modal(capture_folder, {suffix!r}, {step['x']}, {step['y']})",
            ]
    lines += ["", 'print("매크로 실행 완료")', ""]
    if interruptible:
        body = lines[body_start:]
        lines[body_start:] = [
            "# 반복 매크로를 실행하는 동안 Ctrl+C를 중지 키로 사용합니다.",
            "if not windll.user32.RegisterHotKey(None, 1, 0x4002, ord('C')):",
            '    raise RuntimeError("Ctrl+C 중지 키를 사용할 수 없습니다. 다른 매크로를 종료한 뒤 다시 실행하세요.")',
            "try:",
            *["    " + line if line else "" for line in body],
            "except KeyboardInterrupt:",
            '    print("사용자가 매크로를 중지했습니다.")',
            "finally:",
            "    windll.user32.UnregisterHotKey(None, 1)",
            "",
        ]
    return "\n".join(lines)


def save_project(path: Path, steps: list[dict]) -> None:
    steps = validate_steps(steps)
    validate_structure(steps)
    path.write_text(json.dumps({"version": 1, "steps": steps}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_project(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("프로젝트 파일을 읽을 수 없습니다.") from error
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("지원하지 않는 프로젝트 파일입니다.")
    steps = validate_steps(data.get("steps"))
    validate_structure(steps)
    return steps
