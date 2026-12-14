"""
Pure offline Bangla audio engine for Mitu Bot:
- Device lookup by name (C270 mic, default/Headphones speaker)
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
        self.output_idx: Optional[int] = None
        self.mic_idx: Optional[int] = None
        self.mic_sr = 48000
        self.mic_ok = False
        self._last_cb_ts = 0.0
        self._resolve_mic()
        self._resolve_output()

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

        self._mute_lock = threading.Lock()
        self._playing = False
        self._muted_until = 0.0

        self._mic_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=150)
        self._in_stream: Optional[sd.InputStream] = None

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
        """Speaker card present and the configured output name resolvable."""
        return self.speaker_present() and self._resolve_output()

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
        sr, data = wavfile.read(str(wav_path))
        samples = data.astype(np.float32) / 32768.0 if data.dtype == np.int16 else data.astype(np.float32)
        if samples.ndim > 1:
            samples = samples[:, 0]

        with self._mute_lock:
            self._playing = True
        try:
            if not self._resolve_output():
                log.error("Speaker '%s' missing -> clip %s skipped (retrying)", self.speaker_name, wav_path)
                return
            chunk_size = int(sr * 0.04)
            with sd.OutputStream(device=self.output_idx, samplerate=sr, channels=1, dtype="float32") as out:
                for start in range(0, len(samples), chunk_size):
                    chunk = samples[start : start + chunk_size]
                    if on_amplitude is not None:
                        rms = float(np.sqrt(np.mean(chunk ** 2)))
                        on_amplitude(min(1.0, rms * 5.0))
                    out.write(chunk.reshape(-1, 1))
        except Exception as e:
            log.error("Speaker playback failed (%s) -> will retry", e)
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

    def listen_utterance(
        self,
        timeout_sec: float = 6.0,
        face_visible_fn: Optional[Callable[[], bool]] = None,
        keypad=None,
    ) -> tuple[str, Optional[str], Optional[tuple]]:
        self.flush_and_reset()
        deadline = time.monotonic() + timeout_sec
        speech_started = False
        seen_face = False
        missing_since: Optional[float] = None
        vad_buf = np.zeros(0, dtype=np.float32)
        pre_roll: collections.deque[np.ndarray] = collections.deque(maxlen=10)
        captured: list[np.ndarray] = []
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
            vad_buf = np.concatenate([vad_buf, pcm16k])

            while len(vad_buf) >= win:
                frame = vad_buf[:win]
                vad_buf = vad_buf[win:]
                self.vad.accept_waveform(frame)

                if self.vad.is_speech_detected():
                    if not speech_started:
                        speech_started = True
                        captured = list(pre_roll)
                        deadline = max(deadline, time.monotonic() + 3.0)
                    captured.append(frame)
                else:
                    pre_roll.append(frame)

                if not self.vad.empty():
                    seg = self.vad.front
                    self.vad.pop()
                    samples = np.asarray(seg.samples, dtype=np.float32)
                    if captured:
                        samples = np.concatenate(captured)
                    text = self.decode_samples(samples)
                    captured = []
                    speech_started = False
                    if len(text) >= 2:
                        return ("voice", text, None)

        if speech_started and captured:
            text = self.decode_samples(np.concatenate(captured))
            if len(text) >= 2:
                return ("voice", text, None)

        return ("timeout", None, None)
