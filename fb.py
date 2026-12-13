"""Fast mmap framebuffer blitter for 3.5" SPI ILI9486 (/dev/fb0)."""

import mmap
import os
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image


class Framebuffer:
    def __init__(self, device: str = "/dev/fb0", rotation: str = "ROTATE_90") -> None:
        self.device = device
        self.rotation = rotation
        sysfs = Path("/sys/class/graphics") / Path(device).name
        self.fb_w, self.fb_h = map(int, (sysfs / "virtual_size").read_text().strip().split(","))
        self.bpp = int((sysfs / "bits_per_pixel").read_text().strip())
        self.stride = int((sysfs / "stride").read_text().strip())
        self.size = self.stride * self.fb_h

        self._fd = os.open(device, os.O_RDWR)
        self._mm = mmap.mmap(self._fd, self.size, mmap.MAP_SHARED, mmap.PROT_WRITE | mmap.PROT_READ)
        self._fb_view = np.frombuffer(self._mm, dtype=np.uint8).reshape((self.fb_h, self.fb_w, 4))
        self._prev: Optional[np.ndarray] = None

    def _to_bgra(self, img: Image.Image) -> np.ndarray:
        arr = np.asarray(img, dtype=np.uint8)
        if self.rotation == "ROTATE_90":
            # PIL ROTATE_90 = 90 deg CCW -> np.rot90(k=1)
            arr = np.rot90(arr, k=1)
        elif self.rotation == "ROTATE_270":
            arr = np.rot90(arr, k=3)
        elif self.rotation == "ROTATE_180":
            arr = np.rot90(arr, k=2)

        bgra = np.empty((self.fb_h, self.fb_w, 4), dtype=np.uint8)
        bgra[:, :, 0] = arr[:, :, 2]
        bgra[:, :, 1] = arr[:, :, 1]
        bgra[:, :, 2] = arr[:, :, 0]
        bgra[:, :, 3] = 255
        return bgra

    def blit(self, img: Image.Image, force_full: bool = False) -> None:
        """Write only changed row span to /dev/fb0 mmap to save SPI bandwidth."""
        bgra = self._to_bgra(img)
        if force_full or self._prev is None:
            self._fb_view[:, :, :] = bgra
            self._prev = bgra.copy()
            return

        diff_rows = np.any(bgra != self._prev, axis=(1, 2))
        if not np.any(diff_rows):
            return
        idx = np.flatnonzero(diff_rows)
        y0, y1 = int(idx[0]), int(idx[-1]) + 1
        self._fb_view[y0:y1, :, :] = bgra[y0:y1, :, :]
        self._prev[y0:y1, :, :] = bgra[y0:y1, :, :]

    def clear(self) -> None:
        self._fb_view.fill(0)
        self._prev = np.zeros_like(self._fb_view)

    def close(self) -> None:
        self._fb_view = None
        try:
            self._mm.close()
        finally:
            os.close(self._fd)
