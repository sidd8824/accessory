"""
Wingman Live CLI
Test the Speculative Retrieval + SPEAK/SILENCE Gate + Micro-Whisper pipeline live.

Modes:
  python3 live_wingman.py         -> Interactive CLI (type sentences, add notes, test gating)
  python3 live_wingman.py --mic   -> Live macOS microphone streaming (AVAudioEngine + Speech)
"""

import argparse
import sys
import threading
import time
from typing import Optional

from memory import MemoryEngine, seed_sample_data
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
    if prefetched_info:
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
        elif line == "/add":
            add_note_interactive(mem)
        elif line == "/quiet":
            copilot.enable_audio = not copilot.enable_audio
            state = "OFF" if not copilot.enable_audio else "ON"
            print(f"🔊 Audio whisper is now {state}.")
        else:
            process_turn(line, spec, gate, copilot, stream_words=True)


def run_mic_cli(mem: MemoryEngine, quiet: bool = False):
    """Live microphone streaming using macOS AVAudioEngine + SFSpeechRecognizer."""
    try:
        import AVFoundation
        import Foundation
        import Speech
    except ImportError as exc:
        print(f"❌ macOS Speech frameworks not available: {exc}")
        print("Falling back to interactive CLI mode...")
        run_interactive_cli(mem, quiet=quiet)
        return

    auth_event = threading.Event()
    auth_status = {"status": Speech.SFSpeechRecognizer.authorizationStatus()}

    if auth_status["status"] == Speech.SFSpeechRecognizerAuthorizationStatusNotDetermined:
        def handler(status):
            auth_status["status"] = status
            auth_event.set()
        Speech.SFSpeechRecognizer.requestAuthorization_(handler)
        auth_event.wait(timeout=15)

    if auth_status["status"] != Speech.SFSpeechRecognizerAuthorizationStatusAuthorized:
        print("❌ macOS Speech Recognition permission is not authorized for this terminal.")
        print("   Enable Terminal under: System Settings -> Privacy & Security -> Speech Recognition & Microphone.")
        print("   Launching Interactive CLI mode instead so you can test right now!\n")
        run_interactive_cli(mem, quiet=quiet)
        return

    recognizer = Speech.SFSpeechRecognizer.alloc().init()
    if not recognizer or not recognizer.isAvailable():
        print("❌ SFSpeechRecognizer is unavailable right now. Falling back to Interactive CLI.")
        run_interactive_cli(mem, quiet=quiet)
        return

    spec = SpeculativeEngine(mem)
    gate = InterventionGate()
    copilot = CopilotDispatcher(enable_audio=not quiet)

    audio_engine = AVFoundation.AVAudioEngine.alloc().init()
    input_node = audio_engine.inputNode()
    hw_format = input_node.inputFormatForBus_(0)
    print(f"🎙️  Audio input format: {int(hw_format.sampleRate())} Hz, {hw_format.channelCount()} ch")

    request = Speech.SFSpeechAudioBufferRecognitionRequest.alloc().init()
    request.setShouldReportPartialResults_(True)

    state = {
        "last_word_count": 0,
        "last_text": "",
        "last_update": time.time(),
        "fired": False,
        "buffers": 0,
    }
    lock = threading.Lock()

    def result_handler(result, error):
        if error is not None:
            err_msg = str(error.localizedDescription()) if hasattr(error, "localizedDescription") else str(error)
            if "No speech detected" not in err_msg:
                print(f"\n⚠️  Speech recognizer notice: {err_msg}")
        if result is not None:
            transcript = str(result.bestTranscription().formattedString())
            words = transcript.split()
            with lock:
                if len(words) > state["last_word_count"]:
                    new_words = words[state["last_word_count"] :]
                    for w in new_words:
                        sys.stdout.write(f"{w} ")
                        sys.stdout.flush()
                        ev = spec.process_incoming_token(w)
                        if ev["prefetched"]:
                            print(
                                f"\n   ⚡ [Pre-fetched in {ev['latency_ms']}ms: "
                                f"\"{ev['memory']['summary']}\"]"
                            )
                    state["last_word_count"] = len(words)
                    state["last_text"] = transcript
                    state["last_update"] = time.time()
                    state["fired"] = False

    # Keep strong reference to task so it isn't garbage-collected
    _task = recognizer.recognitionTaskWithRequest_resultHandler_(request, result_handler)

    def tap_block(audio_buffer, when):
        state["buffers"] += 1
        request.appendAudioPCMBuffer_(audio_buffer)

    # Pass None for format so AVAudioEngine uses the active mic's native format (fixes Bluetooth HFP mismatch)
    input_node.installTapOnBus_bufferSize_format_block_(0, 4096, None, tap_block)
    audio_engine.prepare()
    ok, err = audio_engine.startAndReturnError_(None)
    if not ok:
        print(f"❌ Could not start microphone: {err}")
        run_interactive_cli(mem, quiet=quiet)
        return

    print("=======================================================")
    print("🎙️  WINGMAN LIVE MIC MODE (Listening... Ctrl+C to stop)")
    print("=======================================================")

    try:
        while True:
            Foundation.NSRunLoop.currentRunLoop().runUntilDate_(
                Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.1)
            )
            with lock:
                idle = time.time() - state["last_update"]
                if state["last_text"] and not state["fired"] and idle >= 1.2:
                    print()
                    staged = spec.get_staged_memory()
                    decision = gate.decide(state["last_text"], staged)
                    icon = "🟢" if decision["decision"] == "SPEAK" else "🔇"
                    print(
                        f"{icon} Gate: {decision['decision']} "
                        f"(conf={decision['confidence']}, reason={decision['reason']})"
                    )
                    if decision["decision"] == "SPEAK":
                        nudge = copilot.generate_micro_nudge(state["last_text"], staged)
                        copilot.whisper_to_ear(nudge)
                    print("-" * 55)
                    state["fired"] = True
                    spec.reset_stream()
    except KeyboardInterrupt:
        print("\nStopping microphone...")
    finally:
        audio_engine.stop()
        input_node.removeTapOnBus_(0)
        request.endAudio()


def main():
    parser = argparse.ArgumentParser(description="Wingman Live CLI")
    parser.add_argument("--mic", action="store_true", help="Use live macOS microphone input")
    parser.add_argument("--quiet", action="store_true", help="Disable spoken audio output")
    args = parser.parse_args()

    mem = MemoryEngine()
    seed_sample_data(mem)

    if args.mic:
        run_mic_cli(mem, quiet=args.quiet)
    else:
        run_interactive_cli(mem, quiet=args.quiet)


if __name__ == "__main__":
    main()
