"""Search logic for the engineering store locator.

Pure Python (no Streamlit) so it can be tested on its own.
Search order, most specific first:
  1. SAP code (unique)           -> exactly one item
  2. Serial number               -> exactly one item
  3. Model / part number         -> items whose description contains it
  4. Rack / side rack / oil room -> everything stored there
  5. Machine and/or category     -> every item under it
  6. Fuzzy description match     -> closest descriptions (handles typos)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

DATA_FILE = Path(__file__).parent / "data" / "materials.csv"

# Extra words people use for a category.
CATEGORY_SYNONYMS = {
    "vfd": "inverter",
    "drive": "inverter",
    "drives": "inverter",
    "invertor": "inverter",
    "heating": "heater",
    "element": "heater",
    "conveyor belt": "belt",
    "lubricant": "oil",
    "diesel": "oil",
}

STOPWORDS = {
    "where", "is", "the", "a", "an", "of", "for", "find", "show", "me", "all",
    "items", "item", "parts", "part", "spare", "spares", "location", "locate",
    "what", "which", "in", "on", "under", "list", "give", "get", "please",
    "search", "can", "you", "i", "need", "want", "stock", "kept", "stored",
    "machine", "category", "material", "materials", "and", "with", "do", "we",
    "have", "how", "many", "there", "are", "hello", "hey", "salam", "aoa", "thanks",
    "thank", "tell", "about", "check", "looking",
}

BOT_NAME = "Product Tracker"

# Small talk: (intent, pattern). Checked in this order of priority when replying.
SMALL_TALK = [
    ("bye", r"\b(bye|goodbye|good bye|allah hafiz|khuda hafiz|see you|take care)\b"),
    ("thanks", r"\b(thanks?|thank you|thankyou|thx|shukriya|jazakallah\w*)\b"),
    ("creator", r"\b(who (made|created|built|developed|designed) (you|u|this))\b"),
    ("capability", r"\b(what (can|do|could|will) (you|u) do|what (you|u) (do|can do|offer)|what do you offer|"
                   r"how (can|could|will|do) (you|u) help( me)?|how (do|does) (this|it|you|u) work|"
                   r"how (to|do i|can i) use( this| it| you)?|"
                   r"what (is|s) your (purpose|job|work|role|function)|your (purpose|job|work|role|function)|"
                   r"what are (you|u) (for|used for)|"
                   r"(aap|ap|tum) kya (karte|krte|kar sakte|kr skte)( ho| hain)?|kya kar sakte ho)\b"),
    ("identity", r"\b(who (are|r) (you|u)|what (are|r) (you|u)|what is your name|whats your name|your name|"
                 r"introduce yourself|tell me about (yourself|you)|about (you|yourself)|"
                 r"what (is|s) (this|product tracker)( app| bot| chatbot| tool)?)\b"),
    ("how", r"\b(how (are|r) (you|u)( doing)?|how is it going|hows it going|how do you do|whats up|kya haal\w*|kaise ho|kesay ho)\b"),
    ("greet", r"\b(hi+|hello+|hey+|salam|salaam|aoa|assalam\w*|asalam\w*|good (morning|afternoon|evening)|help|start)\b"),
    ("ack", r"\b(i am (good|fine|ok|okay|great)|im (good|fine|ok|okay|great)|ok|okay|fine|good|great|nice|cool|perfect|alright|me too|same|no|nothing|thats all)\b"),
]
FILLER = {"and", "you", "too", "so", "very", "much", "well", "there", "dear", "bro", "sir",
          "please", "doing", "also", "i", "am", "is", "its", "it", "a", "the", "to", "jee", "ji", "yes",
          "hai", "hain", "ho", "aap", "ap", "tum", "kya", "sab", "theek", "me", "my", "your", "u", "r",
          "this", "that", "do", "can", "exactly", "actually", "about", "tell", "what", "who", "then",
          "now", "kindly", "here", "basically", "exactly", "again"}

REPLIES = {
    "bye": "Goodbye! Have a nice day.",
    "thanks": "You're welcome! Is there anything else I can help you with?",
    "identity": (f"I am {BOT_NAME}, the Engineering Store Assistant. I help you locate spare parts in the store "
                 "and provide their rack, side and bin location along with the current stock details."),
    "capability": ("I help you find spare parts in the engineering store. For any item, I provide its rack, side and "
                   "bin location, the store layout showing where it is kept, and its stock details: physical quantity, "
                   "SAP quantity, and minimum and maximum levels. You can search using the SAP code, item description, "
                   "machine name or category."),
    "creator": "I was developed for the engineering store team to make locating spare parts quick and easy.",
    "how": "I'm good, thank you! How can I help you?",
    "greet": "Hello! How can I help you today?",
    "ack": "Great! How can I help you?",
}


QUESTION_WORDS = {"what", "who", "why", "how", "when", "which", "can", "could", "would", "should", "do",
                  "does", "is", "are", "will", "tell", "kya", "kaise", "kyun"}
OFF_TOPIC = ("I'm sorry, I can only assist with locating spare parts in the engineering store. "
             "Please share the SAP code, item description, machine name or category of the item you are looking for.")


def small_talk(query: str) -> str | None:
    """Reply for greetings / chit-chat, or None if the message is an actual search."""
    text = re.sub(r"[^a-z0-9\s]", " ", query.lower().replace("'", ""))
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    found = []
    rest = text
    for intent, pattern in SMALL_TALK:
        if re.search(pattern, rest):
            found.append(intent)
            rest = re.sub(pattern, " ", rest)
    if not found or any(w not in FILLER for w in rest.split()):
        return None  # there is something else in the message -> treat as a search
    if "how" in found and "greet" in found:
        return "Hello! I'm good, thank you. How can I help you?"
    return REPLIES[found[0]]


@dataclass
class SearchResult:
    kind: str  # sap | serial | model | location | machine | category | fuzzy | chat | none
    label: str  # human-readable description of what matched
    items: pd.DataFrame = field(default_factory=pd.DataFrame)


def load_materials(path: Path = DATA_FILE) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str).fillna("")
    for col in df.columns:
        df[col] = df[col].str.strip()
    df["_compact"] = df["material"].map(_compact)
    return df


def _compact(text: str) -> str:
    """Lowercase and strip everything except letters and digits."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9.]+", text.lower())


def _rack_key(rack: str) -> str:
    """'Rack-02' -> 'rack 2', 'Side Rack-04' -> 'side rack 4', 'Oil Room' -> 'oil room'."""
    m = re.match(r"\s*(side\s*rack|rack)\s*-?\s*0*(\d+)", rack, re.I)
    if m:
        kind = "side rack" if "side" in m.group(1).lower() else "rack"
        return f"{kind} {int(m.group(2))}"
    return rack.strip().lower()


def search(query: str, df: pd.DataFrame) -> SearchResult:
    q = query.strip()
    ql = q.lower()
    if not q:
        return SearchResult("chat", REPLIES["greet"])
    reply = small_talk(q)
    if reply:
        return SearchResult("chat", reply)

    tokens = _words(ql)

    # 1. SAP code
    sap_hits = df[df["sap_code"].isin([t for t in tokens if t.isdigit()])]
    if not sap_hits.empty:
        return SearchResult("sap", "SAP code " + ", ".join(sap_hits["sap_code"]), sap_hits)

    # 2. Serial number
    serial_hits = df[df["serial"].isin([t for t in tokens if t.isdigit()])]
    if not serial_hits.empty:
        return SearchResult("serial", "Serial " + ", ".join(serial_hits["serial"]), serial_hits)

    # 3. Model / part number: any chunk containing a digit, matched without punctuation.
    #    Try the raw query split on spaces too, so "22A-D4P0N104" stays one chunk.
    chunks = {_compact(c) for c in re.split(r"\s+", ql)} | {_compact(t) for t in tokens}
    chunks = {c for c in chunks if len(c) >= 3 and re.search(r"\d", c) and re.search(r"[a-z]", c)}
    if chunks:
        mask = df["_compact"].map(lambda d: any(c in d for c in chunks))
        if mask.any():
            return SearchResult("model", "Part / model number", df[mask])

    # 4. Location: rack, side rack, oil room
    m = re.search(r"(side\s*rack|rack)\s*-?\s*0*(\d+)", ql)
    if m:
        kind = "side rack" if "side" in m.group(1) else "rack"
        key = f"{kind} {int(m.group(2))}"
        hits = df[df["rack"].map(_rack_key) == key]
        side = re.search(r"\b([ab])[\s-]*side\b|\bside[\s-]*([ab])\b", ql)
        if side and not hits.empty:
            s = (side.group(1) or side.group(2)).upper()
            hits = hits[hits["side"].str.upper() == s]
            key += f", side {s}"
        return SearchResult("location", key.title(), hits)
    if "oil room" in ql:
        hits = df[df["rack"].str.lower() == "oil room"]
        return SearchResult("location", "Oil Room", hits)

    # 5. Machine and category
    content = [t for t in tokens if t not in STOPWORDS and len(t) >= 3]
    content_text = " ".join(content)

    def word_present(word: str) -> bool:
        return any(fuzz.ratio(word, t) >= 85 for t in content)

    machines = [
        mname for mname in df["machine"].unique()
        if mname and (
            fuzz.ratio(mname.lower(), content_text) >= 85
            or all(word_present(w) for w in mname.lower().split())
        )
    ]

    wanted_categories = set()
    for phrase, cat in CATEGORY_SYNONYMS.items():
        if " " in phrase and phrase in ql:
            wanted_categories.add(cat)
        elif phrase in content:
            wanted_categories.add(cat)
    for cat in df["category"].unique():
        c = cat.lower()
        if any(fuzz.ratio(c, t) >= 85 or fuzz.ratio(c + "s", t) >= 90 for t in content):
            wanted_categories.add(c)
    categories = [c for c in df["category"].unique() if c.lower() in wanted_categories]

    if machines or categories:
        mask = pd.Series(True, index=df.index)
        parts = []
        if machines:
            mask &= df["machine"].isin(machines)
            parts.append("Machine: " + ", ".join(machines))
        if categories:
            mask &= df["category"].isin(categories)
            parts.append("Category: " + ", ".join(categories))
        hits = df[mask]
        if hits.empty:  # machine and category don't overlap -> show both groups
            hits = df[df["machine"].isin(machines) | df["category"].isin(categories)]
        kind = "machine" if machines else "category"
        return SearchResult(kind, " · ".join(parts), hits)

    # 6. Fuzzy description match
    if content:
        choices = df["material"].str.lower().to_dict()
        matches = process.extract(content_text, choices, scorer=fuzz.WRatio, limit=len(df))
        good = [(score, idx) for _, score, idx in matches if score >= 70]
        if good:
            best = good[0][0]
            keep = [idx for score, idx in good if score >= best - 8]
            return SearchResult("fuzzy", "Closest matches", df.loc[keep])

    # Nothing found. A general question (not an item search) gets a polite formal reply.
    first = tokens[0] if tokens else ""
    if not re.search(r"\d", ql) and first not in {"where", "find", "locate", "show", "search", "get"} and (
        q.endswith("?") or first in QUESTION_WORDS
    ):
        return SearchResult("chat", OFF_TOPIC)
    return SearchResult("none", q)
