"""Màn hình chính SoulReader (toạ độ tính theo bản thiết kế 1672x880)."""
import random
import tkinter as tk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

S = 0.706
W, H = 1180, 621
SHEET = {"char": (0, 0, 544, 586), "cat": (544, 0, 794, 315), "compass": (794, 0, 1019, 225)}
CARDS = [(733, 70, 1640, 445), (773, 465, 1640, 655), (773, 672, 1640, 820)]
QUICK = [("pause", 795, 925, "⏸", "Tạm dừng"), ("stop", 949, 1079, "⏹", "Dừng lại"),
         ("replay", 1104, 1234, "⏩", "Đọc lại"), ("speed", 1259, 1397, "◔", "Tốc độ"),
         ("voice", 1421, 1600, "☺", "Giọng nói")]
NAV = [("home", "⌂  Trang chủ"), ("mic", "🎙  Giọng nói"), ("options", "⚙  Cài đặt"), ("about", "ⓘ  Giới thiệu")]


def px(*values):
    return [round(v * S) for v in values]


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def feather(img, edge):
    """Làm mờ viền để hình ghép tự nhiên vào nền."""
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rectangle((edge, edge, img.width - edge, img.height - edge), fill=255)
    img = img.convert("RGBA")
    img.putalpha(mask.filter(ImageFilter.GaussianBlur(edge / 2)))
    return img


def render(sheet_path, colors, background=None, mascot=None):
    """Ghép nền, nhân vật và các khung thành một ảnh. Ảnh lỗi thì dùng mặc định."""
    bg, accent, _, panel = [rgb(c) for c in colors[:4]]

    def load(path, size):
        try:
            return ImageOps.fit(Image.open(path).convert("RGBA"), size) if path else None
        except (OSError, ValueError):
            return None

    base = load(background, (W, H))
    if base is None:
        ramp = Image.linear_gradient("L").resize((W, H))
        base = Image.composite(Image.new("RGB", (W, H), tuple(c // 3 for c in bg)),
                               Image.new("RGB", (W, H), bg), ramp).convert("RGBA")
        d, rnd = ImageDraw.Draw(base, "RGBA"), random.Random(7)
        for r in (330, 300, 215):
            d.ellipse(px(440 - r, 330 - r, 440 + r, 330 + r), outline=accent + (110,), width=2)
        for _ in range(90):
            x, y, r = rnd.randrange(W), rnd.randrange(H), rnd.choice((2, 2, 3, 6))
            d.polygon([(x, y - r), (x + r // 3, y), (x, y + r), (x - r // 3, y)], fill=(230, 220, 255, 190))
    try:
        sheet = Image.open(sheet_path).convert("RGB")
    except (OSError, ValueError):
        sheet = None

    def paste(img, x, y):
        base.alpha_composite(img, tuple(px(x, y)))

    face = load(mascot, tuple(px(500, 560)))
    if face:
        paste(feather(face, 16), 215, 80)
    elif sheet:
        paste(feather(sheet.crop(SHEET["char"]).resize(tuple(px(544, 586))), 26), 188, 62)
    layer = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(layer)
    d.rectangle(px(0, 0, 186, 880), fill=panel + (150,))
    for box in CARDS:
        d.rounded_rectangle(px(*box), radius=14, fill=panel + (205,), outline=accent + (255,), width=2)
    d.rounded_rectangle(px(125, 640, 620, 810), radius=18, fill=panel + (235,), outline=accent + (255,), width=2)
    d.rounded_rectangle(px(968, 325, 1325, 405), radius=30, fill=accent + (255,), outline=(215, 200, 255, 255), width=2)
    for _, left, right, _, _ in QUICK:
        d.rounded_rectangle(px(left, 522, right, 640), radius=10, fill=accent + (60,), outline=accent + (200,))
    base.alpha_composite(layer)
    if sheet:
        for name, x, y, w, h in (("cat", 1420, 90, 200, 252), ("compass", 750, 90, 200, 200)):
            paste(feather(sheet.crop(SHEET[name]).resize(tuple(px(w, h))), 18), x, y)
    return base


class Dashboard(tk.Canvas):
    def __init__(self, root, actions, sheet_path, font):
        super().__init__(root, width=W, height=H, highlightthickness=0)
        self.actions, self.sheet, self.font, self.items = actions, sheet_path, font, {}
        self.message = "Xin chào! Mình là SoulReader ✦\nMình sẽ giúp bạn đọc nội dung trên màn hình."
        self.values = {"speed": "1.0x", "voice": "Nữ (Kore)"}
        self.photo = None

    def label(self, x, y, text, size=10, anchor="center", action=None, color=None, **extra):
        item = self.create_text(*px(x, y), text=text, anchor=anchor, fill=color or self.fg,
                                font=(self.font, size), **extra)
        if action:
            self.clickable(item, action)
        return item

    def clickable(self, item, action):
        self.tag_bind(item, "<Button-1>", lambda e: self.actions[action]())
        self.tag_bind(item, "<Enter>", lambda e: self.configure(cursor="hand2"))
        self.tag_bind(item, "<Leave>", lambda e: self.configure(cursor=""))

    def apply(self, theme):
        self.fg = theme["colors"][2]
        self.delete("all")
        image = render(self.sheet, theme["colors"], theme.get("background"), theme.get("mascot"))
        self.photo = ImageTk.PhotoImage(image)
        self.create_image(0, 0, image=self.photo, anchor="nw")
        self.label(35, 30, "✦ SoulReader   |   Trợ lý đọc màn hình thông minh", 12, "w")
        self.label(1550, 35, "⚙", 18, action="theme")
        self.label(1612, 35, "?", 16, action="help")
        for i, (action, text) in enumerate(NAV):
            self.label(30, 145 + i * 68, text, 11, "w", action)
        self.label(1185, 160, "Sẵn sàng hoạt động", 20)
        self.label(1185, 250, "Nhấn Ctrl + Alt + S hoặc nút bên dưới\nđể bắt đầu đọc màn hình.", 10,
                   justify="center")
        self.label(1146, 365, "▶   Bắt đầu đọc", 15, action="start", color="white")
        self.label(1030, 428, "✂ Khoanh vùng", 10, action="region")
        self.label(1265, 428, "☰ Xem đáp án", 10, action="result")
        self.label(800, 492, "⚡ Điều khiển nhanh", 11, "w")
        for action, left, right, icon, text in QUICK:
            mid = (left + right) / 2
            self.label(mid, 553, icon, 16, action=action)
            self.label(mid, 593, text, 10, action=action)
            if action in self.values:
                self.items[action] = self.label(mid, 620, self.values[action] + " ▾", 9, action=action)
        self.label(800, 700, "ⓘ Thông tin", 11, "w")
        self.items["status"] = self.label(800, 748, "", 9, "w", width=round(800 * S))
        self.label(800, 794, "⌨ Ctrl+Alt+S: đọc màn hình  •  Ctrl+C hai lần: hỏi đoạn bôi đen", 9, "w")
        self.items["bubble"] = self.label(145, 725, "", 9, "w", width=round(455 * S))
        self.label(35, 850, "✦ Công nghệ AI  ✦  Phép thuật của tri thức", 10, "w")
        self.say(self.message)

    def say(self, text):
        self.message = text
        if "bubble" in self.items:
            self.itemconfigure(self.items["bubble"], text=text)
            self.itemconfigure(self.items["status"], text="● Trạng thái: " + text.split("\n")[0][:70])

    def set_value(self, name, value):
        self.values[name] = value
        self.itemconfigure(self.items[name], text=value + " ▾")
