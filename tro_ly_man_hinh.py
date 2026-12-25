"""Trợ lý màn hình: chụp màn hình và hỏi Gemini / GPT / Claude.

Phím tắt Ctrl+Shift+A: đọc cả màn hình.
Cài:  pip install mss pillow requests pynput
Chạy: python tro_ly_man_hinh.py
"""
import base64, io, json, queue, random, sys, threading, time, tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, scrolledtext, simpledialog, ttk

import mss
import requests
from PIL import Image, ImageOps, ImageTk
from pynput import keyboard

if sys.platform == "win32":  # chụp đúng độ phân giải khi Windows phóng to
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()

CONFIG = Path.home() / ".tro_ly_man_hinh.json"
HOTKEY = "<ctrl>+<shift>+a"
MODELS = {"Gemini": "gemini-3.8-flash", "GPT": "gpt-6.2-sol", "Claude": "claude-sonnet-5-6"}
PROMPT = (
    "Đọc ảnh chụp màn hình này. Tìm mọi câu hỏi và ý cần trả lời. "
    "Với mỗi câu: ghi ngắn lại câu hỏi, ĐÁP ÁN (nêu rõ chữ cái nếu là trắc nghiệm), "
    "rồi giải thích 1-3 dòng. Chữ nào mờ hoặc không chắc thì nói rõ, không đoán. "
    "Trả lời bằng tiếng Việt, văn bản thuần."
)


BACKUPS = ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


class Busy(RuntimeError):
    pass


FAST_PROMPT = ("Đọc ảnh, trả lời mọi câu hỏi trong đó. Mỗi câu chỉ ghi số câu và ĐÁP ÁN, "
               "kèm tối đa 1 câu giải thích. Không chắc thì nói rõ. Tiếng Việt, văn bản thuần.")


def load_config():
    cfg = {"keys": {}, "models": dict(MODELS), "theme": {}}
    try:
        saved = json.loads(CONFIG.read_text(encoding="utf-8"))
        cfg["keys"].update(saved.get("keys", {}))
        cfg["theme"].update(saved.get("theme", {}))
        cfg["models"].update(saved.get("models", {}))
    except (OSError, ValueError):
        pass
    return cfg


def capture(box=None):
    with mss.mss() as sct:
        shot = sct.grab(box or sct.monitors[0])  # vùng chọn hoặc tất cả
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    img.thumbnail((2560, 2560))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def post(url, headers, body):
    r = requests.post(url, headers=headers, json=body, timeout=180)
    if not r.ok:
        raise RuntimeError(f"Lỗi {r.status_code}: {r.text[:400]}")
    return r.json()


def ask(provider, key, model, prompt, img):
    try:
        text = request_with_retry(provider, key, model, prompt, img)
    except (KeyError, IndexError):
        text = ""
    if not text.strip():
        raise RuntimeError(f"{provider} không trả về câu trả lời (có thể bị chặn). Hãy thử lại "
                           "hoặc chọn AI khác.")
    return text


def request_with_retry(provider, key, model, prompt, img):
    models = [model]
    if provider == "Gemini":  # các model dự phòng cùng key
        models += [m for m in BACKUPS if m != model]
    error = None
    for name in models:
        for attempt in range(2):
            try:
                text = request_answer(provider, key, name, prompt, img)
                if name != model:
                    text = f"(Đã tự đổi sang model {name})\n{text}"
                return text
            except RuntimeError as e:
                code = str(e)[:7]
                # 404 ở model dự phòng: model đó không còn, bỏ qua
                if code not in ("Lỗi 404", "Lỗi 429", "Lỗi 500", "Lỗi 503", "Lỗi 529"):
                    raise
                error = e
                if code in ("Lỗi 404", "Lỗi 429") or attempt:
                    break  # hết lượt: đổi model ngay
                time.sleep(3)
    raise Busy(f"{provider} đang quá tải, hết lượt hoặc model không còn.\n{error}")


def ask_any(names, keys, models, prompt, img):
    """Hỏi lần lượt từng AI cho tới khi có câu trả lời. Trả về (tên, câu trả lời)."""
    errors = []
    for name in names:
        try:
            return name, ask(name, keys[name], models[name], prompt, img)
        except Exception as e:
            errors.append(f"{name}: {e}")
    return names[0], "\n\n".join(errors)


def request_answer(provider, key, model, prompt, img):
    if provider == "Gemini":
        data = post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            {"x-goog-api-key": key},
            {"contents": [{"parts": [
                {"inline_data": {"mime_type": "image/png", "data": img}},
                {"text": prompt}]}]})
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    if provider == "GPT":
        data = post(
            "https://api.openai.com/v1/responses",
            {"Authorization": f"Bearer {key}"},
            {"model": model, "input": [{"role": "user", "content": [
                {"type": "input_text", "text": prompt},
                {"type": "input_image", "image_url": f"data:image/png;base64,{img}"}]}]})
        return "".join(c.get("text", "") for o in data["output"]
                       if o["type"] == "message" for c in o["content"])
    data = post(
        "https://api.anthropic.com/v1/messages",
        {"x-api-key": key, "anthropic-version": "2023-06-01"},
        {"model": model, "max_tokens": 8000, "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img}},
            {"type": "text", "text": prompt}]}]})
    return "".join(b.get("text", "") for b in data["content"] if b["type"] == "text")


HAIR = "#b58be0"
THEMES = {  # nền, nút, chữ, phần đầu, khung trả lời
    "Sakura": ["#fff0f6", "#ff8fb8", "#6b3553", "#ffd9e8", "#fffafc"],
    "Phép thuật": ["#1f0d45", "#7b45d6", "#f3e8ff", "#2c1760", "#2a1657"],
    "Biển xanh": ["#eaf6ff", "#3b9ae1", "#123a5a", "#cde9ff", "#fafdff"],
    "Đêm tối": ["#17171c", "#5b5f97", "#ececf1", "#23232b", "#202027"],
}


def style_app(root, colors):
    bg, accent, fg = colors[:3]
    st = ttk.Style(root)
    st.theme_use("clam")
    root.configure(bg=bg)
    st.configure("TFrame", background=bg)
    st.configure("TLabel", background=bg, foreground=fg)
    st.configure("TButton", background=accent, foreground="white", borderwidth=0,
                 padding=(8, 5), font=("Segoe UI", 9, "bold"))
    st.configure("TCheckbutton", background=bg, foreground=fg)
    st.map("TCheckbutton", background=[("active", bg)])
    st.map("TButton", background=[("disabled", "#999999"), ("active", accent)])


def open_image(path, size):
    """Mở ảnh người dùng chọn; trả về None nếu không có hoặc ảnh lỗi."""
    if not path:
        return None
    try:
        return ImageOps.fit(Image.open(path).convert("RGBA"), size)
    except (OSError, ValueError):
        return None


class Header(tk.Canvas):
    """Linh vật tai mèo tự vẽ và hoa anh đào rơi."""

    def __init__(self, root):
        super().__init__(root, height=130, bg="#ffd9e8", highlightthickness=0)
        self.petals = []
        for _ in range(16):
            x, y = random.randint(0, 480), random.randint(0, 130)
            item = self.create_oval(x, y, x + 9, y + 6, fill="#ff9fc4", outline="")
            self.petals.append((item, random.uniform(0.8, 2)))
        for ear in ((24, 45, 30, 6, 55, 26), (76, 26, 102, 6, 108, 45)):
            self.create_polygon(*ear, fill=HAIR)
        self.create_oval(18, 16, 114, 122, fill=HAIR, outline="")  # tóc
        self.create_oval(30, 36, 102, 116, fill="#ffe6d5", outline="")  # mặt
        self.create_polygon(28, 62, 36, 30, 66, 22, 98, 32, 104, 62, 84, 46,
                            76, 60, 62, 44, 50, 60, 44, 48, fill=HAIR)  # mái
        for x in (46, 72):  # mắt
            self.create_oval(x, 64, x + 14, 84, fill="#5a3d8a", outline="")
            self.create_oval(x + 3, 67, x + 8, 73, fill="white", outline="")
        for x in (36, 82):  # má hồng
            self.create_oval(x, 86, x + 14, 93, fill="#ffb3c6", outline="")
        self.create_arc(58, 86, 74, 102, start=200, extent=140, style="arc", width=2)
        self.create_oval(130, 28, 440, 100, fill="white", outline="#ff8fb8", width=2)
        self.bubble = self.create_text(285, 64, width=270, justify="center", fill="#6b3553",
                                       font=("Segoe UI", 11, "bold"))
        self.say("Chào bạn! Cần mình đọc gì nào? ♡")
        keep = {item for item, _ in self.petals}
        for item in self.find_all():
            if item not in keep and item not in (self.bubble, self.bubble - 1):
                self.addtag_withtag("mascot", item)
        self.photos = []
        self.fall()

    def apply(self, theme):
        colors = theme["colors"]
        self.configure(bg=colors[3])
        for item, _ in self.petals:
            self.itemconfigure(item, fill=colors[1])
        self.itemconfigure(self.bubble - 1, outline=colors[1])
        self.delete("custom")
        self.photos = []
        back = open_image(theme.get("background"), (700, 130))
        if back:
            self.photos.append(ImageTk.PhotoImage(back))
            self.create_image(0, 0, image=self.photos[-1], anchor="nw", tags="custom")
            self.tag_lower("custom")
        face = open_image(theme.get("mascot"), (110, 110))
        self.itemconfigure("mascot", state="hidden" if face else "normal")
        if face:
            self.photos.append(ImageTk.PhotoImage(face))
            self.create_image(66, 65, image=self.photos[-1], tags="custom")

    def say(self, text):
        self.itemconfigure(self.bubble, text=text)

    def fall(self):
        for item, speed in self.petals:
            self.move(item, speed / 2, speed)
            if self.coords(item)[1] > 130:
                x = random.randint(-30, 470)
                self.coords(item, x, -8, x + 9, -2)
        self.after(60, self.fall)


class App:
    def __init__(self, root):
        self.root, self.cfg = root, load_config()
        self.events, self.pending = queue.Queue(), 0
        root.title("✿ Trợ lý màn hình ✿")
        root.geometry("480x700")
        theme = self.cfg.setdefault("theme", {})
        theme.setdefault("colors", list(THEMES["Sakura"]))
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon.ico"
        if sys.platform == "win32" and icon.exists():
            root.iconbitmap(default=str(icon))
        self.header = Header(root)
        self.header.pack(fill="x")
        root.attributes("-topmost", True)

        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        self.choice = ttk.Combobox(top, values=[*MODELS, "Cả 3"], state="readonly", width=9)
        self.choice.set("Gemini")
        self.choice.pack(side="left")
        self.button = ttk.Button(top, text="Cả màn hình", command=self.start)
        self.button.pack(side="left", padx=6)
        ttk.Button(top, text="Khoanh vùng", command=lambda: self.start(True)).pack(side="left")
        ttk.Button(top, text="🎨", width=3, command=self.theme_window).pack(side="right", padx=4)
        ttk.Button(top, text="API key", command=self.set_keys).pack(side="right")

        self.fast = tk.BooleanVar(value=True)
        ttk.Checkbutton(root, text="⚡ Trả lời nhanh (bỏ tick khi gặp câu khó)",
                        variable=self.fast).pack(anchor="w", padx=8)
        ttk.Label(root, text="Yêu cầu thêm (không bắt buộc):", padding=(8, 0)).pack(anchor="w")
        self.extra = ttk.Entry(root)
        self.extra.pack(fill="x", padx=8, pady=4)
        self.extra.bind("<Return>", lambda e: self.start())
        self.out = scrolledtext.ScrolledText(root, wrap="word", font=("Segoe UI", 11),
                                             relief="flat", padx=10, pady=8,
                                             highlightthickness=2)
        self.out.pack(fill="both", expand=True, padx=8, pady=8)

        self.apply_theme()
        keyboard.GlobalHotKeys({HOTKEY: lambda: self.events.put(("hotkey", None))}).start()
        self.poll()

    def apply_theme(self):
        theme = self.cfg["theme"]
        bg, accent, fg, _, box = theme["colors"]
        style_app(self.root, theme["colors"])
        self.out.configure(bg=box, fg=fg, insertbackground=fg, highlightbackground=accent)
        self.header.apply(theme)

    def save(self):
        try:
            CONFIG.write_text(json.dumps(self.cfg, indent=2), encoding="utf-8")
        except OSError as e:
            messagebox.showerror("Không lưu được", str(e))

    def theme_window(self):
        win = tk.Toplevel(self.root)
        win.title("Giao diện")
        win.attributes("-topmost", True)
        theme = self.cfg["theme"]

        def done():
            self.apply_theme()
            win.configure(bg=theme["colors"][0])
            self.save()

        def preset(name):
            theme["colors"] = list(THEMES[name])
            done()

        def pick_color(index, title):
            color = colorchooser.askcolor(theme["colors"][index], title=title, parent=win)[1]
            if color:
                theme["colors"][index] = color
                if index == 0:  # nền đổi cả phần đầu và khung trả lời
                    theme["colors"][3] = theme["colors"][4] = color
                done()

        def pick_image(key):
            path = filedialog.askopenfilename(
                parent=win, filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.gif *.webp *.bmp")])
            if path:
                if open_image(path, (8, 8)) is None:
                    messagebox.showerror("Lỗi ảnh", "Không mở được ảnh này.", parent=win)
                    return
                theme[key] = path
                done()

        def reset():
            theme.clear()
            theme["colors"] = list(THEMES["Sakura"])
            done()

        buttons = [(f"Mẫu: {n}", lambda n=n: preset(n)) for n in THEMES] + [
            ("Chọn màu nền", lambda: pick_color(0, "Màu nền")),
            ("Chọn màu nút", lambda: pick_color(1, "Màu nút")),
            ("Chọn màu chữ", lambda: pick_color(2, "Màu chữ")),
            ("Thêm ảnh nền (phần đầu)", lambda: pick_image("background")),
            ("Đổi hình nhân vật", lambda: pick_image("mascot")),
            ("Về mặc định", reset)]
        for text, command in buttons:
            ttk.Button(win, text=text, command=command).pack(fill="x", padx=12, pady=3)
        win.configure(bg=theme["colors"][0])

    def set_keys(self):
        for name in MODELS:
            key = simpledialog.askstring(
                "API key", f"Dán key {name} (bỏ trống để giữ nguyên):", show="*", parent=self.root)
            if key:
                self.cfg["keys"][name] = key.strip()
        self.save()

    def start(self, region=False):
        if self.pending:
            return
        pick = self.choice.get()
        names = list(MODELS) if pick == "Cả 3" else [pick]
        names = [n for n in names if self.cfg["keys"].get(n)]
        if not names:
            messagebox.showwarning("Thiếu key", "Bấm 'API key' để nhập key trước.")
            return
        self.pending = len(names)
        self.button.state(["disabled"])
        self.root.withdraw()  # ẩn cửa sổ để không che câu hỏi
        self.root.after(350, self.select if region else self.run, names)

    def select(self, names):
        with mss.mss() as sct:
            m = sct.monitors[0]
        layer = tk.Toplevel(self.root)
        layer.overrideredirect(True)
        layer.geometry(f"{m['width']}x{m['height']}+{m['left']}+{m['top']}")
        layer.attributes("-alpha", 0.3)
        layer.attributes("-topmost", True)
        canvas = tk.Canvas(layer, bg="black", cursor="crosshair", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        start = {}

        def cancel(_=None):
            layer.destroy()
            self.pending = 0
            self.button.state(["!disabled"])
            self.root.deiconify()

        def press(e):
            start.update(x=e.x_root, y=e.y_root, cx=e.x, cy=e.y)
            start["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="white", width=3)

        def drag(e):
            if start:
                canvas.coords(start["rect"], start["cx"], start["cy"], e.x, e.y)

        def release(e):
            if not start:
                return
            box = {"left": min(start["x"], e.x_root), "top": min(start["y"], e.y_root),
                   "width": abs(e.x_root - start["x"]), "height": abs(e.y_root - start["y"])}
            if box["width"] < 10 or box["height"] < 10:
                return cancel()
            layer.destroy()
            self.root.after(200, self.run, names, box)

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", release)
        canvas.bind("<Button-3>", cancel)
        layer.bind("<Escape>", cancel)
        layer.focus_force()

    def run(self, names, box=None):
        try:
            img = capture(box)
        except Exception as e:
            self.pending = 0
            self.button.state(["!disabled"])
            messagebox.showerror("Không chụp được màn hình", str(e))
            return
        finally:
            self.root.deiconify()
        self.out.delete("1.0", "end")
        self.out.insert("end", "Đang đọc và suy nghĩ...\n")
        self.header.say("Đợi mình xíu nha... (・ω・)")
        extra = self.extra.get().strip()
        self.models = dict(self.cfg["models"])
        if self.fast.get():
            self.models["Gemini"] = "gemini-3.5-flash-lite"
        prompt = (FAST_PROMPT if self.fast.get() else PROMPT) + (f"\nYêu cầu thêm: {extra}" if extra else "")
        for n in names:
            chain = [n]
            if self.pending == 1 and self.choice.get() != "Cả 3":  # được đổi sang AI khác
                chain += [m for m in MODELS if m != n and self.cfg["keys"].get(m)]
            threading.Thread(target=self.worker, args=(chain, prompt, img), daemon=True).start()

    def worker(self, names, prompt, img):
        name, text = ask_any(names, self.cfg["keys"], self.models, prompt, img)
        self.events.put(("answer", f"\n===== {name} =====\n{text}\n"))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "hotkey":
                self.start()
            else:
                self.out.insert("end", value)
                self.pending -= 1
                if not self.pending:
                    self.button.state(["!disabled"])
                    self.header.say("Xong rồi nè! ✿ (＾▽＾)")
        self.root.after(100, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
