#!/usr/bin/env python3
"""
Mitu Bot — Autonomous Gemini Native-Bangla Conversation Trainer Agent (trainer.py).

Frequently simulates realistic Bangladeshi exhibition visitors (kids, teenagers, parents,
teachers) asking natural colloquial Bangla questions based on Mitu Bot's full context,
tests MituBrain locally, and whenever Mitu misses a question:
  1. Coaches Mitu with a warm, native Bangladeshi human-style Bangla reply (never textbook/robotic,
     never mentioning Gemini/Google/OpenAI) + 5 colloquial Bangla paraphrases & keywords.
  2. Appends to knowledge.yaml, synthesizes bn-IN-TanishaaNeural WAV, and hot-reloads MituBrain.

Runs safely in the background (with daily cap & offline guard), from the Staff Dashboard
("Train with Gemini Now"), or directly from CLI: `venv/bin/python trainer.py --count 3`.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import random
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml

from brain import DialogueState, MituBrain
from learner import (
    API_ENV_FILE,
    AUDIO_DIR,
    DEFAULT_KB_PATH,
    GEMINI_MODELS,
    MANIFEST_PATH,
    _extract_json_obj,
    is_online,
    load_gemini_api_key,
    sanitize_entry,
)

log = logging.getLogger("mitu.trainer")

ROOT = Path(__file__).resolve().parent
TRAINER_LOG_PATH = ROOT / "data" / "trainer_history.jsonl"

THEMES = [
    "casual Bangladeshi small talk, greetings, feelings, and friendly banter with kids",
    "Creative Juniors robotics, coding, IoT classes, parent questions, fees, demo class, and kids' projects",
    "curious kids asking how robots, sensors, AI, drones, and coding actually work in everyday life",
    "Bangladeshi culture, food (fuska, biriyani, pitha, ilish), cricket, Dhaka life, schools, and festivals",
    "space, planets, dinosaurs, animals, human body, and surprising science questions kids love",
    "friendly emotional support, exam stress, motivation, dreams, hobbies, and playful humor in native Dhaka Bangla",
]

TRAINER_PROMPT = """You are a Native Bangladeshi Bangla Conversation Coach & Visitor Simulator for "Mitu Bot" — a cute, warm, expressive purple-eyed robot built by Creative Juniors (a renowned robotics & coding academy for kids and teenagers in Bangladesh).

Your job:
1. Think like a real Bangladeshi kid, teenager, or parent standing in front of Mitu Bot at a robotics exhibition in Dhaka.
2. Focus theme for this round: {theme}
3. Invent {count} realistic, natural, EVERYDAY COLLOQUIAL Bangladeshi Bangla questions or conversational remarks that visitors would genuinely say out loud — DO NOT duplicate any of these existing topic IDs: {existing_sample}
4. For EACH item, craft Mitu Bot's reply so she sounds like a **warm, witty, native Bangladeshi human friend** (natural Dhaka/Bangladeshi spoken Bangla like "আরে দারুণ প্রশ্ন করেছ তো!", "সত্যি বলতে কী...", "একদম পারবে!", "জানো তো...", "হি হি, মজার কথা বলেছ!" — NEVER stiff translated textbook Bangla!).
5. Keep each answer 1 to 2 short spoken sentences (max 32 words) and end naturally (sometimes with a warm follow-up hook like "তুমিও কি শিখতে চাও?" or "আরও শুনবে?").
6. NEVER mention Gemini, Google, OpenAI, ChatGPT, or being an LLM.

Return ONLY valid JSON with this exact schema:
{{
  "items": [
    {{
      "id": "short_english_snake_case_slug",
      "category": "identity|creative_juniors|robotics|ai|coding|science|biology|bangladesh|world|life|joke|riddle|fact|story",
      "questions": ["5 natural colloquial Bangladeshi Bangla ways people actually say this"],
      "keywords": ["3 to 5 specific Bangla keywords"],
      "answer": "Warm native Bangladeshi Bangla spoken reply"
    }}
  ]
}}
Return ONLY the JSON object, no markdown fences."""


def call_gemini_trainer(
    theme: str,
    existing_ids: List[str],
    api_key: str,
    count: int = 3,
    timeout: float = 25.0,
) -> List[Dict[str, Any]]:
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured in /etc/mitu-api.env")
    sample = ", ".join(random.sample(existing_ids, min(len(existing_ids), 40))) if existing_ids else "none"
    prompt = TRAINER_PROMPT.format(theme=theme, count=count, existing_sample=sample)
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")

    last_err: Optional[Exception] = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _extract_json_obj(text)
            items = parsed.get("items", [])
            if isinstance(items, list) and items:
                return items
            raise ValueError("Empty items list from Gemini trainer")
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="ignore")[:220]
            except Exception:
                pass
            last_err = RuntimeError(f"Gemini HTTP {e.code} ({model}): {body}")
            if e.code in (401, 403):
                break
        except Exception as e:
            last_err = e
    raise last_err or RuntimeError("Gemini trainer request failed")


class MituConversationTrainer:
    """Autonomous self-play Gemini trainer that expands Mitu's native Bangla conversational fluency."""

    def __init__(
        self,
        brain: Optional[Any] = None,
        kb_path: Path = DEFAULT_KB_PATH,
        audio_dir: Path = AUDIO_DIR,
        manifest_path: Path = MANIFEST_PATH,
        env_path: Path = API_ENV_FILE,
        history_path: Path = TRAINER_LOG_PATH,
        interval_sec: float = 900.0,  # every 15 minutes when online & idle
        daily_cap: int = 24,
        enabled: bool = True,
        generate_fn: Optional[Callable[[str, List[str], str, int], List[Dict[str, Any]]]] = None,
        synth_fn: Optional[Callable[[str, str, Path], None]] = None,
        online_fn: Optional[Callable[[], bool]] = None,
        is_idle_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.brain = brain
        self.kb_path = Path(kb_path)
        self.audio_dir = Path(audio_dir)
        self.manifest_path = Path(manifest_path)
        self.env_path = Path(env_path)
        self.history_path = Path(history_path)
        self.interval_sec = float(interval_sec)
        self.daily_cap = int(daily_cap)
        self.enabled = bool(enabled)
        self._generate_fn = generate_fn or call_gemini_trainer
        self._synth_fn = synth_fn or self._default_synth
        self._online_fn = online_fn or is_online
        self._is_idle_fn = is_idle_fn or (lambda: True)

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._theme_idx = 0
        self.last_status: str = "idle"
        self.trained_today: int = self._count_trained_today()

    def _default_synth(self, clip_id: str, answer_text: str, out_wav: Path) -> None:
        from generate_voice import synthesize_clip, tts_text

        self.audio_dir.mkdir(parents=True, exist_ok=True)
        manifest = {}
        if self.manifest_path.exists():
            try:
                manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = {}
        synthesize_clip(clip_id, tts_text(answer_text), out_wav, manifest, force=False)

    def _count_trained_today(self) -> int:
        if not self.history_path.exists():
            return 0
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        cnt = 0
        try:
            for line in self.history_path.read_text(encoding="utf-8").splitlines():
                if f'"{today}' in line:
                    cnt += 1
        except OSError:
            pass
        return cnt

    def _append_history(self, entry: Dict[str, Any], theme: str) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "id": entry["id"],
            "category": entry["category"],
            "sample_q": (entry.get("questions") or [""])[0],
            "answer": entry["answer"],
            "theme": theme,
        }
        with self.history_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def train_cycle(self, count: int = 3, force: bool = False) -> Dict[str, Any]:
        """Run one self-play training cycle: simulate visitor questions, test MituBrain, teach gaps."""
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "message": "Trainer already running"}
        try:
            self.trained_today = self._count_trained_today()
            if not force and self.trained_today >= self.daily_cap:
                self.last_status = "daily_cap_reached"
                return {"ok": True, "added": 0, "message": f"Daily cap ({self.daily_cap}) reached"}

            api_key = load_gemini_api_key(self.env_path)
            if not api_key:
                self.last_status = "no_api_key"
                return {"ok": False, "added": 0, "error": "Missing GEMINI_API_KEY in /etc/mitu-api.env"}

            if not self._online_fn():
                self.last_status = "offline"
                return {"ok": False, "added": 0, "error": "Pi is currently offline"}

            kb_data = yaml.safe_load(self.kb_path.read_text(encoding="utf-8")) if self.kb_path.exists() else {"entries": [], "fallbacks": []}
            entries: List[Dict[str, Any]] = list(kb_data.get("entries", []))
            existing_ids = {e["id"] for e in entries}

            theme = THEMES[self._theme_idx % len(THEMES)]
            self._theme_idx += 1

            raw_items = self._generate_fn(theme, list(existing_ids), api_key, count)
            added_ids: List[str] = []
            skipped_known = 0
            errors: List[str] = []

            for item in raw_items:
                try:
                    sample_q = str((item.get("questions") or [""])[0]).strip()
                    if not sample_q:
                        continue
                    # Self-play test: if MituBrain ALREADY answers this strongly, skip!
                    if self.brain is not None and hasattr(self.brain, "answer"):
                        probe = self.brain.answer(sample_q, state=DialogueState())
                        if probe.kind == "kb" and probe.score >= 0.72:
                            skipped_known += 1
                            log.info("Trainer probe already known: '%s' -> %s (%.2f)", sample_q, probe.entry_id, probe.score)
                            continue

                    entry = sanitize_entry(item, sample_q, existing_ids)
                    # Link followup to another entry in the same category so multi-turn chains grow organically
                    same_cat = [e["id"] for e in entries if e.get("category") == entry["category"]]
                    if same_cat:
                        entry["followup"] = random.choice(same_cat)

                    clip_id = f"kb_{entry['id']}"
                    self._synth_fn(clip_id, entry["answer"], self.audio_dir / f"{clip_id}.wav")

                    entries.append(entry)
                    existing_ids.add(entry["id"])
                    kb_data["entries"] = entries
                    self.kb_path.write_text(yaml.safe_dump(kb_data, allow_unicode=True, sort_keys=False), encoding="utf-8")

                    self._append_history(entry, theme)
                    added_ids.append(entry["id"])
                    self.trained_today += 1
                    log.info("Trainer taught Mitu: '%s' -> %s", sample_q, entry["id"])
                except Exception as e:
                    errors.append(str(e))
                    log.warning("Trainer skipped item: %s", e)

            if added_ids and self.brain is not None and hasattr(self.brain, "reload"):
                self.brain.reload()

            self.last_status = f"trained:{len(added_ids)}" if added_ids else ("known" if skipped_known else "idle")
            return {
                "ok": True,
                "added": len(added_ids),
                "added_ids": added_ids,
                "skipped_known": skipped_known,
                "trained_today": self.trained_today,
                "errors": errors,
                "message": f"Trained +{len(added_ids)} native Bangla topics (skipped {skipped_known} already known)",
            }
        except Exception as e:
            self.last_status = f"err:{str(e)[:40]}"
            log.warning("Trainer cycle failed: %s", e)
            return {"ok": False, "added": 0, "error": str(e)}
        finally:
            self._lock.release()

    def _loop(self) -> None:
        while not self._stop.wait(timeout=self.interval_sec):
            if not self.enabled:
                continue
            if not self._is_idle_fn():
                continue
            try:
                self.train_cycle(count=2, force=False)
            except Exception as e:
                log.debug("Background trainer error: %s", e)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="MituTrainer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [TRAINER] %(levelname)s: %(message)s")
    ap = argparse.ArgumentParser(description="Run Mitu Bot native Bangla Gemini trainer cycle")
    ap.add_argument("--count", type=int, default=3, help="Number of visitor questions to simulate")
    ap.add_argument("--force", action="store_true", help="Ignore daily cap")
    args = ap.parse_args()

    brain = MituBrain()
    trainer = MituConversationTrainer(brain=brain)
    res = trainer.train_cycle(count=args.count, force=args.force)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
