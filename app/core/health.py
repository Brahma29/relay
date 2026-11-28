import json
import logging
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger(__name__)


class HealthServer:
    """Serves GET /healthz so the Sprite URL can wake the Sprite and uptime checks can see Relay's state."""

    def __init__(self, port: int, status: Callable[[], dict]):
        self._port = port
        self._status = status

    def start(self) -> None:
        status = self._status

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path.split("?")[0] not in ("/", "/healthz"):
                    self.send_error(404)
                    return
                body = status()
                payload = json.dumps(body).encode()
                self.send_response(200 if body.get("ok") else 503)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args) -> None:
                pass

        server = ThreadingHTTPServer(("0.0.0.0", self._port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True, name="health").start()
        log.info("Health endpoint on :%d/healthz", self._port)
