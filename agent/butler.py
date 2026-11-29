#!/usr/bin/env python3
"""
Doomvigil - Precious's Hacksgiving 2026 entry. Doomvigil is the checked public name, picked by Precious 2026-11-29.

A personal agent that holds her real Doomsday clip pool, serves the day's drop
named by creator + description in HER countdown, and frame-checks the actual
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
import argparse, json, math, os, subprocess, sys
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
    png = frames_dir / (path.stem + ".png")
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
                description=entry["description"], video_filename=entry["video_filename"])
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
    """Render the demo page (web/index.html) from the latest serve result."""
    frame_img = ""
    if served_ev and served_ev.get("frame"):
        frame_img = f"frames/{Path(served_ev['frame']).name}"
    refusal_html = ""
    if refusal_ev:
        refusal_html = (f'<section class="refusal"><h2>Refused — not served</h2>'
                        f"<p>{refusal_ev['video_filename']}: {refusal_ev['reason']}</p></section>")
    pick_html = "<p>No clip could be served today.</p>"
    if served_ev:
        pick_html = (f"<p class='pick'>{served_ev['creator']}</p>"
                     f"<p class='desc'>{served_ev['description']}</p>"
                     + (f"<img src='{frame_img}' alt='Real frame extracted from today's clip'>" if frame_img else ""))
    html = PAGE.format(doom=doom_label(d), date=d.isoformat(), pick=pick_html, refusal=refusal_html)
    (ROOT / "web" / "index.html").write_text(html, encoding="utf-8")

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Doomvigil — Doomsday Countdown Butler</title>
<style>
 body{{font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;margin:0;padding:24px}}
 main{{max-width:640px;margin:0 auto}}
 h1{{font-size:2.2rem;margin:.2em 0}} .date{{color:#8b949e}}
 .pick{{font-size:1.4rem;font-weight:600}} img{{width:100%;border-radius:12px;margin-top:12px}}
 .refusal{{border:1px solid #f85149;border-radius:12px;padding:12px 16px;margin-top:20px}}
 .refusal h2{{color:#f85149;font-size:1.1rem;margin:.2em 0}}
</style></head><body><main>
<p class="date">{date}</p><h1>{doom}</h1>
{pick}
{refusal}
</main></body></html>"""

def make_blank(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:size=320x240:rate=10",
                    "-t", "3", "-y", str(path)], capture_output=True, check=True)

def demo(d: date):
    print("=== DEMO: serve the day's pick ===")
    serve(d)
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
