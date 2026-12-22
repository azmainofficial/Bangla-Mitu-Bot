import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
import yaml

from dashboard import StaffDashboardServer, load_dashboard_pin
from keypad import StaffKeypad


class TestOfflineDashboard(unittest.TestCase):
    def test_load_pin_from_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ef = Path(tmp) / "mitu.env"
            ef.write_text("# comment\nMITU_DASHBOARD_PIN=9876\n", encoding="utf-8")
            self.assertEqual(load_dashboard_pin(ef), "9876")

    def test_virtual_keypad_push_and_poll(self):
        kp = StaffKeypad(enabled=False)
        kp.push("answer", 1)
        kp.push("reset", None)
        self.assertEqual(kp.poll(), ("answer", 1))
        self.assertEqual(kp.poll(), ("reset", None))
        self.assertIsNone(kp.poll())

    def test_http_endpoints_pin_control_tuning_and_faq(self):
        with tempfile.TemporaryDirectory() as tmp:
            kb = Path(tmp) / "knowledge.yaml"
            kb.write_text(yaml.safe_dump({"entries": [], "fallbacks": ["fb"]}, allow_unicode=True), encoding="utf-8")
            actions = []
            tunings = []

            srv = StaffDashboardServer(
                get_status_fn=lambda: {"state": "IDLE", "paused": False, "music_enabled": True, "hardware": {"camera_ok": True, "mic_ok": True, "speaker_ok": True}},
                on_control_fn=lambda a: (actions.append(a), {"ok": True, "message": a})[1],
                on_tuning_fn=lambda t: (tunings.append(t), {"ok": True, "tuning": t})[1],
                kb_path=kb,
                host="127.0.0.1",
                port=18089,
                pin="4321",
            )
            srv.start()
            try:
                base = "http://127.0.0.1:18089"
                t0 = time.monotonic()
                html = urllib.request.urlopen(f"{base}/", timeout=2).read().decode("utf-8")
                load_ms = (time.monotonic() - t0) * 1000
                self.assertIn("Mitu Bot v2", html)
                self.assertLess(load_ms, 200.0)

                # Unauthorized control POST -> 401
                req_bad = urllib.request.Request(
                    f"{base}/api/control",
                    data=json.dumps({"action": "reset"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Mitu-Pin": "0000"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_bad, timeout=2)
                self.assertEqual(ctx.exception.code, 401)

                # Authorized control POST -> < 100ms
                t1 = time.monotonic()
                req_ok = urllib.request.Request(
                    f"{base}/api/control",
                    data=json.dumps({"action": "answer_2"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Mitu-Pin": "4321"},
                    method="POST",
                )
                resp = json.loads(urllib.request.urlopen(req_ok, timeout=2).read().decode("utf-8"))
                self.assertTrue(resp["ok"])
                self.assertEqual(actions, ["answer_2"])
                self.assertLess((time.monotonic() - t1) * 1000, 100.0)

                # Authorized FAQ add
                req_faq = urllib.request.Request(
                    f"{base}/api/faq",
                    data=json.dumps({"id": "booth_test", "question": "বুথ কোথায়?", "answer": "দ্বিতীয় তলায়!"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Mitu-Pin": "4321"},
                    method="POST",
                )
                fresp = json.loads(urllib.request.urlopen(req_faq, timeout=2).read().decode("utf-8"))
                self.assertTrue(fresp["ok"])
                saved = yaml.safe_load(kb.read_text(encoding="utf-8"))
                self.assertEqual(len(saved["entries"]), 1)
                self.assertEqual(saved["entries"][0]["id"], "booth_test")
            finally:
                srv.stop()


if __name__ == "__main__":
    unittest.main()
