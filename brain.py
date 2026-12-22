"""
Mitu Bot v2 — Offline Zero-LLM Instant Bangla Chat Brain.

3-Tier architecture:
  1. Dynamic offline skills (< 1ms): mode switching, live clock/day, Bangla math.
  2. Hybrid mean-centered semantic + query-coverage Bangla keyword search (~35ms)
     using INT8 paraphrase-multilingual-MiniLM-L12-v2 ONNX + cached index.
  3. Warm playful Bangla fallback deflections when confidence < threshold.
"""

from __future__ import annotations

import datetime
import hashlib
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import onnxruntime as ort
import yaml
from tokenizers import Tokenizer

from skills import SkillResult, check_skills

log = logging.getLogger("mitu.brain")

ROOT = Path(__file__).resolve().parent
DEFAULT_KB_PATH = ROOT / "knowledge.yaml"
DEFAULT_EMBEDDER_DIR = ROOT / "models" / "embedder"

_STOPWORDS = {
    "কী", "কি", "কে", "কত", "কোথায়", "কোথায়", "কবে", "কেন", "কীভাবে", "কিভাবে",
    "কোন", "কোনটি", "কোনটা", "কয়টি", "কয়টি", "বলো", "বলুন", "বলেন", "শোনাও", "দাও", "দিন",
    "আমাকে", "একটু", "একটা", "একটি", "আমার", "তোমার", "আপনার", "তুমি", "আপনি",
    "আমি", "আমরা", "আমাদের", "ও", "আর", "এবং", "বা", "না", "নাকি", "তো", "যে", "এই", "ওই",
    "এটা", "সেটা", "হয়", "হয়", "হলো", "হবে", "আছে", "থাকে", "করে", "করো", "করেন", "করব",
    "থেকে", "দিয়ে", "দিয়ে", "নিয়ে", "নিয়ে", "সম্পর্কে", "ব্যাপারে", "জন্য", "সাথে",
    "খুব", "অনেক", "সমুদ্র", "ভালো", "প্লিজ", "একজন", "কিছু", "আসলে", "এখন", "এখানে", "তবুও", "মোট", "পৃথিবীর", "সবচেয়ে", "সবচেয়ে", "বড়", "বড়", "জিনিসটা",
}


def normalize_bn(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").strip().lower()
    t = re.sub(r"[?,।!.\"'`()\[\]:;—\-]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def content_tokens(text: str) -> List[str]:
    return [w for w in normalize_bn(text).split() if len(w) >= 2 and w not in _STOPWORDS]


@dataclass
class BrainReply:
    kind: str  # "skill_mode", "skill_speech", "kb", "fallback"
    text: str
    entry_id: str = ""
    clip_id: Optional[str] = None
    number_clips: List[str] = field(default_factory=list)
    mode_action: Optional[str] = None  # "quiz", "battle", "bye"
    score: float = 1.0
    cos_sim: float = 1.0
    kw_sim: float = 1.0
    latency_ms: float = 0.0


class MituBrain:
    """Offline hybrid semantic + keyword Bangla chat engine."""

    def __init__(
        self,
        kb_path: Path = DEFAULT_KB_PATH,
        embedder_dir: Path = DEFAULT_EMBEDDER_DIR,
        threshold: float = 0.42,
        semantic_weight: float = 0.50,
        keyword_weight: float = 0.50,
        min_cosine: float = 0.25,
        min_keyword: float = 0.30,
        pure_semantic_threshold: float = 1.01,
        num_threads: int = 2,
    ) -> None:
        self.kb_path = Path(kb_path)
        self.embedder_dir = Path(embedder_dir)
        self.threshold = float(threshold)
        self.semantic_weight = float(semantic_weight)
        self.keyword_weight = float(keyword_weight)
        self.min_cosine = float(min_cosine)
        self.min_keyword = float(min_keyword)
        self.pure_semantic_threshold = float(pure_semantic_threshold)

        t0 = time.monotonic()
        raw_kb = self.kb_path.read_text(encoding="utf-8")
        self._kb_sha = hashlib.sha256(raw_kb.encode("utf-8")).hexdigest()
        data = yaml.safe_load(raw_kb) or {}
        self.entries: List[Dict[str, Any]] = list(data.get("entries", []))
        self.fallbacks: List[str] = list(data.get("fallbacks", [])) or [
            "দারুণ প্রশ্ন! এটা নিয়ে আমি এখনো শিখছি।"
        ]
        self._fallback_idx = 0

        self._entry_keywords: List[List[str]] = []
        self._entry_tokens: List[List[str]] = []
        self._q_texts: List[str] = []
        self._q_entry_idx: List[int] = []

        for idx, entry in enumerate(self.entries):
            kws = [normalize_bn(k) for k in entry.get("keywords", []) if normalize_bn(k)]
            self._entry_keywords.append(kws)
            toks: List[str] = []
            for q in entry.get("questions", []):
                qn = normalize_bn(q)
                if qn:
                    self._q_texts.append(qn)
                    self._q_entry_idx.append(idx)
                    toks.extend(content_tokens(qn))
            for k in kws:
                toks.extend(content_tokens(k))
            self._entry_tokens.append(sorted(set(toks)))

        # Compute IDF weights across entries so domain-specific words outweigh generic words
        df: Dict[str, int] = {}
        n_entries = max(1, len(self._entry_tokens))
        for etoks in self._entry_tokens:
            for t in set(etoks):
                df[t] = df.get(t, 0) + 1
        self._idf: Dict[str, float] = {
            t: float(np.log((n_entries + 1.0) / (cnt + 1.0)) + 1.0)
            for t, cnt in df.items()
        }
        self._default_idf = float(np.log(n_entries + 1.0) + 1.0)

        tok_raw = Tokenizer.from_file(str(self.embedder_dir / "tokenizer.json"))
        self._tok = tok_raw.compile() if hasattr(tok_raw, "compile") else tok_raw

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = num_threads
        opts.inter_op_num_threads = 1
        self._sess = ort.InferenceSession(
            str(self.embedder_dir / "model_quantized.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._input_names = {i.name for i in self._sess.get_inputs()}

        self._raw_vecs = self._load_or_build_index()
        # Mean-center corpus embeddings to remove multilingual anisotropy
        self._mean_vec = self._raw_vecs.mean(axis=0).astype(np.float32)
        centered = self._raw_vecs - self._mean_vec[None, :]
        norms = np.linalg.norm(centered, axis=1, keepdims=True)
        self._q_vecs = (centered / np.clip(norms, 1e-12, None)).astype(np.float32)
        self._q_entry_idx_arr = np.array(self._q_entry_idx, dtype=np.int32)

        log.info(
            "MituBrain ready in %.2fs (%d entries, %d indexed phrasings)",
            time.monotonic() - t0,
            len(self.entries),
            len(self._q_texts),
        )

    def embed_raw(self, text: str) -> np.ndarray:
        enc = self._tok.encode(normalize_bn(text))
        ids_list = list(enc.ids)[:64]
        mask_list = list(enc.attention_mask)[:64] if hasattr(enc, "attention_mask") else [1] * len(ids_list)
        ids = np.array([ids_list], dtype=np.int64)
        mask = np.array([mask_list], dtype=np.int64)
        feed: Dict[str, np.ndarray] = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.zeros_like(ids)
        out = self._sess.run(None, feed)[0]
        m = mask[..., None].astype(np.float32)
        vec = (out * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None)
        vec = vec[0].astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 1e-12 else vec

    def embed(self, text: str) -> np.ndarray:
        v = self.embed_raw(text) - self._mean_vec
        norm = float(np.linalg.norm(v))
        return v / norm if norm > 1e-12 else v

    def _load_or_build_index(self) -> np.ndarray:
        cache_path = self.embedder_dir / "knowledge_index.npz"
        if cache_path.exists():
            try:
                npz = np.load(str(cache_path), allow_pickle=False)
                if str(npz["kb_sha"]) == self._kb_sha and int(npz["vecs"].shape[0]) == len(self._q_texts):
                    return npz["vecs"].astype(np.float32)
            except Exception as e:
                log.warning("Rebuilding knowledge index (%s)", e)

        t0 = time.monotonic()
        vecs = np.stack([self.embed_raw(q) for q in self._q_texts], axis=0).astype(np.float32)
        np.savez(str(cache_path), kb_sha=np.array(self._kb_sha), vecs=vecs)
        log.info("Built knowledge_index.npz (%d vectors) in %.2fs", len(self._q_texts), time.monotonic() - t0)
        return vecs

    def _keyword_score(self, q_norm: str, q_toks: Sequence[str], entry_idx: int) -> float:
        kws = self._entry_keywords[entry_idx]
        etoks = self._entry_tokens[entry_idx]

        # IDF-weighted fraction of query content tokens grounded in this entry (with Bangla prefix stemming)
        tok_score = 0.0
        if q_toks and etoks:
            total_w = 0.0
            matched_w = 0.0
            for qt in q_toks:
                # Look up IDF of qt or its matching prefix
                best_et = None
                for et in etoks:
                    if qt == et or (len(qt) >= 3 and len(et) >= 3 and (qt.startswith(et) or et.startswith(qt))):
                        best_et = et
                        break
                w = self._idf.get(best_et or qt, self._default_idf)
                total_w += w
                if best_et is not None:
                    matched_w += w
            tok_score = matched_w / total_w if total_w > 0 else 0.0

        # Explicit multi-word domain phrase bonus (only if phrase actually appears in query)
        phrase_bonus = 0.0
        for kw in kws:
            if kw in q_norm:
                if " " in kw or len(q_toks) <= 2:
                    phrase_bonus = max(phrase_bonus, 0.45)
                else:
                    phrase_bonus = max(phrase_bonus, 0.20)

        return min(1.0, tok_score + phrase_bonus)

    def answer(self, transcript: str, now: Optional[datetime.datetime] = None) -> BrainReply:
        t0 = time.monotonic()
        q_norm = normalize_bn(transcript)

        # Tier 1: Dynamic offline skills (< 1ms)
        skill: Optional[SkillResult] = check_skills(q_norm, now=now)
        if skill is not None:
            dt_ms = (time.monotonic() - t0) * 1000.0
            if skill.kind.startswith("mode_"):
                return BrainReply(
                    kind="skill_mode",
                    text=skill.text,
                    entry_id=skill.kind,
                    mode_action=skill.kind.removeprefix("mode_"),
                    latency_ms=dt_ms,
                )
            return BrainReply(
                kind="skill_speech",
                text=skill.text,
                entry_id=skill.kind,
                number_clips=skill.number_clips,
                latency_ms=dt_ms,
            )

        # Tier 2: Hybrid mean-centered semantic + query-coverage keyword search
        if not q_norm or not self.entries:
            return self._fallback_reply(0.0, 0.0, 0.0, (time.monotonic() - t0) * 1000.0)

        q_vec = self.embed(q_norm)
        sims = self._q_vecs @ q_vec

        best_cos = np.full(len(self.entries), -1.0, dtype=np.float32)
        np.maximum.at(best_cos, self._q_entry_idx_arr, sims)

        q_toks = content_tokens(q_norm)
        best_idx = -1
        best_score = -1.0
        best_c = 0.0
        best_k = 0.0

        for idx in range(len(self.entries)):
            c = float(best_cos[idx])
            k = self._keyword_score(q_norm, q_toks, idx)
            if k < self.min_keyword:
                continue
            sc = self.semantic_weight * max(0.0, c) + self.keyword_weight * k
            if sc > best_score:
                best_score = sc
                best_idx = idx
                best_c = c
                best_k = k

        dt_ms = (time.monotonic() - t0) * 1000.0

        # Require both semantic alignment and lexical grounding (unless near-identical semantic match)
        accepted = best_idx >= 0 and (
            (best_c >= self.min_cosine and best_k >= self.min_keyword and best_score >= self.threshold)
            or best_c >= self.pure_semantic_threshold
        )
        if accepted:
            entry = self.entries[best_idx]
            eid = entry["id"]
            return BrainReply(
                kind="kb",
                text=entry["answer"],
                entry_id=eid,
                clip_id=f"kb_{eid}",
                score=best_score,
                cos_sim=best_c,
                kw_sim=best_k,
                latency_ms=dt_ms,
            )

        return self._fallback_reply(best_score, best_c, best_k, dt_ms)

    def _fallback_reply(self, score: float, cos_sim: float, kw_sim: float, latency_ms: float) -> BrainReply:
        idx = self._fallback_idx % len(self.fallbacks)
        self._fallback_idx += 1
        return BrainReply(
            kind="fallback",
            text=self.fallbacks[idx],
            entry_id=f"fallback_{idx}",
            clip_id=f"kb_fallback_{idx}",
            score=score,
            cos_sim=cos_sim,
            kw_sim=kw_sim,
            latency_ms=latency_ms,
        )
