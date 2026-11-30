"""Generated sound: a quiet mood-matched music bed + small sound effects (no downloads, no copyright)."""
import wave, random
import numpy as np

SR = 44100
# mood -> (bpm, scale, style)
MOODS = {"funny": (112, "major", "marimba"), "chaotic": (132, "major", "marimba"),
         "creepy": (76, "minor", "eerie"), "wholesome": (92, "major", "soft"), "other": (104, "major", "marimba")}
MAJOR, MINOR = [0, 2, 4, 5, 7, 9, 11], [0, 2, 3, 5, 7, 8, 10]
PROG = {"major": [0, 4, 5, 3], "minor": [0, 5, 3, 4]}


def _write(path, x):
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((x * 32767).astype("<i2").tobytes())


def _t(n): return np.arange(n) / SR


def _note(freq, dur, kind):
    n = int(SR * dur); t = _t(n)
    if kind == "marimba":      # short woody pluck
        x = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 3.99 * t) * np.exp(-t * 30) + 0.15 * np.sin(2 * np.pi * freq * 2 * t)
        e = np.exp(-t / 0.16)
    elif kind == "soft":       # warm bell-ish
        x = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(2 * np.pi * freq * 2 * t); e = np.minimum(1, t / 0.01) * np.exp(-t / 0.35)
    elif kind == "eerie":      # slow hollow tone
        x = np.sin(2 * np.pi * freq * t) + 0.4 * np.sin(2 * np.pi * freq * 1.5 * t + 0.5); e = np.minimum(1, t / 0.25) * np.exp(-t / 0.9)
    else:                      # bass
        x = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * freq * 2 * t); e = np.minimum(1, t / 0.008) * np.exp(-t / 0.28)
    return x * e


def _add(buf, x, at):
    i = int(at * SR)
    if i < 0 or i >= len(buf): return
    j = min(len(buf), i + len(x)); buf[i:j] += x[:j - i]


def music(duration, mood, path, seed=None):
    """A looping chord progression with bass, plucked arpeggio and light hats. Normalised so the video mix stays gentle."""
    rnd = random.Random(seed); bpm, scale_name, style = MOODS.get(mood, MOODS["other"])
    scale = MAJOR if scale_name == "major" else MINOR; root = rnd.choice([48, 50, 53, 55])           # C, D, F, G
    hz = lambda semis: 440.0 * 2 ** ((semis - 69) / 12)
    deg = lambda d: root + scale[d % 7] + 12 * (d // 7)
    beat = 60.0 / bpm; bar = 4 * beat; buf = np.zeros(int(SR * (duration + 2)))
    for b in range(int(duration / bar) + 2):
        d0 = PROG[scale_name][b % 4]; t0 = b * bar; chord = [deg(d0), deg(d0 + 2), deg(d0 + 4)]
        for k in (0, 2): _add(buf, _note(hz(chord[0] - 12), beat * 1.8, "bass") * 0.9, t0 + k * beat)                  # bass on beats 1 and 3
        if style == "eerie":
            _add(buf, _note(hz(chord[0]), bar * 1.1, "eerie") * 0.5, t0); _add(buf, _note(hz(chord[2] + 12), beat * 3, "eerie") * 0.18, t0 + beat * rnd.choice([1, 2, 3]))
        else:
            for k in range(8):                                                                                          # eighth-note arpeggio
                n = chord[[0, 1, 2, 1, 2, 1, 0, 1][k] if style == "marimba" else [0, 2, 1, 2, 0, 2, 1, 2][k]] + 12
                _add(buf, _note(hz(n), 0.4, style) * (0.55 if k % 2 == 0 else 0.38), t0 + k * beat / 2)
            if style == "marimba":                                                                                       # light off-beat hat
                for k in range(4):
                    nz = np.random.RandomState(b * 4 + k).randn(int(SR * 0.04)) * np.exp(-_t(int(SR * 0.04)) / 0.012) * 0.08
                    _add(buf, np.diff(nz, prepend=0), t0 + k * beat + beat / 2)
    buf = buf[:int(SR * (duration + 1))]; n = len(buf); fade = np.ones(n)
    fade[:int(SR * 0.6)] = np.linspace(0, 1, int(SR * 0.6)); fade[-int(SR * 1.6):] = np.linspace(1, 0, int(SR * 1.6))
    buf = buf * fade; buf = buf / (np.max(np.abs(buf)) + 1e-9) * 0.6; _write(path, buf)


def _sfx(kind):
    rnd = np.random.RandomState(7)
    if kind == "whoosh":
        n = int(SR * 0.42); t = _t(n); x = rnd.randn(n); y = np.zeros(n); a = 0.02
        for i in range(1, n):                                    # low-pass whose cutoff sweeps upward then down
            a_i = 0.02 + 0.28 * np.sin(np.pi * i / n); y[i] = y[i - 1] + a_i * (x[i] - y[i - 1])
        return y * np.sin(np.pi * t / t[-1]) ** 1.5 * 3.0
    if kind == "boom":
        n = int(SR * 0.9); t = _t(n); f = 75 * np.exp(-t * 2.2) + 35
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.35) + 0.25 * rnd.randn(n) * np.exp(-t / 0.05)) * 1.0
    if kind == "pop":
        n = int(SR * 0.16); t = _t(n); f = 900 * np.exp(-t * 18) + 200
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.05)
    if kind == "thud":
        n = int(SR * 0.4); t = _t(n); return np.sin(2 * np.pi * 85 * t) * np.exp(-t / 0.11) + 0.3 * rnd.randn(n) * np.exp(-t / 0.015)
    if kind == "poof":
        n = int(SR * 0.5); t = _t(n); x = rnd.randn(n); y = np.zeros(n)
        for i in range(1, n): y[i] = y[i - 1] + 0.08 * (x[i] - y[i - 1])
        return y * np.exp(-t / 0.15) * 4
    n = int(SR * 0.1); return np.zeros(n)


GAIN = {"whoosh": 0.55, "boom": 0.9, "pop": 0.6, "thud": 0.8, "poof": 0.5}


def sfx_track(events, duration, path):
    """events = [(seconds, 'whoosh'|'boom'|'pop'|'thud'|'poof')]"""
    buf = np.zeros(int(SR * (duration + 1))); cache = {}
    for at, kind in events:
        if kind not in cache:
            w = _sfx(kind); cache[kind] = w / (np.max(np.abs(w)) + 1e-9) * GAIN.get(kind, 0.5)
        _add(buf, cache[kind], at)
    _write(path, buf)
