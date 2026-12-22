# Mitu Bot — System & Build Change Log

> Historical entries before 2026-12-14 use the old working name. The live robot is **Mitu Bot (মিতু বট)**; the `~/piku` folder and `piku.service` unit name are kept for safe upgrades.

## 2026-12-13 — Phase 1: Access and Safety

- Installed ED25519 SSH public key for passwordless SSH access to `azmain@192.168.1.108`.
- Verified passwordless SSH reconnection (`BatchMode=yes`).
- Backed up existing system configs as `*.bak-20261213`:
  - `/boot/firmware/config.txt.bak-20261213`
  - `/etc/asound.conf.bak-20261213`
  - `/etc/systemd/system/piku.service.bak-20261213`
  - `/etc/X11/xorg.conf.d/99-piscreen.conf.bak-20261213`
- Stopped legacy `piku.service` and archived previous `~/piku` to `~/backups/20261213/piku_legacy`.
- Initialized fresh Git repository in `~/piku` authored as `azmainofficial`.

### System Baseline
```text
Linux azmain 6.8.0-1068-raspi #72-Ubuntu SMP PREEMPT_DYNAMIC Sat Oct 31 01:15:25 UTC 2026 aarch64 aarch64 aarch64 GNU/Linux

               total        used        free      shared  buff/cache   available
Mem:           7.6Gi       505Mi       6.9Gi       3.6Mi       494Mi       7.1Gi
Swap:             0B          0B          0B

Filesystem      Size  Used Avail Use% Mounted on
/dev/mmcblk0p2   29G  4.0G   24G  15% /
/dev/mmcblk0p1  505M  188M  317M  38% /boot/firmware
```

## 2026-12-13 — Phase 2: Packages

- Installed apt packages: `python3-venv`, `python3-pip`, `ffmpeg`, `alsa-utils`, `libportaudio2`, `libfribidi0`, `libraqm0`, `fonts-noto-core`, `v4l-utils`, plus `gcc`, `python3-dev`, `linux-libc-dev` (for building `evdev` wheel).
- Added `azmain` to `audio,video,input` groups.
- Created `~/piku/venv` and installed pinned Python packages into `requirements.txt`:
  - `sherpa-onnx==2.0.4`, `sounddevice==0.5.6`, `numpy==2.5.5`, `scipy==1.18.1`, `pillow==13.0.0`, `opencv-python-headless==5.1.0.95`, `pyyaml==6.0.4`, `evdev==2.0.0`, `edge-tts==7.4.2`.
- Verified all package imports, `PIL.features.check("raqm") == True`, and Noto Sans Bengali fonts (`NotoSansBengali-Regular.ttf`, `NotoSansBengali-Bold.ttf`).

## 2026-12-13 — Phase 3: Display

- Updated `/boot/firmware/config.txt` (backed up to `config.txt.bak-20261213`): `dtoverlay=piscreen,drm,speed=18000000,rotate=90`.
- Rebooted and verified `ili9486` DRM driver (`fb0: ili9486drmfb`, `320x480 @ 32bpp`, stride `1280`).
- Rendered direct `/dev/fb0` 480x320 test image rotated via `PIL.Image.Transpose.ROTATE_90` (BGRA8888); owner confirmed upright orientation, true RGB/Cyan colors, and crisp Bangla conjuncts (`পিকু আপা - ক্রিয়েটিভ`).
- Note: Touch panel is broken and disabled per updated `plan.md` (voice-first + optional staff keypad).

## 2026-12-13 — Phase 4: Audio and Camera

- Updated `/etc/asound.conf` (backed up to `/etc/asound.conf.bak-20261213`) to route playback to `Headphones` (3.5mm jack) and capture to `WEBCAM` (Logitech C270) by card name.
- Verified `arecord -l`, `aplay -l`, `v4l2-ctl --list-devices`, and `sounddevice` device names.
- Verified `320x240` C270 camera capture (`CAM_CAPTURE_OK=True`), 3.5mm speaker chime (`SPEAKER_CHIME_OK`), and 4s C270 mic record-and-playback (`rms=0.0895`); owner confirmed clear audio.
- Added `config.yaml` referencing all hardware by name.

## 2026-12-13 — Phase 5: Voice

- Added canonical `script.yaml` (15 lines + 6 questions = 27 voice clips, plus `yes`/`no` Bangla intents).
- Added resumable hash-manifest `generate_voice.py` (`bn-BD-NabanitaNeural`, tuned to `RATE="-6%"`, `PITCH="+0Hz"` -> 22.05kHz mono WAV via `ffmpeg`) and generated 4 NumPy SFX (`pop.wav`, `correct.wav`, `miss.wav`, `cheer.wav`).
- Owner reviewed all 27 clips and approved `-6%` speaking rate.

## 2026-12-13 — Phase 6: Eyes and Quiz Screens

- Built `fb.py` (fast `mmap` `/dev/fb0` dirty-rect blitter with `ROTATE_90`), `face.py` (all 8 cyan cartoon eye states on white background with 200ms easing, gaze tracking, loudness bounce, star eyes + confetti, pulsing listening ring), `quiz_screen.py` (80px top eye strip, Bangla word-wrapping, 3 numbered answer cards, polygon side-trace, apple counting highlight, picture pop-in overshoot), and `generate_images.py` (`tiger.png`, `shapla.png`, `doel.png`, 300x200 PNGs + `assets/CREDITS.md`).
- Verified unthrottled 110.1 FPS and paced 25.0 FPS across all 8 states on `/dev/fb0` (exceeding >= 20 FPS check); owner approved white-background look.

## 2026-12-13 — Phase 7: Hearing (Offline Bangla ASR + Benchmark)

- Downloaded `sherpa-onnx-streaming-zipformer-bn-vosk-2026-02-09`, `silero_vad.onnx`, `face_detection_yunet_2023mar.onnx`, and `indicconformer-bn` int8 into `~/piku/models/`.
- Recorded 20 short C270 test clips (12 quiet + 8 crowd noise) outside git (`~/piku_bench_wavs/`) and benchmarked 3 STT engines on the exact same 20 files:
  - Zipformer (offline): **16/20** | avg `0.75s` | max `0.77s` (Winner)
  - IndicConformer Bengali int8 (offline): **16/20** | avg `1.25s` | max `1.28s`
  - Google STT `bn-BD` (online): **14/20** | avg `2.13s` | max `7.02s`
- Built `intents.py` (NFC normalization, whole-word matching, `no` before `yes`, phonetic/digit variants), `keypad.py` (optional USB keypad via `evdev`, never reads touch), `audio.py` (100 Hz high-pass, Silero VAD + pre-roll, Zipformer primary with optional 3s-timeout online fallback, playback mute + 400 ms echo tail + reset), and `tests/test_intents.py`.
- Verified `tests/test_intents.py` (3/3 PASS) and 20-round echo test (0 self-echo of Piku's own words).

## 2026-12-13 — Phase 8: Full Conversation

- Removed online STT fallback from `audio.py` (100% pure offline Zipformer).
- Recorded 20 NEW multi-speaker + crowd-noise clips (`~/piku_bench_wavs_v2/`) and evaluated unchanged `intents.py`: 14/20 overall (7/7 on core control words), `0.69s` avg, `0` wrong answer mappings.
- Built `vision.py` (OpenCV YuNet face detection at `320x240 @ 5 fps`, device lookup by `"C270"`, gaze tracking, frames never saved), `main.py` (full quiz state machine `IDLE -> GREET -> INTRO -> ASK_QUIZ -> 3x(QUESTION -> LISTEN -> REVEAL) -> SCORE -> BYE -> IDLE`, 24 fps UI, 6s silence repeat/exit, 30s cooldown, staff keypad support), and `tests/test_state_machine.py` (9/9 unit tests PASS).
- Live multi-round verification: completed full 3-question voice rounds (`score 3/3`, `score 2/3`, `score 3/3`) and verified polite decline (`না এখন আমি আর খেলবো না` -> `BYE`); added observed colloquial `"yes"` words (`ওকে`, `আচ্ছা`, `চলো`, `খেলি`, `ঠিক`) and `"তুই"`->`"দুই"` phonetic mapping.

## 2026-12-13 — Phase 9: Lightweight OS

- Disabled in 3 safe groups with SSH verification after every reboot:
  - Group 1: `snapd.service`, `snapd.socket`, `ModemManager.service`, `multipathd.service`, `multipathd.socket`, `unattended-upgrades.service`, `apt-daily.timer`, `apt-daily-upgrade.timer`, `motd-news.timer`.
  - Group 2: Masked `systemd-networkd-wait-online.service`, set default target to `multi-user.target` (`lightdm` inactive).
  - Group 3: Backed up `/etc/netplan/50-cloud-init.yaml` to `~/backups/20261213/50-cloud-init.yaml.bak-20261213` and created `/etc/cloud/cloud-init.disabled`.
- **BEFORE:** `Startup finished in 7.181s (kernel) + 19.527s (userspace) = 26.709s` | RAM used: `459Mi`
- **AFTER:** `Startup finished in 7.141s (kernel) + 11.267s (userspace) = 18.409s ` | RAM used: `400Mi`

## 2026-12-14 — Phase 10: Production

- Updated `/etc/systemd/system/piku.service` (backed up at `/etc/systemd/system/piku.service.bak-20261213`) for offline boot (`After=sound.target`, no network dependency, hides `fbcon` blinking cursor via `ExecStartPre`, runs `main.py` under `User=azmain` with `Restart=always`, `RestartSec=3`).
- Capped systemd journal size via `/etc/systemd/journald.conf.d/piku-size.conf` (`SystemMaxUse=64M`, `RuntimeMaxUse=32M`).
- Enabled `piku.service` under `multi-user.target`.

## 2026-12-14 — Mitu Bot Task 6: Power-on reliability

- Replaced `piku.service` (backup: `/etc/systemd/system/piku.service.bak-20261214`): `Description=Mitu Bot`, `Wants/After=sound.target`, `SupplementaryGroups=audio video input`, `Restart=always`, `RestartSec=3`, `StartLimitIntervalSec=0`, `TimeoutStopSec=12`.
- Mixer restore now runs as root (`ExecStartPre=+/usr/sbin/alsactl restore`); the previous unit ran it as `azmain`, which could not read `/var/lib/alsa/asound.state`. Re-stored levels with `sudo alsactl store` (root-owned `/var/lib/alsa/asound.state`, 644).
- `audio.py`: speaker is resolved by name (`find_output_device_by_name`), retried on every playback/health check, and a missing speaker is a logged error instead of an exception. Missing-speaker clips are skipped and recover automatically.
- `main.py`: health check now validates the speaker through `output_ok()` alongside camera (`vision.camera_ok`) and mic (`check_and_recover`); a missing device keeps the red on-screen error and retries every 2 s.
- `vision.py` / `audio.py` retain the earlier uncommitted recovery work: camera lookup by `C270` name, automatic reopen after unplug, mic reopen after USB loss, no `/dev/video0` fallback to the wrong sensor.
- Boot logo/status screen shown before the speech and vision models load (`boot_screen.py`, `main.py`).
- Journald already capped (`SystemMaxUse=64M`, `RuntimeMaxUse=32M`); runtime is fully offline (no network units, no online ASR fallback).
- **Check (automated):** service restarts to `READY: idle, camera+mic+speaker OK`; 3 cold boots and a simulated webcam unplug/replug are recorded below.

## 2026-12-14 — Mitu Bot Task 1: new name

- Renamed all visible runtime identity to **Mitu Bot (মিতু বট)**: journal prefix `[MITU]`, logger names `mitu.*`, worker thread names `MituUI`/`MituVision`, class names `MituController`/`MituRuntime`, docstrings, credits and boot unit description.
- Updated the current `script.yaml` greet/intro lines and regenerated `greet_0.wav`, `greet_1.wav`, `intro.wav`; the hash manifest matched all three and the other 24 clips were skipped unchanged.
- Added the TTS-only pronunciation fix `আমি মিতু বট` → `আমি হচ্ছি মিতু বট` in `generate_voice.py`. The displayed script still says **মিতু বট**, but the Bangla ASR previously heard the synthesized phrase as **মৃত বট** (“dead bot”). After the fix, ASR hears all three clips as **… আমি হচ্ছি মিতু বট …**; the runtime matching text is unchanged.
- Kept the `~/piku` folder and `piku.service` unit name for upgrade safety (the unit description is already `Mitu Bot`); renaming them would require changing the pinned venv paths and service wiring. No spoken or on-screen text uses the old name.
- **Check:** runtime grep is clean apart from historical CHANGES entries and ignored `.bak-*` backups; service restart logs show `[MITU] ... READY`.

## 2026-12-14 — Mitu Bot Task 2: merged script, voice, pictures

- Replaced `script.yaml` with the owner's new 42-question script: 57 line variants + 42 questions × (question + reveal) = **141 voice clips**. All existing question IDs (`tiger`, `shapla`, `doel`, `triangle`, `square`, `apples`) are retained.
- Regenerated all new/changed voice clips with `generate_voice.py` (12 retries per clip on rate limits): 140 generated, 1 unchanged, **141/141 valid 22050 Hz mono WAVs**. The generator now validates the expected count instead of the old hardcoded 27.
- The TTS-only name fix is still applied across all variants, so lines containing **“আমি মিতু বট”** are spoken as **“আমি হচ্ছি মিতু বট”** while the displayed text remains **মিতু বট**. ASR spot-check passed for `greet_0`, `greet_2`, `intro`, `attract_1`.
- Runtime resolves list variants for every line key (`attract`, `greet`, `ask_quiz`, `countdown`, `correct`, `wrong`, `streak`, `repeat`, `score_*`, `again`, `bye`), not just greet/correct/wrong.
- Added 10 new original cartoon pictures (`ilish`, `jackfruit`, `mango`, `beach`, `forest`, `jupiter`, `mars`, `spider`, `whale`, `rainbow`); all 13 pictures are 300×200 PNG and credited CC0 in `assets/CREDITS.md`.
- `quiz_screen.py`: count drawings now support both `apple` and `star`; a missing/unreadable picture no longer aborts the reveal — it shows a large **“সঠিক উত্তর”** card with the answer text.
- `intents.py`: option words are normalized with the same homophone table as speech, so spoken **“সাত”** matches the option **“সাতটি”** without weakening whole-word matching.
- **Check:** `verify_task2.py` → `TASK2_VERIFY_OK` (141 clips, 42 questions, 13 pictures, 6 drawings); star and missing-picture renders saved; 10/10 unit tests pass; service restarted to `[MITU] ... READY`.

## 2026-12-14 — Mitu Bot Task 5: company logo

- `boot_screen.py`: `load_logo()` keeps the aspect ratio, trims transparent padding, and returns `None` for a missing/broken file. If the supplied PNG is fully opaque (the owner file was flattened onto white), the loader removes the white background with a saturation/darkness matte so it works on the dark/white screens. `logo.png` itself was replaced with the transparent RGBA version (the original remains in git history).
- Boot/loading/error screen already used `render_status()`; it now gets the trimmed logo and still works with `logo=None`.
- Idle face shows the small logo in the bottom-right corner. Geometry check: logo box `(390, 280)–(470, 314)` vs eye box `(60, 64)–(420, 260)` → **zero overlap**.
- New `QuizScreen.render_score()` shows the logo top-left, three star slots, the score sentence, and falling confetti for 3/3. Used by the runtime during the SCORE state; score view is cleared on BYE/reset.
- `MituController` has an optional `show_score_fn` callback; runtime wires it to a thread-safe score view.
- **Check:** 13/13 tests pass (3 new logo tests); render previews for boot/idle/score 0–3 with and without logo; live `/dev/fb0` capture shows the idle logo without covering the eyes. Owner approved the logo on the real display.

## 2026-12-14 — Mitu Bot Task 3: engaging conversation

- Tagged all 42 questions by kind: Bangladesh 13, science 11, robotics 7, maths 5, visual 6. Each round now takes 3 questions from **different kinds**, still keeps at least one drawn and one picture question when possible, and excludes every question used in the last 5 rounds.
- `MituController` keeps the five-round question history across visitor sessions and replays. Selection falls back safely if history ever exhausts a kind, so it cannot dead-end.
- Idle attraction: configurable `attract_min_sec: 45` / `attract_max_sec: 60`; the runtime plays one `attract` line when no face is present. A new `attract` eye state sways, bounces, alternates winks and draws a warm pulsing ring. `AudioEngine.play_wav()` already mutes the mic while any clip plays, including attractions.
- Greeting → introduction → quiz invitation stays in place. A `countdown` line now introduces every 3-question set. Replaying adds a fresh set without repeating the previous questions.
- Reactions: correct praise varies (no immediate repeat of the same variant); the `streak` praise plays from the second consecutive correct answer. The score screen shows the logo, three stars and falling confetti on 3/3.
- After the score, `again` is asked **once**. Yes starts another set; no, silence or an unclear reply says `bye`. Six-second silence still repeats once and then ends politely.
- `audio.py`: listening now reports `face_left` after the face has been absent for about 3 s (2 s recent-face allowance + 1 s grace). The controller returns straight to `IDLE` without a farewell clip when a visitor walks away mid-round.
- **Check:** 20/20 unit tests pass; `verify_task3.py` → `TASK3_VERIFY_OK` (10 full rounds, 3 distinct kinds each, no repeat in the last 5 rounds, two 3/3 rounds, replay, visitor-left); live service played `attract_0` at 49 s and the framebuffer capture shows the animated attract eyes.

## 2026-12-14 — Mitu Bot Task 4: background music

- Added an original **CC0** 24-second soft pad/bell loop at `assets/music/ambient_loop.wav` (22050 Hz mono), generated from scratch by `tools/make_music.py`; credited in `assets/CREDITS.md`.
- `config.yaml` → `music:` block: `enabled`, `file`, `volume: 0.15`, `duck_ratio: 0.25`, `fade_ms: 300`. The loop is peak-normalised once, then played at **15%** full scale.
- `audio.py`: replaced the per-clip output streams with **one persistent output stream**. A single `MituMixer` thread mixes background music + voice clips + SFX into 40 ms blocks and writes them to one `sd.OutputStream` at 22050 Hz. `play_wav()` now enqueues a clip into that mixer and waits for its done event, so the existing mute/echo logic is unchanged.
- Music ducks to 25% of its volume while any voice/SFX clip is active and returns to 15% afterwards.
- Before every `listen_utterance()`, the mixer ramps the music to **true digital zero** (300 ms fade), waits for the last audible block, then runs `flush_and_reset()`; music resumes only after the ASR decode returns. The existing 400 ms post-playback mute/echo delay is retained.
- `start_music()` is called once the health check reports camera + mic + speaker ready; if the output stream has to be reopened later, the flag remains set and music fades back in automatically. The output stream is closed from the mixer thread itself, so a service restart exits cleanly (no ALSA/PortAudio segfault).
- `check_and_recover()` closes the persistent mixer before the PortAudio re-init used for USB mic recovery; the next health check reopens it and the loop fades back in. Simulated C270 USB unbind/bind: mixer stopped and restarted, the camera/mic error cleared, the same PID stayed up, and there was no crash.
- **Check:** 27/27 unit tests pass (7 new mixer tests). `verify_task4_mixer.py` → `TASK4_MIXER_OK`: music-only output RMS 0.031, listening output max **0.0**, the captured voice clip is **sample-identical** to the source (`max_diff=0`), ASR on the listening stream matches the clean transcript exactly, and music returns to gain 0.15 afterwards. `verify_task4.py` → `TASK4_MIC_OK`: real mic integration shows gain 0.0 at ASR start and max 0.0 for the whole listening window, with the 440 Hz probe confirming the mic can hear the speaker. Live service logs show `Output mixer started ... one stream`, `Background music on at 15%`, and a clean restart.

## 2026-12-14 — Bezel Padding (19 px) & Purple Eye Theme

- Added configurable left bezel padding (`display.padding_left: 19` in `config.yaml`, applied in `fb.py` and `main.py`) so all screens fit cleanly inside the physical case cutout without right-edge clipping.
- Updated cartoon eye palette in `face.py` from cyan to vivid purple (`(148, 62, 232)` with `(98, 32, 168)` outline, lavender star-eye backdrop, and pulsing purple listening ring); verified 27/27 unit tests pass.

## 2026-12-14 — USB-Safe Speaker Volume Boost

- Added 2nd-order 150 Hz high-pass filter on speaker output in `audio.py` to cut sub-bass USB current spikes and tuned `audio.voice_gain: 1.35`, `post_playback_mute_ms: 450`, and ALSA `Headphones` `PCM` to `94%` (`-2.38 dB`, persisted via `alsactl store`).
- Verified 27/27 tests pass and zero USB disconnects across live multi-clip quiz rounds.

## 2026-12-22 — Phase V2-1: Real-Time Streaming ASR, Parallel Boot & Watchdog Core
- Upgraded `audio.py` `_listen_utterance_body` to true real-time streaming Zipformer decode (`_start_asr_stream`, `_feed_asr_frame`, `_finish_asr_stream`, optional `on_partial` callback, `is_endpoint` early finalization, and `last_decode_sec` telemetry).
- Benchmarked against 20 multi-speaker crowd-noise clips (`~/piku_bench_wavs_v2/`): maintained 16/20 accuracy (0 regressions) while cutting post-speech decode latency from 0.994s avg (1.063s max) down to 0.004s avg (0.005s max).
- Upgraded `main.py` with parallel `AudioEngine` + `VisionTracker` model loading (`Models loaded in 6.7s`, full service start to IDLE in ~12.4s), stdlib `sd_notify` (`READY=1`, 10s `WATCHDOG=1` with main-thread heartbeat check, `STOPPING=1`), and 5-minute CPU temp/RSS health logging.
- Added `tests/test_streaming_and_health.py` (32/32 unit tests passing).

## 2026-12-22 — Phase V2-2: Offline Zero-LLM Instant Bangla Chat Brain
- Installed `onnxruntime==1.32.0` and `tokenizers==1.0.0` in `~/piku/venv` and downloaded INT8 `paraphrase-multilingual-MiniLM-L12-v2` (`model_quantized.onnx` + `tokenizer.json`) into `models/embedder/`.
- Authored `knowledge.yaml` (66 entries, 211 Bangla question paraphrases across Mitu identity, Creative Juniors, Robotics/IoT/AI/Coding, Science/Space, Bangladesh GK, and Jokes/Riddles/Stories, plus 3 warm fallbacks).
- Added `skills.py` (< 1ms offline Bangla dynamic skills: mode switches, live clock & weekday via stitched clips, and Bangla arithmetic solver 0–100) and `audio.py` `play_wav_sequence()`.
- Added `brain.py` (`MituBrain`: mean-centered MiniLM ONNX cosine similarity + IDF-weighted Bangla lexical grounding + cached `knowledge_index.npz`).
- Benchmarked on 30 unseen Bangla paraphrases and 20 out-of-scope distractors: **28/30 (93.3%)** top-1 accuracy and **0/20 (0%)** false positives in **~46–54 ms** avg latency.
- Extended `generate_voice.py` (resumable manifest) and generated all 210 voice WAVs + 121 offline number/time stitch WAVs in `assets/numbers/`.
- Wired `MituBrain` into `main.py` (parallel 3-thread boot: `Models loaded in 7.6s`, `READY` in ~14s) and added `tests/test_brain_and_skills.py` (37/37 unit tests passing).

## 2026-12-22 — Phase V2-3: Next-Gen UI, 10s Quiz Countdown Ring, Waveform & Subtitles
- Upgraded `face.py`: added expressive animated eyebrows, pink cheek blush, animated sparkle glint, 4 new eye states (`chat_thinking`, `excited`, `countdown`, `battle`), live 13-bar purple/teal audio waveform (`listening`/`speaking`), and 1-line Bangla subtitle pill.
- Upgraded `quiz_screen.py`: added smooth 10-second circular countdown ring (purple -> amber -> red with Bangla digits), slide-in question card transitions, 2-Player Battle split header, golden trophy on 3/3 score screen, and Top-5 daily leaderboard screen.
- Updated `config.yaml`: `conversation.silence_timeout_sec: 10.0`, `display.fps_target: 28`.
- Wired `on_mic_level` in `audio.py` and live partial subtitles, mic waveform, chat subtitles, and 10s countdown timer in `main.py`.
- Benchmarked real `/dev/fb0` (with 19px left bezel padding): **43.9 fps** (face+waveform+subtitle), **34.6 fps** (quiz+10s countdown), **42.0 fps** (score+trophy+confetti); **40/40** unit tests pass (`tests/test_ui_v2.py`).

## 2026-12-22 — Pronunciation Fix: Switch to bn-IN-TanishaaNeural (+0%) + Phonetic Fixes
- Ran live 3-sample A/B test on the Pi speaker; owner selected Sample 3 (`bn-IN-TanishaaNeural`, `RATE="+0%"`).
- Updated `generate_voice.py` to `VOICE="bn-IN-TanishaaNeural"`, `RATE="+0%"`, and expanded `TTS_PHONETIC` for clean pronunciation of Creative Juniors, Robotics, IoT, AI, 3D, IR, and LED without altering displayed text.
- Regenerated all 210 voice WAVs and 121 offline skill stitch WAVs cleanly (`ALL_210_VOICE_121_NUMBERS_AND_4_SFX_DONE`) and restarted `piku.service`.

## 2026-12-22 — Phase V2-5: Offline Staff Web Dashboard (:8080)
- Added `keypad.py` `push()` for virtual staff control events (< 10ms injection).
- Added `dashboard.py` (`StaffDashboardServer` using `aiohttp`, 100% offline single-file mobile-first HTML/JS UI on port `8080`).
- Features: Live status & hardware/thermal/RSS panel, Remote Staff Control Pad (`Start Quiz`, `2P Battle`, `Attract`, `1/2/3`, `Yes/No`, `Reset`, `Pause`, `Music`, `Clear Top5`), live USB-safe tuning sliders persisted to `config.yaml`, and Quick FAQ viewer/editor for `knowledge.yaml`.
- Stored staff PIN outside git in `/etc/mitu-dashboard.env` (`chmod 640`, `root:azmain`).
- Wired into `main.py` and `config.yaml`; added `tests/test_dashboard.py` (43/43 unit tests passing); verified live HTTP load & control latency (< 20ms).

## 2026-12-22 — Phase V2-4: 2-Player Battle Mode, SQLite Analytics & Idle Leaderboard Rotation
- Added `storage.py` (`MituStorage` on `data/mitu_stats.db`, WAL mode, privacy-strict: zero camera frames or audio recordings saved) with `sessions`, `question_stats`, and `leaderboard` tables.
- Added 7 `battle_*` lines to `script.yaml` and synthesized them in `bn-IN-TanishaaNeural` (`ALL_217_VOICE_121_NUMBERS_AND_4_SFX_DONE`).
- Added `MituController.run_battle_round()` (3 questions per team, live 2P Purple vs Teal split scoreboard, sudden-death tie-breaker, winner fanfare), triggered via voice (`"দুজন খেলব"`/`"ব্যাটেল"`) or the Staff Dashboard `2P Battle` button.
- Added Idle Leaderboard Rotation (every 2nd idle attract cycle displays today's Top-5 Leaderboard) and wired live SQLite stats + leaderboard clear into the Staff Web Dashboard.
- Added `tests/test_storage_and_battle.py` (45/45 unit tests passing); verified `piku.service` live with `data/mitu_stats.db`.

## 2026-12-22 — Phase V2-6: Hardening, 51-Test Integration Suite & Live Health Verification
- Added `tests/test_v2_integration.py` verifying all 217 voice WAVs + 121 number/time stitch WAVs + 4 SFX (22050 Hz mono PCM int16), brand/secret hygiene, live ONNX `MituBrain`, chat-to-quiz & chat-to-battle flows, and `play_wav_sequence`.
- Fixed `ASK_QUIZ` intent ordering in `main.py` so `"দুজন খেলব"` triggers 2-Player Battle before generic `"খেলব"` (`yes`) matches Solo Quiz.
- Preserved owner's live dashboard tuning in `config.yaml` (`padding_left: 22`, `voice_gain: 1.4`, `music.volume: 0.3`).
- Verified **51/51** unit & integration tests passing (`8.56s`), `piku.service` active, CPU `45.7C`, `6.4 GiB` RAM free, `23 GB` disk free, `0` USB disconnects, and all hardware (`camera_ok`, `mic_ok`, `speaker_ok`) healthy.

## 2026-12-22 — Offline Massive Multi-Turn Dialogue Engine + Chat-First / Quiz-First Dashboard Toggle
- Upgraded `brain.py` with `DialogueState` multi-turn memory: follow-up continuations (`"আরও বলো"`, `"তারপর?"`, `"হ্যাঁ বলো"`), non-repeating rotating pools (`joke`, `riddle`, `fact`, `story`), and recent-entry deduplication.
- Expanded `knowledge.yaml` from 66 to **185 entries** (**454 indexed Bangla question paraphrases**) with `followup:` chains across Robotics, Electronics, AI, Coding, Space, Physics, Biology, Bangladesh, World, Study/Careers, Emotions, Jokes, Riddles, Fun Facts, and Stories.
- Added `chat_greet` lines to `script.yaml` and synthesized all 121 new WAVs in `bn-IN-TanishaaNeural` (`ALL_338_VOICE_121_NUMBERS_AND_4_SFX_DONE`).
- Added `MituController.run_chat_first_round()` (continuous up-to-15-turn open Bangla conversation with instant jump to Solo Quiz or 2P Battle) alongside `quiz_first`, controlled live via `Mode: Chat` / `Mode: Quiz` / `Start Chat` buttons on the Staff Web Dashboard (`:8080`) and persisted to `config.yaml`.
- Verified **53/53** unit & integration tests passing and live mode switching on `:8080`.

## 2026-12-22 — Live-Log ASR Phonetic Fixes, Conversational Continuation & Faster Listen Turnaround
- Inspected live `journalctl` session logs and fixed 4 real-world gaps:
  1. Added `normalize_asr_bn()` in `skills.py`/`brain.py` for Zipformer phonetic drift (`কুইস`/`কুইচ`/`কুইছ` -> `কুইজ`, `বেটেল`/`ব্যাটল` -> `ব্যাটেল`, `রোবটিক` -> `রোবটিক্স`, `জকস`/`চোকস` -> `জোকস`) + expanded quiz triggers (`খেলি চলো`, `চলো খেলে`).
  2. Added conversational continuation handler in `brain.py` so short natural replies (`"ওকে"`, `"আচ্ছা"`, `"ঠিক আছে"`, `"হ্যাঁ"`, `"হুম"`, `"চলো"`, `"বলো"`) seamlessly continue the topic or share a fresh fun fact/joke instead of hitting fallback.
  3. Fixed `"তুমি কীভাবে কাজ করো"` routing in `knowledge.yaml` (`identity_hardware` instead of `identity_offline`).
  4. Reduced `audio.post_playback_mute_ms` (`450 -> 250`) and `music.fade_ms` (`300 -> 150`) in `config.yaml` to halve the dead gap before listening.
- Added `test_real_asr_phonetic_and_ok_continuation` regression test (54/54 tests passing) and restarted `piku.service`.

## 2026-12-22 — Self-Learning Unknown Question Queue + Online Gemini Auto-Sync (`learner.py`)
- Added `unknown_queue` SQLite table and helpers (`enqueue_unknown`, `get_pending_unknowns`, `mark_unknown_learned`, `mark_unknown_failed`, `get_queue_stats`) to `storage.py`.
- Added thread-safe `MituBrain.reload()` in `brain.py` for hot-reloading newly learned Q&As without restarting the service.
- Created `learner.py` (`MituAutoLearner`): queues unknown multi-word Bangla questions offline, syncs via Gemini REST API when online (key stored outside git in `/etc/mitu-api.env`, `chmod 640`), synthesizes `bn-IN-TanishaaNeural` WAVs, updates `knowledge.yaml`, and hot-reloads `MituBrain`.
- Added `'উইজ'`/`'উইস'`/`'খিলি'` phonetic fixes in `skills.py` so glued `'উইজখিলি'` reliably triggers Solo Quiz.
- Wired auto-queueing, background sync, and Staff Dashboard `Auto-Learn Queue` + `Sync & Learn Now (Gemini)` button into `main.py` and `dashboard.py`.
- Added `tests/test_learner.py` (57/57 unit & integration tests passing).

## 2026-12-22 — Autonomous Gemini Native-Bangla Conversation Trainer Agent (`trainer.py`)
- Created `trainer.py` (`MituConversationTrainer`): simulates realistic Bangladeshi exhibition visitors (kids, teenagers, parents) across 6 context-aware themes, probes `MituBrain`, and coaches Mitu with natural colloquial Bangladeshi Bangla replies + 5 paraphrases + keywords + automatic `bn-IN-TanishaaNeural` WAV synthesis + `MituBrain.reload()`.
- Runs automatically every 15 minutes when online & idle (safe daily cap: 24/day) and via CLI (`venv/bin/python trainer.py --count 3`).
- Wired into `main.py` and Staff Web Dashboard (`:8080`) with `Gemini Trainer` counter, `Train Now` button, and `Auto: ON/OFF` toggle.
- Added `tests/test_trainer.py` (58/58 unit & integration tests passing).

## 2026-12-22 — Creative IT Institute, Creative Juniors & WRO Knowledge + 3D Sculpted Sclera UI
- Added 22 detailed Bangla entries to `knowledge.yaml` (now **207 entries, 521 indexed phrasings**) covering Creative IT Institute (`creativeitinstitute.com`: history, founder, 37+ courses, 5 campuses, awards, scholarships), Creative Juniors (`creativejuniors.com`: Code Explorers, Robo Kids, Robotics & IoT Innovators, Young Developers with AI, Game Studio & App Inventors), and World Robot Olympiad (`WRO` / `WRO Bangladesh` / BdOSN, RoboMission, Future Innovators, Future Engineers, RoboSports).
- Added phonetic pronunciation rules (`ডব্লিউ আর ও`, `বি ডি ও এস এন`, `সি সি এন এ`, `ইউ আই ইউ এক্স`, `ভি এফ এক্স`, `এন এল পি`) and synthesized all 360 voice WAVs (`ALL_360_VOICE_121_NUMBERS_AND_4_SFX_DONE`).
- Upgraded `face.py` to **3D sculpted sclera eyes** (shaded spherical white sclera, multi-ring parallax purple iris, glossy pupil, dual animated specular catchlights, 3D breathing float, 3D shadowed eyebrows/waveform/pill) and `quiz_screen.py` with 3D beveled cards, extruded polygon shadows, and 3D countdown/star depth.
- Verified sustained > 30 FPS on real `/dev/fb0` and **58/58** tests passing.

## 2026-12-22 — Nano Banana 3D Eye, Star, Sparkle & Champion Trophy Sprites
- Generated 4 studio-lit 3D Pixar-style assets with Nano Banana and extracted clean transparent RGBA PNG sprites into `assets/eyes/`:
  - `eye_purple.png` (3D porcelain sclera + fiber-detailed glowing purple iris)
  - `eye_star.png` (3D golden & purple starry celebration eye)
  - `fx_sparkle.png` (3D iridescent magic sparkle crystal particle)
  - `fx_trophy.png` (3D metallic golden champion trophy with purple gem)
- Integrated quantized-cache real-time sprite compositing into `face.py` (with live blinking eyelids, gaze parallax, eyebrows, blush, and orbiting 3D sparkles) and `quiz_screen.py` (3D mini eyes, 3D trophy & sparkles on score/leaderboard screens).
- Verified sustained > 30 FPS on real `/dev/fb0` and **58/58** tests passing.

## 2026-12-22 — Restore Clean 2D Purple Cartoon Eyes (Remove Eyebrows & 3D Eyeball Sprites)
- Reverted `face.py` to clean, crisp 2D flat purple cartoon eyes (`(148, 62, 232)` with smooth blinks, `^ ^` smiles, soft pink blush, live waveform & Bangla subtitle pill) with **no eyebrows** and no 3D eyeball sprites per owner feedback.
- Verified UI/logo tests passing and restarted `piku.service`.

### 2026-12-22 — Smooth 2D Talking Mouth Animation & 6 Nano Banana Quiz Reveal Images
- Replaced jittery raw-loudness eye squishing/flickering eyelid in face.py speaking state with calm breathing eye sway, natural periodic blinks, and a smooth 2D animated talking mouth.
- Upgraded 6 quiz reveal illustrations in assets/images/ (tiger.png, doel.png, ilish.png, mango.png, forest.png, beach.png) to 300x200 Nano Banana 3D artwork.

### 2026-12-22 — Live 2D Eye Themes, 4 New Expressions & Pro Multi-Tab Staff Dashboard
- Added 5 live-switchable 2D eye color themes (purple, cyan, pink, orange, wro) persisted in config.yaml.
- Added 4 clean 2D expressions with zero eyebrows: love (heart eyes), cool (glossy 2D sunglasses), sleepy (floating Zzz), and confused (floating ?), plus automatic chat emotion triggers.
- Upgraded dashboard.py (:8080) to a responsive 5-tab 100% offline Control Center (Overview & Pad, Face & Themes, AI Brain & FAQ, Tuning & Health, Live Logs).

### 2026-12-22 — Mod 2: Wave-to-Wake, 3 Offline Mini-Games & Booth Promo Broadcaster
- Added lightweight Wave-to-Wake motion burst detection in vision.py + excited wave greeting (mg_wave_greet.wav).
- Added minigames.py & minigames.yaml with 3 offline Bangla mini-games (Rapid Math Challenge, Riddle Battle, Interactive Branching Story Mode) + Booth Promo Broadcaster (37 new bn-IN-TanishaaNeural WAVs).
- Added voice triggers (mode_math, mode_riddle, mode_story) in skills.py and launcher/toggle controls in dashboard.py (:8080).

### 2026-12-22 — Safe Power Off Pi Button on Staff Dashboard
- Added PIN-protected + confirmation-gated Safe Power Off Pi button in dashboard.py and poweroff_pi handler in main.py (scoped sudoers rule /etc/sudoers.d/mitu-poweroff for /usr/sbin/poweroff only).
