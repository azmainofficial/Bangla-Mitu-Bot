#!/usr/bin/env python3
"""
Generate offline Bangla voice clips (edge-tts -> 22050Hz mono WAV via ffmpeg)
and NumPy procedural sound effects (pop, correct, miss, cheer) for Mitu Bot.
Keeps finished unchanged files and only generates missing or changed clips.
"""

import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import edge_tts
import numpy as np
import yaml
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent
SCRIPT_PATH = ROOT / "script.yaml"
KNOWLEDGE_PATH = ROOT / "knowledge.yaml"
AUDIO_DIR = ROOT / "assets" / "audio"
NUMBERS_DIR = ROOT / "assets" / "numbers"
SFX_DIR = ROOT / "assets" / "sfx"
MANIFEST_PATH = AUDIO_DIR / ".manifest.json"

# Tune RATE and PITCH here after listening on the real speaker
VOICE = "bn-IN-TanishaaNeural"
RATE = "+0%"
PITCH = "+0Hz"
TARGET_SR = 22050

# TTS-only pronunciation fixes. Displayed script text is never changed; these
# substitutions only affect the text sent to edge-tts and the clip hash.
TTS_PHONETIC = [
    ("ক্রিয়েটিভ জুনিয়র্সের", "ক্রিয়েটিভ জুনিয়রস এর"),
    ("ক্রিয়েটিভ জুনিয়র্সে", "ক্রিয়েটিভ জুনিয়রস এ"),
    ("ক্রিয়েটিভ জুনিয়র্স", "ক্রিয়েটিভ জুনিয়রস"),
    ("রোবটিক্স", "রোবোটিক্স"),
    ("আইওটি", "আই ও টি"),
    ("এআই", "এ আই"),
    ("থ্রিডি", "থ্রি ডি"),
    ("আইআর", "আই আর"),
    ("এলইডি", "এল ই ডি"),
    ("এনএলপি", "এন এল পি"),
    ("ভিএফএক্স", "ভি এফ এক্স"),
    ("ইউআই-ইউএক্স", "ইউ আই ইউ এক্স"),
    ("সিসিএনএ", "সি সি এন এ"),
    ("বিডিওএসএন", "বি ডি ও এস এন"),
    ("ডব্লিউআরও", "ডব্লিউ আর ও"),
]


def tts_text(text: str) -> str:
    out = str(text)
    for src, dst in TTS_PHONETIC:
        out = out.replace(src, dst)
    return out


def clip_hash(text: str) -> str:
    return hashlib.sha256(f"{VOICE}|{RATE}|{PITCH}|{text}".encode("utf-8")).hexdigest()


def collect_clips(data: dict) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for key, val in data.get("lines", {}).items():
        if isinstance(val, list):
            for idx, text in enumerate(val):
                items.append((f"{key}_{idx}", tts_text(str(text).strip())))
        else:
            items.append((key, tts_text(str(val).strip())))

    for q in data.get("questions", []):
        qid = q["id"]
        opts = q.get("options", [])
        # Question spoken text + reveal spoken text
        spoken_q = tts_text(str(q["q"]).strip())
        if opts:
            spoken_q = f"{spoken_q} এক: {opts[0]}, দুই: {opts[1]}, তিন: {opts[2]}।"
        items.append((f"q_{qid}", spoken_q))
        items.append((f"q_{qid}_reveal", tts_text(str(q["reveal"]).strip())))

    if KNOWLEDGE_PATH.exists():
        kb = yaml.safe_load(KNOWLEDGE_PATH.read_text(encoding="utf-8")) or {}
        for entry in kb.get("entries", []):
            eid = entry["id"]
            items.append((f"kb_{eid}", tts_text(str(entry["answer"]).strip())))
        for idx, fb in enumerate(kb.get("fallbacks", [])):
            items.append((f"kb_fallback_{idx}", tts_text(str(fb).strip())))
    return items


async def _synth_edge(text: str, mp3_path: Path) -> None:
    comm = edge_tts.Communicate(text=text, voice=VOICE, rate=RATE, pitch=PITCH)
    await comm.save(str(mp3_path))


def synthesize_clip(clip_id: str, text: str, out_wav: Path, manifest: dict, force: bool = False) -> None:
    h = clip_hash(text)
    if not force and out_wav.exists() and out_wav.stat().st_size > 1500 and manifest.get(clip_id) == h:
        print(f"  [SKIP] {out_wav.name} (unchanged)", flush=True)
        return

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
        mp3_path = Path(tf.name)
    try:
        last_err = None
        for attempt in range(1, 13):
            try:
                asyncio.run(asyncio.wait_for(_synth_edge(text, mp3_path), timeout=18.0))
                if mp3_path.exists() and mp3_path.stat().st_size > 200:
                    last_err = None
                    break
            except Exception as e:
                last_err = e
                wait = min(2 + attempt * 2, 12)
                print(f"  [retry {attempt}/12] {clip_id}: waiting {wait}s", flush=True)
                time.sleep(wait)
        if last_err is not None:
            raise RuntimeError(f"Failed to synthesize {clip_id}: {last_err}")

        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(mp3_path),
                "-ar", str(TARGET_SR), "-ac", "1", "-c:a", "pcm_s16le",
                str(out_wav),
            ],
            check=True,
        )
        manifest[clip_id] = h
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  [OK] {out_wav.name} ({out_wav.stat().st_size // 1024} KB)", flush=True)
        time.sleep(1.5)
    finally:
        if mp3_path.exists():
            mp3_path.unlink(missing_ok=True)


def _save_wav(path: Path, samples: np.ndarray, sr: int = TARGET_SR) -> None:
    samples = np.clip(samples, -1.0, 1.0)
    pcm = (samples * 32767.0).astype(np.int16)
    wavfile.write(str(path), sr, pcm)
    print(f"  [SFX] {path.name} ({path.stat().st_size // 1024} KB)", flush=True)


def generate_sfx() -> None:
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    sr = TARGET_SR

    t = np.linspace(0, 0.12, int(sr * 0.12), endpoint=False)
    freq = 280 + 950 * (t / 0.12) ** 1.4
    phase = 2 * np.pi * np.cumsum(freq) / sr
    env = np.sin(np.pi * t / 0.12) ** 0.7
    _save_wav(SFX_DIR / "pop.wav", 0.55 * np.sin(phase) * env)

    parts = []
    for f, dur in [(523.25, 0.11), (659.25, 0.11), (783.99, 0.28)]:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        parts.append((0.5 * np.sin(2 * np.pi * f * t) + 0.15 * np.sin(4 * np.pi * f * t)) * np.exp(-5.0 * t))
    _save_wav(SFX_DIR / "correct.wav", np.concatenate(parts))

    parts = []
    for f, dur in [(329.63, 0.16), (261.63, 0.26)]:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        parts.append(0.42 * np.sin(2 * np.pi * f * t) * np.exp(-6.0 * t))
    _save_wav(SFX_DIR / "miss.wav", np.concatenate(parts))

    parts = []
    for f, dur in [(523.25, 0.09), (659.25, 0.09), (783.99, 0.09), (1046.50, 0.35)]:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        parts.append((0.48 * np.sin(2 * np.pi * f * t) + 0.18 * np.sin(6 * np.pi * f * t)) * np.exp(-4.0 * t))
    _save_wav(SFX_DIR / "cheer.wav", np.concatenate(parts))


def main() -> None:
    force = "--force" in sys.argv
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    generate_sfx()

    with open(SCRIPT_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    manifest = {}
    if MANIFEST_PATH.exists():
        try:
            manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    clips = collect_clips(data)
    expected_files = {f"{cid}.wav" for cid, _ in clips}

    # Remove stale WAVs from earlier draft script
    for old_wav in AUDIO_DIR.glob("*.wav"):
        if old_wav.name not in expected_files:
            old_wav.unlink()
            print(f"  [CLEAN] removed stale {old_wav.name}", flush=True)

    print(f"Generating {len(clips)} voice clips with {VOICE} (rate={RATE}, pitch={PITCH})...", flush=True)
    for clip_id, text in clips:
        synthesize_clip(clip_id, text, AUDIO_DIR / f"{clip_id}.wav", manifest, force=force)

    expected = len(clips)
    missing = [
        cid for cid, _ in clips
        if not (AUDIO_DIR / f"{cid}.wav").exists()
        or (AUDIO_DIR / f"{cid}.wav").stat().st_size < 4000
    ]
    if missing:
        raise SystemExit(f"Missing/empty voice clips: {missing}")
    wav_count = len(list(AUDIO_DIR.glob("*.wav")))
    print(f"TOTAL_VOICE_WAVS={wav_count} EXPECTED={expected}", flush=True)
    assert wav_count == expected, f"Expected {expected} WAV files, got {wav_count}"

    # Generate offline Bangla number/time stitch clips for skills.py
    from skills import required_number_clips
    NUMBERS_DIR.mkdir(parents=True, exist_ok=True)
    num_clips = required_number_clips()
    print(f"Generating {len(num_clips)} offline skill stitch clips in assets/numbers/...", flush=True)
    for cid, txt in num_clips:
        synthesize_clip(f"num_{cid}", tts_text(txt), NUMBERS_DIR / f"{cid}.wav", manifest, force=force)
    num_count = len(list(NUMBERS_DIR.glob("*.wav")))
    print(f"TOTAL_VOICE_WAVS={wav_count} TOTAL_NUMBER_WAVS={num_count}", flush=True)
    print(f"ALL_{expected}_VOICE_{num_count}_NUMBERS_AND_4_SFX_DONE", flush=True)


if __name__ == "__main__":
    main()
