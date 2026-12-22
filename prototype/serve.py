"""Throwaway: serve the test page on localhost, with a CSP that blocks scripts in books."""
import json, re, sys
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CSP = ("default-src 'self' blob:; script-src 'self'; style-src 'self' blob: 'unsafe-inline'; "
       "img-src 'self' blob: data:; font-src 'self' blob: data:; connect-src 'self' blob:; frame-src blob:; object-src 'none'; form-action 'none'")

ROOT = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_POST(self):
        """Save the ticks of the comparison page. Browsers let other sites send JSON here only
        after a preflight request, and this server does not answer one."""
        m = re.fullmatch(r"/save/(round-\d+)", self.path)
        size = int(self.headers.get("Content-Length") or 0)
        if not m or not (ROOT / "compare" / m[1]).is_dir() or self.headers.get("Content-Type") != "application/json" or size > 100_000:
            return self.send_error(400)
        try:
            ticks = json.loads(self.rfile.read(size))
        except ValueError:
            return self.send_error(400)
        if not isinstance(ticks, list) or not all(isinstance(t, str) and re.fullmatch(r"\d+:[a-z]+:[tnm]", t) for t in ticks):
            return self.send_error(400)
        data = {"saved": datetime.now().isoformat(timespec="seconds"), "ticks": ticks}
        (ROOT / "compare" / m[1] / "judgement.json").write_text(json.dumps(data, indent=1) + "\n")
        self.send_response(204)
        self.end_headers()

print(f"http://127.0.0.1:{PORT}")
ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=ROOT)).serve_forever()
