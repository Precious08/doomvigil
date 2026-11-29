#!/usr/bin/env python3
"""
github_connector.py - GitHub connector integration for Doomvigil
(the Doomsday Countdown Butler).

Every serve/refusal event is appended locally first (logs/served.jsonl +
logs/served-log.md, written by butler.py's log_event). This module then
commits those same log lines to GitHub through the Sprites GitHub
connector - the hackathon's required ">=1 Sprites connector" usage.

HOW THE SPRITES GITHUB CONNECTOR WORKS (Fly.io Sprites docs,
https://docs.fly.io/sprites/concepts/connectors):
  * Connectors are per-organization and deny-by-default. Precious created
    the GitHub connection ONCE in the Sprites dashboard (OAuth consent -
    her tap). A connector is dormant until an access policy grants at
    least one Sprite access (dashboard -> connector -> Access
    Configuration: Name Prefix / Sprite Labels / Allow all sprites).
  * Code on the Sprite calls the gateway with NO Authorization header:
        https://api.sprites.dev/v1/gateway/github/<connection_id>/<path>
    The gateway identifies the calling Sprite from Fly.io's request
    signature, checks the policy, and forwards the request with the
    stored credential attached. The credential NEVER enters the Sprite.
    Gateway calls only work from inside a running Sprite (from anywhere
    else the gateway returns 401).
  * <connection_id> is configuration, not a secret. For this org's GitHub
    connection it is: _mrPTpFjadsPT6NJBXHIVg
    (gateway base: https://api.sprites.dev/v1/gateway/github/_mrPTpFjadsPT6NJBXHIVg)

SPRITE-SIDE SYNC (sync_log_to_github(), active when BUTLER_ON_SPRITE=1):
  1. Read pending lines from logs/served.jsonl (everything after the
     "synced_through" marker in logs/.sync-state).
  2. GET  gateway/github/<id>/repos/{owner}/{repo}/contents/logs/served-log.md
          -> current file sha + content (to append, GitHub requires the sha).
  3. PUT  same path with {message: "butler: served/refusal log <date>",
          content: base64(full local served-log.md), sha: <sha if the
          file already exists>} -> one commit. If GET 404s, the PUT
          creates the file (no sha).
  4. logs/served.jsonl is committed the same way (GET sha -> PUT full
     local content), so both log files exist in the repo.
  5. Advance logs/.sync-state to the last synced line number - only
     after BOTH commits succeed (or are confirmed already up to date).
  Until the env vars exist (BUTLER_ON_SPRITE, SPRITES_GITHUB_CONNECTION_ID,
  BUTLER_GITHUB_REPO as "owner/repo"), sync is a no-op that reports
  "local only". On the Sprite, ANY sync failure degrades the same way:
  the local log is already written, the reason is printed and returned,
  and the serve flow is never crashed by a sync problem.
"""
import base64
import json
import os
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
JSONL_NAME = "served.jsonl"
MD_NAME = "served-log.md"
STATE_NAME = ".sync-state"

GATEWAY_BASE = os.environ.get("SPRITES_GATEWAY_BASE",
                              "https://api.sprites.dev/v1/gateway")
PROVIDER = "github"


class GatewayError(Exception):
    """A gateway/GitHub call failed; carries a human-readable reason."""


def gateway_url(connection_id, provider_path, gateway_base=None):
    """Build a gateway URL: <base>/github/<connection_id>/<provider path>.

    Pure function (no I/O) so it can be unit-tested dry. No Authorization
    header is ever added to gateway requests - the gateway identifies the
    calling Sprite itself (see module docstring).
    """
    base = (gateway_base or GATEWAY_BASE).rstrip("/")
    return f"{base}/{PROVIDER}/{connection_id}/{provider_path.lstrip('/')}"


def _gateway_request(method, url, payload=None, timeout=20):
    """One gateway call. Returns (status, parsed_json_or_text).

    Raises GatewayError with a clear reason on any failure.
    """
    data = None
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "doomvigil-butler"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(body)
            except json.JSONDecodeError:
                return resp.status, body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace") if e.fp else ""
        raise GatewayError(f"gateway {method} -> HTTP {e.code}: "
                           f"{body[:300]}") from e
    except (urllib.error.URLError, OSError) as e:
        raise GatewayError(f"gateway {method} failed: {e}") from e


def _contents_url(connection_id, owner, repo, path):
    return gateway_url(connection_id,
                       f"repos/{owner}/{repo}/contents/{path}")


def _get_remote(connection_id, owner, repo, path):
    """GET a repo file via the gateway. Returns (sha, decoded_text),
    or (None, None) if the file does not exist yet (404)."""
    url = _contents_url(connection_id, owner, repo, path)
    try:
        _, data = _gateway_request("GET", url)
    except GatewayError as e:
        if "HTTP 404" in str(e):
            return None, None
        raise
    if not isinstance(data, dict) or "content" not in data:
        raise GatewayError(f"unexpected GET response for {path}: "
                           f"{str(data)[:200]}")
    raw = base64.b64decode(data["content"])
    return data.get("sha"), raw.decode("utf-8", "replace")


def _put_remote(connection_id, owner, repo, path, text, sha, message):
    """PUT (create or update) a repo file via the gateway. One commit."""
    url = _contents_url(connection_id, owner, repo, path)
    payload = {"message": message,
               "content": base64.b64encode(
                   text.encode("utf-8")).decode("ascii")}
    if sha:
        payload["sha"] = sha
    status, data = _gateway_request("PUT", url, payload)
    if status not in (200, 201):
        raise GatewayError(f"PUT {path} -> HTTP {status}: "
                           f"{str(data)[:200]}")
    return data


def _sync_one_file(connection_id, owner, repo, name, message):
    """Commit the local logs/<name> to the repo if it differs.
    Returns "created" / "updated" / "up-to-date"."""
    local_path = LOG_DIR / name
    local_text = (local_path.read_text(encoding="utf-8")
                  if local_path.exists() else "")
    sha, remote_text = _get_remote(connection_id, owner, repo,
                                   f"logs/{name}")
    if remote_text == local_text and sha is not None:
        return "up-to-date"
    _put_remote(connection_id, owner, repo, f"logs/{name}",
                local_text, sha, message)
    return "updated" if sha else "created"


def _read_state():
    try:
        return int(json.loads((LOG_DIR / STATE_NAME).read_text(
            encoding="utf-8"))["synced_through"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def _write_state(n):
    LOG_DIR.mkdir(exist_ok=True)
    (LOG_DIR / STATE_NAME).write_text(
        json.dumps({"synced_through": n}), encoding="utf-8")


def sync_log_to_github():
    """Commit pending log lines to GitHub via the Sprites gateway.

    Never raises. Returns a dict describing what happened:
      local mode  -> {"synced": False, "mode": "local", "note": ...}
      sprite mode -> {"synced": True/False, "mode": "sprite", ...}
    A sprite-mode failure prints its reason and leaves .sync-state
    untouched, so the next serve retries the same lines.
    """
    if os.environ.get("BUTLER_ON_SPRITE") != "1":
        return {"synced": False, "mode": "local",
                "note": "Local mode: log written to logs/ only. On the "
                        "Sprite this same log is committed via the "
                        "GitHub connector gateway (see module docstring)."}

    connection_id = os.environ.get("SPRITES_GITHUB_CONNECTION_ID", "")
    repo_slug = os.environ.get("BUTLER_GITHUB_REPO", "")
    if not connection_id or repo_slug.count("/") != 1:
        reason = ("Sprite mode but connector config missing/invalid: "
                  "need SPRITES_GITHUB_CONNECTION_ID and "
                  "BUTLER_GITHUB_REPO=owner/repo. Log kept local only.")
        print(f"github sync skipped: {reason}")
        return {"synced": False, "mode": "sprite", "note": reason}
    owner, repo = repo_slug.split("/")

    jsonl_path = LOG_DIR / JSONL_NAME
    lines = (jsonl_path.read_text(encoding="utf-8").splitlines()
             if jsonl_path.exists() else [])
    synced_through = _read_state()
    pending = lines[synced_through:]
    if not pending:
        return {"synced": False, "mode": "sprite",
                "note": "Sprite mode: no new log lines to sync."}

    message = f"butler: served/refusal log {date.today().isoformat()}"
    try:
        results = {
            MD_NAME: _sync_one_file(connection_id, owner, repo,
                                    MD_NAME, message),
            JSONL_NAME: _sync_one_file(connection_id, owner, repo,
                                       JSONL_NAME, message),
        }
    except GatewayError as e:
        reason = f"GitHub gateway sync failed: {e}. Log kept local; " \
                 f"{len(pending)} line(s) will retry on next serve."
        print(f"github sync failed: {reason}")
        return {"synced": False, "mode": "sprite", "note": reason}
    except Exception as e:  # never crash the serve flow over a sync
        reason = f"GitHub sync error ({type(e).__name__}: {e}). " \
                 f"Log kept local; will retry on next serve."
        print(f"github sync failed: {reason}")
        return {"synced": False, "mode": "sprite", "note": reason}

    _write_state(len(lines))
    return {"synced": True, "mode": "sprite",
            "files": results,
            "note": f"Committed {len(pending)} log line(s) to "
                    f"{owner}/{repo} via the Sprites GitHub gateway."}
