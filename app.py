"""Button driven desktop macro builder."""

from __future__ import annotations

import importlib.util
import contextlib
import copy
import io
import queue
import sys
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from macro_model import describe, load_project, render_script, save_project, split_values, validate_steps, validate_structure


class MacroMaker(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.steps: list[dict] = []
        self.project_path: Path | None = None
        self.dirty = False
        self.history: list[list[dict]] = []
        self.runner: threading.Thread | None = None
        self.run_result: queue.Queue[tuple[bool, str]] = queue.Queue()

        self.title("Macro Maker · 쉬운 업무 매크로")
        self.geometry("1230x720")
        self.minsize(960, 570)
        self.configure(bg="#f3f6fb")
        self._make_style()
        self._make_ui()
        self._refresh()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Control-s>", lambda event: self.save_project())
        self.bind("<Control-n>", lambda event: self.new_project())
        self.bind("<Control-o>", lambda event: self.open_project())
        self.bind("<Control-z>", lambda event: self.undo())

    def _make_style(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background="#f3f6fb")
        style.configure("TLabel", background="#f3f6fb", foreground="#243047", font=("Malgun Gothic", 10))
        style.configure("Title.TLabel", font=("Malgun Gothic", 20, "bold"))
        style.configure("Hint.TLabel", foreground="#64748b", font=("Malgun Gothic", 9))
        style.configure("TButton", font=("Malgun Gothic", 10), padding=(10, 8))
        style.configure("Action.TButton", font=("Malgun Gothic", 10, "bold"), padding=(10, 10))
        style.configure("Treeview", rowheight=36, font=("Malgun Gothic", 10))
        style.configure("Treeview.Heading", font=("Malgun Gothic", 10, "bold"))

    def _make_ui(self) -> None:
        header = ttk.Frame(self, padding=(24, 18, 24, 8))
        header.pack(fill="x")
        ttk.Label(header, text="Macro Maker", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="버튼을 눌러 작업을 순서대로 추가하세요. 오른쪽에서 생성된 코드를 볼 수 있습니다.", style="Hint.TLabel").pack(anchor="w", pady=(4, 0))

        toolbar = ttk.Frame(self, padding=(24, 4, 24, 12))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="새 프로젝트", command=self.new_project).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="프로젝트 열기", command=self.open_project).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="프로젝트 저장", command=self.save_project).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="↶ 편집 취소", command=self.undo).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="파이썬 파일 저장", command=self.export_script).pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="▶ 실행", style="Action.TButton", command=self.run_macro).pack(side="right")

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=24, pady=(0, 12))

        action_frame = ttk.Frame(body, padding=(0, 6, 12, 0))
        body.add(action_frame, weight=1)
        ttk.Label(action_frame, text="1. 작업 추가", font=("Malgun Gothic", 12, "bold")).pack(anchor="w", pady=(0, 8))
        tabs = ttk.Notebook(action_frame)
        tabs.pack(fill="both", expand=True)
        basic = ttk.Frame(tabs, padding=(8, 10))
        repeats = ttk.Frame(tabs, padding=(8, 10))
        captures = ttk.Frame(tabs, padding=(8, 10))
        tabs.add(basic, text="기본 작업")
        tabs.add(repeats, text="반복 작업")
        tabs.add(captures, text="캡처")
        self.action_tabs = tabs
        for label, callback in (
            ("📍 여기 클릭", lambda: self.capture_click(False)),
            ("📍 여기 더블 클릭", lambda: self.capture_click(True)),
            ("⌨ 글자 입력", self.add_text),
            ("↵ 엔터 키", lambda: self._add({"kind": "enter"})),
            ("⌨ 단축키", self.add_hotkey),
            ("↕ 마우스 스크롤", self.add_scroll),
            ("⬆ 페이지 맨 위로", lambda: self._add({"kind": "page_top"})),
            ("⏱ 기다리기", self.add_wait),
        ):
            ttk.Button(basic, text=label, command=callback).pack(fill="x", pady=(0, 7))
        ttk.Label(basic, text="클릭 위치는 창이 숨겨진 뒤 3초 안에\n마우스를 옮겨 저장합니다.", style="Hint.TLabel", justify="left").pack(anchor="w", pady=(10, 0))
        for label, callback in (
            ("정한 횟수만큼 반복", self.add_count_repeat),
            ("목록 값을 하나씩 입력", self.add_values_repeat),
            ("멈출 때까지 반복", lambda: self._insert_repeat({"kind": "repeat_start", "mode": "forever"})),
        ):
            ttk.Button(repeats, text=label, command=callback).pack(fill="x", pady=(0, 7))
        ttk.Label(repeats, text="들여쓴 작업이 함께 반복됩니다.\n반복 뒤에 한 번만 할 작업은\n‘반복 끝’을 선택한 뒤 추가하세요.", style="Hint.TLabel", justify="left").pack(anchor="w", pady=(10, 0))
        ttk.Button(captures, text="현재 화면 캡처", command=lambda: self._add({"kind": "screenshot"})).pack(fill="x", pady=(0, 8))
        ttk.Button(captures, text="열려 있는 탭 여러 장 캡처", command=self.add_current_web_screenshot).pack(fill="x", pady=(0, 8))
        ttk.Button(captures, text="열려 있는 모달 여러 장 캡처", command=self.add_current_modal_screenshot).pack(fill="x", pady=(0, 8))
        ttk.Button(captures, text="주소로 여러 장 캡처", command=self.add_web_screenshot).pack(fill="x", pady=(0, 8))
        ttk.Label(captures, text="열려 있는 탭을 캡처할 때는 실행 전\n크롬·엣지 탭을 앞으로 가져오세요.\n이미지는 captures 폴더에 저장됩니다.", style="Hint.TLabel", justify="left").pack(anchor="w", pady=(10, 0))

        steps_frame = ttk.Frame(body, padding=(4, 6, 12, 0))
        body.add(steps_frame, weight=2)
        ttk.Label(steps_frame, text="2. 실행 순서", font=("Malgun Gothic", 12, "bold")).pack(anchor="w", pady=(0, 12))
        tree_box = ttk.Frame(steps_frame)
        tree_box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_box, columns=("number", "action"), show="headings", selectmode="browse")
        self.tree.heading("number", text="순서")
        self.tree.heading("action", text="작업")
        self.tree.column("number", width=55, stretch=False, anchor="center")
        self.tree.column("action", width=300)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", lambda event: self.edit_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda event: self._update_insertion_hint())
        self.insertion_hint = tk.StringVar(value="새 작업은 맨 끝에 추가됩니다.")
        ttk.Label(steps_frame, textvariable=self.insertion_hint, style="Hint.TLabel").pack(anchor="w", pady=(8, 0))
        row = ttk.Frame(steps_frame)
        row.pack(fill="x", pady=(8, 0))
        for label, callback in (("↑ 위로", lambda: self.move(-1)), ("↓ 아래로", lambda: self.move(1)), ("수정", self.edit_selected), ("복제", self.duplicate_selected), ("삭제", self.delete_selected)):
            ttk.Button(row, text=label, command=callback).pack(side="left", padx=(0, 5))
        ttk.Button(steps_frame, text="선택 해제 · 맨 끝에 추가", command=self.select_end).pack(anchor="w", pady=(8, 0))

        code_frame = ttk.Frame(body, padding=(4, 6, 0, 0))
        body.add(code_frame, weight=3)
        ttk.Label(code_frame, text="3. 만들어진 파이썬 코드", font=("Malgun Gothic", 12, "bold")).pack(anchor="w", pady=(0, 12))
        code_box = ttk.Frame(code_frame)
        code_box.pack(fill="both", expand=True)
        code_box.rowconfigure(0, weight=1)
        code_box.columnconfigure(0, weight=1)
        self.code = tk.Text(code_box, wrap="none", font=("Consolas", 10), bg="#172033", fg="#e5edf8", insertbackground="white", relief="flat", padx=14, pady=12)
        self.code.grid(row=0, column=0, sticky="nsew")
        code_y = ttk.Scrollbar(code_box, orient="vertical", command=self.code.yview)
        code_y.grid(row=0, column=1, sticky="ns")
        code_x = ttk.Scrollbar(code_box, orient="horizontal", command=self.code.xview)
        code_x.grid(row=1, column=0, sticky="ew")
        self.code.configure(yscrollcommand=code_y.set, xscrollcommand=code_x.set)
        self.code.configure(state="disabled")

        self.status = tk.StringVar(value="준비됨")
        ttk.Label(self, textvariable=self.status, style="Hint.TLabel", padding=(24, 0, 24, 15)).pack(anchor="w")

    def _refresh(self, selected: int | None = None) -> None:
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        loops = []
        for index, step in enumerate(self.steps):
            if step["kind"] == "repeat_end":
                loops.pop()
            label = ("│  " * len(loops)) + describe(step)
            if step["kind"] == "current_value":
                source = next(loop for loop in reversed(loops) if loop["mode"] == "values")
                label += "  (첫 입력: " + source["values"][0][:24] + ")"
            self.tree.insert("", "end", iid=str(index), values=(index + 1, label))
            if step["kind"] == "repeat_start":
                loops.append(step)
        if selected is not None and 0 <= selected < len(self.steps):
            self.tree.selection_set(str(selected))
            self.tree.see(str(selected))
        self.code.configure(state="normal")
        self.code.delete("1.0", "end")
        self.code.insert("1.0", render_script(self.steps))
        self.code.configure(state="disabled")
        name = self.project_path.name if self.project_path else "새 프로젝트"
        self.title(f"{'● ' if self.dirty else ''}{name} · Macro Maker")
        self.status.set(f"작업 {len(self.steps)}개" + (" · 저장하지 않은 변경 사항" if self.dirty else ""))
        self._update_insertion_hint()

    def _update_insertion_hint(self) -> None:
        selection = self.tree.selection()
        if selection:
            index = int(selection[0])
            depth = sum((s["kind"] == "repeat_start") - (s["kind"] == "repeat_end") for s in self.steps[:index + 1])
            location = "반복 안" if depth else "반복 밖"
            self.insertion_hint.set(f"{index + 1}번 다음에 추가됩니다 · {location}" if any(s["kind"] == "repeat_start" for s in self.steps) else f"{index + 1}번 다음에 추가됩니다.")
        else:
            self.insertion_hint.set("새 작업은 맨 끝에 추가됩니다.")

    def select_end(self) -> None:
        selection = self.tree.selection()
        if selection:
            self.tree.selection_remove(*selection)
        self._update_insertion_hint()

    def _remember(self) -> None:
        self.history.append(copy.deepcopy(self.steps))
        if len(self.history) > 50:
            self.history.pop(0)

    def undo(self) -> None:
        if not self.history:
            self.status.set("취소할 편집 내용이 없습니다.")
            return
        self.steps = self.history.pop()
        self.dirty = True
        self._refresh()

    def duplicate_selected(self) -> None:
        index = self._selected()
        if index is None:
            return
        step = self.steps[index]
        if step["kind"] in {"repeat_start", "repeat_end"}:
            messagebox.showinfo("반복 복제", "반복 구간은 복제할 수 없습니다. 구간 안의 작업을 복제하세요.", parent=self)
            return
        self._add(step.copy())

    def new_project(self) -> None:
        if not self._confirm_discard():
            return
        self.steps = []
        self.project_path = None
        self.dirty = False
        self.history.clear()
        self._refresh()

    def _add(self, step: dict, replacing: int | None = None) -> None:
        step = validate_steps([step])[0]
        if replacing is None:
            selection = self.tree.selection()
            selected = int(selection[0]) + 1 if selection else len(self.steps)
            updated = self.steps[:selected] + [step] + self.steps[selected:]
        else:
            selected = replacing
            updated = self.steps[:]
            updated[replacing] = step
        try:
            validate_structure(updated)
        except ValueError as error:
            messagebox.showerror("작업 위치 확인", str(error), parent=self)
            return
        self._remember()
        self.steps = updated
        self.dirty = True
        self._refresh(selected)

    def _insert_repeat(self, start: dict) -> None:
        start = validate_steps([start])[0]
        selection = self.tree.selection()
        index = int(selection[0]) + 1 if selection else len(self.steps)
        body = [{"kind": "current_value"}] if start["mode"] == "values" else []
        updated = self.steps[:index] + [start, *body, {"kind": "repeat_end"}] + self.steps[index:]
        try:
            validate_structure(updated)
        except ValueError as error:
            messagebox.showerror("반복 위치 확인", str(error), parent=self)
            return
        self._remember()
        self.steps = updated
        self.dirty = True
        self._refresh(index + len(body))
        self.action_tabs.select(0)
        self.status.set("기본 작업 탭에서 다음 동작을 추가하세요. 반복 뒤에 넣으려면 ‘반복 끝’을 선택하세요.")

    def add_count_repeat(self, replacing: int | None = None) -> None:
        initial = self.steps[replacing]["count"] if replacing is not None else 3
        count = simpledialog.askinteger("횟수 반복", "몇 번 반복할까요?", initialvalue=initial, minvalue=1, maxvalue=10000, parent=self)
        if count is None:
            return
        step = {"kind": "repeat_start", "mode": "count", "count": count}
        if replacing is None:
            self._insert_repeat(step)
        else:
            self._add(step, replacing)

    def _ask_values(self, initial: str = "", editing: bool = False) -> list[str] | None:
        dialog = tk.Toplevel(self)
        dialog.title("목록 반복 · 값 한 번에 입력")
        dialog.geometry("570x440")
        dialog.transient(self)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="반복할 값을 한 번에 붙여넣으세요.", font=("Malgun Gothic", 11, "bold")).pack(anchor="w")
        ttk.Label(frame, text="사과, 배, 포도를 넣으면 글자 입력 한 단계로 세 값을 차례로 입력합니다.", style="Hint.TLabel").pack(anchor="w", pady=(3, 10))
        raw = tk.Text(frame, height=9, font=("Malgun Gothic", 10))
        raw.pack(fill="both", expand=True)
        raw.insert("1.0", initial)
        choices = {"쉼표 (, )": "comma", "공백": "space", "작은따옴표 (')": "quote", "슬래시 (/ )": "slash", "줄바꿈": "line"}
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(10, 6))
        ttk.Label(row, text="값 구분 방식").pack(side="left", padx=(0, 8))
        choice = tk.StringVar(value="줄바꿈" if editing else "쉼표 (, )")
        separator = ttk.Combobox(row, textvariable=choice, values=list(choices), state="readonly", width=20)
        separator.pack(side="left")
        ttk.Label(frame, text="작은따옴표 예: '사과' '배' '포도'", style="Hint.TLabel").pack(anchor="w")
        preview = tk.StringVar(value="값을 입력하면 분리 결과가 여기에 표시됩니다.")
        ttk.Label(frame, textvariable=preview, style="Hint.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(10, 0))
        result: list[str] | None = None

        def update_preview(event=None) -> None:
            try:
                values = split_values(raw.get("1.0", "end-1c"), choices[choice.get()])
                preview.set(f"{len(values)}개 값: " + "  |  ".join(values[:5]) + ("  …" if len(values) > 5 else ""))
            except ValueError as error:
                preview.set(str(error))

        raw.bind("<KeyRelease>", update_preview)
        separator.bind("<<ComboboxSelected>>", update_preview)
        update_preview()

        def accept() -> None:
            nonlocal result
            try:
                values = split_values(raw.get("1.0", "end-1c"), choices[choice.get()])
                if len(values) > 10000:
                    raise ValueError("반복할 값은 최대 10,000개까지 넣을 수 있습니다.")
                result = values
            except ValueError as error:
                messagebox.showerror("값 확인", str(error), parent=dialog)
                return
            dialog.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(buttons, text="취소", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="목록 추가", style="Action.TButton", command=accept).pack(side="right", padx=(0, 7))
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        raw.focus_set()
        self.wait_window(dialog)
        return result

    def add_values_repeat(self, replacing: int | None = None) -> None:
        initial = "\n".join(self.steps[replacing]["values"]) if replacing is not None else ""
        values = self._ask_values(initial, editing=replacing is not None)
        if values is None:
            return
        step = {"kind": "repeat_start", "mode": "values", "values": values}
        if replacing is None:
            self._insert_repeat(step)
        else:
            self._add(step, replacing)

    def _selected(self) -> int | None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("작업 선택", "먼저 목록에서 작업 하나를 선택하세요.", parent=self)
            return None
        return int(selection[0])

    def capture_click(self, double: bool, replacing: int | None = None) -> None:
        if importlib.util.find_spec("pyautogui") is None:
            self._missing("PyAutoGUI")
            return
        import pyautogui

        messagebox.showinfo("클릭 위치 선택", "확인을 누르면 이 창이 숨겨집니다.\n3초 안에 원하는 위치로 마우스를 옮기고 그대로 기다리세요.", parent=self)
        self.withdraw()
        self.after(3000, lambda: self._finish_capture(pyautogui, double, replacing))

    def _finish_capture(self, pyautogui, double: bool, replacing: int | None) -> None:
        try:
            point = pyautogui.position()
        except Exception as error:
            self.deiconify()
            messagebox.showerror("위치 선택 실패", str(error), parent=self)
            return
        self.deiconify()
        self.lift()
        self._add({"kind": "double_click" if double else "click", "x": point.x, "y": point.y}, replacing)
        self.status.set(f"좌표 저장: ({point.x}, {point.y})")

    def add_wait(self, replacing: int | None = None) -> None:
        initial = self.steps[replacing]["seconds"] if replacing is not None else 1.0
        seconds = simpledialog.askfloat("기다리기", "몇 초 기다릴까요?", initialvalue=initial, minvalue=0.1, maxvalue=3600, parent=self)
        if seconds is not None:
            self._add({"kind": "wait", "seconds": seconds}, replacing)

    def add_scroll(self, replacing: int | None = None) -> None:
        initial = self.steps[replacing]["amount"] if replacing is not None else -5
        amount = simpledialog.askinteger("마우스 스크롤", "아래는 음수, 위는 양수로 입력하세요.\n예: -5 = 아래로 5단계 (픽셀 수는 사이트마다 다름)", initialvalue=initial, minvalue=-100, maxvalue=100, parent=self)
        if amount is not None:
            if amount == 0:
                messagebox.showerror("스크롤", "0이 아닌 값을 입력하세요.", parent=self)
            else:
                self._add({"kind": "scroll", "amount": amount}, replacing)

    def add_current_modal_screenshot(self, replacing: int | None = None) -> None:
        if importlib.util.find_spec("pyautogui") is None:
            self._missing("PyAutoGUI")
            return
        import pyautogui
        old = self.steps[replacing] if replacing is not None else {}
        file_format = messagebox.askyesno("모달 캡처 형식", "PNG로 저장할까요?\n예: PNG / 아니요: JPG", parent=self)
        messagebox.showinfo("모달 스크롤 위치", "확인을 누르면 창이 숨겨집니다.\n3초 안에 모달의 스크롤되는 내용 위로 마우스를 옮기세요.\n모달을 열어 둔 상태로 캡처를 실행하세요.", parent=self)
        self.withdraw()
        def finish():
            try:
                point = pyautogui.position()
                self._add({"kind": "current_modal_screenshot", "format": "png" if file_format else "jpg", "x": point.x, "y": point.y}, replacing)
            finally:
                self.deiconify()
                self.lift()
        self.after(3000, finish)

    def add_web_screenshot(self, replacing: int | None = None) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("주소로 여러 장 캡처")
        dialog.transient(self)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="캡처할 웹페이지 주소").pack(anchor="w")
        old = self.steps[replacing] if replacing is not None else {}
        address = tk.StringVar(value=old.get("url", "https://"))
        entry = ttk.Entry(frame, textvariable=address, width=58)
        entry.pack(fill="x", pady=(5, 12))
        ttk.Label(frame, text="사용할 브라우저").pack(anchor="w")
        browser = tk.StringVar(value="크롬" if old.get("browser", "chrome") == "chrome" else "엣지")
        ttk.Combobox(frame, textvariable=browser, values=["크롬", "엣지"], state="readonly").pack(fill="x", pady=(5, 12))
        ttk.Label(frame, text="저장 형식").pack(anchor="w")
        file_format = tk.StringVar(value=old.get("format", "png").upper())
        ttk.Combobox(frame, textvariable=file_format, values=["PNG", "JPG"], state="readonly").pack(fill="x", pady=(5, 12))
        ttk.Label(frame, text="페이지 높이와 화면 크기를 읽어 15%씩 겹치게 촬영합니다.\n실행마다 새 폴더에 001, 002, 003 순서로 저장합니다.\n별도 브라우저로 열기 때문에 기존 로그인 상태는 이어지지 않습니다.", style="Hint.TLabel").pack(anchor="w")

        def accept() -> None:
            step = {"kind": "web_screenshot", "url": address.get(), "browser": "chrome" if browser.get() == "크롬" else "msedge", "format": file_format.get().lower()}
            try:
                validate_steps([step])
            except ValueError as error:
                messagebox.showerror("주소 확인", str(error), parent=dialog)
                return
            dialog.destroy()
            self._add(step, replacing)

        ttk.Button(frame, text="작업 추가", command=accept).pack(anchor="e", pady=(15, 0))
        entry.focus_set()
        self.wait_window(dialog)

    def add_current_web_screenshot(self, replacing: int | None = None) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("열려 있는 탭 여러 장 캡처")
        dialog.transient(self)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="이미지 저장 형식").pack(anchor="w")
        old = self.steps[replacing] if replacing is not None else {}
        file_format = tk.StringVar(value=old.get("format", "png").upper())
        ttk.Combobox(frame, textvariable=file_format, values=["PNG", "JPG"], state="readonly", width=18).pack(anchor="w", pady=(6, 12))
        ttk.Label(frame, text="한 화면씩 내려가며 PNG/JPG 여러 장으로 저장합니다.\n실행 전 크롬·엣지의 페이지 본문을 클릭해 두세요.\n맨 위부터 촬영하고 이동이 멈추면 페이지 끝을 확인합니다.\ncaptures 안의 새 폴더에 001, 002, 003 순서로 저장됩니다.", style="Hint.TLabel").pack(anchor="w")

        def accept() -> None:
            self._add({"kind": "current_web_screenshot", "format": file_format.get().lower()}, replacing)
            dialog.destroy()

        ttk.Button(frame, text="작업 추가", command=accept).pack(anchor="e", pady=(16, 0))
        self.wait_window(dialog)

    def add_text(self, replacing: int | None = None) -> None:
        selection = self.tree.selection()
        index = replacing if replacing is not None else (int(selection[0]) + 1 if selection else len(self.steps))
        loops = []
        for step in self.steps[:index]:
            if step["kind"] == "repeat_start":
                loops.append(step)
            elif step["kind"] == "repeat_end":
                loops.pop()
        source = next((loop for loop in reversed(loops) if loop["mode"] == "values"), None)
        if source:
            choice = tk.StringVar(value="")
            dialog = tk.Toplevel(self)
            dialog.title("입력할 글자 선택")
            dialog.transient(self)
            dialog.grab_set()
            box = ttk.Frame(dialog, padding=16)
            box.pack()
            ttk.Label(box, text="반복할 때 어떤 글자를 입력할까요?").pack(anchor="w")
            sample = " → ".join(value[:18] for value in source["values"][:3])
            def choose(value):
                choice.set(value)
                dialog.destroy()
            ttk.Button(box, text="이번 목록 값 그대로 입력", command=lambda: choose("list")).pack(fill="x", pady=(10, 2))
            ttk.Label(box, text=sample, style="Hint.TLabel", wraplength=320).pack(anchor="w")
            ttk.Button(box, text="매번 같은 글자 직접 입력", command=lambda: choose("fixed")).pack(fill="x", pady=8)
            dialog.bind("<Escape>", lambda event: dialog.destroy())
            self.wait_window(dialog)
            if choice.get() == "list":
                self._add({"kind": "current_value"}, replacing)
                return
            if not choice.get():
                return
        initial = self.steps[replacing].get("value", "") if replacing is not None else ""
        value = simpledialog.askstring("글자 입력", "입력할 글자를 적으세요. 한글도 가능합니다.", initialvalue=initial, parent=self)
        if value:
            self._add({"kind": "text", "value": value}, replacing)

    def add_hotkey(self, replacing: int | None = None) -> None:
        initial = "+".join(self.steps[replacing]["keys"]) if replacing is not None else "ctrl+s"
        value = simpledialog.askstring("단축키", "예: ctrl+s, ctrl+shift+esc, alt+tab", initialvalue=initial, parent=self)
        if value is None:
            return
        keys = [part.strip().lower() for part in value.split("+")]
        allowed = {"ctrl", "shift", "alt", "win", "enter", "esc", "tab", "space", "backspace", "delete", "up", "down", "left", "right", "home", "end", "pageup", "pagedown"}
        allowed.update(chr(number) for number in range(ord("a"), ord("z") + 1))
        allowed.update(str(number) for number in range(10))
        allowed.update(f"f{number}" for number in range(1, 13))
        if not 1 <= len(keys) <= 4 or any(key not in allowed for key in keys):
            messagebox.showerror("단축키 오류", "지원하는 키를 +로 연결해 입력하세요. 예: ctrl+shift+s", parent=self)
            return
        self._add({"kind": "hotkey", "keys": keys}, replacing)

    def edit_selected(self) -> None:
        index = self._selected()
        if index is None:
            return
        kind = self.steps[index]["kind"]
        if kind in {"click", "double_click"}:
            self.capture_click(kind == "double_click", index)
        elif kind == "wait":
            self.add_wait(index)
        elif kind == "scroll":
            self.add_scroll(index)
        elif kind == "current_modal_screenshot":
            self.add_current_modal_screenshot(index)
        elif kind == "web_screenshot":
            self.add_web_screenshot(index)
        elif kind == "current_web_screenshot":
            self.add_current_web_screenshot(index)
        elif kind in {"text", "current_value"}:
            self.add_text(index)
        elif kind == "hotkey":
            self.add_hotkey(index)
        elif kind == "repeat_start":
            if self.steps[index]["mode"] == "count":
                self.add_count_repeat(index)
            elif self.steps[index]["mode"] == "values":
                self.add_values_repeat(index)
            else:
                messagebox.showinfo("멈출 때까지 반복", "이 구간 안의 작업을 계속 반복합니다. Ctrl+C로 실행 전체를 중지하세요.", parent=self)
        else:
            messagebox.showinfo("수정", "이 작업은 설정할 항목이 없습니다.", parent=self)

    def move(self, delta: int) -> None:
        index = self._selected()
        if index is None or not 0 <= index + delta < len(self.steps):
            return
        other = index + delta
        if self.steps[index]["kind"] in {"repeat_start", "repeat_end"}:
            messagebox.showinfo("반복 구간", "반복 시작과 끝은 이동할 수 없습니다. 구간 안의 작업을 이동하세요.", parent=self)
            return
        updated = self.steps[:]
        updated[index], updated[other] = updated[other], updated[index]
        try:
            validate_structure(updated)
        except ValueError as error:
            messagebox.showerror("이동할 수 없음", str(error), parent=self)
            return
        self._remember()
        self.steps = updated
        self.dirty = True
        self._refresh(other)

    def delete_selected(self) -> None:
        index = self._selected()
        if index is None:
            return
        if self.steps[index]["kind"] in {"repeat_start", "repeat_end"}:
            stack = []
            pairs = {}
            for position, step in enumerate(self.steps):
                if step["kind"] == "repeat_start":
                    stack.append(position)
                elif step["kind"] == "repeat_end":
                    start = stack.pop()
                    pairs[start] = position
                    pairs[position] = start
            other = pairs[index]
            start, end = sorted((index, other))
            if not messagebox.askyesno("반복 구간 삭제", "반복 구간과 그 안의 모든 작업을 삭제할까요?", parent=self):
                return
            self._remember()
            del self.steps[start:end + 1]
            index = start
        else:
            self._remember()
            del self.steps[index]
        self.dirty = True
        self._refresh(min(index, len(self.steps) - 1))

    def _save_to(self, path: Path) -> bool:
        try:
            save_project(path, self.steps)
        except (OSError, ValueError) as error:
            messagebox.showerror("저장 실패", str(error), parent=self)
            return False
        self.project_path = path
        self.dirty = False
        self._refresh()
        return True

    def save_project(self) -> bool:
        path = self.project_path
        if path is None:
            value = filedialog.asksaveasfilename(parent=self, title="프로젝트 저장", defaultextension=".json", filetypes=[("Macro Maker 프로젝트", "*.json")])
            if not value:
                return False
            path = Path(value)
        return self._save_to(path)

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel("변경 사항 저장", "변경 사항을 저장할까요?", parent=self)
        if answer is None:
            return False
        return not answer or self.save_project()

    def open_project(self) -> None:
        if not self._confirm_discard():
            return
        value = filedialog.askopenfilename(parent=self, title="프로젝트 열기", filetypes=[("Macro Maker 프로젝트", "*.json")])
        if not value:
            return
        path = Path(value)
        try:
            steps = load_project(path)
        except ValueError as error:
            messagebox.showerror("열기 실패", str(error), parent=self)
            return
        self.steps = steps
        self.project_path = path
        self.dirty = False
        self.history.clear()
        self._refresh()

    def export_script(self) -> None:
        if not self.steps:
            messagebox.showinfo("작업 없음", "먼저 작업을 하나 이상 추가하세요.", parent=self)
            return
        value = filedialog.asksaveasfilename(parent=self, title="파이썬 파일 저장", defaultextension=".py", filetypes=[("Python 파일", "*.py")])
        if not value:
            return
        try:
            Path(value).write_text(render_script(self.steps), encoding="utf-8")
        except OSError as error:
            messagebox.showerror("저장 실패", str(error), parent=self)
            return
        self.status.set(f"파이썬 파일 저장: {value}")

    def _missing(self, name: str) -> None:
        messagebox.showerror("필요한 패키지", f"{name} 패키지가 필요합니다.\n\n프로그램 폴더에서 다음 명령을 실행하세요:\npython -m pip install -r requirements.txt", parent=self)

    def run_macro(self) -> None:
        if not self.steps or self.runner is not None:
            if not self.steps:
                messagebox.showinfo("작업 없음", "먼저 작업을 하나 이상 추가하세요.", parent=self)
            return
        modules = (("pyautogui", "PyAutoGUI"), ("pyperclip", "pyperclip"), ("playwright", "Playwright"))
        for module, name in modules:
            needed = module == "pyautogui" or (module == "pyperclip" and any(step["kind"] in {"text", "current_value"} for step in self.steps)) or (module == "playwright" and any(step["kind"] == "web_screenshot" for step in self.steps))
            if needed and importlib.util.find_spec(module) is None:
                self._missing(name)
                return
        stop_hint = "중단하려면 마우스를 화면 왼쪽 위 모서리로 옮기세요."
        if any(step.get("mode") == "forever" for step in self.steps):
            stop_hint = "Ctrl+C를 누르면 대기 중에도 매크로 전체가 멈춥니다. 실행 중에는 Ctrl+C가 중지 키로 쓰입니다."
        if any(step["kind"] in {"current_web_screenshot", "current_modal_screenshot"} for step in self.steps):
            stop_hint += "\n캡처 전에는 크롬·엣지 창을 맨 앞으로 가져오고 모달은 열린 상태로 두세요."
        if not messagebox.askokcancel("매크로 실행", "확인을 누르면 창이 숨겨지고 3초 뒤 작업을 시작합니다.\n" + stop_hint, parent=self):
            return
        script = render_script(self.steps)
        self.runner = threading.Thread(target=self._execute_macro, args=(script,), daemon=True)
        self.withdraw()
        self.runner.start()
        self.after(300, self._poll_run)

    def _execute_macro(self, script: str) -> None:
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                source = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
                exec(compile(script, "<macro>", "exec"), {"__name__": "__main__", "__file__": str(source)})
        except Exception:
            self.run_result.put((False, output.getvalue() + traceback.format_exc()))
        else:
            self.run_result.put((True, output.getvalue()))

    def _poll_run(self) -> None:
        if self.runner is None:
            return
        try:
            success, output = self.run_result.get_nowait()
        except queue.Empty:
            self.after(300, self._poll_run)
            return
        self.runner = None
        self.deiconify()
        self.lift()
        if success:
            messagebox.showinfo("실행 완료", output.strip() or "매크로 실행이 끝났습니다.", parent=self)
        else:
            messagebox.showerror("실행 중단", output.strip()[-4000:] or "매크로 실행이 중단되었습니다.", parent=self)

    def _close(self) -> None:
        if self._confirm_discard():
            self.destroy()


if __name__ == "__main__":
    MacroMaker().mainloop()
