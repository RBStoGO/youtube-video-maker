"""YouTube Video Maker engine: idea -> script -> images -> voice -> video -> upload -> text you."""
import os, sys, json, time, random, subprocess, textwrap, asyncio, pathlib, datetime, urllib.parse
import requests, edge_tts

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out"; OUT.mkdir(exist_ok=True)
STATUS = ROOT / "docs" / "status.json"
USED = ROOT / "used.json"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
VOICE = os.getenv("VOICE", "en-US-GuyNeural")

# Style lock adapted from the "What-If Animated Story Engine" prompt.
STYLE = ("Flat 2D illustrated characters with solid white circular faces, thick dark outlines, flat black oval eyes, "
         "simple eyebrows and mouths, flat solid-color hair and clothes, tiny torsos, thin black line arms and legs, NO shading on "
         "characters. Stylized 3D environment with perspective, material textures, directional light and contact shadows. "
         "Vertical 9:16 composition, no text, no captions, no watermark. Scene: ")

def jload(p, d):
    try: return json.loads(p.read_text())
    except Exception: return d

def notify(msg):
    t, c = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    print("NOTIFY:", msg)
    if t and c:
        try: requests.post(f"https://api.telegram.org/bot{t}/sendMessage", json={"chat_id": c, "text": msg}, timeout=30)
        except Exception as e: print("telegram failed", e)

def _json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[1].rsplit("```", 1)[0]
    return json.loads(text)

def llm(prompt):
    """Tries several free models in order. Model names change often: override with env vars if needed."""
    errs = []
    gkey = os.getenv("GEMINI_API_KEY")
    if gkey:
        models = [m for m in [os.getenv("GEMINI_MODEL"), "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-2.5-flash"] if m]
        for m in models:
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                    headers={"x-goog-api-key": gkey},
                    json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}, timeout=120)
                if not r.ok: raise RuntimeError(f"{r.status_code} {r.text[:150]}")
                return _json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            except Exception as e: errs.append(f"gemini/{m}: {e}")
    qkey = os.getenv("GROQ_API_KEY")
    if qkey:
        models = [m for m in [os.getenv("GROQ_MODEL"), "openai/gpt-oss-120b", "qwen/qwen3.6-27b", "openai/gpt-oss-20b"] if m]
        for m in models:
            try:
                r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": "Bearer " + qkey},
                    json={"model": m, "response_format": {"type": "json_object"},
                          "messages": [{"role": "user", "content": prompt}]}, timeout=120)
                if not r.ok: raise RuntimeError(f"{r.status_code} {r.text[:150]}")
                return _json(r.json()["choices"][0]["message"]["content"])
            except Exception as e: errs.append(f"groq/{m}: {e}")
    raise RuntimeError("No LLM worked: " + " | ".join(errs))

def write_story(used):
    return llm(f"""You write viral YouTube Shorts "What if..." animated stories (about 45 seconds, silent visuals + narrator).
Pick ONE fresh imaginative idea (strange everyday discovery, unexpected rule, unintended consequence, twist ending).
Do NOT repeat these earlier titles: {used[-30:]}
Return JSON only: {{"title": "curiosity title under 70 chars", "description": "2-3 sentence premise without spoiling the ending, invite viewers to comment, ask them to subscribe",
"hashtags": ["#Shorts","#WhatIf","#Animation"], "cast": "visual description of each character (hair silhouette, clothing colors, one unmistakable identifier) and the main location/palette",
"scenes": [6 objects, each {{"narration": "20-25 words of narrator voiceover, curiosity hook first, clear cause and effect, escalating, satisfying ending in last scene",
"image_prompt": "one concrete visual moment for this scene: character poses, expressions, props, camera framing"}}]}}""")

def get_image(prompt, path):
    """Pollinations: uses your free key if set (POLLINATIONS_API_KEY), else the throttled anonymous endpoint."""
    key = os.getenv("POLLINATIONS_API_KEY")
    q = urllib.parse.quote(prompt[:900])
    seed = random.randint(1, 10**6)
    urls = []
    if key: urls.append(f"https://gen.pollinations.ai/image/{q}?model=flux&width=1080&height=1920&nologo=true&seed={seed}&key={key}")
    urls.append(f"https://image.pollinations.ai/prompt/{q}?width=1080&height=1920&nologo=true&model=flux&seed={seed}")
    last = ""
    for i in range(4):
        for u in urls:
            try:
                r = requests.get(u, timeout=180)
                if r.ok and r.headers.get("content-type", "").startswith("image"):
                    path.write_bytes(r.content); return
                last = f"{r.status_code} {r.text[:120]}"
            except Exception as e: last = str(e)[:120]
        time.sleep(20 * (i + 1))
    raise RuntimeError("image generation failed: " + last)

def run(cmd): subprocess.run(cmd, check=True, capture_output=True)

def duration(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True, check=True).stdout.strip())

async def tts_words(text, path):
    """Saves the narration audio and returns [(start, end, word)] timings from the voice engine."""
    kw = {"rate": "+5%"}
    try: com = edge_tts.Communicate(text, VOICE, boundary="WordBoundary", **kw)
    except TypeError: com = edge_tts.Communicate(text, VOICE, **kw)
    words = []
    with open(path, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio": f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    return words

def _t(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

def make_ass(words, dur, path):
    """Animated captions: 3 words on screen, the spoken word pops in gold."""
    ass = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
           "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
           "Style: Cap,DejaVu Sans,72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,7,2,2,60,60,560,1\n\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    words = [(a, b, w.replace("{", "").replace("}", "").upper()) for a, b, w in words if w.strip()]
    chunks, cur = [], []
    for w in words:  # group up to 3 words, max ~15 characters so it always fits the screen
        if cur and (len(cur) >= 3 or sum(len(x[2]) + 1 for x in cur) + len(w[2]) > 15):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur: chunks.append(cur)
    for ci, chunk in enumerate(chunks):
        for j, (st, en, _) in enumerate(chunk):
            end = chunk[j + 1][0] if j + 1 < len(chunk) else max(en, st + 0.25)
            if ci == len(chunks) - 1 and j == len(chunk) - 1: end = max(end, dur)
            txt = " ".join(
                ("{\\c&H00D7FF&\\fscx80\\fscy80\\t(0,120,\\fscx112\\fscy112)}" + w + "{\\r}") if k == j else w
                for k, (_, _, w) in enumerate(chunk))
            ass += f"Dialogue: 0,{_t(st)},{_t(end)},Cap,,0,0,0,,{txt}\n"
    path.write_text(ass, encoding="utf-8")

def make_clip(img, aud, words, text, out):
    d = duration(aud)
    if not words:  # fallback: spread the words evenly over the audio
        ws = text.split(); tot = sum(len(w) + 2 for w in ws); t = 0.0; words = []
        for w in ws:
            span = d * (len(w) + 2) / tot; words.append((t, t + span, w)); t += span
    ap = out.with_suffix(".ass"); make_ass(words, d, ap)
    frames = int((d + 0.4) * 30)
    vf = (f"scale=1188:2112,zoompan=z='min(zoom+0.0007,1.12)':d={frames}:s=1080x1920:fps=30,"
          f"ass={ap}:fontsdir=/usr/share/fonts/truetype/dejavu")
    run(["ffmpeg", "-y", "-i", str(img), "-i", str(aud), "-vf", vf, "-af", "apad", "-t", f"{d+0.4:.2f}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-ar", "44100", str(out)])

def creds():
    from google.oauth2.credentials import Credentials
    return Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])

def upload(path, story):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=creds())
    privacy = os.getenv("PRIVACY", "private")
    desc = story["description"] + "\n\n" + "An AI-assisted fictional animation created for entertainment.\n" + " ".join(story["hashtags"][:3])
    body = {"snippet": {"title": story["title"][:95], "description": desc, "tags": [h.strip("#") for h in story["hashtags"]], "categoryId": "24"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True))
    resp = None
    while resp is None: _, resp = req.next_chunk()
    return resp["id"], privacy

def make():
    used = jload(USED, [])
    story = write_story(used)
    cast = story["cast"]; scenes = story["scenes"]
    clips = []
    for i, sc in enumerate(scenes):
        img, aud, clip = OUT / f"s{i}.jpg", OUT / f"s{i}.mp3", OUT / f"s{i}.mp4"
        get_image(STYLE + f"{sc['image_prompt']}. Cast and setting (keep identical): {cast}", img)
        words = asyncio.run(tts_words(sc["narration"], aud))
        make_clip(img, aud, words, sc["narration"], clip); clips.append(clip)
        time.sleep(16)  # stay under the image service's rate limit
    lst = OUT / "list.txt"; lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    final = OUT / "final.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(final)])
    vid, privacy = upload(final, story) if os.getenv("YT_REFRESH_TOKEN") else (None, "not uploaded")
    used.append(story["title"]); USED.write_text(json.dumps(used))
    return {"title": story["title"], "url": f"https://youtube.com/shorts/{vid}" if vid else "", "privacy": privacy,
            "date": datetime.date.today().isoformat(), "id": vid}

def checkup(st):
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=creds())
    ids = [v["id"] for v in st["videos"][-10:] if v.get("id")]
    ch = yt.channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    lines = [f"Channel: {ch.get('subscriberCount','?')} subs, {ch.get('viewCount','?')} views"]
    if ids:
        for it in yt.videos().list(part="statistics", id=",".join(ids)).execute()["items"]:
            for v in st["videos"]:
                if v.get("id") == it["id"]: v["views"] = int(it["statistics"].get("viewCount", 0)); lines.append(f"{v['title'][:40]}: {v['views']} views")
    return "\n".join(lines)

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "make"
    st = jload(STATUS, {"runs": [], "videos": []}); now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    try:
        if mode == "checkup": msg = checkup(st); notify("📊 Check-up\n" + msg)
        else:
            v = make(); st["videos"].append(v); msg = f"{v['title']} ({v['privacy']})"
            notify(f"✅ Video done: {v['title']}\n{v['url']}\nPrivacy: {v['privacy']}")
        st["runs"].append({"mode": mode, "ok": True, "time": now, "msg": msg})
    except Exception as e:
        st["runs"].append({"mode": mode, "ok": False, "time": now, "msg": str(e)[:300]})
        notify(f"❌ {mode} failed: {str(e)[:300]}")
    st["runs"] = st["runs"][-50:]; st["updated"] = now
    STATUS.write_text(json.dumps(st, indent=1))

if __name__ == "__main__": main()
