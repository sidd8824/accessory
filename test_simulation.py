"""
Interactive Test Simulator for Wingman Co-pilot
Simulates real-time incoming speech word-by-word with human timing.
Demonstrates speculative pre-fetching in action.
"""

import time
import sys
from memory import MemoryEngine, seed_sample_data
from speculative_engine import SpeculativeEngine
from copilot import CopilotDispatcher

def simulate_speech_stream(sentence: str, word_delay: float = 0.28):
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
    mem = MemoryEngine()
    spec = SpeculativeEngine(mem)
    copilot = CopilotDispatcher(enable_audio=True)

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
    if prefetched_at_word:
        word_num, trigger_word = prefetched_at_word
        print(f"   ✓ Trigger fired at Word #{word_num}/{total_words} ('{trigger_word}')")
        print(f"   ✓ Background Pre-fetch Latency: {prefetched_latency}ms")
        staged = spec.get_staged_memory()
        print(f"   ✓ Context Staged in RAM: \"{staged['summary']}\"")
        words_remaining_after_prefetch = total_words - word_num
        estimated_time_saved = round(words_remaining_after_prefetch * word_delay * 1000, 1)
        print(f"   ✓ Time Saved Before Speaker Finished: ~{estimated_time_saved}ms")
    else:
        print("   ✗ No trigger fired.")

    print("-------------------------------------------------------")
    
    # Speaker stopped speaking (Silence / End-of-turn detected)
    staged_memory = spec.get_staged_memory()
    micro_nudge = copilot.generate_micro_nudge(sentence, staged_memory)
    copilot.whisper_to_ear(micro_nudge)
    print("=======================================================\n")

if __name__ == "__main__":
    print("Initializing Wingman Memory Vault...")
    mem = MemoryEngine()
    seed_sample_data(mem)

    # Test Scenario 1: Budget negotiation / pricing dispute
    test_1 = "Remember what we decided last week about the server pricing did we say 45k or 60k?"
    simulate_speech_stream(test_1)

    time.sleep(1.5)

    # Test Scenario 2: Academic viva deadline
    test_2 = "Hey do you remember when is the compiler lab viva deadline?"
    simulate_speech_stream(test_2)
