"""Private pairing for the Vercel recorder through a temporary Cloudflare URL."""
import re
import secrets
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

from serve_web import LocalServer, LocalHandler, EvaluateHandler

ORIGIN = "https://accessory-five.vercel.app"
ROUTES = {"/api/voice-sample": "POST", "/api/agent": "POST", "/api/recording/status": "GET", "/api/transcribe": "POST", "/api/notes": "POST", "/api/note-edit": "POST"}
CACHE = Path.home() / ".cache/wingman/tunnel"


class Gateway(BaseHTTPRequestHandler):
    timeout = 30
    send_json = EvaluateHandler.send_json

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Vary", "Origin")
        if self.headers.get("Origin") == ORIGIN:
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
        super().end_headers()

    def handle_api(self):
        if self.headers.get("Origin") != ORIGIN:
            return self.send_json(403, {"error": "Wrong site."})
        method = ROUTES.get(urlsplit(self.path).path)
        if not method:
            return self.send_json(404, {"error": "Unknown route."})
        if self.command == "OPTIONS":
            self.send_response(204)
            self.send_header("Access-Control-Allow-Methods", method)
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-Wingman-Voice")
            return self.end_headers()
        if self.command != method:
            return self.send_json(405, {"error": "Wrong method."})
        if not secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                      b"Bearer " + self.server.token.encode()):
            return self.send_json(401, {"error": "Pair again with the current Mac code."})
        if method == "GET":
            return LocalHandler.do_GET(self)
        if not self.server.slots.acquire(False):
            return self.send_json(429, {"error": "Mac busy. Retry shortly."})
        try:
            return LocalHandler.do_POST(self)
        finally:
            self.server.slots.release()

    do_GET = do_POST = do_OPTIONS = handle_api


def publish_pairing(host, token, pair):
    # Cloudflare may register a connector before publishing its DNS record.
    for _ in range(12):
        try:
            socket.getaddrinfo(host + ".trycloudflare.com", 443)
            break
        except socket.gaierror:
            threading.Event().wait(5)
    else:
        print("Cloudflare DNS unavailable. Use direct.txt.", flush=True)
        return
    pair.unlink(missing_ok=True)
    pair.touch(mode=0o600, exist_ok=False)
    pair.write_text(host + "." + token)
    print("Pairing file ready:", pair, flush=True)


def main():
    with LocalServer(("127.0.0.1", 0), Gateway) as server:
        server.token = secrets.token_urlsafe(32)
        server.slots = threading.BoundedSemaphore(2)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cmd = [str(CACHE / "cloudflared"), "tunnel", "--no-autoupdate", "--protocol", "http2",
               "--url", f"http://127.0.0.1:{server.server_port}"]
        direct = CACHE / "direct.txt"
        direct.unlink(missing_ok=True)
        direct.touch(mode=0o600, exist_ok=False)
        direct.write_text(f"local-{server.server_port}." + server.token)
        pair = CACHE / "pair.txt"
        with subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True) as tunnel:
            try:
                for line in tunnel.stderr:
                    match = re.search(r"https://([a-z0-9-]+)\.trycloudflare\.com", line)
                    if match:
                        publish_pairing(match[1], server.token, pair)
                    elif "Registered tunnel connection" in line:
                        print("Tunnel connected", flush=True)
                    elif "ERR" in line:
                        print(line.strip(), flush=True)
                if pair.exists() and pair.read_text().endswith(server.token):
                    pair.unlink()
                print("Cloudflare exited. Direct pairing remains active.", flush=True)
                threading.Event().wait()
            finally:
                tunnel.terminate()
                if direct.exists() and direct.read_text().endswith(server.token):
                    direct.unlink()
                if pair.exists() and pair.read_text().endswith(server.token):
                    pair.unlink()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
