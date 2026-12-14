"""Read-only agent skills. The client chooses the scope on every request."""

from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
import base64
import time

from agent_core import answer
from assistant_tools import WikipediaSearch


def mail_source(encoded):
    if not isinstance(encoded, str):
        raise ValueError("Choose an exported .eml message.")
    message = BytesParser(policy=policy.default).parsebytes(base64.b64decode(encoded, validate=True))
    part = message.get_body(preferencelist=("plain",))
    if part is None:
        raise ValueError("This message has no plain text. Paste the text instead.")
    try:
        body = part.get_content().strip()
    except (LookupError, UnicodeError):
        raise ValueError("Unsupported message encoding. Paste the text instead.") from None
    if not body or len(body) > 20000:
        raise ValueError("Choose a nonempty message up to 20,000 characters.")
    try:
        date = parsedate_to_datetime(str(message["Date"]))
        if not date.tzinfo:
            raise ValueError
        created = int(date.timestamp() * 1000)
    except (TypeError, ValueError, OverflowError, OSError):
        raise ValueError("The email needs a valid date and time zone.") from None
    title = f'{message["Subject"] or "Email"} · {message["From"] or "Unknown sender"}'
    return {"title": title[:250], "text": body, "created": created, "kind": "Email"}


def run_agent(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a request object.")
    skill = data.get("skill", "memory")
    if skill == "import-email":
        return mail_source(data.get("message"))
    query = data.get("query")
    if not isinstance(query, str) or not 0 < len(query.strip()) <= 3000:
        raise ValueError("Enter a request of up to 3,000 characters.")
    if skill == "wikipedia":
        if set(data) != {"skill", "query"} or len(query) > 150 or "\n" in query:
            raise ValueError("Provide just one short public article title.")
        result = WikipediaSearch(timeout=6).search(query)
        if not result:
            return {"state": "blocked", "text": "No verified article returned. Check connectivity or try a more specific title."}
        return {"state": "done", "text": result.text, "url": result.sources[0]}
    if skill != "memory":
        raise ValueError("Unknown skill.")
    sources = data.get("sources")
    if not isinstance(sources, list) or len(sources) > 800:
        raise ValueError("Choose a smaller collection of notes.")
    return answer({"query": query, "sources": sources, "context": data.get("context", []),
                   "now": int(time.time() * 1000)})
