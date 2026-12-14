#!/usr/bin/env python3
"""Task 4 mixer tests: one stream, ducking, listen fade, seamless loop."""

import queue
import threading
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from audio import AudioEngine, _MixedClip

ROOT = Path(__file__).resolve().parent.parent


def bare_engine(block=882, music_volume=0.15, duck_ratio=0.25, fade_sec=0.08, music=None):
    """Build the mixer part of AudioEngine without opening hardware or models."""
    e = AudioEngine.__new__(AudioEngine)
    e.out_sr = 22050
    e._mix_block = block
    e._clip_lock = threading.Lock()
    e._clip_q = queue.Queue()
    e._active_clip = None
    e.music_enabled = True
    e.music_runtime_enabled = True
    e.music_samples = np.ones(4 * block, dtype=np.float32) * 0.5 if music is None else music
    e.music_volume = music_volume
    e.music_duck_ratio = duck_ratio
    e.music_fade_sec = fade_sec
    e._music_gain = 0.0
    e._music_pos = 0
    e._music_listening = False
    e._mix_lock = threading.Lock()
    e._mix_stop = threading.Event()
    e._mix_stream = None
    e._mix_thread = None
    return e


class TestMixer(unittest.TestCase):
    def settle(self, e, blocks=20):
        out = None
        for _ in range(blocks):
            out = e._compose_block()
        return out

    def test_music_reaches_configured_volume_and_is_ramped(self):
        e = bare_engine()
        out = self.settle(e, 20)
        self.assertAlmostEqual(e._music_gain, 0.15, places=3)
        self.assertAlmostEqual(float(out[0]), 0.075, places=3)

    def test_voice_and_music_share_one_block_and_music_ducks(self):
        e = bare_engine()
        self.settle(e, 20)
        before = e._music_gain
        clip = _MixedClip(np.ones(1500, dtype=np.float32) * 0.4)
        e._clip_q.put(clip)
        e._compose_block()  # clip starts, music is ramping down
        out = e._compose_block()
        self.assertLess(e._music_gain, before)
        self.assertAlmostEqual(e._music_gain, 0.15 * 0.25, places=3)
        self.assertGreater(float(out[0]), 0.4)
        self.assertLessEqual(float(np.max(np.abs(out))), 0.42)
        self.assertTrue(clip.done.wait(0.5))
        self.assertIsNone(e._active_clip)

    def test_listen_fades_music_to_true_silence_and_resumes(self):
        e = bare_engine()
        self.settle(e, 20)
        e._music_listening = True
        for _ in range(4):
            out = e._compose_block()
        self.assertEqual(e._music_gain, 0.0)
        self.assertEqual(float(np.max(np.abs(out))), 0.0)
        e._music_listening = False
        self.settle(e, 20)
        self.assertAlmostEqual(e._music_gain, 0.15, places=3)

    def test_music_loop_wraps_without_a_click(self):
        e = bare_engine(music=np.linspace(-0.5, 0.5, 1000, dtype=np.float32))
        e._music_gain = 0.15
        e._music_pos = 950
        a = e._compose_block()
        b = e._compose_block()
        self.assertEqual(len(a), 882)
        self.assertEqual(len(b), 882)
        self.assertLess(e._music_pos, 1000)
        self.assertEqual(e._music_pos, (950 + 2 * 882) % 1000)

    def test_disabled_music_is_silent_but_voice_still_plays(self):
        e = bare_engine()
        e.music_enabled = False
        e._clip_q.put(_MixedClip(np.ones(882, dtype=np.float32) * 0.3))
        out = e._compose_block()
        self.assertAlmostEqual(float(out[0]), 0.3, places=4)
        self.assertEqual(e._music_gain, 0.0)

    def test_mixer_exit_releases_a_partially_queued_clip(self):
        e = bare_engine()
        clip = _MixedClip(np.ones(5000, dtype=np.float32))
        e._clip_q.put(clip)
        e._mix_loop()  # no stream -> exits after one block
        self.assertTrue(clip.done.wait(0.5))

    def test_generated_loop_is_seamless_and_soft(self):
        path = ROOT / "assets" / "music" / "ambient_loop.wav"
        self.assertTrue(path.exists(), path)
        sr, data = wavfile.read(str(path))
        self.assertEqual(sr, 22050)
        self.assertEqual(data.dtype, np.int16)
        self.assertEqual(data.ndim, 1)
        self.assertAlmostEqual(len(data) / sr, 24.0, places=2)
        x = data.astype(np.float32) / 32768.0
        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x ** 2)))
        self.assertLessEqual(peak, 0.95)
        self.assertGreater(rms, 0.03)
        # The loop point must not be a discontinuity.
        jump = abs(float(x[0]) - float(x[-1]))
        typical = float(np.percentile(np.abs(np.diff(x)), 99.9))
        self.assertLess(jump, max(0.01, typical))


if __name__ == "__main__":
    unittest.main()
