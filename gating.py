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

    def evaluate_user_response(
        self, user_speech: str, staged_memory: Optional[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Analyze what the user actually said during their turn:
          - SILENCE: user already stated the right fact.
          - WHISPER: user stayed quiet OR is stalling/thinking aloud ("um", "last week...").
          - CORRECT: user stated a wrong number/entity (e.g. "60k" instead of "45k").
        """
        if not staged_memory:
            return {"action": "SILENCE", "reason": "No memory staged", "prefix": ""}

        speech = user_speech.strip().lower().replace(",", "")
        if not speech:
            return {"action": "WHISPER", "reason": "User hesitated silently", "prefix": ""}

        summary = staged_memory.get("summary", "").lower().replace(",", "")

        # Extract core numbers (normalize 45000 -> 45, 45k -> 45)
        def extract_core_nums(text: str) -> set:
            nums = set()
            for m in re.findall(r"\b(\d+(?::\d+)?)\s*(k|thousand)?\b", text):
                val, unit = m[0], m[1]
                if val.endswith("000") and len(val) > 3:
                    val = val[:-3]
                nums.add(val)
            return nums

        mem_nums = extract_core_nums(summary)
        user_nums = extract_core_nums(speech)

        # Check stalling / uncertainty phrases
        stall_patterns = [
            r"\b(uh+|um+|hmm+|err+)\b",
            r"\b(i think|maybe|not sure|let me think|wait|forgot|don'?t remember|last week)\b",
            r"\b(what was|something like|around)\b",
        ]
        is_stalling = any(re.search(p, speech) for p in stall_patterns)

        # Check key technical/entity terms in memory (e.g. sqlite, lancedb)
        mem_entities = [w for w in ["sqlite", "lancedb", "15th", "nov"] if w in summary]
        matched_entity = any(e in speech for e in mem_entities)

        # 1. Wrong number stated (e.g. user said 60 instead of 45)
        if mem_nums and user_nums and not (mem_nums & user_nums):
            return {
                "action": "CORRECT",
                "reason": f"User said {sorted(user_nums)}, memory has {sorted(mem_nums)}",
                "prefix": "No, ",
            }

        # 2. Wrong competing entity (e.g. postgres when memory says sqlite)
        if "sqlite" in summary and "postgres" in speech and "sqlite" not in speech:
            return {
                "action": "CORRECT",
                "reason": "User named wrong database (PostgreSQL)",
                "prefix": "No, ",
            }

        # 3. User stated the right number or entity without stalling
        has_right_fact = bool(mem_nums & user_nums) or matched_entity
        if has_right_fact and not is_stalling:
            return {"action": "SILENCE", "reason": "User answered correctly", "prefix": ""}

        # 4. User is stalling / thinking aloud / vague
        if is_stalling:
            return {"action": "WHISPER", "reason": "User is stalling/uncertain", "prefix": ""}

        return {"action": "WHISPER", "reason": "User did not state the key fact", "prefix": ""}
