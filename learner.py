"""
Mitu Bot v2 — Offline-Queue + Online Gemini Auto-Learner (learner.py).

Workflow:
  1. Offline: unknown visitor questions are queued in SQLite `unknown_queue`.
  2. When internet is available (periodic background check or Dashboard "Sync & Learn Now"):
     - Calls Gemini REST API (key loaded from /etc/mitu-api.env, strictly outside git).
     - Generates a structured Bangla knowledge entry (id, category, 4-5 paraphrases, keywords, answer).
     - Appends to knowledge.yaml, synthesizes assets/audio/kb_<id>.wav (bn-IN-TanishaaNeural),
       and hot-reloads MituBrain so future visitors get instant < 0.4s offline answers forever.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml

log = logging.getLogger("mitu.learner")

ROOT = Path(__file__).resolve().parent
API_ENV_FILE = Path("/etc/mitu-api.env")
AUDIO_DIR = ROOT / "assets" / "audio"
MANIFEST_PATH = AUDIO_DIR / ".manifest.json"
DEFAULT_KB_PATH = ROOT / "knowledge.yaml"

GEMINI_MODELS = ("gemini-3.1-flash-lite-preview", "gemini-3-flash-preview", "gemini-flash-lite-latest")
FORBIDDEN_BRANDS = ("gemini", "জেমিনি", "google", "গুগল", "openai", "chatgpt")

SYSTEM_PROMPT = """You are generating offline knowledge entries for Mitu Bot, a friendly Bangladeshi Bangla exhibition robot built by Creative Juniors (a robotics & coding academy for kids in Bangladesh).
Given a visitor's Bangla question (which may contain minor speech-to-text typos), return ONLY valid JSON with these exact keys:
{
  "id": "short_english_snake_case_slug",
  "category": "science|robotics|ai|coding|bangladesh|world|life|general",
  "questions": ["4 to 5 natural Bangladeshi Bangla ways visitors might ask this question"],
  "keywords": ["3 to 5 specific Bangla domain keywords"],
  "answer": "A warm, accurate, kid-friendly answer in natural Bangladeshi Bangla (1 to 2 short sentences, max 35 words). NEVER mention Gemini, Google, OpenAI, or being an AI language model."
}
Return ONLY the JSON object, no markdown fences or extra text."""


def load_gemini_api_key(env_path: Path = API_ENV_FILE) -> str:
    val = os.environ.get("GEMINI_API_KEY", "").strip()
    if val:
        return val
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("GEMINI_API_KEY="):
                    k = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if k:
                        return k
        except OSError:
            pass
    return ""


def is_online(timeout: float = 2.5) -> bool:
    try:
        with socket.create_connection(("generativelanguage.googleapis.com", 443), timeout=timeout):
            return True
    except OSError:
        return False


def _extract_json_obj(raw_text: str) -> Dict[str, Any]:
    txt = (raw_text or "").strip()
    txt = re.sub(r"^```(?:json)?\s*", "", txt)
    txt = re.sub(r"\s*```$", "", txt)
    m = re.search(r"\{.*\}", txt, re.DOTALL)
    if not m:
        raise ValueError("No JSON object in Gemini response")
    return json.loads(m.group(0))


def sanitize_entry(obj: Dict[str, Any], orig_question: str, existing_ids: set[str]) -> Dict[str, Any]:
    raw_id = re.sub(r"[^a-z0-9_]+", "_", str(obj.get("id", "topic")).lower()).strip("_") or "topic"
    if not raw_id.startswith("learned_"):
        raw_id = f"learned_{raw_id}"
    eid = raw_id
    suffix = 2
    while eid in existing_ids:
        eid = f"{raw_id}_{suffix}"
        suffix += 1

    answer = " ".join(str(obj.get("answer", "")).split()).strip()
    if not answer:
        raise ValueError("Empty answer from Gemini")
    ans_low = answer.lower()
    for bad in FORBIDDEN_BRANDS:
        if bad in ans_low:
            raise ValueError(f"Forbidden brand '{bad}' in generated answer")

    qs = [str(q).strip() for q in obj.get("questions", []) if str(q).strip()]
    if orig_question.strip() and orig_question.strip() not in qs:
        qs.insert(0, orig_question.strip())
    qs = qs[:6]

    kws = [str(k).strip() for k in obj.get("keywords", []) if str(k).strip()][:6]
    if not kws:
        kws = [w for w in orig_question.split() if len(w) >= 3][:4]

    cat = re.sub(r"[^a-z0-9_]+", "_", str(obj.get("category", "general")).lower()).strip("_") or "general"
    return {
        "id": eid,
        "category": cat,
        "questions": qs,
        "keywords": kws,
        "answer": answer,
    }


def call_gemini_for_entry(question: str, api_key: str, timeout: float = 15.0) -> Dict[str, Any]:
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured in /etc/mitu-api.env")
    payload = json.dumps({
        "contents": [
            {"parts": [{"text": f"{SYSTEM_PROMPT}\n\nVisitor Bangla question: {question}"}]}
        ],
        "generationConfig": {
            "temperature": 0.4,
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
            return _extract_json_obj(text)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="ignore")[:220]
            except Exception:
                pass
            last_err = RuntimeError(f"Gemini HTTP {e.code} ({model}): {body}")
            if e.code in (401, 403):
                break  # invalid/unauthorized key — don't retry other models
        except Exception as e:
            last_err = e
    raise last_err or RuntimeError("Gemini request failed")


class MituAutoLearner:
    """Background + on-demand learner that syncs unknown_queue via Gemini when online."""

    def __init__(
        self,
        storage: Any,
        brain: Optional[Any] = None,
        kb_path: Path = DEFAULT_KB_PATH,
        audio_dir: Path = AUDIO_DIR,
        manifest_path: Path = MANIFEST_PATH,
        env_path: Path = API_ENV_FILE,
        interval_sec: float = 300.0,
        fetch_fn: Optional[Callable[[str, str], Dict[str, Any]]] = None,
        synth_fn: Optional[Callable[[str, str, Path], None]] = None,
        online_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.storage = storage
        self.brain = brain
        self.kb_path = Path(kb_path)
        self.audio_dir = Path(audio_dir)
        self.manifest_path = Path(manifest_path)
        self.env_path = Path(env_path)
        self.interval_sec = float(interval_sec)
        self._fetch_fn = fetch_fn or call_gemini_for_entry
        self._synth_fn = synth_fn or self._default_synth
        self._online_fn = online_fn or is_online

        self._sync_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_sync_status: str = "idle"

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

    def sync_now(self, max_items: int = 5) -> Dict[str, Any]:
        """Process up to max_items pending questions if online & API key is configured."""
        if not self._sync_lock.acquire(blocking=False):
            return {"ok": False, "message": "Sync already running"}
        try:
            pending = self.storage.get_pending_unknowns(limit=max_items)
            if not pending:
                self.last_sync_status = "up_to_date"
                return {"ok": True, "learned": 0, "message": "No pending questions in queue"}

            api_key = load_gemini_api_key(self.env_path)
            if not api_key:
                self.last_sync_status = "no_api_key"
                return {"ok": False, "learned": 0, "error": "Missing GEMINI_API_KEY in /etc/mitu-api.env"}

            if not self._online_fn():
                self.last_sync_status = "offline"
                return {"ok": False, "learned": 0, "error": "Pi is currently offline"}

            kb_data = yaml.safe_load(self.kb_path.read_text(encoding="utf-8")) if self.kb_path.exists() else {"entries": [], "fallbacks": []}
            entries: List[Dict[str, Any]] = list(kb_data.get("entries", []))
            existing_ids = {e["id"] for e in entries}

            learned_ids: List[str] = []
            errors: List[str] = []

            for row_id, question in pending:
                try:
                    raw_obj = self._fetch_fn(question, api_key)
                    entry = sanitize_entry(raw_obj, question, existing_ids)
                    clip_id = f"kb_{entry['id']}"
                    self._synth_fn(clip_id, entry["answer"], self.audio_dir / f"{clip_id}.wav")

                    entries.append(entry)
                    existing_ids.add(entry["id"])
                    kb_data["entries"] = entries
                    self.kb_path.write_text(yaml.safe_dump(kb_data, allow_unicode=True, sort_keys=False), encoding="utf-8")

                    self.storage.mark_unknown_learned(row_id, entry["id"])
                    learned_ids.append(entry["id"])
                    log.info("Auto-learned '%s' -> %s", question, entry["id"])
                except Exception as e:
                    err = str(e)
                    log.warning("Auto-learn failed for '%s': %s", question, err)
                    self.storage.mark_unknown_failed(row_id, err)
                    errors.append(err)
                    if "HTTP 401" in err or "HTTP 403" in err or "API_KEY_INVALID" in err:
                        break

            if learned_ids and self.brain is not None and hasattr(self.brain, "reload"):
                self.brain.reload()

            self.last_sync_status = f"learned:{len(learned_ids)}" if learned_ids else ("error" if errors else "idle")
            return {
                "ok": len(learned_ids) > 0 or not errors,
                "learned": len(learned_ids),
                "learned_ids": learned_ids,
                "errors": errors,
                "message": f"Learned {len(learned_ids)} new Q&A(s)" if learned_ids else (errors[0] if errors else "Done"),
            }
        finally:
            self._sync_lock.release()

    def _loop(self) -> None:
        while not self._stop.wait(timeout=self.interval_sec):
            try:
                stats = self.storage.get_queue_stats()
                if stats["pending"] > 0:
                    self.sync_now(max_items=3)
            except Exception as e:
                log.debug("Background learner tick error: %s", e)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="MituLearner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
