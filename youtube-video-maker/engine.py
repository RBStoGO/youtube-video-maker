"""YouTube Video Maker engine: idea -> script -> images -> voice -> video -> upload -> text you."""
import traceback, zoneinfo, os, sys, json, time, random, subprocess, textwrap, asyncio, pathlib, datetime, urllib.parse
import requests, edge_tts
import anim, sound, re, stage3d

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

# Backgrounds are painted by AI (2D painted shapes mixed with 3D-rendered props); characters, hero object and ALL readable text are drawn by code.
STYLE = ("Vertical 9:16. A rich stylized scene that mixes flat hand-painted 2D shapes with dimensional 3D-rendered objects (buildings, props, furniture "
         "with soft shading, volume and ambient occlusion). Strong lighting, depth, shadows, colour grading. Eye-level camera, wide open flat floor across "
         "the lower third. EMPTY: no people, no characters, no creatures. No text, no letters and no writing anywhere (leave signs and posters blank).")
def env_int(name, default):
    try: return int(os.getenv(name) or default)
    except ValueError: return default
SCENES = env_int("SCENES", 12)   # ~3 seconds each = fast cuts
NICHE_QUERIES = ["what if animation story", "2D animated story in this town", "animated storytime funny shorts", "in this village animation",
                 "stickman animation story", "roblox style story animation", "never touch the button animation"]
FORMATS = {
    "what if": 'Opens with "What if..." - an imaginative hypothetical with an unintended consequence.',
    "in this village": 'Opens with "In this village..." - a village with one strange rule or tradition, and what happens when someone breaks it.',
    "in this town": 'Opens with "In this town..." - a town where something impossible is normal, told through one resident.',
    "in this world": 'Opens with "In this world..." - a whole world that works differently, shown through one small event.',
    "never touch": 'A forbidden object: "Nobody was allowed to touch the ..." until one curious person does.',
    "this guy found": 'One character discovers a strange object, tries to use it, and it backfires with a twist.',
    "survive": 'A fast challenge/survival story where the rules are explained in the first seconds ("survive the ...").',
    "mystery": 'A tiny whodunit: the clue is visible on screen and the answer is a twist.',
    "day in the life": 'A day in the life of an unusual creature, job or object, played for laughs.'}
FORMAT_KEYS = list(FORMATS)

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

VOCAB = f"""ANIMATION VOCABULARY (use only these words):
- action: {anim.ACTIONS} (walk/run move a character from x to x_to; use = arm raised showing/using the held object; shake = trembling; shock = jumps back; fall = falls over; vanish = fades away; point = points right; cheer/jump = jumping)
- emotion: {anim.EMOTIONS}; hat: {anim.HATS}
- camera: {anim.CAMERAS} (orbit = the camera really circles the characters, who turn to show front, side and back; behind = over-the-shoulder looking at the other character; crane = rises up; closeup = push into a face; dutch = tilted for tension)
- shot: {anim.SHOTS} (hero = big slowly turning close-up of the story's hero object; turnaround = three sides of the main character side by side on one panel)
- props: {anim.PROPS} (a character holds ONE in the hand: chars[].prop; "ground_prop" {{"type": "hero" or box/ball/button/cup/phone, "x": 0.5}} stands on the floor)
- the whole video happens inside ONE consistent 3D set (the plan's location and palette); the camera moves through it, so do NOT describe backgrounds
- signs: up to 2 per scene, {{"type": {anim.SIGN_TYPES}, "text": "exact readable words", "x": 0.15-0.85}} (drawn by code so the words are always spelled right)"""

def _chars(raw):
    raw = [dict(v, id=k) if isinstance(v, dict) else {"id": k} for k, v in raw.items()] if isinstance(raw, dict) else raw
    out = []
    for i, c in enumerate(raw if isinstance(raw, list) else []):
        d = dict(c) if isinstance(c, dict) else ({"id": c.strip()} if isinstance(c, str) and c.strip() else None)
        if d:
            d["id"] = str(d.get("id") or f"char{i + 1}"); d["glasses"] = str(d.get("glasses")).lower() in ("true", "1", "yes"); out.append(d)
    return out[:3]

def pick_format(st, experiment):
    recent = [(v.get("style") or {}).get("format") for v in st.get("videos", [])[-3:]]
    pool = [f for f in FORMAT_KEYS if f not in recent] or FORMAT_KEYS
    rows = {t: sc for t, sc, n in tag_stats(judged(st)).get("format", [])}
    if not experiment and any(f in rows for f in pool):
        return random.choice(sorted(pool, key=lambda f: -rows.get(f, 0))[:3])
    return random.choice(pool)

def plan_story(used, notes, experiment, fmt):
    """Step 1: the showrunner plans the whole story BEFORE any scene is written, so every later step knows what it is doing."""
    return llm(f"""You are the showrunner of a viral YouTube Shorts animation channel: minimalist marker-drawn 2D characters in rich painted worlds, narrated, in the style of Rick's Clips and Roblox-style town stories.
Plan ONE story of about {SCENES * 3} seconds BEFORE anything is written.
FORMAT THIS VIDEO MUST USE: "{fmt}" - {FORMATS[fmt]}
CHANNEL BIBLE (always follow):
- Stories are NOT always "what if". Formats we use: {FORMAT_KEYS}.
- Imaginative premises: strange everyday discoveries, mysterious objects, unexpected rules, unintended consequences, visual twists. Vary locations and palettes; never default to a prison, laboratory, pink room or teal corridor.
- STORY RULE: define exactly what causes each consequence and what does or does not change. Anything destroyed or missing stays that way unless the plot restores it.
- CAST: 1-3 characters, each unmistakable (different body colour + hat). Designs change between stories but never inside one story. Keep the cast manageable.
- Hypothetical events are fiction: never present invented science as fact, never make misleading claims.
- HERO OBJECT: the story's main topic (for example dynamite, a red button, a cursed mug). It is drawn in far MORE detail than the simple characters, appears as a big close-up in the hook scene and in at least 3 scenes.
- READABLE WORDS: the world has real text (a newspaper stand headline, a shop sign, a poster, a billboard). Write the exact words (max 4 words per line, max 3 lines) and make them part of the story.
- HOOK: the first 10 seconds (first 3 scenes) must show the hero object, the strongest visual and the first escalation. Open a question that is NOT answered until the end.
- Escalate with new developments, discoveries, setbacks and consequences; never repeat actions or stretch pauses. End with a twist and a dilemma for the comments.
{"EXPERIMENT: this video is a test. Choose a category, hook, ending and mood DIFFERENT from our recent videos so we can learn what works." if experiment else "PLAY TO OUR STRENGTHS: lean on what scored best in OUR RESULTS and follow the learned rules, while staying original."}
STUDY WHAT WORKS (learn patterns, never copy a story):
{notes or "No data yet - rely on the bible."}
Do NOT repeat these titles: {used[-30:]}
Return JSON only: {{"format": "{fmt}", "premise": "one sentence", "story_rule": "what causes what, what never changes",
"hero_object": "detailed visual description of the hero object for an image generator", "hero_kind": "dynamite or other",
"location": "one of {stage3d.LOCATIONS}: room = apartment/bathroom/kitchen/classroom, control_room = lab/space station/tech, street = city, village = fantasy/old town, nature = desert/forest/field",
"palette": "one of {list(stage3d.PALETTES)}", "held_object": "the small object the main character holds and uses (one of {anim.PROPS}), or hero",
"setting": "describe the place in a few words", "mood": "one of {MOODS}", "category": "one of {CATS}", "hook_type": "one of {HOOKS}", "ending_type": "one of {ENDS}",
"characters": [{{"id": "leo", "color": "#ffffff", "accent": "#e63946", "hat": "cap", "glasses": false}}],
"signs": [{{"type": "one of {anim.SIGN_TYPES}", "text": "exact words"}}],
"beats": ["hook 0-3s: ...", "setup 3-10s: ...", "escalation: ...", "twist: ...", "ending: ..."], "ending_question": "short either/or question"}}""")

def clean_plan(plan, fmt):
    plan = dict(plan) if isinstance(plan, dict) else {}
    plan["format"] = fmt; plan["characters"] = _chars(plan.get("characters")) or [{"id": "hero", "color": "#ffffff", "accent": "#e63946", "hat": "cap", "glasses": False}]
    sg = plan.get("signs"); plan["signs"] = [x for x in ([{"type": "sign", "text": x} if isinstance(x, str) else x for x in sg] if isinstance(sg, list) else []) if isinstance(x, dict) and str(x.get("text") or "").strip()]
    for k, opts in (("category", CATS), ("hook_type", HOOKS), ("ending_type", ENDS), ("mood", MOODS)):
        plan[k] = str(plan.get(k)).lower() if str(plan.get(k)).lower() in opts else "other"
    for k in ("premise", "story_rule", "hero_object", "hero_kind", "setting", "ending_question"): plan[k] = str(plan.get(k) or "")
    plan["location"] = str(plan.get("location")).lower() if str(plan.get("location")).lower() in stage3d.LOCATIONS else random.choice(stage3d.LOCATIONS)
    plan["palette"] = str(plan.get("palette")).lower() if str(plan.get("palette")).lower() in stage3d.PALETTES else random.choice(list(stage3d.PALETTES))
    plan["held_object"] = str(plan.get("held_object")).lower() if str(plan.get("held_object")).lower() in anim.PROPS else ("hero" if plan.get("hero_object") else "box")
    plan["beats"] = [str(b) for b in plan["beats"]] if isinstance(plan.get("beats"), list) else []
    return plan

def write_story(plan, notes):
    """Step 2: the writer turns the plan into scenes (camera, shots, signs, actions) plus title, description and thumbnail text."""
    return llm(f"""You write the scene script for a viral YouTube Shorts animation (marker-drawn 2D characters, narrator tells the story, a cut about every 3 seconds).
THE PLAN (follow it exactly; keep its character ids, hero object, story rule, signs and ending):
{json.dumps(plan)}
RULES:
1. Exactly {SCENES} scenes, each ONE quick beat of about 3 seconds. Narration is 8-10 words per scene (scene 1 is a 5-9 word HOOK). Clear cause and effect, escalating stakes, a twist, a satisfying ending. Narrator describes; characters never speak.
2. FIRST 10 SECONDS: scene 1 uses shot "hero" (big close-up of the hero object) with the hook line. Scene 2 shows the stakes. Scene 3 has the first big escalation (action shock/shake/fall/jump/run or a shocked/scared face).
3. CAMERA: never the same camera twice in a row, at least 4 different cameras overall, exactly one "orbit" scene near the middle, use "closeup" and "dutch" for reactions and tension. Do NOT just pan and zoom: use shots too.
4. SHOTS: one "turnaround" shot (three sides of the main character on one panel) when we meet the main character (scene 2 or 3), and a second "hero" shot near the climax. Other scenes use "normal".
5. HERO OBJECT appears (shot hero, or ground_prop type "hero", or a held prop "hero") in at least 3 scenes including scene 1.
6. READABLE WORDS live in the set (screens, posters, newspaper stands, signs from the plan); frame them with the camera so viewers can read them.
6b. OBJECTS IN HANDS: whenever a character uses, holds, touches, presses or shows an object, put it in their hand (chars[].prop, action "use" or "idle"); never leave a used object lying around. Use the plan's held_object in at least 3 scenes.
7. Vary actions (at least 5 different) and emotions so the story is acted out, not just described. Positions and sizes carry over between scenes; use scale_to (1.0 normal, 0.5 half size, 1.4 giant) to shrink or grow a character.
8. bg_prompt can be left as an empty string: the 3D set is already built from the plan.
9. TITLE: curiosity-driven, under 60 characters, honest, hook first, main keyword included (not always "What if"). DESCRIPTION: 2-3 sentences, the FIRST under 100 characters stating the premise as a hook with search keywords, no spoilers. thumb_text: 2-4 ALL-CAPS words that spark curiosity (not a copy of the title).
LEARNED NOTES: {notes or "none yet"}
{VOCAB}
Return JSON only: {{"title": "...", "description": "...", "thumb_text": "WHO DID THIS?!", "tags": ["6-8 search keywords"], "hashtags": ["#Shorts", "#story-specific", "#story-specific"],
"comment_question": "short either/or question", "scenes": [{SCENES} objects like {{"narration": "...", "bg_prompt": "...", "camera": "push", "shot": "hero",
"signs": [{{"type": "newspaper_stand", "text": "TOWN BANS DYNAMITE", "x": 0.2}}], "ground_prop": null,
"chars": [{{"id": "leo", "x": 0.3, "x_to": 0.6, "scale_to": 1.0, "action": "walk", "emotion": "happy", "prop": null}}]}}]}}""")

def merge_plan(story, plan):
    ids = {c["id"] for c in plan["characters"]}
    story["characters"] = plan["characters"] + [c for c in story.get("characters", []) if c.get("id") not in ids]
    for k in ("hero_object", "hero_kind", "setting", "story_rule", "location", "palette", "held_object"): story[k] = plan.get(k, "")
    story["style"] = {"category": plan["category"], "hook": plan["hook_type"], "ending": plan["ending_type"], "mood": plan["mood"], "format": plan["format"]}
    if not story.get("comment_question"): story["comment_question"] = plan.get("ending_question", "")[:200]
    story["plan_signs"] = plan.get("signs", [])
    return story

def autofix(story):
    """Deterministic guardrails so the script always meets the rules even when a free AI ignores them."""
    sc = story["scenes"][:SCENES + 3]; story["scenes"] = sc; n = len(sc); hero = bool(story.get("hero_object"))
    cycle = ["push", "shake", "pan_right", "closeup", "pull", "pan_left", "dutch", "crane", "behind"]
    for i in range(1, n):
        if sc[i]["camera"] == sc[i - 1]["camera"]:
            sc[i]["camera"] = next(c for c in cycle if c != sc[i - 1]["camera"] and (i + 1 >= n or c != sc[i + 1]["camera"]))
    if "orbit" not in [x["camera"] for x in sc] and n > 4: sc[n // 2]["camera"] = "orbit"
    for i in range(1, n - 1):
        if sc[i]["camera"] == "orbit" and (sc[i - 1]["camera"] == "orbit" or sc[i + 1]["camera"] == "orbit"): sc[i]["camera"] = "push"
    for i, c in zip((2, 5, 8), ("closeup", "dutch", "pan_left")):
        if len({x["camera"] for x in sc}) >= 4 or i >= n: break
        if sc[i]["camera"] != c and (i == 0 or sc[i - 1]["camera"] != c) and (i + 1 >= n or sc[i + 1]["camera"] != c): sc[i]["camera"] = c
    if hero: sc[0]["shot"] = "hero"; sc[0]["camera"] = "push"
    if not any(x["shot"] == "turnaround" for x in sc):
        k = next((i for i in range(1, min(n, 4)) if sc[i]["chars"] and sc[i]["shot"] == "normal"), None)
        if k is not None: sc[k]["shot"] = "turnaround"; sc[k]["camera"] = "push" if sc[k]["camera"] == "orbit" else sc[k]["camera"]
    if hero:
        if sum(1 for x in sc if x["shot"] == "hero") < 2:
            k = next((i for i in (n * 2 // 3, n - 3, n - 2) if 0 < i < n and sc[i]["shot"] == "normal"), None)
            if k is not None: sc[k]["shot"] = "hero"
        def has_hero(x): return x["shot"] == "hero" or (x.get("ground_prop") or {}).get("type") == "hero" or any(c.get("prop") == "hero" for c in x["chars"])
        for i in (3, 6, 9, 4, 7, 2, 5):
            if sum(1 for x in sc if has_hero(x)) >= 3: break
            if i < n and not has_hero(sc[i]) and not sc[i].get("ground_prop") and sc[i]["shot"] == "normal":
                xs = [c.get("x", 0.5) for c in sc[i]["chars"] if isinstance(c.get("x"), (int, float))]
                sc[i]["ground_prop"] = {"type": "hero", "x": max((0.2, 0.5, 0.8), key=lambda c: min([abs(c - v) for v in xs] + [1]))}
    if n > 2 and not any(any(c.get("action") in ("shock", "shake", "fall", "vanish", "jump", "run", "cheer") or c.get("emotion") in ("shocked", "scared", "angry") for c in x["chars"]) for x in sc[1:3]):
        k = next((i for i in (2, 1) if sc[i]["chars"]), None)       # guarantee something dramatic happens in the first 10 seconds
        if k is not None: sc[k]["chars"][0]["action"] = "shock"; sc[k]["chars"][0]["emotion"] = "shocked"
    held = story.get("held_object") or ("hero" if hero else "box")                    # objects the characters use are IN their hands
    for i in (2, 4, 6, 3, 5, 7):
        if sum(1 for x in sc if any(c.get("prop") for c in x["chars"])) >= 3: break
        if i < n and sc[i]["chars"] and sc[i]["shot"] != "turnaround" and not sc[i]["chars"][0].get("prop"):
            sc[i]["chars"][0]["prop"] = held
            if sc[i]["chars"][0].get("action") in (None, "idle"): sc[i]["chars"][0]["action"] = "use"
    if len(story.get("plan_signs") or []) < 2:
        words = [w for w in re.findall(r"[A-Za-z']+", story.get("title", "")) if len(w) > 2][:3] or ["NEWS"]
        story["plan_signs"] = (story.get("plan_signs") or []) + [{"type": "newspaper_stand", "text": " ".join(words).upper()}, {"type": "sign", "text": (words[0] + " ONLY").upper()}]
    if sum(1 for x in sc if x["signs"]) < 2 and story.get("plan_signs"):
        for i, sg in zip((1, n // 2 + 1, 4), story["plan_signs"] * 2):
            if i < n and not sc[i]["signs"] and sum(1 for x in sc if x["signs"]) < 2: sc[i]["signs"] = [{"type": sg.get("type") if sg.get("type") in anim.SIGN_TYPES else "sign", "text": str(sg["text"])[:60], "x": 0.5}]
    return story

def validate_story(story):
    sc = story["scenes"]; n = len(sc); issues = []; wc = lambda x: len(x["narration"].split())
    if not 8 <= n <= SCENES + 3: issues.append(f"need about {SCENES} scenes, got {n}")
    if not 3 <= wc(sc[0]) <= 10: issues.append("scene 1 narration must be a 4-9 word hook")
    long_ = [i + 1 for i, x in enumerate(sc) if wc(x) > 13]
    if long_: issues.append(f"narration too long in scenes {long_} (max 12 words)")
    drama = {"shock", "shake", "fall", "vanish", "jump", "run", "cheer"}
    if not any(any(c.get("action") in drama or c.get("emotion") in ("shocked", "scared", "angry") for c in x["chars"]) for x in sc[1:3]):
        issues.append("something dramatic must happen in scenes 2-3 (the first 10 seconds): a shock/shake/fall/jump action or a shocked/scared/angry face")
    if len({x["camera"] for x in sc}) < 4: issues.append("use at least 4 different camera types")
    if "orbit" not in [x["camera"] for x in sc]: issues.append('include one "orbit" camera scene')
    if not any(x["shot"] == "turnaround" for x in sc): issues.append('include one "turnaround" shot')
    if story.get("hero_object"):
        hs = [i for i, x in enumerate(sc) if x["shot"] == "hero" or (x.get("ground_prop") or {}).get("type") == "hero" or any(c.get("prop") == "hero" for c in x["chars"])]
        if 0 not in hs or len(hs) < 3: issues.append("the hero object must be big in scene 1 and appear in at least 3 scenes")
    if sum(1 for x in sc if any(c.get("prop") for c in x["chars"])) < 2: issues.append("a character must visibly hold the object they use (chars[].prop) in at least 2 scenes")
    if len({c.get("action") for x in sc for c in x["chars"]}) < 4: issues.append("vary the character actions more (use at least 4 different actions)")
    return issues

def repair_story(story, issues):
    """Step 3: the script checks itself; if a rule is broken the writer fixes only those problems."""
    keep = {k: story[k] for k in ("title", "description", "thumb_text", "tags", "hashtags", "comment_question", "scenes")}
    return llm(f"""Fix ONLY these problems in this Shorts script and keep everything else (plot, character ids, title, narration that is already fine) the same:
{json.dumps(issues)}
{VOCAB}
Script JSON:
{json.dumps(keep)}
Return the complete corrected script as JSON with exactly the same structure.""")

def polish_metadata(story, notes):
    """Step 4: title, thumbnail text and description get their own review (curiosity, no spoilers, keywords, comment bait)."""
    return llm(f"""Improve the title, thumbnail text and description of this YouTube Short. Rules:
- TITLE: under 60 characters, curiosity-driven, honest (no false claims), hook first, one main keyword, not ALL CAPS.
- THUMBNAIL TEXT: 2-4 ALL-CAPS words, spark curiosity, do NOT repeat the title's words, do not reveal the ending (example: WHO DID THIS?!).
- DESCRIPTION: 2-3 sentences. The FIRST sentence is under 100 characters, states the premise as a hook and includes the main search keywords. No spoilers. No tutorial wording, no tool lists, no invented links, facts or performance claims.
- 2 story-specific hashtags (the code adds #Shorts), 6-8 search keywords, and one short either/or question that makes viewers comment.
Story: format "{story['style'].get('format')}", premise: {json.dumps([x['narration'] for x in story['scenes']])}
Current: {json.dumps({k: story.get(k) for k in ("title", "description", "thumb_text", "tags", "hashtags", "comment_question")})}
What is working on our channel: {notes[:800] or "n/a"}
Return JSON only: {{"title": "", "description": "", "thumb_text": "", "tags": [], "hashtags": [], "comment_question": ""}}""")

def enforce_metadata(story, polished=None):
    if isinstance(polished, dict):
        for k in ("title", "description", "thumb_text", "tags", "hashtags", "comment_question"):
            if polished.get(k): story[k] = polished[k]
    t = " ".join(str(story.get("title") or "What If?").split()).strip(" .")
    if t.isupper(): t = t.title()
    if len(t) > 70: t = t[:70].rsplit(" ", 1)[0]
    story["title"] = t
    tt = " ".join(str(story.get("thumb_text") or "").upper().replace("\n", " ").split()[:4])[:28]
    if not tt or (len(tt.split()) >= 3 and set(re.findall(r"[A-Z']+", tt)) <= set(re.findall(r"[A-Z']+", t.upper()))):
        tt = random.choice(["WHAT HAPPENED?!", "NO WAY!", "DON'T TOUCH IT!", "WHO DID THIS?!"])
    story["thumb_text"] = tt
    d = str(story.get("description") or "").strip(); m = re.match(r"(.+?[.!?])(\s|$)", d)
    first, rest = (m.group(1), d[m.end():]) if m else (d, "")
    if len(first) > 110: first = first[:110].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    story["description"] = (first + " " + rest).strip()
    story["tags"] = list(dict.fromkeys(str(x)[:30] for x in story.get("tags", []) if str(x).strip()))[:12]
    return story

# ---------- research: learn from what works ----------
# ================= LEARNING LOOP =================
# Every video is tagged (category / hook / ending / mood), measured on YouTube, scored, and the bot keeps a memory of what works.
CATS = ["everyday object", "body or size change", "time", "rules or laws", "animals", "technology", "food", "school or work", "superpower", "nature or weather"]
HOOKS = ["question", "bold claim", "shocking event", "countdown or rule"]
ENDS = ["twist", "moral", "cliffhanger", "reset"]
MOODS = ["funny", "creepy", "wholesome", "chaotic"]

def own_stats(yt, st):
    ids = [v["id"] for v in st.get("videos", [])[-30:] if v.get("id")]
    if not ids: return
    spend(1)
    for it in yt.videos().list(part="statistics", id=",".join(ids)).execute().get("items", []):
        for v in st["videos"]:
            if v.get("id") == it["id"]:
                x = it["statistics"]
                v["views"], v["likes"], v["comments"] = int(x.get("viewCount", 0)), int(x.get("likeCount", 0)), int(x.get("commentCount", 0))

def _age_days(v):
    try: return (datetime.datetime.utcnow() - datetime.datetime.fromisoformat(v["ts"])).total_seconds() / 86400
    except Exception:
        try: return float((datetime.date.today() - datetime.date.fromisoformat(v["date"])).days)
        except Exception: return 0.0

def score(v):
    """Views + likes + comments (comments and likes count more), gently adjusted for age so new videos aren't punished too hard."""
    return (v.get("views", 0) + 20 * v.get("likes", 0) + 40 * v.get("comments", 0)) / max(1.0, _age_days(v)) ** 0.5

def judged(st):   # videos old enough (12h+) with stats
    return [v for v in st.get("videos", []) if v.get("views") is not None and _age_days(v) >= 0.5]

def tag_stats(vs):
    out = {}
    for dim in ("category", "hook", "ending", "mood", "format"):
        agg = {}
        for v in vs:
            t = (v.get("style") or {}).get(dim)
            if t: agg.setdefault(t, []).append(score(v))
        out[dim] = sorted(((t, sum(x) / len(x), len(x)) for t, x in agg.items()), key=lambda r: -r[1])
    return out

def learning_notes(st):
    """Everything the bot has learned, as text for the story-writing prompt."""
    L = st.get("learn", {}); vs = sorted(judged(st), key=score, reverse=True); lines = []
    if vs:
        lines.append("OUR RESULTS (score = views + likes + comments, age-adjusted). Best: " + "; ".join(f'"{v["title"][:60]}" ({int(score(v))})' for v in vs[:3]))
        if len(vs) > 3: lines.append("Weakest: " + "; ".join(f'"{v["title"][:60]}" ({int(score(v))})' for v in vs[-2:]))
        for dim, rows in tag_stats(vs).items():
            if rows: lines.append(f"Average score by {dim}: " + ", ".join(f"{t} {int(sc)} (n={n})" for t, sc, n in rows[:5]))
    if L.get("rules"): lines.append("RULES LEARNED FROM OUR OWN RESULTS (follow them): " + " | ".join(L["rules"]))
    if L.get("analyses"): lines.append("WHAT TOP VIDEOS IN OUR NICHE DO: " + " | ".join(L["analyses"][-3:]))
    return "\n".join(lines)

def update_rules(st, force=False):
    """Asks the LLM to turn our results into a few short rules. Runs at most once a day; needs 3+ judged videos."""
    L = st.setdefault("learn", {}); vs = sorted(judged(st), key=score, reverse=True)
    if len(vs) < 3: return
    if not force and L.get("rules_ts"):
        try:
            if (datetime.datetime.utcnow() - datetime.datetime.fromisoformat(L["rules_ts"])).total_seconds() < 20 * 3600: return
        except Exception: pass
    table = "\n".join(f'- "{v["title"][:70]}" | score {int(score(v))} | {v.get("views", 0)} views, {v.get("likes", 0)} likes, {v.get("comments", 0)} comments, '
                      f'{_age_days(v):.1f} days old | style {v.get("style")} | hook line: "{v.get("hook", "")}" | scenes {v.get("scenes")} | thumbnail text "{v.get("thumb", "")}"' for v in vs[:25])
    res = llm(f"""You are a YouTube Shorts growth analyst for a "What if..." animation channel. Results so far (best first):
{table}
Current rules: {L.get("rules", [])}
Write at most 6 short rules (each under 25 words) that would make the next videos perform better, grounded ONLY in this data: which categories, hooks,
endings, moods, title/thumbnail wording, pacing or length did better or worse. Keep current rules that still hold, drop ones the data contradicts.
With fewer than 8 videos the evidence is thin, so end such a rule with "(weak evidence)". Never invent numbers.
Return JSON only: {{"rules": ["..."]}}""")
    rules = [str(r)[:220] for r in (res.get("rules", []) if isinstance(res, dict) else []) if str(r).strip()][:6]
    if rules: L["rules"] = rules; L["rules_ts"] = datetime.datetime.utcnow().isoformat()

def insights_text(st):
    vs = sorted(judged(st), key=score, reverse=True); L = st.get("learn", {}); out = ["🧠 What I've learned so far"]
    if len(vs) < 3:
        out.append(f"Only {len(vs)} video(s) are old enough to judge. I need about 10 for real patterns, so for now I'm copying what works in the niche.")
    if vs:
        out.append(f'🏆 Best: {vs[0]["title"][:50]} ({vs[0].get("views", 0)} views, {vs[0].get("likes", 0)} likes)')
        if len(vs) > 1: out.append(f'📉 Weakest: {vs[-1]["title"][:50]} ({vs[-1].get("views", 0)} views)')
    for dim, rows in tag_stats(vs).items():
        if rows: out.append(f"{dim.title()}: " + ", ".join(f"{t} ({int(sc)}, n={n})" for t, sc, n in rows[:3]))
    if L.get("rules"): out.append("Rules I follow:\n" + "\n".join("• " + r for r in L["rules"]))
    out.append(f"🔎 Trending Shorts studied: {len(L.get('market', []))}")
    return "\n".join(out)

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
    """Refreshes our stats, studies the top recent Shorts in the niche (Gemini watches the best two), and remembers what it finds."""
    notes = []
    if not os.getenv("YT_REFRESH_TOKEN"): return ""
    L = st.setdefault("learn", {})
    try:
        from googleapiclient.discovery import build
        yt = build("youtube", "v3", credentials=creds())
        try: own_stats(yt, st)
        except Exception as e: print("own stats failed", e)
        q = random.choice(NICHE_QUERIES)
        after = (datetime.datetime.utcnow() - datetime.timedelta(days=14)).strftime("%Y-%m-%dT00:00:00Z")
        res = yt.search().list(part="id", q=q, type="video", videoDuration="short", order="viewCount",
                               publishedAfter=after, maxResults=12, relevanceLanguage="en").execute()
        spend(100)
        ids = [i["id"]["videoId"] for i in res.get("items", [])]
        if ids:
            spend(1)
            vids = yt.videos().list(part="snippet,statistics", id=",".join(ids)).execute()["items"]
            vids.sort(key=lambda v: int(v["statistics"].get("viewCount", 0)), reverse=True)
            top = [{"t": v["snippet"]["title"][:80], "v": int(v["statistics"].get("viewCount", 0)), "q": q} for v in vids[:8]]
            L["market"] = (top + L.get("market", []))[:24]
            notes.append(f'Top recent Shorts for "{q}": ' + "; ".join(f'"{m["t"]}" ({m["v"]} views)' for m in top[:6]))
            for v in vids[:2]:
                a = analyze_video(v["id"])
                if a: L["analyses"] = (L.get("analyses", []) + [a[:600]])[-6:]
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
        sc["camera"] = sc.get("camera") if sc.get("camera") in anim.CAMERAS else "push"
        sc["shot"] = sc.get("shot") if sc.get("shot") in anim.SHOTS else "normal"
        sg = sc.get("signs"); sg = [sg] if isinstance(sg, dict) else (sg if isinstance(sg, list) else []); cs = []
        for x in sg:
            if isinstance(x, str) and x.strip(): x = {"type": "sign", "text": x}
            if isinstance(x, dict) and str(x.get("text") or "").strip():
                cs.append({"type": x.get("type") if x.get("type") in anim.SIGN_TYPES else "sign", "text": str(x["text"]).strip()[:60], "x": x.get("x", 0.5)})
        sc["signs"] = cs[:2]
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
    story["thumb_text"] = " ".join(str(story.get("thumb_text") or "").upper().split()[:5])[:34]
    story["tags"] = [str(t)[:30] for t in story["tags"]][:10] if isinstance(story.get("tags"), list) else []
    story["comment_question"] = str(story.get("comment_question") or "")[:200]
    stl = story.get("style") if isinstance(story.get("style"), dict) else {}
    story["style"] = {k: (str(stl.get(k)).lower() if str(stl.get(k)).lower() in opts else "other")
                      for k, opts in (("category", CATS), ("hook", HOOKS), ("ending", ENDS), ("mood", MOODS), ("format", FORMAT_KEYS))}
    story["hashtags"] = [str(h) for h in story["hashtags"]] if isinstance(story.get("hashtags"), list) else ["#Shorts", "#WhatIf", "#Animation"]
    return story

def build_description(story):
    """Hook + premise, a question to spark comments, a subscribe line, the AI disclosure, then hashtags (first 3 show above the title)."""
    tags = []
    for h in story.get("hashtags", []):
        h = "#" + str(h).strip().lstrip("#").replace(" ", "")
        if len(h) > 1 and h.lower() not in [t.lower() for t in tags]: tags.append(h)
    if "#shorts" not in [t.lower() for t in tags]: tags.insert(0, "#Shorts")
    parts = [story.get("description", "").strip()]
    if story.get("comment_question"): parts.append("💬 " + story["comment_question"])
    parts.append("👍 Subscribe for a new animated story every day!")
    parts.append("An AI-assisted fictional animation created for entertainment.")
    parts.append(" ".join(tags[:3]))   # three hashtags: the first three show above the title
    return "\n\n".join(p for p in parts if p)[:4800]

def best_thumb_scene(scenes):
    """The scene with the most dramatic face (shocked/scared first)."""
    score = {"shocked": 4, "scared": 4, "angry": 3, "sad": 2, "happy": 2, "smug": 1, "confused": 1}
    best, bi = -1, 0
    for i, sc in enumerate(scenes):
        sc_score = max([score.get(it["emo"], 0) for it in sc.get("items", [])] or [-1])
        if sc_score > best: best, bi = sc_score, i
    return bi

_LAST_FREE_IMG = [0.0]
IMG_STATS = {"ok": 0, "fallback": 0, "failed": 0, "errors": []}

def get_image(prompt, path, seed, size=(1080, 1920)):
    """Pollinations. With your key there is no per-IP limit. The free endpoint allows ONE image at a time, at least 45 s apart per IP, so we wait for our slot,
    honour Retry-After, and report every failure (not just the last one)."""
    key = os.getenv("POLLINATIONS_API_KEY"); gap = env_int("IMAGE_GAP", 46)
    q = urllib.parse.quote(prompt[:1400]); urls = []
    if key: urls.append(("key", f"https://gen.pollinations.ai/image/{q}?model=flux&width={size[0]}&height={size[1]}&nologo=true&seed={seed}&negative_prompt=people%2Ccharacters%2Ctext%2Cwatermark&key={key}"))
    urls.append(("free", f"https://image.pollinations.ai/prompt/{q}?width={size[0]}&height={size[1]}&nologo=true&model=flux&seed={seed}"))
    errs = []
    tries = 1 if IMG_STATS["failed"] else 3     # after one complete failure the service is probably down: don't keep waiting
    for attempt in range(tries):
        retry = 0
        for label, u in urls:
            if label == "free":
                wait = gap - (time.time() - _LAST_FREE_IMG[0])
                if wait > 0: time.sleep(wait)
                _LAST_FREE_IMG[0] = time.time()
            try:
                r = requests.get(u, timeout=180)
                if r.ok and r.headers.get("content-type", "").startswith("image"):
                    path.write_bytes(r.content); IMG_STATS["ok"] += 1; return
                errs.append(f"{label} {r.status_code}"); retry = max(retry, int(r.headers.get("Retry-After", 0) or 0))
            except Exception as e: errs.append(f"{label} {str(e)[:60]}")
        if attempt < tries - 1: time.sleep(min(120, retry or 30 * (attempt + 1)))
    IMG_STATS["errors"] = errs[-4:]; IMG_STATS["failed"] += 1
    raise RuntimeError("image generation failed: " + ", ".join(errs[-4:]))

def scene_background(prompt, path, seed):
    """Never lets a busy image service kill a video: if the AI picture fails, a drawn backdrop is used instead."""
    try: get_image(prompt, path, seed)
    except Exception as e:
        print("background fallback:", e); IMG_STATS["fallback"] += 1; anim.make_fallback_bg(path, seed)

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

def make_clip(img, aud, words, text, out, i, scene, hero=None, stage=None):
    d = duration(aud)
    if not words:  # fallback: spread the words evenly over the audio
        ws = text.split(); tot = sum(len(w) + 2 for w in ws); t = 0.0; words = []
        for w in ws:
            span = d * (len(w) + 2) / tot; words.append((t, t + span, w)); t += span
    if stage is not None:
        try: return stage3d.render_scene3d(stage, scene, d, aud, words, out, i, hero)
        except Exception as e:
            print("3D render failed, using the painted backdrop instead:", repr(e)[:200])
            if img is None: img = OUT / "fallback_bg.jpg"; anim.make_fallback_bg(img, i)
    anim.render_scene(img, scene, d, aud, words, out, i, hero)

def make_hero(story, seed):
    """The story's main topic, drawn far more detailed than the simple characters: procedural dynamite, or an AI picture cut out of its white background."""
    desc = story.get("hero_object") or ""
    if not desc: return None
    if story.get("hero_kind") == "dynamite" or "dynamite" in desc.lower(): return anim.make_dynamite()
    try:
        raw = OUT / "hero_raw.jpg"
        get_image(f"{desc}. Single object, centered, highly detailed stylized 3D render, soft studio lighting, isolated on a plain pure white background, no shadow, no text, no people.", raw, seed, size=(1024, 1024))
        h = anim.cutout_white(raw)
        if h is None: print("hero cutout failed; continuing without the hero picture")
        return h
    except Exception as e:
        print("hero image failed:", e); return None

def sound_events(story, durs):
    """Small sound effects: a boom on the hook, a whoosh on every cut, and hits on big moments."""
    ev, t = [(0.0, "boom")], 0.0
    kinds = {"shock": ("pop", 0.05), "jump": ("pop", 0.05), "cheer": ("pop", 0.05), "fall": ("thud", 0.4), "vanish": ("poof", 0.3)}
    for i, (sc, d) in enumerate(zip(story["scenes"], durs)):
        if i: ev.append((max(0.0, t - 0.06), "whoosh"))
        for it in sc.get("items", [])[:1]:
            if it["action"] in kinds: ev.append((t + kinds[it["action"]][1], kinds[it["action"]][0]))
        t += d
    return ev

def add_sound(video, out, mood, events, seed):
    """Quiet mood-matched music bed that ducks under the narrator, plus small sound effects. Falls back to the plain video if anything fails."""
    try:
        d = duration(video); sfx = OUT / "sfx.wav"; folder = ROOT / "music"
        tracks = [p for e in ("*.mp3", "*.wav", "*.m4a", "*.ogg") for p in folder.glob(e)] if folder.exists() else []
        if tracks: src = ["-stream_loop", "-1", "-i", str(random.choice(tracks))]
        else:
            mus = OUT / "music.wav"; sound.music(d, mood, mus, seed); src = ["-i", str(mus)]
        sound.sfx_track(events, d, sfx)
        mv = float(os.getenv("MUSIC_VOLUME") or 0.22); sv = float(os.getenv("SFX_VOLUME") or 0.7)
        fc = ("[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,asplit=2[v][vs];"          # narrator first: a steady, loud-enough voice
              f"[1:a]volume={mv},afade=t=out:st={max(d - 1.5, 0):.2f}:d=1.5[m];"
              "[m][vs]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=350[md];"     # music ducks while the narrator speaks
              f"[2:a]volume={sv}[s];[v][md][s]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[a]")
        run(["ffmpeg", "-y", "-i", str(video)] + src + ["-i", str(sfx), "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-t", f"{d:.2f}", str(out)])
        return out
    except Exception as e:
        print("sound mix failed, using the video without it:", e); return video

def creds():
    from google.oauth2.credentials import Credentials
    return Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])

def upload(path, story, thumb=None):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=creds())
    privacy = os.getenv("PRIVACY", "private")
    kw = [t for t in dict.fromkeys(story.get("tags", []) + [h.strip("#") for h in story.get("hashtags", [])]) if t][:15]
    body = {"snippet": {"title": story["title"][:95], "description": build_description(story), "tags": kw, "categoryId": "24"},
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
        try: yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
        except Exception as e: print("thumbnail skipped:", str(e)[:120])
    q = story.get("comment_question")
    if q:  # talk to the audience: start the conversation
        spend(50)
        try: yt.commentThreads().insert(part="snippet", body={"snippet": {"videoId": vid, "topLevelComment": {"snippet": {"textOriginal": q[:300]}}}}).execute()
        except Exception as e: print("comment skipped:", str(e)[:120])
    return vid, privacy

def make(st):
    used = jload(USED, [])
    research_notes = research(st)
    try: update_rules(st)
    except Exception as e: print("rule update skipped:", e)
    experiment = len(judged(st)) < 5 or random.random() < 0.25
    fmt = pick_format(st, experiment); notes = (learning_notes(st) + "\n" + research_notes).strip()
    plan = clean_plan(plan_story(used, notes, experiment, fmt), fmt)                        # 1. plan the whole story
    story = autofix(merge_plan(clean_story(write_story(plan, notes)), plan))                 # 2. write it, 3. enforce the rules in code
    issues = validate_story(story)
    if issues:                                                                               # 4. self-check; the writer fixes what is wrong
        print("story issues, repairing:", issues)
        try: story = autofix(merge_plan(clean_story(repair_story(story, issues)), plan)); issues = validate_story(story)
        except Exception as e: print("repair skipped:", e)
        if issues: print("remaining story issues:", issues)
    try: story = enforce_metadata(story, polish_metadata(story, notes))                      # 5. title / thumbnail text / description review
    except Exception as e: print("metadata polish skipped:", e); story = enforce_metadata(story)
    chars = {c["id"]: c for c in story["characters"] if c.get("id")}
    seed = random.randint(1, 10**6)  # one seed per video keeps the painted look consistent
    voice = pick_voice(st); n_sc = len(story["scenes"]); hero = make_hero(story, seed)
    state, clips, durs, bgs, bg_paths = {}, [], [], {}, []
    use3d = (os.getenv("STAGE_MODE") or "3d").lower() != "2d"
    stage = None
    if use3d:                                                                 # ONE consistent 3D set for the whole video; the camera moves through it
        try:
            stage = stage3d.Stage(story.get("location", "room"), story.get("palette", "day"), seed)
            sg = list(story.get("plan_signs") or []) + [x for sc in story["scenes"] for x in sc.get("signs", [])]
            stage.add_texts(list({str(x.get("text")).upper(): x for x in sg if isinstance(x, dict)}.values()))
            backdrop = OUT / "backdrop.jpg"; stage3d.render_backdrop(stage, backdrop)
        except Exception as e: print("3D stage failed, using painted backgrounds:", repr(e)[:200]); stage = None
    for i, sc in enumerate(story["scenes"]):
        aud, clip = OUT / f"s{i}.mp3", OUT / f"s{i}.mp4"; img = None
        if stage is not None: img = backdrop
        else:
            key_ = " ".join((sc.get("bg_prompt") or story.get("setting") or "a town").lower().split())
            if key_ in bgs: img = bgs[key_]
            elif len(bgs) >= env_int("MAX_BACKGROUNDS", 4): img = list(bgs.values())[i % len(bgs)]
            else:
                img = OUT / f"bg{len(bgs)}.jpg"; scene_background(f"{sc.get('bg_prompt') or story.get('setting', '')}. Setting: {story.get('setting', '')}. {STYLE}", img, seed); bgs[key_] = img
        bg_paths.append(img)
        rate = "+12%" if i == 0 else ("-4%" if i == n_sc - 1 else "+5%")   # punchy hook, slower final line
        words = asyncio.run(tts_words(sc["narration"], aud, voice, rate))
        sc["items"] = anim.resolve(sc, chars, state)
        make_clip(img, aud, words, sc["narration"], clip, i, sc, hero, stage); clips.append(clip); durs.append(duration(clip))
    lst = OUT / "list.txt"; lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    joined = OUT / "joined.mp4"; run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)])
    final = add_sound(joined, OUT / "final.mp4", story["style"].get("mood", "other"), sound_events(story, durs), seed)
    thumb = OUT / "thumb.jpg"
    try:
        k = best_thumb_scene(story["scenes"])
        anim.render_thumb(bg_paths[k], story["scenes"][k].get("items", []), story["thumb_text"], thumb, hero)
    except Exception as e:
        print("designed thumbnail failed, using a plain frame:", e)
        try: run(["ffmpeg", "-y", "-ss", "1.2", "-i", str(clips[0]), "-frames:v", "1", "-q:v", "2", str(thumb)])
        except Exception: thumb = None
    vid, privacy = upload(final, story, thumb) if os.getenv("YT_REFRESH_TOKEN") else (None, "not uploaded")
    used.append(story["title"]); USED.write_text(json.dumps(used))
    return {"title": story["title"], "url": f"https://youtube.com/shorts/{vid}" if vid else "", "privacy": privacy,
            "date": datetime.date.today().isoformat(), "ts": datetime.datetime.utcnow().isoformat(), "id": vid, "voice": voice,
            "style": story["style"], "hook": story["scenes"][0]["narration"][:100], "scenes": n_sc, "thumb": story["thumb_text"],
            "bg_fallbacks": IMG_STATS["fallback"], "img_errors": ", ".join(IMG_STATS["errors"])[:120], "experiment": experiment, "desc1": story["description"][:120], "hero": (story.get("hero_object") or "")[:60], "issues": len(issues)}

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
        if mode == "make" and os.getenv("YT_REFRESH_TOKEN") and os.getenv("QUOTA_LIMIT") != "0" and quota_left() < PER_VIDEO:
            msg = "Skipped: not enough YouTube quota left today. " + quota_line()
            notify("⏸ No video made. " + msg)
            st["runs"].append({"mode": mode, "ok": False, "time": now, "msg": msg}); st["runs"] = st["runs"][-50:]
            st["quota"] = dict(QUOTA); st["updated"] = now; STATUS.write_text(json.dumps(st, indent=1)); return
        if mode == "checkup": msg = checkup(st); notify("📊 Check-up\n" + msg)
        elif mode == "insights":
            from googleapiclient.discovery import build
            own_stats(build("youtube", "v3", credentials=creds()), st)
            try: update_rules(st, force=True)
            except Exception as e: print("rule update skipped:", e)
            msg = insights_text(st); notify(msg + "\n\n" + quota_line())
        else:
            v = make(st); st["videos"].append(v); st["last_voice"] = v.get("voice"); msg = f"{v['title']} ({v['privacy']})"
            notify(f"✅ Video done: {v['title']}\n{v['url']}\nPrivacy: {v['privacy']}\n🖼 Thumbnail: {v.get('thumb')}\n📝 {v.get('desc1')}\n🎭 Format: {v['style'].get('format')} | Hero: {v.get('hero') or 'none'}\n🎙 Voice: {v.get('voice', '?').replace('Neural', '')}\n{'⚠️ Image service was busy: ' + str(v['bg_fallbacks']) + ' background(s) were drawn locally. (' + str(v.get('img_errors')) + ')' + chr(10) if v.get('bg_fallbacks') else ''}🧠 {'Experiment' if v.get('experiment') else 'Playing to strengths'}: {v['style']['category']} / {v['style']['hook']} / {v['style']['ending']} / {v['style']['mood']}\n\n{quota_line()}")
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
