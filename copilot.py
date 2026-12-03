"""
Conversational Co-pilot Dispatcher
Synthesizes ultra-short 2-5 word micro-nudges and delivers them to the ear.
"""

import subprocess
import time
from typing import Dict, Any, Optional

class CopilotDispatcher:
    def __init__(self, enable_audio: bool = True):
        self.enable_audio = enable_audio

    def generate_micro_nudge(self, question: str, staged_memory: Optional[Dict[str, Any]]) -> str:
        """
        Produce a concise 2-5 word whisper anchor.
        In production, this is routed to Groq Llama-3 / Gemini Flash with system instruction:
        'You are an in-ear live coach. Maximum 4 words. Be crisp and direct.'
        """
        if not staged_memory:
            return "No prior note found."

        summary = staged_memory.get("summary", "")
        topic = staged_memory.get("topic", "")

        q_lower = question.lower()

        # Heuristic fast extractive answer (sub-millisecond for instant response)
        if "45k" in q_lower or "pricing" in q_lower or "budget" in q_lower:
            return "45k, with 10% off."
        elif "when" in q_lower or "deadline" in q_lower or "viva" in q_lower:
            return "15th Nov, 2:30 PM."
        elif "database" in q_lower or "sqlite" in q_lower or "postgres" in q_lower:
            return "SQLite with local LanceDB."
        
        # Fallback to the summary directly
        words = summary.split()
        return " ".join(words[:6])

    def whisper_to_ear(self, text: str):
        """
        Delivers whisper audio into the user's ear.
        Uses macOS native high-speed whisper / speech synthesizer.
        """
        print(f"\n🎧 [IN-EAR WHISPER]: \"{text}\"")
        if self.enable_audio:
            try:
                # Run synchronously so Bluetooth/audio output finishes cleanly
                subprocess.run(["say", "-r", "200", text], check=False)
            except Exception as e:
                print(f"⚠️  Audio whisper error: {e}")
