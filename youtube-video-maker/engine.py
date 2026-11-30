"""YouTube Video Maker engine: idea -> script -> images -> voice -> video -> upload -> text you."""
import traceback, zoneinfo, os, sys, json, time, random, subprocess, textwrap, asyncio, pathlib, datetime, urllib.parse
import requests, edge_tts
import anim

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out"; OUT.mkdir(exist_ok=True)
STATUS = ROOT / "docs" / "status.json"
USED = ROOT / "used.json"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
# A different narrator each video (set the VOICE variable to lock one voice).
VOICES = ["en-US-AndrewNeural", "en-US-BrianNeural", "en-US-ChristopherNeural", "en-US-EricNeural", "en-US-GuyNeural",
          "en-US-RogerNeural", "en-US-SteffanNeural", "en-GB-RyanNeural", "en-AU-WilliamNeural",
          "en-US-AriaNeural", "en-US-JennyNeural", "en-US-MichelleNeural", "en-GB-SoniaNeural"]
FALLBACK_VOICE = "en-US-GuyNeural"

def pick_voice(st):
    v = os.getenv("VOICE")
    if v: return v
    last = st.get("last_voice")
    return random.choice([x for x in VOICES if x != last] or VOICES)

# Backgrounds are painted by AI; the characters are drawn and animated by anim.py.
STYLE = ("Vertical 9:16. Detailed, rich, atmospheric 2D painted illustration of an EMPTY location: strong lighting, depth, shadows, "
         "color grading. Eye-level camera, wide open flat floor area across the lower third of the frame. "
         "No people, no characters, no creatures, no text, no watermark, no logos.")
def env_int(name, default):
    try: return int(os.getenv(name) or default)
    except ValueError: return default
SCENES = env_int("SCENES", 12)   # ~3 seconds each = fast cuts
NICHE_QUERIES = ["what if animation story", "2D animated what if shorts", "animated storytime funny shorts",
                 "what if every animation", "stickman animation story"]

def jload(p, d):
    try: return json.loads(p.read_text())
    except Exception: return d

def notify(msg):
    t, c = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    print("NOTIFY:", msg)
    if t and c:
        try: requests.post(f"https://api.telegram.org/bot{t}/sendMessage", json={"chat_id": c, "text": msg}, timeout=30)
        except Exception as e: print("telegram failed", e)

# ---- YouTube quota tracker. The API cannot report remaining quota, so we count what we spend (resets midnight Pacific) ----
QUOTA = {"date": "", "used": 0}
PER_VIDEO = 1800   # upload 1600 + search 100 + thumbnail 50 + comment 50 + small lookups

def _pt(): return datetime.datetime.now(zoneinfo.ZoneInfo("America/Los_Angeles"))
def quota_load(st):
    today = _pt().strftime("%Y-%m-%d"); q = st.get("quota", {})
    QUOTA.update(q if q.get("date") == today else {"date": today, "used": 0})
def spend(n): QUOTA["used"] += n
def quota_limit(): return int(os.getenv("QUOTA_LIMIT") or 0) or 10000   # 0 = default 10,000
def quota_left(): return max(0, quota_limit() - QUOTA["used"])
def quota_line():
    lim = quota_limit(); left = quota_left(); pt = _pt()
    nxt = (pt + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    mins = int((nxt - pt).total_seconds() // 60)
    local = nxt.astimezone(zoneinfo.ZoneInfo(os.getenv("TZ_NAME") or "America/New_York")).strftime("%-I:%M %p")
    return (f"📈 YouTube quota today: about {QUOTA['used']:,} of {lim:,} used.\n"
            f"You can post about {left // PER_VIDEO} more video(s) today. Resets in {mins // 60}h {mins % 60}m ({local} {os.getenv('TZ_LABEL') or 'ET'}).")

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

def write_story(used, insights):
    return llm(f"""You write viral YouTube Shorts "What if..." animated stories in the fast-paced style of channels like Rick's Clips:
minimalist 2D bean characters acting out the story in rich painted worlds while a narrator tells it, with a cut every ~3 seconds.
Characters are animated by a code engine from the vocabulary below. Backgrounds are painted EMPTY by an AI.
CREATOR PLAYBOOK (follow it):
1. HOOK: scene 1 narration is a gripping hook of 6-9 words that lands in the first 1-3 seconds, with a striking visual.
2. FAST PACING: exactly {SCENES} scenes, each ONE quick beat of about 3 seconds. Change the camera every scene.
3. Each scene's narration is 8-10 words: clear cause and effect, escalating stakes, a surprising twist, a satisfying ending in the last scene.
4. TALK TO THE AUDIENCE: the last scene leaves a dilemma or question that makes viewers comment.
5. TITLE: curiosity-driven, under 60 characters, honest (no false claims).
6. Fresh premise: strange everyday discovery, unexpected rule, unintended consequences, visual twist. Do NOT repeat these titles: {used[-30:]}
7. STUDY WHAT WORKS: learn the PATTERNS (topic type, hook style, title wording, pacing) from the data below but make something ORIGINAL. Never copy a story or lines.
WHAT IS WORKING RIGHT NOW:
{insights or "No data yet - rely on the playbook."}
ANIMATION VOCABULARY (use only these words):
- action: {anim.ACTIONS}  (walk/run move the character from x to x_to; shake = trembling with fear; shock = jumps back; fall = falls over; vanish = fades away; point = points right; cheer/jump = jumping)
- emotion (face): {anim.EMOTIONS}
- camera: {anim.CAMERAS}
- hat: {anim.HATS}; props: {anim.PROPS} (a character can hold one cup/box/ball/phone; "ground_prop" places a box/ball/button/cup/phone on the floor)
RULES: 1-3 characters, each with a different body colour (hex) and hat so they are easy to tell apart. x is horizontal position 0.15-0.85 (0 = left edge).
Positions and sizes carry over between scenes automatically; use scale_to (1.0 = normal, 0.5 = half size, 1.4 = giant) to shrink or grow a character and it stays that size.
bg_prompt describes ONLY the empty environment (no characters) with open floor space; keep one consistent location or move logically.
Return JSON only: {{"title": "...", "description": "2-3 sentence premise without spoiling the ending, ask viewers to comment their answer and subscribe",
"hashtags": ["#Shorts","#WhatIf","#Animation"], "comment_question": "one short question as the first comment",
"setting": "main location, colour palette and lighting",
"characters": [{{"id": "leo", "color": "#ffffff", "accent": "#e63946", "hat": "cap", "glasses": false}}],
"scenes": [{SCENES} objects like {{"narration": "8-10 words", "bg_prompt": "empty environment, lighting, mood", "camera": "push",
"ground_prop": null, "chars": [{{"id": "leo", "x": 0.3, "x_to": 0.6, "scale_to": 1.0, "action": "walk", "emotion": "happy", "prop": null}}]}}]}}""")

# ---------- research: learn from what works ----------
def own_stats(yt, st):
    ids = [v["id"] for v in st.get("videos", [])[-15:] if v.get("id")]
    if not ids: return
    spend(1)
    for it in yt.videos().list(part="statistics", id=",".join(ids)).execute().get("items", []):
        for v in st["videos"]:
            if v.get("id") == it["id"]: v["views"] = int(it["statistics"].get("viewCount", 0))

def analyze_video(vid):
    """Best effort: Gemini watches a top video and explains why it works. Skipped quietly if unavailable."""
    key = os.getenv("GEMINI_API_KEY")
    if not key: return ""
    prompt = ("Watch this short video. In under 110 words describe: the first-3-seconds hook, pacing (seconds per cut), visual style, "
              "story structure, the twist or ending, and why it keeps viewers watching.")
    for m in [os.getenv("GEMINI_MODEL"), "gemini-3.5-flash", "gemini-flash-latest"]:
        if not m: continue
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                headers={"x-goog-api-key": key}, timeout=180,
                json={"contents": [{"parts": [{"file_data": {"file_uri": f"https://www.youtube.com/watch?v={vid}"}}, {"text": prompt}]}]})
            if r.ok: return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            print("video analysis", m, r.status_code)
        except Exception as e: print("video analysis failed", e)
    return ""

def research(st):
    """Collects what is working: our own best/worst videos + top recent Shorts in the niche (and Gemini's read of the top one)."""
    notes = []
    if not os.getenv("YT_REFRESH_TOKEN"): return ""
    try:
        from googleapiclient.discovery import build
        yt = build("youtube", "v3", credentials=creds())
        try: own_stats(yt, st)
        except Exception as e: print("own stats failed", e)
        own = sorted([v for v in st.get("videos", []) if v.get("views") is not None], key=lambda v: v["views"], reverse=True)
        if len(own) >= 3:
            notes.append("OUR best videos (repeat what they do): " + "; ".join(f'"{v["title"]}" ({v["views"]} views)' for v in own[:3]))
            notes.append("OUR weakest videos (avoid): " + "; ".join(f'"{v["title"]}" ({v["views"]} views)' for v in own[-2:]))
        q = random.choice(NICHE_QUERIES)
        after = (datetime.datetime.utcnow() - datetime.timedelta(days=14)).strftime("%Y-%m-%dT00:00:00Z")
        res = yt.search().list(part="id", q=q, type="video", videoDuration="short", order="viewCount",
                               publishedAfter=after, maxResults=10, relevanceLanguage="en").execute()
        spend(100)
        ids = [i["id"]["videoId"] for i in res.get("items", [])]
        if ids:
            spend(1)
            vids = yt.videos().list(part="snippet,statistics", id=",".join(ids)).execute()["items"]
            vids.sort(key=lambda v: int(v["statistics"].get("viewCount", 0)), reverse=True)
            notes.append(f'Top recent Shorts for "{q}": ' + "; ".join(
                f'"{v["snippet"]["title"][:70]}" ({v["statistics"].get("viewCount", 0)} views)' for v in vids[:6]))
            a = analyze_video(vids[0]["id"])
            if a: notes.append("Analysis of the #1 video: " + a)
    except Exception as e:
        print("research failed (continuing without it):", e)
    return "\n".join(notes)[:3500]

def clean_story(story):
    """Free AIs sometimes return the wrong shape (a character as plain text, a prop as a string...). Repair it so the animation never crashes."""
    if isinstance(story, list): story = next((x for x in story if isinstance(x, dict)), {})
    story = dict(story) if isinstance(story, dict) else {}
    def as_dict(x, key):
        if isinstance(x, dict): d = dict(x)
        elif isinstance(x, str) and x.strip(): d = {key: x.strip()}
        else: return None
        if d.get("id") is not None: d["id"] = str(d["id"])
        return d
    raw = story.get("characters")
    if isinstance(raw, dict): raw = [dict(v, id=k) if isinstance(v, dict) else {"id": k} for k, v in raw.items()]
    chars = []
    for i, c in enumerate(raw if isinstance(raw, list) else []):
        d = as_dict(c, "id")
        if d:
            d.setdefault("id", f"char{i + 1}")
            d["glasses"] = str(d.get("glasses")).lower() in ("true", "1", "yes")
            chars.append(d)
    scenes = []
    for sc in (story.get("scenes") if isinstance(story.get("scenes"), list) else [])[:20]:
        sc = as_dict(sc, "narration")
        if not sc or not str(sc.get("narration") or "").strip(): continue
        sc["narration"] = str(sc["narration"]).strip()
        sc["bg_prompt"] = str(sc.get("bg_prompt") or story.get("setting") or "a quiet room")
        gp = sc.get("ground_prop")
        if isinstance(gp, str) and gp.strip(): gp = {"type": gp.strip().lower(), "x": 0.5}
        sc["ground_prop"] = gp if isinstance(gp, dict) else None
        sc["chars"] = [d for d in (as_dict(c, "id") for c in (sc.get("chars") if isinstance(sc.get("chars"), list) else [])) if d and d.get("id")]
        scenes.append(sc)
    if not scenes: raise RuntimeError("The AI returned no usable scenes")
    ids = {c["id"] for c in chars}
    for sc in scenes:
        for c in sc["chars"]:
            if c["id"] not in ids: chars.append({"id": c["id"]}); ids.add(c["id"])
    story["characters"], story["scenes"] = chars, scenes
    story["title"] = str(story.get("title") or "What If?")
    story["description"] = str(story.get("description") or "")
    story["setting"] = str(story.get("setting") or "")
    story["hashtags"] = [str(h) for h in story["hashtags"]] if isinstance(story.get("hashtags"), list) else ["#Shorts", "#WhatIf", "#Animation"]
    return story

def get_image(prompt, path, seed):
    """Pollinations: uses your free key if set (POLLINATIONS_API_KEY), else the throttled anonymous endpoint."""
    key = os.getenv("POLLINATIONS_API_KEY")
    q = urllib.parse.quote(prompt[:1400])
    urls = []
    if key: urls.append(f"https://gen.pollinations.ai/image/{q}?model=flux&width=1080&height=1920&nologo=true&seed={seed}&negative_prompt=people%2Ccharacters%2Ctext%2Cwatermark&key={key}")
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

async def _speak(text, path, voice, rate):
    kw = {"rate": rate}
    try: com = edge_tts.Communicate(text, voice, boundary="WordBoundary", **kw)
    except TypeError: com = edge_tts.Communicate(text, voice, **kw)
    words = []
    with open(path, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio": f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    if os.path.getsize(path) < 500: raise RuntimeError("no audio received")
    return words

async def tts_words(text, path, voice=FALLBACK_VOICE, rate="+5%"):
    """Saves the narration and returns [(start, end, word)] timings. Falls back to a safe voice if the chosen one fails."""
    try: return await _speak(text, path, voice, rate)
    except Exception as e:
        print(f"voice {voice} failed ({e}); using {FALLBACK_VOICE}")
        return await _speak(text, path, FALLBACK_VOICE, rate)

def _t(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

def make_ass(words, dur, path):
    """Animated captions: 3 words on screen, the spoken word pops in gold."""
    ass = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
           "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
           "Style: Cap,DejaVu Sans,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,1,0,0,0,100,100,0,0,1,9,3,2,60,60,1240,1\n\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    words = [(a, b, w.replace("{", "").replace("}", "").upper()) for a, b, w in words if w.strip()]
    chunks, cur = [], []
    for w in words:  # group up to 3 words, max ~15 characters so it always fits the screen
        if cur and (len(cur) >= 3 or sum(len(x[2]) + 1 for x in cur) + len(w[2]) > 14):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur: chunks.append(cur)
    flat = [w for ch in chunks for w in ch]
    for ci, chunk in enumerate(chunks):
        for j, (st, en, _) in enumerate(chunk):
            nxt = next((flat[k + 1][0] for k, w in enumerate(flat) if w is chunk[j] and k + 1 < len(flat)), None)
            end = nxt if nxt is not None else max(en, st + 0.25, dur)   # stay on screen until the next word: no flicker
            if end - st < 0.12: end = st + 0.12
            txt = " ".join(
                ("{\\c&H00D7FF&\\fscx80\\fscy80\\t(0,120,\\fscx112\\fscy112)}" + w + "{\\r}") if k == j else w
                for k, (_, _, w) in enumerate(chunk))
            ass += f"Dialogue: 0,{_t(st)},{_t(end)},Cap,,0,0,0,,{txt}\n"
    path.write_text(ass, encoding="utf-8")

def make_clip(img, aud, words, text, out, i, scene):
    d = duration(aud)
    if not words:  # fallback: spread the words evenly over the audio
        ws = text.split(); tot = sum(len(w) + 2 for w in ws); t = 0.0; words = []
        for w in ws:
            span = d * (len(w) + 2) / tot; words.append((t, t + span, w)); t += span
    ap = out.with_suffix(".ass"); make_ass(words, d + 0.3, ap)
    anim.render_scene(img, scene, d, aud, str(ap), out, i)

def creds():
    from google.oauth2.credentials import Credentials
    return Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])

def upload(path, story, thumb=None):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=creds())
    privacy = os.getenv("PRIVACY", "private")
    desc = story["description"] + "\n\n" + "An AI-assisted fictional animation created for entertainment.\n" + " ".join(story["hashtags"][:3])
    body = {"snippet": {"title": story["title"][:95], "description": desc, "tags": [h.strip("#") for h in story["hashtags"]], "categoryId": "24"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True))
    resp = None
    try:
        while resp is None: _, resp = req.next_chunk()
    except Exception as e:
        body = str(getattr(e, "content", b"") or e)
        if "uploadLimitExceeded" in body:
            raise RuntimeError("YouTube's daily UPLOAD LIMIT for your channel was reached (separate from API quota). Try again in about 24 hours. "
                               "Verifying your channel with a phone number at youtube.com/verify usually raises it.")
        if "quotaExceeded" in body:
            QUOTA["used"] = quota_limit()
            raise RuntimeError("YouTube API QUOTA used up for today. It resets at midnight Pacific time. " + quota_line())
        raise
    spend(1600)
    vid = resp["id"]
    if thumb:  # needs a phone-verified channel; skipped quietly otherwise
        spend(50)
        try: yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
        except Exception as e: print("thumbnail skipped:", str(e)[:120])
    q = story.get("comment_question")
    if q:  # talk to the audience: start the conversation
        spend(50)
        try: yt.commentThreads().insert(part="snippet", body={"snippet": {"videoId": vid, "topLevelComment": {"snippet": {"textOriginal": q[:300]}}}}).execute()
        except Exception as e: print("comment skipped:", str(e)[:120])
    return vid, privacy

def make(st):
    used = jload(USED, [])
    insights = research(st)
    story = clean_story(write_story(used, insights))
    chars = {c["id"]: c for c in story["characters"] if c.get("id")}
    seed = random.randint(1, 10**6)  # one seed per video keeps the painted look consistent
    voice = pick_voice(st); n_sc = len(story["scenes"])
    state, clips = {}, []
    for i, sc in enumerate(story["scenes"]):
        img, aud, clip = OUT / f"s{i}.jpg", OUT / f"s{i}.mp3", OUT / f"s{i}.mp4"
        get_image(f"{sc['bg_prompt']}. Setting: {story.get('setting', '')}. {STYLE}", img, seed)
        rate = "+12%" if i == 0 else ("-4%" if i == n_sc - 1 else "+5%")   # punchy hook, slower final line
        words = asyncio.run(tts_words(sc["narration"], aud, voice, rate))
        sc["items"] = anim.resolve(sc, chars, state)
        make_clip(img, aud, words, sc["narration"], clip, i, sc); clips.append(clip)
        time.sleep(env_int("IMAGE_DELAY", 16))  # stay under the image service's rate limit
    lst = OUT / "list.txt"; lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    final = OUT / "final.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(final)])
    thumb = OUT / "thumb.jpg"
    try: run(["ffmpeg", "-y", "-ss", "1.2", "-i", str(clips[0]), "-frames:v", "1", "-q:v", "2", str(thumb)])
    except Exception: thumb = None
    vid, privacy = upload(final, story, thumb) if os.getenv("YT_REFRESH_TOKEN") else (None, "not uploaded")
    used.append(story["title"]); USED.write_text(json.dumps(used))
    return {"title": story["title"], "url": f"https://youtube.com/shorts/{vid}" if vid else "", "privacy": privacy,
            "date": datetime.date.today().isoformat(), "id": vid, "voice": voice}

def checkup(st):
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=creds()); spend(2)
    ids = [v["id"] for v in st["videos"][-10:] if v.get("id")]
    ch = yt.channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    lines = [f"Channel: {ch.get('subscriberCount','?')} subs, {ch.get('viewCount','?')} views"]
    if ids:
        for it in yt.videos().list(part="statistics", id=",".join(ids)).execute()["items"]:
            for v in st["videos"]:
                if v.get("id") == it["id"]: v["views"] = int(it["statistics"].get("viewCount", 0)); lines.append(f"{v['title'][:40]}: {v['views']} views")
    return "\n".join(lines) + "\n\n" + quota_line()

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "make"
    st = jload(STATUS, {"runs": [], "videos": []}); now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    quota_load(st)
    try:
        if mode != "checkup" and os.getenv("YT_REFRESH_TOKEN") and os.getenv("QUOTA_LIMIT") != "0" and quota_left() < PER_VIDEO:
            msg = "Skipped: not enough YouTube quota left today. " + quota_line()
            notify("⏸ No video made. " + msg)
            st["runs"].append({"mode": mode, "ok": False, "time": now, "msg": msg}); st["runs"] = st["runs"][-50:]
            st["quota"] = dict(QUOTA); st["updated"] = now; STATUS.write_text(json.dumps(st, indent=1)); return
        if mode == "checkup": msg = checkup(st); notify("📊 Check-up\n" + msg)
        else:
            v = make(st); st["videos"].append(v); st["last_voice"] = v.get("voice"); msg = f"{v['title']} ({v['privacy']})"
            notify(f"✅ Video done: {v['title']}\n{v['url']}\nPrivacy: {v['privacy']}\n🎙 Voice: {v.get('voice', '?').replace('Neural', '')}\n\n{quota_line()}")
        st["runs"].append({"mode": mode, "ok": True, "time": now, "msg": msg})
    except Exception as e:
        tb = traceback.extract_tb(e.__traceback__)[-1]
        detail = f"{type(e).__name__}: {str(e)[:250]} (in {tb.name}, line {tb.lineno})"
        print(traceback.format_exc())
        st["runs"].append({"mode": mode, "ok": False, "time": now, "msg": detail})
        notify(f"❌ {mode} failed: {detail}")
    st["runs"] = st["runs"][-50:]; st["updated"] = now; st["quota"] = dict(QUOTA)
    STATUS.write_text(json.dumps(st, indent=1))

if __name__ == "__main__": main()
