# Doomvigil

**My personal agent for the Doomsday countdown — it serves the day's drop, and it checks the clip before it serves it.**

Live: https://doomvigil-b66kt.sprites.app
Built by Precious Azuka for Hacksgiving 2026 (Fly.io Sprites).

## What this is

I'm counting down to *Avengers: Doomsday* (in cinemas Fri 18 Dec 2026) with one saved edit dropped per day from my pool of 74 clips. Doomvigil is the agent I put in charge of that countdown. It lives on a Fly.io Sprite — its own persistent little computer — and every day it:

- Counts **down**, my way: film day is "1 day to Doom", the day before is 2. Never forward day numbers.
- Serves the day's drop **by creator and what the clip is** — never by number alone.
- **Checks the actual video file before serving it.** It extracts a real frame from the file and measures it. A blank or corrupt file is refused, the refusal is logged, and the next clip is offered and checked instead.

## Why the check exists

A blank video once went out as a finished drop — twice. So in my countdown, nothing is served on trust. Doomvigil proves the file is good first, and it shows its proof: the frame it extracted is on the page, next to the pick.

## How it works

- `manifest.json` — my pool: 74 active clips (76 saved; I removed 2), each with its creator, description, source link and exact video filename.
- `schedule.json` — my drop queue by date, including my pins (for example, @jcfu7ure's edit is pinned to Sun 13 Dec 2026).
- `agent/butler.py` — the agent. Python standard library only; ffmpeg/ffprobe do the video work. No pip dependencies, no model API key.
  - Countdown: `(18 Dec 2026 − today) + 1`.
  - Frame check: ffprobe reads the duration, ffmpeg extracts one frame at ~40% as a grayscale image, and plain Python measures the pixels. A frame that is blank or solid fails. A file that can't be read fails.
  - Every serve and every refusal is written to `logs/served.jsonl` and `logs/served-log.md`.
- `agent/github_connector.py` — the Sprites GitHub connector. On the Sprite, the same serve/refusal log is committed to this repository through the connector, so the record of what Doomvigil served — and refused — lives here, not only on the agent's own disk. No credential ever enters the Sprite.
- `web/` — the public page, regenerated on every serve: the countdown, today's pick, the extracted frame, and a refusal panel whenever a check fails.

## Run it

```
python3 agent/butler.py countdown --date 2026-11-30   # -> "19 days to Doom"
python3 agent/butler.py serve --date 2026-11-30       # serve that date's drop
python3 agent/butler.py check /path/to/clip.mp4       # frame-check one file
python3 agent/butler.py demo --date 2026-11-30        # serve, then the blank-file refusal
python3 agent/serve_page.py                           # the page, on port 8080
```

Pool videos are read from the folder named by `BUTLER_VIDEO_DIR` (on the Sprite, the clips folder uploaded with the agent).

## On the Sprite

The Sprite holds the manifest, the schedule, the logs and the clips for the days around now. It sleeps when nobody is looking and wakes when its URL is opened — a daily-ritual agent that is awake for seconds a day, which is exactly the shape Sprites are built for. The web service is registered with `sprite-env services create` on port 8080, and the GitHub connector is granted to this Sprite by name prefix.

## The demo

Ninety seconds: the live page with today's countdown and pick, the frame the agent extracted from today's actual file, a genuinely blank mp4 fed to it live and refused, and this repo's log showing the serve and the refusal, committed by the agent itself. The blank file (`assets/blank-test.mp4`) is a real blank file made with ffmpeg for that test — staging, disclosed, never passed off as a pool clip.
