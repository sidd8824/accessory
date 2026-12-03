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


def _buffer_peak(audio_buffer) -> float:
    """Fast peak amplitude check from an AVAudioPCMBuffer."""
    frames = int(audio_buffer.frameLength())
    if frames <= 0:
        return 0.0
    step = max(1, frames // 64)
    float_ch = audio_buffer.floatChannelData()
    if float_ch:
        samples = float_ch[0]
        return max(abs(samples[i]) for i in range(0, frames, step))
    int16_ch = audio_buffer.int16ChannelData()
    if int16_ch:
        samples = int16_ch[0]
        return max(abs(samples[i]) / 32768.0 for i in range(0, frames, step))
    return 0.0


def listen_for_user_answer(wait_seconds: float = 3.0) -> str:
    """
    Listen on the macOS mic during the user's reply window and transcribe what they say.
    Returns the transcribed string ("" if the user stayed silent).
    """
    try:
        import AVFoundation
        import Foundation
        import Speech
    except ImportError:
        time.sleep(wait_seconds)
        return ""

    if Speech.SFSpeechRecognizer.authorizationStatus() != Speech.SFSpeechRecognizerAuthorizationStatusAuthorized:
        time.sleep(wait_seconds)
        return ""

    recognizer = Speech.SFSpeechRecognizer.alloc().init()
    if not recognizer or not recognizer.isAvailable():
        time.sleep(wait_seconds)
        return ""

    audio_engine = AVFoundation.AVAudioEngine.alloc().init()
    input_node = audio_engine.inputNode()
    request = Speech.SFSpeechAudioBufferRecognitionRequest.alloc().init()
    request.setShouldReportPartialResults_(True)

    state = {
        "text": "",
        "peak": 0.0,
        "start": time.time(),
        "last_word_time": None,
    }
    lock = threading.Lock()

    def result_handler(result, error):
        if result is not None:
            transcript = str(result.bestTranscription().formattedString()).strip()
            with lock:
                if transcript and transcript != state["text"]:
                    state["text"] = transcript
                    state["last_word_time"] = time.time()

    _task = recognizer.recognitionTaskWithRequest_resultHandler_(request, result_handler)

    def tap_block(audio_buffer, when):
        state["peak"] = _buffer_peak(audio_buffer)
        request.appendAudioPCMBuffer_(audio_buffer)

    input_node.installTapOnBus_bufferSize_format_block_(0, 2048, None, tap_block)
    audio_engine.prepare()
    ok, err = audio_engine.startAndReturnError_(None)
    if not ok:
        print(f"⚠️  Mic unavailable ({err}); simulating {wait_seconds}s hesitation...")
        time.sleep(wait_seconds)
        return ""

    max_total = wait_seconds + 3.0
    try:
        while True:
            now = time.time()
            elapsed = now - state["start"]
            with lock:
                spoken = state["text"]
                last_w = state["last_word_time"]

            bars = min(10, int(state["peak"] * 120))
            meter = "█" * bars + "░" * (10 - bars)
            preview = (spoken[:36] + "...") if len(spoken) > 36 else spoken
            sys.stdout.write(f"\r🎙️  Listening [{meter}] {elapsed:.1f}s | You: \"{preview}\"   ")
            sys.stdout.flush()

            # If user hasn't said anything by wait_seconds, they are stuck
            if not spoken and elapsed >= wait_seconds:
                break
            # If user started speaking, wait until ~1.1s pause after their last word (or max_total)
            if spoken and last_w and (now - last_w >= 1.1):
                break
            if elapsed >= max_total:
                break

            Foundation.NSRunLoop.currentRunLoop().runUntilDate_(
                Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.08)
            )
    finally:
        print()
        audio_engine.stop()
        input_node.removeTapOnBus_(0)
        request.endAudio()
        # Allow Bluetooth earphones time to switch from Mic (HFP) back to Audio (A2DP)
        time.sleep(0.6)

    return state["text"]


def run_roleplay_cli(mem: MemoryEngine, quiet: bool = False, wait_seconds: float = 2.5):
    """
    Conversation Roleplay Mode:
      - Other person's speech = typed text
      - Your answer = live microphone (detects if you answer or hesitate!)
    """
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
        user_speech = listen_for_user_answer(wait_seconds=wait_seconds)
        if user_speech:
            print(f"🗣️  You said: \"{user_speech}\"")

        eval_result = gate.evaluate_user_response(user_speech, staged)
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
    seed_sample_data(mem)

    if args.roleplay:
        run_roleplay_cli(mem, quiet=args.quiet, wait_seconds=args.wait)
    elif args.mic:
        run_mic_cli(mem, quiet=args.quiet)
    else:
        run_interactive_cli(mem, quiet=args.quiet)


if __name__ == "__main__":
    main()
