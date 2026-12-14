"""
Wingman Live CLI
Test the Speculative Retrieval + SPEAK/SILENCE Gate + Micro-Whisper pipeline live.

Modes:
  python3 live_wingman.py         -> Interactive CLI (type sentences, add notes, test gating)
  python3 live_wingman.py --mic   -> Tap-to-hear microphone pilot
"""

import argparse
import sys
import time

from memory import MemoryEngine
from speculative_engine import SpeculativeEngine
from gating import InterventionGate
from copilot import CopilotDispatcher


def process_turn(
    utterance: str,
    spec: SpeculativeEngine,
    gate: InterventionGate,
    copilot: CopilotDispatcher,
    stream_words: bool = True,
):
    """Run one conversational turn through speculative fetch -> gate -> whisper."""
    spec.reset_stream()
    words = utterance.strip().split()
    if not words:
        return

    prefetched_info = None
    if stream_words:
        sys.stdout.write("🗣️  ")
        sys.stdout.flush()

    for idx, word in enumerate(words, start=1):
        if stream_words:
            sys.stdout.write(f"{word} ")
            sys.stdout.flush()
        event = spec.process_incoming_token(word)
        if event["prefetched"] and prefetched_info is None:
            prefetched_info = (idx, len(words), word, event["latency_ms"])
        if stream_words:
            time.sleep(0.08)

    if stream_words:
        print()

    staged = spec.get_staged_memory()
    if prefetched_info and staged:
        idx, total, trig, lat = prefetched_info
        print(f"⚡ Trigger: word #{idx}/{total} ('{trig}') | Pre-fetch: {lat}ms")
        print(f"📦 Staged:  \"{staged['summary']}\"")
    else:
        print("⚡ Trigger: none (no memory matched)")

    decision = gate.decide(utterance, staged)
    icon = "🟢" if decision["decision"] == "SPEAK" else "🔇"
    print(
        f"{icon} Gate:    {decision['decision']} "
        f"(conf={decision['confidence']}, reason={decision['reason']})"
    )

    if decision["decision"] == "SPEAK":
        nudge = copilot.generate_micro_nudge(utterance, staged)
        copilot.whisper_to_ear(nudge)
    print("-" * 55)


def add_note_interactive(mem: MemoryEngine):
    """Add a custom memory note from the CLI."""
    print("\n--- Add New Memory Note ---")
    topic = input("Topic (e.g. 'Investor Demo Date'): ").strip()
    summary = input("Short fact/summary (e.g. 'Demo on Friday at 4 PM'): ").strip()
    kw_raw = input("Keywords comma-separated (e.g. 'investor, demo, friday'): ").strip()
    days_raw = input("Days ago (0 = today, 7 = last week) [0]: ").strip() or "0"

    if not topic or not summary:
        print("Cancelled (topic and summary are required).\n")
        return

    keywords = [k.strip().lower() for k in kw_raw.split(",") if k.strip()]
    if not keywords:
        keywords = [w.lower() for w in topic.split() if len(w) > 2]

    try:
        days_ago = int(days_raw)
    except ValueError:
        days_ago = 0

    note_id = mem.add_note(
        topic=topic,
        summary=summary,
        full_text=summary,
        keywords=keywords,
        days_ago=days_ago,
    )
    print(f"✓ Saved note #{note_id} to vault.\n")


def list_notes_cli(mem: MemoryEngine):
    notes = mem.list_notes()
    print(f"\n--- Memory Vault ({len(notes)} notes) ---")
    for n in notes:
        print(f"  #{n['id']} [{n['category']}] {n['topic']} -> {n['summary']}")
    print()


def run_interactive_cli(mem: MemoryEngine, quiet: bool = False):
    spec = SpeculativeEngine(mem)
    gate = InterventionGate()
    copilot = CopilotDispatcher(enable_audio=not quiet)

    print("=======================================================")
    print("🎧 WINGMAN LIVE CLI (Interactive Mode)")
    print("=======================================================")
    print("Type what the other person says, and press Enter.")
    print("Commands: /notes  /add  /quiet  /quit")
    print("-------------------------------------------------------")

    while True:
        try:
            line = input("\nSpeaker > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting Wingman CLI.")
            break

        if not line:
            continue
        if line == "/quit":
            print("Exiting Wingman CLI.")
            break
        elif line == "/notes":
            list_notes_cli(mem)
            continue
        elif line == "/add":
            add_note_interactive(mem)
            continue
        elif line == "/quiet":
            copilot.enable_audio = not copilot.enable_audio
            state = "OFF" if not copilot.enable_audio else "ON"
            print(f"🔊 Audio whisper is now {state}.")
        else:
            process_turn(line, spec, gate, copilot, stream_words=True)


def run_mic_cli(mem: MemoryEngine, quiet: bool = False):
    """Route the legacy microphone switch through the tap-to-hear pilot."""
    from wingman import Wingman, _interactive

    dispatcher = CopilotDispatcher(enable_audio=not quiet and sys.platform == "darwin")
    app = Wingman(mem, cue=lambda: print("\nAnswer ready. Press Enter to hear it."))
    try:
        _interactive(app, dispatcher, microphone=True)
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        app.close()


def run_roleplay_cli(mem: MemoryEngine, quiet: bool = False, wait_seconds: float = 2.5):
    """
    Conversation Roleplay Mode:
      - Other person's speech = typed text
      - Your answer = live microphone (detects if you answer or hesitate!)
    """
    from pilot_audio import MicrophoneError, listen

    spec = SpeculativeEngine(mem)
    gate = InterventionGate()
    copilot = CopilotDispatcher(enable_audio=not quiet)

    print("=======================================================")
    print("🎭 WINGMAN ROLEPLAY MODE (Other Person=Text | You=Mic)")
    print("=======================================================")
    print("Type what the person in front of you asks, then answer out loud")
    print(f"(or stay quiet for {wait_seconds:.1f}s to trigger a whisper).")
    print("Commands: /notes  /add  /quiet  /quit")
    print("-------------------------------------------------------")

    while True:
        try:
            line = input("\nOther Person > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting Roleplay Mode.")
            break

        if not line:
            continue
        if line == "/quit":
            print("Exiting Roleplay Mode.")
            break
        elif line == "/notes":
            list_notes_cli(mem)
            continue
        elif line == "/add":
            add_note_interactive(mem)
            continue
        elif line == "/quiet":
            copilot.enable_audio = not copilot.enable_audio
            print(f"🔊 Audio whisper is now {'ON' if copilot.enable_audio else 'OFF'}.")
            continue

        spec.reset_stream()
        words = line.split()
        prefetched_info = None
        sys.stdout.write("🗣️  ")
        sys.stdout.flush()
        for idx, word in enumerate(words, start=1):
            sys.stdout.write(f"{word} ")
            sys.stdout.flush()
            ev = spec.process_incoming_token(word)
            if ev["prefetched"] and prefetched_info is None:
                prefetched_info = (idx, len(words), word, ev["latency_ms"])
            time.sleep(0.08)
        print()

        staged = spec.get_staged_memory()
        if prefetched_info:
            idx, total, trig, lat = prefetched_info
            print(f"⚡ Trigger: word #{idx}/{total} ('{trig}') | Pre-fetch: {lat}ms")
        else:
            print("⚡ Trigger: none")

        decision = gate.decide(line, staged)
        if decision["decision"] == "SILENCE":
            print(f"🔇 Gate: SILENCE ({decision['reason']}) — no help needed.")
            print("-" * 55)
            continue

        print(f"🟢 Gate: SPEAK eligible ({decision['reason']}). Listening to your reply...")
        try:
            user_speech = listen(wait_seconds=wait_seconds)
        except MicrophoneError as exc:
            print(f"Microphone unavailable: {exc}")
            continue
        if user_speech:
            print(f"🗣️  You said: \"{user_speech}\"")

        eval_result = gate.evaluate_user_response(user_speech, staged, line)
        action = eval_result["action"]

        if action == "SILENCE":
            print(f"✅ {eval_result['reason']} — staying silent!")
        elif action == "CORRECT":
            print(f"🚨 {eval_result['reason']} — whispering correction!")
            nudge = eval_result["prefix"] + copilot.generate_micro_nudge(line, staged)
            copilot.whisper_to_ear(nudge)
        else:
            print(f"⏱️  {eval_result['reason']} — whispering micro-nudge!")
            nudge = copilot.generate_micro_nudge(line, staged)
            copilot.whisper_to_ear(nudge)
        print("-" * 55)


def main():
    parser = argparse.ArgumentParser(description="Wingman Live CLI")
    parser.add_argument("--mic", action="store_true", help="Use live macOS microphone input")
    parser.add_argument(
        "--roleplay",
        action="store_true",
        help="Other person=text, Your answer=live mic (tests hesitation detection)",
    )
    parser.add_argument("--wait", type=float, default=2.5, help="Hesitation window in seconds (roleplay)")
    parser.add_argument("--quiet", action="store_true", help="Disable spoken audio output")
    args = parser.parse_args()

    mem = MemoryEngine()

    if args.roleplay:
        run_roleplay_cli(mem, quiet=args.quiet, wait_seconds=args.wait)
    elif args.mic:
        run_mic_cli(mem, quiet=args.quiet)
    else:
        run_interactive_cli(mem, quiet=args.quiet)


if __name__ == "__main__":
    main()
