"""Optional staff USB keypad/keyboard reader via evdev (never reads touch panel)."""

import logging
import queue
import threading
from typing import Optional, Tuple

import evdev
from evdev import ecodes

log = logging.getLogger("mitu.keypad")

KEY_MAP = {
    ecodes.KEY_1: ("answer", 0),
    ecodes.KEY_KP1: ("answer", 0),
    ecodes.KEY_2: ("answer", 1),
    ecodes.KEY_KP2: ("answer", 1),
    ecodes.KEY_3: ("answer", 2),
    ecodes.KEY_KP3: ("answer", 2),
    ecodes.KEY_Y: ("yes", None),
    ecodes.KEY_4: ("yes", None),
    ecodes.KEY_KP4: ("yes", None),
    ecodes.KEY_N: ("no", None),
    ecodes.KEY_5: ("no", None),
    ecodes.KEY_KP5: ("no", None),
    ecodes.KEY_0: ("reset", None),
    ecodes.KEY_KP0: ("reset", None),
}


def find_keyboards() -> list[evdev.InputDevice]:
    found = []
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
            name_low = dev.name.lower()
            # Never touch ADS7846 or HDMI CEC devices
            if "ads7846" in name_low or "touch" in name_low or "hdmi" in name_low:
                dev.close()
                continue
            caps = dev.capabilities()
            keys = set(caps.get(ecodes.EV_KEY, []))
            if (ecodes.KEY_1 in keys or ecodes.KEY_KP1 in keys) and (ecodes.KEY_0 in keys or ecodes.KEY_KP0 in keys):
                found.append(dev)
            else:
                dev.close()
        except Exception:
            continue
    return found


class StaffKeypad:
    """Non-blocking background reader for optional USB numpad/keyboard."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._q: queue.Queue[Tuple[str, Optional[int]]] = queue.Queue()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._devices: list[evdev.InputDevice] = []

    def start(self) -> None:
        if not self.enabled:
            return
        self._devices = find_keyboards()
        for dev in self._devices:
            log.info("Staff keypad attached: %s (%s)", dev.name, dev.path)
            t = threading.Thread(target=self._reader, args=(dev,), daemon=True)
            t.start()
            self._threads.append(t)

    def _reader(self, dev: evdev.InputDevice) -> None:
        try:
            for event in dev.read_loop():
                if self._stop.is_set():
                    break
                if event.type == ecodes.EV_KEY and event.value == 1:  # key down
                    mapped = KEY_MAP.get(event.code)
                    if mapped is not None:
                        self._q.put(mapped)
        except Exception as e:
            log.debug("Keypad %s closed: %s", dev.path, e)

    def push(self, action: str, value: Optional[int] = None) -> None:
        """Inject a virtual staff event (e.g. from the offline web dashboard)."""
        self._q.put((action, value))

    def poll(self) -> Optional[Tuple[str, Optional[int]]]:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None

    def clear(self) -> None:
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

    def close(self) -> None:
        self._stop.set()
        for dev in self._devices:
            try:
                dev.close()
            except Exception:
                pass
