"""Whole-word Bangla intent and quiz answer matching with Unicode NFC normalization."""

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence

PUNCT_RE = re.compile(r"[।,.\?!;:\-\(\)\"'\[\]\{\}]+")

CHOICE_SYNONYMS = {
    0: {"এক", "একটা", "একটি", "১", "1", "প্রথম", "একে"},
    1: {"দুই", "তুই", "দুইটা", "দুইটি", "দুটি", "২", "2", "দ্বিতীয়", "দুইয়ে"},
    2: {"তিন", "তিনটা", "তিনটি", "তিনি", "টিন", "৩", "3", "তৃতীয়", "তিনে"},
}

HOMOPHONES = {
    "বিষ": "বিশ",
    "দয়াল": "দোয়েল",
    "দোয়াল": "দোয়েল",
    "দইল": "দোয়েল",
    "কোলাপ": "গোলাপ",
    "সাপলা": "শাপলা",
    "সাপলার": "শাপলা",
    "শাপলার": "শাপলা",
    "সবা": "জবা",
    "অর্গো": "বর্গ",
    "20": "বিশ",
    "২০": "বিশ",
    "7": "সাত",
    "৭": "সাত",
    "5": "পাঁচ",
    "৫": "পাঁচ",
    "9": "নয়",
    "৯": "নয়",
    "10": "দশ",
    "১০": "দশ",
    "25": "পঁচিশ",
    "২৫": "পঁচিশ",
    "সাতটি": "সাত",
    "সাতটা": "সাত",
    "পাঁচটি": "পাঁচ",
    "পাঁচটা": "পাঁচ",
    "নয়টি": "নয়",
    "নয়টা": "নয়",
    "দশটি": "দশ",
}


def normalize_bn(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = PUNCT_RE.sub(" ", text)
    return " ".join(text.lower().split())


def tokenize(text: str) -> List[str]:
    norm = normalize_bn(text)
    if not norm:
        return []
    return [HOMOPHONES.get(w, w) for w in norm.split()]


def match_yes_no(text: str, intents_cfg: Dict[str, Sequence[str]]) -> Optional[str]:
    """Match whole words; strictly checks 'no' before 'yes'."""
    words = set(tokenize(text))
    if not words:
        return None
    raw_no = intents_cfg.get("no") if "no" in intents_cfg else intents_cfg.get(False, [])
    raw_yes = intents_cfg.get("yes") if "yes" in intents_cfg else intents_cfg.get(True, [])
    extra_no = {"নাহ", "দরকার"}
    extra_yes = {"ওকে", "ok", "okay", "আচ্ছা", "চলো", "চল", "খেলি", "খেলা", "শুরু", "ঠিক", "হুম", "হু"}
    no_words = {normalize_bn(w) for w in raw_no} | extra_no
    yes_words = {normalize_bn(w) for w in raw_yes} | extra_yes

    if words & no_words:
        return "no"
    if words & yes_words:
        return "yes"
    return None


def match_answer(text: str, options: Sequence[str]) -> Optional[int]:
    """Match quiz answer by option text (whole words) or 'এক/দুই/তিন'."""
    norm = normalize_bn(text)
    words = set(tokenize(text))
    if not words:
        return None

    # 1. Exact option text or whole-word match against each option's distinctive words
    for idx, opt in enumerate(options[:3]):
        opt_norm = normalize_bn(opt)
        if not opt_norm:
            continue
        if opt_norm == norm:
            return idx
        # Normalize option words too, so spoken "সাত" matches the option "সাতটি"
        # (HOMOPHONES already maps those classifier forms).
        opt_words = set(tokenize(opt))
        # Match if all words of option appear, or any distinctive word (>=3 chars) matches whole-word
        if opt_words and opt_words.issubset(words):
            return idx
        for ow in opt_words:
            if len(ow) >= 3 and ow in words:
                return idx

    # 2. Spoken choice number ("এক", "দুই", "তিন")
    for idx, syns in CHOICE_SYNONYMS.items():
        if idx < len(options) and (words & syns):
            return idx

    return None
