"""A narrow comparison skill for explicit, comparable quotes and budgets."""
import re
from decimal import Decimal


# Require a single role and a single explicit currency amount per clause.
_AMOUNT = re.compile(
    r"(?P<currency>[₹$€£]|INR|USD|EUR|GBP)\s*"
    r"(?P<n>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)(?!\d|[,.]\d)"
    r"(?:\s*(?:/|per\s+)(?P<period>month|year|week|day|hour)\b)?", re.I)
_ROLE = re.compile(r"\b(quote|quoted|quotation|budget|limit|cap)\b", re.I)
_UNSAFE = re.compile(r"\b(not|old|draft|previous|maybe|around|excluding|tax|plus|tentative|"
                     r"discount|off|between|formerly|from|rejected|estimate|estimated|or|"
                     r"lakh|crore|thousand|million|annual|monthly|annually|daily|weekly|"
                     r"hourly|each|per|approximately)\b|[%?~+–—/-]", re.I)


def comparison_subject(query):
    if (not re.search(r"\b(quote|quotation|quoted)\b", query)
            or not re.search(r"\b(budget|cap|limit)\b", query)
            or not re.search(r"\b(compare|gap|difference|over|above|under|below|versus|vs|within)\b", query)):
        return None
    return re.sub(r"\b(compare|supplier|quote|quotation|quoted|budget|approved|cap|limit|against|"
                  r"gap|difference|between|over|above|under|below|versus|vs|within|by)\b", " ", query)


def compare(rows):
    values = {"budget": {}, "quote": {}}
    for row in rows:
        for clause in re.split(r"(?<=[.!])\s+|[;\n]", row.text):
            matches = list(_AMOUNT.finditer(clause))
            roles = _ROLE.findall(clause) or _ROLE.findall(row.title)
            if not roles:
                continue
            if not matches and not re.search(r"\d", clause):
                continue
            roles = {"quote" if s.lower().startswith("quot") else "budget" for s in roles}
            if len(roles) != 1 or len(matches) != 1:
                return None
            item = matches[0]
            rest = _AMOUNT.sub(" ", clause)
            if (_UNSAFE.search(rest) or re.search(r"\d", rest)
                    or re.match(r"\w", clause[item.end():])):
                return None
            unit = item["currency"].upper()
            unit = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(unit, unit)
            key = (unit, (item["period"] or "").lower(), Decimal(item["n"].replace(",", "")))
            values[roles.pop()][key] = row
    if any(len(group) != 1 for group in values.values()):
        return None
    (currency, period, budget), budget_row = next(iter(values["budget"].items()))
    (other, rate, quote), quote_row = next(iter(values["quote"].items()))
    if (currency, period) != (other, rate):
        return None
    def money(value):
        return currency + format(value, ",f") + (f"/{period}" if period else "")
    relation = "above" if quote > budget else "below"
    detail = f"{money(abs(quote - budget))} {relation} budget" if quote != budget else "Exactly on budget"
    return (f"Quote {money(quote)} · Budget {money(budget)}\n{detail}.",
            list(dict.fromkeys([quote_row, budget_row])))
