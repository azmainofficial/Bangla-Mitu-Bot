<p align="center">
  <img src="assets/banner.svg" alt="Mitu Bot v2 Animated Banner" width="100%"/>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-a855f7?style=for-the-badge" alt="MIT License"/></a>
  <img src="https://img.shields.io/badge/Platform-Raspberry%20Pi%204B-c51a4a?style=for-the-badge&logo=raspberrypi&logoColor=white" alt="Raspberry Pi 4B"/>
  <img src="https://img.shields.io/badge/Python-3.12-3776ab?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12"/>
  <img src="https://img.shields.io/badge/Language-Bangla%20(bn--BD)-006a4e?style=for-the-badge" alt="Bangla"/>
  <img src="https://img.shields.io/badge/Tests-57%20Passing-22c55e?style=for-the-badge" alt="57 Tests Passing"/>
</p>

**Mitu Bot v2** is a 100% offline Bangladeshi Bangla interactive conversational & quiz robot running on a **Raspberry Pi 4B**, created for **Creative Juniors** exhibitions and STEM workshops. It combines real-time streaming Bangla speech recognition, a zero-LLM instant semantic dialogue brain, expressive 40+ FPS animated purple cartoon eyes on a 3.5" SPI display, 2-Player Battle mode, privacy-safe SQLite analytics, an offline Staff Web Dashboard, and an automatic online Gemini self-learning queue.

---

## ✨ Key Features

- **⚡ Ultra-Low-Latency Streaming Bangla ASR (`audio.py`):** Real-time frame-by-frame `sherpa-onnx` streaming Zipformer (`streaming-zipformer-bn-vosk`) + Silero VAD hybrid (`< 0.25 s` post-speech latency), with Bangla phonetic drift normalization and echo-safe single-stream audio mixing (`MituMixer`).
- **🧠 Zero-LLM Instant Multi-Turn Bangla Brain (`brain.py` + `knowledge.yaml` + `skills.py`):**
  - **185+ Bangla topics (456+ indexed paraphrases)** powered by INT8 `paraphrase-multilingual-MiniLM-L12-v2` ONNX + IDF-weighted Bangla lexical grounding (`~45 ms` per query, `0%` out-of-scope false positives).
  - **Stateful multi-turn memory (`DialogueState`):** supports natural follow-ups (*"আরও বলো"*, *"তারপর?"*, *"ওকে"*, *"আচ্ছা"*) and non-repeating Joke, Riddle, Fun Fact, and Story pools.
  - **Offline Dynamic Skills (`< 1 ms`):** Bangla arithmetic solver (`0–100`), live offline clock & weekday reader using 121 stitched number/time WAVs, and instant voice mode switching (*"কুইজ খেলি"*, *"দুজন খেলব"*, *"বিদায়"*).
- **🔄 Self-Learning Unknown-Question Queue (`learner.py`):**
  - When offline and asked an unknown question, Mitu queues it in SQLite (`unknown_queue`).
  - Whenever internet is available (5-min background loop or Dashboard **`Sync & Learn Now`**), `learner.py` asks Gemini for a structured Bangla Q&A, synthesizes its `bn-IN-TanishaaNeural` WAV, appends it to `knowledge.yaml`, and hot-reloads `MituBrain` so future visitors get instant offline answers forever.
- **💜 Next-Gen 40+ FPS Animated UI (`face.py` + `quiz_screen.py` + `fb.py`):**
  - Expressive purple cartoon eyes with animated eyebrows, pink cheek blush, sparkle glint, and YuNet webcam face-gaze tracking directly on `/dev/fb0` (`34–44 FPS`).
  - Live 13-bar audio waveform, 1-line Bangla subtitle pill, smooth **10-second circular countdown ring**, slide-in question cards, golden trophy + confetti score screens, and Top-5 Daily Leaderboard rotation.
- **🎮 Exhibition Modes & Privacy-Safe Analytics (`main.py` + `storage.py`):**
  - **Chat-First** (open back-and-forth conversation) & **Quiz-First** modes — switchable live from the web dashboard.
  - **1P Solo Quiz** (42 Bangla questions across GK, Science, Robotics, Math & drawn shapes) and **2-Player Battle Mode** (Team 1 Purple vs Team 2 Teal + sudden-death tie-breaker).
  - Local SQLite (`data/mitu_stats.db`) stores only anonymous session counters & scores — **zero camera frames or audio recordings are ever saved**.
- **📱 100% Offline Staff Web Dashboard (`dashboard.py` on `:8080`):**
  - Mobile-first PIN-protected control pad (`Start Chat`, `Start Quiz`, `2P Battle`, `Mode: Chat/Quiz`, `Attract`, `1/2/3`, `Yes/No`, `Reset`, `Pause`, `Music`, `Sync & Learn Now`), live hardware/CPU/RAM telemetry, live USB-safe tuning sliders, and Quick FAQ editor.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    CAM["Logitech C270 Camera<br/>320x240 @ 5 FPS"] --> YUNET["YuNet Face Tracker<br/>(vision.py)"]
    MIC["C270 USB Mic<br/>48kHz -> 16kHz HPF"] --> VAD["Silero VAD + Streaming Zipformer<br/>(audio.py)"]
    VAD --> BRAIN["MituBrain v3<br/>Skills + Multi-Turn + MiniLM INT8<br/>(brain.py / skills.py)"]
    YUNET --> CTRL["MituController & Runtime<br/>Chat-First / Quiz-First / 2P Battle<br/>(main.py)"]
    BRAIN --> CTRL
    CTRL --> MIX["MituMixer 22050Hz<br/>Voice + SFX + Ambient Music + 150Hz HPF"]
    MIX --> SPK["3.5mm Powered Speaker"]
    CTRL --> UI["EyeFace & QuizScreen<br/>(40+ FPS Direct /dev/fb0)"]
    UI --> LCD["3.5 inch SPI ILI9486 Display"]
    CTRL <--> DB["SQLite Analytics & Unknown Queue<br/>(storage.py)"]
    DB <--> LEARN["Online Gemini Auto-Learner<br/>(learner.py)"]
    DASH["Offline Staff Web Dashboard :8080<br/>(dashboard.py)"] <--> CTRL
```

---

## 📦 Bill of Materials (BOM)

| # | Component | Specification / Model | Qty | Purpose & Notes |
|---|-----------|----------------------|-----|-----------------|
| 1 | **Single-Board Computer** | Raspberry Pi 4 Model B (8 GB RAM) | 1 | Runs all 4 ONNX models (Zipformer, Silero VAD, YuNet, MiniLM INT8) + SPI UI + Dashboard |
| 2 | **Display** | 3.5" SPI TFT LCD (`ILI9486`, 320×480) | 1 | Direct `/dev/fb0` framebuffer UI (touch panel is NOT required / disabled) |
| 3 | **Webcam + Microphone** | Logitech C270 HD USB Webcam | 1 | Face detection & gaze tracking (`320×240`) + 48 kHz mono USB microphone |
| 4 | **Speaker** | 3.5mm Powered Mini Speaker | 1 | Connected to Pi 3.5mm jack (`Headphones` ALSA card); protected by 150 Hz HPF |
| 5 | **Power Supply** | Official 5V 3A USB-C PSU | 1 | Stable power for Pi 4 + C270 + SPI screen (use separate USB power for speaker if very loud) |
| 6 | **Storage** | 32 GB Class 10 / A2 microSD Card (+1 spare) | 2 | OS, Python venv, ONNX models, 338+ WAV clips, SQLite stats; spare card for backup clone |
| 7 | **Cooling** | Aluminum Heatsink + 5V Fan (or Armor Case) | 1 | Keeps Pi 4 around `42–48 °C` during 8-hour continuous exhibitions |
| 8 | **Staff Keypad *(Optional)*** | Standard USB Numpad / Mini Keyboard | 1 | Hardware fallback (`1/2/3`, `Yes/No`, `0=Reset`) via `evdev` |
| 9 | **Enclosure** | Custom 3D-Printed Robot Head / Stand | 1 | *3D CAD / STL models will be added soon in `hardware/3d-models/`* |

---

## 🔧 Hardware Configuration

### 1. Operating System & Display (`/dev/fb0`)
- **OS:** Ubuntu 24.04.5 LTS Server (`aarch64`, `multi-user.target` — no desktop X11/Wayland overhead).
- **SPI Display Driver:** `ili9486drmfb` exposing `/dev/fb0` at `320×480 @ 32bpp` (`BGRA`).
- **Orientation & Bezel Padding (`config.yaml`):**
  - Rendered at `480×320` landscape and rotated via `ROTATE_90` in `fb.py`.
  - Configurable `display.padding_left: 22` shifts and scales the frame cleanly away from the 3D-printed case bezel.
  - Dirty-row span blitting sustains **34–44 FPS** over 18 MHz SPI.
  - Framebuffer console cursor blink disabled in `deploy/piku.service`.

### 2. Audio & USB Power-Rail Protection
- **Microphone:** Logitech C270 USB Audio (`48 kHz` capture → `scipy.signal.resample_poly` `16 kHz` → `100 Hz` high-pass filter → Silero VAD + streaming Zipformer).
- **Speaker Output (`Headphones` 3.5mm jack):**
  - Single persistent `22050 Hz` output mixer (`MituMixer`) blends voice (`bn-IN-TanishaaNeural`), procedural SFX, and CC0 ambient background music (`ambient_loop.wav`, ducks to 25% while speaking, fades to digital `0.0` before listening).
  - **Critical USB Brown-Out Protection:** If a USB-powered speaker shares the Pi 4's 1.2A USB rail with the C270 webcam, deep bass spikes can trip USB disconnects. Mitu Bot applies a **150 Hz 2nd-order Butterworth high-pass filter** on speaker output, keeps ALSA `Headphones` `PCM` at **`94%` (`-2.38 dB`)**, and caps dashboard `voice_gain` at **`1.45`**.

### 3. Vision & Input
- **Camera:** OpenCV `/dev/video0` (`320×240 @ 5 FPS`) running `face_detection_yunet_2023mar.onnx` for visitor arrival (`near_face_min_width: 48`, `near_hold_sec: 1.0`) and smooth eye-gaze tracking.
- **Keypad:** Optional USB keypad via `evdev` (`keypad.py`), explicitly ignoring `ADS7846` touch controllers and HDMI-CEC devices.

---

## 🚀 Quick Setup on Raspberry Pi 4B

```bash
# 1. Clone repository
git clone https://github.com/azmainofficial/Bangla-Mitu-Bot.git ~/piku
cd ~/piku

# 2. System packages (audio, fonts, ffmpeg, build tools)
sudo apt update && sudo apt install -y \
  python3-venv python3-dev gcc linux-libc-dev \
  ffmpeg libportaudio2 alsa-utils fonts-noto-core fonts-noto-extra

# 3. Python virtual environment & dependencies
python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt

# 4. Download offline ONNX models into ~/piku/models/
mkdir -p models/embedder
# - models/sherpa-onnx-streaming-zipformer-bn-vosk-2026-02-09/ (encoder/decoder/joiner/tokens)
# - models/silero_vad.onnx
# - models/face_detection_yunet_2023mar.onnx
# - models/embedder/model_quantized.onnx & tokenizer.json (Xenova/paraphrase-multilingual-MiniLM-L12-v2)

# 5. Configure secrets strictly OUTSIDE git
echo "MITU_DASHBOARD_PIN=2026" | sudo tee /etc/mitu-dashboard.env
echo "GEMINI_API_KEY=your_key_here" | sudo tee /etc/mitu-api.env
sudo chown root:$USER /etc/mitu-dashboard.env /etc/mitu-api.env
sudo chmod 640 /etc/mitu-dashboard.env /etc/mitu-api.env

# 6. Synthesize all offline Bangla voice clips (bn-IN-TanishaaNeural)
venv/bin/python generate_voice.py

# 7. Run the full 57-test verification suite
venv/bin/python -m unittest discover -s tests -v

# 8. Install & enable systemd service
sudo cp deploy/piku.service /etc/systemd/system/piku.service
sudo systemctl daemon-reload
sudo systemctl enable --now piku.service
```

---

## 📱 Staff Web Dashboard

Open **`http://<pi-ip>:8080`** from any phone or laptop on the same Wi-Fi/hotspot (100% offline, zero external CDNs):
- Unlock controls with your Staff PIN from `/etc/mitu-dashboard.env`.
- Switch live between **`Mode: Chat`** (open multi-turn Bangla conversation) and **`Mode: Quiz`** (classic exhibition quiz).
- Trigger **`Start Chat`**, **`Start Quiz`**, **`2P Battle`**, **`Attract`**, **`Option 1/2/3`**, **`Yes/No`**, **`Reset Idle`**, **`Pause`**, **`Music ON/OFF`**, or **`Sync & Learn Now (Gemini)`**.
- Adjust `voice_gain`, `music_volume`, `padding_left`, and `silence_timeout_sec` live with automatic persistence to `config.yaml`.

---

## 🖨️ 3D Models & Enclosure

> **Coming Soon:** Printable STL/STEP enclosure files for the Raspberry Pi 4B + 3.5" SPI display + Logitech C270 head mount will be added in `hardware/3d-models/`.

---

## 📁 Project Structure

```text
Bangla-Mitu-Bot/
├── main.py              # Runtime orchestrator, Chat-First/Quiz-First/2P Battle state machine & watchdog
├── audio.py             # Streaming Zipformer ASR, Silero VAD, MituMixer & 150Hz speaker HPF
├── brain.py             # Hybrid MiniLM INT8 ONNX + IDF Bangla lexical brain + DialogueState memory
├── skills.py            # Offline Bangla math solver, live clock/day, ASR normalizer & mode router
├── learner.py           # Offline unknown-question queue + online Gemini auto-sync & hot-reload
├── vision.py            # YuNet webcam face detection & gaze tracking
├── face.py              # Purple cartoon eyes (eyebrows, blush, waveform, Bangla subtitle pill)
├── quiz_screen.py       # 10s countdown ring, slide-in cards, 2P battle header, trophy & leaderboard
├── fb.py                # Fast dirty-row /dev/fb0 mmap blitter with left bezel padding
├── dashboard.py         # Offline aiohttp Staff Web Dashboard (:8080)
├── storage.py           # Privacy-safe SQLite analytics, leaderboard & unknown_queue
├── keypad.py            # Optional USB numpad (evdev) + virtual dashboard event injection
├── intents.py           # Bangla yes/no & option matching with phonetic homophone fixes
├── generate_voice.py    # Resumable SHA-256 manifest voice & SFX generator (bn-IN-TanishaaNeural)
├── knowledge.yaml       # 185+ offline Bangla Q&A entries with multi-turn follow-up chains
├── script.yaml          # 42-question Bangla quiz bank + greeting, battle & attract scripts
├── config.yaml          # Display, audio, music, vision, conversation & dashboard configuration
├── deploy/piku.service  # Production systemd unit
├── assets/              # Animated README banner, logo, quiz images & CC0 ambient music loop
└── tests/               # 57 automated unit & integration tests
```

---

## 📄 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
