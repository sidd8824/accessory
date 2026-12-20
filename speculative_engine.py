"""
Speculative Prefetch Engine
Listens to streaming words token-by-token.
Extracts temporal markers and keywords mid-sentence to pre-fetch context before the speaker finishes.
"""

import datetime
import re
import time
from typing import List, Dict, Any, Optional
from memory import MemoryEngine
from recall_language import search_terms, tokens

TEMPORAL_PATTERNS = {
    r"\blast week\b": 8,
    r"\byesterday\b": 2,
    r"\blast month\b": 35,
    r"\bfew days ago\b": 5,
    r"\bprevious meeting\b": 14,
    r"\bearlier today\b": 1,
}
TEMPORAL_PHRASES = re.compile("|".join(f"(?:{pattern})" for pattern in TEMPORAL_PATTERNS))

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
    "talking", "tell", "me", "we", "you", "our", "us", "he", "she", "they",
    "hey", "hi", "hello", "good", "morning", "evening", "thanks", "please", "how",
    "much", "many", "long", "recall", "remind", "say", "agree", "agreed", "settle", "settled",
    "choose", "chose", "pick", "picked", "using", "used", "use", "going", "go", "set",
    "could", "would", "last", "week", "month", "day", "days", "ago", "earlier", "today",
    "yesterday", "previous", "meeting", "final", "finalized", "number", "numbers",
    "didn", "doesn", "wasn", "weren", "don", "let", "s",
}

# These labels can identify a question's subject when no project is specified.
# If a question names a project, require a match beyond these shared labels.
GENERAL_TERMS = {
    "amount", "budget", "cost", "costs", "database", "date", "day", "deadline",
    "decision", "discount", "due", "price", "pricing", "rate", "time", "total",
}


def words(text: str) -> set[str]:
    return {w for w in tokens(text) if w[0].isalpha()}


class SpeculativeEngine:
    def __init__(self, memory_engine: MemoryEngine):
        self.memory = memory_engine
        self.current_stream_tokens: List[str] = []
        self.temporal_filter = None
        self.extracted_keywords: set = set()
        self.staged_memory: Optional[Dict[str, Any]] = None
        self.prefetch_timestamp: Optional[float] = None
        self.conflicting_matches = False

    def reset_stream(self):
        """Reset state when moving to a new topic or turn."""
        self.current_stream_tokens = []
        self.temporal_filter = None
        self.extracted_keywords = set()
        self.staged_memory = None
        self.prefetch_timestamp = None
        self.conflicting_matches = False

    def process_incoming_token(self, token: str) -> Dict[str, Any]:
        """
        Called on EVERY single word received from the streaming STT.
        Returns debug info if a pre-fetch occurred.
        """
        self.current_stream_tokens.append(token)
        sentence = " ".join(self.current_stream_tokens)
        temporal_filter, keywords = self._query_terms(sentence)
        event = {"token": token, "prefetched": False, "memory": None, "latency_ms": 0.0}

        if (temporal_filter, keywords) != (self.temporal_filter, self.extracted_keywords):
            staged_id = self.staged_memory["id"] if self.staged_memory else None
            start_time = time.perf_counter()
            staged = self._refresh(temporal_filter, keywords)
            if staged and staged["id"] != staged_id:
                event["prefetched"] = True
                event["memory"] = staged
                event["latency_ms"] = round((time.perf_counter() - start_time) * 1000, 2)
        return event

    def get_staged_memory(self) -> Optional[Dict[str, Any]]:
        """Revalidate recall against the complete turn and the current vault."""
        return self._refresh(*self._query_terms(" ".join(self.current_stream_tokens)))

    @staticmethod
    def _query_terms(sentence: str) -> tuple[Optional[str], set[str]]:
        sentence = sentence.lower()
        markers = list(TEMPORAL_PHRASES.finditer(sentence))
        marker = markers[-1].group() if markers else None
        terms = words(TEMPORAL_PHRASES.sub(" ", sentence)) - STOP_WORDS
        return marker, {term for term in terms if len(term) > 1}

    def _refresh(self, marker: Optional[str], terms: set[str]) -> Optional[Dict[str, Any]]:
        self.temporal_filter = marker
        self.extracted_keywords = terms
        today = datetime.date.today()
        day = datetime.timedelta(days=1)
        dates = None
        days = None
        if marker == "yesterday":
            dates = today - day, today
        elif marker == "earlier today":
            dates = today, today + day
        elif marker == "last week":
            monday = today - today.weekday() * day
            dates = monday - 7 * day, monday
        elif marker == "last month":
            this_month = today.replace(day=1)
            dates = (this_month - day).replace(day=1), this_month
        elif marker:
            days = next(days for pattern, days in TEMPORAL_PATTERNS.items() if re.fullmatch(pattern, marker))
        matches = self.memory.speculative_query(search_terms(terms), days, date_range=dates) if terms else []
        specific_terms = terms - GENERAL_TERMS
        ranked = []
        for note in matches:
            topic = words(note.get("topic") or "")
            keywords = words(note.get("keywords") or "")
            body = words(" ".join(note.get(field) or "" for field in ("summary", "full_text")))
            matched = terms & (topic | keywords | body)
            if not matched or (specific_terms and not (specific_terms & matched)):
                continue
            score = (
                len(specific_terms & matched),
                len(matched),
                len(terms & topic),
                len(terms & keywords),
            )
            ranked.append((score, note))

        staged = None
        self.conflicting_matches = False
        if ranked:
            ranked.sort(key=lambda match: match[0], reverse=True)
            best_score, best = ranked[0]
            # FTS rank and insertion order cannot establish which conflicting fact is true.
            if all(
                note["summary"] == best["summary"] and note["full_text"] == best["full_text"]
                for score, note in ranked if score[:3] == best_score[:3]
            ):
                staged = best
            else:
                self.conflicting_matches = True
        if not staged:
            self.prefetch_timestamp = None
        elif not self.staged_memory or self.staged_memory["id"] != staged["id"]:
            self.prefetch_timestamp = time.time()
        self.staged_memory = staged
        return staged
