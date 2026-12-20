"""Serve the Wingman web pilot and its Python endpoint locally."""

import argparse
import json
import threading

import developer_runs
import voice_match
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, urlsplit

from agent_api import run_agent
from api.evaluate import handler as EvaluateHandler
from note_edit import apply_edit
from recording import MAX_AUDIO_BYTES, MAX_JSON_BYTES, reviewed_notes, recording_status
from speech import transcribe_checked


class LocalHandler(SimpleHTTPRequestHandler, EvaluateHandler):
    allow_custom_notes = True

    def end_headers(self):
        if self.command in ("GET", "HEAD") and not self.path.startswith("/assets/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if urlsplit(self.path).path == "/api/recording/status":
            return self.send_json(200, dict(recording_status(), agent=True, voice_match=bool(voice_match.library())))
        super().do_GET()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/api/developer-run":
            return developer_runs.handle(self)
        if path == "/api/evaluate":
            return EvaluateHandler.do_POST(self)
        if path not in ("/api/transcribe", "/api/voice-sample", "/api/notes", "/api/agent", "/api/note-edit"):
            return self.send_json(404, {"error": "Unknown endpoint."})
        audio = path in ("/api/transcribe", "/api/voice-sample")
        if self.headers.get_content_type() != ("audio/wav" if audio else "application/json"):
            return self.send_json(415, {"error": "Unsupported request format."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (MAX_AUDIO_BYTES if audio else MAX_JSON_BYTES):
                return self.send_json(413, {"error": "The recording or transcript is too large."})
            if path == "/api/voice-sample" and length > 490000:
                return self.send_json(413, {"error": "Voice samples must be at most 15 seconds."})
            payload = self.rfile.read(length)
            if path == "/api/voice-sample":
                return self.send_json(200, {"profile": voice_match.enroll(payload)})
            if audio:
                query = parse_qs(urlsplit(self.path).query)
                result = transcribe_checked(payload, verify=query.get("verify", ["1"]) == ["1"], model=query.get("model", ["default"])[0],
                                 language=query.get("language", ["auto"])[0],
                                 speakers=query.get("speakers") == ["1"],
                                 preview=query.get("preview") == ["1"])
                profile = self.headers.get("X-Wingman-Voice")
                if profile and query.get("speakers") == ["1"] and query.get("preview") != ["1"]:
                    voice_match.annotate(result, payload, profile)
            elif path == "/api/agent":
                result = run_agent(json.loads(payload))
            elif path == "/api/note-edit":
                result = apply_edit(json.loads(payload))
            else:
                result = reviewed_notes(json.loads(payload))
            return self.send_json(200, result)
        except RecursionError:
            return self.send_json(400, {"error": "Input nesting exceeds the supported limit."})
        except ValueError as exc:
            return self.send_json(400, {"error": str(exc)})
        except RuntimeError as exc:
            return self.send_json(502, {"error": str(exc)})


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        # The server uses a fixed loopback address and needs no reverse DNS.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    static = Path(__file__).resolve().with_name("web")
    with LocalServer(("127.0.0.1", args.port), partial(LocalHandler, directory=static)) as server:
        threading.Thread(target=developer_runs.janitor, daemon=True).start()
        print(f"Wingman is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
