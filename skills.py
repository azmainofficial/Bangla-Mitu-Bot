"""
Offline dynamic Bangla skills for Mitu Bot v2.
Runs before semantic knowledge lookup (< 1ms) for:
  - Mode switches: start_quiz, start_battle, goodbye
  - Live clock & weekday (using pre-rendered Bangla stitch clips in assets/numbers/)
  - Offline Bangla arithmetic solver (addition, subtraction, multiplication, division, 0..100)
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class SkillResult:
    kind: str  # "mode_quiz", "mode_battle", "mode_bye", "clock", "day", "math"
    text: str
    number_clips: List[str] = field(default_factory=list)


_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_TO_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

# Common spoken Bangla numbers 0..100 for arithmetic parsing
_BN_NUMBER_WORDS = {
    "শূন্য": 0, "জিরো": 0,
    "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5,
    "ছয়": 6, "ছয়": 6, "সাত": 7, "আট": 8, "নয়": 9, "নয়": 9, "দশ": 10,
    "এগারো": 11, "এগার": 11, "বারো": 12, "বার": 12, "তেরো": 13, "তের": 13,
    "চৌদ্দ": 14, "পনেরো": 15, "পনের": 15, "ষোলো": 16, "ষোল": 16,
    "সতেরো": 17, "সতের": 17, "আঠারো": 18, "আঠার": 18, "উনিশ": 19, "বিশ": 20,
    "একুশ": 21, "বাইশ": 22, "তেইশ": 23, "চব্বিশ": 24, "পঁচিশ": 25,
    "ছাব্বিশ": 26, "সাতাশ": 27, "আটাশ": 28, "ঊনত্রিশ": 29, "ত্রিশ": 30,
    "চল্লিশ": 40, "পঞ্চাশ": 50, "ষাট": 60, "সত্তর": 70, "আশি": 80, "নব্বই": 90,
    "একশো": 100, "একশ": 100, "শত": 100,
}

_WEEKDAYS_BN = {
    0: ("সোমবার", "day_mon"),
    1: ("মঙ্গলবার", "day_tue"),
    2: ("বুধবার", "day_wed"),
    3: ("বৃহস্পতিবার", "day_thu"),
    4: ("শুক্রবার", "day_fri"),
    5: ("শনিবার", "day_sat"),
    6: ("রবিবার", "day_sun"),
}

_QUIZ_TRIGGERS = (
    "কুইজ খেল", "কুইজ শুরু", "কুইজ দাও", "কুইজ করি", "খেলা খেল",
    "খেলি চলো", "খেলে চলো", "চলো খেলি", "চলো খেলে", "এটা খেলি",
    "প্রশ্ন করো", "কুইজ", "quiz",
)
_MATH_GAME_TRIGGERS = (
    "দ্রুত অঙ্ক", "ম্যাথ চ্যালেঞ্জ", "ম্যাথ গেম", "অঙ্ক খেল", "অঙ্কের খেলা", "গণিত খেল", "math game",
)
_RIDDLE_GAME_TRIGGERS = (
    "ধাঁধা চ্যালেঞ্জ", "ধাঁধা খেল", "ধাঁধার খেলা", "ধাঁধা ব্যাটেল", "riddle",
)
_STORY_GAME_TRIGGERS = (
    "গল্প শোনো", "গল্প বলো", "গল্প শুনি", "মজার গল্প", "অ্যাডভেঞ্চার গল্প", "story",
)
_BATTLE_TRIGGERS = (
    "দুজন খেল", "দুইজন খেল", "টু প্লেয়ার", "ব্যাটেল", "প্রতিযোগিতা",
    "বন্ধুর সাথে খেল", "দুজনে খেল", "2 player", "battle",
)
_BYE_TRIGGERS = (
    "বিদায়", "চলে যাচ্ছি", "আসি এখন", "টাটা", "বাই বাই", "থাক আর লাগবে না",
)
_CLOCK_TRIGGERS = (
    "কয়টা বাজে", "কটা বাজে", "সময় কত", "এখন সময়", "টাইম কত", "কয়টা বাজল",
)
_DAY_TRIGGERS = (
    "আজ কী বার", "আজ কি বার", "আজকে কী বার", "আজকে কি বার", "কোন বার আজ",
)

_OP_PATTERNS = [
    ("+", ("যোগ", "প্লাস", "+")),
    ("-", ("বিয়োগ", "বিয়োগ", "মাইনাস", "-")),
    ("*", ("গুণ", "গুন", "ইনটু", "×", "*")),
    ("/", ("ভাগ", "ডিভাইড", "÷", "/")),
]


_ASR_PHONETIC_FIXES = (
    ("কুইস", "কুইজ"),
    ("উইজ", "কুইজ"),
    ("উইস", "কুইজ"),
    ("খিলি", "খেলি"),
    ("কুইচ", "কুইজ"),
    ("কুইছ", "কুইজ"),
    ("কোইজ", "কুইজ"),
    ("কুয়েজ", "কুইজ"),
    ("বেটেল", "ব্যাটেল"),
    ("ব্যাটল", "ব্যাটেল"),
    ("ব্যাটাল", "ব্যাটেল"),
    ("রবোটিক", "রোবটিক্স"),
    ("রোবটিক ", "রোবটিক্স "),
    ("জকস", "জোকস"),
    ("চোকস", "জোকস"),
    ("কৈতুক", "কৌতুক"),
)


def normalize_asr_bn(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").strip().lower()
    t = re.sub(r"[?,।!.\"'`()\[\]:;—\-]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for src, dst in _ASR_PHONETIC_FIXES:
        t = t.replace(src, dst)
    t = re.sub(r"\bরোবটিক\b", "রোবটিক্স", t)
    return t


def _norm(text: str) -> str:
    return normalize_asr_bn(text)


def to_bn_digits(n: int) -> str:
    return str(n).translate(_TO_BN_DIGITS)


def extract_bangla_number(text: str) -> Optional[int]:
    return _extract_number(text)


def _extract_number(chunk: str) -> Optional[int]:
    c = _norm(chunk).translate(_BN_DIGITS)
    m = re.search(r"\b(\d{1,4})\b", c)
    if m:
        return int(m.group(1))
    # Search longest Bangla number word first
    for word in sorted(_BN_NUMBER_WORDS.keys(), key=len, reverse=True):
        if word in c.split():
            return _BN_NUMBER_WORDS[word]
    return None


def _parse_math(text: str) -> Optional[Tuple[int, str, int]]:
    t = _norm(text)
    for op, tokens in _OP_PATTERNS:
        for tok in tokens:
            if tok in ("+", "-", "*", "/", "×", "÷"):
                idx = t.find(tok)
            else:
                m = re.search(rf"(?:^|\s){re.escape(tok)}(?:\s|$)", t)
                idx = m.start() if m else -1
            if idx != -1:
                left = t[:idx].strip()
                right = t[idx + len(tok):].strip()
                a = _extract_number(left)
                b = _extract_number(right)
                if a is not None and b is not None:
                    return (a, op, b)
    return None


def _day_period_bn(hour24: int) -> Tuple[str, str]:
    if 5 <= hour24 < 12:
        return ("সকাল", "period_shokal")
    if 12 <= hour24 < 15:
        return ("দুপুর", "period_dupur")
    if 15 <= hour24 < 18:
        return ("বিকাল", "period_bikal")
    if 18 <= hour24 < 20:
        return ("সন্ধ্যা", "period_shondha")
    return ("রাত", "period_raat")


def _number_to_clips(n: int) -> List[str]:
    """Map integer 0..100 to pre-rendered clip IDs in assets/numbers/."""
    if 0 <= n <= 100:
        return [f"n_{n}"]
    return []


def check_skills(transcript: str, now: Optional[datetime.datetime] = None) -> Optional[SkillResult]:
    t = _norm(transcript)
    if not t:
        return None

    # 1. Mode switches (mini-games & battle before generic quiz)
    for trig in _MATH_GAME_TRIGGERS:
        if trig in t:
            return SkillResult(kind="mode_math", text="দারুণ! চলো দ্রুত অঙ্ক চ্যালেঞ্জ খেলি!")

    for trig in _RIDDLE_GAME_TRIGGERS:
        if trig in t:
            return SkillResult(kind="mode_riddle", text="দারুণ! চলো বাংলা ধাঁধা চ্যালেঞ্জ খেলি!")

    for trig in _STORY_GAME_TRIGGERS:
        if trig in t:
            return SkillResult(kind="mode_story", text="চলুন একটা মজার অ্যাডভেঞ্চার গল্প শুনি!")

    # Battle before quiz since battle phrases may include "খেল"
    for trig in _BATTLE_TRIGGERS:
        if trig in t:
            return SkillResult(kind="mode_battle", text="দারুণ! চলো দুজনে মিলে ব্যাটেল কুইজ খেলি!")

    for trig in _QUIZ_TRIGGERS:
        if trig in t:
            return SkillResult(kind="mode_quiz", text="দারুণ! চলো মজার কুইজ শুরু করি!")

    for trig in _BYE_TRIGGERS:
        if trig in t:
            return SkillResult(kind="mode_bye", text="ধন্যবাদ! ক্রিয়েটিভ জুনিয়র্সে আবার দেখা হবে।")

    # 2. Live offline clock
    if any(trig in t for trig in _CLOCK_TRIGGERS):
        dt = now or datetime.datetime.now()
        period_bn, period_clip = _day_period_bn(dt.hour)
        hr12 = dt.hour % 12 or 12
        minute = dt.minute
        clips = ["w_ekhon", period_clip, f"n_{hr12}", "w_ta"]
        if minute > 0:
            clips += [f"n_{minute}", "w_minit"]
        clips.append("w_baje")
        if minute > 0:
            txt = f"এখন {period_bn} {to_bn_digits(hr12)}টা {to_bn_digits(minute)} মিনিট বাজে।"
        else:
            txt = f"এখন {period_bn} {to_bn_digits(hr12)}টা বাজে।"
        return SkillResult(kind="clock", text=txt, number_clips=clips)

    # 3. Live offline weekday
    if any(trig in t for trig in _DAY_TRIGGERS):
        dt = now or datetime.datetime.now()
        day_bn, day_clip = _WEEKDAYS_BN[dt.weekday()]
        return SkillResult(
            kind="day",
            text=f"আজ {day_bn}!",
            number_clips=["w_aj", day_clip],
        )

    # 4. Offline Bangla math solver
    parsed = _parse_math(t)
    if parsed is not None:
        a, op, b = parsed
        if op == "+":
            ans = a + b
        elif op == "-":
            ans = a - b
        elif op == "*":
            ans = a * b
        else:
            if b == 0:
                return SkillResult(kind="math", text="শূন্য দিয়ে ভাগ করা যায় না!", number_clips=["w_zero_div"])
            if a % b != 0:
                val = round(a / b, 2)
                return SkillResult(kind="math", text=f"উত্তর হবে প্রায় {str(val).translate(_TO_BN_DIGITS)}।")
            ans = a // b

        clips = ["w_uttor", "w_hobe"] + _number_to_clips(ans) if 0 <= ans <= 100 else []
        return SkillResult(
            kind="math",
            text=f"উত্তর হবে {to_bn_digits(ans)}!",
            number_clips=clips,
        )

    return None


def required_number_clips() -> List[Tuple[str, str]]:
    """Return (clip_id, bangla_text) pairs needed in assets/numbers/ for offline skills."""
    clips: List[Tuple[str, str]] = [
        ("w_ekhon", "এখন"),
        ("w_ta", "টা"),
        ("w_minit", "মিনিট"),
        ("w_baje", "বাজে।"),
        ("w_aj", "আজ"),
        ("w_uttor", "উত্তর"),
        ("w_hobe", "হবে"),
        ("w_zero_div", "শূন্য দিয়ে ভাগ করা যায় না!"),
        ("period_shokal", "সকাল"),
        ("period_dupur", "দুপুর"),
        ("period_bikal", "বিকাল"),
        ("period_shondha", "সন্ধ্যা"),
        ("period_raat", "রাত"),
        ("day_sun", "রবিবার।"),
        ("day_mon", "সোমবার।"),
        ("day_tue", "মঙ্গলবার।"),
        ("day_wed", "বুধবার।"),
        ("day_thu", "বৃহস্পতিবার।"),
        ("day_fri", "শুক্রবার।"),
        ("day_sat", "শনিবার।"),
    ]
    for n in range(0, 101):
        clips.append((f"n_{n}", to_bn_digits(n)))
    return clips
