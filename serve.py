"""Run the website on this computer: python serve.py, then open http://localhost:8030"""
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from service import Handler
from settings import load_local_settings

PUBLIC = Path(__file__).parent / "public"


class Local(Handler, SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        SimpleHTTPRequestHandler.__init__(self, *args, directory=str(PUBLIC), **kwargs)

    def do_GET(self):
        return super().do_GET() if self.path.startswith("/api/") else SimpleHTTPRequestHandler.do_GET(self)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    load_local_settings()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8030
    print(f"Open http://localhost:{port}  (Ctrl+C to stop)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Local).serve_forever()
