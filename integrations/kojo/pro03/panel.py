"""Small native companion, not an installed kojo plugin or a new IDE."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from .client import AuthorClient, PanelError, SourceView, WRITE_OPERATIONS


# Keep the editor palette local; commit/recovery semantics are not part of the skin.
_BG, _PANEL, _FIELD = "#14212a", "#1b2c35", "#101b22"
_INK, _MUTED, _LINE = "#e7eff2", "#b2c5ce", "#39515c"
_ACCENT, _SELECT = "#97dcce", "#2c5456"


class Panel:
    def __init__(self, window: tk.Tk):
        self.window = window
        self.client: AuthorClient | None = None
        self.view: SourceView | None = None
        self.files: list[dict] = []
        self.nav_items: dict[str, tuple[dict, int | None]] = {}
        self.path: str | None = None
        self.function: int | None = None
        self.line: int | None = None
        self.current_nav = ""
        self.busy = self.closed = self.loading = False
        self.pending_operation = ""
        self._poll_after: str | None = None
        self._layout_after: str | None = None
        self.last_proposal: dict | None = None
        self.proposal_fields: dict | None = None
        self.restore_fields: dict | None = None
        self.write_blocked = False
        self.last_receipt: dict | None = None
        self.last_error: PanelError | None = None
        self._replies: queue.Queue = queue.Queue()
        self.workspace = tk.StringVar(value="尚未选择目录；不会自动打开游戏原件。")
        self.mode = tk.StringVar(value="未打开工作区")
        self.nav_summary = tk.StringVar(value="文件与函数")
        self.codec = tk.StringVar(value="自动（UTF/BOM）")
        self.active_codec = self.codec.get()
        self.query = tk.StringVar()
        self.replacement = tk.StringVar()
        self.status = tk.StringVar(value="先选择独立作者副本，或用 --make-sample 创建原创练习目录。")
        self.identity = tk.StringVar(value="未选择片段")
        self.line_label = tk.StringVar(value="在原文表中选择要改的一行；其余行、BOM 和换行保持原样。")
        window.title("EraTW-Next · 口上工作台")
        window.geometry("1320x860")
        window.minsize(980, 700)
        self._style(window)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        header = ttk.Frame(frame)
        header.pack(fill="x", pady=(0, 10))
        ttk.Label(header, text="ERA TW / AUTHOR", style="Eyebrow.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="口上工作台", style="Title.TLabel").grid(row=1, column=0, sticky="w", pady=(2, 0))
        header.columnconfigure(0, weight=1)
        self.mode_badge = ttk.Label(header, textvariable=self.mode, style="Mode.TLabel", padding=(10, 5))
        self.mode_badge.grid(row=0, column=1, rowspan=2, sticky="e")
        top = ttk.Frame(frame, padding=(0, 4))
        top.pack(fill="x")
        self.choose_button = ttk.Button(top, text="打开只读副本…", command=self.choose)
        self.choose_button.pack(side="left")
        self.practice_button = ttk.Button(top, text="新建可写练习副本…", command=self.choose_practice)
        self.practice_button.pack(side="left", padx=6)
        self.refresh_button = ttk.Button(top, text="重新索引", command=self.refresh)
        self.refresh_button.pack(side="left", padx=6)
        ttk.Label(top, text="源编码").pack(side="left", padx=(12, 6))
        self.codec_box = ttk.Combobox(top, textvariable=self.codec, state="readonly", width=20,
                                     values=["自动（UTF/BOM）", "utf-8", "utf-16-le",
                                             "utf-16-be", "cp932", "shift_jis", "gbk"])
        self.codec_box.pack(side="left")
        self.codec_box.bind("<<ComboboxSelected>>", self._codec_changed)
        workspace_label = ttk.Label(frame, textvariable=self.workspace, style="Muted.TLabel")
        workspace_label.pack(fill="x", pady=(4, 8))
        workspace_label.bind("<Configure>", lambda event: workspace_label.configure(wraplength=max(1, event.width)))
        ttk.Separator(frame).pack(fill="x", pady=(0, 10))
        footer = ttk.Frame(frame)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Separator(footer).pack(fill="x", pady=(0, 7))
        self.boundary_label = ttk.Label(
            footer, text="现有副本始终只读 · 练习写入须确认 · 撤销缓冲不改磁盘", style="Muted.TLabel")
        self.boundary_label.pack(anchor="w")
        self.status_label = ttk.Label(footer, textvariable=self.status)
        self.status_label.pack(fill="x", pady=(4, 0))
        self.status_label.bind("<Configure>",
                               lambda event: self.status_label.configure(wraplength=max(1, event.width)))
        panes = ttk.Panedwindow(frame, orient="horizontal")
        self.panes = panes
        panes.pack(fill="both", expand=True)
        left, right = ttk.Frame(panes, padding=(0, 2, 10, 2)), ttk.Frame(panes, padding=(10, 2, 0, 2))
        panes.add(left, weight=1)
        panes.add(right, weight=4)
        ttk.Label(left, text="文件与函数", style="Section.TLabel").pack(anchor="w")
        ttk.Label(left, text="筛选文件名或函数名  ·  Ctrl+F", style="Muted.TLabel").pack(anchor="w", pady=(2, 0))
        self.search = ttk.Entry(left, textvariable=self.query)
        self.search.pack(fill="x", pady=5)
        self.query.trace_add("write", lambda *_: self._filter())
        window.bind("<Control-f>", self._focus_search, add="+")
        ttk.Label(left, textvariable=self.nav_summary, style="Muted.TLabel").pack(anchor="w", pady=(0, 5))
        nav_frame = ttk.Frame(left)
        nav_frame.pack(fill="both", expand=True)
        self.nav = ttk.Treeview(nav_frame, show="tree", selectmode="browse", height=15)
        self.nav.column("#0", width=280)
        self.nav.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(nav_frame, command=self.nav.yview)
        scroll.pack(side="right", fill="y")
        self.nav.configure(yscrollcommand=scroll.set)
        self.nav.bind("<<TreeviewSelect>>", self._navigate)
        self.nav.bind("<Button-1>", lambda _e: "break" if self.busy else None)
        self.nav.bind("<KeyPress>", lambda _e: "break" if self.busy else None)
        identity = ttk.Label(right, textvariable=self.identity, style="Section.TLabel")
        identity.pack(fill="x", pady=(0, 6))
        identity.bind("<Configure>", lambda event: identity.configure(wraplength=max(1, event.width)))
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True)
        source_tab, after_tab, diff_tab, handoff_tab = [ttk.Frame(self.tabs) for _ in range(4)]
        for tab, title in zip((source_tab, after_tab, diff_tab, handoff_tab),
                              ("原文", "编辑预览", "差异", "交接信息")):
            self.tabs.add(tab, text=title)
        self.source_tab, self.diff_tab = source_tab, diff_tab
        self.source = ttk.Treeview(source_tab, show="headings", selectmode="browse",
                                   columns=("line", "ending", "text"))
        for name, title, width in (("line", "行", 48), ("ending", "原换行", 64),
                                   ("text", "完整原文 · 选中一行编辑", 600)):
            self.source.heading(name, text=title)
            self.source.column(name, width=width, minwidth=width, stretch=False)
        self.source.grid(row=0, column=0, sticky="nsew")
        sy = ttk.Scrollbar(source_tab, command=self.source.yview)
        sx = ttk.Scrollbar(source_tab, orient="horizontal", command=self.source.xview)
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        source_tab.rowconfigure(0, weight=1)
        source_tab.columnconfigure(0, weight=1)
        self.source.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.source.bind("<<TreeviewSelect>>", self._select_line)
        self.source.bind("<Button-1>", lambda _e: "break" if self.busy else None)
        self.source.bind("<KeyPress>", lambda _e: "break" if self.busy else None)
        ttk.Label(after_tab, text="完整片段；仅显示时展开 CR/CRLF，实际换行仍取原文列。").pack(anchor="w")
        self.after_text = self._text(after_tab)
        ttk.Label(diff_tab, text="原服务返回的全部 diff；不裁剪。CR 显示为 ␍，不是新增字符。").pack(anchor="w")
        self.diff_text = self._text(diff_tab)
        self.diff_text.tag_configure("added", foreground="#9ee7b9", background="#203e33")
        self.diff_text.tag_configure("removed", foreground="#ffb3aa", background="#492e32")
        self.diff_text.tag_configure("hunk", foreground=_ACCENT)
        self.handoff_text = self._text(handoff_tab)
        self.receipt_tab = ttk.Frame(self.tabs)
        self.tabs.add(self.receipt_tab, text="写回收据")
        self.receipt_text = self._text(self.receipt_tab)
        self.diagnostics_tab = ttk.Frame(self.tabs)
        self.tabs.add(self.diagnostics_tab, text="索引诊断")
        ttk.Label(self.diagnostics_tab, text="文件索引只用于定位；读取失败不会被算作成功。",
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 5))
        self.errors = self._text(self.diagnostics_tab, height=5)
        self.tabs.enable_traversal()
        edit_frame = ttk.Frame(right, padding=(0, 3))
        edit_frame.pack(side="bottom", before=self.tabs, fill="x", pady=8)
        line_label = ttk.Label(edit_frame, textvariable=self.line_label, style="Muted.TLabel")
        line_label.pack(fill="x")
        line_label.bind("<Configure>", lambda event: line_label.configure(wraplength=max(1, event.width)))
        self.editor = ttk.Entry(edit_frame, textvariable=self.replacement)
        self.editor.pack(fill="x", pady=5)
        actions = ttk.Frame(edit_frame)
        actions.pack(fill="x")
        self.propose_button = ttk.Button(actions, text="生成差异", command=self.propose)
        self.propose_button.pack(side="left")
        self.reset_button = ttk.Button(actions, text="撤销缓冲", command=self.reset_buffer)
        self.reset_button.pack(side="left", padx=6)
        unavailable = ttk.Frame(edit_frame)
        unavailable.pack(fill="x", pady=(5, 0))
        self.save_button = ttk.Button(unavailable, text="确认保存练习稿", command=self.save, state="disabled")
        self.save_button.pack(side="left")
        self.restore_button = ttk.Button(unavailable, text="恢复上次保存前", command=self.restore, state="disabled")
        self.restore_button.pack(side="left", padx=6)
        self.recovery_button = ttk.Button(unavailable, text="查看恢复记录", command=self.inspect_recovery)
        self.recovery_button.pack(side="left")
        self.replacement.trace_add("write", self._edited)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self._sync()
        window.bind("<Destroy>", self._destroyed, add="+")
        self._layout_after = window.after_idle(self._layout)
        self._poll_after = window.after(25, self._poll)

    @staticmethod
    def _style(window):
        window.configure(background=_BG)
        style = ttk.Style(window)
        style.theme_use("clam")
        if "Noto Sans CJK SC" in font.families(window):
            font.nametofont("TkDefaultFont").configure(family="Noto Sans CJK SC", size=10)
        style.configure(".", background=_BG, foreground=_INK, bordercolor=_LINE,
                        lightcolor=_LINE, darkcolor=_LINE, focuscolor=_ACCENT)
        style.configure("Title.TLabel", font=("TkDefaultFont", 20, "bold"))
        style.configure("Eyebrow.TLabel", foreground=_ACCENT)
        style.configure("Section.TLabel", font=("TkDefaultFont", 11, "bold"))
        style.configure("Muted.TLabel", foreground=_MUTED)
        style.configure("Mode.TLabel", background=_PANEL, foreground=_MUTED)
        style.configure("Practice.Mode.TLabel", background=_SELECT, foreground=_INK)
        style.configure("TButton", padding=(10, 6), background=_PANEL)
        style.map("TButton", background=[("disabled", _BG), ("pressed", _SELECT), ("active", "#29404b")],
                  foreground=[("disabled", "#8299a4")])
        style.configure("Primary.TButton", background="#1b685f", foreground="#f2fcfa")
        style.map("Primary.TButton", background=[("pressed", "#226a62"), ("active", "#247e73")])
        style.configure("TEntry", fieldbackground=_FIELD, insertcolor=_INK, padding=(6, 5))
        style.map("TEntry", fieldbackground=[("disabled", _PANEL)])
        style.configure("TCombobox", fieldbackground=_FIELD, arrowcolor=_INK)
        style.map("TCombobox", fieldbackground=[("readonly", _FIELD)], selectbackground=[("readonly", _FIELD)],
                  selectforeground=[("readonly", _INK)])
        style.configure("Treeview", background=_FIELD, fieldbackground=_FIELD, rowheight=26)
        style.configure("Treeview.Heading", background=_PANEL, padding=5)
        style.map("Treeview", background=[("selected", _SELECT)], foreground=[("selected", _INK)])
        style.configure("TNotebook", borderwidth=0, tabmargins=0)
        style.configure("TNotebook.Tab", background=_PANEL, foreground=_MUTED, padding=(10, 6),
                        bordercolor=_LINE, lightcolor=_LINE, darkcolor=_LINE)
        style.map("TNotebook.Tab", background=[("selected", _SELECT), ("active", "#29404b")],
                  foreground=[("selected", _INK)])
        for direction in ("Vertical", "Horizontal"):
            scrollbar = direction + ".TScrollbar"
            style.configure(scrollbar, background="#476571", troughcolor=_FIELD, arrowcolor=_MUTED,
                            bordercolor=_LINE, lightcolor=_LINE, darkcolor=_LINE, arrowsize=12)
            style.map(scrollbar, background=[("active", "#60838e")])

    def _focus_search(self, _event=None):
        if self.closed or self.busy:
            return
        self.search.focus_set()
        self.search.selection_range(0, "end")
        return "break"

    def _layout(self):
        self._layout_after = None
        if not self.closed:
            self.panes.sashpos(0, 300)

    def _cancel_callbacks(self):
        # Cancel only our timers, while the Tcl interpreter is still available.
        for field in ("_layout_after", "_poll_after"):
            handle = getattr(self, field)
            setattr(self, field, None)
            if handle is not None:
                self.window.after_cancel(handle)

    def _destroyed(self, event):
        # Descendant Destroy events also reach this binding; they are not a close.
        if event.widget is self.window:
            self.closed = True
            self._cancel_callbacks()
            if self.client is not None:
                self.client.close()  # The existing client never kills an active writer.

    @staticmethod
    def _text(parent, height=12):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, height=height, wrap="none", state="disabled",
                       background=_FIELD, foreground=_INK, selectbackground=_SELECT,
                       selectforeground=_INK, relief="flat", borderwidth=0, highlightthickness=0,
                       padx=10, pady=8, font="TkFixedFont")
        y = ttk.Scrollbar(frame, command=text.yview)
        x = ttk.Scrollbar(frame, orient="horizontal", command=text.xview)
        text.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        text.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        return text

    @staticmethod
    def _put(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def dirty(self) -> bool:
        return (self.view is not None and self.line is not None and
                self.replacement.get() != self.view.lines[self.line].content)

    def _discard_ok(self) -> bool:
        if self.closed:
            return False
        accepted = not self.dirty() or messagebox.askyesno(
            "未保存缓冲", "这会丢弃当前未保存改动，磁盘不会改变。继续吗？", parent=self.window)
        return accepted and not self.closed

    def _sync(self):
        if self.closed:
            return
        active = not self.busy
        self.choose_button.configure(state="normal" if active else "disabled")
        self.practice_button.configure(state="normal" if active else "disabled")
        self.refresh_button.configure(state="normal" if active and self.client else "disabled")
        self.codec_box.configure(state="readonly" if active else "disabled")
        self.search.configure(state="normal" if active else "disabled")
        editable = active and self.view is not None and self.line is not None and self.view.editable
        self.editor.configure(state="normal" if editable else "disabled")
        self.propose_button.configure(state="normal" if editable else "disabled")
        self.reset_button.configure(state="normal" if active and self.line is not None else "disabled")
        writable = active and self.client is not None and self.client.writable and not self.write_blocked
        can_save = bool(writable and self.last_proposal)
        self.mode.set("未打开工作区" if self.client is None else
                      "只读 · 仅预览" if not self.client.writable else
                      "练习副本 · 写入已暂停" if self.write_blocked else "原创练习副本 · 写入须确认")
        self.mode_badge.configure(style="Practice.Mode.TLabel" if writable else "Mode.TLabel")
        self.propose_button.configure(style="Primary.TButton" if editable and not can_save else "TButton")
        self.save_button.configure(state="normal" if can_save else "disabled",
                                   style="Primary.TButton" if can_save else "TButton")
        self.restore_button.configure(state="normal" if writable and self.restore_fields else "disabled")
        self.recovery_button.configure(state="normal" if active and self.client and (
            self.path or self.restore_fields or self.last_receipt) else "disabled")

    def _submit(self, operation, callback, **fields):
        if self.closed or self.busy or self.client is None:
            return
        self.busy = True
        self.pending_operation = operation
        self.last_error = None
        self._sync()
        self.status.set(f"正在执行 {operation}…" + ("写入期间请勿关闭进程。" if operation in WRITE_OPERATIONS else ""))
        client = self.client

        def work():
            try:
                result = client.request(operation, **fields)
                self._replies.put((callback, result, None))
            except (PanelError, OSError, UnicodeError, ValueError) as error:
                self._replies.put((callback, None, error))
        # Only subprocess I/O runs here; all Tk state stays on its owner thread.
        threading.Thread(target=work, name="pro03-author-cli", daemon=False).start()

    def _poll(self):
        self._poll_after = None
        if self.closed:
            return
        try:
            callback, result, error = self._replies.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            if error is not None:
                self.last_error = error
                code = getattr(error, "code", "io")
                writing = self.pending_operation in WRITE_OPERATIONS
                self.status.set(f"拒绝 [{code}]：{error}；缓冲保留。" + (
                    "未获成功收据；不能假定磁盘未变。" if writing else "本次未执行写入。"))
                if self.pending_operation == "propose" or writing:
                    self.last_proposal = None
                    self.proposal_fields = None
                    self._put(self.diff_text, f"提议失效 [{code}]：{error}\n没有自动重试或回滚。")
                    self._handoff()
                if writing:
                    self.write_blocked = code not in {"conflict", "read_only", "encoding", "range", "missing", "backup_corrupt"}
                    self.last_receipt = {"operation": self.pending_operation,
                                         "path": (self.restore_fields or {}).get("path", self.path),
                                         "error": {"code": code, "message": str(error),
                                                   "details": getattr(error, "details", None)}}
                    self._put(self.receipt_text, json.dumps(self.last_receipt, ensure_ascii=False, indent=2))
                    self.tabs.select(self.receipt_tab)
            else:
                callback(result)
            if not self.closed:
                self._sync()
        # A reply callback can close the window, including from a nested event loop.
        if not self.closed:
            self._poll_after = self.window.after(25, self._poll)

    def choose(self):
        if self.busy or not self._discard_ok():
            return
        path = filedialog.askdirectory(title="选择有权读取的独立作者副本，不要选择游戏原件",
                                       parent=self.window, mustexist=True)
        if not self.closed and path and messagebox.askyesno(
                "只读打开", "确认这是独立作者副本且你有权本地读取。\n本操作不授权保存或外发内容。",
                parent=self.window):
            self.open_workspace(Path(path))

    def _clear_source(self):
        self.view = None
        self.path = None
        self.line = None
        self.last_proposal = self.proposal_fields = None
        self.source.delete(*self.source.get_children())
        self.identity.set("未选择片段")
        self.line_label.set("在原文表中选择要改的一行。")
        self.loading = True
        self.replacement.set("")
        self.loading = False
        for widget in (self.after_text, self.diff_text, self.handoff_text):
            self._put(widget, "")
        self._sync()

    def choose_practice(self):
        if self.busy or not self._discard_ok():
            return
        path = filedialog.asksaveasfilename(title="输入不存在的新目录名；只复制原创练习稿",
                                           parent=self.window, confirmoverwrite=True)
        if not self.closed and path and messagebox.askyesno("新建原创副本", "仅此新目录在本次窗口中获准练习保存/恢复。\n"
                                       "不读取私人稿，不覆盖已有目录。继续吗？", parent=self.window):
            self.open_practice(Path(path))

    def open_practice(self, path: Path):
        if self.closed or self.busy:
            return
        try:
            self._open_client(AuthorClient.new_practice(path))
        except (OSError, PanelError) as error:
            self.status.set(f"练习副本未创建，未覆盖已有目录：{error}")
            self.last_error = error

    def open_workspace(self, path: Path):
        if self.closed or self.busy:
            return
        try:
            self._open_client(AuthorClient(path))
        except (OSError, PanelError) as error:
            self.status.set(f"无法打开独立副本：{error}")
            self.last_error = error

    def _open_client(self, client):
        if self.client is not None:
            self.client.close()
        self.client = client
        self.restore_fields = self.last_receipt = None
        self.write_blocked = False
        self._put(self.receipt_text, "")
        mode = "本次新建原创练习，可确认写入" if client.writable else "只读，无写入授权"
        self.workspace.set(f"独立副本（{mode}）：{client.workspace}")
        self._index()

    def refresh(self):
        if not self.busy and self.client is not None and self._discard_ok():
            self._index()

    def _codec_changed(self, _event=None):
        if self.closed or self.busy:
            return
        if not self._discard_ok():
            if not self.closed:
                self.codec.set(self.active_codec)
            return
        self.active_codec = self.codec.get()
        if self.client:
            self._index()

    def _index(self):
        self._clear_source()
        self.files = []
        self.current_nav = ""
        self._filter()
        self._put(self.errors, "")
        codec = None if self.codec.get().startswith("自动") else self.codec.get()
        self._submit("index", self._indexed, encoding=codec)

    def _indexed(self, result):
        self.files = result["files"]
        self._filter()
        errors = result["errors"]
        self._put(self.errors, "\n\n".join(f'{x["path"]}\n{x["error"]}' for x in errors) or "无索引读取错误。")
        receipt = self.last_receipt or {}
        prefix = (f"已收到 {receipt['operation']} 成功收据；" if "result" in receipt else "")
        self.status.set(prefix + f"重新只读索引：{len(self.files)} 个文件，{len(errors)} 个错误。词法候选不证明自然触发。")

    def _filter(self):
        query = self.query.get().casefold()
        self.nav.delete(*self.nav.get_children())
        self.nav_items.clear()
        for n, item in enumerate(self.files):
            functions = item["functions"]
            matching = [i for i, f in enumerate(functions)
                        if query in item["path"].casefold() or query in f["name"].casefold()]
            if query and query not in item["path"].casefold() and not matching:
                continue
            key = f"file-{n}"
            self.nav.insert("", "end", iid=key, text=item["path"], open=True)
            self.nav_items[key] = (item, None)
            for i in matching:
                f = functions[i]
                child = f"{key}-function-{i}"
                self.nav.insert(key, "end", iid=child,
                                text=f'@{f["name"]} · #{f["occurrence"] + 1} · L{f["line"]}')
                self.nav_items[child] = (item, i)

        visible_files = len(self.nav.get_children())
        self.nav_summary.set(f"{visible_files} 个文件" if visible_files else
                             "没有匹配结果" if query else "暂无索引条目")

    def _navigate(self, _event=None):
        if self.closed:
            return
        selected = self.nav.selection()
        if self.busy or not selected or selected[0] == self.current_nav:
            return
        key = selected[0]
        if not self._discard_ok():
            if not self.closed and self.nav.exists(self.current_nav):
                self.nav.selection_set(self.current_nav)
            return
        record, function = self.nav_items[key]
        self.current_nav = key
        self._clear_source()

        def loaded(result):
            if result["revision"] != record["revision"]:
                self.last_error = PanelError("stale_index", "源已变化；请重新索引，不沿旧位置自动重绑。")
                self.status.set(str(self.last_error))
                return
            self.view = SourceView(result)
            self.path, self.function = record["path"], function
            self._show_fragment()
        self._submit("read", loaded, path=record["path"], encoding=record["encoding"])

    def _show_fragment(self):
        assert self.view is not None
        view = self.view
        label = "完整文件" if self.function is None else (
            f'@{view.functions[self.function]["name"]} · '
            f'第 {view.functions[self.function]["occurrence"] + 1} 处')
        self.identity.set(f"{self.path}  /  {label}  /  {view.encoding}  /  BOM {view.bom_length} 字节")
        self.source.delete(*self.source.get_children())
        measure = font.nametofont("TkDefaultFont").measure
        width = 500
        for i in view.span(self.function):
            line = view.lines[i]
            self.source.insert("", "end", iid=f"line-{i}",
                               values=(line.number, line.ending_name, line.content))
            width = max(width, measure(line.content) + 20)
        self.source.column("text", width=width)
        self.tabs.select(self.source_tab)
        self._put(self.after_text, view.fragment(self.function).replace("\r\n", "\n").replace("\r", "\n"))
        self._handoff()
        self.status.set(view.reason or "完整片段已读入；点击要改的一行。其他内容原样保留。")

    def _select_line(self, _event=None):
        if self.closed:
            return
        selected = self.source.selection()
        if self.busy or self.view is None or not selected:
            return
        line = int(selected[0].removeprefix("line-"))
        if line == self.line:
            return
        if not self._discard_ok():
            if not self.closed and self.line is not None:
                self.source.selection_set(f"line-{self.line}")
            return
        self.line = line
        self.loading = True
        self.replacement.set(self.view.lines[line].content)
        self.loading = False
        selected_line = self.view.lines[line]
        self.line_label.set(f"正在编辑第 {selected_line.number} 行 · 保留 {selected_line.ending_name} 换行")
        self._edited()
        self._sync()

    def _edited(self, *_):
        if self.loading or self.view is None or self.line is None:
            return
        self.last_proposal = self.proposal_fields = None
        text = self.view.fragment(self.function, self.line, self.replacement.get())
        self._put(self.after_text, text.replace("\r\n", "\n").replace("\r", "\n"))
        self._put(self.diff_text, "缓冲已变化；请重新生成差异。" if self.dirty() else "尚无改动。")
        self._handoff()
        self.status.set("未保存缓冲；尚未校验新文本。" if self.dirty() else "缓冲与读取快照一致；本次未写入。")
        self._sync()

    def propose(self):
        if self.busy or self.view is None or self.line is None:
            return
        try:
            edits = self.view.edit(self.line, self.replacement.get())
        except PanelError as error:
            self.last_error = error
            self.status.set(f"拒绝 [{error.code}]：{error}")
            return

        fields = {"path": self.path, "encoding": self.view.encoding,
                  "expected_revision": self.view.revision, "edits": edits}
        snapshot = self.replacement.get()

        def proposed(result):
            if snapshot != self.replacement.get():
                self.status.set("提议期间缓冲已变化；丢弃过期差异，请重新提议。")
                return
            self.last_proposal = result
            self.proposal_fields = fields
            diff = result["diff"].replace("\r", "␍")
            self._put(self.diff_text, diff or "无改动；revision 不变。")
            for row, line in enumerate(diff.split("\n"), 1):
                tag = ("hunk" if line.startswith(("@@", "--- ", "+++ ")) else
                       "added" if line.startswith("+") else "removed" if line.startswith("-") else None)
                if tag:
                    self.diff_text.tag_add(tag, f"{row}.0", f"{row}.end")
            self.tabs.select(self.diff_tab)
            self._handoff()
            self.status.set("提议已由原服务校验；原件未写入，语法 / VM 未验证。" if result["changed"]
                            else "无改动；原件与 revision 均保持不变。")
        self.last_proposal = None
        self._put(self.diff_text, "正在核对源 revision；旧差异已失效。")
        self._handoff()
        self._submit("propose", proposed, **fields)

    def save(self):
        if (self.closed or self.busy or not self.client or not self.client.writable or self.write_blocked
                or not self.last_proposal or not self.proposal_fields):
            return
        fields, proposal = self.proposal_fields, self.last_proposal
        self.tabs.select(self.diff_tab)
        if not messagebox.askyesno("确认写入原创练习稿", f"文件：{fields['path']}\n"
                f"当前 revision：{fields['expected_revision']}\n提议 revision：{proposal['revision']}\n"
                "仅保存当前完整差异；外部变化将被拒绝。确认吗？", parent=self.window):
            return
        # Modal dialogs run a nested event loop: re-check lifetime and reviewed object.
        if self.closed:
            return
        if self.last_proposal is not proposal or self.proposal_fields is not fields:
            self.status.set("确认期间提议已失效；未提交保存。")
            return

        def saved(result):
            self.last_receipt = {"operation": "apply", **fields, "result": result,
                                 "reviewed_diff": proposal["diff"]}
            if result.get("revision") != proposal["revision"]:
                self.write_blocked = True
                self.last_proposal = self.proposal_fields = None
                self.status.set("写回收据与提议不符；可能已写入，停止写入并检查恢复记录。")
            else:
                if result["changed"]:
                    self.restore_fields = {"path": fields["path"], "encoding": fields["encoding"],
                                           "expected_revision": result["revision"],
                                           "backup_revision": fields["expected_revision"]}
                self._index()  # Old lexical offsets are not reused after a write.
            self._show_receipt()
        self._submit("apply", saved, **fields)

    def restore(self):
        if (self.closed or self.busy or not self.client or not self.client.writable or self.write_blocked
                or not self.restore_fields):
            return
        fields = self.restore_fields
        self.tabs.select(self.receipt_tab)
        if not messagebox.askyesno("确认恢复上次保存前的原字节", f"文件：{fields['path']}\n"
                f"当前必须为：{fields['expected_revision']}\n恢复备份：{fields['backup_revision']}\n"
                "这会写入磁盘，成功后丢弃未保存缓冲；冲突不自动覆盖。确认吗？", parent=self.window):
            return
        if self.closed or self.restore_fields is not fields or self.busy:
            return

        def restored(result):
            self.last_receipt = {"operation": "restore", **fields, "result": result}
            if result.get("revision") != fields["backup_revision"]:
                self.write_blocked = True
                self.status.set("恢复收据不符；可能已写入，停止写入并检查恢复记录。")
            else:
                self.restore_fields = None
                self._index()
            self._show_receipt()
        self._submit("restore", restored, **fields)

    def _show_receipt(self):
        receipt = dict(self.last_receipt or {})
        difference = receipt.pop("reviewed_diff", "")
        label = "写回状态异常，请核查恢复记录。" if self.write_blocked else "原服务已确认本次写回。"
        text = label + "\n以下 revision 是操作收据，不保证外部编辑器之后未改动。\n\n"
        text += json.dumps(receipt, ensure_ascii=False, indent=2)
        if difference:
            text += "\n\n本次保存的完整差异（恢复将撤回这些改动）：\n" + difference.replace("\r", "␍")
        self._put(self.receipt_text, text)
        self.tabs.select(self.receipt_tab)

    def inspect_recovery(self):
        if self.busy or not self.client:
            return
        path = self.path or (self.restore_fields or self.last_receipt or {}).get("path")
        if not path:
            return

        def inspected(result):
            self._put(self.receipt_text, json.dumps({"last_receipt": self.last_receipt,
                       "recovery_records": result}, ensure_ascii=False, indent=2))
            self.tabs.select(self.receipt_tab)
            self.status.set("只读展示原服务恢复材料；不删除、不自动恢复。异常材料交原作者工具核查。")
        self._submit("recoveries", inspected, path=path)

    def reset_buffer(self):
        if not self.busy and self.view is not None and self.line is not None:
            self.replacement.set(self.view.lines[self.line].content)
            self.status.set("仅撤销未保存缓冲；没有恢复或改写磁盘。")

    def _handoff(self):
        if self.view is None:
            return
        text = (f"读取快照 revision / expected_revision：\n{self.view.revision}\n\n"
                "现有 export 的 files 输入（仍由原服务再次验 revision）：\n" +
                json.dumps({"files": {self.path: self.view.revision}}, ensure_ascii=False, indent=2) +
                "\n\n这里没有导出文件；作者、许可、baseline 由接收人明确提供。\n"
                "提议没有落盘，不能把提议 revision 当成已保存稿交给 04。\n")
        if self.last_proposal:
            text += "\n未落盘的提议 revision：\n" + self.last_proposal["revision"]
        self._put(self.handoff_text, text)

    def close(self, force=False):
        if self.closed:
            return True
        if self.busy and self.pending_operation in WRITE_OPERATIONS:
            self.status.set("写入请求仍在执行；不会因关闭窗口杀死写入进程，请待收据返回后关闭。")
            return False
        if not force and not self._discard_ok():
            return self.closed
        if self.closed:
            return True
        # The discard dialog can process callbacks. Do not cancel a newly started write.
        if self.busy and self.pending_operation in WRITE_OPERATIONS:
            self.status.set("确认关闭期间已开始写入；请待收据返回后关闭。")
            return False
        if self.client and not self.client.close():
            return False
        self.closed = True
        self._cancel_callbacks()
        self.window.destroy()
        return True
