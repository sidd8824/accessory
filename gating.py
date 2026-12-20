"""
Intervention Gating Engine (SPEAK vs. SILENCE)
Decides whether Wingman should whisper a micro-nudge or stay silent.
Designed with the exact input/output contract we will later swap to a fine-tuned SLM.
"""

import re
from typing import Dict, Any, Optional

from recall_language import normalize, UNSURE
from copilot import compare_recall_reply, recall_facts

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
    r"\bkya haal(?: hai| chal)?\b",
    r"\bkaise ho\b",
    r"\bnamaste\b",
]

INQUIRY_PATTERNS = [
    r"\?$",
    r"^(?:(?:hey|hi|hello|please|so)[, ]+)*(?:what|when|who|where|which)\b",
    r"^how (much|many|long)\b",
    r"^(?:hey[, ]+)?(?:did we|was it|is the|do you remember|remember|remind me)\b",
    r"^can (?:you|we) (?:recall|tell me|remember)\b",
    r"\b(?:kitna|kitne|kitni|kab|kya|kaun|kahan|kahaan|yaad hai|batao|batana)\b",
    r"(?:कितना|कितने|कितनी|कब|क्या|कौन|कहाँ|कहां|याद है|बताओ|बताना)",
]


class InterventionGate:
    """Rule-based baseline for SPEAK vs. SILENCE before SLM fine-tuning."""

    def decide(self, utterance: str, staged_memory: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        text = utterance.strip().lower()

        if not text:
            return {"decision": "SILENCE", "confidence": 1.0, "reason": "Empty utterance"}

        inquiry = text
        for pattern in SMALL_TALK_PATTERNS:
            inquiry = re.sub(pattern, " ", inquiry)
        had_small_talk = inquiry != text
        inquiry = inquiry.strip(" ,.!?;-")
        if text.endswith("?"):
            inquiry += "?"
        inquiry_hits = sum(1 for pattern in INQUIRY_PATTERNS if re.search(pattern, inquiry))
        if had_small_talk and not any(re.search(pattern, inquiry) for pattern in INQUIRY_PATTERNS[1:]):
            return {"decision": "SILENCE", "confidence": 0.95, "reason": "Small talk / casual"}

        if not staged_memory:
            return {"decision": "SILENCE", "confidence": 0.92, "reason": "No matching memory staged"}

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

    def evaluate_user_response(
        self, user_speech: str, staged_memory: Optional[Dict[str, Any]], question: str = ""
    ) -> Dict[str, Any]:
        """Compare a spoken reply with the facts relevant to the question."""
        if not staged_memory:
            return {"action": "SILENCE", "reason": "No memory staged", "prefix": ""}

        facts = recall_facts(question, staged_memory)
        if not facts:
            return {"action": "SILENCE", "reason": "No comparable fact in memory", "prefix": ""}

        speech = user_speech.strip()
        if not speech:
            return {"action": "WHISPER", "reason": "User hesitated silently", "prefix": ""}

        if UNSURE.search(speech) or re.search(
            r"\b(?:either|or|let me think|forgot|don['’]?t remember|what was)\b",
            speech, re.IGNORECASE,
        ) or speech.endswith("?"):
            return {"action": "WHISPER", "reason": "User expressed uncertainty", "prefix": ""}

        compound = bool(re.search(
            r"\b(?:price|budget|cost|amount)\b.*\b(?:and|plus)\b.*\bdiscount\b"
            r"|\b(?:when|deadline|due|day|date)\b", normalize(question), re.IGNORECASE
        ))
        comparison = compare_recall_reply(speech, facts, require_all=compound)
        if comparison == "different":
            return {"action": "CORRECT", "reason": "User stated a different fact", "prefix": "No, "}
        if comparison == "same":
            if re.search(
                r"\b(?:maybe|possibly|probably|i think|not sure|something like)\b",
                speech, re.IGNORECASE,
            ):
                return {"action": "WHISPER", "reason": "User expressed uncertainty", "prefix": ""}
            return {"action": "SILENCE", "reason": "User answered correctly", "prefix": ""}
        return {"action": "WHISPER", "reason": "User did not state the key fact clearly", "prefix": ""}
