# Doomvigil

**Doomvigil** — a Doomsday countdown butler. The name passed the Phase 6 name check and was picked by Precious on 2026-11-29. Live on a Fly.io Sprite: https://doomvigil-b66kt.sprites.app

**Hacksgiving 2026 (Fly.io) entry — Precious Azuka.** A personal agent that
lives on a Fly.io Sprite, holds her real Doomsday clip pool, and serves the
day's drop — checked, named her way, and logged.

## What it is

Precious is running a 30-day countdown to *Avengers: Doomsday* (in cinemas
Fri 18 Dec 2026): one saved edit dropped per day from her pool of clips. Her
rules are specific:

- **She counts DOWN.** Film day is "1 day to Doom", the day before is 2, and
  so on (30 Nov 2026 = 19). Never forward "Day N" numbers.
- **Picks are named by creator + what the clip is** — never by number alone.
- **A clip is only served after its actual file is checked.** A blank video
  was once delivered to her as "done" — twice. So the butler extracts a real
  frame from the file before serving; a blank or corrupt file is **refused**,
  the refusal is logged, and the next unserved clip is offered and checked
  instead.

## How it works

- `manifest.json` — the pool: 74 active clips (76 saved, #4 and #10 removed
  by Precious), each with number, creator handle, description, source URL and
  the exact on-disk video filename. Built by `build_manifest.py` from
  `doomsday-challenge/saved-tiktok-links.md` + the `videos/` folder.
- `schedule.json` — the dated drop queue transcribed from
  `doomsday-challenge/drop-queue.md`, including her pins (e.g. #68 @jcfu7ure
  pinned to Sun 13 Dec 2026).
- `agent/butler.py` — the agent. Python stdlib only; ffmpeg/ffprobe via
  subprocess. No pip dependencies, no LLM, no API key for the agent itself.
  - Countdown: `(18 Dec 2026 − date) + 1`.
  - Frame check: ffprobe duration → ffmpeg extracts one frame at ~40% as a
    grayscale PGM → pure-Python mean/stdev over the pixels. A frame with
    mean < 3 or stdev < 2 is blank/solid → FAIL. Corrupt/unreadable → FAIL.
  - Every serve and refusal is appended to `logs/served.jsonl` and
    `logs/served-log.md`.
- `agent/github_connector.py` — the GitHub connector integration. Locally it
  is a stub that writes the same log to disk; on the Sprite, the identical
  log is committed to GitHub through the Sprites GitHub connector gateway
  (credential never enters the Sprite). This is the entry's required
  "≥1 Sprites connector" usage. Steps are spelled out in the module.
- `web/` — the demo surface: `index.html` (regenerated on every serve) with
  the days-to-Doom headline, today's pick by creator + description, the real
  extracted frame, and a refusal panel when a check fails.

## Run it locally

```bash
python3 build_manifest.py                      # rebuild manifest.json from the source list
python3 agent/butler.py countdown --date 2026-11-30   # -> "19 days to Doom"
python3 agent/butler.py serve --date 2026-11-30       # serve that date's scheduled drop
python3 agent/butler.py check /path/to/clip.mp4       # frame-check one file
python3 agent/butler.py demo --date 2026-11-30        # serve + blank-file refusal demo
python3 agent/serve_page.py 8765                      # demo page at http://127.0.0.1:8765
```

Pool videos are read from `../doomsday-challenge/videos/` by default; set
`BUTLER_VIDEO_DIR` to point elsewhere (on the Sprite: the uploaded clips
folder).

## How it runs on a Sprite

See **SPRITE-SETUP.md** for the ordered deploy steps. In short: the Sprite is
the butler's own persistent Linux computer — the pool manifest, schedule,
logs and a small set of real clips live as files on its disk (a Sprite's
processes die on cold stop; files survive), its public HTTPS URL wakes it,
and each request runs the serve flow for the real date. It sleeps free the
rest of the day — exactly the shape Sprites are built for: a daily ritual
agent that is awake for seconds a day. Served/refusal logs are committed back
to GitHub via the GitHub connector, so the record lives outside the Sprite
too.

## Demo

See **DEMO-SCRIPT.md** (60–90 seconds: serve a good clip, feed it a blank
file, watch the refusal, show the log). The blank file used in the demo
(`assets/blank-test.mp4`) is a real blank mp4 created with ffmpeg — staging
is disclosed in the script, never faked.
