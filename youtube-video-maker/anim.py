"""Draws and animates simple 2D bean characters (Rick's Clips style) over a painted background, frame by frame."""
import math, random, subprocess
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920            # output size
CW, CH = 1350, 2400          # working canvas (25% larger so camera zooms stay sharp)
GROUND = 0.80                # floor line as a fraction of canvas height
R, K = 1.8, 3.0              # design units -> canvas pixels, and supersampling for smooth edges
SW, SH, FX, FY = 560, 660, 280, 620   # sprite canvas (design units) and feet anchor
INK = (22, 22, 28, 255)

ACTIONS = ["idle", "walk", "run", "jump", "cheer", "shake", "point", "wave", "fall", "spin", "vanish", "shock"]
EMOTIONS = ["neutral", "happy", "sad", "angry", "shocked", "scared", "smug", "confused"]
HATS = ["none", "cap", "tophat", "beanie", "crown", "headband"]
CAMERAS = ["push", "pull", "pan_left", "pan_right", "shake", "static"]
PROPS = ["cup", "box", "ball", "phone", "button"]
COLORS = {"white": "#ffffff", "red": "#e63946", "blue": "#3a86ff", "green": "#2fbf71", "yellow": "#ffd43b", "orange": "#ff922b",
          "purple": "#9b5de5", "pink": "#ff8fab", "black": "#2b2b2b", "gray": "#adb5bd", "brown": "#a47148", "teal": "#2ec4b6"}
DEFAULT_EMO = {"shake": "scared", "cheer": "happy", "shock": "shocked", "fall": "shocked", "vanish": "scared", "wave": "happy"}
# emotion -> (left brow, right brow, mouth); brow = (lift, inner_dy, outer_dy), negative dy = up
EMO = {"neutral": ((0, 0, 0), (0, 0, 0), "flat"), "happy": ((6, -3, 0), (6, -3, 0), "smile"),
       "sad": ((4, -11, 4), (4, -11, 4), "frown"), "angry": ((0, 11, -2), (0, 11, -2), "flat"),
       "shocked": ((20, 0, 0), (20, 0, 0), "open"), "scared": ((15, -11, 0), (15, -11, 0), "worry"),
       "smug": ((0, 5, 0), (15, -2, -4), "smirk"), "confused": ((13, -6, 0), (0, 6, 0), "wavy")}


def col(c, default="#ffffff"):
    c = COLORS.get(str(c).lower(), c) if c else default
    try:
        c = str(c).lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    except Exception:
        return col(default)


def ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


class Pen:
    """Draws in design units on a supersampled canvas."""
    def __init__(self, img): self.d = ImageDraw.Draw(img)
    def line(self, pts, w, fill=INK):
        p = [(x * K, y * K) for x, y in pts]
        self.d.line(p, fill=fill, width=max(1, int(w * K)), joint="curve")
        r = w * K / 2
        for x, y in (p[0], p[-1]): self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)
    def ell(self, cx, cy, rx, ry, fill=None, outline=None, w=0):
        self.d.ellipse(((cx - rx) * K, (cy - ry) * K, (cx + rx) * K, (cy + ry) * K), fill=fill, outline=outline, width=int(w * K))
    def rrect(self, x0, y0, x1, y1, r, fill=None, outline=None, w=0):
        self.d.rounded_rectangle((x0 * K, y0 * K, x1 * K, y1 * K), radius=r * K, fill=fill, outline=outline, width=int(w * K))
    def poly(self, pts, fill=None, outline=INK, w=6):
        p = [(x * K, y * K) for x, y in pts]
        self.d.polygon(p, fill=fill)
        if outline: self.d.line(p + [p[0]], fill=outline, width=int(w * K), joint="curve")
    def arc(self, box, a0, a1, w=6):
        x0, y0, x1, y1 = box
        self.d.arc((x0 * K, y0 * K, x1 * K, y1 * K), a0, a1, fill=INK, width=int(w * K))
    def pie(self, box, a0, a1, fill, outline=INK, w=6):
        x0, y0, x1, y1 = box
        self.d.pieslice((x0 * K, y0 * K, x1 * K, y1 * K), a0, a1, fill=fill, outline=outline, width=int(w * K))


def draw_prop(pen, kind, x, y, s=1.0):
    """Simple flat props. (x, y) is the centre."""
    if kind == "cup":
        pen.arc((x + 18 * s, y - 14 * s, x + 46 * s, y + 18 * s), 270, 90, 6 * s)
        pen.poly([(x - 26 * s, y - 28 * s), (x + 26 * s, y - 28 * s), (x + 20 * s, y + 28 * s), (x - 20 * s, y + 28 * s)], (245, 245, 240, 255), w=6 * s)
        pen.line([(x - 22 * s, y - 14 * s), (x + 22 * s, y - 14 * s)], 4 * s, (200, 70, 70, 255))
    elif kind == "box":
        pen.rrect(x - 32 * s, y - 32 * s, x + 32 * s, y + 32 * s, 4 * s, (190, 140, 85, 255), INK, 6 * s)
        pen.line([(x, y - 32 * s), (x, y + 32 * s)], 8 * s, (225, 195, 140, 255))
    elif kind == "ball":
        pen.ell(x, y, 30 * s, 30 * s, (230, 70, 70, 255), INK, 6 * s)
        pen.arc((x - 20 * s, y - 20 * s, x + 20 * s, y + 20 * s), 200, 290, 5 * s)
    elif kind == "phone":
        pen.rrect(x - 20 * s, y - 34 * s, x + 20 * s, y + 34 * s, 7 * s, (45, 45, 55, 255), INK, 5 * s)
        pen.rrect(x - 14 * s, y - 27 * s, x + 14 * s, y + 24 * s, 3 * s, (120, 200, 255, 255))
    elif kind == "button":
        pen.rrect(x - 42 * s, y - 4 * s, x + 42 * s, y + 38 * s, 8 * s, (150, 150, 160, 255), INK, 6 * s)
        pen.ell(x, y - 8 * s, 34 * s, 16 * s, (225, 40, 40, 255), INK, 6 * s)


def arm_pts(sx, sy, side, a, b, ul=66, fl=60):
    """side=-1 left, +1 right. a = upper-arm angle from straight down (90 = horizontal, 180 = up), b = extra elbow bend."""
    ra, rb = math.radians(a), math.radians(a + b)
    e = (sx + side * math.sin(ra) * ul, sy + math.cos(ra) * ul)
    h = (e[0] + side * math.sin(rb) * fl, e[1] + math.cos(rb) * fl)
    return (sx, sy), e, h


def draw_sprite(ch, p, emo, blink, prop=None):
    img = Image.new("RGBA", (int(SW * K), int(SH * K)), (0, 0, 0, 0))
    pen = Pen(img)
    cx = FX; body_c = col(ch.get("color"), "#ffffff"); acc = col(ch.get("accent"), "#e63946")
    hip_y, foot_y = 470, FY - 14
    # legs
    for side, (ox, lift) in ((-1, p["fl"]), (1, p["fr"])):
        hx = cx + side * 38
        pen.line([(hx, hip_y), (hx + ox, foot_y - lift)], 9)
        pen.ell(hx + ox + side * 6, foot_y - lift + 6, 17, 9, INK, None)
    # body (bean / capsule)
    pen.rrect(cx - 86, 222, cx + 86, 478, 82, body_c, INK, 8)
    # face
    ey = 318
    lb, rb, mouth = EMO.get(emo, EMO["neutral"])
    big = emo in ("shocked", "scared")
    for side in (-1, 1):
        ex = cx + side * 34
        if blink and not big: pen.line([(ex - 10, ey), (ex + 10, ey)], 5)
        elif big:
            pen.ell(ex, ey, 19, 19, (255, 255, 255, 255), INK, 5); pen.ell(ex + (0 if emo == "scared" else 0), ey + 1, 6 if emo == "scared" else 8, 6 if emo == "scared" else 8, INK)
        elif emo == "happy": pen.arc((ex - 12, ey - 10, ex + 12, ey + 14), 200, 340, 6)
        elif emo == "smug": pen.ell(ex, ey + 2, 10, 6, INK)
        else: pen.ell(ex, ey, 9, 11, INK)
    for side, (lift, inner, outer) in ((-1, lb), (1, rb)):
        by = ey - 34 - lift
        xo, xi = cx + side * 58, cx + side * 14
        pen.line([(xo, by + outer), (xi, by + inner)], 7)
    if ch.get("glasses"):
        for side in (-1, 1): pen.ell(cx + side * 34, ey, 27, 27, None, INK, 5)
        pen.line([(cx - 7, ey), (cx + 7, ey)], 5)
    my = 388
    if mouth == "flat": pen.line([(cx - 15, my), (cx + 15, my)], 6)
    elif mouth == "smile": pen.arc((cx - 28, my - 24, cx + 28, my + 14), 20, 160, 6)
    elif mouth == "frown": pen.arc((cx - 24, my, cx + 24, my + 36), 200, 340, 6)
    elif mouth == "open": pen.ell(cx, my + 4, 15, 22, INK)
    elif mouth == "worry": pen.line([(cx - 20, my + 6), (cx - 10, my), (cx, my + 6), (cx + 10, my), (cx + 20, my + 6)], 5)
    elif mouth == "smirk": pen.line([(cx - 14, my + 4), (cx + 12, my + 4), (cx + 24, my - 6)], 6)
    elif mouth == "wavy": pen.line([(cx - 20, my + 2), (cx - 7, my - 5), (cx + 7, my + 7), (cx + 20, my)], 5)
    # hat
    hat = ch.get("hat", "none")
    if hat == "cap":
        pen.pie((cx - 80, 150, cx + 80, 300), 180, 360, acc, INK, 7); pen.rrect(cx - 6, 216, cx + 104, 234, 8, acc, INK, 7)
    elif hat == "tophat":
        pen.rrect(cx - 52, 112, cx + 52, 226, 6, acc, INK, 7); pen.rrect(cx - 80, 214, cx + 80, 234, 8, acc, INK, 7)
    elif hat == "beanie":
        pen.pie((cx - 88, 146, cx + 88, 306), 180, 360, acc, INK, 7); pen.ell(cx, 140, 20, 20, (250, 250, 250, 255), INK, 6)
        pen.rrect(cx - 88, 218, cx + 88, 238, 8, (250, 250, 250, 255), INK, 6)
    elif hat == "crown":
        pen.poly([(cx - 58, 226), (cx - 58, 160), (cx - 29, 194), (cx, 150), (cx + 29, 194), (cx + 58, 160), (cx + 58, 226)], (255, 205, 50, 255), INK, 7)
    elif hat == "headband":
        pen.rrect(cx - 86, 238, cx + 86, 262, 6, acc, INK, 6)
    # arms (front)
    hand_r = None
    for side, a, b in ((-1, p["aL"], p["bL"]), (1, p["aR"], p["bR"])):
        s0, e, h = arm_pts(cx + side * 84, 362, side, a, b)
        pen.line([s0, e, h], 8)
        pen.ell(h[0], h[1], 11, 11, body_c, INK, 5)
        if side == 1: hand_r = h
    if prop and hand_r: draw_prop(pen, prop, hand_r[0] + 4, hand_r[1] - 18, 0.8)
    return img


def pose(action, t, T):
    p = dict(dy=0.0, dx=0.0, rot=0.0, sx=1.0, sy=1.0, alpha=1.0, aL=12.0, bL=8.0, aR=12.0, bR=8.0, fl=(0, 0), fr=(0, 0))
    if action in ("walk", "run"):
        f, amp, lift, swing = (1.9, 26, 16, 38) if action == "walk" else (3.0, 40, 30, 58)
        w = 2 * math.pi * f * t
        p["fl"] = (math.sin(w) * amp, max(0, math.cos(w)) * lift); p["fr"] = (-math.sin(w) * amp, max(0, -math.cos(w)) * lift)
        p["aL"] = 16 + swing * math.sin(w); p["aR"] = 16 - swing * math.sin(w)
        p["dy"] = -abs(math.sin(w)) * (8 if action == "walk" else 18)
    elif action in ("jump", "cheer"):
        hh, fq = (190, 0.9) if action == "jump" else (120, 1.5)
        u = (t * fq) % 1.0; h = math.sin(math.pi * u)
        p["dy"] = -hh * h; p["aL"] = p["aR"] = (150 if action == "jump" else 165) * min(1, h * 3 + (0.5 if action == "cheer" else 0))
        p["sy"] = 1 + 0.07 * h; p["sx"] = 1 - 0.04 * h
        if u < 0.1 or u > 0.92: p["sy"] = 0.9; p["sx"] = 1.08
    elif action == "shake":
        p["dx"] = math.sin(t * 55) * 7; p["aL"] = p["aR"] = 62; p["bL"] = p["bR"] = 105
        p["fl"] = (6 * math.sin(t * 40), 0); p["fr"] = (-6 * math.sin(t * 40), 0)
    elif action == "point":
        p["aR"] = 92; p["bR"] = 0; p["aL"] = 10; p["dy"] = -3 * abs(math.sin(t * 3))
    elif action == "wave":
        p["aR"] = 150; p["bR"] = 38 * math.sin(2 * math.pi * 2.2 * t); p["dy"] = -3 * abs(math.sin(t * 4))
    elif action == "fall":
        u = min(1.0, t / 0.45); p["rot"] = -88 * u * u; p["dx"] = -190 * u * u; p["aL"] = p["aR"] = (110 + 40 * math.sin(t * 22)) * (1 - u) + 40 * u
    elif action == "spin":
        p["sx"] = max(0.14, abs(math.cos(2 * math.pi * 1.2 * t))); p["dy"] = -26 * abs(math.sin(2 * math.pi * 1.2 * t))
    elif action == "vanish":
        u = min(1.0, t / (T * 0.7)); p["alpha"] = 1 - u; p["sy"] = 1 - 0.3 * u; p["dx"] = math.sin(t * 40) * 5 * u
        p["aL"] = p["aR"] = 70
    elif action == "shock":
        p["dy"] = -70 * math.sin(math.pi * t / 0.3) if t < 0.3 else 0.0
        p["aL"] = p["aR"] = 135 if t < 1.2 else 70
        p["dx"] = math.sin(t * 45) * 3 if t >= 0.3 else 0.0
    else:  # idle
        p["dy"] = -5 * abs(math.sin(math.pi * 0.9 * t)); p["aL"] = 12 + 4 * math.sin(t * 4); p["aR"] = 12 - 4 * math.sin(t * 4)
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
        items.append(dict(ch=chars[cid], action=action, emo=emo, x0=x0, x1=x1, s0=st["s"], s1=s1, prop=prop))
        state[cid] = {"x": x1, "s": s1}
    return items


def detect_ground(bg):
    """Finds the floor line in a painted background (the strongest horizontal brightness change in the lower part)."""
    rows = bg.convert("L").resize((1, 192), Image.BOX).tobytes()
    best, bi = 0.0, None
    for i in range(int(0.58 * 192), int(0.88 * 192)):
        g = abs(sum(rows[i + 1:i + 4]) / 3 - sum(rows[i - 3:i]) / 3)
        if g > best: best, bi = g, i
    if bi is None or best < 9: return GROUND
    return max(0.66, min(0.86, bi / 192 + 0.06))   # feet a little below the edge = standing on the floor


def tint_sprite(spr, color, k=0.10):
    """Mixes a little of the scene's colour into the flat character so it sits in the world."""
    a = spr.split()[3]
    out = Image.blend(spr.convert("RGB"), Image.new("RGB", spr.size, color), k); out.putalpha(a)
    return out


def _shadow():
    im = Image.new("RGBA", (400, 100), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((40, 25, 360, 75), fill=(0, 0, 0, 120))
    return im.filter(ImageFilter.GaussianBlur(12))


def render_scene(bg_path, scene, dur, aud, ass_path, out, idx=0):
    bg = Image.open(bg_path).convert("RGB").resize((CW, CH), Image.LANCZOS)
    items = scene.get("items", [])
    ground = detect_ground(bg)
    depth = 0.8 + 0.2 * (ground - 0.66) / 0.20   # farther back = a bit smaller
    tint = bg.crop((0, int(ground * CH) - 40, CW, int(ground * CH) + 120)).resize((1, 1), Image.BOX).getpixel((0, 0))
    gp = scene.get("ground_prop") or {}
    if gp.get("type") in PROPS:
        gi = Image.new("RGBA", (int(260 * K), int(220 * K)), (0, 0, 0, 0)); draw_prop(Pen(gi), gp["type"], 130, 110, 1.4)
        gi = gi.resize((int(260 * R * 1.0 * 1.3), int(220 * R * 1.3)), Image.LANCZOS)
        try: gx = float(gp.get("x", 0.5))
        except Exception: gx = 0.5
        bg.paste(gi, (int(gx * CW - gi.width / 2), int(ground * CH - gi.height * 0.55)), gi)
    shadow = _shadow()
    n = int((dur + 0.3) * 30); T = n / 30
    cam = scene.get("camera") if scene.get("camera") in CAMERAS else "push"
    focus = sum((i["x0"] + i["x1"]) / 2 for i in items) / len(items) * CW if items else CW / 2
    rnd = random.Random(idx * 7 + 3)
    vf = f"eq=contrast=1.05:saturation=1.15,ass={ass_path}:fontsdir=/usr/share/fonts/truetype/dejavu"
    ff = subprocess.Popen(["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-i", str(aud),
                           "-vf", vf, "-af", "apad", "-t", f"{T:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", str(out)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    for k in range(n):
        t = k / 30; u = t / T
        frame = bg.copy()
        for j, it in enumerate(items):
            p = pose(it["action"], t, T)
            e = ease(u)
            s = (it["s0"] + (it["s1"] - it["s0"]) * e) * depth
            X = (it["x0"] + (it["x1"] - it["x0"]) * e) * CW + p["dx"] * R * s
            Y = ground * CH
            blink = ((t + j * 1.3) % 3.2) < 0.12
            spr = draw_sprite(it["ch"], p, it["emo"], blink, it["prop"])
            f = R * s / K
            w2, h2 = max(2, int(SW * K * f * p["sx"])), max(2, int(SH * K * f * p["sy"]))
            spr = tint_sprite(spr.resize((w2, h2), Image.BILINEAR), tint)
            fx2, fy2 = FX * R * s * p["sx"], FY * R * s * p["sy"]
            if p["alpha"] < 0.99:
                a = spr.split()[3].point(lambda v, al=p["alpha"]: int(v * al)); spr.putalpha(a)
            lift = -p["dy"] * R * s
            sh_w = int(420 * s * p["sx"] * max(0.4, 1 - lift / 600)); sh = shadow.resize((max(2, sh_w), max(2, int(sh_w / 4))))
            frame.paste(sh, (int(X - sh.width / 2), int(Y - sh.height / 2 + 6)), sh)
            if abs(p["rot"]) > 0.5:
                tmp = Image.new("RGBA", (w2 * 2, h2 * 2), (0, 0, 0, 0)); tmp.paste(spr, (int(w2 - fx2), int(h2 - fy2)))
                tmp = tmp.rotate(p["rot"], center=(w2, h2), resample=Image.BICUBIC)
                frame.paste(tmp, (int(X - w2), int(Y - lift - h2)), tmp)
            else:
                frame.paste(spr, (int(X - fx2), int(Y - lift - fy2)), spr)
        z, cx, cy = 1.0, CW / 2, CH * 0.52
        if cam == "push": z = 1.0 + 0.2 * ease(u); cx += (focus - CW / 2) * 0.6 * ease(u)
        elif cam == "pull": z = 1.2 - 0.2 * ease(u); cx += (focus - CW / 2) * 0.6 * (1 - ease(u))
        elif cam == "pan_right": z = 1.14; cx += -70 + 140 * ease(u)
        elif cam == "pan_left": z = 1.14; cx += 70 - 140 * ease(u)
        elif cam == "shake": z = 1.1; cx += math.sin(t * 47) * 10 + rnd.uniform(-4, 4); cy += math.cos(t * 53) * 10 + rnd.uniform(-4, 4)
        else: z = 1.04
        cw, chh = CW / z, CH / z
        cx = max(cw / 2, min(CW - cw / 2, cx)); cy = max(chh / 2, min(CH - chh / 2, cy))
        im = frame.resize((W, H), Image.BICUBIC, box=(cx - cw / 2, cy - chh / 2, cx + cw / 2, cy + chh / 2))
        ff.stdin.write(im.tobytes())
    ff.stdin.close(); ff.wait()
    if ff.returncode: raise RuntimeError("ffmpeg failed while rendering the animation")
