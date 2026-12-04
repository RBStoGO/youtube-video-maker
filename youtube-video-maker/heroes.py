"""Detailed, shaded 'hero objects': the SUBJECT of each video (camera, photo, mirror, clock, ...). Drawn by code so the subject is ALWAYS on screen,
much more detailed than the simple marker characters. Each returns {"img": RGBA, "tip": None|(x,y), "kind": name}."""
import math
from PIL import Image, ImageDraw, ImageFilter
import anim
from anim import Pen, INK, _font

HERO_KINDS = ["dynamite", "camera", "photo", "mirror", "clock", "phone", "key", "chest", "door", "button", "book", "lamp", "mug", "orb", "tv"]
KEYWORDS = {"camera": ("camera", "lens", "snapshot"), "photo": ("photo", "picture", "polaroid", "portrait"), "mirror": ("mirror", "reflection"),
            "clock": ("clock", "watch", "timer", "hourglass"), "phone": ("phone", "smartphone", "app", "call"), "key": ("key",), "chest": ("chest", "treasure", "box", "crate", "safe", "vault"),
            "door": ("door", "portal", "gate"), "button": ("button", "switch", "lever"), "book": ("book", "diary", "journal", "map", "scroll", "letter"),
            "lamp": ("lamp", "lantern", "genie", "light bulb", "torch"), "mug": ("mug", "cup", "coffee", "tea", "potion", "bottle"), "orb": ("orb", "crystal", "ball", "gem", "stone"),
            "tv": ("tv", "television", "screen", "monitor", "computer"), "dynamite": ("dynamite", "tnt", "bomb", "explosive")}


def guess_kind(kind, description=""):
    k = str(kind or "").lower()
    if k in HERO_KINDS: return k
    text = (k + " " + str(description)).lower()
    for name, words in KEYWORDS.items():
        if any(w in text for w in words): return name
    return "orb"


def _canvas(w, h, K=3.0): img = Image.new("RGBA", (int(w * K), int(h * K)), (0, 0, 0, 0)); return img, Pen(img, K, 2.9), ImageDraw.Draw(img), K


def _shade_rect(d, K, x0, y0, x1, y1, base, vertical=True, hi=1.25, lo=0.65):
    """Gradient fill (light on one side, dark on the other) = the cheap 3D look."""
    n = int((y1 - y0) * K) if vertical else int((x1 - x0) * K)
    for i in range(max(1, n)):
        f = lo + (hi - lo) * (1 - abs(i / max(1, n) - 0.3) * 1.5); f = max(lo, min(hi, f)); c = tuple(min(255, int(v * f)) for v in base) + (255,)
        if vertical: d.line([(x0 * K, y0 * K + i), (x1 * K, y0 * K + i)], fill=c)
        else: d.line([(x0 * K + i, y0 * K), (x0 * K + i, y1 * K)], fill=c)


def _finish(img, w, h, kind, tip=None, scale=1.6): return {"img": img.resize((int(w * scale), int(h * scale)), Image.LANCZOS), "tip": tip, "kind": kind}


def make_hero(kind):
    kind = guess_kind(kind)
    if kind == "dynamite": return anim.make_dynamite()
    return globals()["_" + kind]()


def _camera():
    img, pen, d, K = _canvas(420, 330)
    _shade_rect(d, K, 30, 90, 390, 300, (58, 58, 66)); pen.rrect(30, 90, 390, 300, 26, None, INK, 8)
    pen.rrect(30, 90, 390, 300, 26, None, None)
    _shade_rect(d, K, 36, 58, 384, 100, (200, 204, 214), True, 1.2, 0.8); pen.rrect(36, 58, 384, 100, 10, None, INK, 7)              # silver top plate
    pen.rrect(70, 36, 130, 60, 6, (222, 224, 232, 255), INK, 6); pen.rrect(300, 40, 350, 62, 5, (230, 60, 60, 255), INK, 6)           # viewfinder + shutter button
    pen.rrect(300, 108, 372, 146, 8, (255, 244, 200, 255), INK, 6); pen.line([(312, 127), (360, 127)], 5, (255, 190, 60, 255))        # flash
    for r, c in ((92, (30, 30, 36)), (78, (190, 194, 206)), (64, (36, 38, 48)), (46, (24, 40, 90)), (28, (60, 100, 190))): pen.ell(210, 200, r, r, c + (255,) if len(c) == 3 else c, INK if r in (92, 64) else None, 7)
    pen.ell(194, 184, 12, 9, (255, 255, 255, 255)); pen.ell(226, 222, 6, 5, (210, 235, 255, 200))                                   # glass highlights
    for x in (60, 360): pen.ell(x, 250, 10, 10, (150, 150, 160, 255), INK, 5)
    return _finish(img, 420, 330, "camera")


def _photo():
    img, pen, d, K = _canvas(360, 420)
    pen.rrect(22, 34, 346, 408, 8, (60, 40, 20, 90), None); pen.rrect(10, 14, 334, 392, 8, (250, 248, 240, 255), INK, 8)             # polaroid card with shadow
    for y in range(int(40 * K), int(300 * K)): f = (y - 40 * K) / (260 * K); d.line([(30 * K, y), (314 * K, y)], fill=(int(120 + 90 * f), int(180 + 50 * f), int(235 - 20 * f), 255))
    d.ellipse((220 * K, 62 * K, 276 * K, 118 * K), fill=(255, 238, 150, 255)); d.polygon([(30 * K, 300 * K), (130 * K, 190 * K), (230 * K, 300 * K)], fill=(96, 150, 100, 255)); d.polygon([(150 * K, 300 * K), (250 * K, 210 * K), (314 * K, 300 * K)], fill=(70, 130, 90, 255))
    pen.ell(172, 196, 20, 24, (255, 255, 255, 255), INK, 6); pen.rrect(150, 216, 194, 290, 14, (230, 90, 70, 255), INK, 6); pen.ell(166, 190, 3, 3, INK); pen.ell(180, 190, 3, 3, INK)   # tiny person in the photo
    pen.rrect(30, 40, 314, 300, 2, None, INK, 6); pen.line([(60, 345), (200, 345)], 5, (150, 140, 130, 255)); pen.line([(60, 365), (140, 365)], 4, (190, 180, 170, 255))
    return _finish(img, 360, 420, "photo")


def _mirror():
    img, pen, d, K = _canvas(340, 480)
    pen.ell(170, 230, 132, 205, (214, 170, 70, 255), INK, 9); pen.ell(170, 230, 112, 185, (150, 110, 40, 255), INK, 6)
    for y in range(int(52 * K), int(408 * K)):
        f = (y - 52 * K) / (356 * K); span = math.sqrt(max(0, 1 - ((y / K - 230) / 180) ** 2)) * 108
        d.line([((170 - span) * K, y), ((170 + span) * K, y)], fill=(int(150 + 70 * f), int(205 + 30 * f), int(235 - 10 * f), 255))
    d.polygon([(110 * K, 90 * K), (150 * K, 90 * K), (96 * K, 300 * K), (70 * K, 300 * K)], fill=(255, 255, 255, 120)); d.polygon([(160 * K, 90 * K), (178 * K, 90 * K), (130 * K, 260 * K), (116 * K, 260 * K)], fill=(255, 255, 255, 80))
    pen.rrect(150, 430, 190, 470, 6, (130, 96, 40, 255), INK, 7)
    return _finish(img, 340, 480, "mirror")


def _clock():
    img, pen, d, K = _canvas(380, 420)
    pen.ell(100, 70, 40, 40, (220, 60, 60, 255), INK, 7); pen.ell(280, 70, 40, 40, (220, 60, 60, 255), INK, 7); pen.line([(190, 30), (190, 60)], 8)
    pen.ell(190, 240, 160, 160, (232, 190, 80, 255), INK, 9); pen.ell(190, 240, 136, 136, (252, 250, 240, 255), INK, 6)
    for i in range(12):
        a = i * math.pi / 6; pen.line([(190 + 118 * math.sin(a), 240 - 118 * math.cos(a)), (190 + 130 * math.sin(a), 240 - 130 * math.cos(a))], 6 if i % 3 == 0 else 3)
    pen.line([(190, 240), (190 + 70 * math.sin(2.5), 240 - 70 * math.cos(2.5))], 9); pen.line([(190, 240), (190 + 104 * math.sin(0.4), 240 - 104 * math.cos(0.4))], 6)
    pen.line([(190, 240), (190 + 110 * math.sin(4.2), 240 - 110 * math.cos(4.2))], 3, (220, 50, 50, 255)); pen.ell(190, 240, 10, 10, INK)
    return _finish(img, 380, 420, "clock")


def _phone():
    img, pen, d, K = _canvas(250, 460)
    pen.rrect(30, 20, 220, 440, 30, (40, 42, 52, 255), INK, 9); pen.rrect(44, 44, 206, 416, 14, (14, 20, 44, 255), INK, 5)
    for y in range(int(48 * K), int(412 * K)): f = (y - 48 * K) / (364 * K); d.line([(48 * K, y), (202 * K, y)], fill=(int(30 + 60 * f), int(60 + 90 * f), int(160 + 70 * f), 255))
    for r in range(3):
        for c in range(3): pen.rrect(58 + c * 50, 150 + r * 56, 92 + c * 50, 184 + r * 56, 9, ((250, 110, 90), (110, 220, 130), (255, 210, 80), (130, 160, 255))[(r + c) % 4] + (255,), None)
    pen.rrect(92, 28, 158, 38, 5, (20, 20, 26, 255), None); pen.ell(125, 80, 18, 18, (255, 255, 255, 230), None)
    return _finish(img, 250, 460, "phone")


def _key():
    img, pen, d, K = _canvas(200, 460)
    pen.ell(100, 90, 74, 74, (255, 205, 60, 255), INK, 9); pen.ell(100, 90, 32, 32, (80, 60, 20, 255), INK, 6); d.ellipse((66 * K, 52 * K, 92 * K, 78 * K), fill=(255, 245, 190, 200))
    pen.rrect(86, 160, 114, 430, 8, (240, 190, 50, 255), INK, 8)
    for y, w in ((330, 56), (376, 40), (410, 62)): pen.rrect(114, y, 114 + w, y + 24, 5, (240, 190, 50, 255), INK, 7)
    return _finish(img, 200, 460, "key")


def _chest():
    img, pen, d, K = _canvas(440, 360)
    pen.rrect(30, 150, 410, 330, 14, None, None); _shade_rect(d, K, 30, 150, 410, 330, (150, 96, 52)); pen.rrect(30, 150, 410, 330, 14, None, INK, 9)
    for x in (70, 330): pen.rrect(x, 150, x + 36, 330, 4, (92, 92, 104, 255), INK, 6)
    pen.poly([(24, 150), (30, 90), (210, 52), (390, 90), (416, 150)], (176, 116, 64, 255), INK, 9); pen.rrect(190, 120, 250, 190, 8, (240, 196, 70, 255), INK, 7); pen.ell(220, 154, 9, 9, INK)
    pen.poly([(40, 150), (60, 112), (210, 84), (380, 112), (400, 150)], (255, 224, 120, 160), None)                                                     # glow from the lid gap
    return _finish(img, 440, 360, "chest")


def _door():
    img, pen, d, K = _canvas(300, 520)
    pen.rrect(20, 14, 280, 506, 10, (120, 80, 50, 255), INK, 9); _shade_rect(d, K, 40, 36, 260, 506, (176, 118, 70), False, 1.2, 0.8); pen.rrect(40, 36, 260, 506, 6, None, INK, 7)
    for (x0, y0, x1, y1) in ((62, 62, 138, 230), (162, 62, 238, 230), (62, 262, 138, 440), (162, 262, 238, 440)): pen.rrect(x0, y0, x1, y1, 4, (150, 98, 58, 255), INK, 6)
    pen.ell(236, 300, 15, 15, (244, 200, 70, 255), INK, 6); pen.ell(231, 295, 4, 4, (255, 250, 210, 255))
    return _finish(img, 300, 520, "door")


def _button():
    img, pen, d, K = _canvas(400, 330)
    pen.rrect(40, 190, 360, 310, 20, None, None); _shade_rect(d, K, 40, 190, 360, 310, (140, 144, 156)); pen.rrect(40, 190, 360, 310, 20, None, INK, 9)
    pen.ell(200, 200, 160, 36, (96, 98, 110, 255), INK, 8); pen.rrect(76, 120, 324, 205, 30, None, None)
    for y in range(int(110 * K), int(200 * K)): f = (y - 110 * K) / (90 * K); d.line([(80 * K, y), (320 * K, y)], fill=(int(250 - 70 * f), int(60 - 30 * f), int(60 - 30 * f), 255))
    pen.ell(200, 118, 124, 40, (255, 110, 100, 255), INK, 8); d.ellipse((120 * K, 98 * K, 210 * K, 120 * K), fill=(255, 220, 215, 190))
    return _finish(img, 400, 330, "button")


def _book():
    img, pen, d, K = _canvas(380, 440)
    pen.poly([(40, 50), (330, 30), (346, 380), (56, 404)], (60, 90, 170, 255), INK, 9); pen.poly([(330, 30), (360, 44), (372, 392), (346, 380)], (250, 244, 224, 255), INK, 7)
    for i in range(5): pen.line([(338 + i * 5, 40 + i * 2), (352 + i * 4, 382 + i * 2)], 2, (200, 190, 170, 255))
    pen.ell(190, 190, 70, 70, (240, 196, 70, 255), INK, 7); pen.ell(190, 190, 40, 40, (60, 90, 170, 255), INK, 5)
    d.text((176 * K, 168 * K), "?", font=_font(60 * K), fill=(250, 244, 224, 255))
    return _finish(img, 380, 440, "book")


def _lamp():
    img, pen, d, K = _canvas(400, 400)
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); ImageDraw.Draw(glow).ellipse((20 * K, 10 * K, 380 * K, 330 * K), fill=(255, 226, 140, 110)); img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(26)))
    pen = Pen(img, K, 2.9); d = ImageDraw.Draw(img)
    pen.rrect(120, 330, 280, 372, 12, (210, 160, 50, 255), INK, 8); pen.line([(200, 250), (200, 332)], 16, (210, 160, 50, 255)); pen.ell(200, 200, 90, 80, (255, 236, 150, 255), INK, 8)
    pen.ell(200, 200, 60, 54, (255, 252, 214, 255), None); pen.poly([(150, 130), (250, 130), (280, 80), (120, 80)], (230, 90, 70, 255), INK, 8)
    return _finish(img, 400, 400, "lamp")


def _mug():
    img, pen, d, K = _canvas(360, 400)
    pen.arc((230, 150, 340, 270), -90, 90, 14); pen.rrect(60, 110, 260, 360, 22, None, None); _shade_rect(d, K, 60, 110, 260, 360, (236, 236, 230), False, 1.1, 0.78); pen.rrect(60, 110, 260, 360, 22, None, INK, 9)
    pen.ell(160, 112, 100, 22, (112, 70, 40, 255), INK, 8); pen.rrect(60, 200, 260, 250, 4, (225, 80, 70, 255), None)
    for x in (120, 170, 215): pen.line([(x, 80), (x - 12, 50), (x + 10, 20), (x - 6, -6)], 6, (255, 255, 255, 200))
    return _finish(img, 360, 400, "mug")


def _orb():
    img, pen, d, K = _canvas(380, 440)
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); ImageDraw.Draw(glow).ellipse((10 * K, 10 * K, 370 * K, 370 * K), fill=(120, 190, 255, 100)); img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(24)))
    d = ImageDraw.Draw(img); pen = Pen(img, K, 2.9)
    pen.rrect(110, 360, 270, 424, 14, (110, 96, 120, 255), INK, 8); pen.poly([(120, 346), (260, 346), (280, 366), (100, 366)], (150, 136, 160, 255), INK, 7)
    for r in range(130, 0, -4): f = r / 130; c = (int(40 + 150 * (1 - f)), int(90 + 140 * (1 - f)), int(200 + 50 * (1 - f)), 255); d.ellipse(((190 - r + (130 - r) * 0.25) * K, (190 - r - (130 - r) * 0.25) * K, (190 + r + (130 - r) * 0.25) * K, (190 + r - (130 - r) * 0.25) * K), fill=c)
    pen.ell(190, 190, 132, 132, None, INK, 8); pen.ell(140, 130, 26, 16, (255, 255, 255, 220), None)
    return _finish(img, 380, 440, "orb")


def _tv():
    img, pen, d, K = _canvas(440, 400)
    pen.line([(180, 70), (120, 10)], 7); pen.line([(240, 70), (310, 14)], 7); pen.rrect(30, 70, 410, 350, 26, (150, 100, 56, 255), INK, 9)
    for y in range(int(96 * K), int(318 * K)): f = (y - 96 * K) / (222 * K); d.line([(54 * K, y), (300 * K, y)], fill=(int(40 + 90 * f), int(150 + 60 * f), int(190 + 50 * f), 255))
    pen.rrect(54, 96, 300, 318, 28, None, INK, 8); d.polygon([(70 * K, 112 * K), (130 * K, 112 * K), (84 * K, 200 * K)], fill=(255, 255, 255, 120))
    for i, c in enumerate(((250, 90, 90), (250, 200, 80), (90, 210, 130))): pen.ell(356, 130 + i * 52, 22, 22, c + (255,), INK, 6)
    pen.rrect(330, 290, 392, 306, 4, (60, 40, 20, 255), None)
    return _finish(img, 440, 400, "tv")
