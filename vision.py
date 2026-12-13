"""
Offline face detection for Piku Apa using OpenCV YuNet (320x240 @ 5 fps).
Resolves camera by name (C270), tracks near-face duration and pupil gaze, and NEVER saves frames.
"""

import logging
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

import cv2

log = logging.getLogger("piku.vision")

ROOT = Path(__file__).resolve().parent
YUNET_MODEL = ROOT / "models" / "face_detection_yunet_2023mar.onnx"


def find_camera_device_by_name(name_substr: str, fallback: str = "/dev/video0") -> str:
    sys_v4l = Path("/sys/class/video4linux")
    candidates = []
    if sys_v4l.exists():
        for node in sorted(sys_v4l.iterdir(), key=lambda p: p.name):
            name_file = node / "name"
            idx_file = node / "index"
            if name_file.exists() and name_substr.lower() in name_file.read_text(errors="ignore").lower():
                idx = int(idx_file.read_text().strip()) if idx_file.exists() else 0
                candidates.append((idx, f"/dev/{node.name}"))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]
    return fallback


class VisionTracker:
    def __init__(self, cfg: dict) -> None:
        vcfg = cfg.get("vision", {})
        self.cam_name = vcfg.get("camera_name", "C270")
        self.fallback = vcfg.get("device_fallback", "/dev/video0")
        self.width = int(vcfg.get("width", 320))
        self.height = int(vcfg.get("height", 240))
        self.fps = float(vcfg.get("fps", 5))
        self.near_min_w = int(vcfg.get("near_face_min_width", 55))

        self.device_path = find_camera_device_by_name(self.cam_name, self.fallback)
        self.detector = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL),
            "",
            (self.width, self.height),
            score_threshold=0.62,
            nms_threshold=0.3,
            top_k=5,
        )

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._last_face_ts = 0.0
        self._near_since: Optional[float] = None
        self._gaze: Tuple[float, float] = (0.0, 0.0)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="PikuVision", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _loop(self) -> None:
        cap = cv2.VideoCapture(self.device_path, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        log.info("Vision started on %s (%dx%d @ %.1f fps)", self.device_path, self.width, self.height, self.fps)

        interval = 1.0 / max(1.0, self.fps)
        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                ok, frame = cap.read()
                if ok and frame is not None:
                    if frame.shape[1] != self.width or frame.shape[0] != self.height:
                        frame = cv2.resize(frame, (self.width, self.height))
                    _, faces = self.detector.detect(frame)
                    # Explicitly delete frame reference immediately; never saved anywhere
                    del frame
                    self._update_faces(faces, t0)
                elapsed = time.monotonic() - t0
                if elapsed < interval:
                    time.sleep(interval - elapsed)
        finally:
            cap.release()

    def _update_faces(self, faces, now: float) -> None:
        with self._lock:
            if faces is None or len(faces) == 0:
                # Allow 0.55s brief dropout tolerance before resetting near timer
                if now - self._last_face_ts > 0.55:
                    self._near_since = None
                    self._gaze = (0.0, 0.0)
                return

            # Pick largest face by bounding-box width
            best = max(faces, key=lambda f: float(f[2]))
            x, y, w, h = float(best[0]), float(best[1]), float(best[2]), float(best[3])
            self._last_face_ts = now

            # Normalized center -> mirrored horizontal gaze (-1..1)
            cx = (x + w * 0.5) / self.width
            cy = (y + h * 0.5) / self.height
            gx = -(cx - 0.5) * 2.0
            gy = (cy - 0.5) * 2.0
            self._gaze = (max(-1.0, min(1.0, gx)), max(-1.0, min(1.0, gy)))

            if w >= self.near_min_w:
                if self._near_since is None:
                    self._near_since = now
            else:
                if now - self._last_face_ts > 0.55:
                    self._near_since = None

    def has_face_recently(self, max_age: float = 1.2) -> bool:
        with self._lock:
            return (time.monotonic() - self._last_face_ts) <= max_age

    def near_duration(self) -> float:
        with self._lock:
            if self._near_since is None:
                return 0.0
            return max(0.0, time.monotonic() - self._near_since)

    def reset_near(self) -> None:
        with self._lock:
            self._near_since = None

    def get_gaze(self) -> Tuple[float, float]:
        with self._lock:
            return self._gaze
