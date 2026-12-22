"""
Pure offline Bangla audio engine for Mitu Bot:
- Device lookup by name (C270 mic, default/Headphones speaker)
- One persistent output mixer: background music + voice + effects in one stream
- Music ducks while speaking and fades fully out before the mic opens
- 100 Hz Butterworth high-pass filter
- Silero VAD + 0.32s pre-roll buffer
- Offline STT only: sherpa-onnx streaming Zipformer (no online fallback)
- Strict no-self-echo: mutes mic during all playback + 400ms after, clears buffer, resets recognizer
"""

import collections
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import sherpa_onnx
import sounddevice as sd
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfilt, sosfilt_zi

log = logging.getLogger("mitu.audio")

ROOT = Path(__file__).resolve().parent
MODELS_DIR = ROOT / "models"
ASR_DIR = MODELS_DIR / "sherpa-onnx-streaming-zipformer-bn-vosk-2026-02-09"
VAD_MODEL = MODELS_DIR / "silero_vad.onnx"


class _MixedClip:
    """One voice/effect clip waiting for the single output mixer."""

    __slots__ = ("samples", "on_amplitude", "done", "label", "pos")

    def __init__(self, samples: np.ndarray, on_amplitude=None, label: str = "") -> None:
        self.samples = samples
        self.on_amplitude = on_amplitude
        self.done = threading.Event()
        self.label = label
        self.pos = 0


def find_input_device_by_name(name_substr: str) -> int:
    for idx, dev in enumerate(sd.query_devices()):
        if name_substr.lower() in dev["name"].lower() and dev["max_input_channels"] > 0:
            return idx
    raise RuntimeError(f"Input audio device matching '{name_substr}' not found")


def find_output_device_by_name(name_substr: str) -> Optional[int]:
    """Return a PortAudio output device index, or None to use the ALSA default."""
    if not name_substr or name_substr.strip().lower() in ("default", "auto"):
        return None
    for idx, dev in enumerate(sd.query_devices()):
        if name_substr.lower() in dev["name"].lower() and dev["max_output_channels"] > 0:
            return idx
    return None


class AudioEngine:
    def __init__(self, cfg: dict) -> None:
        acfg = cfg.get("audio", {})
        self.mic_name = acfg.get("mic_name", "C270")
        self.speaker_name = acfg.get("speaker_name", "default")
        self.asr_sr = int(acfg.get("sample_rate", 16000))
        self.post_mute_sec = float(acfg.get("post_playback_mute_ms", 400)) / 1000.0
        self.highpass_hz = float(acfg.get("highpass_hz", 100))
        self.vad_threshold = float(acfg.get("vad_threshold", 0.50))

        self.speaker_card = acfg.get("speaker_card", "Headphones")
        self.out_sr = int(acfg.get("playback_sample_rate", 22050))
        self.voice_gain = float(acfg.get("voice_gain", 1.0))
        self._spk_hp_sos = butter(2, 150.0 / (self.out_sr / 2.0), btype="high", output="sos")
        self.output_idx: Optional[int] = None
        self.mic_idx: Optional[int] = None
        self.mic_sr = 48000
        self.mic_ok = False
        self._last_cb_ts = 0.0
        self._resolve_mic()
        self._resolve_output()

        mcfg = cfg.get("music", {})
        self.music_enabled = bool(mcfg.get("enabled", True))
        self.music_path = ROOT / str(mcfg.get("file", "assets/music/ambient_loop.wav"))
        self.music_volume = max(0.0, min(1.0, float(mcfg.get("volume", 0.15))))
        self.music_duck_ratio = max(0.0, min(1.0, float(mcfg.get("duck_ratio", 0.25))))
        self.music_fade_sec = max(0.05, float(mcfg.get("fade_ms", 300)) / 1000.0)
        self.music_samples: Optional[np.ndarray] = None
        self.music_runtime_enabled = False
        self._music_gain = 0.0
        self._music_pos = 0
        self._music_listening = False
        self._load_music()

        self._hp_sos = butter(4, self.highpass_hz / (self.asr_sr / 2.0), btype="high", output="sos")
        self._hp_zi = sosfilt_zi(self._hp_sos) * 0.0

        vad_cfg = sherpa_onnx.VadModelConfig()
        vad_cfg.silero_vad.model = str(VAD_MODEL)
        vad_cfg.silero_vad.threshold = self.vad_threshold
        vad_cfg.silero_vad.min_silence_duration = 0.45
        vad_cfg.silero_vad.min_speech_duration = 0.10
        vad_cfg.silero_vad.window_size = 512
        vad_cfg.sample_rate = self.asr_sr
        vad_cfg.num_threads = 1
        self.vad = sherpa_onnx.VoiceActivityDetector(vad_cfg, buffer_size_in_seconds=12)

        self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(ASR_DIR / "tokens.txt"),
            encoder=str(ASR_DIR / "encoder.onnx"),
            decoder=str(ASR_DIR / "decoder.onnx"),
            joiner=str(ASR_DIR / "joiner.onnx"),
            num_threads=2,
            sample_rate=self.asr_sr,
            feature_dim=80,
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=1.4,
            rule2_min_trailing_silence=0.7,
            rule3_min_utterance_length=10.0,
            decoding_method="greedy_search",
        )
        self._asr_stream = self.recognizer.create_stream()
        self.last_decode_sec: float = 0.0

        self._mute_lock = threading.Lock()
        self._playing = False
        self._muted_until = 0.0

        self._mic_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=150)
        self._in_stream: Optional[sd.InputStream] = None

        self._mix_lock = threading.Lock()
        self._mix_stop = threading.Event()
        self._mix_stream: Optional[sd.OutputStream] = None
        self._mix_thread: Optional[threading.Thread] = None
        self._mix_block = int(self.out_sr * 0.04)
        self._clip_lock = threading.Lock()
        self._clip_q: queue.Queue[_MixedClip] = queue.Queue()
        self._active_clip: Optional[_MixedClip] = None

    def _load_music(self) -> None:
        if not self.music_enabled:
            log.info("Background music disabled in config")
            return
        try:
            sr, data = wavfile.read(str(self.music_path))
            samples = data.astype(np.float32) / 32768.0 if data.dtype == np.int16 else data.astype(np.float32)
            if samples.ndim > 1:
                samples = samples[:, 0]
            if sr != self.out_sr:
                from math import gcd
                g = gcd(self.out_sr, sr)
                samples = resample_poly(samples, self.out_sr // g, sr // g).astype(np.float32)
            peak = float(np.max(np.abs(samples))) if samples.size else 0.0
            if peak <= 0:
                raise ValueError("music file is silent")
            samples *= 0.9 / peak
            self.music_samples = np.ascontiguousarray(samples, dtype=np.float32)
            log.info(
                "Music loop: %s (%.1fs, %.0f%% volume, duck %.0f%%)",
                self.music_path.name,
                len(self.music_samples) / self.out_sr,
                self.music_volume * 100,
                self.music_duck_ratio * 100,
            )
        except Exception as e:
            log.warning("Music '%s' not loaded (%s) -> continuing without music", self.music_path, e)

    def _mixer_alive(self) -> bool:
        return (
            self._mix_thread is not None
            and self._mix_thread.is_alive()
            and self._mix_stream is not None
            and bool(self._mix_stream.active)
        )

    def _teardown_mixer(self) -> None:
        self._mix_stop.set()
        thread, self._mix_thread = self._mix_thread, None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        if thread is not None and thread.is_alive():
            # Last resort: unblock a stuck write. Normal shutdown is handled
            # by the mixer thread itself so the stream is never closed from
            # another thread while a write is in progress.
            stream = self._mix_stream
            if stream is not None:
                try:
                    stream.abort()
                except Exception:
                    pass
            thread.join(timeout=1.0)
        stream, self._mix_stream = self._mix_stream, None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def _ensure_mixer(self) -> bool:
        """Open the one persistent output stream used for voice, SFX and music."""
        with self._mix_lock:
            if self._mixer_alive():
                return True
            self._teardown_mixer()
            if not self._resolve_output():
                return False
            try:
                self._mix_stream = sd.OutputStream(
                    device=self.output_idx,
                    samplerate=self.out_sr,
                    channels=1,
                    dtype="float32",
                    blocksize=self._mix_block,
                )
                self._mix_stream.start()
                self._mix_stop.clear()
                self._mix_thread = threading.Thread(
                    target=self._mix_loop, name="MituMixer", daemon=True
                )
                self._mix_thread.start()
                log.info("Output mixer started at %dHz (voice+effects+music, one stream)", self.out_sr)
                return True
            except Exception as e:
                log.warning("Output stream open failed: %s -> will retry", e)
                self._teardown_mixer()
                return False

    def _compose_block(self) -> np.ndarray:
        n = self._mix_block
        mixed = np.zeros(n, dtype=np.float32)
        amp_cb = None
        amp_sum = 0.0
        amp_n = 0

        with self._clip_lock:
            if self._active_clip is None:
                try:
                    self._active_clip = self._clip_q.get_nowait()
                except queue.Empty:
                    pass

            # Voice/effects first, so the music target reflects what is
            # actually audible in this block.
            offset = 0
            while offset < n:
                if self._active_clip is None:
                    try:
                        self._active_clip = self._clip_q.get_nowait()
                    except queue.Empty:
                        break
                clip = self._active_clip
                take = min(n - offset, len(clip.samples) - clip.pos)
                if take > 0:
                    seg = clip.samples[clip.pos : clip.pos + take]
                    mixed[offset : offset + take] += seg
                    amp_sum += float(np.dot(seg, seg))
                    amp_n += take
                    clip.pos += take
                    offset += take
                    amp_cb = clip.on_amplitude or amp_cb
                if clip.pos >= len(clip.samples):
                    self._active_clip = None
                    clip.done.set()

            speaking = amp_n > 0 or self._active_clip is not None or not self._clip_q.empty()
            base = self.music_volume if (self.music_enabled and self.music_runtime_enabled) else 0.0
            target = 0.0 if self._music_listening else (base * self.music_duck_ratio if speaking else base)
            step = n / (self.music_fade_sec * self.out_sr)
            g0 = self._music_gain
            if g0 < target:
                g1 = min(target, g0 + step)
            elif g0 > target:
                g1 = max(target, g0 - step)
            else:
                g1 = g0
            self._music_gain = g1

            music = self.music_samples
            if music is not None and (g0 > 0.0 or g1 > 0.0):
                ramp = np.linspace(g0, g1, n, endpoint=False, dtype=np.float32)
                pos = self._music_pos
                first = min(n, len(music) - pos)
                mixed[:first] += music[pos : pos + first] * ramp[:first]
                rest = n - first
                if rest > 0:
                    mixed[first:] += music[:rest] * ramp[first:]
                self._music_pos = (pos + n) % len(music)
            elif music is not None:
                self._music_pos = (self._music_pos + n) % len(music)

        if amp_cb is not None:
            rms = (amp_sum / amp_n) ** 0.5 if amp_n else 0.0
            amp_cb(min(1.0, rms * 5.0))
        return np.clip(mixed, -1.0, 1.0)

    def _mix_loop(self) -> None:
        try:
            while not self._mix_stop.is_set():
                block = self._compose_block()
                stream = self._mix_stream
                if stream is None:
                    break
                stream.write(block.reshape(-1, 1))
        except Exception as e:
            if not self._mix_stop.is_set():
                log.error("Output stream failed (%s) -> reopening on next health check", e)
        finally:
            # Close from this thread, after the last write has returned.
            stream, self._mix_stream = self._mix_stream, None
            if stream is not None:
                try:
                    stream.stop()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
            with self._clip_lock:
                pending = [c for c in (self._active_clip,) if c is not None]
                self._active_clip = None
                while True:
                    try:
                        pending.append(self._clip_q.get_nowait())
                    except queue.Empty:
                        break
            for clip in pending:
                clip.done.set()
            log.info("Output mixer stopped")

    def start_music(self) -> bool:
        """Fade the background loop in. Called once the robot is ready.

        The runtime flag is set even if the speaker is not ready yet, so the
        loop fades in as soon as the health check reopens the output stream.
        """
        if not self.music_enabled or self.music_samples is None:
            return False
        self.music_runtime_enabled = True
        return self._ensure_mixer()

    def stop_music(self) -> None:
        self.music_runtime_enabled = False

    def _fade_music_out(self) -> None:
        """Bring the loop to true silence before the mic is opened for ASR."""
        self._music_listening = True
        if self._music_gain <= 0.0005:
            return
        if not self._mixer_alive():
            self._music_gain = 0.0
            return
        deadline = time.monotonic() + self.music_fade_sec + 0.4
        while time.monotonic() < deadline and self._music_gain > 0.0005:
            time.sleep(0.01)
        # Let the silent tail block reach the speaker.
        time.sleep(min(0.1, 2.5 * self._mix_block / self.out_sr))

    def _resume_music_after_listen(self) -> None:
        self._music_listening = False

    def close(self) -> None:
        self.stop_music()
        self._teardown_mixer()
        self.stop_mic()

    def _resolve_mic(self) -> bool:
        try:
            self.mic_idx = find_input_device_by_name(self.mic_name)
            info = sd.query_devices(self.mic_idx)
            self.mic_sr = int(info["default_samplerate"])
            log.info("Audio mic: [%d] %s @ %dHz (offline Zipformer only)", self.mic_idx, info["name"], self.mic_sr)
            return True
        except Exception as e:
            self.mic_idx = None
            log.warning("Mic '%s' not available: %s", self.mic_name, e)
            return False

    def _resolve_output(self) -> bool:
        self.output_idx = find_output_device_by_name(self.speaker_name)
        if self.speaker_name.strip().lower() in ("default", "auto"):
            return True
        if self.output_idx is None:
            log.warning("Speaker '%s' not available yet -> will retry", self.speaker_name)
            return False
        return True

    @staticmethod
    def _cards_text() -> str:
        try:
            return Path("/proc/asound/cards").read_text(errors="ignore").lower()
        except OSError:
            return ""

    def mic_present(self) -> bool:
        return self.mic_name.lower() in self._cards_text()

    def speaker_present(self) -> bool:
        return self.speaker_card.lower() in self._cards_text()

    def output_ok(self) -> bool:
        """Speaker card present and the single output mixer running."""
        if not self.speaker_present():
            return False
        if not self._resolve_output():
            return False
        return self._ensure_mixer()

    def check_and_recover(self) -> bool:
        """Called from the idle loop. Detects a lost mic and reopens it once it is back."""
        with self._mute_lock:
            if self._playing:
                return self.mic_ok
        present = self.mic_present()
        alive = (
            self._in_stream is not None
            and self._in_stream.active
            and (time.monotonic() - self._last_cb_ts) < 2.5
        )
        if present and alive:
            self.mic_ok = True
            return True

        if self._in_stream is not None:
            log.warning("Mic stream lost (present=%s) -> reopening when available", present)
            try:
                self._in_stream.abort()
                self._in_stream.close()
            except Exception:
                pass
            self._in_stream = None
        self.mic_ok = False
        if not present:
            return False
        # PortAudio is re-initialised below. Close the persistent output
        # stream first so terminate() never invalidates a live write.
        self._teardown_mixer()
        try:
            sd._terminate()
            sd._initialize()
        except Exception as e:
            log.warning("PortAudio re-init failed: %s", e)
        if not self._resolve_mic():
            return False
        try:
            self.start_mic()
            self.flush_and_reset()
            self.mic_ok = True
            log.info("Mic OK")
            return True
        except Exception as e:
            log.warning("Mic start failed: %s", e)
            self._in_stream = None
            return False

    def start_mic(self) -> None:
        if self._in_stream is not None or self.mic_idx is None:
            return
        block = int(self.mic_sr * 0.032)
        self._in_stream = sd.InputStream(
            device=self.mic_idx,
            samplerate=self.mic_sr,
            channels=1,
            dtype="float32",
            blocksize=block,
            callback=self._mic_callback,
        )
        self._in_stream.start()
        self._last_cb_ts = time.monotonic()

    def stop_mic(self) -> None:
        if self._in_stream is not None:
            self._in_stream.stop()
            self._in_stream.close()
            self._in_stream = None

    def _is_muted(self) -> bool:
        now = time.monotonic()
        with self._mute_lock:
            return self._playing or (now < self._muted_until)

    def _mic_callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        self._last_cb_ts = time.monotonic()
        if self._is_muted():
            return
        try:
            self._mic_q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            try:
                self._mic_q.get_nowait()
                self._mic_q.put_nowait(indata[:, 0].copy())
            except queue.Empty:
                pass

    def flush_and_reset(self) -> None:
        while not self._mic_q.empty():
            try:
                self._mic_q.get_nowait()
            except queue.Empty:
                break
        self._hp_zi = sosfilt_zi(self._hp_sos) * 0.0
        self.vad.reset()
        self._asr_stream = self.recognizer.create_stream()

    def play_wav(
        self,
        wav_path: Path | str,
        on_amplitude: Optional[Callable[[float], None]] = None,
    ) -> None:
        try:
            sr, data = wavfile.read(str(wav_path))
        except Exception as e:
            log.error("Cannot read clip %s (%s)", wav_path, e)
            return
        samples = data.astype(np.float32) / 32768.0 if data.dtype == np.int16 else data.astype(np.float32)
        if samples.ndim > 1:
            samples = samples[:, 0]
        if sr != self.out_sr:
            from math import gcd
            g = gcd(self.out_sr, sr)
            samples = resample_poly(samples, self.out_sr // g, sr // g).astype(np.float32)
        if self.voice_gain != 1.0:
            # Cut inaudible <150 Hz sub-bass that causes USB speaker 5V current spikes
            samples = sosfilt(self._spk_hp_sos, samples).astype(np.float32)
            samples = np.tanh(samples * self.voice_gain * 0.85) / float(np.tanh(0.85))
            samples = np.clip(samples, -0.92, 0.92)
        samples = np.ascontiguousarray(samples, dtype=np.float32)

        clip = _MixedClip(samples, on_amplitude, label=str(wav_path))
        with self._mute_lock:
            self._playing = True
        try:
            if not self._ensure_mixer():
                log.error("Speaker '%s' missing -> clip %s skipped (retrying)", self.speaker_name, wav_path)
                return
            self._clip_q.put(clip)
            timeout = len(samples) / self.out_sr + 5.0
            if not clip.done.wait(timeout=timeout):
                log.error("Clip %s did not finish within %.1fs", wav_path, timeout)
        finally:
            if on_amplitude is not None:
                on_amplitude(0.0)
            with self._mute_lock:
                self._playing = False
                self._muted_until = time.monotonic() + self.post_mute_sec
            time.sleep(self.post_mute_sec)
            self.flush_and_reset()

    def play_wav_sequence(
        self,
        wav_paths: list[Path],
        on_amplitude: Optional[Callable[[float], None]] = None,
        gap_sec: float = 0.04,
    ) -> None:
        """Play multiple short WAV clips (e.g. stitched Bangla numbers/time) as one seamless clip."""
        parts: list[np.ndarray] = []
        gap = np.zeros(int(self.out_sr * gap_sec), dtype=np.float32) if gap_sec > 0 else None
        for idx, wp in enumerate(wav_paths):
            if not wp.exists():
                log.warning("Missing sequence clip: %s", wp)
                continue
            seg = self._load_wav(wp)
            if seg.size:
                if parts and gap is not None:
                    parts.append(gap)
                parts.append(seg)
        if not parts:
            return
        samples = np.concatenate(parts)
        with self._mute_lock:
            self._playing = True
        try:
            if not self._ensure_mixer():
                log.error("Audio playback skipped for sequence: no speaker available")
                return
            clip = _MixedClip(samples=samples, on_amplitude=on_amplitude)
            self._clip_q.put(clip)
            timeout = len(samples) / self.out_sr + 5.0
            if not clip.done.wait(timeout=timeout):
                log.error("Sequence clip did not finish within %.1fs", timeout)
        finally:
            if on_amplitude is not None:
                on_amplitude(0.0)
            with self._mute_lock:
                self._playing = False
                self._muted_until = time.monotonic() + self.post_mute_sec
            time.sleep(self.post_mute_sec)
            self.flush_and_reset()

    def _preprocess_chunk(self, chunk: np.ndarray) -> np.ndarray:
        if self.mic_sr == 48000 and self.asr_sr == 16000:
            x = resample_poly(chunk, 1, 3).astype(np.float32)
        else:
            from math import gcd
            g = gcd(self.asr_sr, self.mic_sr)
            x = resample_poly(chunk, self.asr_sr // g, self.mic_sr // g).astype(np.float32) if self.mic_sr != self.asr_sr else chunk
        y, self._hp_zi = sosfilt(self._hp_sos, x, zi=self._hp_zi)
        return y.astype(np.float32)

    def decode_samples(self, samples: np.ndarray) -> str:
        lead = np.zeros(int(0.25 * self.asr_sr), dtype=np.float32)
        tail = np.zeros(int(0.85 * self.asr_sr), dtype=np.float32)
        st = self.recognizer.create_stream()
        st.accept_waveform(self.asr_sr, np.concatenate([lead, samples, tail]))
        st.input_finished()
        while self.recognizer.is_ready(st):
            self.recognizer.decode_stream(st)
        return self.recognizer.get_result(st).strip()

    def _start_asr_stream(self, pre_roll: collections.deque[np.ndarray]):
        st = self.recognizer.create_stream()
        lead = np.zeros(int(0.25 * self.asr_sr), dtype=np.float32)
        chunks = [lead, *pre_roll] if pre_roll else [lead]
        st.accept_waveform(self.asr_sr, np.concatenate(chunks))
        while self.recognizer.is_ready(st):
            self.recognizer.decode_stream(st)
        return st

    def _feed_asr_frame(self, st, frame: np.ndarray) -> str:
        st.accept_waveform(self.asr_sr, frame)
        while self.recognizer.is_ready(st):
            self.recognizer.decode_stream(st)
        return self.recognizer.get_result(st).strip()

    def _finish_asr_stream(self, st, tail_sec: float = 0.55) -> str:
        t0 = time.monotonic()
        if tail_sec > 0:
            tail = np.zeros(int(tail_sec * self.asr_sr), dtype=np.float32)
            st.accept_waveform(self.asr_sr, tail)
        st.input_finished()
        while self.recognizer.is_ready(st):
            self.recognizer.decode_stream(st)
        text = self.recognizer.get_result(st).strip()
        self.last_decode_sec = time.monotonic() - t0
        return text

    def listen_utterance(
        self,
        timeout_sec: float = 6.0,
        face_visible_fn: Optional[Callable[[], bool]] = None,
        keypad=None,
        on_partial: Optional[Callable[[str], None]] = None,
        on_mic_level: Optional[Callable[[float], None]] = None,
    ) -> tuple[str, Optional[str], Optional[tuple]]:
        # The mic must never hear the background loop: fade it to true silence
        # after the echo delay, then resume once listening is over.
        self._fade_music_out()
        try:
            return self._listen_utterance_body(
                timeout_sec,
                face_visible_fn,
                keypad,
                on_partial=on_partial,
                on_mic_level=on_mic_level,
            )
        finally:
            if on_mic_level is not None:
                on_mic_level(0.0)
            self._resume_music_after_listen()

    def _listen_utterance_body(
        self,
        timeout_sec: float = 6.0,
        face_visible_fn: Optional[Callable[[], bool]] = None,
        keypad=None,
        on_partial: Optional[Callable[[str], None]] = None,
        on_mic_level: Optional[Callable[[float], None]] = None,
    ) -> tuple[str, Optional[str], Optional[tuple]]:
        self.flush_and_reset()
        deadline = time.monotonic() + timeout_sec
        speech_started = False
        seen_face = False
        missing_since: Optional[float] = None
        vad_buf = np.zeros(0, dtype=np.float32)
        pre_roll: collections.deque[np.ndarray] = collections.deque(maxlen=10)
        asr_stream = None
        last_partial = ""
        win = 512

        while time.monotonic() < deadline:
            if keypad is not None:
                kp = keypad.poll()
                if kp is not None:
                    return ("keypad", None, kp)

            if face_visible_fn is not None:
                if not face_visible_fn():
                    if seen_face and not speech_started:
                        if missing_since is None:
                            missing_since = time.monotonic()
                        elif time.monotonic() - missing_since >= 1.0:
                            return ("face_left", None, None)
                    time.sleep(0.05)
                    continue
                missing_since = None
                seen_face = True

            try:
                raw = self._mic_q.get(timeout=0.05)
            except queue.Empty:
                continue

            if self._is_muted():
                continue

            pcm16k = self._preprocess_chunk(raw)
            if on_mic_level is not None and pcm16k.size:
                rms = float(np.sqrt(np.mean(pcm16k * pcm16k)))
                on_mic_level(min(1.0, rms * 14.0))
            vad_buf = np.concatenate([vad_buf, pcm16k])

            while len(vad_buf) >= win:
                frame = vad_buf[:win]
                vad_buf = vad_buf[win:]
                self.vad.accept_waveform(frame)

                if self.vad.is_speech_detected():
                    if not speech_started:
                        speech_started = True
                        asr_stream = self._start_asr_stream(pre_roll)
                        last_partial = ""
                        deadline = max(deadline, time.monotonic() + 3.0)
                    partial = self._feed_asr_frame(asr_stream, frame)
                    if on_partial is not None and partial and partial != last_partial:
                        last_partial = partial
                        on_partial(partial)
                else:
                    pre_roll.append(frame)

                if not self.vad.empty():
                    self.vad.pop()
                    if asr_stream is not None:
                        text = self._finish_asr_stream(asr_stream)
                    else:
                        text = ""
                    asr_stream = None
                    speech_started = False
                    last_partial = ""
                    if len(text) >= 2:
                        log.info("ASR streamed '%s' (post-speech %.3fs)", text, self.last_decode_sec)
                        return ("voice", text, None)
                elif speech_started and asr_stream is not None and self.recognizer.is_endpoint(asr_stream):
                    partial = self.recognizer.get_result(asr_stream).strip()
                    if len(partial) >= 2:
                        text = self._finish_asr_stream(asr_stream, tail_sec=0.25)
                        asr_stream = None
                        speech_started = False
                        last_partial = ""
                        if len(text) >= 2:
                            log.info("ASR endpoint '%s' (post-speech %.3fs)", text, self.last_decode_sec)
                            return ("voice", text, None)

        if speech_started and asr_stream is not None:
            text = self._finish_asr_stream(asr_stream)
            if len(text) >= 2:
                log.info("ASR timeout-flush '%s' (post-speech %.3fs)", text, self.last_decode_sec)
                return ("voice", text, None)

        return ("timeout", None, None)
