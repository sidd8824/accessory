"""Small bilingual recall vocabulary. Never rewrite the saved source."""
import re
import unicodedata

# Python's \w drops vowel signs and viramas in Devanagari.
TOKEN = re.compile(r"(?:[^\W_]|[\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963])+")
LABELS = {
    "स्टूडियो": "studio", "स्टुडियो": "studio", "सर्वर": "server",
    "प्रोटोटाइप": "prototype", "प्रोजेक्ट": "project", "डेटाबेस": "database",
    "बजट": "budget", "कीमत": "price", "लागत": "cost", "छूट": "discount",
    "डिस्काउंट": "discount", "डेडलाइन": "deadline", "तारीख": "date",
    "समय": "time", "कब": "when", "कौन": "who", "कहाँ": "where", "कहां": "where",
    "और": "and", "या": "or", "शायद": "maybe", "प्रतिशत": "percent",
    "हजार": "thousand", "हज़ार": "thousand", "hazaar": "thousand", "hazar": "thousand",
    "रुपये": "INR", "रुपए": "INR", "रुपया": "INR",
    "सोमवार": "Monday", "मंगलवार": "Tuesday", "बुधवार": "Wednesday",
    "गुरुवार": "Thursday", "शुक्रवार": "Friday", "शनिवार": "Saturday", "रविवार": "Sunday",
}
FILLERS = set("""का की के था थी थे है हैं कितना कितनी कितने क्या हुआ हुई तय फाइनल
बताओ बताना याद में पर हमें हमारा हमने लिए मुझे
ka ki ke tha thi the hai hain kitna kitni kitne kya kab hua hui tay final batao batana yaad""".split())
UNSURE = re.compile(r"शायद|नहीं|नही|अनिश्चित|अपुष्ट|तय नहीं|पता नहीं")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalize(text):
    text = unicodedata.normalize("NFC", text).translate(_DIGITS)
    return TOKEN.sub(lambda m: LABELS.get(m[0].casefold(), m[0]), text)


def tokens(text):
    return set(TOKEN.findall(normalize(text).casefold())) - FILLERS


def search_terms(terms):
    return sorted(terms | {word for word, label in LABELS.items() if label.casefold() in terms})
