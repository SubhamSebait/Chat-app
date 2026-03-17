import tkinter as tk
from tkinter import messagebox, filedialog
import asyncio, threading, json, websockets
import base64, os, mimetypes, tempfile, subprocess, sys
from PIL import Image, ImageTk          # pip install Pillow

# ── Palette ────────────────────────────────────────────────────────────────────
BG      = "#f9f9f9"
WHITE   = "#ffffff"
SIDEBAR = "#1a1a1a"
SIDEHOV = "#2a2a2a"
SIDESEL = "#2d2d2d"
LINE    = "#ececec"
FG      = "#1a1a1a"
DIM     = "#aaaaaa"
GREEN   = "#22c55e"
SENDBG  = "#1a1a1a"
SENDFG  = "#ffffff"
RECVBG  = "#efefef"
RECVFG  = "#1a1a1a"
ACCENT  = "#6366f1"
FONT    = ("Segoe UI", 10)
FONTS   = ("Segoe UI", 9)
FONTXS  = ("Segoe UI", 8)
FONTB   = ("Segoe UI", 12, "bold")
FONTSB  = ("Segoe UI", 9, "bold")
WS_URL  = "ws://localhost:8765"

MAX_IMG_W = 220   # thumbnail max width


# ── WebSocket worker ───────────────────────────────────────────────────────────
class WS:
    def __init__(self, cb):
        self.cb   = cb
        self.ws   = None
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def connect(self, name):
        asyncio.run_coroutine_threadsafe(self._run(name), self.loop)

    async def _run(self, name):
        try:
            self.ws = await websockets.connect(
                WS_URL, max_size=50 * 1024 * 1024)
            await self.ws.send(json.dumps({"type": "register", "name": name}))
            async for raw in self.ws:
                self.cb(json.loads(raw))
        except Exception as e:
            self.cb({"type": "_error", "msg": str(e)})

    def send(self, d):
        if self.ws:
            asyncio.run_coroutine_threadsafe(
                self.ws.send(json.dumps(d)), self.loop)


# ── helpers ───────────────────────────────────────────────────────────────────
def open_file_extern(path):
    """Open a file with the OS default application."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror("Open file", str(e))


def save_b64_to_tmp(b64_data, filename):
    """Decode base64 and save to a temp file, return path."""
    raw   = base64.b64decode(b64_data)
    ext   = os.path.splitext(filename)[1] or ".bin"
    fd, path = tempfile.mkstemp(suffix=ext)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
    return path


# ── Chat pane ──────────────────────────────────────────────────────────────────
class Pane(tk.Frame):
    def __init__(self, master, title, send_text_cb, send_file_cb):
        super().__init__(master, bg=WHITE)
        self.send_text_cb = send_text_cb
        self.send_file_cb = send_file_cb
        self._photo_refs  = []   # keep refs to avoid GC

        # header
        hdr   = tk.Frame(self, bg=WHITE)
        hdr.pack(fill="x")
        inner = tk.Frame(hdr, bg=WHITE)
        inner.pack(fill="x", padx=20, pady=14)

        av = tk.Canvas(inner, width=34, height=34, bg=WHITE,
                       bd=0, highlightthickness=0)
        av.pack(side="left", padx=(0, 10))
        av.create_oval(2, 2, 32, 32, fill=ACCENT, outline="")
        av.create_text(17, 17, text=title[0].upper(),
                       fill="white", font=("Segoe UI", 12, "bold"))

        info = tk.Frame(inner, bg=WHITE)
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text=title, font=FONTB, bg=WHITE, fg=FG,
                 anchor="w").pack(fill="x")
        tk.Label(info, text="active now", font=FONTXS, bg=WHITE,
                 fg=GREEN, anchor="w").pack(fill="x")

        tk.Frame(self, bg=LINE, height=1).pack(fill="x")

        # messages
        wrap     = tk.Frame(self, bg=WHITE)
        wrap.pack(fill="both", expand=True)
        self.cv  = tk.Canvas(wrap, bg=WHITE, bd=0, highlightthickness=0)
        self.sb  = tk.Scrollbar(wrap, orient="vertical",
                                command=self.cv.yview,
                                bg=WHITE, troughcolor=LINE,
                                highlightthickness=0, bd=0, width=6)
        self.inn = tk.Frame(self.cv, bg=WHITE)
        self.inn.bind("<Configure>",
                      lambda e: self.cv.configure(
                          scrollregion=self.cv.bbox("all")))
        self.cv.create_window((0, 0), window=self.inn, anchor="nw")
        self.cv.configure(yscrollcommand=self.sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")
        self.cv.bind_all("<MouseWheel>",
                         lambda e: self.cv.yview_scroll(
                             -1 * (e.delta // 120), "units"))

        # input bar
        tk.Frame(self, bg=LINE, height=1).pack(fill="x")
        bar = tk.Frame(self, bg=WHITE, pady=10)
        bar.pack(fill="x", padx=16)

        # attach button
        tk.Button(bar, text="📎", font=("Segoe UI", 12),
                  bg=WHITE, fg=FG, relief="flat",
                  activebackground=BG, cursor="hand2",
                  command=self._pick_file,
                  padx=6, pady=4, bd=0).pack(side="left", padx=(0, 6))

        ef = tk.Frame(bar, bg=RECVBG, highlightthickness=1,
                      highlightbackground=LINE, highlightcolor=ACCENT)
        ef.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.ent = tk.Entry(ef, font=FONT, bg=RECVBG, fg=FG,
                            insertbackground=FG, relief="flat",
                            bd=0, highlightthickness=0)
        self.ent.pack(fill="x", ipady=8, padx=10)
        self.ent.bind("<Return>", self._send_text)
        self.ent.bind("<FocusIn>",
                      lambda e: ef.configure(highlightbackground=ACCENT))
        self.ent.bind("<FocusOut>",
                      lambda e: ef.configure(highlightbackground=LINE))

        tk.Button(bar, text="↑", font=("Segoe UI", 13),
                  bg=SENDBG, fg=SENDFG, relief="flat",
                  activebackground="#333", activeforeground=SENDFG,
                  cursor="hand2", command=self._send_text,
                  width=3, pady=5, bd=0).pack(side="right")

    # ── send ──────────────────────────────────────────────────────────
    def _send_text(self, _=None):
        t = self.ent.get().strip()
        if t:
            self.send_text_cb(t)
            self.ent.delete(0, "end")

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title="Choose a file",
            filetypes=[
                ("All files",        "*.*"),
                ("Images",           "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
                ("Documents",        "*.pdf *.docx *.xlsx *.pptx *.txt"),
                ("Videos",           "*.mp4 *.mov *.avi *.mkv"),
                ("Audio",            "*.mp3 *.wav *.ogg *.flac"),
            ])
        if path:
            self.send_file_cb(path)

    # ── render incoming ───────────────────────────────────────────────
    def push_text(self, sender, text, ts, mine=False):
        row = tk.Frame(self.inn, bg=WHITE, pady=4)
        row.pack(fill="x", padx=16)
        self._meta(row, sender, ts, mine)
        bubble = tk.Frame(row, bg=SENDBG if mine else RECVBG)
        bubble.pack(anchor="e" if mine else "w")
        tk.Label(bubble, text=text, font=FONT,
                 bg=SENDBG if mine else RECVBG,
                 fg=SENDFG if mine else RECVFG,
                 wraplength=360, justify="left",
                 padx=12, pady=7).pack()
        self._scroll_bottom()

    def push_file(self, sender, fname, fmime, b64data, ts, mine=False):
        row = tk.Frame(self.inn, bg=WHITE, pady=4)
        row.pack(fill="x", padx=16)
        self._meta(row, sender, ts, mine)

        is_image = fmime.startswith("image/")

        if is_image:
            self._render_image(row, b64data, fname, mine)
        else:
            self._render_file_bubble(row, fname, b64data, mine)

        self._scroll_bottom()

    def _meta(self, row, sender, ts, mine):
        text = ts if mine else f"{sender}  ·  {ts}"
        tk.Label(row, text=text, font=FONTXS, bg=WHITE,
                 fg=DIM).pack(anchor="e" if mine else "w")

    def _render_image(self, row, b64data, fname, mine):
        try:
            raw   = base64.b64decode(b64data)
            import io
            img   = Image.open(io.BytesIO(raw))
            ratio = MAX_IMG_W / img.width if img.width > MAX_IMG_W else 1
            nw, nh = int(img.width * ratio), int(img.height * ratio)
            img   = img.resize((nw, nh), Image.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            self._photo_refs.append(photo)

            frame = tk.Frame(row,
                             bg=SENDBG if mine else RECVBG,
                             padx=4, pady=4)
            frame.pack(anchor="e" if mine else "w")

            lbl = tk.Label(frame, image=photo,
                           bg=SENDBG if mine else RECVBG,
                           cursor="hand2")
            lbl.pack()

            # click → open full image externally
            lbl.bind("<Button-1>",
                     lambda e, d=b64data, n=fname:
                     open_file_extern(save_b64_to_tmp(d, n)))

            tk.Label(frame, text=fname, font=FONTXS,
                     bg=SENDBG if mine else RECVBG,
                     fg=SENDFG if mine else DIM).pack()
        except Exception:
            self._render_file_bubble(row, fname, b64data, mine)

    def _render_file_bubble(self, row, fname, b64data, mine):
        frame = tk.Frame(row, bg=SENDBG if mine else RECVBG,
                         padx=12, pady=8)
        frame.pack(anchor="e" if mine else "w")

        ext = os.path.splitext(fname)[1].upper().lstrip(".") or "FILE"
        tk.Label(frame, text=f"📄  {fname}",
                 font=FONT,
                 bg=SENDBG if mine else RECVBG,
                 fg=SENDFG if mine else RECVFG).pack(anchor="w")

        tk.Button(frame, text="Open / Save",
                  font=FONTXS,
                  bg="#333" if mine else LINE,
                  fg=SENDFG if mine else FG,
                  relief="flat", cursor="hand2",
                  activebackground="#444",
                  command=lambda d=b64data, n=fname:
                  open_file_extern(save_b64_to_tmp(d, n)),
                  padx=8, pady=3, bd=0).pack(anchor="w", pady=(4, 0))

    def _scroll_bottom(self):
        self.cv.update_idletasks()
        self.cv.yview_moveto(1.0)


# ── Sidebar conversation button ────────────────────────────────────────────────
class ConvBtn(tk.Frame):
    def __init__(self, master, label, sub, on_click, on_close=None):
        super().__init__(master, bg=SIDEBAR, cursor="hand2")
        self._selected = False
        self.bind("<Button-1>", lambda e: on_click())
        self.bind("<Enter>",    lambda e: self._hover(True))
        self.bind("<Leave>",    lambda e: self._hover(False))

        inner = tk.Frame(self, bg=SIDEBAR)
        inner.pack(fill="x", padx=10, pady=6)
        inner.bind("<Button-1>", lambda e: on_click())

        av = tk.Canvas(inner, width=30, height=30, bg=SIDEBAR,
                       bd=0, highlightthickness=0)
        av.pack(side="left", padx=(2, 8))
        av.create_oval(1, 1, 29, 29, fill="#3a3a3a", outline="")
        av.create_text(15, 15, text=label[0].upper(),
                       fill="#cccccc", font=("Segoe UI", 10, "bold"))
        av.bind("<Button-1>", lambda e: on_click())

        txt = tk.Frame(inner, bg=SIDEBAR)
        txt.pack(side="left", fill="x", expand=True)
        txt.bind("<Button-1>", lambda e: on_click())

        self.name_lbl = tk.Label(txt, text=label, font=FONTSB,
                                  bg=SIDEBAR, fg="#e0e0e0", anchor="w")
        self.name_lbl.pack(fill="x")
        self.name_lbl.bind("<Button-1>", lambda e: on_click())

        self.sub_lbl = tk.Label(txt, text=sub, font=FONTXS,
                                 bg=SIDEBAR, fg="#666666", anchor="w")
        self.sub_lbl.pack(fill="x")
        self.sub_lbl.bind("<Button-1>", lambda e: on_click())

        self.badge = tk.Label(inner, text="", font=FONTXS,
                              bg=ACCENT, fg="white", width=2)

        if on_close:
            cl = tk.Label(inner, text="×", font=("Segoe UI", 12),
                          bg=SIDEBAR, fg="#555555", cursor="hand2")
            cl.pack(side="right", padx=4)
            cl.bind("<Button-1>", lambda e: on_close())

        self.badge.pack(side="right", padx=(0, 4))

    def set_badge(self, n):
        if n > 0:
            self.badge.config(text=str(n))
            self.badge.pack(side="right", padx=(0, 4))
        else:
            self.badge.config(text="")

    def update_sub(self, t):
        self.sub_lbl.config(text=t)

    def select(self, yes):
        self._selected = yes
        c = SIDESEL if yes else SIDEBAR
        self._set_bg_tree(self, c)

    def _set_bg_tree(self, w, c):
        try:
            w.configure(bg=c)
        except Exception:
            pass
        for ch in w.winfo_children():
            self._set_bg_tree(ch, c)

    def _hover(self, on):
        if not self._selected:
            c = SIDEHOV if on else SIDEBAR
            self._set_bg_tree(self, c)


# ── Join window ────────────────────────────────────────────────────────────────
class JoinWin(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Chat")
        self.configure(bg=WHITE)
        self.resizable(False, False)
        self.result = None
        w, h = 360, 270
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")

        cv = tk.Canvas(self, width=52, height=52, bg=WHITE,
                       bd=0, highlightthickness=0)
        cv.pack(pady=(28, 0))
        cv.create_oval(2, 2, 50, 50, fill=ACCENT, outline="")
        cv.create_text(26, 26, text="C", fill="white",
                       font=("Segoe UI", 20, "bold"))

        tk.Label(self, text="Chat", font=("Segoe UI", 16, "bold"),
                 bg=WHITE, fg=FG).pack(pady=(8, 2))
        tk.Label(self, text="Enter your name to continue",
                 font=FONTXS, bg=WHITE, fg=DIM).pack()

        ef = tk.Frame(self, bg=LINE, highlightthickness=1,
                      highlightbackground=LINE, highlightcolor=ACCENT)
        ef.pack(pady=16, padx=40, fill="x")
        self.ent = tk.Entry(ef, font=FONT, bg=WHITE, fg=FG,
                            insertbackground=FG, relief="flat",
                            bd=0, highlightthickness=0, justify="center")
        self.ent.pack(fill="x", ipady=8, padx=10)
        self.ent.focus()
        self.ent.bind("<Return>", self._go)
        self.ent.bind("<FocusIn>",
                      lambda e: ef.configure(highlightbackground=ACCENT))
        self.ent.bind("<FocusOut>",
                      lambda e: ef.configure(highlightbackground=LINE))

        tk.Button(self, text="Join →", font=FONTSB,
                  bg=ACCENT, fg="white", relief="flat",
                  activebackground="#4f46e5", activeforeground="white",
                  cursor="hand2", command=self._go,
                  padx=28, pady=8, bd=0).pack()

    def _go(self, _=None):
        n = self.ent.get().strip()
        if n:
            self.result = n
            self.destroy()


# ── Main application ───────────────────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self, name):
        super().__init__()
        self.my_id   = None
        self.my_name = name
        self.users   = []
        self.panes   = {}    # key -> Pane
        self.btns    = {}    # key -> ConvBtn
        self.active  = None
        self.unread  = {}

        self.title("Chat")
        self.configure(bg=WHITE)
        w, h = 980, 640
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
        self.minsize(760, 500)

        self._build()
        self.ws = WS(lambda d: self.after(0, self._handle, d))
        self.ws.connect(name)

    # ── skeleton ──────────────────────────────────────────────────────
    def _build(self):
        self.side = tk.Frame(self, bg=SIDEBAR, width=230)
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        tk.Frame(self.side, bg="#2a2a2a", width=1).pack(side="right", fill="y")

        # top
        top = tk.Frame(self.side, bg=SIDEBAR)
        top.pack(fill="x", padx=14, pady=(16, 10))
        tk.Label(top, text="Chat", font=("Segoe UI", 13, "bold"),
                 bg=SIDEBAR, fg="#f0f0f0").pack(side="left")
        self.cnt_lbl = tk.Label(top, text="", font=FONTXS,
                                 bg=SIDEBAR, fg=GREEN)
        self.cnt_lbl.pack(side="right")

        tk.Frame(self.side, bg="#2a2a2a", height=1).pack(fill="x")

        # action buttons
        abf = tk.Frame(self.side, bg=SIDEBAR)
        abf.pack(fill="x", padx=8, pady=6)
        self._abtn(abf, "+ New Group",   self._group_dialog)
        self._abtn(abf, "📢 Broadcast",  self._open_broadcast)

        tk.Frame(self.side, bg="#2a2a2a", height=1).pack(fill="x")
        tk.Label(self.side, text="DIRECT MESSAGES",
                 font=("Segoe UI", 7, "bold"), bg=SIDEBAR,
                 fg="#555555").pack(anchor="w", padx=14, pady=(10, 4))

        self.uframe = tk.Frame(self.side, bg=SIDEBAR)
        self.uframe.pack(fill="x")

        tk.Frame(self.side, bg="#2a2a2a", height=1).pack(fill="x", pady=(6, 0))
        tk.Label(self.side, text="CONVERSATIONS",
                 font=("Segoe UI", 7, "bold"), bg=SIDEBAR,
                 fg="#555555").pack(anchor="w", padx=14, pady=(8, 4))

        conv_wrap = tk.Frame(self.side, bg=SIDEBAR)
        conv_wrap.pack(fill="both", expand=True)
        conv_cv = tk.Canvas(conv_wrap, bg=SIDEBAR, bd=0, highlightthickness=0)
        conv_sb = tk.Scrollbar(conv_wrap, orient="vertical",
                               command=conv_cv.yview,
                               bg=SIDEBAR, troughcolor=SIDEBAR,
                               highlightthickness=0, bd=0, width=4)
        self.conv_inner = tk.Frame(conv_cv, bg=SIDEBAR)
        self.conv_inner.bind("<Configure>",
            lambda e: conv_cv.configure(
                scrollregion=conv_cv.bbox("all")))
        conv_cv.create_window((0, 0), window=self.conv_inner, anchor="nw")
        conv_cv.configure(yscrollcommand=conv_sb.set)
        conv_cv.pack(side="left", fill="both", expand=True)
        conv_sb.pack(side="right", fill="y")

        # me bar
        tk.Frame(self.side, bg="#2a2a2a", height=1).pack(fill="x", side="bottom")
        me_f = tk.Frame(self.side, bg="#111111")
        me_f.pack(fill="x", side="bottom")
        me_i = tk.Frame(me_f, bg="#111111")
        me_i.pack(fill="x", padx=10, pady=8)
        me_av = tk.Canvas(me_i, width=28, height=28, bg="#111111",
                          bd=0, highlightthickness=0)
        me_av.pack(side="left", padx=(0, 8))
        me_av.create_oval(1, 1, 27, 27, fill=ACCENT, outline="")
        me_av.create_text(14, 14,
            text=self.my_name[0].upper() if self.my_name else "?",
            fill="white", font=("Segoe UI", 9, "bold"))
        self.me_lbl = tk.Label(me_i, text=self.my_name,
                               font=FONTSB, bg="#111111", fg="#cccccc",
                               anchor="w")
        self.me_lbl.pack(side="left", fill="x", expand=True)
        tk.Label(me_i, text="●", font=("Segoe UI", 8),
                 bg="#111111", fg=GREEN).pack(side="right")

        # content
        self.content = tk.Frame(self, bg=BG)
        self.content.pack(side="right", fill="both", expand=True)
        self._placeholder()

    def _abtn(self, parent, text, cmd):
        tk.Button(parent, text=text, font=FONTXS,
                  bg="#252525", fg="#cccccc", relief="flat",
                  activebackground="#333333", activeforeground="#ffffff",
                  cursor="hand2", command=cmd,
                  anchor="w", padx=10, pady=5, bd=0).pack(fill="x", pady=2)

    def _placeholder(self):
        self.ph = tk.Frame(self.content, bg=BG)
        self.ph.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(self.ph, text="Select a conversation",
                 font=("Segoe UI", 13, "bold"), bg=BG, fg=FG).pack()
        tk.Label(self.ph,
                 text="Choose from the sidebar or start a new chat",
                 font=FONTXS, bg=BG, fg=DIM).pack(pady=4)

    # ── websocket handler ─────────────────────────────────────────────
    def _handle(self, d):
        t = d.get("type")

        if t == "registered":
            self.my_id   = d["id"]
            self.my_name = d["name"]
            self.me_lbl.config(text=self.my_name)

        elif t == "user_list":
            self.users = [u for u in d["users"] if u["id"] != self.my_id]
            self.cnt_lbl.config(text=f"● {len(d['users'])} online")
            self._refresh_users()

        elif t == "private":
            participants = frozenset(d["to"] + [d["from_id"]])
            key          = participants
            mine         = d["from_id"] == self.my_id
            group_name   = d.get("group_name", "")
            is_group     = len(participants) > 2

            if key not in self.panes:
                # DM arriving for first time, or group message before group_created was processed
                if is_group:
                    title = group_name or ", ".join(
                        self._resolve(set(d["to"]) | {d["from_id"]}))
                    self._new_conv(key, title, "Group chat", show=False)
                else:
                    title = self._resolve({d["from_id"]})[0] if not mine else \
                            self._resolve({uid for uid in key if uid != self.my_id})[0]
                    self._new_conv(key, title, "Private", show=False)

            if key in self.panes:
                mk = d.get("msg_kind", "text")
                if mk == "file":
                    self.panes[key].push_file(
                        d["from"],
                        d.get("file_name", "file"),
                        d.get("file_mimetype", ""),
                        d.get("file_data", ""),
                        d["time"], mine=mine)
                    preview = f"📎 {d.get('file_name','file')}"
                else:
                    self.panes[key].push_text(
                        d["from"], d["text"], d["time"], mine=mine)
                    preview = ("You: " if mine else "") + d["text"]

                if key in self.btns:
                    self.btns[key].update_sub(
                        preview[:30] + "…" if len(preview) > 30 else preview)
                    if self.active != key:
                        self.unread[key] = self.unread.get(key, 0) + 1
                        self.btns[key].set_badge(self.unread[key])

        elif t == "group_created":
            # Another user created a group and added me — show it immediately
            participants = frozenset(d["to"] + [d["from_id"]])
            key          = participants
            group_name   = d.get("group_name", "Group")
            if key not in self.panes:
                self._new_conv(key, group_name, "Group chat", show=False)
                self.panes[key]._group_name = group_name
                # Show a system notice inside the pane
                self.panes[key].push_text(
                    "System",
                    f'{d["from"]} added you to "{group_name}"',
                    d["time"], mine=False)
                self.btns[key].update_sub(f'Added by {d["from"]}')

        elif t == "broadcast":
            key  = "bc"
            mine = d["from"] == self.my_name
            if key not in self.panes:
                self._new_conv(key, "Broadcast", "Everyone", show=False)
            mk = d.get("msg_kind", "text")
            if mk == "file":
                self.panes[key].push_file(
                    d["from"],
                    d.get("file_name", "file"),
                    d.get("file_mimetype", ""),
                    d.get("file_data", ""),
                    d["time"], mine=mine)
                preview = f"📎 {d.get('file_name','file')}"
            else:
                self.panes[key].push_text(
                    d["from"], d["text"], d["time"], mine=mine)
                preview = ("You: " if mine else d["from"] + ": ") + d["text"]

            if key in self.btns:
                self.btns[key].update_sub(
                    preview[:30] + "…" if len(preview) > 30 else preview)
                if self.active != key:
                    self.unread[key] = self.unread.get(key, 0) + 1
                    self.btns[key].set_badge(self.unread[key])

        elif t == "_error":
            messagebox.showerror("Connection Error", d["msg"])

    # ── sidebar users ─────────────────────────────────────────────────
    def _refresh_users(self):
        for w in self.uframe.winfo_children():
            w.destroy()
        for u in self.users:
            row = tk.Frame(self.uframe, bg=SIDEBAR, cursor="hand2")
            row.pack(fill="x", padx=10, pady=2)
            row.bind("<Button-1>",
                     lambda e, i=u["id"], n=u["name"]: self._open_private(i, n))
            row.bind("<Enter>", lambda e, r=row: r.configure(bg=SIDEHOV))
            row.bind("<Leave>", lambda e, r=row: r.configure(bg=SIDEBAR))
            tk.Label(row, text="●", font=("Segoe UI", 7),
                     bg=SIDEBAR, fg=GREEN).pack(side="left", padx=(4, 4))
            lbl = tk.Label(row, text=u["name"], font=FONTXS,
                           bg=SIDEBAR, fg="#cccccc", anchor="w", pady=4)
            lbl.pack(side="left", fill="x", expand=True)
            lbl.bind("<Button-1>",
                     lambda e, i=u["id"], n=u["name"]: self._open_private(i, n))

    # ── conversation management ───────────────────────────────────────
    def _new_conv(self, key, title, sub, show=True):
        """Create pane + sidebar entry. show=False means add silently."""
        pane = Pane(self.content, title,
                    lambda txt, k=key: self._send_text(k, txt),
                    lambda path, k=key: self._send_file(k, path))
        self.panes[key] = pane
        self.unread[key] = 0

        btn = ConvBtn(self.conv_inner, title, sub,
                      on_click=lambda k=key: self._show(k),
                      on_close=lambda k=key: self._close_conv(k))
        btn.pack(fill="x")
        self.btns[key] = btn

        if show:
            self._show(key)

    def _show(self, key):
        if self.active == key:
            return
        if self.active and self.active in self.btns:
            self.btns[self.active].select(False)
        if hasattr(self, "ph") and self.ph.winfo_exists():
            self.ph.destroy()
        for p in self.panes.values():
            p.place_forget()
        self.panes[key].place(relx=0, rely=0, relwidth=1, relheight=1)
        self.active = key
        self.unread[key] = 0
        if key in self.btns:
            self.btns[key].set_badge(0)
            self.btns[key].select(True)

    def _close_conv(self, key):
        if key in self.panes:
            self.panes[key].destroy()
            del self.panes[key]
        if key in self.btns:
            self.btns[key].destroy()
            del self.btns[key]
        if self.active == key:
            self.active = None
            rem = list(self.panes.keys())
            if rem:
                self._show(rem[-1])
            else:
                self._placeholder()

    # ── openers ───────────────────────────────────────────────────────
    def _open_private(self, uid, uname):
        key = frozenset([self.my_id, uid])
        if key in self.panes:
            self._show(key)
        else:
            self._new_conv(key, uname, "Private")

    def _open_broadcast(self):
        if "bc" in self.panes:
            self._show("bc")
        else:
            self._new_conv("bc", "Broadcast", "Everyone")

    def _group_dialog(self):
        if not self.users:
            messagebox.showinfo("Group Chat", "No other users online.")
            return

        dlg = tk.Toplevel(self)
        dlg.title("New Group Chat")
        dlg.configure(bg=WHITE)
        dlg.geometry("300x390")
        dlg.resizable(False, False)
        dlg.grab_set()

        tk.Label(dlg, text="New Group Chat",
                 font=("Segoe UI", 13, "bold"), bg=WHITE, fg=FG).pack(pady=(20, 4))
        tk.Label(dlg, text="Select members to add",
                 font=FONTXS, bg=WHITE, fg=DIM).pack()
        tk.Frame(dlg, bg=LINE, height=1).pack(fill="x", padx=20, pady=10)

        vs = {}
        for u in self.users:
            v = tk.BooleanVar()
            vs[u["id"]] = (v, u["name"])
            row = tk.Frame(dlg, bg=WHITE)
            row.pack(fill="x", padx=24, pady=3)
            tk.Label(row, text="●", font=("Segoe UI", 7),
                     bg=WHITE, fg=GREEN).pack(side="left", padx=(0, 6))
            tk.Checkbutton(row, text=u["name"], variable=v,
                           font=FONT, bg=WHITE, fg=FG,
                           activebackground=WHITE, selectcolor=BG,
                           highlightthickness=0, bd=0).pack(side="left")

        tk.Frame(dlg, bg=LINE, height=1).pack(fill="x", padx=20, pady=10)
        tk.Label(dlg, text="Group name (optional)",
                 font=FONTXS, bg=WHITE, fg=DIM).pack()
        nf = tk.Frame(dlg, bg=LINE, highlightthickness=1,
                      highlightbackground=LINE, highlightcolor=ACCENT)
        nf.pack(padx=24, fill="x", pady=6)
        name_ent = tk.Entry(nf, font=FONT, bg=WHITE, fg=FG,
                            insertbackground=FG, relief="flat",
                            bd=0, highlightthickness=0)
        name_ent.pack(fill="x", ipady=6, padx=8)

        def create():
            sel = [uid for uid, (v, _) in vs.items() if v.get()]
            if not sel:
                messagebox.showwarning("Group Chat",
                                       "Select at least one member.",
                                       parent=dlg)
                return
            grp_name = name_ent.get().strip()
            if not grp_name:
                grp_name = ", ".join(
                    [n for _, (v, n) in vs.items() if v.get()])
            dlg.destroy()
            key = frozenset(sel + [self.my_id])
            if key in self.panes:
                self._show(key)
            else:
                # Creator sees the group immediately
                self._new_conv(key, grp_name, "Group chat", show=True)
                self.panes[key]._group_name = grp_name
                # Notify all members right away so they see the group too
                self.ws.send({
                    "type":       "group_created",
                    "to":         sel,          # everyone except creator
                    "group_name": grp_name,
                })

        tk.Button(dlg, text="Create Group", font=FONTSB,
                  bg=ACCENT, fg="white", relief="flat",
                  activebackground="#4f46e5", cursor="hand2",
                  command=create, padx=20, pady=8, bd=0).pack(pady=4)

    # ── send text ─────────────────────────────────────────────────────
    def _send_text(self, key, text):
        group_name = getattr(self.panes.get(key), "_group_name", "")
        if key == "bc":
            self.ws.send({"type": "broadcast", "text": text,
                          "msg_kind": "text"})
        else:
            self.ws.send({"type": "private",
                          "to": [i for i in key if i != self.my_id],
                          "text": text,
                          "group_name": group_name,
                          "msg_kind": "text"})

    # ── send file ─────────────────────────────────────────────────────
    def _send_file(self, key, path):
        try:
            fname = os.path.basename(path)
            mime, _ = mimetypes.guess_type(path)
            mime = mime or "application/octet-stream"

            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()

            group_name = getattr(self.panes.get(key), "_group_name", "")

            if key == "bc":
                self.ws.send({
                    "type":          "broadcast",
                    "msg_kind":      "file",
                    "file_data":     b64,
                    "file_name":     fname,
                    "file_mimetype": mime,
                })
            else:
                self.ws.send({
                    "type":          "private",
                    "to":            [i for i in key if i != self.my_id],
                    "group_name":    group_name,
                    "msg_kind":      "file",
                    "file_data":     b64,
                    "file_name":     fname,
                    "file_mimetype": mime,
                })
        except Exception as e:
            messagebox.showerror("File error", str(e))

    # ── resolve ids → names ───────────────────────────────────────────
    def _resolve(self, ids):
        m = {u["id"]: u["name"] for u in self.users}
        m[self.my_id] = self.my_name
        return [m.get(i, i) for i in ids]


# ── entry ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    j = JoinWin()
    j.mainloop()
    if j.result:
        App(j.result).mainloop()