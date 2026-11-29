"""Checks Telegram for commands from YOU and starts the right workflow. Runs every ~5 minutes via listen.yml."""
import os, requests

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT = str(os.environ["TELEGRAM_CHAT_ID"])
API = f"https://api.telegram.org/bot{TOKEN}"
HELP = ("Commands:\nmake - make and post a new video\nstatus - get a check-up on views\nhelp - this list\n\n"
        "Replies can take up to ~10 minutes to start.")

def say(text):
    requests.post(f"{API}/sendMessage", json={"chat_id": CHAT, "text": text}, timeout=30)

def dispatch(mode):
    r = requests.post(
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/make-video.yml/dispatches",
        headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"},
        json={"ref": os.environ.get("GITHUB_REF_NAME", "main"), "inputs": {"mode": mode}}, timeout=30)
    return r.status_code == 204, f"{r.status_code} {r.text[:150]}"

def main():
    ups = requests.get(f"{API}/getUpdates", params={"timeout": 0}, timeout=30).json().get("result", [])
    if not ups: return
    # confirm everything we just read so it is never handled twice
    requests.get(f"{API}/getUpdates", params={"offset": ups[-1]["update_id"] + 1, "timeout": 0}, timeout=30)
    cmds = []
    for u in ups:
        m = u.get("message") or {}
        if str(m.get("chat", {}).get("id")) != CHAT: continue  # ignore everyone but you
        t = (m.get("text") or "").strip().lower().lstrip("/").split("@")[0]
        if t: cmds.append(t)
    done = set()
    for c in cmds:
        if c in done: continue
        done.add(c)
        if c in ("make", "video", "go"):
            ok, info = dispatch("make")
            say("🎬 Got it! Making a video now. I'll text you when it's done." if ok else f"❌ Couldn't start: {info}")
        elif c in ("status", "checkup", "check"):
            ok, info = dispatch("checkup")
            say("📊 Checking your channel..." if ok else f"❌ Couldn't start: {info}")
        elif c in ("help", "start"):
            say(HELP)
        else:
            say("I don't know that one.\n\n" + HELP)

if __name__ == "__main__": main()

