"""Capture README screenshots of the explorer with headless Chrome (DevTools protocol).

Usage: serve the app (`make serve`), then
    uv run python scripts/screenshot.py http://localhost:8000 docs/screenshots
Chrome/Chromium must be installed; set CHROME to its path if it is not found.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websocket

SHOTS = {
    "explorer.png": "#b=60&c=75&k=central&n=on",
    "frequency.png": "#b=60&c=75&k=central&n=on&view=frequency",
    "layer_hornbill.png": "#b=50&c=60&k=central&n=on&layer=feat_helmeted_hornbill&view=none",
}
CANDIDATES = [
    os.environ.get("CHROME", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser",
]


def chrome() -> str:
    for c in CANDIDATES:
        if c and (Path(c).exists() or shutil.which(c)):
            return c
    sys.exit("Chrome not found; set CHROME=/path/to/chrome")


def main(base: str, out_dir: str, width: int = 1440, height: int = 900, wait: float = 8.0):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    port = 9233
    prof = tempfile.mkdtemp()
    proc = subprocess.Popen([chrome(), "--headless=new", f"--remote-debugging-port={port}",
                             f"--user-data-dir={prof}", "--hide-scrollbars",
                             "--enable-unsafe-swiftshader", f"--window-size={width},{height}",
                             "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                break
            except OSError:
                time.sleep(0.2)
        ws_url = next(t["webSocketDebuggerUrl"] for t in tabs if t["type"] == "page")
        ws = websocket.create_connection(ws_url, timeout=60, suppress_origin=True)
        msg_id = 0

        def call(method, **params):
            nonlocal msg_id
            msg_id += 1
            ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == msg_id:
                    return r.get("result", {})

        call("Emulation.setDeviceMetricsOverride", width=width, height=height,
             deviceScaleFactor=1, mobile=False)
        for k, (name, frag) in enumerate(SHOTS.items()):
            call("Page.navigate", url=f"{base.rstrip('/')}/?shot={k}{frag}")  # force a reload
            time.sleep(wait)
            png = call("Page.captureScreenshot", format="png")["data"]
            (out / name).write_bytes(base64.b64decode(png))
            print("wrote", out / name)
        ws.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main(*(sys.argv[1:3] if len(sys.argv) > 2 else ("http://localhost:8000", "docs/screenshots")))
