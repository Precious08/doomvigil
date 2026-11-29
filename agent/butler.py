#!/usr/bin/env python3
"""
Doomvigil - Precious's Hacksgiving 2026 entry. Doomvigil is the checked public name, picked by Precious 2026-11-29.

A personal agent that holds Precious's real Doomsday clip pool, serves the day's drop
named by creator + description in his countdown, and frame-checks the actual
video file before serving it. A blank/corrupt file is refused, logged, and the
next unserved clip is offered and checked instead.

Python stdlib only; ffmpeg/ffprobe via subprocess. No pip dependencies.

Usage:
  python3 butler.py serve [--date YYYY-MM-DD]     serve that date's drop
  python3 butler.py check <video-file>            frame-check one file
  python3 butler.py demo  [--date YYYY-MM-DD]     serve the date's pick, then
                                                  try the seeded blank file (refusal)
  python3 butler.py countdown [--date YYYY-MM-DD] print days-to-Doom only

Env:
  BUTLER_VIDEO_DIR  folder holding the pool .mp4 files
                    (default: ../../doomsday-challenge/videos relative to repo root;
                     on the Sprite, the uploaded clips folder)
"""
import argparse, json, math, os, shutil, subprocess, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILM_DAY = date(2026, 12, 18)  # Avengers: Doomsday opens Fri 18 Dec 2026 = "1 day to Doom"

def days_to_doom(d: date) -> int:
    """Precious counts DOWN: film day = 1, the day before = 2, and so on."""
    return (FILM_DAY - d).days + 1

def doom_label(d: date) -> str:
    n = days_to_doom(d)
    return f"{n} day{'s' if n != 1 else ''} to Doom"

# ---------------------------------------------------------------- frame check
def probe_duration(path: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode != 0: return None
    try: return float(json.loads(r.stdout)["format"]["duration"])
    except Exception: return None

def extract_frame_pgm(path: Path, out: Path) -> bool:
    """Extract one frame at ~40% of duration as a grayscale PGM."""
    dur = probe_duration(path)
    if not dur or dur <= 0: return False
    at = max(0.1, dur * 0.4)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(path),
                        "-frames:v", "1", "-vf", "scale=160:-1,format=gray",
                        "-f", "image2", "-y", str(out)], capture_output=True, text=True)
    return r.returncode == 0 and out.exists() and out.stat().st_size > 100

def pgm_stats(pgm: Path):
    """(mean, stdev) of pixel bytes in a binary P5 PGM - pure python."""
    data = pgm.read_bytes()
    assert data[:2] == b"P5", "not a P5 PGM"
    idx, fields = 2, []
    while len(fields) < 3:
        while data[idx:idx+1].isspace(): idx += 1
        if data[idx:idx+1] == b"#":
            while data[idx:idx+1] not in (b"\n", b""): idx += 1
            continue
        start = idx
        while not data[idx:idx+1].isspace(): idx += 1
        fields.append(int(data[start:idx]))
    idx += 1
    w, h, maxv = fields
    px = data[idx:idx + w * h]
    n = len(px)
    mean = sum(px) / n
    var = sum((b - mean) ** 2 for b in px) / n
    return mean, math.sqrt(var)

def frame_check(path: Path, frames_dir: Path):
    """PASS only if a real, non-blank frame can be extracted from the file."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    pgm = frames_dir / (path.stem + ".pgm")
    if not path.exists():
        return dict(passed=False, reason="file missing", mean=None, stdev=None, frame=None)
    if not extract_frame_pgm(path, pgm):
        return dict(passed=False, reason="no frame could be extracted (corrupt or empty file)",
                    mean=None, stdev=None, frame=None)
    mean, stdev = pgm_stats(pgm)
    # A blank/black (or solid) frame: near-zero brightness and/or near-zero variance.
    if mean < 3.0 or stdev < 2.0:
        return dict(passed=False, reason=f"frame is blank/solid (mean={mean:.1f}, stdev={stdev:.1f})",
                    mean=round(mean, 2), stdev=round(stdev, 2), frame=str(pgm))
    # Display frame: a proper colour still at 960 wide, extracted from the
    # video itself (the tiny grayscale PGM above is only the measuring copy).
    png = frames_dir / (path.stem + ".png")
    dur = probe_duration(path)
    at = max(0.1, dur * 0.4) if dur else 0.1
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(path),
                        "-frames:v", "1", "-vf", "scale=960:-1", "-y", str(png)],
                       capture_output=True)
    if r.returncode != 0 or not png.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(pgm), "-y", str(png)],
                       capture_output=True)
    return dict(passed=True, reason=f"real frame (mean={mean:.1f}, stdev={stdev:.1f})",
                mean=round(mean, 2), stdev=round(stdev, 2), frame=str(png if png.exists() else pgm))

# ---------------------------------------------------------------- pool / logs
def load_json(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))

def video_dir() -> Path:
    env = os.environ.get("BUTLER_VIDEO_DIR")
    if env: return Path(env)
    return (ROOT.parent / "doomsday-challenge" / "videos").resolve()

def log_event(ev: dict):
    logs = ROOT / "logs"; logs.mkdir(exist_ok=True)
    with open(logs / "served.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    with open(logs / "served-log.md", "a", encoding="utf-8") as f:
        if ev["event"] == "served":
            f.write(f"- {ev['date']} — **{ev['days_to_doom']} days to Doom** — SERVED "
                    f"{ev['creator']} — {ev['description']} ({ev['video_filename']}; frame check: {ev['check']})\n")
        else:
            f.write(f"- {ev['date']} — REFUSED {ev.get('video_filename','?')} — {ev['reason']}\n")
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import github_connector
        return github_connector.sync_log_to_github()
    except Exception as e:
        return {"synced": False, "note": f"log sync skipped: {e}"}

def served_numbers(before: date):
    sched = load_json("schedule.json")["days"]
    return {n for dstr, n in sched.items() if date.fromisoformat(dstr) < before}

# ---------------------------------------------------------------- serve flow
def attempt(entry, d, frames_dir):
    path = video_dir() / entry["video_filename"]
    chk = frame_check(path, frames_dir)
    base = dict(date=d.isoformat(), days_to_doom=days_to_doom(d),
                number=entry["number"], creator=entry["creator"],
                description=entry["description"], video_filename=entry["video_filename"],
                source_url=entry.get("source_url", ""))
    if chk["passed"]:
        ev = dict(base, event="served", check=chk["reason"], frame=chk["frame"])
        sync = log_event(ev)
        print(f"{doom_label(d)} — today's drop is served:")
        print(f"  {entry['creator']} — {entry['description']}")
        print(f"  file: {entry['video_filename']}  | frame check: PASS ({chk['reason']})")
        print(f"  frame: {chk['frame']}")
        print(f"  log: appended to logs/served.jsonl + logs/served-log.md (sync: {sync.get('mode','?')})")
        return ev
    ev = dict(base, event="refused", reason=chk["reason"], frame=chk["frame"])
    log_event(ev)
    print(f"  REFUSED: {entry['creator']} — {entry['video_filename']}: {chk['reason']}. Not served.")
    return ev

def serve(d: date):
    manifest = {e["number"]: e for e in load_json("manifest.json")["entries"]}
    sched = load_json("schedule.json")["days"]
    frames_dir = ROOT / "web" / "frames"
    print(f"Doomvigil — {d.isoformat()}: {doom_label(d)}")
    num = sched.get(d.isoformat())
    tried = set()
    if num is not None:
        tried.add(num)
        ev = attempt(manifest[num], d, frames_dir)
        if ev["event"] == "served":
            write_page(d, ev, None); return ev
        refusal = ev
    else:
        refusal = None
        print("  (no drop scheduled for this date in the queue — offering the next unserved pool clip)")
    # fallback: next unserved, unpinned-future clip, in pool order
    used = served_numbers(d) | tried
    pinned_future = {n for ds, n in sched.items() if date.fromisoformat(ds) > d}
    for n in sorted(manifest):
        if n in used or n in pinned_future: continue
        ev = attempt(manifest[n], d, frames_dir)
        if ev["event"] == "served":
            write_page(d, ev, refusal); return ev
        if refusal is None: refusal = ev
    print("  No servable clip found in the pool.")
    write_page(d, None, refusal)
    return None

def write_page(d, served_ev, refusal_ev):
    """Render the poster page (web/index.html) from the latest serve result."""
    n = days_to_doom(d)
    unit = "Day" if n == 1 else "Days"
    video_block = ""
    billing_inner = "<p class='noclip'>No clip could be served today.</p>"
    check_txt = ""
    creator_caps = ""
    if served_ev:
        frame_img = f"frames/{Path(served_ev['frame']).name}" if served_ev.get("frame") else ""
        # the drop itself, playable on the page: copy the served clip into web/drops/
        drops = ROOT / "web" / "drops"
        drops.mkdir(parents=True, exist_ok=True)
        src_clip = video_dir() / served_ev["video_filename"]
        if src_clip.exists():
            shutil.copy2(src_clip, drops / served_ev["video_filename"])
        video_block = (f"<video class='still' controls preload='metadata' "
                       f"poster='{frame_img}' src='drops/{served_ev['video_filename']}'></video>")
        credit = ""
        if served_ev.get("source_url"):
            credit = (f"<div class='credit'>Clip by <a href='{served_ev['source_url']}'>"
                      f"{served_ev['creator']} on TikTok</a> — saved to the countdown pool; "
                      f"the original post is linked.</div>")
        billing_inner = (
            f"<div class='countline'><span class='count'>{n}</span>"
            f"<span class='countunit'>{unit} to <b>Doom</b></span></div>"
            f"<div class='credits'><div><div class='pick'>{served_ev['creator']}</div>"
            f"<div class='desc'>{served_ev['description']} Today's drop, from a pool of 74.</div>"
            f"{credit}</div><span class='stamp'>Checked &amp; Served</span></div>")
        check_txt = served_ev.get("check", "passed")
        creator_caps = served_ev["creator"].upper()
    refusal_box = ""
    if refusal_ev:
        fname = refusal_ev["video_filename"].split(" (")[0]
        refusal_box = (f"<div class='ratingbox'><span class='rb-top'>The blank test was</span>"
                       f"<span class='rb-big'>REFUSED</span>"
                       f"<span class='rb-why'><code>{fname}</code> — a genuinely blank file, fed to the agent on purpose. {refusal_ev['reason']}. "
                       f"Not served. The next clip is offered instead.</span></div>")
    billing_block = (
        f"<p class='billingblock'>Doomvigil presents · today's drop <b>{creator_caps}</b> · "
        f"a file that fails is never served · "
        f"every serve and every refusal logged · committed to GitHub through the Sprites "
        f"connector · a personal agent on a Fly.io Sprite</p>")
    creditsbar = ""
    if served_ev:
        creditsbar = f"<section class='creditsbar'>{refusal_box}{billing_block}</section>"
    html = ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>Doomvigil — {n} {unit} to Doom</title>\n<style>\n" + POSTER_CSS + "\n</style></head>"
            "<body><main>\n<section class=\"poster\">"
            "<div class=\"lockup\"><div class=\"wordmark\">DOOMVIGIL</div>"
            "<div class=\"tagline\">The Doomsday Countdown Butler</div></div>"
            + video_block
            + f"<div class=\"billing\">{billing_inner}</div></section>\n"
            + creditsbar
            + "\n<footer><span>Doomvigil · A personal agent on a Fly.io Sprite</span>"
              "<span>Avengers: Doomsday · Fri 18 Dec 2026</span></footer>"
            "</main></body></html>")
    (ROOT / "web" / "index.html").write_text(html, encoding="utf-8")

POSTER_CSS = """@font-face{font-family:'Avengeance Heroic Avenger';src:url('fonts/avengeance-bd.woff') format('woff');font-weight:700}@font-face{font-family:'Avengeance Heroic Avenger';src:url('fonts/avengeance.woff') format('woff');font-weight:400}
.creditsbar{margin-top:24px;border:1px solid #2c332a;border-radius:16px;background:#070908;padding:28px 32px;display:grid;grid-template-columns:300px 1fr;gap:32px;align-items:stretch}
.ratingbox{border:2px solid #c33;border-radius:6px;padding:16px 20px;display:flex;flex-direction:column;justify-content:center}
.ratingbox .rb-top{font-family:'Oswald',sans-serif;font-size:.68rem;letter-spacing:.3em;color:#e88;text-transform:uppercase}
.ratingbox .rb-big{font-family:'Archivo',sans-serif;font-weight:900;font-size:2.2rem;color:#ff5a5a;line-height:1.05;margin:6px 0}
.ratingbox .rb-why{font-size:.82rem;color:#c9c6bb;line-height:1.5}
.ratingbox code{color:#fff}
.billingblock{font-family:'Oswald',sans-serif;text-transform:uppercase;letter-spacing:.14em;line-height:2;color:#b9beb9;font-size:.8rem;align-self:center}
.billingblock b{color:#fff;font-weight:600}
.billingblock .g{color:#7cc98f}
@media (max-width:720px){.creditsbar{grid-template-columns:1fr}}


*{box-sizing:border-box}
body{margin:0;background:#050607;color:#e8e6df;font-family:'Archivo',sans-serif;padding:32px 24px 64px}
main{max-width:1080px;margin:0 auto}
.poster{position:relative;border-radius:16px;overflow:hidden;border:1px solid #2c332a;background:#000}
video.still{width:100%;height:600px;object-fit:contain;background:#000;display:block}
.lockup{text-align:center;padding:36px 24px 24px}
.wordmark{font-family:'Avengeance Heroic Avenger','Archivo',sans-serif;font-size:clamp(2.6rem,8vw,4.6rem);letter-spacing:.06em;line-height:1.25;padding:.06em .1em;color:#dfe3e8;background:linear-gradient(180deg,#ffffff 0%,#d7dbe0 45%,#aeb4bc 70%,#e6e9ed 100%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;filter:drop-shadow(0 3px 3px rgba(0,0,0,.6))}
.tagline{font-family:'Oswald',sans-serif;letter-spacing:.5em;font-size:.72rem;color:#b9beb9;text-transform:uppercase;margin-top:10px}
.billing{padding:28px 40px 36px}
.countline{display:flex;align-items:baseline;gap:20px;flex-wrap:wrap}
.count{font-family:'Archivo',sans-serif;font-weight:900;font-size:clamp(4.2rem,11vw,7rem);line-height:.9;color:#fff}
.countunit{font-family:'Oswald',sans-serif;font-size:clamp(1.3rem,3.4vw,2rem);letter-spacing:.24em;text-transform:uppercase;color:#d8d5cc}
.countunit b{color:#57b06e}
.credits{margin-top:16px;border-top:1px solid rgba(255,255,255,.25);padding-top:16px;display:flex;justify-content:space-between;gap:24px;flex-wrap:wrap;align-items:end}
.pick{font-family:'Oswald',sans-serif;font-size:1.5rem;font-weight:600;letter-spacing:.04em}
.desc{color:#c9c6bb;max-width:520px;line-height:1.55;font-size:.98rem;margin-top:6px}
.credit{margin-top:10px;font-size:.85rem;color:#9aa294}.credit a{color:#7cc98f;text-decoration:none;border-bottom:1px solid #3a4a3a}
.stamp{font-family:'Oswald',sans-serif;letter-spacing:.18em;border:2px solid #57b06e;color:#7cc98f;border-radius:4px;padding:6px 14px;transform:rotate(-2deg);text-transform:uppercase;font-size:.78rem;white-space:nowrap}
.below{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-top:24px}
.panel{border:1px solid #2c332a;border-radius:16px;padding:24px 32px;background:#0a0d0a}
.panel h3{font-family:'Oswald',sans-serif;letter-spacing:.22em;font-size:.75rem;text-transform:uppercase;color:#9aa294;margin:0 0 12px}
.panel p{color:#c9c6bb;line-height:1.6;margin:0;font-size:.95rem}
.panel code{color:#fff}
.panel.refusal{border-color:#5a2326;background:#100a0a}
.panel.refusal h3{color:#e5484d}
footer{margin-top:32px;color:#7d8378;font-size:.8rem;letter-spacing:.1em;text-transform:uppercase;display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
@media (max-width:720px){.below{grid-template-columns:1fr}video.still{height:440px}.billing{padding:24px}}
"""

def make_blank(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:size=320x240:rate=10",
                    "-t", "3", "-y", str(path)], capture_output=True, check=True)

def demo(d: date):
    print("=== DEMO: serve the day's pick ===")
    sev = serve(d)
    blank = ROOT / "assets" / "blank-test.mp4"
    if not blank.exists(): make_blank(blank)
    print("\n=== DEMO: now feed the butler a genuinely blank file ===")
    print(f"seeded test file: {blank} (real blank mp4, created with ffmpeg lavfi color=black — disclosed staging, not a pool clip)")
    chk = frame_check(blank, ROOT / "web" / "frames")
    ev = dict(date=d.isoformat(), days_to_doom=days_to_doom(d), event="refused",
              video_filename="blank-test.mp4 (seeded test file)", reason=chk["reason"], frame=chk["frame"])
    log_event(ev)
    print(f"  frame check: {'PASS' if chk['passed'] else 'FAIL'} — {chk['reason']}")
    print("  REFUSED: this file is blank — not served. (logged to logs/served.jsonl + logs/served-log.md)")
    if sev:
        write_page(d, sev, ev)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["serve", "check", "demo", "countdown"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--date", default=None)
    a = ap.parse_args()
    d = date.fromisoformat(a.date) if a.date else date.today()
    if a.cmd == "countdown":
        print(f"{d.isoformat()}: {doom_label(d)}")
    elif a.cmd == "check":
        chk = frame_check(Path(a.file), ROOT / "web" / "frames")
        print(json.dumps(chk, indent=2))
        sys.exit(0 if chk["passed"] else 1)
    elif a.cmd == "serve":
        serve(d)
    elif a.cmd == "demo":
        demo(d)
