"""THE CREW. Four bots with four jobs, and nothing reaches YouTube until the BOSS says yes:
  WRITER   - the story and the narration lines (one clear SUBJECT, show-don't-tell, a real hook, a twist)
  DESIGNER - turns every line into a shot that literally shows what the line says (subject on screen, camera, acting, objects in hands)
  QA       - checks hook, subject, picture-vs-words match, story, detail and pacing, line by line
  BOSS     - compares drafts round by round, orders fixes, and finally checks the REAL rendered video before upload."""
import json, math, random, re, subprocess, time
import anim, stage3d, heroes

E = None   # the main engine module (set by engine.py)


def _call(prompt, tries=2):
    last = None
    for _ in range(tries):
        try: return E.llm(prompt)
        except Exception as e: last = e; time.sleep(2)
    raise last


def vocab():
    return f"""ANIMATION VOCABULARY (use only these words):
- action: {anim.ACTIONS} (use = arm raised showing/using the held object; talk = gesturing; think = hand on chin; walk/run move from x to x_to; shock = jumps back; shake = trembling; fall; vanish = fades away; point; cheer/jump)
- emotion: {anim.EMOTIONS}
- camera: {anim.CAMERAS} (orbit = camera circles ONE character; behind = over-the-shoulder; closeup = push into a face; punch = fast punch-in with a shake; crane = rises; dutch = tilted)
- shot: {anim.SHOTS} (hero = big floating close-up of the SUBJECT)
- props: {anim.PROPS} (chars[].prop = the object IN THEIR HAND; "hero" = the subject); ground_prop {{"type": "hero" or another prop, "x": 0.5}} stands on the floor
- impact: true = white flash + shake (max 3 per video, on the biggest shocks)"""


# ------------------------------------------------------------------ WRITER
def writer_bot(fmt, notes, used, experiment, orders=None, prev=None):
    n = E.SCENES; fix = ""
    if prev and orders: fix = "\nYOUR PREVIOUS DRAFT (keep what works):\n" + json.dumps(prev)[:6500] + "\nTHE BOSS ORDERS YOU TO FIX (do exactly this):\n- " + "\n- ".join(orders)
    return _call(f"""You are the WRITER on a professional YouTube Shorts crew: animated stories, marker-drawn 2D characters inside 3D sets, a narrator voice.
FORMAT FOR THIS VIDEO: "{fmt}" - {E.FORMATS[fmt]}
WHAT MAKES A SHORT WORK (all of it is required):
1. ONE CLEAR SUBJECT. The title names a subject (a camera, a mirror, a clock, a door...). It is the STAR: it is drawn big on screen and the whole story is about what it does. A story where the subject is only mentioned is a failure.
2. SHOW, DON'T TELL. Every line is something we can SEE happen (a flash, someone vanishing, a door opening), never an explanation.
3. HOOK in the first 10 seconds (first 4 lines): line 1 names the subject and the impossible thing, lines 2-4 show the first consequence.
4. INTERESTING = specific + escalating: concrete details (names, numbers, places), a rule with a catch, every line adds NEW information, stakes rise, a twist the viewer does not expect, and the last line leaves a dilemma for the comments.
5. Exactly {n} lines, 4-8 words each (about 2.5 seconds each), present tense, vivid verbs. The narrator describes; characters never speak.
6. Cast of 1-3 characters, unmistakable (different colour + hat). Define up to 3 PLACES (location + palette + the exact words on its signs/screens); the story may move between places like a real cartoon.
7. Hypothetical events are fiction: never invented science as fact, no misleading claims. Never default to a prison, laboratory, pink room or teal corridor.
STUDY WHAT WORKS (learn patterns, never copy a story): {notes or "no data yet"}
{"EXPERIMENT: choose a category, hook, ending and mood DIFFERENT from our recent videos." if experiment else "Lean on what scored best in OUR RESULTS."}
Do NOT repeat these titles: {used[-30:]}{fix}
Return JSON only: {{"title": "curiosity title under 60 characters naming the subject", "description": "2-3 sentences, the FIRST under 100 characters, no spoilers", "thumb_text": "2-4 ALL-CAPS words",
"tags": ["6-8 keywords"], "hashtags": ["#Shorts", "#specific"], "comment_question": "either/or question",
"logline": "WHO does WHAT with the SUBJECT and what goes wrong", "subject_name": "camera", "hero_kind": "one of {heroes.HERO_KINDS} or other", "hero_object": "what the subject looks like",
"story_rule": "what causes what and what never changes", "mood": "one of {E.MOODS}", "category": "one of {E.CATS}", "hook_type": "one of {E.HOOKS}", "ending_type": "one of {E.ENDS}", "held_object": "hero",
"characters": [{{"id": "leo", "color": "#2a4d9b", "accent": "#e63946", "hat": "cap", "glasses": false}}],
"places": [{{"location": "one of {stage3d.LOCATIONS}", "palette": "one of {list(stage3d.PALETTES)}", "signs": [{{"type": "one of {anim.SIGN_TYPES}", "text": "exact words"}}]}}],
"lines": ["{n} narration lines"]}}""")


def clean_script(script, fmt):
    script = dict(script) if isinstance(script, dict) else {}
    lines = [" ".join(str(l).split()) for l in (script.get("lines") if isinstance(script.get("lines"), list) else []) if str(l).strip()]
    if len(lines) < 8: raise RuntimeError(f"the writer returned only {len(lines)} lines")
    script["lines"] = lines[:E.SCENES + 3]
    script["characters"] = E._chars(script.get("characters")) or [{"id": "hero", "color": "#2a4d9b", "accent": "#e63946", "hat": "cap", "glasses": False}]
    places = []
    for p in (script.get("places") if isinstance(script.get("places"), list) else [])[:3]:
        if not isinstance(p, dict): continue
        sg = [({"type": "sign", "text": x} if isinstance(x, str) else x) for x in (p.get("signs") if isinstance(p.get("signs"), list) else [])]
        loc = str(p.get("location")).lower(); pal = str(p.get("palette")).lower()
        places.append({"location": loc if loc in stage3d.LOCATIONS else random.choice(stage3d.LOCATIONS), "palette": pal if pal in stage3d.PALETTES else random.choice(list(stage3d.PALETTES)),
                       "signs": [x for x in sg if isinstance(x, dict) and str(x.get("text") or "").strip()][:4]})
    script["places"] = places or [{"location": random.choice(stage3d.LOCATIONS), "palette": random.choice(list(stage3d.PALETTES)), "signs": []}]
    for k in ("title", "description", "thumb_text", "comment_question", "logline", "subject_name", "hero_object", "hero_kind", "story_rule", "held_object"): script[k] = str(script.get(k) or "")
    script["hero_kind"] = heroes.guess_kind(script["hero_kind"], script["hero_object"] + " " + script["subject_name"] + " " + script["title"])
    for k, opts in (("category", E.CATS), ("hook_type", E.HOOKS), ("ending_type", E.ENDS), ("mood", E.MOODS)): script[k] = str(script.get(k)).lower() if str(script.get(k)).lower() in opts else "other"
    script["format"] = fmt; script["tags"] = script["tags"] if isinstance(script.get("tags"), list) else []; script["hashtags"] = script["hashtags"] if isinstance(script.get("hashtags"), list) else ["#Shorts"]
    return script


# ------------------------------------------------------------------ DESIGNER
def designer_bot(script, orders=None, prev=None):
    n = len(script["lines"]); fix = ""
    if prev and orders: fix = "\nYOUR PREVIOUS SHOTS (keep what works):\n" + json.dumps(prev)[:6500] + "\nTHE BOSS ORDERS YOU TO FIX (do exactly this):\n- " + "\n- ".join(orders)
    return _call(f"""You are the DESIGNER on a professional YouTube Shorts crew. You turn each narration line into ONE shot.
SHOW EXACTLY WHAT THE LINE SAYS: if the line says the camera flashes we see the camera (shot "hero") and an impact flash; if someone vanishes the action is "vanish"; if a character holds, shows or uses the subject it is IN THEIR HAND (chars[].prop "hero", action "use").
THE SUBJECT ({script.get('subject_name') or 'the hero object'}) must be on screen in at least 60% of the shots: shot "hero" (big floating close-up), held in a hand, or on the floor (ground_prop "hero"). Shot 1 is a hero close-up.
Cuts come every ~2.5 seconds, so change the angle EVERY shot: never the same camera twice in a row, at least 6 different cameras, exactly one "orbit" (use it on the big reveal), "closeup" on faces for reactions, "behind" over-the-shoulder, "punch" + impact true on the biggest shocks, "crane" for a reveal.
Characters face the camera, x between 0.2 and 0.8. Vary actions and emotions so the story is ACTED, not just described.
Each shot has "visual" (what the viewer sees, max 14 words) and "place" (index 0-{len(script['places']) - 1}; stay in one place until the story moves).
{vocab()}
THE SCRIPT: {json.dumps(script)}{fix}
Return JSON only: {{"scenes": [{n} objects like {{"visual": "...", "place": 0, "camera": "push", "shot": "hero", "impact": false, "ground_prop": null, "chars": [{{"id": "{script['characters'][0]['id']}", "x": 0.4, "x_to": 0.6, "scale_to": 1.0, "action": "use", "emotion": "happy", "prop": "hero"}}]}}]}}""")


def build_story(script, design):
    ds = design.get("scenes") if isinstance(design, dict) else []; ds = ds if isinstance(ds, list) else []; first = script["characters"][0]["id"]; scenes = []
    for i, line in enumerate(script["lines"]):
        d = dict(ds[i]) if i < len(ds) and isinstance(ds[i], dict) else {}
        d["narration"] = line
        if not isinstance(d.get("chars"), list) or not d["chars"]: d["chars"] = [{"id": first, "x": 0.5, "action": "idle"}]
        scenes.append(d)
    story = {k: script.get(k) for k in ("title", "description", "thumb_text", "tags", "hashtags", "comment_question", "hero_object", "hero_kind", "story_rule", "held_object")}
    story.update(characters=script["characters"], scenes=scenes, setting=script.get("logline", ""))
    story = E.clean_story(story)
    for sc, d in zip(story["scenes"], scenes):
        try: sc["place"] = max(0, min(len(script["places"]) - 1, int(d.get("place", 0))))
        except Exception: sc["place"] = 0
        sc["impact"] = bool(d.get("impact")); sc["visual"] = str(d.get("visual") or "")[:140]
    story["places"] = script["places"]; story["plan_signs"] = script["places"][0].get("signs", [])
    story["style"] = {"category": script["category"], "hook": script["hook_type"], "ending": script["ending_type"], "mood": script["mood"], "format": script["format"]}
    story["subject_name"] = script.get("subject_name", ""); story["location"] = script["places"][0]["location"]; story["palette"] = script["places"][0]["palette"]
    story["hero_kind"] = script["hero_kind"]
    return E.autofix(story)


# ------------------------------------------------------------------ QA
def has_hero(sc): return sc["shot"] == "hero" or (sc.get("ground_prop") or {}).get("type") == "hero" or any(c.get("prop") == "hero" for c in sc["chars"])


def code_checks(story):
    sc = story["scenes"]; n = len(sc); words = sum(len(s["narration"].split()) for s in sc); runtime = words / 2.8 + 0.1 * n
    vis = sum(1 for s in sc if has_hero(s)) / max(1, n); blockers = list(E.validate_story(story))
    if not 26 <= runtime <= 58: blockers.append(f"runtime about {runtime:.0f}s: aim for 30-55 seconds")
    return {"scenes": n, "runtime_s": round(runtime), "subject_visible": round(vis, 2), "cameras": len({s["camera"] for s in sc}), "impacts": sum(1 for s in sc if s.get("impact"))}, blockers


def qa_bot(script, story):
    rows = "\n".join(f'{i + 1}. "{s["narration"]}" -> {s.get("visual", "")} [{s["camera"]}/{s["shot"]}; {[(c.get("action"), c.get("emotion"), c.get("prop")) for c in s["chars"]]}; subject on screen: {has_hero(s)}]' for i, s in enumerate(story["scenes"]))
    return _call(f"""You are the QA (checkup) bot on a professional YouTube Shorts crew. Be strict and specific. Title: "{story['title']}". Subject: {script.get('subject_name')}. Logline: {script.get('logline')}.
Score each 0-10: hook (do the first 4 lines grab attention in 10 seconds?), subject (is the subject clearly the star and visible?), alignment (does each shot show what its line says?), story (specific, escalating, a real twist, a dilemma at the end?), detail (is there enough visual detail?), pacing (cuts, variety, length).
List every scene whose picture does NOT match its line, with a concrete fix.
{rows}
Return JSON only: {{"scores": {{"hook": 0, "subject": 0, "alignment": 0, "story": 0, "detail": 0, "pacing": 0}}, "mismatches": [{{"scene": 1, "problem": "...", "fix": "..."}}], "issues": ["..."], "needs_more_detail": ["..."]}}""")


# ------------------------------------------------------------------ BOSS
def _score(qa, blockers):
    try:
        s = qa["scores"]; vals = [float(s[k]) for k in ("hook", "subject", "alignment", "story", "pacing")]; base = sum(vals) / len(vals)
        base = min(base, float(s.get("detail", base)) + 1.5)
    except Exception: base = 7.5
    return round(max(0.0, base - 0.8 * len(blockers)), 1)


def boss_bot(script, story, qa, metrics, blockers, history):
    score = _score(qa, blockers); prev = history[-1]["score"] if history else None
    d = None
    try:
        d = _call(f"""You are the BOSS (executive producer) of a professional YouTube Shorts crew. You decide whether this draft is good enough to render and upload. Be strict.
THE BAR: a clear subject that is the star and on screen, a hook in 10 seconds, pictures that match the words line by line, an interesting escalating story with a twist, smooth varied camera, enough detail.
Title: "{story['title']}" | metrics: {json.dumps(metrics)} | automatic blockers: {json.dumps(blockers)}
QA report: {json.dumps(qa)[:3500]}
Previous round score: {prev}. This round's computed score: {score}. Compare with the previous round and say whether it improved.
Approve ONLY if there are no blockers and hook, subject, alignment and story are each 7 or more. Otherwise REVISE and give short, concrete orders: the writer fixes words/story, the designer fixes pictures/shots.
Return JSON only: {{"decision": "approve or revise", "improved": true, "reason": "one sentence", "writer_orders": ["..."], "designer_orders": ["..."]}}""")
    except Exception as e: print("boss LLM failed, deciding by the numbers:", e)
    d = d if isinstance(d, dict) else {}
    approve = str(d.get("decision", "")).lower().startswith("approve") if d else score >= 7.0
    if blockers: approve = False                                    # the boss can never approve a draft that breaks a hard rule
    orders_w = [str(x) for x in (d.get("writer_orders") or [])][:6]; orders_d = [str(x) for x in (d.get("designer_orders") or [])][:8]
    for b in blockers:                                              # words problems go to the writer, picture problems to the designer
        (orders_w if any(k in b for k in ("runtime", "lines too long", "line 1", "hook")) else orders_d).append("FIX: " + b)
    for m in (qa or {}).get("mismatches", [])[:6] if isinstance(qa, dict) else []:
        try: orders_d.append(f"scene {m['scene']}: {m['problem']} -> {m['fix']}")
        except Exception: pass
    return {"decision": "approve" if approve else "revise", "score": score, "reason": str(d.get("reason") or ("approved by the numbers" if approve else "needs work"))[:220], "writer_orders": orders_w, "designer_orders": orders_d}


def run_crew(fmt, notes, used, experiment, max_rounds=3):
    history, best, orders_w, orders_d, script, design = [], None, None, None, None, None
    for rnd in range(1, max_rounds + 1):
        if script is None or orders_w:
            try: script = clean_script(writer_bot(fmt, notes, used, experiment, orders_w, script), fmt)
            except RuntimeError as e:                                       # the free AI returned too few lines: ask once more, firmly
                print("writer retry:", e)
                script = clean_script(writer_bot(fmt, notes, used, experiment, [f"Return EXACTLY {E.SCENES} narration lines in the lines list, 4-8 words each ({e})"], None), fmt)
        try: design = designer_bot(script, orders_d, design)
        except Exception as e: print("DESIGNER bot failed, the guardrails will design the shots:", e); design = {"scenes": []}
        story = build_story(script, design)
        try: qa = qa_bot(script, story)
        except Exception as e: print("QA bot failed:", e); qa = {}
        metrics, blockers = code_checks(story); boss = boss_bot(script, story, qa, metrics, blockers, history)
        history.append({"round": rnd, "score": boss["score"], "decision": boss["decision"], "reason": boss["reason"], "blockers": blockers[:4], "metrics": metrics})
        print(f"crew round {rnd}: score {boss['score']} -> {boss['decision']} ({boss['reason']})")
        if best is None or boss["score"] > best[0]: best = (boss["score"], story, rnd, boss["decision"] == "approve")
        if boss["decision"] == "approve": break
        orders_w, orders_d = boss["writer_orders"], boss["designer_orders"]; time.sleep(1)
    score, story, rnd, approved = best
    return story, {"history": history, "best_score": score, "best_round": rnd, "approved": approved}


# ------------------------------------------------------------------ BOSS, FINAL CHECK OF THE REAL VIDEO
def _stderr(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stderr


def final_gate(story, video, durs, dbg, crew_log, work):
    """Checks the finished video itself: length, frozen frames, loudness, captions vs faces, and (with a Gemini key) whether the pictures match the words."""
    reasons, warns, vision, d = [], [], None, E.duration(video)
    if not 22 <= d <= 62: reasons.append(f"video length {d:.0f}s (needs 22-62 s)")
    fr = [float(x) for x in re.findall(r"freeze_duration: ([0-9.]+)", _stderr(["ffmpeg", "-i", str(video), "-vf", "freezedetect=n=-60dB:d=0.8", "-an", "-f", "null", "-"]))]
    if sum(fr) > 1.5: reasons.append(f"{sum(fr):.1f}s of frozen, non-moving frames")
    m = re.findall(r"I:\s+(-?[0-9.]+) LUFS", _stderr(["ffmpeg", "-i", str(video), "-af", "ebur128", "-vn", "-f", "null", "-"])); loud = float(m[-1]) if m else None
    if loud is not None and not -26 <= loud <= -8: warns.append(f"audio level {loud:.0f} LUFS")
    touches = sum(1 for box, rects, _, _ in (dbg or []) if box and any(anim._overlap(box, r, 0) for r in rects))
    if touches > 3: reasons.append(f"captions touched a face in {touches} frames")
    if not crew_log.get("approved") and crew_log.get("best_score", 10) < 6.5: reasons.append(f"the crew never got the script above 6.5/10 (best {crew_log.get('best_score')})")
    try:
        sc = story["scenes"]; idx = sorted(set(round(i * (len(sc) - 1) / 5) for i in range(6))); t = 0.0; starts = []
        for x in durs: starts.append(t); t += x
        paths = []
        for k, i in enumerate(idx):
            p = work / f"gate{k}.jpg"; subprocess.run(["ffmpeg", "-y", "-ss", f"{starts[i] + min(1.0, durs[i] / 2):.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=360:-1", "-q:v", "4", str(p)], check=True, capture_output=True); paths.append(p)
        lines = "\n".join(f'Frame {k + 1}: narration "{sc[i]["narration"]}"' for k, i in enumerate(idx))
        vision = E.llm_vision(f"""You are the BOSS of an animation crew checking frames of a finished YouTube Short before upload. The subject of the video is: {story.get('subject_name') or story.get('hero_object')}.
For each frame, does the picture match its narration line, and is the subject (or a character acting the line) clearly visible? Also note cropped faces, unreadable text or anything confusing.
{lines}
Return JSON only: {{"match": 0, "subject_visible": true, "problems": ["..."]}} (match = 0-10 how well the pictures match the words)""", paths)
        if isinstance(vision, dict):
            if vision.get("subject_visible") is False or float(vision.get("match", 10)) < 5: reasons.append(f"the pictures do not match the narration (match {vision.get('match')}/10): " + "; ".join(map(str, vision.get("problems", [])))[:160])
            elif vision.get("problems"): warns.append("; ".join(map(str, vision["problems"]))[:160])
    except Exception as e: print("vision check skipped:", str(e)[:120])
    return {"approved": not reasons, "reasons": reasons, "warnings": warns, "vision": vision, "metrics": {"length_s": round(d, 1), "freeze_s": round(sum(fr), 1), "loudness": loud, "caption_touches": touches}}
