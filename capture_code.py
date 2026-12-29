"""Self-contained helpers embedded in exported macros and frozen applications."""

CAPTURE_SUPPORT_CODE = '''
def capture_checkpoint():
    pyautogui.failSafeCheck()
    stop = globals().get("check_stop")
    if stop:
        stop()


def capture_wait(seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        capture_checkpoint()
        time.sleep(min(0.04, max(0, deadline - time.monotonic())))


def screen_signature(image):
    from PIL import Image
    w, h = image.size
    return image.crop((w // 30, h // 8, w - w // 30, h - h // 12)).resize(
        (120, 96), Image.Resampling.BOX).convert("L")


def same_screen(first, second):
    from PIL import ImageChops, ImageStat
    informative = matched = 0
    for row in range(6):
        for column in range(6):
            box = (column * 20, row * 16, (column + 1) * 20, (row + 1) * 16)
            a, b = first.crop(box), second.crop(box)
            if max(ImageStat.Stat(a).stddev[0], ImageStat.Stat(b).stddev[0]) < 3:
                continue
            informative += 1
            if ImageStat.Stat(ImageChops.difference(a, b)).mean[0] < 3:
                matched += 1
    if informative < 3:
        return ImageStat.Stat(ImageChops.difference(first, second)).mean[0] < 1
    return matched >= max(3, informative * 0.72)


def stable_screen(grab):
    # Wait for a page-sized move to finish; moving ads need not stop.
    capture_wait(0.25)
    image = grab()
    signature = screen_signature(image)
    deadline = time.monotonic() + 1.5
    stable_since = time.monotonic()
    while time.monotonic() < deadline:
        capture_wait(0.08)
        current = grab()
        sample = screen_signature(current)
        if same_screen(signature, sample):
            if time.monotonic() - stable_since >= 0.16:
                return current
        else:
            stable_since = time.monotonic()
        image, signature = current, sample
    return image


def write_capture_status(folder, files, complete, reason, **details):
    import json
    status = dict(complete=complete, reason=reason, files=files, **details)
    (folder / "capture_info.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")


def capture_screen_series(grab, scroll, verify_end, folder, file_format, max_pages=200, region=None):
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    complete, reason = False, "interrupted"
    image = stable_screen(grab)
    previous = None
    def make_signature(frame):
        if region is not None:
            frame = frame.crop(region)
        return screen_signature(frame)
    dimensions = dict(width=image.width, height=image.height, method="screen_pages")
    try:
        for _ in range(max_pages):
            capture_checkpoint()
            signature = make_signature(image)
            if previous is not None and same_screen(previous, signature):
                # Retry once so a delayed key event cannot end capture early.
                scroll()
                image = stable_screen(grab)
                signature = make_signature(image)
                if same_screen(previous, signature):
                    # Verify the end now. A reference taken before capturing
                    # becomes stale after lazy loading or sticky-header changes.
                    end_image = verify_end() if verify_end is not None else image
                    complete = same_screen(signature, make_signature(end_image)) and (verify_end is not None or len(files) > 1)
                    reason = "bottom" if complete else "scroll_stalled"
                    if complete and files:
                        # Keep the latest footer/loaded content in the last file.
                        end_image.save(folder / files[-1])
                    break
            name = f"{len(files) + 1:03d}.{file_format}"
            image.save(folder / name)
            files.append(name)
            write_capture_status(folder, files, False, "in_progress", **dimensions)
            previous = signature
            scroll()
            image = stable_screen(grab)
        else:
            reason = "page_limit"
    finally:
        write_capture_status(folder, files, complete, reason, **dimensions)
    if not complete:
        raise RuntimeError(f"{len(files)}장 저장됨: {folder}\\n페이지 끝을 확인하지 못했습니다. 브라우저 본문에 초점을 맞추고 다시 실행하세요.")
    return files


def capture_url_pages(page, folder, file_format, max_pages=200):
    folder.mkdir(parents=True, exist_ok=True)
    files, positions = [], []
    complete, reason = False, "interrupted"
    metrics = "({y: window.scrollY, height: Math.max(document.body.scrollHeight, document.documentElement.scrollHeight), viewport: innerHeight, width: innerWidth})"
    page.evaluate("window.scrollTo({top:0, behavior:'instant'})")
    try:
        for _ in range(max_pages):
            capture_checkpoint()
            page.wait_for_timeout(200)
            info = page.evaluate(metrics)
            name = f"{len(files) + 1:03d}.{file_format}"
            options = {} if file_format == "png" else {"type": "jpeg", "quality": 90}
            page.screenshot(path=str(folder / name), full_page=False, **options)
            files.append(name)
            positions.append(info)
            write_capture_status(folder, files, False, "in_progress", positions=positions, method="page_dimensions")
            # Recheck after capture: lazy-loaded content can increase the height.
            info = page.evaluate(metrics)
            if info["y"] + info["viewport"] >= info["height"] - 1:
                page.wait_for_timeout(350)
                info = page.evaluate(metrics)
                if info["y"] + info["viewport"] >= info["height"] - 1:
                    complete, reason = True, "bottom"
                    break
            target = min(info["height"] - info["viewport"], info["y"] + int(info["viewport"] * 0.85))
            page.evaluate("y => window.scrollTo({top:y, behavior:'instant'})", target)
            page.wait_for_timeout(80)
            if page.evaluate(metrics)["y"] <= info["y"]:
                reason = "scroll_stalled"
                break
        else:
            reason = "page_limit"
    finally:
        write_capture_status(folder, files, complete, reason, positions=positions, method="page_dimensions")
    if not complete:
        raise RuntimeError(f"{len(files)}장 저장됨: {folder}\\n페이지 끝을 확인하지 못했습니다. 무한 스크롤 또는 별도 스크롤 영역인지 확인하세요.")
    return files


def capture_current_tab(folder, file_format):
    import ctypes
    from ctypes import wintypes
    from PIL import ImageGrab

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    window = user32.GetForegroundWindow()
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    process = kernel32.OpenProcess(0x1000, False, process_id.value)
    if not process:
        raise RuntimeError("크롬 또는 엣지 창을 앞으로 가져오세요.")
    try:
        name = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(name))
        if not kernel32.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size)):
            raise RuntimeError("활성 브라우저를 확인할 수 없습니다.")
        if Path(name.value).name.lower() not in ("chrome.exe", "msedge.exe"):
            raise RuntimeError("크롬 또는 엣지 창을 앞으로 가져오세요.")
    finally:
        kernel32.CloseHandle(process)

    # Preserve fullscreen when the browser already occupies its monitor.
    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(MONITORINFO))
    monitor = MONITORINFO()
    monitor.cbSize = ctypes.sizeof(monitor)
    rect = wintypes.RECT()
    user32.GetWindowRect(window, ctypes.byref(rect))
    has_monitor = user32.GetMonitorInfoW(user32.MonitorFromWindow(window, 2), ctypes.byref(monitor))
    bounds = lambda r: (r.left, r.top, r.right, r.bottom)
    was_fullscreen = has_monitor and bounds(rect) == bounds(monitor.rcMonitor)
    previous_pause = pyautogui.PAUSE
    toggled = False
    pyautogui.PAUSE = 0
    try:
        if not was_fullscreen:
            pyautogui.press("f11")
            toggled = True
            capture_wait(4)
        if not user32.GetWindowRect(window, ctypes.byref(rect)):
            raise RuntimeError("브라우저 화면 크기를 확인할 수 없습니다.")
        box = bounds(rect)
        if rect.right - rect.left < 200 or rect.bottom - rect.top < 200:
            raise RuntimeError("브라우저 창을 크게 열어 주세요.")
        pyautogui.moveTo(rect.right - 24, (rect.top + rect.bottom) // 2)
        def grab():
            if user32.GetForegroundWindow() != window:
                raise RuntimeError("캡처 중 다른 창으로 전환되어 중단했습니다. 저장한 이미지는 유지됩니다.")
            return ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")
        def verify_end():
            pyautogui.hotkey("ctrl", "end")
            return stable_screen(grab)
        pyautogui.hotkey("ctrl", "home")
        capture_screen_series(grab, lambda: pyautogui.press("pgdn"), verify_end, folder, file_format)
    finally:
        try:
            if user32.GetForegroundWindow() == window:
                pyautogui.hotkey("ctrl", "home")
                if toggled:
                    pyautogui.press("f11")
        finally:
            pyautogui.PAUSE = previous_pause


def capture_current_modal(folder, file_format, x, y):
    import ctypes
    from ctypes import wintypes
    from PIL import ImageGrab

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    window = user32.GetForegroundWindow()
    rect = wintypes.RECT()
    if not user32.GetWindowRect(window, ctypes.byref(rect)):
        raise RuntimeError("브라우저 창을 확인할 수 없습니다.")
    if not (rect.left <= x < rect.right and rect.top <= y < rect.bottom):
        raise RuntimeError("선택한 모달 스크롤 위치가 현재 창 밖에 있습니다.")
    box = (rect.left, rect.top, rect.right, rect.bottom)
    previous_pause = pyautogui.PAUSE
    pyautogui.PAUSE = 0
    try:
        def grab():
            if user32.GetForegroundWindow() != window:
                raise RuntimeError("캡처 중 다른 창으로 전환되었습니다. 저장한 이미지는 유지됩니다.")
            return ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")
        pyautogui.moveTo(x, y)
        # Wheel events target the element under the pointer, including modal
        # scroll containers. F11 and page-wide keyboard commands are omitted.
        def scroll():
            pyautogui.moveTo(x, y)
            pyautogui.scroll(-5)
        local_x, local_y = x - rect.left, y - rect.top
        focus = (max(0, local_x - 240), max(0, local_y - 240),
                 min(rect.right - rect.left, local_x + 240), min(rect.bottom - rect.top, local_y + 240))
        capture_screen_series(grab, scroll, None, folder, file_format, region=focus)
    finally:
        pyautogui.PAUSE = previous_pause
'''
