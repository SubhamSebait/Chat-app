import tkinter as tk
from tkinter import messagebox, filedialog
import asyncio, threading, json, websockets
import base64, os, mimetypes, tempfile, subprocess, sys
from PIL import Image, ImageTk, ImageDraw, ImageFilter

SB_TOP    = "#2d1b69"   
SB_BOT    = "#11998e"   
SB_MID    = "#1e2d6e"   
SB_SEL    = "#3d2a8a"   
SB_HOV    = "#382070"
CORAL     = "#ff6b6b"
CORAL_DK  = "#e8435a"
AMBER     = "#ffd93d"
TEAL      = "#11998e"
TEAL_LT   = "#6ee7df"
PURPLE    = "#7c3aed"
PURPLE_LT = "#a78bfa"

BG_MAIN   = "#f0ebff"   
CHAT_BG   = "#f7f5ff"
WHITE     = "#ffffff"
LINE      = "#e0d8ff"

FG_DARK   = "#1a1040"
FG_MID    = "#6b5b95"
FG_LIGHT  = "#ffffff"
FG_DIM    = "#a89bc2"

SEND_BG   = "#e8435a"   
SEND_FG   = "#ffffff"
RECV_BG   = "#ffffff"
RECV_FG   = "#1a1040"
RECV_BD   = "#d8cfff"

GREEN     = "#06d6a0"   

FONT      = ("Trebuchet MS", 10)
FONTS     = ("Trebuchet MS", 9)
FONTXS    = ("Trebuchet MS", 8)
FONTB     = ("Trebuchet MS", 13, "bold")
FONTSB    = ("Trebuchet MS", 9, "bold")
FONTLG    = ("Trebuchet MS", 18, "bold")

WS_URL    = "ws://localhost:8765"
MAX_IMG_W = 200


def open_extern(path):
    try:
        if sys.platform == "win32":   os.startfile(path)
        elif sys.platform == "darwin": subprocess.Popen(["open", path])
        else:                          subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror("Open", str(e))

def save_tmp(b64, fname):
    raw = base64.b64decode(b64)
    ext = os.path.splitext(fname)[1] or ".bin"
    fd, p = tempfile.mkstemp(suffix=ext)
    with os.fdopen(fd, "wb") as f: f.write(raw)
    return p

def make_gradient_img(w, h, c1, c2, vertical=True):
    """Return a PIL Image with a linear gradient."""
    img = Image.new("RGB", (w, h))
    r1,g1,b1 = int(c1[1:3],16), int(c1[3:5],16), int(c1[5:7],16)
    r2,g2,b2 = int(c2[1:3],16), int(c2[3:5],16), int(c2[5:7],16)
    steps = h if vertical else w
    for i in range(steps):
        t = i / max(steps-1, 1)
        r = int(r1 + (r2-r1)*t)
        g = int(g1 + (g2-g1)*t)
        b = int(b1 + (b2-b1)*t)
        if vertical:
            img.paste((r,g,b), (0,i,w,i+1))
        else:
            img.paste((r,g,b), (i,0,i+1,h))
    return img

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
            self.ws = await websockets.connect(WS_URL, max_size=50*1024*1024)
            await self.ws.send(json.dumps({"type":"register","name":name}))
            async for raw in self.ws:
                self.cb(json.loads(raw))
        except Exception as e:
            self.cb({"type":"_error","msg":str(e)})

    def send(self, d):
        if self.ws:
            asyncio.run_coroutine_threadsafe(
                self.ws.send(json.dumps(d)), self.loop)


class GradientFrame(tk.Canvas):
    """A canvas that paints a vertical gradient and acts like a Frame."""
    def __init__(self, master, c1, c2, **kw):
        super().__init__(master, bd=0, highlightthickness=0, **kw)
        self.c1, self.c2 = c1, c2
        self.bind("<Configure>", self._draw)

    def _draw(self, e=None):
        self.delete("gradient")
        w, h = self.winfo_width(), self.winfo_height()
        r1,g1,b1 = int(self.c1[1:3],16),int(self.c1[3:5],16),int(self.c1[5:7],16)
        r2,g2,b2 = int(self.c2[1:3],16),int(self.c2[3:5],16),int(self.c2[5:7],16)
        steps = max(h, 1)
        for i in range(steps):
            t = i / steps
            r = int(r1+(r2-r1)*t)
            g = int(g1+(g2-g1)*t)
            b = int(b1+(b2-b1)*t)
            color = f"#{r:02x}{g:02x}{b:02x}"
            self.create_line(0,i,w,i, fill=color, tags="gradient")
        self.lower("gradient")


class Pane(tk.Frame):
    def __init__(self, master, title, send_text_cb, send_file_cb,
                 leave_cb=None, is_group=False):
        super().__init__(master, bg=CHAT_BG)
        self.send_text_cb = send_text_cb
        self.send_file_cb = send_file_cb
        self.leave_cb     = leave_cb
        self.is_group     = is_group
        self._photos      = []
        self._group_name  = ""
        self._left        = False

        
        hdr = tk.Frame(self, bg=PURPLE, pady=0)
        hdr.pack(fill="x")

        hdr_cv = tk.Canvas(hdr, height=62, bd=0, highlightthickness=0,
                           bg=PURPLE)
        hdr_cv.pack(fill="x")
        hdr_cv.bind("<Configure>", lambda e: self._draw_header(hdr_cv, title))
        self._hdr_cv    = hdr_cv
        self._hdr_title = title

        if is_group and leave_cb:
            leave_btn = tk.Button(hdr, text="Leave  🚪", font=FONTXS,
                                  bg="#c0392b", fg=WHITE, relief="flat",
                                  activebackground="#922b21",
                                  activeforeground=WHITE,
                                  cursor="hand2", command=self._confirm_leave,
                                  padx=10, pady=6, bd=0)
            leave_btn.place(relx=1.0, rely=0.5, anchor="e", x=-10)

        wrap = tk.Frame(self, bg=CHAT_BG)
        wrap.pack(fill="both", expand=True)

        self.cv  = tk.Canvas(wrap, bg=CHAT_BG, bd=0, highlightthickness=0)
        self.sb  = tk.Scrollbar(wrap, orient="vertical",
                                command=self.cv.yview,
                                bg=BG_MAIN, troughcolor=BG_MAIN,
                                highlightthickness=0, bd=0, width=6)
        self.inn = tk.Frame(self.cv, bg=CHAT_BG)
        self.inn.bind("<Configure>",
                      lambda e: self.cv.configure(
                          scrollregion=self.cv.bbox("all")))
        self.cv.create_window((0,0), window=self.inn, anchor="nw")
        self.cv.configure(yscrollcommand=self.sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")
        self.cv.bind_all("<MouseWheel>",
                         lambda e: self.cv.yview_scroll(
                             -1*(e.delta//120), "units"))

        bar_bg = tk.Frame(self, bg=BG_MAIN, pady=10)
        bar_bg.pack(fill="x", padx=0)

        bar = tk.Frame(bar_bg, bg=BG_MAIN)
        bar.pack(fill="x", padx=14)

        att = tk.Button(bar, text="📎", font=("Trebuchet MS", 13),
                        bg=CORAL, fg=WHITE, relief="flat",
                        activebackground=CORAL_DK, activeforeground=WHITE,
                        cursor="hand2", command=self._pick,
                        padx=6, pady=4, bd=0)
        att.pack(side="left", padx=(0,8))

        ef = tk.Frame(bar, bg=WHITE,
                      highlightthickness=2,
                      highlightbackground=PURPLE_LT,
                      highlightcolor=PURPLE)
        ef.pack(side="left", fill="x", expand=True, padx=(0,8))

        self.ent = tk.Entry(ef, font=FONT, bg=WHITE, fg=FG_DARK,
                            insertbackground=PURPLE, relief="flat",
                            bd=0, highlightthickness=0)
        self.ent.pack(fill="x", ipady=9, padx=12)
        self.ent.bind("<Return>", self._send_text)
        self.ent.bind("<FocusIn>",
                      lambda e: ef.configure(highlightbackground=PURPLE))
        self.ent.bind("<FocusOut>",
                      lambda e: ef.configure(highlightbackground=PURPLE_LT))

        send_btn = tk.Button(bar, text="  Send ➤  ", font=FONTSB,
                             bg=CORAL, fg=WHITE, relief="flat",
                             activebackground=CORAL_DK, activeforeground=WHITE,
                             cursor="hand2", command=self._send_text,
                             pady=9, padx=4, bd=0)
        send_btn.pack(side="right")

    def _draw_header(self, cv, title):
        cv.delete("all")
        w = cv.winfo_width()
        if w < 2: return
        # gradient purple → teal
        r1,g1,b1 = 0x7c,0x3a,0xed
        r2,g2,b2 = 0x11,0x99,0x8e
        for i in range(w):
            t = i/w
            r = int(r1+(r2-r1)*t)
            g = int(g1+(g2-g1)*t)
            b = int(b1+(b2-b1)*t)
            cv.create_line(i,0,i,62, fill=f"#{r:02x}{g:02x}{b:02x}")
        cv.create_oval(12,12,48,48, fill=AMBER, outline="")
        cv.create_text(30, 30, text=title[0].upper(),
                       fill=FG_DARK, font=("Trebuchet MS",14,"bold"))
        cv.create_text(58, 22, text=title,
                       fill=WHITE, font=("Trebuchet MS",12,"bold"),
                       anchor="w")
        cv.create_text(58, 40, text="● active now",
                       fill=TEAL_LT, font=("Trebuchet MS",8),
                       anchor="w")

    def _confirm_leave(self):
        if messagebox.askyesno("Leave Group",
                               "Leave "" + self._group_name + ""?\nYou will stop receiving messages."):
            if self.leave_cb:
                self.leave_cb()

    def lock_input(self):
        """Disable input after leaving group."""
        self._left = True
        self.ent.config(state="disabled", bg="#e8e0ff",
                        disabledbackground="#e8e0ff")
        self.push_system("You left this group", "")

    def _send_text(self, _=None):
        if self._left:
            return
        t = self.ent.get().strip()
        if t:
            self.send_text_cb(t)
            self.ent.delete(0,"end")

    def _pick(self):
        if self._left: return
        path = filedialog.askopenfilename(
            title="Choose a file",
            filetypes=[("All files","*.*"),
                       ("Images","*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
                       ("Documents","*.pdf *.docx *.xlsx *.txt"),
                       ("Video","*.mp4 *.mov *.avi"),
                       ("Audio","*.mp3 *.wav *.ogg")])
        if path: self.send_file_cb(path)

    def push_text(self, sender, text, ts, mine=False):
        row = tk.Frame(self.inn, bg=CHAT_BG, pady=5)
        row.pack(fill="x", padx=14)
        self._meta(row, sender, ts, mine)

        outer = tk.Frame(row,
                         bg=SEND_BG if mine else RECV_BG,
                         highlightthickness=1 if not mine else 0,
                         highlightbackground=RECV_BD)
        outer.pack(anchor="e" if mine else "w")

        tk.Label(outer, text=text, font=FONT,
                 bg=SEND_BG if mine else RECV_BG,
                 fg=SEND_FG if mine else RECV_FG,
                 wraplength=380, justify="left",
                 padx=13, pady=8).pack()
        self._scroll()

    def push_file(self, sender, fname, fmime, b64, ts, mine=False):
        row = tk.Frame(self.inn, bg=CHAT_BG, pady=5)
        row.pack(fill="x", padx=14)
        self._meta(row, sender, ts, mine)
        if fmime.startswith("image/"):
            self._show_image(row, b64, fname, mine)
        else:
            self._show_file(row, fname, b64, mine)
        self._scroll()

    def push_system(self, text, ts):
        row = tk.Frame(self.inn, bg=CHAT_BG, pady=4)
        row.pack(fill="x")
        lbl = tk.Label(row, text=f"  🔔  {text}  ",
                       font=FONTXS, bg=AMBER, fg=FG_DARK,
                       padx=8, pady=3)
        lbl.pack(anchor="center")
        self._scroll()

    def _meta(self, row, sender, ts, mine):
        t = ts if mine else f"{sender}  ·  {ts}"
        tk.Label(row, text=t, font=FONTXS, bg=CHAT_BG,
                 fg=FG_DIM).pack(anchor="e" if mine else "w")

    def _show_image(self, row, b64, fname, mine):
        try:
            import io
            img   = Image.open(io.BytesIO(base64.b64decode(b64)))
            ratio = MAX_IMG_W / img.width if img.width > MAX_IMG_W else 1
            img   = img.resize((int(img.width*ratio), int(img.height*ratio)),
                               Image.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            self._photos.append(photo)
            fr = tk.Frame(row,
                          bg=SEND_BG if mine else RECV_BG,
                          padx=4, pady=4,
                          highlightthickness=1 if not mine else 0,
                          highlightbackground=RECV_BD)
            fr.pack(anchor="e" if mine else "w")
            lbl = tk.Label(fr, image=photo,
                           bg=SEND_BG if mine else RECV_BG,
                           cursor="hand2")
            lbl.pack()
            lbl.bind("<Button-1>",
                     lambda e, d=b64, n=fname: open_extern(save_tmp(d,n)))
            tk.Label(fr, text=fname, font=FONTXS,
                     bg=SEND_BG if mine else RECV_BG,
                     fg=SEND_FG if mine else FG_DIM).pack()
        except Exception:
            self._show_file(row, fname, b64, mine)

    def _show_file(self, row, fname, b64, mine):
        fr = tk.Frame(row,
                      bg=SEND_BG if mine else RECV_BG,
                      padx=12, pady=8,
                      highlightthickness=1 if not mine else 0,
                      highlightbackground=RECV_BD)
        fr.pack(anchor="e" if mine else "w")
        tk.Label(fr, text=f"📄  {fname}", font=FONT,
                 bg=SEND_BG if mine else RECV_BG,
                 fg=SEND_FG if mine else RECV_FG).pack(anchor="w")
        tk.Button(fr, text="Open / Save", font=FONTXS,
                  bg=AMBER, fg=FG_DARK, relief="flat",
                  cursor="hand2",
                  activebackground="#ffc300",
                  command=lambda d=b64, n=fname: open_extern(save_tmp(d,n)),
                  padx=8, pady=3, bd=0).pack(anchor="w", pady=(5,0))

    def _scroll(self):
        self.cv.update_idletasks()
        self.cv.yview_moveto(1.0)


class ConvBtn(tk.Frame):
    def __init__(self, master, label, sub, on_click, on_close=None):
        super().__init__(master, bg=SB_MID, cursor="hand2")
        self._sel = False
        self.bind("<Button-1>", lambda e: on_click())
        self.bind("<Enter>",    lambda e: self._hover(True))
        self.bind("<Leave>",    lambda e: self._hover(False))

        inner = tk.Frame(self, bg=SB_MID)
        inner.pack(fill="x", padx=10, pady=7)
        inner.bind("<Button-1>", lambda e: on_click())

        av = tk.Canvas(inner, width=32, height=32, bg=SB_MID,
                       bd=0, highlightthickness=0)
        av.pack(side="left", padx=(0,8))
        av.create_oval(1,1,31,31, fill=CORAL, outline="")
        av.create_text(16,16, text=label[0].upper(),
                       fill=WHITE, font=("Trebuchet MS",11,"bold"))
        av.bind("<Button-1>", lambda e: on_click())

        txt = tk.Frame(inner, bg=SB_MID)
        txt.pack(side="left", fill="x", expand=True)
        txt.bind("<Button-1>", lambda e: on_click())

        self.nlbl = tk.Label(txt, text=label, font=FONTSB,
                              bg=SB_MID, fg=WHITE, anchor="w")
        self.nlbl.pack(fill="x")
        self.nlbl.bind("<Button-1>", lambda e: on_click())

        self.slbl = tk.Label(txt, text=sub, font=FONTXS,
                              bg=SB_MID, fg="#a0c4c0", anchor="w")
        self.slbl.pack(fill="x")
        self.slbl.bind("<Button-1>", lambda e: on_click())

        self.badge = tk.Label(inner, text="", font=FONTXS,
                              bg=AMBER, fg=FG_DARK, width=2)

        if on_close:
            cl = tk.Label(inner, text="✕", font=("Trebuchet MS",10),
                          bg=SB_MID, fg="#8899aa", cursor="hand2")
            cl.pack(side="right", padx=(0,2))
            cl.bind("<Button-1>", lambda e: on_close())

        self.badge.pack(side="right", padx=(0,4))

    def set_badge(self, n):
        if n > 0:
            self.badge.config(text=str(n))
            self.badge.pack(side="right", padx=(0,4))
        else:
            self.badge.config(text="")

    def update_sub(self, t):
        self.slbl.config(text=t)

    def select(self, yes):
        self._sel = yes
        c = SB_SEL if yes else SB_MID
        self._tree_bg(self, c)

    def _tree_bg(self, w, c):
        try: w.configure(bg=c)
        except: pass
        for ch in w.winfo_children(): self._tree_bg(ch, c)

    def _hover(self, on):
        if not self._sel:
            self._tree_bg(self, SB_HOV if on else SB_MID)


class JoinWin(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Chat — Join")
        self.configure(bg=SB_TOP)
        self.resizable(False, False)
        self.result = None
        w, h = 400, 320
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")

        gc = GradientFrame(self, SB_TOP, SB_BOT)
        gc.place(relx=0, rely=0, relwidth=1, relheight=1)

        card = tk.Frame(gc, bg=WHITE, padx=30, pady=28)
        card.place(relx=0.5, rely=0.5, anchor="center", width=320)

        cv = tk.Canvas(card, width=56, height=56, bg=WHITE,
                       bd=0, highlightthickness=0)
        cv.pack(pady=(0,6))
        cv.create_oval(2,2,54,54, fill=PURPLE, outline="")
        cv.create_text(28,28, text="💬", font=("Trebuchet MS",20))

        tk.Label(card, text="Welcome to Chat",
                 font=("Trebuchet MS",15,"bold"),
                 bg=WHITE, fg=FG_DARK).pack()
        tk.Label(card, text="Enter your name to get started",
                 font=FONTXS, bg=WHITE, fg=FG_MID).pack(pady=(2,14))

        ef = tk.Frame(card, bg=WHITE,
                      highlightthickness=2,
                      highlightbackground=PURPLE_LT,
                      highlightcolor=PURPLE)
        ef.pack(fill="x", pady=(0,14))
        self.ent = tk.Entry(ef, font=FONT, bg=WHITE, fg=FG_DARK,
                            insertbackground=PURPLE, relief="flat",
                            bd=0, highlightthickness=0, justify="center")
        self.ent.pack(fill="x", ipady=9, padx=10)
        self.ent.focus()
        self.ent.bind("<Return>", self._go)
        self.ent.bind("<FocusIn>",
                      lambda e: ef.configure(highlightbackground=PURPLE))
        self.ent.bind("<FocusOut>",
                      lambda e: ef.configure(highlightbackground=PURPLE_LT))

        btn = tk.Button(card, text="Join Now ➤", font=("Trebuchet MS",10,"bold"),
                        bg=CORAL, fg=WHITE, relief="flat",
                        activebackground=CORAL_DK, activeforeground=WHITE,
                        cursor="hand2", command=self._go,
                        pady=10, bd=0)
        btn.pack(fill="x")

    def _go(self, _=None):
        n = self.ent.get().strip()
        if n:
            self.result = n
            self.destroy()


class App(tk.Tk):
    def __init__(self, name):
        super().__init__()
        self.my_id   = None
        self.my_name = name
        self.users   = []
        self.panes   = {}
        self.btns    = {}
        self.active  = None
        self.unread  = {}

        self.title("Chat")
        self.configure(bg=BG_MAIN)
        w, h = 1020, 660
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
        self.minsize(780, 500)

        self._build()
        self.ws = WS(lambda d: self.after(0, self._handle, d))
        self.ws.connect(name)

    def _build(self):
        sb_outer = tk.Frame(self, bg=SB_TOP, width=235)
        sb_outer.pack(side="left", fill="y")
        sb_outer.pack_propagate(False)

        self._sb_gc = GradientFrame(sb_outer, SB_TOP, SB_BOT)
        self._sb_gc.place(relx=0, rely=0, relwidth=1, relheight=1)

        top = tk.Frame(self._sb_gc, bg=SB_TOP)
        top.place(relx=0, rely=0, relwidth=1)
        tk.Label(top, text="  💬  Chat",
                 font=("Trebuchet MS",13,"bold"),
                 bg=SB_TOP, fg=WHITE,
                 pady=14).pack(side="left")
        self.cnt_lbl = tk.Label(top, text="", font=FONTXS,
                                 bg=SB_TOP, fg=GREEN)
        self.cnt_lbl.pack(side="right", padx=12)

        tk.Frame(self._sb_gc, bg="#2a3a7a", height=1).place(
            relx=0, y=48, relwidth=1)

        inner_host = tk.Frame(self._sb_gc, bg=SB_MID)
        inner_host.place(relx=0, y=50, relwidth=1, relheight=0.85)

        abf = tk.Frame(inner_host, bg=SB_MID)
        abf.pack(fill="x", padx=8, pady=8)
        self._sbtn(abf, "＋  New Group",  self._group_dialog, TEAL)
        self._sbtn(abf, "📢  Broadcast",  self._open_broadcast, AMBER, fg=FG_DARK)

        tk.Frame(inner_host, bg="#253070", height=1).pack(fill="x", padx=10)

        tk.Label(inner_host, text="ONLINE USERS",
                 font=("Trebuchet MS",7,"bold"),
                 bg=SB_MID, fg="#80b4b0",
                 anchor="w").pack(anchor="w", padx=14, pady=(10,4))

        self.uframe = tk.Frame(inner_host, bg=SB_MID)
        self.uframe.pack(fill="x")

        tk.Frame(inner_host, bg="#253070", height=1).pack(
            fill="x", padx=10, pady=(6,0))

        tk.Label(inner_host, text="CONVERSATIONS",
                 font=("Trebuchet MS",7,"bold"),
                 bg=SB_MID, fg="#80b4b0",
                 anchor="w").pack(anchor="w", padx=14, pady=(8,4))

        conv_wrap = tk.Frame(inner_host, bg=SB_MID)
        conv_wrap.pack(fill="both", expand=True)
        conv_cv = tk.Canvas(conv_wrap, bg=SB_MID, bd=0, highlightthickness=0)
        conv_sb = tk.Scrollbar(conv_wrap, orient="vertical",
                               command=conv_cv.yview,
                               bg=SB_MID, troughcolor=SB_MID,
                               highlightthickness=0, bd=0, width=4)
        self.conv_inner = tk.Frame(conv_cv, bg=SB_MID)
        self.conv_inner.bind("<Configure>",
            lambda e: conv_cv.configure(scrollregion=conv_cv.bbox("all")))
        conv_cv.create_window((0,0), window=self.conv_inner, anchor="nw")
        conv_cv.configure(yscrollcommand=conv_sb.set)
        conv_cv.pack(side="left", fill="both", expand=True)
        conv_sb.pack(side="right", fill="y")

        me_f = tk.Frame(self._sb_gc, bg=SB_TOP)
        me_f.place(relx=0, rely=0.88, relwidth=1, relheight=0.12)
        tk.Frame(me_f, bg="#2a3a7a", height=1).pack(fill="x")
        me_i = tk.Frame(me_f, bg=SB_TOP)
        me_i.pack(fill="x", padx=12, pady=8)

        me_av = tk.Canvas(me_i, width=30, height=30, bg=SB_TOP,
                          bd=0, highlightthickness=0)
        me_av.pack(side="left", padx=(0,8))
        me_av.create_oval(1,1,29,29, fill=AMBER, outline="")
        me_av.create_text(15,15,
            text=self.my_name[0].upper() if self.my_name else "?",
            fill=FG_DARK, font=("Trebuchet MS",10,"bold"))

        self.me_lbl = tk.Label(me_i, text=self.my_name,
                               font=FONTSB, bg=SB_TOP, fg=WHITE, anchor="w")
        self.me_lbl.pack(side="left", fill="x", expand=True)
        tk.Label(me_i, text="●", font=("Trebuchet MS",8),
                 bg=SB_TOP, fg=GREEN).pack(side="right")

        # ── content area ──────────────────────────────────────────────
        self.content = tk.Frame(self, bg=CHAT_BG)
        self.content.pack(side="right", fill="both", expand=True)
        self._placeholder()

    def _sbtn(self, parent, text, cmd, bg=PURPLE, fg=WHITE):
        b = tk.Button(parent, text=text, font=FONTXS,
                      bg=bg, fg=fg, relief="flat",
                      activebackground=CORAL, activeforeground=WHITE,
                      cursor="hand2", command=cmd,
                      anchor="w", padx=12, pady=7, bd=0)
        b.pack(fill="x", pady=3)

    def _placeholder(self):
        self.ph = tk.Frame(self.content, bg=CHAT_BG)
        self.ph.place(relx=0.5, rely=0.5, anchor="center")
        cv = tk.Canvas(self.ph, width=80, height=80, bg=CHAT_BG,
                       bd=0, highlightthickness=0)
        cv.pack(pady=(0,12))
        cv.create_oval(4,4,76,76, fill=BG_MAIN, outline=PURPLE_LT, width=2)
        cv.create_text(40,40, text="💬", font=("Trebuchet MS",28))
        tk.Label(self.ph, text="Pick a conversation",
                 font=("Trebuchet MS",14,"bold"),
                 bg=CHAT_BG, fg=FG_DARK).pack()
        tk.Label(self.ph,
                 text="Select someone from the sidebar or create a group",
                 font=FONTXS, bg=CHAT_BG, fg=FG_MID).pack(pady=4)

    # ── ws handler ────────────────────────────────────────────────────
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

        elif t == "group_left":
            # Someone else left a group I am in
            remaining = d.get("remaining", [])
            gn        = d.get("group_name", "Group")
            leaver    = d["from"]
            ts        = d["time"]
            # Find the matching pane: a group key that contains from_id and me
            from_id = d["from_id"]
            for key, pane in list(self.panes.items()):
                if key == "bc": continue
                if isinstance(key, frozenset) and from_id in key and self.my_id in key:
                    pane.push_system(f"{leaver} left the group", ts)
                    if key in self.btns:
                        self.btns[key].update_sub(f"{leaver} left the group")
                    break

        elif t == "group_created":
            parts = frozenset(d["to"] + [d["from_id"]])
            if parts not in self.panes:
                gn = d.get("group_name", "Group")
                self._new_conv(parts, gn, "Group chat", show=False, is_group=True)
                self.panes[parts]._group_name = gn
                self.panes[parts].push_system(
                    f'{d["from"]} added you to "{gn}"', d["time"])
                self.btns[parts].update_sub(f'Added by {d["from"]}')

        elif t == "private":
            parts = frozenset(d["to"] + [d["from_id"]])
            key   = parts
            mine  = d["from_id"] == self.my_id
            gn    = d.get("group_name","")
            is_grp = len(parts) > 2

            if key not in self.panes:
                if is_grp:
                    title = gn or ", ".join(
                        self._resolve(set(d["to"]) | {d["from_id"]}))
                    self._new_conv(key, title, "Group chat", show=False, is_group=True)
                else:
                    title = (self._resolve({d["from_id"]})[0] if not mine
                             else self._resolve(
                                 {i for i in key if i != self.my_id})[0])
                    self._new_conv(key, title, "Private", show=False)

            if key in self.panes:
                mk = d.get("msg_kind","text")
                if mk == "file":
                    self.panes[key].push_file(
                        d["from"], d.get("file_name","file"),
                        d.get("file_mimetype",""),
                        d.get("file_data",""), d["time"], mine=mine)
                    preview = f"📎 {d.get('file_name','file')}"
                else:
                    self.panes[key].push_text(
                        d["from"], d["text"], d["time"], mine=mine)
                    preview = ("You: " if mine else "") + d["text"]

                if key in self.btns:
                    self.btns[key].update_sub(
                        preview[:30]+"…" if len(preview)>30 else preview)
                    if self.active != key:
                        self.unread[key] = self.unread.get(key,0)+1
                        self.btns[key].set_badge(self.unread[key])

        elif t == "broadcast":
            key  = "bc"
            mine = d["from"] == self.my_name
            if key not in self.panes:
                self._new_conv(key, "Broadcast", "Everyone", show=False)
            mk = d.get("msg_kind","text")
            if mk == "file":
                self.panes[key].push_file(
                    d["from"], d.get("file_name","file"),
                    d.get("file_mimetype",""),
                    d.get("file_data",""), d["time"], mine=mine)
                preview = f"📎 {d.get('file_name','file')}"
            else:
                self.panes[key].push_text(
                    d["from"], d["text"], d["time"], mine=mine)
                preview = ("You: " if mine else d["from"]+": ")+d["text"]

            if key in self.btns:
                self.btns[key].update_sub(
                    preview[:30]+"…" if len(preview)>30 else preview)
                if self.active != key:
                    self.unread[key] = self.unread.get(key,0)+1
                    self.btns[key].set_badge(self.unread[key])

        elif t == "_error":
            messagebox.showerror("Connection Error", d["msg"])

    # ── sidebar users ─────────────────────────────────────────────────
    def _refresh_users(self):
        for w in self.uframe.winfo_children(): w.destroy()
        for u in self.users:
            row = tk.Frame(self.uframe, bg=SB_MID, cursor="hand2")
            row.pack(fill="x", padx=10, pady=2)
            row.bind("<Button-1>",
                     lambda e,i=u["id"],n=u["name"]: self._open_private(i,n))
            row.bind("<Enter>", lambda e,r=row: r.configure(bg=SB_HOV))
            row.bind("<Leave>", lambda e,r=row: r.configure(bg=SB_MID))

            dot = tk.Label(row, text="●", font=("Trebuchet MS",7),
                           bg=SB_MID, fg=GREEN)
            dot.pack(side="left", padx=(6,4))
            dot.bind("<Button-1>",
                     lambda e,i=u["id"],n=u["name"]: self._open_private(i,n))

            lbl = tk.Label(row, text=u["name"], font=FONTXS,
                           bg=SB_MID, fg=WHITE, anchor="w", pady=5)
            lbl.pack(side="left", fill="x", expand=True)
            lbl.bind("<Button-1>",
                     lambda e,i=u["id"],n=u["name"]: self._open_private(i,n))

    # ── conversation management ────────────────────────────────────────
    def _new_conv(self, key, title, sub, show=True, is_group=False):
        p = Pane(self.content, title,
                 lambda txt, k=key: self._send_text(k, txt),
                 lambda path, k=key: self._send_file(k, path),
                 leave_cb=lambda k=key: self._leave_group(k) if is_group else None,
                 is_group=is_group)
        self.panes[key] = p
        self.unread[key] = 0

        btn = ConvBtn(self.conv_inner, title, sub,
                      on_click=lambda k=key: self._show(k),
                      on_close=lambda k=key: self._close(k))
        btn.pack(fill="x")
        self.btns[key] = btn
        if show: self._show(key)

    def _leave_group(self, key):
        """User clicks Leave — notify server, lock input, keep pane visible."""
        pane = self.panes.get(key)
        if not pane or pane._left:
            return
        # remaining members = group key minus me
        remaining = [i for i in key if i != self.my_id]
        self.ws.send({
            "type":       "group_left",
            "remaining":  remaining,
            "group_name": pane._group_name,
        })
        pane.lock_input()
        if key in self.btns:
            self.btns[key].update_sub("You left this group")

    def _show(self, key):
        if self.active == key: return
        if self.active and self.active in self.btns:
            self.btns[self.active].select(False)
        if hasattr(self,"ph") and self.ph.winfo_exists():
            self.ph.destroy()
        for p in self.panes.values(): p.place_forget()
        self.panes[key].place(relx=0, rely=0, relwidth=1, relheight=1)
        self.active = key
        self.unread[key] = 0
        if key in self.btns:
            self.btns[key].set_badge(0)
            self.btns[key].select(True)

    def _close(self, key):
        if key in self.panes:
            self.panes[key].destroy(); del self.panes[key]
        if key in self.btns:
            self.btns[key].destroy(); del self.btns[key]
        if self.active == key:
            self.active = None
            rem = list(self.panes.keys())
            if rem: self._show(rem[-1])
            else:   self._placeholder()

    # ── openers ───────────────────────────────────────────────────────
    def _open_private(self, uid, uname):
        key = frozenset([self.my_id, uid])
        if key in self.panes: self._show(key)
        else: self._new_conv(key, uname, "Private")

    def _open_broadcast(self):
        if "bc" in self.panes: self._show("bc")
        else: self._new_conv("bc", "Broadcast", "Everyone")

    def _group_dialog(self):
        if not self.users:
            messagebox.showinfo("Group Chat","No other users online."); return

        dlg = tk.Toplevel(self)
        dlg.title("New Group Chat")
        dlg.configure(bg=BG_MAIN)
        dlg.geometry("320x420")
        dlg.resizable(False,False)
        dlg.grab_set()

        hdr = tk.Frame(dlg, bg=PURPLE, pady=14)
        hdr.pack(fill="x")
        tk.Label(hdr, text="New Group Chat",
                 font=("Trebuchet MS",13,"bold"),
                 bg=PURPLE, fg=WHITE).pack()
        tk.Label(hdr, text="Select members",
                 font=FONTXS, bg=PURPLE, fg=PURPLE_LT).pack()

        body = tk.Frame(dlg, bg=BG_MAIN)
        body.pack(fill="both", expand=True, padx=20, pady=12)

        vs = {}
        for u in self.users:
            v = tk.BooleanVar()
            vs[u["id"]] = (v, u["name"])
            row = tk.Frame(body, bg=BG_MAIN)
            row.pack(fill="x", pady=3)
            tk.Label(row, text="●", font=("Trebuchet MS",7),
                     bg=BG_MAIN, fg=GREEN).pack(side="left", padx=(0,6))
            tk.Checkbutton(row, text=u["name"], variable=v,
                           font=FONT, bg=BG_MAIN, fg=FG_DARK,
                           activebackground=BG_MAIN,
                           selectcolor=WHITE,
                           highlightthickness=0, bd=0).pack(side="left")

        tk.Frame(body, bg=LINE, height=1).pack(fill="x", pady=10)
        tk.Label(body, text="Group name (optional)",
                 font=FONTXS, bg=BG_MAIN, fg=FG_MID).pack(anchor="w")

        ef = tk.Frame(body, bg=WHITE, highlightthickness=2,
                      highlightbackground=PURPLE_LT, highlightcolor=PURPLE)
        ef.pack(fill="x", pady=6)
        name_ent = tk.Entry(ef, font=FONT, bg=WHITE, fg=FG_DARK,
                            insertbackground=PURPLE, relief="flat",
                            bd=0, highlightthickness=0)
        name_ent.pack(fill="x", ipady=7, padx=10)

        def create():
            sel = [uid for uid,(v,_) in vs.items() if v.get()]
            if not sel:
                messagebox.showwarning("Group","Select at least one member.",
                                       parent=dlg); return
            gn = name_ent.get().strip() or \
                 ", ".join([n for _,(v,n) in vs.items() if v.get()])
            dlg.destroy()
            key = frozenset(sel + [self.my_id])
            if key in self.panes: self._show(key)
            else:
                self._new_conv(key, gn, "Group chat", show=True, is_group=True)
                self.panes[key]._group_name = gn
                self.ws.send({"type":"group_created","to":sel,"group_name":gn})

        tk.Button(body, text="Create Group ➤",
                  font=("Trebuchet MS",10,"bold"),
                  bg=CORAL, fg=WHITE, relief="flat",
                  activebackground=CORAL_DK, cursor="hand2",
                  command=create, pady=10, bd=0).pack(fill="x", pady=4)

    # ── send ──────────────────────────────────────────────────────────
    def _send_text(self, key, text):
        gn = getattr(self.panes.get(key),"_group_name","")
        if key == "bc":
            self.ws.send({"type":"broadcast","text":text,"msg_kind":"text"})
        else:
            self.ws.send({"type":"private",
                          "to":[i for i in key if i!=self.my_id],
                          "text":text,"group_name":gn,"msg_kind":"text"})

    def _send_file(self, key, path):
        try:
            fname = os.path.basename(path)
            mime,_ = mimetypes.guess_type(path)
            mime = mime or "application/octet-stream"
            with open(path,"rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            gn = getattr(self.panes.get(key),"_group_name","")
            if key == "bc":
                self.ws.send({"type":"broadcast","msg_kind":"file",
                              "file_data":b64,"file_name":fname,
                              "file_mimetype":mime})
            else:
                self.ws.send({"type":"private",
                              "to":[i for i in key if i!=self.my_id],
                              "group_name":gn,"msg_kind":"file",
                              "file_data":b64,"file_name":fname,
                              "file_mimetype":mime})
        except Exception as e:
            messagebox.showerror("File error", str(e))

    def _resolve(self, ids):
        m = {u["id"]:u["name"] for u in self.users}
        m[self.my_id] = self.my_name
        return [m.get(i,i) for i in ids]


# ── entry ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    j = JoinWin()
    j.mainloop()
    if j.result:
        App(j.result).mainloop()