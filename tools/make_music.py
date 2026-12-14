#!/usr/bin/env python3
"""Generate the soft CC0 background loop used by Mitu Bot.

The loop is built only from frequencies that complete a whole number of
cycles in the loop length, so the last sample joins the first with no click.
Everything here is generated from scratch (CC0); no samples are borrowed.
"""

from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

SR = 22050
LOOP_SEC = 24.0
N = int(SR * LOOP_SEC)
OUT = Path(__file__).resolve().parent.parent / "assets" / "music" / "ambient_loop.wav"

# Four calm chords, six seconds each: Am, F, C, G.
CHORDS = [
    (220.00, 261.63, 329.63),  # A3 C4 E4
    (174.61, 220.00, 261.63),  # F3 A3 C4
    (261.63, 329.63, 392.00),  # C4 E4 G4
    (196.00, 246.94, 293.66),  # G3 B3 D4
]
SPARKLE_STEPS = [0, 3, 6, 9, 12, 15, 18, 21]


def loop_freq(hz: float) -> float:
    """Nearest frequency with an integer number of cycles per loop."""
    return round(hz * LOOP_SEC) / LOOP_SEC


def main() -> None:
    t = np.arange(N, dtype=np.float64) / SR

    # Smooth partition-of-unity gates, one per chord, periodic over the loop.
    gates = []
    for k in range(len(CHORDS)):
        center = (k + 0.5) * LOOP_SEC / len(CHORDS)
        w = 0.5 + 0.5 * np.cos(2.0 * np.pi * (t - center) / LOOP_SEC)
        gates.append(w ** 4)
    gate_sum = np.sum(gates, axis=0)
    gates = [g / gate_sum for g in gates]

    pad = np.zeros(N, dtype=np.float64)
    for k, chord in enumerate(CHORDS):
        chord_wave = np.zeros(N, dtype=np.float64)
        for note_idx, hz in enumerate(chord):
            f = loop_freq(hz)
            detune = 3.0 / LOOP_SEC
            phase = 2.0 * np.pi * note_idx / 3.0
            for harmonic in range(1, 4):
                amp = 1.0 / (harmonic ** 1.7)
                chord_wave += amp * np.sin(2.0 * np.pi * f * harmonic * t + phase)
                # A second, very slightly detuned voice gives a soft chorus.
                chord_wave += 0.45 * amp * np.sin(
                    2.0 * np.pi * (f * harmonic + detune) * t + phase + 0.7
                )
        trem = 1.0 + 0.06 * np.sin(2.0 * np.pi * 2.0 * t / LOOP_SEC + k * 0.4)
        pad += chord_wave * trem * gates[k]

    pad /= max(1e-9, np.max(np.abs(pad)))

    # Sparse, soft bell notes; tails wrap around the loop point.
    sparkle = np.zeros(N, dtype=np.float64)
    for step, start_sec in enumerate(SPARKLE_STEPS):
        chord = CHORDS[step % len(CHORDS)]
        hz = loop_freq(chord[step % len(chord)] * 2.0)
        start = int(start_sec * SR) % N
        length = int(2.2 * SR)
        env = np.exp(-np.arange(length) / (0.55 * SR))
        tone = (
            np.sin(2.0 * np.pi * hz * np.arange(length) / SR)
            + 0.25 * np.sin(2.0 * np.pi * hz * 2.0 * np.arange(length) / SR)
        ) * env * 0.10
        idx = (start + np.arange(length)) % N
        sparkle[idx] += tone

    mix = pad * 0.55 + sparkle
    sos = butter(2, 45.0 / (SR / 2.0), btype="high", output="sos")
    mix = sosfilt(sos, mix)
    mix *= 0.9 / max(1e-9, np.max(np.abs(mix)))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(OUT), SR, np.round(mix * 32767.0).astype(np.int16))
    peak = float(np.max(np.abs(mix)))
    rms = float(np.sqrt(np.mean(mix ** 2)))
    print(f"Wrote {OUT} ({len(mix) / SR:.1f}s @ {SR}Hz, peak {peak:.2f}, rms {rms:.3f})")


if __name__ == "__main__":
    main()
