"""
Speculative Prefetch Engine
Listens to streaming words token-by-token.
Extracts temporal markers and keywords mid-sentence to pre-fetch context before the speaker finishes.
"""

import re
import time
from typing import List, Dict, Any, Optional
from memory import MemoryEngine

TEMPORAL_PATTERNS = {
    r"\blast week\b": 8,
    r"\byesterday\b": 2,
    r"\blast month\b": 35,
    r"\bfew days ago\b": 5,
    r"\bprevious meeting\b": 14,
    r"\bearlier today\b": 1,
}

# Stop words to ignore during fast keyword extraction
STOP_WORDS = {
    "what", "when", "where", "which", "who", "whom", "this", "that", "these", "those",
    "am", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "having", "do", "does", "did", "doing", "a", "an", "the", "and", "but", "if", "or",
    "because", "as", "until", "while", "of", "at", "by", "for", "with", "about", "against",
    "between", "into", "through", "during", "before", "after", "above", "below", "to",
    "from", "up", "down", "in", "out", "on", "off", "over", "under", "again", "further",
    "then", "once", "here", "there", "all", "any", "both", "each", "few", "more", "most",
    "other", "some", "such", "no", "nor", "not", "only", "own", "same", "so", "than",
    "too", "very", "can", "will", "just", "should", "now", "remember", "decided", "said",
    "talking", "tell", "me", "we", "you", "our", "us", "he", "she", "they"
}

class SpeculativeEngine:
    def __init__(self, memory_engine: MemoryEngine):
        self.memory = memory_engine
        self.current_stream_tokens: List[str] = []
        self.temporal_filter: Optional[int] = None
        self.extracted_keywords: set = set()
        self.staged_memory: Optional[Dict[str, Any]] = None
        self.prefetch_timestamp: Optional[float] = None

    def reset_stream(self):
        """Reset state when moving to a new topic or turn."""
        self.current_stream_tokens = []
        self.temporal_filter = None
        self.extracted_keywords = set()
        self.staged_memory = None
        self.prefetch_timestamp = None

    def process_incoming_token(self, token: str) -> Dict[str, Any]:
        """
        Called on EVERY single word received from the streaming STT.
        Returns debug info if a pre-fetch occurred.
        """
        self.current_stream_tokens.append(token)
        current_sentence = " ".join(self.current_stream_tokens).lower()
        
        event = {"token": token, "prefetched": False, "memory": None, "latency_ms": 0.0}

        # 1. Check for temporal markers (e.g. "last week")
        if self.temporal_filter is None:
            for pattern, days in TEMPORAL_PATTERNS.items():
                if re.search(pattern, current_sentence):
                    self.temporal_filter = days
                    break

        # 2. Extract potential keywords from the token
        clean_word = re.sub(r"[^a-zA-Z0-9]", "", token.lower())
        if len(clean_word) > 2 and clean_word not in STOP_WORDS:
            self.extracted_keywords.add(clean_word)

            # 3. Fire speculative query immediately in background
            start_time = time.perf_counter()
            results = self.memory.speculative_query(
                keywords=list(self.extracted_keywords),
                temporal_days_max=self.temporal_filter
            )
            elapsed_ms = (time.perf_counter() - start_time) * 1000

            if results:
                top_match = results[0]
                # If we found a relevant match not already staged
                if not self.staged_memory or self.staged_memory["id"] != top_match["id"]:
                    self.staged_memory = top_match
                    self.prefetch_timestamp = time.time()
                    event["prefetched"] = True
                    event["memory"] = top_match
                    event["latency_ms"] = round(elapsed_ms, 2)

        return event

    def get_staged_memory(self) -> Optional[Dict[str, Any]]:
        """Retrieve pre-warmed memory from RAM when silence is detected."""
        return self.staged_memory
