#!/usr/bin/env python3
"""Serve the butler's demo page:  python3 agent/serve_page.py [port]
Stdlib http.server only. Run butler.py serve/demo first to (re)generate web/index.html.

On a Sprite (docs.fly.io/sprites/concepts/services): the Sprite's proxy
routes the public URL to port 8080 by default, or to the port given with
--http-port when this is registered as a service, e.g.:
  sprite-env services create doomvigil-web --cmd python3 \
    --args "agent/serve_page.py,8080" --dir /home/sprite/doomvigil \
    --http-port 8080
So the default port here is 8080 (a PORT env var, if set, wins; an
explicit argument beats both) and we bind 0.0.0.0 so the proxy can
reach the server."""
import http.server, functools, os, sys
from pathlib import Path
WEB = Path(__file__).resolve().parent.parent / "web"
port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8080"))
http.server.ThreadingHTTPServer(("0.0.0.0", port),
    functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))).serve_forever()
