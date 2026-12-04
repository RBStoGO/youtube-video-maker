"""Marker-style 2D characters + 3D-looking props over painted backgrounds:
orbit turnarounds, three-sided character panels, real text on signs, hero objects, and captions that never cover a face."""
import math, random, subprocess
from PIL import Image, ImageDraw, ImageChops, ImageEnhance, ImageFilter, ImageFont

W, H = 1080, 1920            # output size
CW, CH = 1350, 2400          # working canvas coordinates (backgrounds are scaled to this)
GROUND = 0.80
R = 1.8                      # design units -> canvas pixels
SW, SH, FX, FY = 460, 640, 230, 620   # sprite canvas (design units) and feet anchor
INK = (22, 22, 28, 255)
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

ACTIONS = ["idle", "walk", "run", "jump", "cheer", "shake", "point", "wave", "fall", "spin", "vanish", "shock", "use", "talk", "think"]
EMOTIONS = ["neutral", "happy", "sad", "angry", "shocked", "scared", "smug", "confused"]
HATS = ["none", "cap", "tophat", "beanie", "crown", "headband"]
CAMERAS = ["push", "pull", "pan_left", "pan_right", "shake", "orbit", "closeup", "dutch", "static", "crane", "behind", "punch"]
SHOTS = ["normal", "hero"]
PROPS = ["cup", "box", "ball", "phone", "button", "hero", "key", "book", "bottle", "flashlight", "scroll", "umbrella", "balloon", "torch", "bomb"]
SIGN_TYPES = ["sign", "newspaper_stand", "poster", "billboard", "screen"]
COLORS = {"white": "#ffffff", "red": "#e63946", "blue": "#3a86ff", "green": "#2fbf71", "yellow": "#ffd43b", "orange": "#ff922b",
          "purple": "#9b5de5", "pink": "#ff8fab", "black": "#2b2b2b", "gray": "#adb5bd", "brown": "#a47148", "teal": "#2ec4b6"}
DEFAULT_EMO = {"shake": "scared", "cheer": "happy", "shock": "shocked", "fall": "shocked", "vanish": "scared", "wave": "happy"}
EMO = {"neutral": ((0, 0, 0), (0, 0, 0), "flat"), "happy": ((6, -3, 0), (6, -3, 0), "smile"),
       "sad": ((4, -11, 4), (4, -11, 4), "frown"), "angry": ((0, 11, -2), (0, 11, -2), "flat"),
       "shocked": ((20, 0, 0), (20, 0, 0), "open"), "scared": ((15, -11, 0), (15, -11, 0), "worry"),
       "smug": ((0, 5, 0), (15, -2, -4), "smirk"), "confused": ((13, -6, 0), (0, 6, 0), "wavy")}
_FONTS = {}


def _font(size):
    size = max(8, int(size))
    if size not in _FONTS:
        try: _FONTS[size] = ImageFont.truetype(FONT_B, size)
        except Exception: _FONTS[size] = ImageFont.load_default()
    return _FONTS[size]


def col(c, default="#ffffff"):
    c = COLORS.get(str(c).lower(), c) if c else default
    try:
        c = str(c).lstrip("#"); return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    except Exception:
        return col(default)


def ease(u):
    u = max(0.0, min(1.0, u)); return u * u * (3 - 2 * u)


# ---------------------------------------------------------------- marker pen
def _ell_pts(cx, cy, rx, ry, n=40): return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]
def _arc_pts(box, a0, a1, n=24):
    x0, y0, x1, y1 = box; cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
def _rr_pts(x0, y0, x1, y1, r, n=10):
    r = max(1.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2)); pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n); pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


class Pen:
    """Draws in design units. Black outlines are drawn like a chisel-tip marker: thick and thin depending on stroke direction."""
    def __init__(self, img, K, seed=0.0): self.img, self.d, self.K, self.seed = img, ImageDraw.Draw(img), K, seed

    def _stroke(self, P, w, fill, taper):
        K, n = self.K, len(P) - 1
        r0 = max(1.0, w * 0.6 * K) / 2; self.d.ellipse((P[0][0] * K - r0, P[0][1] * K - r0, P[0][0] * K + r0, P[0][1] * K + r0), fill=fill)
        for i in range(n):
            (x0, y0), (x1, y1) = P[i], P[i + 1]
            wf = (0.52 + 0.95 * abs(math.sin(math.atan2(y1 - y0, x1 - x0) - 0.75))) * (1 + 0.10 * math.sin(i * 0.35 + self.seed))
            if taper: wf *= taper[0] + (taper[1] - taper[0]) * i / max(1, n)
            ww = max(1.0, w * wf * K); r = ww / 2
            self.d.line([(x0 * K, y0 * K), (x1 * K, y1 * K)], fill=fill, width=int(ww))
            self.d.ellipse((x1 * K - r, y1 * K - r, x1 * K + r, y1 * K + r), fill=fill)

    def marker(self, pts, w, closed=False, taper=None, fill=INK):
        seq = list(pts) + ([pts[0]] if closed else []); P = []
        for (x0, y0), (x1, y1) in zip(seq, seq[1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 9))
            for i in range(n):
                j = len(P)
                P.append((x0 + (x1 - x0) * i / n + 1.1 * math.sin(j * 0.9 + self.seed), y0 + (y1 - y0) * i / n + 1.1 * math.cos(j * 0.7 + self.seed)))
        P.append(seq[-1]); self._stroke(P, w, fill, taper)

    def line(self, pts, w, fill=INK, taper=None):
        if fill == INK: return self.marker(pts, w, False, taper)
        K = self.K; p = [(x * K, y * K) for x, y in pts]; self.d.line(p, fill=fill, width=max(1, int(w * K)), joint="curve")
        r = w * K / 2
        for x, y in (p[0], p[-1]): self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def ell(self, cx, cy, rx, ry, fill=None, outline=None, w=0):
        K = self.K
        if fill is not None: self.d.ellipse(((cx - rx) * K, (cy - ry) * K, (cx + rx) * K, (cy + ry) * K), fill=fill)
        if outline is not None and w: self.marker(_ell_pts(cx, cy, rx, ry), w, True)

    def rrect(self, x0, y0, x1, y1, r, fill=None, outline=None, w=0):
        K = self.K
        if fill is not None: self.d.rounded_rectangle((x0 * K, y0 * K, x1 * K, y1 * K), radius=max(1, r * K), fill=fill)
        if outline is not None and w: self.marker(_rr_pts(x0, y0, x1, y1, r), w, True)

    def poly(self, pts, fill=None, outline=INK, w=6):
        K = self.K
        if fill is not None: self.d.polygon([(x * K, y * K) for x, y in pts], fill=fill)
        if outline is not None and w: self.marker(pts, w, True)

    def arc(self, box, a0, a1, w=6): self.marker(_arc_pts(box, a0, a1), w, False)

    def pie(self, box, a0, a1, fill, outline=INK, w=6):
        K = self.K; x0, y0, x1, y1 = box
        self.d.pieslice((x0 * K, y0 * K, x1 * K, y1 * K), a0, a1, fill=fill)
        if outline is not None and w: self.marker(_arc_pts(box, a0, a1) + [((x0 + x1) / 2, (y0 + y1) / 2)], w, True)


def draw_prop(pen, kind, x, y, s=1.0):
    """Small flat props in the same marker style. (x, y) is the centre."""
    if kind == "cup":
        pen.arc((x + 14 * s, y - 14 * s, x + 46 * s, y + 18 * s), -90, 90, 6 * s)
        pen.poly([(x - 26 * s, y - 28 * s), (x + 26 * s, y - 28 * s), (x + 20 * s, y + 28 * s), (x - 20 * s, y + 28 * s)], (245, 245, 240, 255), w=6 * s)
        pen.line([(x - 22 * s, y - 14 * s), (x + 22 * s, y - 14 * s)], 5 * s, (200, 70, 70, 255))
    elif kind == "box":
        pen.rrect(x - 32 * s, y - 32 * s, x + 32 * s, y + 32 * s, 4 * s, (190, 140, 85, 255), INK, 6 * s)
        pen.line([(x, y - 32 * s), (x, y + 32 * s)], 9 * s, (225, 195, 140, 255))
    elif kind == "ball":
        pen.ell(x, y, 30 * s, 30 * s, (230, 70, 70, 255), INK, 6 * s); pen.arc((x - 20 * s, y - 20 * s, x + 20 * s, y + 20 * s), 200, 290, 5 * s)
    elif kind == "phone":
        pen.rrect(x - 20 * s, y - 34 * s, x + 20 * s, y + 34 * s, 7 * s, (45, 45, 55, 255), INK, 5 * s)
        pen.rrect(x - 14 * s, y - 27 * s, x + 14 * s, y + 24 * s, 3 * s, (120, 200, 255, 255))
    elif kind == "button":
        pen.rrect(x - 42 * s, y - 4 * s, x + 42 * s, y + 38 * s, 8 * s, (150, 150, 160, 255), INK, 6 * s)
        pen.ell(x, y - 8 * s, 34 * s, 16 * s, (225, 40, 40, 255), INK, 6 * s)
    elif kind == "key":
        pen.ell(x - 14 * s, y - 20 * s, 18 * s, 18 * s, (255, 205, 60, 255), INK, 6 * s); pen.ell(x - 14 * s, y - 20 * s, 7 * s, 7 * s, (60, 50, 20, 255))
        pen.line([(x - 8 * s, y - 8 * s), (x + 20 * s, y + 30 * s)], 9 * s, (255, 205, 60, 255)); pen.line([(x + 6 * s, y + 12 * s), (x + 20 * s, y + 6 * s)], 7 * s, (255, 205, 60, 255))
    elif kind == "book":
        pen.rrect(x - 30 * s, y - 38 * s, x + 30 * s, y + 38 * s, 4 * s, (70, 110, 200, 255), INK, 6 * s); pen.rrect(x - 22 * s, y - 28 * s, x + 22 * s, y - 6 * s, 2 * s, (250, 244, 220, 255)); pen.line([(x - 26 * s, y - 38 * s), (x - 26 * s, y + 38 * s)], 6 * s, (40, 70, 150, 255))
    elif kind == "bottle":
        pen.rrect(x - 17 * s, y - 8 * s, x + 17 * s, y + 42 * s, 8 * s, (90, 190, 120, 255), INK, 6 * s); pen.rrect(x - 8 * s, y - 40 * s, x + 8 * s, y - 6 * s, 4 * s, (90, 190, 120, 255), INK, 6 * s); pen.rrect(x - 9 * s, y - 48 * s, x + 9 * s, y - 38 * s, 3 * s, (230, 90, 70, 255), INK, 5 * s)
    elif kind == "flashlight":
        pen.rrect(x - 12 * s, y - 6 * s, x + 12 * s, y + 46 * s, 5 * s, (70, 70, 80, 255), INK, 6 * s); pen.poly([(x - 12 * s, y - 6 * s), (x + 12 * s, y - 6 * s), (x + 24 * s, y - 28 * s), (x - 24 * s, y - 28 * s)], (230, 210, 90, 255), w=6 * s)
    elif kind == "scroll":
        pen.rrect(x - 36 * s, y - 20 * s, x + 36 * s, y + 20 * s, 3 * s, (244, 232, 196, 255), INK, 6 * s); pen.ell(x - 36 * s, y, 8 * s, 22 * s, (200, 170, 110, 255), INK, 5 * s); pen.ell(x + 36 * s, y, 8 * s, 22 * s, (200, 170, 110, 255), INK, 5 * s)
        for k in (-8, 0, 8): pen.line([(x - 24 * s, y + k * s), (x + 24 * s, y + k * s)], 3 * s, (120, 90, 60, 255))
    elif kind == "umbrella":
        pen.pie((x - 50 * s, y - 60 * s, x + 50 * s, y + 40 * s), 180, 360, (225, 70, 80, 255), INK, 6 * s); pen.line([(x, y - 10 * s), (x, y + 50 * s)], 6 * s)
    elif kind == "balloon":
        pen.line([(x, y + 18 * s), (x - 6 * s, y + 60 * s)], 3 * s, (90, 90, 90, 255)); pen.ell(x, y - 14 * s, 26 * s, 32 * s, (235, 80, 120, 255), INK, 6 * s)
    elif kind == "torch":
        pen.line([(x, y - 10 * s), (x, y + 48 * s)], 11 * s, (140, 98, 56, 255)); pen.poly([(x - 14 * s, y - 8 * s), (x + 14 * s, y - 8 * s), (x + 6 * s, y - 46 * s), (x - 4 * s, y - 30 * s), (x - 10 * s, y - 40 * s)], (255, 160, 40, 255), w=5 * s)
    elif kind == "bomb":
        pen.ell(x, y + 6 * s, 30 * s, 30 * s, (40, 40, 48, 255), INK, 6 * s); pen.line([(x + 14 * s, y - 20 * s), (x + 28 * s, y - 38 * s)], 6 * s, (150, 110, 60, 255)); pen.ell(x + 30 * s, y - 42 * s, 7 * s, 7 * s, (255, 200, 60, 255))


def arm_pts(sx, sy, side, a, b, ul=66, fl=60):
    ra, rb = math.radians(a), math.radians(a + b)
    e = (sx + side * math.sin(ra) * ul, sy + math.cos(ra) * ul)
    return (sx, sy), e, (e[0] + side * math.sin(rb) * fl, e[1] + math.cos(rb) * fl)


def _hat(pen, hat, acc, cx, view):
    if hat == "cap":
        if view == "side":
            pen.pie((cx - 66, 150, cx + 66, 300), 180, 360, acc, INK, 7); pen.rrect(cx + 10, 216, cx + 108, 234, 8, acc, INK, 7)
        elif view == "back":
            pen.pie((cx - 80, 150, cx + 80, 300), 180, 360, acc, INK, 7); pen.rrect(cx - 34, 220, cx + 34, 232, 5, acc, INK, 5)
        else:
            pen.pie((cx - 80, 150, cx + 80, 300), 180, 360, acc, INK, 7); pen.rrect(cx - 6, 216, cx + 104, 234, 8, acc, INK, 7)
    elif hat == "tophat":
        hw = 40 if view == "side" else 52; bw = 62 if view == "side" else 80
        pen.rrect(cx - hw, 112, cx + hw, 226, 6, acc, INK, 7); pen.rrect(cx - bw, 214, cx + bw, 234, 8, acc, INK, 7)
    elif hat == "beanie":
        r = 66 if view == "side" else 88
        pen.pie((cx - r, 146, cx + r, 306), 180, 360, acc, INK, 7); pen.ell(cx, 140, 20, 20, (250, 250, 250, 255), INK, 6)
        pen.rrect(cx - r, 218, cx + r, 238, 8, (250, 250, 250, 255), INK, 6)
    elif hat == "crown":
        h = 40 if view == "side" else 58
        pen.poly([(cx - h, 226), (cx - h, 160), (cx - h / 2, 194), (cx, 150), (cx + h / 2, 194), (cx + h, 160), (cx + h, 226)], (255, 205, 50, 255), INK, 7)
    elif hat == "headband":
        h = 58 if view == "side" else 86
        pen.rrect(cx - h, 238, cx + h, 262, 6, acc, INK, 6)


def draw_sprite(ch, p, emo, blink, prop=None, view="front", K=3.0, hero=None):
    img = Image.new("RGBA", (int(SW * K), int(SH * K)), (0, 0, 0, 0))
    pen = Pen(img, K, (sum(map(ord, str(ch.get("id")))) % 97) * 0.37)
    cx = FX; body_c = col(ch.get("color"), "#ffffff"); acc = col(ch.get("accent"), "#e63946")
    hip_y, foot_y = 470, FY - 14; hw = 58 if view == "side" else 86
    for side, (ox, lift) in ((-1, p["fl"]), (1, p["fr"])):
        hx = cx + side * (16 if view == "side" else 38)
        pen.line([(hx, hip_y), (hx + ox, foot_y - lift)], 9, taper=(1.15, 0.8))
        pen.ell(hx + ox + (9 if view == "side" else side * 6), foot_y - lift + 6, 17, 9, INK)
    pen.rrect(cx - hw, 222, cx + hw, 478, hw - 4, body_c, INK, 8)
    ey, my = 318, 388; lb, rb, mouth = EMO.get(emo, EMO["neutral"]); big = emo in ("shocked", "scared")
    if p.get("mouth"): mouth = p["mouth"]

    def eye(ex):
        if blink and not big: pen.line([(ex - 10, ey), (ex + 10, ey)], 5)
        elif big: pen.ell(ex, ey, 19, 19, (255, 255, 255, 255), INK, 5); pen.ell(ex, ey + 1, 6 if emo == "scared" else 8, 6 if emo == "scared" else 8, INK)
        elif emo == "happy": pen.arc((ex - 12, ey - 10, ex + 12, ey + 14), 200, 340, 6)
        elif emo == "smug": pen.ell(ex, ey + 2, 10, 6, INK)
        else: pen.ell(ex, ey, 9, 11, INK)

    def mouth_at(mx, s=1.0):
        if mouth == "flat": pen.line([(mx - 15 * s, my), (mx + 15 * s, my)], 6)
        elif mouth == "smile": pen.arc((mx - 28 * s, my - 24, mx + 28 * s, my + 14), 20, 160, 6)
        elif mouth == "frown": pen.arc((mx - 24 * s, my, mx + 24 * s, my + 36), 200, 340, 6)
        elif mouth == "open": pen.ell(mx, my + 4, 15 * s, 22, INK)
        elif mouth == "worry": pen.line([(mx - 20 * s, my + 6), (mx - 10 * s, my), (mx, my + 6), (mx + 10 * s, my), (mx + 20 * s, my + 6)], 5)
        elif mouth == "smirk": pen.line([(mx - 14 * s, my + 4), (mx + 12 * s, my + 4), (mx + 24 * s, my - 6)], 6)
        elif mouth == "wavy": pen.line([(mx - 20 * s, my + 2), (mx - 7 * s, my - 5), (mx + 7 * s, my + 7), (mx + 20 * s, my)], 5)

    if view == "front":
        for side in (-1, 1): eye(cx + side * 34)
        for side, (lift, inner, outer) in ((-1, lb), (1, rb)):
            by = ey - 34 - lift; pen.line([(cx + side * 58, by + outer), (cx + side * 14, by + inner)], 7)
        if ch.get("glasses"):
            for side in (-1, 1): pen.ell(cx + side * 34, ey, 27, 27, None, INK, 5)
            pen.line([(cx - 7, ey), (cx + 7, ey)], 5)
        mouth_at(cx)
    elif view == "side":
        ex = cx + 30; eye(ex); lift, inner, outer = rb; by = ey - 34 - lift
        pen.line([(ex - 20, by + outer), (ex + 18, by + inner)], 7)
        pen.ell(cx + hw + 3, ey + 30, 12, 14, body_c, INK, 6); mouth_at(cx + 30, 0.7)
        if ch.get("glasses"): pen.ell(ex, ey, 27, 27, None, INK, 5); pen.line([(ex - 26, ey - 4), (cx - hw, ey - 12)], 5)
    _hat(pen, ch.get("hat", "none"), acc, cx, view)
    hand = None
    for side, a, b in (((1, p["aR"], p["bR"]),) if view == "side" else ((-1, p["aL"], p["bL"]), (1, p["aR"], p["bR"]))):
        s0, e, h = arm_pts(cx + (0 if view == "side" else side * 84), 362, side, a, b)
        pen.line([s0, e, h], 8, taper=(1.1, 0.85)); pen.ell(h[0], h[1], 11, 11, body_c, INK, 5)
        if side == 1: hand = h
    if prop and hand:
        if prop == "hero" and hero is not None:
            hi = hero["img"]; th = int(150 * K); tw = max(2, int(hi.width * th / hi.height))
            hs = hi.resize((tw, th), Image.LANCZOS); img.paste(hs, (int(hand[0] * K - tw / 2), int(hand[1] * K - th * 0.78)), hs)
        elif prop != "hero": draw_prop(pen, prop, hand[0] + 6, hand[1] - 26, 1.15)
    return img


def pose(action, t, T):
    p = dict(dy=0.0, dx=0.0, rot=0.0, sx=1.0, sy=1.0, alpha=1.0, aL=12.0, bL=8.0, aR=12.0, bR=8.0, fl=(0, 0), fr=(0, 0))
    if action in ("walk", "run"):
        f, amp, lift, swing = (1.9, 26, 16, 38) if action == "walk" else (3.0, 40, 30, 58); w = 2 * math.pi * f * t
        p["fl"] = (math.sin(w) * amp, max(0, math.cos(w)) * lift); p["fr"] = (-math.sin(w) * amp, max(0, -math.cos(w)) * lift)
        p["aL"] = 16 + swing * math.sin(w); p["aR"] = 16 - swing * math.sin(w); p["dy"] = -abs(math.sin(w)) * (8 if action == "walk" else 18)
    elif action in ("jump", "cheer"):
        hh, fq = (190, 0.9) if action == "jump" else (120, 1.5); u = (t * fq) % 1.0; h = math.sin(math.pi * u)
        p["dy"] = -hh * h; p["aL"] = p["aR"] = (150 if action == "jump" else 165) * min(1, h * 3 + (0.5 if action == "cheer" else 0))
        p["sy"] = 1 + 0.07 * h; p["sx"] = 1 - 0.04 * h
        if u < 0.1 or u > 0.92: p["sy"] = 0.9; p["sx"] = 1.08
    elif action == "shake":
        p["dx"] = math.sin(t * 55) * 7; p["aL"] = p["aR"] = 62; p["bL"] = p["bR"] = 105
        p["fl"] = (6 * math.sin(t * 40), 0); p["fr"] = (-6 * math.sin(t * 40), 0)
    elif action == "use": p["aR"] = 100 + 8 * math.sin(4 * t); p["bR"] = 25; p["aL"] = 14; p["dy"] = -4 * abs(math.sin(2.2 * t))
    elif action == "talk":
        p["aR"] = 55 + 30 * math.sin(5.2 * t); p["bR"] = 50 + 25 * math.sin(4.1 * t + 1); p["aL"] = 18 + 10 * math.sin(3.3 * t); p["dy"] = -4 * abs(math.sin(3 * t)); p["mouth"] = "open" if math.sin(t * 15) > 0.15 else "flat"
    elif action == "think": p["aR"] = 70; p["bR"] = 128; p["aL"] = 14; p["dy"] = -2 * abs(math.sin(1.4 * t)); p["mouth"] = "flat"
    elif action == "point": p["aR"] = 92; p["bR"] = 0; p["aL"] = 10; p["dy"] = -3 * abs(math.sin(t * 3))
    elif action == "wave": p["aR"] = 150; p["bR"] = 38 * math.sin(2 * math.pi * 2.2 * t); p["dy"] = -3 * abs(math.sin(t * 4))
    elif action == "fall":
        u = min(1.0, t / 0.45); p["rot"] = -88 * u * u; p["dx"] = -190 * u * u; p["aL"] = p["aR"] = (110 + 40 * math.sin(t * 22)) * (1 - u) + 40 * u
    elif action == "spin": p["sx"] = max(0.14, abs(math.cos(2 * math.pi * 1.2 * t))); p["dy"] = -26 * abs(math.sin(2 * math.pi * 1.2 * t))
    elif action == "vanish":
        u = min(1.0, t / (T * 0.7)); p["alpha"] = 1 - u; p["sy"] = 1 - 0.3 * u; p["dx"] = math.sin(t * 40) * 5 * u; p["aL"] = p["aR"] = 70
    elif action == "shock":
        p["dy"] = -70 * math.sin(math.pi * t / 0.3) if t < 0.3 else 0.0; p["aL"] = p["aR"] = 135 if t < 1.2 else 70
        p["dx"] = math.sin(t * 45) * 3 if t >= 0.3 else 0.0
    else:
        p["dy"] = -5 * abs(math.sin(math.pi * 0.9 * t)); p["aL"] = 12 + 4 * math.sin(t * 4); p["aR"] = 12 - 4 * math.sin(t * 4)
    return p


SMOOTH_KEYS = ("aL", "bL", "aR", "bR", "dy")


def smooth(cur, target, action, a=0.5):
    """Low-pass the pose so limbs glide instead of snapping (tremble / spin / fall stay sharp)."""
    if cur is None: return dict(target)
    out = dict(target)
    if action in ("shake", "spin", "fall"): return out
    for k in SMOOTH_KEYS: out[k] = cur[k] + (target[k] - cur[k]) * a
    for k in ("fl", "fr"): out[k] = (cur[k][0] + (target[k][0] - cur[k][0]) * a, cur[k][1] + (target[k][1] - cur[k][1]) * a)
    return out


def hold(p, action, prop):
    """An object in the hand is lifted to chest height so it is always visible (and it keeps its grip while walking)."""
    if prop and action in ("idle", "walk", "run", "wave", "point", "shake"): p["aR"], p["bR"] = (48 if action != "run" else 60), 100
    return p


def resolve(scene, chars, state):
    """Turns the LLM's scene into concrete per-character start/end positions & scales; carries them to the next scene."""
    items = []
    for c in (scene.get("chars") or [])[:3]:
        cid = c.get("id")
        if cid not in chars: continue
        st = state.get(cid, {"x": 0.5, "s": 1.0})
        action = c.get("action") if c.get("action") in ACTIONS else "idle"
        emo = c.get("emotion") if c.get("emotion") in EMOTIONS else DEFAULT_EMO.get(action, "neutral")
        try: x0 = float(c["x"]) if c.get("x") is not None else st["x"]
        except Exception: x0 = st["x"]
        try: x1 = float(c["x_to"]) if c.get("x_to") is not None else x0
        except Exception: x1 = x0
        if action not in ("walk", "run"): x1 = x0
        try: s1 = float(c["scale_to"]) if c.get("scale_to") is not None else st["s"]
        except Exception: s1 = st["s"]
        x0, x1 = max(0.1, min(0.9, x0)), max(0.1, min(0.9, x1)); s1 = max(0.12, min(1.6, s1))
        prop = c.get("prop") if c.get("prop") in PROPS else None
        items.append(dict(ch=chars[cid], action=action, emo=emo, x0=x0, x1=x1, s0=st["s"], s1=s1, prop=prop, face=c.get("face")))
        state[cid] = {"x": x1, "s": s1, "pose": st.get("pose")}
        items[-1]["sref"] = state[cid]
    return items


# ---------------------------------------------------------------- backgrounds, shadows, tint
def detect_ground(bg):
    rows = bg.convert("L").resize((1, 192), Image.BOX).tobytes(); best, bi = 0.0, None
    for i in range(int(0.58 * 192), int(0.88 * 192)):
        g = abs(sum(rows[i + 1:i + 4]) / 3 - sum(rows[i - 3:i]) / 3)
        if g > best: best, bi = g, i
    if bi is None or best < 9: return GROUND
    return max(0.66, min(0.86, bi / 192 + 0.06))


def tint_sprite(spr, color, k=0.10):
    a = spr.split()[3]; out = Image.blend(spr.convert("RGB"), Image.new("RGB", spr.size, color), k); out.putalpha(a); return out


def _shadow():
    im = Image.new("RGBA", (400, 100), (0, 0, 0, 0)); ImageDraw.Draw(im).ellipse((40, 25, 360, 75), fill=(0, 0, 0, 120))
    return im.filter(ImageFilter.GaussianBlur(12))


# ---------------------------------------------------------------- hero objects (the story's main topic, drawn in far more detail)
def make_dynamite():
    """Detailed pseudo-3D dynamite bundle: shaded cylinders, tape, TNT label, twine and a fuse."""
    K, Wd, Hd = 3.0, 360, 520
    img = Image.new("RGBA", (int(Wd * K), int(Hd * K)), (0, 0, 0, 0)); pen = Pen(img, K, 1.7); d = pen.d
    for cxs, top in ((95, 150), (265, 160), (180, 118)):
        wd, bot = 88, 470; x0 = cxs - wd / 2
        for i in range(int(wd * K)):                      # cylinder shading: dark edge, bright highlight, soft shadow side
            fr = i / (wd * K); f = max(0.55, min(1.2, 0.62 + 0.62 * (1 - abs(fr - 0.33) * 1.7)))
            d.line([((x0 + i / K) * K, top * K), ((x0 + i / K) * K, bot * K)], fill=(min(255, int(212 * f)), int(42 * f), int(46 * f), 255))
        pen.ell(cxs, bot, wd / 2, 13, (150, 28, 32, 255))                                  # rounded bottom
        d.rectangle((x0 * K, top * K, (x0 + wd) * K, bot * K), outline=None)
        pen.ell(cxs, top, wd / 2, 13, (238, 96, 84, 255), INK, 6)                             # top cap
        pen.ell(cxs, top, wd / 5, 5, (120, 20, 24, 255))
        pen.line([(x0, top), (x0 - 1, bot)], 7); pen.line([(x0 + wd, top), (x0 + wd + 1, bot)], 7)
        pen.arc((x0, bot - 13, x0 + wd, bot + 13), 0, 180, 7)
        for y in (top + 62, bot - 58):                                                    # black tape bands with a highlight
            pen.rrect(x0 - 1, y, x0 + wd + 1, y + 24, 3, (34, 34, 40, 255), INK, 4); pen.line([(x0 + 10, y + 7), (x0 + wd - 14, y + 7)], 3, (96, 96, 108, 255))
    pen.rrect(138, 250, 222, 345, 4, (242, 230, 198, 255), INK, 6)                       # paper label with real text
    f = _font(46 * K); tw = d.textlength("TNT", font=f); d.text((180 * K - tw / 2, 273 * K), "TNT", font=f, fill=(35, 30, 30, 255))
    pen.line([(60, 318), (110, 330), (180, 322), (250, 332), (305, 320)], 8, (196, 160, 104, 255))   # twine
    pen.line([(180, 106), (172, 76), (192, 50), (182, 22)], 9, (142, 102, 60, 255)); pen.line([(182, 22), (183, 19)], 5, (60, 40, 20, 255))
    return {"img": img.resize((int(Wd * 1.6), int(Hd * 1.6)), Image.LANCZOS), "tip": (182 / Wd, 20 / Hd), "kind": "dynamite"}


def cutout_white(path, thresh=42):
    """Turns an AI picture of an object on a plain white background into a transparent sticker with a drawn outline. None if it fails."""
    try:
        im = Image.open(path).convert("RGB"); w, h = im.size; work = im.copy(); mark = (255, 0, 255)
        for pt in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            if work.getpixel(pt) != mark: ImageDraw.floodfill(work, pt, mark, thresh=thresh)
        bgm = ImageChops.difference(work, Image.new("RGB", (w, h), mark)).convert("L").point(lambda v: 255 if v < 10 else 0)
        frac = bgm.histogram()[255] / (w * h)
        if frac < 0.12 or frac > 0.93: return None
        alpha = ImageChops.invert(bgm).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.3))
        rgba = im.convert("RGBA"); rgba.putalpha(alpha)
        edge = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(9)), alpha)             # drawn outline so it matches the cartoon look
        ol = Image.new("RGBA", (w, h), INK); ol.putalpha(edge.point(lambda v: min(255, v * 2)))
        out = Image.alpha_composite(ol, rgba); bb = out.getchannel("A").getbbox()
        if not bb: return None
        out = out.crop(bb); out.thumbnail((900, 900), Image.LANCZOS)
        return {"img": out, "tip": None, "kind": "image"}
    except Exception:
        return None


def draw_spark(frame, x, y, r, rnd):
    ov = Image.new("RGBA", (int(r * 5), int(r * 5)), (0, 0, 0, 0)); d = ImageDraw.Draw(ov); c = r * 2.5
    for rr, a in ((r * 2.2, 55), (r * 1.5, 100), (r * 0.9, 170)): d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=(255, 190, 60, a))
    ang = rnd.uniform(0, 3.14); rad = r * rnd.uniform(0.85, 1.25)
    d.polygon([(c + (rad if i % 2 == 0 else rad * 0.4) * math.cos(ang + i * math.pi / 4), c + (rad if i % 2 == 0 else rad * 0.4) * math.sin(ang + i * math.pi / 4)) for i in range(8)], fill=(255, 246, 180, 255))
    frame.paste(ov, (int(x - c), int(y - c)), ov)


# ---------------------------------------------------------------- set pieces with REAL readable text
def _fit(text, w, h, K, max_size=70):
    d = ImageDraw.Draw(Image.new("L", (4, 4))); words = str(text).upper().split() or ["?"]
    for size in range(max_size, 13, -2):
        f = _font(size * K); lines, cur = [], ""
        for wd in words:
            t = (cur + " " + wd).strip()
            if d.textlength(t, font=f) <= w * K or not cur: cur = t
            else: lines.append(cur); cur = wd
        lines.append(cur); lh = size * K * 1.12
        if all(d.textlength(l, font=f) <= w * K for l in lines) and lh * len(lines) <= h * K: return f, lines, lh
    return _font(13 * K), lines, 13 * K * 1.12


def _put_text(pen, text, box, color, max_size=70, stroke=None):
    x0, y0, x1, y1 = box; K = pen.K; f, lines, lh = _fit(text, x1 - x0, y1 - y0, K, max_size)
    y = (y0 + y1) / 2 * K - lh * len(lines) / 2
    for l in lines:
        tw = pen.d.textlength(l, font=f); kw = dict(stroke_width=int(stroke * K), stroke_fill=(60, 36, 16, 255)) if stroke else {}
        pen.d.text(((x0 + x1) / 2 * K - tw / 2, y), l, font=f, fill=color, **kw); y += lh


PK = 2.5   # set-piece pre-render scale


def make_set(kind, text):
    """Hand-drawn 2D/3D-ish set pieces whose words are drawn by code (AI image models can't spell)."""
    if kind == "newspaper_stand":
        Wd, Hd = 400, 420; img = Image.new("RGBA", (int(Wd * PK), int(Hd * PK)), (0, 0, 0, 0)); pen = Pen(img, PK, 2.3)
        pen.rrect(30, 380, 70, 420, 4, (60, 60, 70, 255), INK, 5); pen.rrect(250, 380, 290, 420, 4, (60, 60, 70, 255), INK, 5)
        pen.poly([(300, 130), (385, 100), (385, 330), (300, 360)], (35, 72, 140, 255), INK, 7)                      # 3D side face
        pen.rrect(20, 130, 300, 380, 10, (56, 108, 190, 255), INK, 8)                                               # front
        pen.poly([(10, 118), (300, 118), (385, 90), (95, 90)], (80, 130, 215, 255), INK, 7)                          # 3D lid
        pen.rrect(48, 28, 268, 84, 6, (255, 211, 64, 255), INK, 7); _put_text(pen, "NEWS", (56, 32, 260, 80), (30, 30, 36, 255), 44)
        pen.rrect(40, 150, 282, 340, 6, (20, 30, 52, 255), INK, 6)                                                  # window
        pen.rrect(62, 162, 262, 330, 3, (246, 240, 222, 255), INK, 5); pen.rrect(70, 168, 254, 196, 2, (30, 30, 36, 255)); _put_text(pen, "THE DAILY", (74, 170, 250, 194), (246, 240, 222, 255), 22)
        _put_text(pen, text, (72, 202, 252, 322), (30, 30, 36, 255), 40)
        return {"img": img, "fx": 200 * PK, "fy": 420 * PK}
    if kind == "poster":
        Wd, Hd = 320, 440; img = Image.new("RGBA", (int(Wd * PK), int(Hd * PK)), (0, 0, 0, 0)); pen = Pen(img, PK, 4.1)
        pen.rrect(24, 20, 304, 428, 6, (80, 60, 40, 120), None)
        pen.rrect(14, 10, 294, 418, 6, (247, 240, 216, 255), INK, 8); pen.rrect(14, 10, 294, 96, 6, (224, 70, 60, 255), INK, 8)
        _put_text(pen, "WANTED" if len(str(text)) > 24 else "NOTICE", (30, 18, 278, 90), (255, 244, 220, 255), 44)
        _put_text(pen, text, (30, 110, 278, 400), (36, 30, 28, 255), 60)
        for x, y in ((14, 10), (294, 10)): pen.poly([(x - 22, y - 8), (x + 22, y + 10), (x + 14, y + 26), (x - 30, y + 8)], (235, 225, 160, 200), None)
        return {"img": img, "fx": 154 * PK, "fy": 214 * PK}
    if kind == "billboard":
        Wd, Hd = 720, 470; img = Image.new("RGBA", (int(Wd * PK), int(Hd * PK)), (0, 0, 0, 0)); pen = Pen(img, PK, 5.9)
        for x in (140, 560): pen.rrect(x, 290, x + 30, 470, 3, (96, 70, 46, 255), INK, 6)
        pen.rrect(26, 36, 706, 316, 10, (70, 50, 34, 255), INK, 9); pen.rrect(14, 20, 694, 300, 10, (44, 120, 150, 255), INK, 9)
        pen.rrect(34, 40, 674, 280, 6, (250, 244, 226, 255), INK, 6); _put_text(pen, text, (50, 52, 658, 268), (30, 36, 52, 255), 96)
        return {"img": img, "fx": 360 * PK, "fy": 470 * PK}
    Wd, Hd = 420, 440; img = Image.new("RGBA", (int(Wd * PK), int(Hd * PK)), (0, 0, 0, 0)); pen = Pen(img, PK, 3.3)   # wooden sign
    pen.rrect(186, 190, 226, 440, 4, (122, 84, 50, 255), INK, 6)
    pen.rrect(26, 36, 414, 214, 12, (110, 74, 40, 255), INK, 7)                                                     # 3D thickness
    pen.rrect(14, 24, 400, 200, 12, (182, 130, 78, 255), INK, 8)
    for y in (82, 140): pen.line([(24, y), (390, y)], 3, (140, 96, 56, 255))
    _put_text(pen, text, (34, 36, 380, 190), (255, 242, 208, 255), 64, stroke=2)
    return {"img": img, "fx": 206 * PK, "fy": 440 * PK}


# ---------------------------------------------------------------- views / camera
def turn_view(theta):
    """Cartoon turntable: front -> side -> back -> side, squashing the drawing as it turns."""
    a = theta % 360
    keys = ((0, "front", False), (90, "side", False), (180, "back", False), (270, "side", True), (360, "front", False))
    best = min(keys, key=lambda k: abs(a - k[0])); d = abs(a - best[0])
    return best[1], best[2], 1 - 0.55 * (d / 45) ** 2


def camera_state(cam, u, t, focus_x, head, rnd):
    e = ease(u); z, cx, cy, rot, par = 1.0, CW / 2, CH * 0.52, 0.0, 0.0
    if cam == "push": z = 1 + 0.2 * e; cx += (focus_x - CW / 2) * 0.6 * e
    elif cam == "pull": z = 1.2 - 0.2 * e; cx += (focus_x - CW / 2) * 0.6 * (1 - e)
    elif cam == "pan_right": z = 1.14; cx += -70 + 140 * e
    elif cam == "pan_left": z = 1.14; cx += 70 - 140 * e
    elif cam == "shake": z = 1.1; cx += math.sin(t * 47) * 10 + rnd.uniform(-4, 4); cy += math.cos(t * 53) * 10 + rnd.uniform(-4, 4)
    elif cam == "orbit": z = 1.12 + 0.06 * math.sin(math.pi * u); par = math.sin(2 * math.pi * e)
    elif cam == "closeup":
        z = 1 + 0.75 * e
        if head: cx = CW / 2 + (head[0] - CW / 2) * e; cy = CH * 0.52 + (head[1] - CH * 0.52) * e
    elif cam == "dutch": z = 1.26; rot = 3 + 6 * math.sin(math.pi * u); cx += (focus_x - CW / 2) * 0.3
    else: z = 1.04
    return z, cx, cy, rot, par


# ---------------------------------------------------------------- captions that never cover a face
def make_chunks(words):
    ws = [(a, b, str(w).replace("{", "").replace("}", "").upper().strip()) for a, b, w in words if str(w).strip()]
    chunks, cur = [], []
    for w in ws:
        if cur and (len(cur) >= 3 or sum(len(x[2]) + 1 for x in cur) + len(w[2]) > 14): chunks.append(cur); cur = []
        cur.append(w)
    if cur: chunks.append(cur)
    return chunks


CAP = 80
CAP_YS = [230, 400, 570, 1330, 1470, 130]   # preferred caption rows (px from top): upper area first, away from the Shorts UI at the bottom


def _overlap(a, b, m=30):
    return not (a[2] + m < b[0] or b[2] + m < a[0] or a[3] + m < b[1] or b[3] + m < a[1])


def pick_caption_y(prev, bw, bh, rects):
    boxes = lambda y: ((W - bw) / 2, y, (W + bw) / 2, y + bh)
    cands = ([prev] if prev is not None else []) + CAP_YS + list(range(60, 1560, 60))   # any free row beats covering a face
    for y in cands:
        if not any(_overlap(boxes(y), r) for r in rects): return y
    return min(cands, key=lambda y: sum(max(0, min(boxes(y)[2], r[2]) - max(boxes(y)[0], r[0])) * max(0, min(boxes(y)[3], r[3]) - max(boxes(y)[1], r[1])) for r in rects))


def draw_caption(frame, chunks, t, rects, prev_y):
    cur = None
    for i, ch in enumerate(chunks):
        end = chunks[i + 1][0][0] if i + 1 < len(chunks) else 1e9
        if ch[0][0] - 0.05 <= t < end: cur = ch; break
    if cur is None: return prev_y, None
    d = ImageDraw.Draw(frame); base = _font(CAP); sp = d.textlength(" ", font=base) + 26
    widths = [d.textlength(w[2], font=base) for w in cur]; total = sum(widths) + sp * (len(cur) - 1)
    bw, bh = total + 40, int(CAP * 1.3) + 20
    y = pick_caption_y(prev_y, bw, bh, rects); x = (W - total) / 2; active = max([i for i, w in enumerate(cur) if w[0] <= t] or [0])
    for i, w in enumerate(cur):
        if i == active:
            pop = ease((t - w[0]) / 0.12); f = _font(CAP * (0.82 + 0.3 * pop)); col_ = (255, 214, 10)
            tw = d.textlength(w[2], font=f); xx = x + (widths[i] - tw) / 2; yy = y - (f.size - CAP) * 0.5
        else: f, col_, xx, yy = base, (255, 255, 255), x, y
        d.text((xx, yy), w[2], font=f, fill=col_, stroke_width=9, stroke_fill=(15, 15, 20)); x += widths[i] + sp
    return y, ((W - bw) / 2, y, (W + bw) / 2, y + bh)


# ---------------------------------------------------------------- the scene renderer
def _paste_scaled(frame, spr, x, y, scale, flip=False, sq=1.0):
    w, h = max(2, int(spr.width * scale * sq)), max(2, int(spr.height * scale))
    s = spr.transpose(Image.FLIP_LEFT_RIGHT) if flip else spr
    s = s.resize((w, h), Image.BILINEAR); frame.paste(s, (int(x), int(y)), s); return w, h


def render_scene(bg_path, scene, dur, aud, words, out, idx=0, hero=None, debug=None):
    bg = Image.open(bg_path).convert("RGB").resize((CW, CH), Image.LANCZOS)
    items = [dict(i) for i in scene.get("items", [])]; shot = scene.get("shot") if scene.get("shot") in SHOTS else "normal"
    cam = scene.get("camera") if scene.get("camera") in CAMERAS else "push"
    ground = detect_ground(bg); depth = 0.8 + 0.2 * (ground - 0.66) / 0.20
    tint = bg.crop((0, int(ground * CH) - 40, CW, int(ground * CH) + 120)).resize((1, 1), Image.BOX).getpixel((0, 0))
    if shot == "turnaround" and items:           # three sides of one character on one panel
        b = items[0]; items = [dict(b, x0=x, x1=x, s0=0.82, s1=0.82, action="idle", emo=b["emo"] if b["emo"] != "neutral" else "happy", view=v)
                               for x, v in ((0.2, "front"), (0.5, "side"), (0.8, "back"))]; cam = "static" if cam == "orbit" else cam
    elif shot == "hero" and hero is not None:
        for j, it in enumerate(items): it.update(x0=(0.2, 0.8, 0.5)[j % 3], x1=(0.2, 0.8, 0.5)[j % 3], s0=it["s0"] * 0.7, s1=it["s1"] * 0.7, action=it["action"] if it["action"] not in ("walk", "run") else "idle")
    sets = []; taken = [(i["x0"] + i["x1"]) / 2 for i in items]
    for j, sg in enumerate([] if shot == "turnaround" else (scene.get("signs") or [])):
        if isinstance(sg, dict) and sg.get("type") in SIGN_TYPES and str(sg.get("text", "")).strip():
            kind = sg["type"]; sc_ = {"sign": 0.62, "newspaper_stand": 0.6, "poster": 0.58, "billboard": 0.42}[kind]
            spr = make_set(kind, sg["text"]); half = spr["img"].width * R * sc_ / PK / CW / 2 + 0.02
            try: want = float(sg.get("x", 0.5))
            except Exception: want = 0.5
            cands = [max(half, min(1 - half, c)) for c in (want, 0.14, 0.86, 0.5, 0.3, 0.7)]
            x = max(cands, key=lambda c: min([abs(c - o) for o in taken] + [1.0]) - (0.0 if c == cands[0] else 0.12))
            taken.append(x); sets.append(dict(spr=spr, kind=kind, x=x, scale=sc_))
    gp = scene.get("ground_prop") if isinstance(scene.get("ground_prop"), dict) else {}
    gpi = None
    if gp.get("type") in PROPS and not (gp["type"] == "hero" and hero is None):
        if gp["type"] == "hero": gpi = hero["img"]
        else:
            gpi = Image.new("RGBA", (int(260 * 3), int(220 * 3)), (0, 0, 0, 0)); draw_prop(Pen(gpi, 3.0, 2.2), gp["type"], 130, 110, 1.4)
    shadow = _shadow(); n = int((dur + 0.3) * 30); T = n / 30
    chunks = make_chunks(words); rnd = random.Random(idx * 7 + 3); prev_y = None
    focus = sum((i["x0"] + i["x1"]) / 2 for i in items) / len(items) * CW if items else CW / 2
    vf = "eq=contrast=1.05:saturation=1.15"
    ff = subprocess.Popen(["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-i", str(aud),
                           "-vf", vf, "-af", "apad", "-t", f"{T:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", str(out)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    for k in range(n):
        t = k / 30; u = t / T; e = ease(u); Yg = ground * CH
        head = None
        if items:
            s0_ = (items[0]["s0"] + (items[0]["s1"] - items[0]["s0"]) * e) * depth
            head = ((items[0]["x0"] + (items[0]["x1"] - items[0]["x0"]) * e) * CW, Yg - 300 * R * s0_)
        z, cx, cy, rot, par = camera_state(cam, u, t, focus, head, rnd)
        cw, chh = CW / z, CH / z; cx = max(cw / 2, min(CW - cw / 2, cx)); cy = max(chh / 2, min(CH - chh / 2, cy))
        L, Tp = cx - cw / 2, cy - chh / 2; kk = W / cw
        bl = max(0, min(CW - cw, L + par * 40))
        frame = bg.resize((W, H), Image.BICUBIC, box=(bl, Tp, bl + cw, Tp + chh))
        if cam == "closeup" and z > 1.15: frame = frame.filter(ImageFilter.GaussianBlur(2.2 * (z - 1)))   # depth of field
        tx = lambda x: (x - L) * kk; ty = lambda y: (y - Tp) * kk
        for sset in sets:                                       # signs / newspaper stands / posters, nearer than the backdrop
            sp = sset["spr"]; sc = R * 0.9 * kk * sset["scale"] / PK; X = tx(sset["x"] * CW + par * 85)
            Y = ty(0.5 * CH) if sset["kind"] == "poster" else ty(Yg + 10)
            fx, fy = sp["fx"] * sc, sp["fy"] * sc; sw_, sh_ = int(sp["img"].width * sc), int(sp["img"].height * sc)
            im2 = sp["img"].resize((max(2, sw_), max(2, sh_)), Image.BILINEAR); frame.paste(im2, (int(X - fx), int(Y - fy)), im2)
        if gpi is not None:
            gh = (0.16 * H if gp["type"] == "hero" else 0.12 * H) * (kk / 0.8); gw = gpi.width * gh / gpi.height
            g2 = gpi.resize((max(2, int(gw)), max(2, int(gh))), Image.BILINEAR)
            try: gx = float(gp.get("x", 0.5))
            except Exception: gx = 0.5
            gx = max(0.2, min(0.8, gx))
            frame.paste(g2, (int(tx(gx * CW + par * 60) - gw / 2), int(ty(Yg) - gh * 0.92)), g2)
        if shot == "hero" and hero is not None:                 # the story's main topic, big, detailed, slowly turning
            hi = hero["img"]; hh = int(H * 0.34 * (1 + 0.03 * math.sin(t * 3))); ang = math.cos(2 * math.pi * 0.3 * t)
            sqh = max(0.22, abs(ang)); hw_ = max(2, int(hi.width * hh / hi.height * sqh)); hs = hi.resize((hw_, hh), Image.LANCZOS)
            flip = ang < 0 and hero.get("kind") != "dynamite"
            if flip: hs = hs.transpose(Image.FLIP_LEFT_RIGHT)
            gl = Image.new("RGBA", (int(hh * 1.5), int(hh * 1.5)), (0, 0, 0, 0)); ImageDraw.Draw(gl).ellipse((hh * 0.1, hh * 0.1, hh * 1.4, hh * 1.4), fill=(255, 226, 140, 70))
            gl = gl.filter(ImageFilter.GaussianBlur(hh * 0.12)); hx0, hy0 = W / 2 - hh * 0.75, H * 0.46 - hh * 0.75
            frame.paste(gl, (int(hx0), int(hy0)), gl); px, py = int(W / 2 - hw_ / 2), int(H * 0.46 - hh / 2); frame.paste(hs, (px, py), hs)
            if hero.get("tip"): draw_spark(frame, px + hero["tip"][0] * hw_, py + hero["tip"][1] * hh, 16, rnd)
        rects = []
        for j, it in enumerate(items):
            p = pose(it["action"], t, T); s = (it["s0"] + (it["s1"] - it["s0"]) * e) * depth
            X = tx((it["x0"] + (it["x1"] - it["x0"]) * e) * CW + p["dx"] * R * s); Y = ty(Yg)
            view, flip, sq = it.get("view") or "front", False, 1.0
            if not it.get("view") and cam == "orbit" and j == 0: view, flip, sq = turn_view(360 * e)
            if view == "side" and not it.get("view") and cam == "orbit" and flip: pass
            ppu = R * s * kk; Kd = min(3.6, max(2.2, ppu * 1.7))
            spr = draw_sprite(it["ch"], p, it["emo"], ((t + j * 1.3) % 3.2) < 0.12, it["prop"] if (it["prop"] != "hero" or hero) else None, view, Kd, hero)
            spr = tint_sprite(spr, tint)
            if flip: spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
            fsc = ppu / Kd; w2, h2 = max(2, int(SW * Kd * fsc * p["sx"] * sq)), max(2, int(SH * Kd * fsc * p["sy"]))
            spr = spr.resize((w2, h2), Image.BILINEAR); fx2, fy2 = FX * ppu * p["sx"] * sq, FY * ppu * p["sy"]
            if p["alpha"] < 0.99: spr.putalpha(spr.split()[3].point(lambda v, al=p["alpha"]: int(v * al)))
            lift = -p["dy"] * ppu; shw = int(420 * ppu / 1.8 * p["sx"] * sq * max(0.4, 1 - lift / (600 * kk)))
            sh = shadow.resize((max(2, shw), max(2, shw // 4))); frame.paste(sh, (int(X - sh.width / 2), int(Y - sh.height / 2 + 6)), sh)
            if abs(p["rot"]) > 0.5:
                tmp = Image.new("RGBA", (w2 * 2, h2 * 2), (0, 0, 0, 0)); tmp.paste(spr, (int(w2 - fx2), int(h2 - fy2)))
                tmp = tmp.rotate(p["rot"], center=(w2, h2), resample=Image.BICUBIC); frame.paste(tmp, (int(X - w2), int(Y - lift - h2)), tmp)
                rects.append((X - w2, Y - lift - h2, X + w2, Y - lift + 20))
            else:
                x0_, y0_ = X - fx2, Y - lift - fy2; frame.paste(spr, (int(x0_), int(y0_)), spr)
                fxl, fxr = (FX - 95, FX + 95) if view != "side" else (FX - 75, FX + 85)
                if flip: fxl, fxr = SW - fxr, SW - fxl
                rects.append((x0_ + fxl * ppu * p["sx"] * sq, y0_ + 95 * ppu * p["sy"], x0_ + fxr * ppu * p["sx"] * sq, y0_ + 445 * ppu * p["sy"]))
        if rot:
            a = math.radians(rot); c_, s_ = math.cos(a), math.sin(a); zs = c_ + (H / W) * abs(s_) + 0.02
            frame = frame.rotate(rot, resample=Image.BICUBIC).crop(((W - W / zs) / 2, (H - H / zs) / 2, (W + W / zs) / 2, (H + H / zs) / 2)).resize((W, H), Image.BICUBIC); nr = []
            for (x0, y0, x1, y1) in rects:
                ps = [(((x - W / 2) * c_ + (y - H / 2) * s_) * zs + W / 2, (-(x - W / 2) * s_ + (y - H / 2) * c_) * zs + H / 2) for x in (x0, x1) for y in (y0, y1)]
                nr.append((min(p[0] for p in ps) - 20, min(p[1] for p in ps) - 20, max(p[0] for p in ps) + 20, max(p[1] for p in ps) + 20))
            rects = nr
        prev_y, box = draw_caption(frame, chunks, t, rects, prev_y)
        if debug is not None: debug.append((box, list(rects), cam, shot))
        ff.stdin.write(frame.tobytes())
    ff.stdin.close(); ff.wait()
    if ff.returncode: raise RuntimeError("ffmpeg failed while rendering the animation")


def render_thumb(bg_path, items, text, out, hero=None):
    """1280x720 thumbnail: expressive characters (and the story's hero object) on the right, a punchy headline on the left."""
    TW, TH = 1280, 720
    bg = Image.open(bg_path).convert("RGB"); ground = detect_ground(bg.resize((CW, CH)))
    big = bg.resize((TW, int(bg.height * TW / bg.width)), Image.LANCZOS); gy = ground * big.height
    top = int(max(0, min(big.height - TH, gy - 0.9 * TH))); img = big.crop((0, top, TW, top + TH))
    tint = img.crop((0, int(TH * 0.8), TW, TH)).resize((1, 1), Image.BOX).getpixel((0, 0))
    img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.3)).enhance(1.08).convert("RGBA")
    feet_y = int(min(max(gy - top, 0.7 * TH), 0.95 * TH)); faces = []
    if hero is not None:                                           # the recognisable key object = focal point
        hi = hero["img"]; hh = int(TH * 0.66); hw_ = int(hi.width * hh / hi.height)
        if hw_ > TW * 0.4: hw_ = int(TW * 0.4); hh = int(hi.height * hw_ / hi.width)
        hs = hi.resize((hw_, hh), Image.LANCZOS); hx = int(TW * 0.62 - hw_ / 2)
        gl = Image.new("RGBA", (hw_ * 2, hh * 2), (0, 0, 0, 0)); ImageDraw.Draw(gl).ellipse((hw_ * 0.2, hh * 0.2, hw_ * 1.8, hh * 1.8), fill=(255, 226, 140, 80))
        gl = gl.filter(ImageFilter.GaussianBlur(hh * 0.12)); img.paste(gl, (hx - hw_ // 2, int(TH * 0.55 - hh)), gl); img.paste(hs, (hx, int(TH * 0.9 - hh)), hs)
        if hero.get('tip'): draw_spark(img, hx + hero['tip'][0] * hw_, TH * 0.9 - hh + hero['tip'][1] * hh, 20, random.Random(3))
    cast = items[:1] if hero is not None else items[:2]; u = (1.0 if hero is not None else (1.15 if len(cast) == 1 else 1.0))
    xs = [0.80] if hero is not None else ([0.71] if len(cast) == 1 else [0.57, 0.85])
    for n, it in enumerate(cast):
        emo = it["emo"] if it["emo"] not in ("neutral", "smug", "confused") else "shocked"
        p = pose("shock", 0.15, 3.0) if n == 0 else pose(it["action"], 0.35, 3.0); K = 3.0
        spr = tint_sprite(draw_sprite(it["ch"], p, emo, False, None, "front", K, None).resize((int(SW * u), int(SH * u)), Image.LANCZOS), tint, 0.06)
        X, Y = int(xs[n] * TW), int(feet_y + p["dy"] * u); sh = _shadow().resize((int(380 * u), int(95 * u)))
        img.paste(sh, (X - sh.width // 2, feet_y - sh.height // 2 + 6), sh); img.paste(spr, (X - int(FX * u), Y - int(FY * u)), spr)
        faces.append((X - 95 * u, Y - (FY - 95) * u, X + 95 * u, Y - (FY - 445) * u))
    vig = Image.radial_gradient("L").resize((TW, TH)).point(lambda v: int(v * 0.5))
    img = Image.composite(Image.new("RGBA", (TW, TH), (0, 0, 0, 255)), img, vig)
    words = (text or "WHAT IF?").upper().split()[:5]; d = ImageDraw.Draw(img)
    limit = min([f[0] for f in faces] + [TW * 0.5]) - 30 if faces else TW * 0.5; maxw = int(max(260, limit - 40))
    for size in range(170, 56, -6):
        fnt, lines, cur = _font(size), [], ""
        for w in words:
            t_ = (cur + " " + w).strip()
            if d.textlength(t_, font=fnt) <= maxw or not cur: cur = t_
            else: lines.append(cur); cur = w
        lines.append(cur); lh = int(size * 1.08)
        if all(d.textlength(l, font=fnt) <= maxw for l in lines) and lh * len(lines) <= TH - 120: break
    y = (TH - lh * len(lines)) // 2
    for i, l in enumerate(lines):
        d.text((40, y + i * lh), l, font=fnt, fill=(255, 214, 10) if i == len(lines) - 1 else (255, 255, 255), stroke_width=max(6, size // 9), stroke_fill=(15, 15, 20))
    img = img.convert("RGB"); q = 90
    img.save(out, quality=q)
    import os
    while os.path.getsize(out) > 1_900_000 and q > 50: q -= 10; img.save(out, quality=q)


SCHEMES = [  # sky top, sky bottom, far hills, near buildings, floor
    ((255, 170, 110), (255, 215, 160), (190, 130, 140), (178, 98, 84), (150, 118, 86)),     # warm dusk town
    ((90, 160, 225), (190, 225, 245), (120, 170, 160), (214, 190, 140), (126, 150, 98)),    # sunny village
    ((48, 40, 92), (120, 84, 150), (70, 60, 120), (86, 78, 140), (66, 62, 84)),             # purple night
    ((120, 190, 200), (220, 240, 225), (140, 190, 170), (232, 180, 120), (164, 140, 110)),  # mint morning
    ((250, 130, 100), (255, 200, 120), (180, 90, 110), (120, 80, 100), (120, 90, 80))]      # sunset city


def _mix(c1, c2, t): return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def make_fallback_bg(path, seed=0, w=W, h=H):
    """A drawn 2D/3D-ish backdrop (sky, hills, boxy buildings with side faces, floor). Used when the AI image service is busy, so a video never fails."""
    rnd = random.Random(seed); sky_t, sky_b, hill, bld, floor = rnd.choice(SCHEMES); gy = int(h * 0.74)
    img = Image.new("RGB", (w, h)); d = ImageDraw.Draw(img)
    for y in range(gy): d.line([(0, y), (w, y)], fill=_mix(sky_t, sky_b, y / gy))
    sx, sy, sr = rnd.randint(150, w - 150), rnd.randint(150, 420), rnd.randint(70, 120)
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0)); ImageDraw.Draw(glow).ellipse((sx - sr * 2, sy - sr * 2, sx + sr * 2, sy + sr * 2), fill=(255, 245, 200, 70))
    img.paste(glow.filter(ImageFilter.GaussianBlur(40)), (0, 0), glow.filter(ImageFilter.GaussianBlur(40))); d = ImageDraw.Draw(img)
    d.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 244, 205))
    ph = [rnd.uniform(0, 6.28) for _ in range(3)]                                              # far hills
    d.polygon([(0, gy)] + [(x, gy - 230 - 70 * math.sin(x / 190 + ph[0]) - 40 * math.sin(x / 90 + ph[1])) for x in range(0, w + 20, 20)] + [(w, gy)], fill=hill)
    for layer, (k, top_min, top_max) in enumerate(((0.80, 420, 640), (1.0, 300, 780))):           # two rows of buildings, far then near
        x = -40
        while x < w:
            bw, bh = rnd.randint(150, 250), rnd.randint(top_min, top_max); col = _mix(bld, (40, 30, 50), 0.35 * (1 - k) + rnd.uniform(0, 0.12)); top = gy - bh
            side = _mix(col, (0, 0, 0), 0.28); roof = _mix(col, (255, 255, 255), 0.22); dx = 38
            d.polygon([(x + bw, top), (x + bw + dx, top - 26), (x + bw + dx, gy - 26), (x + bw, gy)], fill=side)    # 3D side face
            d.polygon([(x, top), (x + dx, top - 26), (x + bw + dx, top - 26), (x + bw, top)], fill=roof)                # roof slab
            d.rectangle((x, top, x + bw, gy), fill=col)
            for wx in range(x + 24, x + bw - 40, 56):
                for wy in range(top + 40, gy - 150, 78): d.rectangle((wx, wy, wx + 30, wy + 42), fill=(250, 226, 150) if rnd.random() < 0.55 else _mix(col, (0, 0, 0), 0.35))
            d.rectangle((x + bw // 2 - 24, gy - 90, x + bw // 2 + 24, gy), fill=_mix(col, (0, 0, 0), 0.5))
            x += bw + rnd.randint(4, 40)
        if layer == 0: img = img.filter(ImageFilter.GaussianBlur(1.6)); d = ImageDraw.Draw(img)   # depth: soften the far row
    for y in range(gy, h): d.line([(0, y), (w, y)], fill=_mix(floor, _mix(floor, (0, 0, 0), 0.35), (y - gy) / (h - gy)))   # floor with a clear edge
    d.rectangle((0, gy, w, gy + 10), fill=_mix(floor, (0, 0, 0), 0.5))
    for i in range(-8, 9): d.line([(w / 2 + i * 60, gy + 12), (w / 2 + i * 260, h)], fill=_mix(floor, (0, 0, 0), 0.2), width=3)
    for y in (gy + 90, gy + 230, gy + 450): d.line([(0, y), (w, y)], fill=_mix(floor, (0, 0, 0), 0.15), width=3)
    vig = Image.radial_gradient("L").resize((w, h)).point(lambda v: int(v * 0.35)); img = Image.composite(Image.new("RGB", (w, h), (0, 0, 0)), img, vig)
    img.save(path, quality=92)
