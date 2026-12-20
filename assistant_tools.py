"""Public lookup providers and local draft-only assistance for Wingman."""

from __future__ import annotations

import json
import os
import re
import ssl
import sys
from dataclasses import dataclass
from recall_language import tokens
from http.client import HTTPException
from unicodedata import category
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class WebAnswer:
    text: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class EmailDraft:
    recipient: str
    subject: str
    body: str


_PUBLIC_TOPICS = {
    "ada lovelace": "Ada Lovelace",
    "duckdb": "DuckDB",
    "james webb space telescope": "James Webb Space Telescope",
    "javascript": "JavaScript",
    "large language models": "Large language model",
    "large language model": "Large language model",
    "llm": "Large language model",
    "photosynthesis": "Photosynthesis",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "python": "Python (programming language)",
    "quantum computing": "Quantum computing",
    "rag": "Retrieval-augmented generation",
    "reinforcement learning": "Reinforcement learning",
    "retrieval augmented generation": "Retrieval-augmented generation",
    "retrieval-augmented generation": "Retrieval-augmented generation",
    "rust": "Rust (programming language)",
    "sqlite": "SQLite",
    "webassembly": "WebAssembly",
}

_PUBLIC_MODELS = frozenset({
    "gpt-3.5-turbo", "gpt-4", "gpt-4-turbo",
    "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano",
    "gpt-5", "gpt-5-mini", "gpt-5-nano", "o1", "o3", "o3-mini", "o4-mini",
})

_PRICING_QUESTION = re.compile(
    r"(?:(?:how much|what) (?:does|would) (.+?) cost|"
    r"what (?:is|are) (?:the )?(?:current )?(?:api )?(?:price|prices|pricing|cost) "
    r"(?:of|for) (.+)|"
    r"(?:what (?:is|are) )?(.+?)(?: api)? (?:price|prices|pricing|cost))"
)
_MODEL_REFERENCE = r"(?:it|(?:this|that|the) model|the model we (?:picked|chose|selected))"
_PRICING_FOLLOWUP = re.compile(
    rf"(?:(?:how much|what) (?:does|would) {_MODEL_REFERENCE} cost|"
    r"(?:what (?:is|are) )?(?:its|the model's|this model's|that model's) "
    r"(?:current )?(?:api )?(?:price|prices|pricing|cost)|"
    r"what (?:is|are) (?:the )?(?:current )?(?:api )?(?:price|prices|pricing|cost) "
    rf"(?:of|for) {_MODEL_REFERENCE})"
)


def focused_query(question: str, memory: dict | None = None) -> str | None:
    """Return a known public title or model-pricing query for the pilot.

    Only predefined public terms can appear in the result. For a pricing
    follow-up, a caller may pass an explicitly public API identifier in
    memory["public_model"], or save a standalone "Public model: gpt-4o-mini"
    line in the note summary. The model identifier must be supported. Free-form
    note content, including unmarked model mentions, stays local.
    """
    question = " ".join(question.casefold().split()).rstrip("?.! ")
    question = re.sub(r"^(?:and |please )", "", question)
    question = question.replace("what's ", "what is ").replace("’", "'")

    if _PRICING_FOLLOWUP.fullmatch(question):
        model = _public_model_from_note(memory or {})
        return f"{model} API pricing" if model else None

    pricing = _PRICING_QUESTION.fullmatch(question)
    if pricing:
        model = next(group for group in pricing.groups() if group is not None)
        model = re.sub(r"^(?:the |openai )+", "", model.removesuffix(" model"))
        model = model.replace(" mini", "-mini").replace(" nano", "-nano")
        return f"{model} API pricing" if model in _PUBLIC_MODELS else None

    topic = re.sub(
        r"^(?:what (?:is|are) |who (?:is|was) |tell me about |look up |"
        r"search (?:the web )?for |define |explain )",
        "",
        question,
    )
    return _PUBLIC_TOPICS.get(topic)


def _public_model_from_note(memory: dict) -> str | None:
    public_model = memory.get("public_model")
    if isinstance(public_model, str):
        model = public_model.strip().casefold()
        return model if model in _PUBLIC_MODELS else None

    summary = memory.get("summary")
    if not isinstance(summary, str):
        return None
    markers = re.findall(r"^Public model:[ \t]*([^\r\n]+)\r?$", summary, re.I | re.M)
    if len(markers) != 1:
        return None
    model = markers[0].strip().casefold()
    return model if model in _PUBLIC_MODELS else None


class DemoSearch:
    """Offline, canned responses for the pilot demo."""

    _ANSWERS = {
        "sqlite": WebAnswer(
            "Embedded relational database engine.",
            ("https://www.sqlite.org/about.html",),
        ),
        "gpt-4o-mini api pricing": WebAnswer(
            "Demo fixture only: $1 per million input tokens and $2 per million output tokens. These values are fictional.",
            ("demo://wingman/model-pricing",),
        ),
    }

    def search(self, query: str) -> WebAnswer | None:
        return self._ANSWERS.get(" ".join(query.casefold().split()))


def _read_json(request, timeout):
    try:
        response = urlopen(request, timeout=timeout)
    except URLError as exc:
        # A python.org install may have no CA bundle configured.
        if (not isinstance(exc.reason, ssl.SSLCertVerificationError)
                or sys.platform != "darwin" or os.environ.get("SSL_CERT_FILE")):
            raise
        context = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
        response = urlopen(request, timeout=timeout, context=context)
    with response:
        max_bytes = 128 * 1024
        raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("Search response is too large.")
    return json.loads(raw)


def _plain_text(text):
    return " ".join("".join(
        " " if char.isspace() else char
        for char in text if char.isspace() or category(char) not in {"Cc", "Cf", "Cs"}
    ).split())


class WikipediaSearch:
    """No-key English Wikipedia article introductions for public topics.

    Uses an exact article title or a Wikipedia redirect. Disambiguation
    pages and current API pricing are outside this provider's coverage.
    """

    def __init__(self, timeout: float = 3.0):
        self.timeout = timeout

    def search(self, query: str) -> WebAnswer | None:
        title = query.strip()
        if not title or "|" in title or title.casefold().endswith(" api pricing"):
            return None

        params = urlencode({
            "action": "query",
            "prop": "extracts|pageprops",
            "exintro": "1",
            "explaintext": "1",
            "exsentences": "2",
            "redirects": "1",
            "titles": title,
            "format": "json",
            "formatversion": "2",
        })
        request = Request(
            f"https://en.wikipedia.org/w/api.php?{params}",
            headers={
                "Accept": "application/json",
                "User-Agent": "WingmanPilot/1.0 (https://github.com/sidd8824/accessory)",
            },
        )
        try:
            payload = _read_json(request, self.timeout)
            pages = payload["query"]["pages"]
            if not isinstance(pages, list) or len(pages) != 1:
                return None
            page = pages[0]
            if any(flag in page for flag in ("missing", "invalid")):
                return None
            if "disambiguation" in page.get("pageprops", {}):
                return None
            canonical_title = page["title"].strip()
            extract = _plain_text(page["extract"])
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
            return None

        if not canonical_title or not extract:
            return None
        slug = quote(canonical_title.replace(" ", "_"), safe="")
        return WebAnswer(extract, (f"https://en.wikipedia.org/wiki/{slug}",))


class TavilySearch:
    """Optional current web search with links and official pricing sources."""

    def __init__(self, api_key: str, timeout: float = 5.0):
        self.api_key = api_key
        self.timeout = timeout

    def search(self, query: str) -> WebAnswer | None:
        pricing = query.casefold().endswith(" api pricing")
        model = query[:-len(" API pricing")].casefold() if pricing else ""
        body = {
            "query": query,
            "search_depth": "basic",
            "include_answer": "basic",
            "max_results": 4,
        }
        if pricing:
            body["include_domains"] = ["openai.com"]
        request = Request(
            "https://api.tavily.com/search", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        request.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        try:
            payload = _read_json(request, self.timeout)
            answer = payload["answer"]
            if not isinstance(answer, str) or not answer.strip():
                return None
            answer = _plain_text(answer)
            sources = []
            for result in payload["results"]:
                url = result["url"]
                if _plain_text(url) != url or " " in url:
                    continue
                parsed = urlsplit(url)
                host = parsed.hostname or ""
                if parsed.scheme != "https" or not host or parsed.username or parsed.password:
                    continue
                if pricing and host != "openai.com" and not host.endswith(".openai.com"):
                    continue
                snippet = result.get("content", "").strip()
                if pricing and (model not in snippet.casefold() or not re.search(
                    r"(?:\$|USD\s+)\s*\d", snippet, re.IGNORECASE
                )):
                    continue
                if snippet and url not in sources:
                    sources.append(url)
            if pricing:
                answer = f"Search summary. Verify rates at the source. {answer}"
            return WebAnswer(answer, tuple(sources)) if answer and sources else None
        except (OSError, HTTPException, KeyError, ValueError, TypeError, AttributeError):
            return None


_EMAIL_ADDRESS = re.compile(r"[\w.+%-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_RECIPIENT_NAME = re.compile(r"[^\W\d_]+(?:[-'’ ][^\W\d_]+)*")
_AMBIGUOUS_RECIPIENT = re.compile(
    r"\b(?:and|or|cc|bcc|him|her|them|someone|everyone|team|group|me|us|you|my|our|the|"
    r"this|that|a|an|confirm|follow|ask|check|update|share|send|about|regarding|with|"
    r"today|tomorrow|tonight|yesterday|next|at|by)\b", re.I
)
_TOPIC = re.compile(r"\s+(?:about|regarding|on|for|from|with|covering|summarizing|today|yesterday|last)\b", re.I)


def draft_recipient(request: str) -> tuple[str, str]:
    """Remove the addressee from source lookup, keeping any topic or date."""
    request = " ".join(request.split()).rstrip("?.! ")
    match = re.search(r"\bto\s+(.+)", request, re.I)
    if match and re.search(r"\be-?mail\b", request[:match.start()], re.I) and not re.search(
        r"\be-?mail\s*$", request[:match.start()], re.I
    ):
        match = None
    if not match:
        raise ValueError("Who should receive the draft? Try asking for a follow-up email to Rahul.")
    tail = match[1]
    topic = _TOPIC.search(tail)
    end = topic.start() if topic else len(tail)
    recipient = " ".join(tail[:end].rstrip(",").split())
    if not _EMAIL_ADDRESS.fullmatch(recipient):
        if not _RECIPIENT_NAME.fullmatch(recipient) or _AMBIGUOUS_RECIPIENT.search(recipient):
            raise ValueError("Give one recipient's name or email address for the draft.")
        recipient = " ".join(part.capitalize() if part.islower() else part for part in recipient.split())
    return recipient, request[:match.start()] + tail[end:]


def draft_greeting(recipient: str) -> str:
    return f"Hi {recipient}," if recipient and "@" not in recipient else "Hi,"


def draft_email(request: str, memory: dict | None = None) -> EmailDraft:
    """Draft to one named recipient or address using the selected local summary."""
    if not re.match(r"^\s*(?:please\s+)?(?:draft|write|compose)\s+(?:an?\s+)?"
                    r"(?:follow[- ]up\s+)?e-?mail\b", request, re.I):
        raise ValueError("Who should receive the draft? Try asking for a follow-up email to Rahul.")
    recipient, lookup = draft_recipient(request)

    memory = memory or {}
    summary = memory.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("Choose a saved note or open a recall answer before drafting a follow-up.")

    topic = memory.get("topic")
    topic = " ".join(topic.split()) if isinstance(topic, str) else ""
    # This route only has one selected note. Never silently use it for a different topic.
    suffix = re.split(r"\be-?mail\b", lookup, maxsplit=1, flags=re.I)[-1]
    requested = tokens(suffix) - set("about regarding on for from with covering summarizing the a an that this it".split())
    if not requested <= tokens(topic + " " + summary):
        raise ValueError("Choose a saved note matching the requested topic before drafting.")
    subject = f"Follow-up on {topic}" if topic else "Following up"
    greeting = draft_greeting(recipient)
    body = (
        f"{greeting}\n\nI wanted to follow up and recap where things stand.\n\n"
        f"{summary.strip()}\n\nLet me know if I missed anything.\n\nThanks"
    )
    return EmailDraft(recipient=recipient, subject=subject, body=body)
