"""Stateless HTTP adapter for the Wingman web pilot."""

import json
import sys
from dataclasses import asdict
from datetime import date
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from tempfile import TemporaryDirectory

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from assistant_tools import DemoSearch, EmailDraft, WikipediaSearch
from memory import MemoryEngine
from wingman import Wingman


MAX_BODY = 160_000
DEMO_NOTES = Path(__file__).resolve().parents[1] / "web/demo-notes.json"

DECISION_LABELS = {
    "SPEAK": "Eligible for help",
    "SILENCE": "Stay quiet",
    "WHISPER": "Offer a hint",
    "CORRECT": "Correct the answer",
}


def field(value, limit, name):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{name} must be text of at most {limit} characters.")
    return value.strip()


def evaluate(data, *, allow_custom_notes=False):
    if not isinstance(data, dict):
        raise ValueError("Expected a request object.")
    mode = data.get("mode", "live")
    if mode not in ("live", "assistant"):
        raise ValueError("Unknown interaction mode.")
    question = field(data.get("question", ""), 1000, "Question")
    reply = field(data.get("reply", ""), 600, "Reply")
    if not question:
        raise ValueError("Enter a question first.")
    if "notes" in data and not allow_custom_notes:
        raise ValueError("The hosted demo uses its built-in notes.")
    notes = data["notes"] if "notes" in data else json.loads(DEMO_NOTES.read_text(encoding="utf-8"))
    if not isinstance(notes, list) or len(notes) > 30:
        raise ValueError("The browser pilot supports up to 30 notes.")
    web = data.get("web", "off")
    if web not in ("off", "demo", "live"):
        raise ValueError("Unknown web lookup setting.")
    search = DemoSearch() if web == "demo" else WikipediaSearch() if web == "live" else None
    events = []

    with TemporaryDirectory(prefix="wingman-web-") as folder:
        memory = MemoryEngine(str(Path(folder) / "notes.db"))
        for note in notes:
            if not isinstance(note, dict):
                raise ValueError("Invalid note.")
            title = field(note.get("topic", ""), 120, "Topic")
            summary = field(note.get("summary", ""), 800, "Fact")
            source = field(note.get("source", ""), 160, "Source")
            date_text = field(note.get("recorded_on", ""), 10, "Saved date")
            recorded_on = date.fromisoformat(date_text) if date_text else None
            if not title or not summary:
                raise ValueError("Each note needs a topic and fact.")
            memory.add_note(title, summary, summary, [], source=source or None,
                            recorded_on=recorded_on, undated=recorded_on is None)

        app = Wingman(
            memory, search=search, live_web=search is not None,
            gate_log=lambda decision, reason: events.append(
                {"kind": "gate", "title": DECISION_LABELS.get(decision, decision), "detail": reason}
            ),
            lookup_log=lambda hit: events.append({
                "kind": "memory", "title": "Found a possible match",
                "detail": hit["memory"]["topic"], "ms": hit["latency_ms"],
            }),
        )
        try:
            selected = data.get("context")
            if type(selected) is int and 1 <= selected <= len(notes):
                app.select_note(selected)
            if mode == "assistant":
                try:
                    result = app.ask(question)
                except ValueError as exc:
                    return {"message": str(exc), "events": events}
                if isinstance(result, EmailDraft):
                    events.append({"kind": "tool", "title": "Draft prepared", "detail": "Review in the conversation."})
                    return {"draft": asdict(result), "events": events}
                if result:
                    return {"answer": {"text": result.text, "sources": result.sources}, "events": events}
                return {"message": "I couldn’t find an answer. Try a saved topic or enable web lookup.", "events": events}

            turn = app.start_turn()
            app.update_question(turn, question)
            app.finish_question(turn, reply)
            if app.executor:
                app.executor.shutdown(wait=True)
            offer = app.take_offer()
            if offer:
                events.append({"kind": "ready", "title": "Answer ready", "detail": "Waiting for your tap."})
            return {
                "offer": {"text": offer.text, "nudge": offer.nudge, "sources": offer.sources}
                if offer else None,
                "events": events,
                "context": offer.note_id if offer else None,
            }
        finally:
            app.close()


class handler(BaseHTTPRequestHandler):
    allow_custom_notes = False

    def do_POST(self):
        try:
            if self.headers.get_content_type() != "application/json":
                return self.send_json(415, {"error": "Send an application/json request."})
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                return self.send_json(413, {"error": "Request size is outside the supported range."})
            data = json.loads(self.rfile.read(length))
            self.send_json(200, evaluate(data, allow_custom_notes=self.allow_custom_notes))
        except (ValueError, UnicodeError) as exc:
            self.send_json(400, {"error": str(exc)})

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
