"""Tap-to-hear pilot and explicitly addressed assistant commands."""

import argparse
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import monotonic
from typing import Optional

from assistant_tools import DemoSearch, TavilySearch, WikipediaSearch, draft_email, focused_query
from copilot import CopilotDispatcher, recall_facts
from gating import InterventionGate
from memory import MemoryEngine, seed_sample_data
from speculative_engine import SpeculativeEngine


@dataclass
class Offer:
    text: str
    nudge: str
    sources: tuple
    expires_at: float
    note_id: Optional[int] = None


class Wingman:
    def __init__(self, memory, *, search=None, live_web=False, cue=None,
                 gate_log=None, lookup_log=None, ttl=15.0, clock=monotonic):
        self.memory = memory
        self.spec = SpeculativeEngine(memory)
        self.gate = InterventionGate()
        self.copilot = CopilotDispatcher(enable_audio=False)
        self.search = search
        self.live_web = live_web
        self.cue = cue
        self.gate_log = gate_log
        self.lookup_log = lookup_log
        self.ttl = ttl
        self.clock = clock
        self.lock = RLock()
        self.executor = ThreadPoolExecutor(max_workers=2) if live_web else None
        self.turn = 0
        self.question = ""
        self.note = None
        self.previous_note = None
        self.selected_note = None
        self.confirmed_note = None
        self.offer = None
        self.closed = False
        self.deadline = None
        self.search_job = None
        self.search_context_id = None
        self.reply = ""

    def start_turn(self):
        with self.lock:
            self.turn += 1
            self.question = ""
            self.previous_note = self.note
            self.note = None
            self.confirmed_note = None
            self.offer = None
            self.deadline = None
            self.reply = ""
            if self.search_job is not None:
                self.search_job.cancel()
                self.search_job = None
            self.search_context_id = None
            self.spec.reset_stream()
            return self.turn

    def update_question(self, turn, text):
        """Accept full transcript snapshots, including replacements and deletions."""
        with self.lock:
            if self.closed or turn != self.turn or self.deadline is not None:
                return
            old_words = self.question.split()
            words = text.split()
            if words[:len(old_words)] != old_words:
                self.spec.reset_stream()
                old_words = []
            for word in words[len(old_words):]:
                hit = self.spec.process_incoming_token(word)
                if hit['prefetched'] and self.lookup_log:
                    self.lookup_log(hit)
            self.question = text.strip()

    def is_question(self):
        with self.lock:
            return self.gate.decide(self.question, {"candidate": True})["decision"] == "SPEAK"

    def finish_question(self, turn, reply=None):
        with self.lock:
            if self.closed or turn != self.turn or self.deadline is not None:
                return
            self.deadline = self.clock() + self.ttl
            self.reply = reply or ""
            self.note = self.spec.get_staged_memory()
            decision = self.gate.decide(self.question, self.note)
            if self.gate_log:
                reason = "Equally relevant saved notes disagree" if self.spec.conflicting_matches else decision["reason"]
                self.gate_log(decision["decision"], reason)
            if not self.is_question():
                self.note = None
                return
            context = self.note or self.selected_note or self.previous_note
            query = focused_query(self.question, context)
            if query:
                if self.search and self.live_web:
                    if context and not focused_query(self.question):
                        self.search_context_id = context["id"]
                    self.search_job = self.executor.submit(self.search.search, query)
                    self.search_job.add_done_callback(lambda job: self._offer_web(turn, job))
                return
            if decision["decision"] != "SPEAK":
                return
            if _needs_current_info(self.question):
                return
            nudge = self.copilot.generate_micro_nudge(self.question, self.note)
            if reply is not None:
                evaluation = self._evaluate(reply)
                if evaluation["action"] == "SILENCE":
                    return
                if evaluation["action"] == "CORRECT":
                    nudge = self._correction(nudge, evaluation)
            if 2 <= len(nudge.split()) <= 5:
                self._publish(_note_answer(self.question, self.note), nudge,
                              (_note_source(self.note),), self.note["id"])

    def _offer_web(self, turn, job):
        if job.cancelled():
            return
        try:
            answer = job.result()
        except (OSError, ValueError):
            answer = None
        with self.lock:
            if self.closed or turn != self.turn or self.clock() >= self.deadline:
                return
            if answer and answer.text.strip() and answer.sources:
                text = answer.text.strip()
                if _same_words(text, self.reply):
                    return
                nudge = text if 2 <= len(text.split()) <= 5 else ""
                self._publish(text, nudge, tuple(answer.sources))
            elif self.gate_log:
                self.gate_log("SILENCE", "No usable web answer")

    def _publish(self, text, nudge, sources, note_id=None):
        self.offer = Offer(text, nudge, sources, self.deadline, note_id)
        if self.cue:
            self.cue()

    def _evaluate(self, reply):
        evaluation = self.gate.evaluate_user_response(reply, self.note, self.question)
        if self.gate_log:
            self.gate_log(evaluation["action"], evaluation["reason"])
        return evaluation

    @staticmethod
    def _correction(nudge, evaluation):
        correction = evaluation["prefix"] + nudge
        return correction if nudge and len(correction.split()) <= 5 else nudge

    def observe_reply(self, reply):
        with self.lock:
            self.reply = reply
            if not self.offer:
                return
            if self.clock() >= self.offer.expires_at:
                self.offer = None
                return
            if self.search_job is not None:
                if _same_words(self.offer.text, reply):
                    self.offer = None
                return
            if not self.note:
                return
            evaluation = self._evaluate(reply)
            if evaluation["action"] == "SILENCE":
                self.offer = None
            elif evaluation["action"] == "CORRECT":
                base = self.copilot.generate_micro_nudge(self.question, self.note)
                self.offer.nudge = self._correction(base, evaluation)
            else:
                self.offer.nudge = self.copilot.generate_micro_nudge(self.question, self.note)

    def take_offer(self):
        with self.lock:
            offer = self.offer
            self.offer = None
            if offer and self.clock() < offer.expires_at:
                if self.note and offer.note_id == self.note["id"]:
                    self.confirmed_note = self.note
                return offer
            return None

    def delete_note(self, note_id):
        with self.lock:
            deleted = self.memory.delete_note(note_id)
            if deleted:
                if self.search_context_id == note_id or (self.note and self.note["id"] == note_id):
                    self.start_turn()
                if self.previous_note and self.previous_note["id"] == note_id:
                    self.previous_note = None
                if self.selected_note and self.selected_note["id"] == note_id:
                    self.selected_note = None
            return deleted

    def select_note(self, note_id):
        with self.lock:
            previous = self.selected_note
            if note_id is None:
                self.selected_note = None
            else:
                self.selected_note = next(
                    (note for note in self.memory.list_notes() if note["id"] == note_id), None
                )
            if previous and previous["id"] == self.search_context_id and self.selected_note != previous:
                self.start_turn()
            return self.selected_note

    def ask(self, request):
        with self.lock:
            context = self.selected_note or self.confirmed_note
        if re.match(r"\s*(?:please\s+)?(?:draft|write|compose)\b", request, re.I):
            return draft_email(request, context)
        explicit_search = re.fullmatch(r"\s*search the web for\s+(.{1,250})", request, re.I)
        if explicit_search:
            return self.search.search(explicit_search[1].strip()) if self.search else None
        query = focused_query(request, context)
        if query or _needs_current_info(request):
            return self.search.search(query) if query and self.search else None
        spec = SpeculativeEngine(self.memory)
        for word in request.split():
            spec.process_incoming_token(word)
        note = spec.get_staged_memory()
        if note and self.copilot.generate_micro_nudge(request, note):
            return Offer(_note_answer(request, note), "", (_note_source(note),), 0)
        return None

    def close(self):
        with self.lock:
            self.closed = True
            self.start_turn()
        if self.executor:
            self.executor.shutdown(wait=True, cancel_futures=True)


def _needs_current_info(text):
    return bool(re.search(r"\b(current(?:ly)?|latest|today's)\b", text, re.I))


def _same_words(answer, reply):
    words = re.findall(r"\w+", answer.casefold())
    return bool(words) and words == re.findall(r"\w+", reply.casefold())


def _note_source(note):
    source = note.get("source")
    date = note.get("created_at")
    details = f"Saved note #{note['id']} — {note['topic']}"
    if date:
        details += f" ({date[:10]})"
    return f"{details} · {source}" if source else details


def _note_answer(question, note):
    if recall_facts(question, {**note, "full_text": ""}):
        return note["summary"]
    return ", ".join(fact.text for fact in recall_facts(question, note))


def _display_answer(answer):
    print(f"\n{answer.text}")
    for source in answer.sources:
        print(f"  Source: {source}")


def _display_direct(wingman, dispatcher, command):
    try:
        result = wingman.ask(command)
    except (ValueError, OSError) as exc:
        print(exc)
        return
    if result is None:
        print("I couldn't find a supported answer. Try a saved topic or a public web question.")
    elif hasattr(result, "recipient"):
        print(f"\nDraft email\nTo: {result.recipient}\nSubject: {result.subject}\n\n{result.body}")
    else:
        _display_answer(result)
        if dispatcher.enable_audio:
            dispatcher.whisper_to_ear(result.text)


def _save_note(memory):
    topic = input("Topic > ").strip()
    summary = input("Fact > ").strip()
    source = input("Source (optional) > ").strip()
    if not topic or not summary:
        print("Enter both a topic and a fact to save a note.")
        return
    public_model = input("Public API model ID for price lookups (optional) > ").strip()
    if public_model:
        summary += f"\nPublic model: {public_model}"
    note_id = memory.add_note(topic, summary, summary, [], source=source or None)
    print(f"Saved note #{note_id}.")


def _listen(wingman, command, dispatcher):
    from pilot_audio import MicrophoneError, listen

    try:
        if command == "/speak":
            print("Speak your request.")
            request = listen(wait_seconds=4.0)
            if request:
                _display_direct(wingman, dispatcher, request)
            return
        turn = wingman.start_turn()
        print("Listen to the other speaker now.")
        question = listen(lambda text: wingman.update_question(turn, text), wait_seconds=4.0)
        wingman.update_question(turn, question)
        reply = None
        if wingman.is_question():
            print("Reply now, or wait if you need help.")
            try:
                reply = listen(wait_seconds=2.5)
            except MicrophoneError as exc:
                print(f"Reply capture unavailable: {exc}")
        wingman.finish_question(turn, reply)
    except MicrophoneError as exc:
        print(f"Microphone unavailable: {exc}\nYou can still type a question or use /ask.")


def _interactive(wingman, dispatcher, *, microphone=False):
    print("Type the other speaker's words. Press Enter on an empty line to hear an answer.")
    print("/ask REQUEST · /reply TEXT · /notes · /add · /use ID · /delete ID · /quit")
    if microphone:
        print("/listen captures a question and your reply · /speak captures a direct request")
    last_heard = None
    while True:
        line = input("\nWingman > ").strip()
        command, _, argument = line.partition(" ")
        if command == "/quit":
            return
        if command in ("/listen", "/speak") and microphone:
            if command == "/listen":
                last_heard = None
            _listen(wingman, command, dispatcher)
        elif command == "/ask":
            if argument.strip():
                _display_direct(wingman, dispatcher, argument.strip())
            else:
                print("Enter a question or a request after /ask.")
        elif command == "/reply":
            wingman.observe_reply(argument)
        elif command == "/add":
            _save_note(wingman.memory)
        elif command == "/notes":
            for note in wingman.memory.list_notes():
                print(f"{_note_source(note)}: {note['summary']}")
        elif command == "/use":
            if not argument:
                wingman.select_note(None)
                print("Using the current conversation for follow-ups.")
            elif argument.isdecimal() and len(argument) <= 18:
                note = wingman.select_note(int(argument))
                print(f"Selected for follow-ups: {note['topic']}" if note else "No note with that ID.")
            else:
                print("Usage: /use ID")
        elif command == "/delete":
            if argument.isdecimal() and len(argument) <= 18:
                deleted = wingman.delete_note(int(argument))
                print("Deleted." if deleted else "No note with that ID.")
            else:
                print("Usage: /delete ID")
        elif command == "/read":
            if last_heard:
                dispatcher.whisper_to_ear(last_heard)
            else:
                print("Tap to open a longer answer first.")
        elif command == "/tap" or not command:
            offer = wingman.take_offer()
            last_heard = None
            if offer is None:
                print("No answer ready.")
            else:
                _display_answer(offer)
                if offer.nudge:
                    dispatcher.whisper_to_ear(offer.nudge)
                else:
                    last_heard = offer.text
                    print("Use /read to hear the full answer.")
        elif command.startswith("/"):
            print("Unknown command.")
        else:
            last_heard = None
            turn = wingman.start_turn()
            wingman.update_question(turn, line)
            wingman.finish_question(turn)


def _run(args, db):
    memory = MemoryEngine(str(db))
    if args.demo:
        search = DemoSearch()
        print("Offline demo with sample notes and search fixtures.")
    elif args.web_provider == "tavily":
        search = TavilySearch(os.environ["TAVILY_API_KEY"].strip())
    else:
        search = WikipediaSearch() if args.web else None
    if args.demo:
        seed_sample_data(memory)
        memory.add_note("Studio budget", "Studio budget is ₹90,000 with 5% off.",
                        "Studio budget is ₹90,000 with 5% off.", ["studio", "budget"])
        memory.add_note("Demo language model", "Public model: gpt-4o-mini",
                        "Public model: gpt-4o-mini", ["demo", "language", "model"])

    def cue():
        ring = "\a" if args.tone else ""
        print(f"\n{ring}Answer ready. Press Enter to hear it.", flush=True)

    def gate_log(action, reason):
        print(f"Gate: {action} ({reason})", flush=True)

    dispatcher = CopilotDispatcher(enable_audio=not args.quiet and sys.platform == "darwin")
    wingman = Wingman(memory, search=search, live_web=args.live_web or args.demo,
                      cue=cue, gate_log=gate_log if args.trace_gate else None)
    try:
        _interactive(wingman, dispatcher, microphone=args.mic)
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        wingman.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use temporary sample notes and offline search")
    parser.add_argument("--mic", action="store_true", help="Enable macOS microphone commands")
    parser.add_argument("--quiet", action="store_true", help="Disable spoken playback")
    parser.add_argument("--tone", action="store_true", help="Also emit a terminal bell for offers")
    parser.add_argument("--trace-gate", action="store_true", help="Display suggested interventions")
    parser.add_argument("--web", action="store_true", help="Enable web lookup for direct requests")
    parser.add_argument("--web-provider", choices=("wikipedia", "tavily"), default="wikipedia",
                        help="Choose a search provider; Tavily needs TAVILY_API_KEY")
    parser.add_argument("--live-web", action="store_true", help="Allow public web queries in conversations")
    parser.add_argument("--db", type=Path, help="Override the local notes database")
    args = parser.parse_args()
    if args.demo and (args.db is not None or args.web or args.live_web):
        parser.error("--demo uses its own temporary database and offline search")
    if args.live_web and not args.web:
        parser.error("--live-web requires --web")
    if args.web_provider == "tavily" and (
        not args.web or not os.environ.get("TAVILY_API_KEY", "").strip()
    ):
        parser.error("Tavily requires --web and TAVILY_API_KEY in the environment")
    if args.demo:
        with TemporaryDirectory(prefix="wingman-demo-") as folder:
            _run(args, Path(folder) / "notes.db")
    else:
        location = Path.home() / ("Library/Application Support/Wingman" if sys.platform == "darwin"
                                  else ".local/share/wingman")
        db = args.db or location / "notes.db"
        db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _run(args, db)


if __name__ == "__main__":
    main()
