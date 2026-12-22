import collections
import os
import queue
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from audio import AudioEngine
from main import read_health_metrics, sd_notify


class _FakeStream:
    def __init__(self):
        self.samples = []
        self.finished = False
        self.decoded_chunks = 0

    def accept_waveform(self, sr, arr):
        self.samples.append(np.asarray(arr, dtype=np.float32))

    def input_finished(self):
        self.finished = True


class _FakeRecognizer:
    def __init__(self, partial_by_chunks, endpoint_after=None):
        self.partial_by_chunks = partial_by_chunks
        self.endpoint_after = endpoint_after

    def create_stream(self):
        return _FakeStream()

    def is_ready(self, st):
        return st.decoded_chunks < len(st.samples)

    def decode_stream(self, st):
        st.decoded_chunks += 1

    def get_result(self, st):
        idx = min(st.decoded_chunks, len(self.partial_by_chunks) - 1)
        return self.partial_by_chunks[idx]

    def is_endpoint(self, st):
        return self.endpoint_after is not None and st.decoded_chunks >= self.endpoint_after


class _FakeVAD:
    def __init__(self, speech_frames, emit_after):
        self._frames = 0
        self._speech_frames = speech_frames
        self._emit_after = emit_after
        self._has_seg = False

    def accept_waveform(self, frame):
        self._frames += 1
        if self._frames == self._emit_after:
            self._has_seg = True

    def is_speech_detected(self):
        return self._frames in self._speech_frames

    def empty(self):
        return not self._has_seg

    def pop(self):
        self._has_seg = False


class TestStreamingASR(unittest.TestCase):
    def _make_stub_engine(self, recognizer, vad):
        ae = AudioEngine.__new__(AudioEngine)
        ae.asr_sr = 16000
        ae.mic_sr = 16000
        ae.recognizer = recognizer
        ae.vad = vad
        ae.last_decode_sec = 0.0
        ae._mic_q = queue.Queue()
        ae.flush_and_reset = lambda: None
        ae._is_muted = lambda: False
        ae._preprocess_chunk = lambda raw: raw
        return ae

    def test_streaming_feeds_incrementally_and_emits_partials(self):
        rec = _FakeRecognizer(["", "দ", "দুই", "দুই", "দুই"])
        vad = _FakeVAD(speech_frames={2, 3}, emit_after=4)
        ae = self._make_stub_engine(rec, vad)
        for _ in range(4):
            ae._mic_q.put(np.ones(512, dtype=np.float32) * 0.1)

        partials = []
        kind, text, kp = ae._listen_utterance_body(timeout_sec=1.0, on_partial=partials.append)
        self.assertEqual(kind, "voice")
        self.assertEqual(text, "দুই")
        self.assertIsNone(kp)
        self.assertIn("দুই", partials)
        self.assertGreaterEqual(ae.last_decode_sec, 0.0)

    def test_streaming_endpoint_finalizes_without_vad_close(self):
        rec = _FakeRecognizer(["", "হ্যাঁ", "হ্যাঁ", "হ্যাঁ"], endpoint_after=2)
        vad = _FakeVAD(speech_frames={1, 2, 3}, emit_after=99)
        ae = self._make_stub_engine(rec, vad)
        for _ in range(3):
            ae._mic_q.put(np.ones(512, dtype=np.float32) * 0.1)

        kind, text, _ = ae._listen_utterance_body(timeout_sec=1.0)
        self.assertEqual(kind, "voice")
        self.assertEqual(text, "হ্যাঁ")


class TestSystemdAndHealth(unittest.TestCase):
    def test_sd_notify_noop_without_env(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NOTIFY_SOCKET", None)
            self.assertFalse(sd_notify("READY=1"))

    def test_sd_notify_sends_datagram(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = str(Path(tmp) / "notify.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            try:
                srv.bind(sock_path)
                srv.settimeout(1.0)
                with mock.patch.dict(os.environ, {"NOTIFY_SOCKET": sock_path}):
                    self.assertTrue(sd_notify("READY=1"))
                    self.assertEqual(srv.recv(64), b"READY=1")
                    self.assertTrue(sd_notify("WATCHDOG=1"))
                    self.assertEqual(srv.recv(64), b"WATCHDOG=1")
            finally:
                srv.close()

    def test_read_health_metrics(self):
        temp_c, rss_mb = read_health_metrics()
        if Path("/proc/self/status").exists():
            self.assertIsNotNone(rss_mb)
            self.assertGreater(rss_mb, 1.0)
        if temp_c is not None:
            self.assertGreater(temp_c, 0.0)
            self.assertLess(temp_c, 120.0)


if __name__ == "__main__":
    unittest.main()
