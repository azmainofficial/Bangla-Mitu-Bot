"""
Offline face detection (OpenCV YuNet, 320x240 @ 5 fps). Camera found by name;
recovers automatically when the webcam is unplugged and plugged back. Frames are never saved.
"""

import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

import cv2

log = logging.getLogger("mitu.vision")

ROOT = Path(__file__).resolve().parent
YUNET_MODEL = ROOT / "models" / "face_detection_yunet_2023mar.onnx"


def find_camera_device_by_name(name_substr: str) -> Optional[str]:
    sys_v4l = Path("/sys/class/video4linux")
    candidates = []
    if sys_v4l.exists():
        for node in sys_v4l.iterdir():
            name_file = node / "name"
            idx_file = node / "index"
            try:
                if name_file.exists() and name_substr.lower() in name_file.read_text(errors="ignore").lower():
                    idx = int(idx_file.read_text().strip()) if idx_file.exists() else 0
                    candidates.append((idx, f"/dev/{node.name}"))
            except OSError:
                continue
    if candidates:
        candidates.sort()
        return candidates[0][1]
    return None


class VisionTracker:
    def __init__(self, cfg: dict) -> None:
        vcfg = cfg.get("vision", {})
        self.cam_name = vcfg.get("camera_name", "C270")
        self.width = int(vcfg.get("width", 320))
        self.height = int(vcfg.get("height", 240))
        self.fps = float(vcfg.get("fps", 5))
        self.near_min_w = int(vcfg.get("near_face_min_width", 48))

        self.device_path: Optional[str] = None
        self.camera_ok = False
        self.detector = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL), "", (self.width, self.height),
            score_threshold=0.62, nms_threshold=0.3, top_k=5,
        )

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_face_ts = 0.0
        self._near_since: Optional[float] = None
        self._gaze: Tuple[float, float] = (0.0, 0.0)
        # Wave-to-Wake lightweight motion burst state (never stores frames)
        self._prev_tiny = None
        self._wave_streak = 0
        self._wave_ts = 0.0
        self._wave_cooldown_until = 0.0
        self.wave_enabled = bool(vcfg.get("wave_to_wake", True))

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="MituVision", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    def _open(self):
        path = find_camera_device_by_name(self.cam_name)
        if path is None:
            return None
        cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap.release()
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.device_path = path
        return cap

    def _mark_lost(self, reason: str) -> None:
        if self.camera_ok:
            log.warning("Camera lost (%s) -> retrying", reason)
        self.camera_ok = False
        with self._lock:
            self._near_since = None
            self._gaze = (0.0, 0.0)

    def _loop(self) -> None:
        interval = 1.0 / max(1.0, self.fps)
        cap = None
        fails = 0
        while not self._stop.is_set():
            if cap is None:
                cap = self._open()
                if cap is None:
                    self._mark_lost("not found")
                    time.sleep(2.0)
                    continue
                fails = 0
                log.info("Vision opened %s (%dx%d @ %.1f fps)", self.device_path, self.width, self.height, self.fps)

            t0 = time.monotonic()
            if self.device_path and not os.path.exists(self.device_path):
                cap.release()
                cap = None
                self._mark_lost("device removed")
                continue

            ok, frame = cap.read()
            if not ok or frame is None:
                fails += 1
                if fails >= 6:
                    cap.release()
                    cap = None
                    self._mark_lost("read failures")
                time.sleep(0.2)
                continue

            fails = 0
            if not self.camera_ok:
                log.info("Camera OK on %s", self.device_path)
            self.camera_ok = True
            if frame.shape[1] != self.width or frame.shape[0] != self.height:
                frame = cv2.resize(frame, (self.width, self.height))
            _, faces = self.detector.detect(frame)
            if self.wave_enabled:
                self._update_wave(frame, t0)
            del frame  # never stored
            self._update_faces(faces, t0)

            elapsed = time.monotonic() - t0
            if elapsed < interval:
                time.sleep(interval - elapsed)
        if cap is not None:
            cap.release()

    def _update_faces(self, faces, now: float) -> None:
        with self._lock:
            if faces is None or len(faces) == 0:
                if now - self._last_face_ts > 0.55:
                    self._near_since = None
                    self._gaze = (0.0, 0.0)
                return
            best = max(faces, key=lambda f: float(f[2]))
            x, y, w, h = float(best[0]), float(best[1]), float(best[2]), float(best[3])
            self._last_face_ts = now
            cx = (x + w * 0.5) / self.width
            cy = (y + h * 0.5) / self.height
            self._gaze = (max(-1.0, min(1.0, -(cx - 0.5) * 2.0)), max(-1.0, min(1.0, (cy - 0.5) * 2.0)))
            if w >= self.near_min_w:
                if self._near_since is None:
                    self._near_since = now
            else:
                self._near_since = None

    def has_face_recently(self, max_age: float = 1.2) -> bool:
        with self._lock:
            return (time.monotonic() - self._last_face_ts) <= max_age

    def near_duration(self) -> float:
        with self._lock:
            return 0.0 if self._near_since is None else max(0.0, time.monotonic() - self._near_since)

    def reset_near(self) -> None:
        with self._lock:
            self._near_since = None

    def get_gaze(self) -> Tuple[float, float]:
        with self._lock:
            return self._gaze

    def _update_wave(self, frame, now: float) -> None:
        """Detect a hand wave motion burst (2+ consecutive active frames at 5 fps)."""
        try:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            tiny = cv2.resize(gray, (80, 60), interpolation=cv2.INTER_AREA)
            tiny = cv2.GaussianBlur(tiny, (5, 5), 0)
        except Exception:
            return
        if self._prev_tiny is None:
            self._prev_tiny = tiny
            return
        diff = cv2.absdiff(tiny, self._prev_tiny)
        self._prev_tiny = tiny
        changed = float((diff > 28).sum()) / float(diff.size)
        if 0.06 <= changed <= 0.48:
            self._wave_streak += 1
            if self._wave_streak >= 2 and now >= self._wave_cooldown_until:
                with self._lock:
                    self._wave_ts = now
                self._wave_cooldown_until = now + 6.0
                self._wave_streak = 0
                log.info("Wave-to-Wake detected (motion=%.1f%%)", changed * 100.0)
        else:
            self._wave_streak = 0

    def consume_wave(self, max_age_sec: float = 1.8) -> bool:
        """Return True once if a hand wave was recently detected."""
        now = time.monotonic()
        with self._lock:
            if self._wave_ts > 0.0 and (now - self._wave_ts) <= max_age_sec:
                self._wave_ts = 0.0
                return True
            return False
