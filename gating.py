"""
Intervention Gating Engine (SPEAK vs. SILENCE)
Decides whether Wingman should whisper a micro-nudge or stay silent.
Designed with the exact input/output contract we will later swap to a fine-tuned SLM.
"""

import re
from typing import Dict, Any, Optional

SMALL_TALK_PATTERNS = [
    r"\bhow are you\b",
    r"\bnice weather\b",
    r"\bgrab chai\b",
    r"\bgrab coffee\b",
    r"\bgood morning\b",
    r"\bgood evening\b",
    r"\bsee you\b",
    r"\bsounds good\b",
    r"\bmakes sense\b",
]

INQUIRY_PATTERNS = [
    r"\?$",
    r"\b(what|when|who|where|which)\b",
    r"\bhow (much|many|long)\b",
    r"\bdid we\b",
    r"\bdo you remember\b",
    r"\bremind me\b",
    r"\bwas it\b",
    r"\bis the\b",
    r"\bwhat was\b",
    r"\bagreed on\b",
]


class InterventionGate:
    """Rule-based baseline for SPEAK vs. SILENCE before SLM fine-tuning."""

    def decide(self, utterance: str, staged_memory: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        text = utterance.strip().lower()

        if not text:
            return {"decision": "SILENCE", "confidence": 1.0, "reason": "Empty utterance"}

        for pattern in SMALL_TALK_PATTERNS:
            if re.search(pattern, text):
                return {"decision": "SILENCE", "confidence": 0.95, "reason": "Small talk / casual"}

        if not staged_memory:
            return {"decision": "SILENCE", "confidence": 0.92, "reason": "No matching memory staged"}

        inquiry_hits = sum(1 for p in INQUIRY_PATTERNS if re.search(p, text))
        if inquiry_hits > 0:
            confidence = min(0.98, 0.80 + 0.06 * inquiry_hits)
            return {
                "decision": "SPEAK",
                "confidence": round(confidence, 2),
                "reason": "Direct fact inquiry with staged memory",
            }

        return {
            "decision": "SILENCE",
            "confidence": 0.85,
            "reason": "Statement only, no question/recall intent",
        }
