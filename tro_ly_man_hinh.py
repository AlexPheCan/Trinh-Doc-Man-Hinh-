"""Trợ lý màn hình: chụp màn hình và hỏi Gemini / GPT / Claude.

Phím tắt Ctrl+Shift+A: đọc cả màn hình.
Cài:  pip install mss pillow requests pynput
Chạy: python tro_ly_man_hinh.py
"""
import base64, io, json, queue, sys, threading, tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, simpledialog, ttk

import mss
import requests
from PIL import Image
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


def load_config():
    cfg = {"keys": {}, "models": dict(MODELS)}
    try:
        saved = json.loads(CONFIG.read_text(encoding="utf-8"))
        cfg["keys"].update(saved.get("keys", {}))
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
        text = request_answer(provider, key, model, prompt, img)
    except (KeyError, IndexError):
        text = ""
    if not text.strip():
        raise RuntimeError(f"{provider} không trả về câu trả lời (có thể bị chặn). Hãy thử lại "
                           "hoặc chọn AI khác.")
    return text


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


class App:
    def __init__(self, root):
        self.root, self.cfg = root, load_config()
        self.events, self.pending = queue.Queue(), 0
        root.title("Trợ lý màn hình")
        root.geometry("460x600")
        root.attributes("-topmost", True)

        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        self.choice = ttk.Combobox(top, values=[*MODELS, "Cả 3"], state="readonly", width=9)
        self.choice.set("Gemini")
        self.choice.pack(side="left")
        self.button = ttk.Button(top, text="Cả màn hình", command=self.start)
        self.button.pack(side="left", padx=6)
        ttk.Button(top, text="Khoanh vùng", command=lambda: self.start(True)).pack(side="left")
        ttk.Button(top, text="API key", command=self.set_keys).pack(side="right")

        ttk.Label(root, text="Yêu cầu thêm (không bắt buộc):", padding=(8, 0)).pack(anchor="w")
        self.extra = ttk.Entry(root)
        self.extra.pack(fill="x", padx=8, pady=4)
        self.extra.bind("<Return>", lambda e: self.start())
        self.out = scrolledtext.ScrolledText(root, wrap="word", font=("Segoe UI", 11))
        self.out.pack(fill="both", expand=True, padx=8, pady=8)

        keyboard.GlobalHotKeys({HOTKEY: lambda: self.events.put(("hotkey", None))}).start()
        self.poll()

    def set_keys(self):
        for name in MODELS:
            key = simpledialog.askstring(
                "API key", f"Dán key {name} (bỏ trống để giữ nguyên):", show="*", parent=self.root)
            if key:
                self.cfg["keys"][name] = key.strip()
        CONFIG.write_text(json.dumps(self.cfg, indent=2), encoding="utf-8")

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
        extra = self.extra.get().strip()
        prompt = PROMPT + (f"\nYêu cầu thêm: {extra}" if extra else "")
        for n in names:
            threading.Thread(target=self.worker, args=(n, prompt, img), daemon=True).start()

    def worker(self, name, prompt, img):
        try:
            text = ask(name, self.cfg["keys"][name], self.cfg["models"][name], prompt, img)
        except Exception as e:
            text = str(e)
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
        self.root.after(100, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
