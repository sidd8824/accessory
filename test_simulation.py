"""
Interactive Test Simulator for Wingman Co-pilot
Simulates real-time incoming speech word-by-word with human timing.
Demonstrates speculative pre-fetching in action.
"""

import time
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from memory import MemoryEngine, seed_sample_data
from speculative_engine import SpeculativeEngine
from copilot import CopilotDispatcher

def simulate_speech_stream(sentence: str, memory: MemoryEngine, word_delay: float = 0.28):
    """
    Simulates speech arriving from a streaming speech-to-text API (e.g. Deepgram)
    word-by-word at human conversational speed (~140 words/min).
    """
    print(f"\n=======================================================")
    print(f"🎙️  SIMULATING SPEAKER SAYING:")
    print(f"   \"{sentence}\"")
    print(f"=======================================================\n")
    time.sleep(0.5)

    # Initialize components
    spec = SpeculativeEngine(memory)
    copilot = CopilotDispatcher(enable_audio=False)

    words = sentence.split()
    total_words = len(words)
    prefetched_at_word = None
    prefetched_latency = None

    print("Live Audio Stream:")
    sys.stdout.write("   🗣️  ")
    sys.stdout.flush()

    for idx, word in enumerate(words):
        # Print word as it is 'spoken'
        sys.stdout.write(f"{word} ")
        sys.stdout.flush()

        # Engine processes the word in real-time
        event = spec.process_incoming_token(word)

        if event["prefetched"] and not prefetched_at_word:
            prefetched_at_word = (idx + 1, word)
            prefetched_latency = event["latency_ms"]

        time.sleep(word_delay)

    print("\n")
    print("-------------------------------------------------------")
    print("⚡ [SPECULATIVE ENGINE TELEMETRY]:")
    staged_memory = spec.get_staged_memory()
    if prefetched_at_word:
        word_num, trigger_word = prefetched_at_word
        print(f"   ✓ Trigger fired at Word #{word_num}/{total_words} ('{trigger_word}')")
        print(f"   ✓ Local pre-fetch latency: {prefetched_latency}ms")
        if staged_memory:
            print(f"   ✓ Context Staged in RAM: \"{staged_memory['summary']}\"")
        else:
            print("   · Earlier match dropped during final validation.")
        words_remaining_after_prefetch = total_words - word_num
        estimated_lead = round(words_remaining_after_prefetch * word_delay * 1000, 1)
        print(f"   ✓ Simulated lead before the last word: ~{estimated_lead}ms")
    else:
        print("   ✗ No trigger fired.")

    print("-------------------------------------------------------")
    
    # Speaker stopped speaking (Silence / End-of-turn detected)
    micro_nudge = copilot.generate_micro_nudge(sentence, staged_memory)
    copilot.whisper_to_ear(micro_nudge)
    print("=======================================================\n")

if __name__ == "__main__":
    print("Initializing Wingman Memory Vault...")
    with TemporaryDirectory(prefix="wingman-simulation-") as folder:
        mem = MemoryEngine(Path(folder) / "notes.db")
        seed_sample_data(mem)
        simulate_speech_stream(
            "Remember what we decided last week about the server pricing did we say 45k or 60k?", mem
        )
        simulate_speech_stream("Hey do you remember when is the compiler lab viva deadline?", mem)
