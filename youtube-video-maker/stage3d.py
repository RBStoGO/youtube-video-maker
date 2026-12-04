"""A real (software-rendered) 3D stage: one consistent room/street/etc. for the whole video, a camera that can truly orbit,
and the flat 2D marker characters standing inside it as billboards. No image service needed."""
import math, random, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import anim

HFOV = 54.0
MS = 2.3 / 508.0                       # metres per sprite design unit (a character is ~2.3 m tall: big heads, cartoon scale)
LIGHT = np.array([-0.45, 0.8, -0.4]); LIGHT = LIGHT / np.linalg.norm(LIGHT)
LOCATIONS = ["room", "street", "village", "control_room", "nature"]
PALETTES = {
    "day":    dict(sky=((90, 160, 225), (190, 225, 245)), fog=(200, 225, 240), wall=(226, 214, 190), wall2=(176, 150, 120), fa=(196, 170, 130), fb=(170, 140, 104), accent=(220, 80, 70), glass=((120, 180, 235), (200, 230, 250))),
    "dusk":   dict(sky=((255, 150, 100), (255, 215, 160)), fog=(240, 190, 150), wall=(196, 120, 104), wall2=(124, 74, 84), fa=(150, 118, 86), fb=(126, 96, 70), accent=(255, 200, 90), glass=((255, 150, 100), (255, 220, 160))),
    "night":  dict(sky=((24, 24, 64), (86, 66, 128)), fog=(56, 52, 98), wall=(78, 78, 130), wall2=(50, 50, 92), fa=(74, 70, 100), fb=(56, 52, 80), accent=(255, 220, 120), glass=((20, 20, 60), (60, 50, 110))),
    "space":  dict(sky=((4, 6, 20), (20, 28, 66)), fog=(12, 16, 40), wall=(66, 76, 108), wall2=(38, 46, 76), fa=(232, 232, 238), fb=(34, 38, 54), accent=(80, 200, 255), glass=((4, 6, 20), (12, 20, 54))),
    "mint":   dict(sky=((120, 190, 200), (220, 240, 225)), fog=(210, 235, 225), wall=(226, 240, 230), wall2=(170, 205, 190), fa=(240, 236, 220), fb=(200, 190, 170), accent=(255, 140, 100), glass=((140, 200, 210), (225, 242, 228))),
    "sunset": dict(sky=((250, 120, 96), (255, 200, 120)), fog=(240, 170, 130), wall=(172, 92, 102), wall2=(112, 72, 92), fa=(132, 98, 88), fb=(106, 78, 72), accent=(255, 230, 130), glass=((250, 120, 96), (255, 205, 125)))}


def _k(c, k): return tuple(max(0, min(255, int(v * k))) for v in c)
def _mix(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def text_texture(text, w=512, h=256, mode="auto"):
    """Glowing screen / poster texture with real words."""
    t = str(text).strip(); up = t.upper()
    if mode == "auto": mode = "red" if any(k in up for k in ("NO ", "NOT", "WARN", "DANGER", "STOP", "BAN", "FORBID")) else ("green" if any(k in up for k in ("GO", "OK", "YES", "READY", "OPEN", "WELCOME")) else "cyan")
    bg, fg, edge = {"red": ((120, 12, 18), (255, 236, 230), (255, 70, 60)), "green": ((6, 60, 52), (150, 255, 220), (80, 255, 190)),
                    "cyan": ((8, 24, 52), (170, 235, 255), (80, 190, 255)), "paper": ((244, 236, 212), (40, 34, 30), (190, 60, 50))}[mode]
    im = Image.new("RGBA", (w, h), bg + (255,)); d = ImageDraw.Draw(im)
    d.rectangle((6, 6, w - 7, h - 7), outline=edge, width=6)
    if mode != "paper":
        for y in range(14, h - 10, 8): d.line([(10, y), (w - 10, y)], fill=_k(bg, 1.25))        # scanlines
    f, lines, lh = anim._fit(t, w - 50, h - 50, 1, 80); y = (h - lh * len(lines)) / 2
    for l in lines: d.text(((w - d.textlength(l, font=f)) / 2, y), l, font=f, fill=fg); y += lh
    return im


def window_texture(pal, kind, rnd, w=400, h=300):
    top, bot = pal["glass"]; im = Image.new("RGBA", (w, h)); d = ImageDraw.Draw(im)
    for y in range(h): d.line([(0, y), (w, y)], fill=_mix(top, bot, y / h) + (255,))
    if kind == "space":
        for _ in range(70): x, y = rnd.randint(0, w), rnd.randint(0, h); d.ellipse((x, y, x + 2, y + 2), fill=(255, 255, 255, 255))
        d.ellipse((w * 0.15, h * 0.52, w * 1.1, h * 1.9), fill=(40, 110, 200, 255)); d.ellipse((w * 0.3, h * 0.62, w * 0.62, h * 0.8), fill=(240, 244, 250, 255))
    elif kind == "night":
        for _ in range(40): x, y = rnd.randint(0, w), rnd.randint(0, h // 2); d.ellipse((x, y, x + 2, y + 2), fill=(255, 255, 230, 255))
        d.ellipse((w * 0.7, h * 0.12, w * 0.86, h * 0.12 + w * 0.16), fill=(255, 250, 220, 255))
    else:
        d.ellipse((w * 0.7, h * 0.1, w * 0.84, h * 0.1 + w * 0.14), fill=(255, 246, 200, 255))
        for cx, cy in ((90, 70), (250, 110)): d.ellipse((cx, cy, cx + 90, cy + 30), fill=(255, 255, 255, 230))
    for i in range(0, w, 62):
        bh = rnd.randint(40, 110); d.rectangle((i, h - bh, i + 54, h), fill=_k(pal["fog"], 0.7) + (255,))
    return im


class Stage:
    def __init__(self, location="room", palette="day", seed=0):
        self.loc = location if location in LOCATIONS else "room"; self.pal = PALETTES.get(palette, PALETTES["day"]); self.palname = palette if palette in PALETTES else "day"
        self.rnd = random.Random(seed); self.polys = []; self.hx = self.hz = 6.0; self.ring = None; self.signs = []
        {"room": self._room, "control_room": self._control, "street": lambda: self._outdoor(True), "village": lambda: self._outdoor(False), "nature": self._nature}[self.loc]()
        self._finalize()

    # ---- geometry helpers
    def quad(self, p0, p1, p2, p3, col, layer=0, emis=False, tex=None, cull=False):
        pts = np.array([p0, p1, p2, p3], float); n = np.cross(pts[1] - pts[0], pts[3] - pts[0]); n = n / (np.linalg.norm(n) + 1e-9)
        shade = 0.66 + 0.5 * abs(float(n @ LIGHT)); col = tuple(col) if emis or tex is not None else _k(col, shade)
        self.polys.append(dict(pts=pts, n=n, col=col, layer=layer, emis=emis, tex=tex, cull=cull))

    def box(self, cx, y0, cz, w, h, d, col, layer=2, tex_front=None, emis_front=False):
        x0, x1, y1, z0, z1 = cx - w / 2, cx + w / 2, y0 + h, cz - d / 2, cz + d / 2
        self.quad((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), _k(col, 1.12), layer, cull=True)
        fr = dict(emis=emis_front, tex=tex_front) if (tex_front is not None or emis_front) else {}
        self.quad((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), col if not fr else (col if tex_front is None else col), layer, cull=True, **fr)
        self.quad((x1, y0, z1), (x0, y0, z1), (x0, y1, z1), (x1, y1, z1), _k(col, 0.9), layer, cull=True)
        self.quad((x0, y0, z1), (x0, y0, z0), (x0, y1, z0), (x0, y1, z1), _k(col, 0.82), layer, cull=True)
        self.quad((x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0), _k(col, 0.95), layer, cull=True)

    def prism_roof(self, cx, y0, cz, w, d, h, col):          # gabled roof along x
        x0, x1, z0, z1 = cx - w / 2 - 0.25, cx + w / 2 + 0.25, cz - d / 2 - 0.25, cz + d / 2 + 0.25; ym = y0 + h; zm = cz
        self.quad((x0, y0, z0), (x1, y0, z0), (x1, ym, zm), (x0, ym, zm), _k(col, 1.0), 2, cull=True)
        self.quad((x1, y0, z1), (x0, y0, z1), (x0, ym, zm), (x1, ym, zm), _k(col, 0.8), 2, cull=True)
        self.quad((x0, y0, z1), (x0, y0, z0), (x0, ym, zm), (x0, ym, zm), _k(col, 0.7), 2, cull=True)
        self.quad((x1, y0, z0), (x1, y0, z1), (x1, ym, zm), (x1, ym, zm), _k(col, 0.9), 2, cull=True)

    def add_texts(self, items):
        """Persistent signs/screens for the whole video. Indoors: posters and screens go on the walls; standing signs stand in the world."""
        spots_wall = [("back", -3.4, 2.3), ("back", 3.4, 2.3), ("left", -2.0, 2.2), ("right", 2.0, 2.2), ("front", 2.5, 2.0)]; spots_stand = [(-3.9, 2.6), (3.9, 2.6), (-4.4, -1.2), (4.4, -1.4)]
        w_i = s_i = 0; indoor = self.loc in ("room", "control_room")
        for it in items[:6]:
            kind, text = it.get("type", "sign"), str(it.get("text", "")).strip()
            if not text: continue
            if indoor and kind in ("poster", "screen") and w_i < len(spots_wall):
                wall, cx, cy = spots_wall[w_i]; w_i += 1
                self._decal_wall(wall, cx, cy, 3.0, 1.6, text_texture(text, 600, 320, "paper" if kind == "poster" else "auto"), (0, 0, 0), kind != "poster")
            elif s_i < len(spots_stand):
                x, z = spots_stand[s_i]; s_i += 1; self.signs.append(dict(kind="newspaper_stand" if kind == "newspaper_stand" else ("billboard" if kind == "billboard" else ("poster" if kind in ("poster", "screen") else "sign")), text=text, x=x, z=z))
        self._finalize()

    def _finalize(self):
        self.V = np.array([p["pts"] for p in self.polys]); self.C = self.V.mean(axis=1)

    # ---- locations
    def _floor(self, n, fa, fb, size=1.0, y=0.0):
        for i in range(-n, n):
            for j in range(-n, n): self.quad((i * size, y, j * size), ((i + 1) * size, y, j * size), ((i + 1) * size, y, (j + 1) * size), (i * size, y, (j + 1) * size), fa if (i + j) % 2 == 0 else fb, 0)

    def _walls(self, hx, hz, hy, wall, wall2):
        for (a, b, c, d) in (((-hx, 0, hz), (hx, 0, hz), (hx, 1.1, hz), (-hx, 1.1, hz)), ((hx, 0, -hz), (-hx, 0, -hz), (-hx, 1.1, -hz), (hx, 1.1, -hz)),
                             ((-hx, 0, -hz), (-hx, 0, hz), (-hx, 1.1, hz), (-hx, 1.1, -hz)), ((hx, 0, hz), (hx, 0, -hz), (hx, 1.1, -hz), (hx, 1.1, hz))):
            self.quad(a, b, c, d, wall2, 0)
        for (a, b, c, d) in (((-hx, 1.1, hz), (hx, 1.1, hz), (hx, hy, hz), (-hx, hy, hz)), ((hx, 1.1, -hz), (-hx, 1.1, -hz), (-hx, hy, -hz), (hx, hy, -hz)),
                             ((-hx, 1.1, -hz), (-hx, 1.1, hz), (-hx, hy, hz), (-hx, hy, -hz)), ((hx, 1.1, hz), (hx, 1.1, -hz), (hx, hy, -hz), (hx, hy, hz))):
            self.quad(a, b, c, d, wall, 0)
        self.quad((-hx, hy, -hz), (hx, hy, -hz), (hx, hy, hz), (-hx, hy, hz), _k(wall, 0.72), 0)                      # ceiling
        for (a, b, c, d) in (((-hx, 1.1, hz - 0.02), (hx, 1.1, hz - 0.02), (hx, 1.2, hz - 0.02), (-hx, 1.2, hz - 0.02)), ):
            self.quad(a, b, c, d, _k(wall2, 0.7), 1)                                                                  # chair rail

    def _decal_wall(self, wall, cx, cy, w, h, tex=None, col=(0, 0, 0), emis=True):
        hx, hz = self.hx, self.hz; hw, hh = w / 2, h / 2
        if wall == "back": pts = ((cx - hw, cy - hh, hz - 0.03), (cx + hw, cy - hh, hz - 0.03), (cx + hw, cy + hh, hz - 0.03), (cx - hw, cy + hh, hz - 0.03))
        elif wall == "front": pts = ((cx + hw, cy - hh, -hz + 0.03), (cx - hw, cy - hh, -hz + 0.03), (cx - hw, cy + hh, -hz + 0.03), (cx + hw, cy + hh, -hz + 0.03))
        elif wall == "left": pts = ((-hx + 0.03, cy - hh, cx - hw), (-hx + 0.03, cy - hh, cx + hw), (-hx + 0.03, cy + hh, cx + hw), (-hx + 0.03, cy + hh, cx - hw))
        else: pts = ((hx - 0.03, cy - hh, cx + hw), (hx - 0.03, cy - hh, cx - hw), (hx - 0.03, cy + hh, cx - hw), (hx - 0.03, cy + hh, cx + hw))
        self.quad(*pts, col, 1, emis=emis, tex=tex)

    def _frame_win(self, wall, cx, cy, w, h, kind):
        self._decal_wall(wall, cx, cy, w + 0.3, h + 0.3, None, _k(self.pal["wall2"], 0.55), False)
        self._decal_wall(wall, cx, cy, w, h, window_texture(self.pal, kind, self.rnd), (0, 0, 0), True)

    def _room(self):
        p = self.pal; hx = hz = 6.0; hy = 3.6; self.hx, self.hz, self.hy = hx, hz, hy; kind = "space" if self.palname == "space" else ("night" if self.palname == "night" else "day")
        self._floor(8, p["fa"], p["fb"], 0.75); self._walls(hx, hz, hy, p["wall"], p["wall2"])
        self._frame_win("back", -2.2, 2.1, 2.8, 1.8, kind); self._frame_win("back", 2.6, 2.1, 1.6, 1.8, kind); self._frame_win("left", 0.0, 2.1, 3.0, 1.8, kind)
        self._decal_wall("right", 1.5, 1.2, 1.3, 2.4, None, _k(p["wall2"], 0.45), False); self._decal_wall("right", 1.5, 1.2, 1.1, 2.2, None, _k(p["accent"], 0.7), False)
        self._decal_wall("front", -2.5, 2.0, 1.6, 1.2, text_texture("HOME", 320, 220, "paper"), (0, 0, 0), False)
        for x in (-3, 0, 3):
            for z in (-2.5, 2.0): self.quad((x - .45, hy - .02, z - .25), (x + .45, hy - .02, z - .25), (x + .45, hy - .02, z + .25), (x - .45, hy - .02, z + .25), (238, 236, 214), 1, emis=True)
        self.quad((-1.9, .02, -1.5), (1.9, .02, -1.5), (1.9, .02, 1.5), (-1.9, .02, 1.5), _k(p["accent"], 0.5), 1)    # rug
        wood = _k(p["wall2"], 0.8); self.box(0, 0, 5.2, 8, 1.0, 1.1, wood); self.box(0, 1.0, 5.2, 8.2, 0.1, 1.3, _k(wood, 1.25))
        self.box(-5.2, 0, 2.5, 1.0, 1.5, 3.0, _k(wood, 0.9)); self.box(5.3, 0, -2.0, 0.9, 1.1, 2.4, _k(wood, 0.9)); self.box(3.6, 0, 3.6, 0.9, 0.9, 0.9, _k(p["accent"], 0.9)); self.box(-3.6, 0, 3.8, 0.8, 0.7, 0.8, _k(p["accent"], 0.75))
        self.box(-4.6, 0, -4.6, 0.5, 0.5, 0.5, (96, 140, 90)); self.box(-4.6, 0.5, -4.6, 0.9, 0.9, 0.9, (70, 150, 80))

    def _control(self):
        p = self.pal; hx = hz = 6.0; hy = 3.8; self.hx, self.hz, self.hy = hx, hz, hy; dark = _k(p["wall2"], 0.6)
        self._floor(8, _k(p["wall2"], 0.85), _k(p["wall2"], 0.7), 0.75); self._walls(hx, hz, hy, _k(p["wall"], 0.75), dark)
        self._decal_wall("back", 0, 2.4, 7.5, 2.6, text_texture("MISSION STATUS", 640, 220, "cyan"), (0, 0, 0), True)
        for x in (-4.6, 4.6): self._decal_wall("back", x, 2.4, 2.0, 2.0, text_texture("ALL SYSTEMS GO" if x > 0 else "STANDBY", 300, 250, "green" if x > 0 else "cyan"), (0, 0, 0), True)
        self._decal_wall("left", 0, 2.2, 6.5, 2.2, text_texture("MAP", 600, 220, "cyan"), (0, 0, 0), True); self._decal_wall("right", 0, 2.2, 6.5, 2.2, text_texture("CREW LOG", 600, 220, "cyan"), (0, 0, 0), True)
        for row, (z, h) in enumerate(((3.2, 0.95), (4.7, 1.25))):
            for x in (-3.6, 0.0, 3.6): self.box(x, 0, z, 3.2, h, 1.1, dark); self.box(x, h, z, 3.3, 0.08, 1.2, _k(p["accent"], 0.5))
            for x in (-4.5, -2.7, -0.9, 0.9, 2.7, 4.5): self.quad((x - .6, h + .08, z - .5), (x + .6, h + .08, z - .5), (x + .6, h + .08, z - .1), (x - .6, h + .08, z - .1), _mix(p["accent"], (255, 255, 255), 0.2), 2, emis=True)
        for x in (-3.6, 0, 3.6):
            for z in (-2.0, 2.0): self.quad((x - .5, 3.76, z - .2), (x + .5, 3.76, z - .2), (x + .5, 3.76, z + .2), (x - .5, 3.76, z + .2), (130, 160, 205), 1, emis=True)

    def _outdoor(self, town):
        p = self.pal; self.ring = 8.5; rnd = self.rnd; ground = _k(p["fa"], 0.95) if town else (104, 156, 92)
        for i in range(-9, 9):
            for j in range(-9, 9): self.quad((i * 2, 0, j * 2), (i * 2 + 2, 0, j * 2), (i * 2 + 2, 0, j * 2 + 2), (i * 2, 0, j * 2 + 2), ground if (i + j) % 2 == 0 else _k(ground, 0.93), 0)
        self.quad((-18, .01, -1.6), (18, .01, -1.6), (18, .01, 1.6), (-18, .01, 1.6), (70, 70, 78) if town else (176, 150, 108), 0)
        for x in range(-17, 17, 3): self.quad((x, .02, -.08), (x + 1.4, .02, -.08), (x + 1.4, .02, .08), (x, .02, .08), (240, 230, 160), 0)
        for k in range(16):
            a = k / 16 * 2 * math.pi + rnd.uniform(-.1, .1); r = rnd.uniform(11, 15); w, d, h = rnd.uniform(3.5, 6), rnd.uniform(3.5, 6), rnd.uniform(3.5, 9) if town else rnd.uniform(2.6, 4.2)
            cx, cz = math.sin(a) * r, math.cos(a) * r; col = _mix(p["wall"], p["wall2"], rnd.random()) if not town else _mix(p["wall2"], p["wall"], rnd.random())
            self.box(cx, 0, cz, w, h, d, col)
            if town: self.box(cx, h, cz, w + .3, .4, d + .3, _k(col, .7))
            else: self.prism_roof(cx, h, cz, w, d, 1.8, _mix(p["accent"], (120, 60, 50), .5))
            fx, fz = -math.sin(a), -math.cos(a)                              # windows + door on the face looking at the centre
            nx, nz = cx + fx * (d / 2 + .02), cz + fz * (d / 2 + .02); tx, tz = -fz, fx
            for wy in np.arange(1.4, h - .6, 1.5):
                for wo in (-w / 4, w / 4): self.quad((nx + tx * (wo - .5), wy, nz + tz * (wo - .5)), (nx + tx * (wo + .5), wy, nz + tz * (wo + .5)), (nx + tx * (wo + .5), wy + .9, nz + tz * (wo + .5)), (nx + tx * (wo - .5), wy + .9, nz + tz * (wo - .5)), (255, 226, 150) if rnd.random() < .6 else _k(col, .4), 1, emis=True)
            self.quad((nx - tx * .5, 0, nz - tz * .5), (nx + tx * .5, 0, nz + tz * .5), (nx + tx * .5, 1.9, nz + tz * .5), (nx - tx * .5, 1.9, nz - tz * .5), _k(col, .4), 1)
        for k in range(10):
            a = k / 10 * 2 * math.pi + .3; r = rnd.uniform(6.2, 7.6); x, z = math.sin(a) * r, math.cos(a) * r
            if abs(z) < 2.2: z = 2.6 if z > 0 else -2.6
            self.box(x, 0, z, .25, 2.4, .25, (80, 60, 40)); self.box(x, 2.4, z, 1.5, 1.4, 1.5, (70, 140, 80) if not town else _k(p["accent"], .7))
        for k in range(8):
            a = k / 8 * 2 * math.pi; self.box(math.sin(a) * 5.4, 0, math.cos(a) * 5.4 if abs(math.cos(a) * 5.4) > 2.2 else 3.0, .12, 2.6, .12, (50, 50, 58)); self.box(math.sin(a) * 5.4, 2.6, math.cos(a) * 5.4 if abs(math.cos(a) * 5.4) > 2.2 else 3.0, .5, .4, .5, (255, 240, 170), emis_front=True)
        self._mountains()

    def _mountains(self):
        p = self.pal; col = _mix(p["fog"], p["wall2"], .25)
        for k in range(18):
            a0 = k / 18 * 2 * math.pi; a1 = (k + 1) / 18 * 2 * math.pi; am = (a0 + a1) / 2; hgt = self.rnd.uniform(7, 15); R = 46
            self.quad((math.sin(a0) * R, 0, math.cos(a0) * R), (math.sin(a1) * R, 0, math.cos(a1) * R), (math.sin(am) * R * .96, hgt, math.cos(am) * R * .96), (math.sin(am) * R * .96, hgt, math.cos(am) * R * .96), col, 0)

    def _nature(self):
        p = self.pal; self.ring = 9.0; rnd = self.rnd; sand = self.palname in ("dusk", "sunset", "mint")
        g1, g2 = ((214, 176, 112), (196, 158, 96)) if sand else ((98, 150, 84), (86, 138, 74))
        for i in range(-10, 10):
            for j in range(-10, 10): self.quad((i * 2, 0, j * 2), (i * 2 + 2, 0, j * 2), (i * 2 + 2, 0, j * 2 + 2), (i * 2, 0, j * 2 + 2), g1 if (i + j) % 2 == 0 else g2, 0)
        for k in range(22):
            a = rnd.uniform(0, 6.28); r = rnd.uniform(5, 16); x, z = math.sin(a) * r, math.cos(a) * r
            if abs(x) < 2.6 and abs(z) < 2.6: continue
            if rnd.random() < .45: self.box(x, 0, z, rnd.uniform(.8, 1.8), rnd.uniform(.6, 1.4), rnd.uniform(.8, 1.8), (136, 130, 128))
            elif sand: self.box(x, 0, z, .45, rnd.uniform(1.4, 2.6), .45, (74, 140, 84)); self.box(x + .5, 1.0, z, .6, .3, .3, (74, 140, 84))
            else: self.box(x, 0, z, .3, 2.0, .3, (92, 66, 44)); self.box(x, 2.0, z, 1.8, 1.8, 1.8, (60, 128, 72)); self.box(x, 3.6, z, 1.1, 1.1, 1.1, (74, 146, 84))
        self._mountains()


# ---------------------------------------------------------------- rendering
def basis(P, T):
    f = T - P; f = f / (np.linalg.norm(f) + 1e-9); right = np.cross([0, 1, 0], f); right = right / (np.linalg.norm(right) + 1e-9); return right, np.cross(f, right), f


def _warp(frame, tex, pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]; x0, y0, x1, y1 = int(min(xs)) - 1, int(min(ys)) - 1, int(max(xs)) + 2, int(max(ys)) + 2
    bw, bh = x1 - x0, y1 - y0
    if bw < 3 or bh < 3 or bw > 3000 or bh > 3000: return
    w, h = tex.size; src = [(0, h), (w, h), (w, 0), (0, 0)]; dst = [(p[0] - x0, p[1] - y0) for p in pts]
    A, b = [], []
    for (u, v), (x, y) in zip(src, dst): A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u); A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    try: co = np.linalg.solve(np.array(A, float), np.array(b, float))
    except Exception: return
    layer = tex.transform((bw, bh), Image.PERSPECTIVE, tuple(co), Image.BILINEAR); frame.paste(layer, (x0, y0), layer)


def draw_world(stage, W, H, P, T, roll=0.0, ss=2):
    """Returns (RGB image, projection function, focal px). Drawn at 2x and shrunk so edges are smooth. Billboards are drawn by the caller."""
    fpx = (W / 2) / math.tan(math.radians(HFOV / 2)); right, upc, f = basis(P, T); pal = stage.pal
    W0, H0, fpx0 = W, H, fpx; W, H, fpx = W * ss, H * ss, fpx * ss
    img = Image.new("RGB", (W, H)); d = ImageDraw.Draw(img)
    for y in range(0, H, 4 * ss): d.rectangle((0, y, W, y + 4 * ss), fill=_mix(pal["sky"][0], pal["sky"][1], min(1, y / (H * 0.62))))
    rel = stage.V - P; xc, yc, zc = rel @ right, rel @ upc, rel @ f; near = 0.12
    cz = (stage.C - P) @ f; fogt = np.clip((cz - 7) / 26, 0, 0.78)
    def proj(x, y, z): return (W / 2 + fpx * x / z, H / 2 - fpx * y / z)
    for layer in (0, 1, 2):
        idx = [i for i, p in enumerate(stage.polys) if p["layer"] == layer and zc[i].max() > near]
        idx.sort(key=lambda i: -cz[i])
        for i in idx:
            p = stage.polys[i]
            if p["cull"] and float(p["n"] @ (P - stage.C[i])) <= 0: continue
            pts3 = [(xc[i, k], yc[i, k], zc[i, k]) for k in range(4)]
            if min(q[2] for q in pts3) < near:                                   # near-plane clip
                out = []
                for a, b in zip(pts3, pts3[1:] + pts3[:1]):
                    ina, inb = a[2] >= near, b[2] >= near
                    if ina: out.append(a)
                    if ina != inb: t = (near - a[2]) / (b[2] - a[2]); out.append(tuple(a[j] + (b[j] - a[j]) * t for j in range(3)))
                pts3 = out
            if len(pts3) < 3: continue
            pts = [proj(*q) for q in pts3]
            if max(q[0] for q in pts) < -50 or min(q[0] for q in pts) > W + 50 or max(q[1] for q in pts) < -50 or min(q[1] for q in pts) > H + 50: continue
            if p["tex"] is not None and len(pts) == 4: _warp(img, p["tex"], pts); continue
            col = p["col"] if p["emis"] else _mix(p["col"], pal["fog"], float(fogt[i]))
            d.polygon(pts, fill=tuple(int(c) for c in col))
    img = img.reduce(ss) if ss > 1 else img
    fpx = fpx0
    return img, (lambda wp: ((lambda rel_: (rel_ @ right, rel_ @ upc, rel_ @ f))(np.array(wp, float) - P))), fpx


def _rig(cam, u, t, subj, group, hero_focus, rnd, other):
    e = anim.ease(u); az, d, h, roll = 0.0, 4.4, 1.65, 0.0; off = np.zeros(3)
    tgt = np.array(group if cam in ("static", "crane") else subj, float); tgt[1] = 1.25
    if hero_focus is not None: tgt = np.array(hero_focus, float); d, h = 3.3 - 0.5 * e, 1.5
    elif cam == "push": d = 6.0 - 2.9 * e
    elif cam == "pull": d = 3.1 + 2.9 * e
    elif cam == "static": d = 5.3
    elif cam == "closeup": d = 3.8 - 1.9 * e; tgt[1] = 1.75; h = 1.75
    elif cam == "pan_right": off[0] = -1.3 + 2.6 * e; d = 4.8
    elif cam == "pan_left": off[0] = 1.3 - 2.6 * e; d = 4.8
    elif cam == "shake": d = 4.6; off = np.array([math.sin(t * 31) * .06 + rnd.uniform(-.03, .03), math.sin(t * 43) * .05, 0])
    elif cam == "orbit": az = -0.9 + 2.9 * e; d = 3.5 - 0.5 * e; h = 1.5; tgt[1] = 1.35
    elif cam == "crane": h = 0.8 + 3.0 * e; d = 5.2
    elif cam == "punch":
        k_ = min(1.0, u * 2.4); d = 4.9 - 2.1 * (1 - (1 - k_) ** 3) + 0.25 * math.sin(k_ * math.pi) * (1 - k_); off = np.array([math.sin(t * 60) * .05 * max(0, 1 - u * 3), math.cos(t * 51) * .04 * max(0, 1 - u * 3), 0])
    elif cam == "dutch": d = 4.0; roll = 6 + 4 * math.sin(math.pi * u)
    P = tgt + np.array([d * math.sin(az), h - tgt[1], -d * math.cos(az)]) + off; T = tgt + off
    if cam == "behind" and hero_focus is None:                                   # over-the-shoulder: behind the subject, looking at the other character
        o = np.array(other if other is not None else (subj[0], 0, subj[2] - 3), float); v = np.array(subj, float) - o; v[1] = 0; v = v / (np.linalg.norm(v) + 1e-9)
        P = np.array(subj, float) + v * 2.8 + np.array([0, 1.9, 0]) + np.array([0.5, 0, 0]); T = o + np.array([0, 1.4, 0])
    return P, T, roll


def _clamp(stage, P):
    P = P.copy(); P[1] = max(0.55, P[1])
    if stage.ring: r = math.hypot(P[0], P[2]); P[0], P[2] = (P[0] * (stage.ring / r), P[2] * (stage.ring / r)) if r > stage.ring else (P[0], P[2])
    else: P[0] = max(-stage.hx + 0.8, min(stage.hx - 0.8, P[0])); P[2] = max(-stage.hz + 0.8, min(stage.hz - 0.8, P[2])); P[1] = min(P[1], stage.hy - 0.35)
    return P


def render_scene3d(stage, scene, dur, aud, words, out, idx=0, hero=None, debug=None, tail=0.3):
    W, H = anim.W, anim.H
    items = [dict(i) for i in scene.get("items", [])]; shot = scene.get("shot") if scene.get("shot") in anim.SHOTS else "normal"
    cam = scene.get("camera") if scene.get("camera") in anim.CAMERAS else "push"
    zoff = (0.0, 0.55, -0.55)
    if False:
        pass
    elif shot == "hero" and hero is not None:
        for j, it in enumerate(items): it.update(x0=(0.1, 0.9, 0.5)[j % 3], x1=(0.1, 0.9, 0.5)[j % 3], s0=it['s0'] * 0.82, s1=it['s1'] * 0.82, action=it["action"] if it["action"] not in ("walk", "run") else "idle")
    gp = scene.get("ground_prop") if isinstance(scene.get("ground_prop"), dict) else {}
    n = int(math.ceil((dur + tail) * 30)); T_ = n / 30; chunks = anim.make_chunks(words); rnd = random.Random(idx * 11 + 5); prev_y = None
    shadow = anim._shadow(); fogc = stage.pal["fog"]
    set_sprites = [(sg, anim.make_set(sg["kind"], sg["text"])) for sg in stage.signs]; curpose = [(it.get("sref") or {}).get("pose") for it in items]
    ff = subprocess.Popen(["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-i", str(aud), "-vf", "eq=contrast=1.05:saturation=1.12",
                           "-af", "apad", "-t", f"{T_:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", str(out)],
                          stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    for k in range(n):
        t = k / 30; u = t / T_; e = anim.ease(u); pos = []
        for j, it in enumerate(items):
            x = (it["x0"] + (it["x1"] - it["x0"]) * e - 0.5) * 4.2
            if shot == "hero" and hero is not None: x = (-1.05, 1.05, 0.0)[j % 3]
            pos.append(np.array([x, 0.0, zoff[j % 3]]))
        group = np.mean(pos, axis=0) if pos else np.zeros(3); subj = pos[0] if pos else group; other = pos[1] if len(pos) > 1 else None
        hero_focus = (0.0, 1.25, 0.0) if (shot == "hero" and hero is not None) else None
        P, Tg, roll = _rig(cam, u, t, subj, group, hero_focus, rnd, other); P = _clamp(stage, P)
        img, proj, fpx = draw_world(stage, W, H, P, Tg); right, upc, f = basis(P, Tg)
        def to_screen(wp):
            xc, yc, zc = proj(wp); return (W / 2 + fpx * xc / zc, H / 2 - fpx * yc / zc, zc)
        bills = []                                                            # (depth, kind, data)
        for sg, spr in set_sprites:
            sx, sy, zc = to_screen((sg["x"], 0, sg["z"]))
            if zc > 0.5: bills.append((zc, "set", (sx, sy, zc, spr)))
        if hero is not None and (hero_focus is not None or gp.get("type") == "hero"):
            wx = 0.0 if hero_focus is not None else (float(gp.get("x", 0.5)) - 0.5) * 4.2
            wy = 1.25 if hero_focus is not None else 0.0; sx, sy, zc = to_screen((wx, wy, 0.0 if hero_focus is not None else -0.4)); bills.append((zc - 0.01, "hero", (sx, sy, zc, hero_focus is not None)))
        for j, it in enumerate(items):
            sx, sy, zc = to_screen(pos[j]); bills.append((zc, "char", (j, it, sx, sy, zc)))
        rects = []
        for depth, kind, data in sorted(bills, key=lambda b: -b[0]):
            if depth <= 0.4: continue
            if kind == "set":
                sx, sy, zc, spr = data; scale = (2.2 * fpx / zc) / spr["img"].height
                w2, h2 = max(2, int(spr["img"].width * scale)), max(2, int(spr["img"].height * scale)); im2 = spr["img"].resize((w2, h2), Image.BILINEAR)
                img.paste(im2, (int(sx - spr["fx"] * scale), int(sy - spr["fy"] * scale)), im2)
            elif kind == "hero":
                sx, sy, zc, floating = data; hi = hero["img"]; hm = 1.9 if floating else 1.1; hh = max(4, int(hm * fpx / zc)); ang = math.cos(2 * math.pi * 0.3 * t) if floating else 1.0
                sq = (0.74 + 0.26 * abs(ang)) if floating else 1.0                 # a gentle turn, never edge-on; ww = max(2, int(hi.width * hh / hi.height * sq)); hs = hi.resize((ww, hh), Image.LANCZOS)
                if floating and ang < 0 and hero.get("kind") != "dynamite": hs = hs.transpose(Image.FLIP_LEFT_RIGHT)
                if floating:
                    gl = Image.new("RGBA", (int(hh * 1.6), int(hh * 1.6)), (0, 0, 0, 0)); ImageDraw.Draw(gl).ellipse((hh * .1, hh * .1, hh * 1.5, hh * 1.5), fill=(255, 226, 140, 70))
                    gl = gl.filter(ImageFilter.GaussianBlur(hh * .12)); img.paste(gl, (int(sx - hh * .8), int(sy - hh * .8)), gl); top = sy - hh / 2
                else:
                    sh = shadow.resize((max(2, int(hh * .9)), max(2, int(hh * .22)))); img.paste(sh, (int(sx - sh.width / 2), int(sy - sh.height / 2)), sh); top = sy - hh
                img.paste(hs, (int(sx - ww / 2), int(top)), hs)
                if hero.get("tip"): anim.draw_spark(img, sx - ww / 2 + hero["tip"][0] * ww, top + hero["tip"][1] * hh, max(6, hh * 0.035), rnd)
            else:
                j, it, sx, sy, zc = data; p = anim.hold(anim.pose(it["action"], t, T_), it["action"], it["prop"] if (it["prop"] != "hero" or hero) else None); p = anim.smooth(curpose[j], p, it["action"]); curpose[j] = p; s = it["s0"] + (it["s1"] - it["s0"]) * e
                ppu = MS * s * fpx / zc; Kd = min(3.6, max(2.2, ppu * 1.7)); view, flip, sq = it.get("view") or "front", False, 1.0
                if not it.get("view"):
                    fv = np.array([0.0, -1.0]); fc = it.get("face")
                    if fc == "left": fv = np.array([-1.0, 0.0])
                    elif fc == "right": fv = np.array([1.0, 0.0])
                    elif fc == "away": fv = np.array([0.0, 1.0])
                    cv = np.array([P[0] - pos[j][0], P[2] - pos[j][2]]); cv = cv / (np.linalg.norm(cv) + 1e-9)
                    ang = math.degrees(math.atan2(fv[0] * cv[1] - fv[1] * cv[0], fv @ cv)); a = abs(ang)
                    if a < 45: view, dd = "front", a
                    elif a < 135: view, dd = "side", abs(a - 90)
                    else: view, dd = "back", 180 - a
                    sq = 1 - 0.55 * (dd / 45) ** 2
                    if view == "side":
                        x2 = to_screen(pos[j] + np.array([fv[0], 0, fv[1]]) * 0.6)[0]; flip = x2 < sx
                spr = anim.draw_sprite(it["ch"], p, it["emo"], ((t + j * 1.3) % 3.2) < 0.12, it["prop"] if (it["prop"] != "hero" or hero) else None, view, Kd, hero)
                spr = anim.tint_sprite(spr, fogc, 0.07)
                if flip: spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
                fsc = ppu / Kd; w2, h2 = max(2, int(anim.SW * Kd * fsc * p["sx"] * sq)), max(2, int(anim.SH * Kd * fsc * p["sy"]))
                spr = spr.resize((w2, h2), Image.BILINEAR); fx2, fy2 = anim.FX * ppu * p["sx"] * sq, anim.FY * ppu * p["sy"]
                if p["alpha"] < 0.99: spr.putalpha(spr.split()[3].point(lambda v, al=p["alpha"]: int(v * al)))
                sx += p["dx"] * ppu; lift = -p["dy"] * ppu; shw = int(1.25 * fpx / zc * s * p["sx"] * sq * max(0.4, 1 - lift / (700 * max(.5, ppu))))
                sh = shadow.resize((max(2, shw), max(2, shw // 4))); img.paste(sh, (int(sx - sh.width / 2), int(sy - sh.height / 2 + 4)), sh)
                if abs(p["rot"]) > 0.5:
                    tmp = Image.new("RGBA", (w2 * 2, h2 * 2), (0, 0, 0, 0)); tmp.paste(spr, (int(w2 - fx2), int(h2 - fy2))); tmp = tmp.rotate(p["rot"], center=(w2, h2), resample=Image.BICUBIC)
                    img.paste(tmp, (int(sx - w2), int(sy - lift - h2)), tmp); rects.append((sx - w2, sy - lift - h2, sx + w2, sy - lift + 20))
                else:
                    x0_, y0_ = sx - fx2, sy - lift - fy2; img.paste(spr, (int(x0_), int(y0_)), spr)
                    fxl, fxr = (anim.FX - 95, anim.FX + 95) if view != "side" else (anim.FX - 75, anim.FX + 85)
                    if flip: fxl, fxr = anim.SW - fxr, anim.SW - fxl
                    rects.append((x0_ + fxl * ppu * p["sx"] * sq, y0_ + 95 * ppu * p["sy"], x0_ + fxr * ppu * p["sx"] * sq, y0_ + 445 * ppu * p["sy"]))
        if roll:
            a = math.radians(roll); c_, s_ = math.cos(a), math.sin(a); zs = c_ + (H / W) * abs(s_) + 0.02
            img = img.rotate(roll, resample=Image.BICUBIC).crop(((W - W / zs) / 2, (H - H / zs) / 2, (W + W / zs) / 2, (H + H / zs) / 2)).resize((W, H), Image.BICUBIC); nr = []
            for (x0, y0, x1, y1) in rects:
                ps = [(((x - W / 2) * c_ + (y - H / 2) * s_) * zs + W / 2, (-(x - W / 2) * s_ + (y - H / 2) * c_) * zs + H / 2) for x in (x0, x1) for y in (y0, y1)]
                nr.append((min(q[0] for q in ps) - 20, min(q[1] for q in ps) - 20, max(q[0] for q in ps) + 20, max(q[1] for q in ps) + 20))
            rects = nr
        vig = Image.radial_gradient("L").resize((W, H)).point(lambda v: int(v * 0.32)); img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, vig)
        if scene.get("impact") and k < 6: img = Image.blend(img, Image.new("RGB", (W, H), (255, 255, 255)), 0.55 * (1 - k / 6))      # impact flash on a big moment
        prev_y, box = anim.draw_caption(img, chunks, t, rects, prev_y)
        if debug is not None: debug.append((box, list(rects), cam, shot))
        ff.stdin.write(img.tobytes())
    ff.stdin.close(); ff.wait()
    for j, it in enumerate(items):
        if it.get("sref") is not None: it["sref"]["pose"] = curpose[j]      # the next scene starts from this pose: no snapping at the cut
    if ff.returncode: raise RuntimeError("ffmpeg failed while rendering the 3D scene")


def render_backdrop(stage, path, W=1280, H=720):
    """An empty 3D view for the thumbnail background."""
    img, _, _ = draw_world(stage, W, H, np.array([1.2, 1.7, -4.6]), np.array([0.6, 1.25, 0.0])); img.save(path, quality=92)
