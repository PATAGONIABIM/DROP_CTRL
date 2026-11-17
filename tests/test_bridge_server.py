"""Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y `web/`."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.xap_hid import (  # noqa: E402
    LED_COUNT,
    LED_REGIONS,
    RGB_MATRIX_MAX_VAL,
    CtrlV2XapClient,
    XapDeviceNotFoundError,
)
from test_xap_hid import FakeXapTransport  # noqa: E402


class TestBridgeServer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        (self.profiles_dir / "system_settings.local.json").write_text(
            json.dumps({"startup_lighting": {"enabled": False}}),
            encoding="utf-8",
        )
        self.transport = FakeXapTransport()
        self.state = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: {
                "vid": 0x359B,
                "pid": 0x0009,
                "version": 0x0200,
                "usage_page": 0xFF51,
                "usage": 0x0058,
            },
            all_interfaces_probe=lambda *_args: [],
            profiles_dir=self.profiles_dir,
        )
        self.server = CtrlBridgeServer(
            self.state,
            host="127.0.0.1",
            port=0,
            auth_token="",
            poll_interval_s=0.0,
        )
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2.0)
        self._tmp.cleanup()

    def _get_json(self, path: str) -> tuple[int, dict]:
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def _post_json(
        self, path: str, body: dict, headers: dict[str, str] | None = None
    ) -> tuple[int, dict]:
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers=req_headers,
            method="POST",
        )
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_static_hub_css_js_and_path_traversal_guard(self) -> None:
        with urlopen(f"http://127.0.0.1:{self.port}/", timeout=3.0) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("text/html", res.headers["Content-Type"])
            html = res.read().decode("utf-8")
            for required_token in (
                "#deviceStatus".lstrip("#"),
                "btnApply",
                "btnStop",
                "logBody",
                "statLeds",
                "statMaxPwm",
                "kbd-grid",
                "topbar",
                "stat-card",
            ):
                self.assertIn(required_token, html)
            self.assertNotIn("<style", html.lower())
            self.assertNotIn("style=", html.lower())

        with urlopen(f"http://127.0.0.1:{self.port}/style.css", timeout=3.0) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("text/css", res.headers["Content-Type"])
            css = res.read().decode("utf-8")
            self.assertIn("max-width: none", css)
            self.assertIn("cqi", css)
            self.assertIn("@media (min-width: 1600px)", css)

        with urlopen(f"http://127.0.0.1:{self.port}/core.js", timeout=3.0) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("javascript", res.headers["Content-Type"])

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3.0)
        conn.request("GET", "/../src/config.py")
        resp = conn.getresponse()
        resp.read()
        conn.close()
        self.assertIn(resp.status, (403, 404))

    def test_status_layout_and_overlay_apply_stop_ram_only(self) -> None:
        code, health = self._get_json("/api/health")
        self.assertEqual(code, 200)
        self.assertEqual(health["status"], "ok")

        code, status = self._get_json("/api/status?refresh=1")
        self.assertEqual(code, 200)
        self.assertTrue(status["connected"])
        self.assertEqual(status["qmk"]["version"], "0.25.17")
        self.assertTrue(status["keyboard"]["rgb_overlay_supported"])

        code, layout = self._get_json("/api/layout")
        self.assertEqual(code, 200)
        self.assertEqual(layout["led_count"], LED_COUNT)
        self.assertEqual(len(layout["leds"]), LED_COUNT)
        cw = layout["canvas_units"]["width"]
        ch = layout["canvas_units"]["height"]
        leds = layout["leds"]
        for i, a in enumerate(leds):
            self.assertGreaterEqual(a["x"], 0.0)
            self.assertGreaterEqual(a["y"], 0.0)
            self.assertLessEqual(a["x"] + a["w"], cw)
            self.assertLessEqual(a["y"] + a["h"], ch)
            for b in leds[i + 1 :]:
                intersects = (
                    a["x"] < b["x"] + b["w"]
                    and a["x"] + a["w"] > b["x"]
                    and a["y"] < b["y"] + b["h"]
                    and a["y"] + a["h"] > b["y"]
                )
                self.assertFalse(intersects, f"Solapamiento geometrico entre LED {a['led']} y {b['led']}")

        # Modo ESTANDAR limita canal a RGB_MATRIX_MAX_VAL (191) en el patron diagnostico
        code, applied = self._post_json(
            "/api/overlay/apply",
            {"layer": 0, "preset": "diagnostic", "brightness_mode": "ESTANDAR"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(applied["pixels"][0], [RGB_MATRIX_MAX_VAL, RGB_MATRIX_MAX_VAL, RGB_MATRIX_MAX_VAL, 255])
        self.assertTrue(self.transport.layer_enables[0])
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Modo BOOST habilita 255 PWM lineal sin escrituras EEPROM
        code, boosted = self._post_json(
            "/api/overlay/apply",
            {
                "layer": 0,
                "preset": "zone",
                "zone": "wasd",
                "color": "#ff0080",
                "brightness_mode": "BOOST",
                "clear_others": True,
            },
        )
        self.assertEqual(code, 200)
        for wasd_idx in LED_REGIONS["wasd"]:
            self.assertEqual(boosted["pixels"][wasd_idx], [255, 0, 128, 255])
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Stop restaura snapshot previo en RAM
        code, stopped = self._post_json("/api/overlay/stop", {"layer": 0})
        self.assertEqual(code, 200)
        self.assertEqual(stopped["action"], "restored_snapshot")
        self.assertFalse(self.transport.layer_enables[0])
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_sse_stream_delivers_hello_and_overlay_update(self) -> None:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4.0)
        conn.request("GET", "/api/events")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        self.assertIn("text/event-stream", resp.headers["Content-Type"])

        events_seen: list[str] = []
        # Lee las primeras lineas hasta completar `event: hello`
        while len(events_seen) < 1:
            line = resp.fp.readline().decode("utf-8", "replace")
            if line.startswith("event: "):
                events_seen.append(line.strip())

        self._post_json(
            "/api/overlay/apply",
            {"layer": 0, "preset": "zone", "zone": "arrows", "color": "#00ffaa"},
        )

        # Consume hasta ver `event: overlay_updated`
        for _ in range(30):
            line = resp.fp.readline().decode("utf-8", "replace")
            if line.startswith("event: "):
                events_seen.append(line.strip())
                if "event: overlay_updated" in events_seen:
                    break
        conn.close()

        self.assertIn("event: hello", events_seen)
        self.assertIn("event: overlay_updated", events_seen)


class TestBridgeSecurityAndDisconnectedState(unittest.TestCase):
    def test_token_required_and_disconnected_returns_503(self) -> None:
        def fail_connect() -> CtrlV2XapClient:
            raise XapDeviceNotFoundError("Sin dispositivo")

        state = BridgeState(
            client_factory=fail_connect,
            interface_probe=lambda *_args: None,
            all_interfaces_probe=lambda *_args: [],
        )
        server = CtrlBridgeServer(
            state,
            host="127.0.0.1",
            port=0,
            auth_token="ctrl-secret-123",
            poll_interval_s=0.0,
        )
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/api/status?refresh=1", timeout=3.0) as res:
                st = json.loads(res.read().decode("utf-8"))
                self.assertFalse(st["connected"])
                self.assertEqual(st["status_badge"], "[DESCONECTADO]")

            req_no_auth = Request(
                f"http://127.0.0.1:{server.server_port}/api/overlay/apply",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req_no_auth, timeout=3.0)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            req_auth = Request(
                f"http://127.0.0.1:{server.server_port}/api/overlay/apply",
                data=b"{}",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer ctrl-secret-123",
                },
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx2:
                urlopen(req_auth, timeout=3.0)
            self.assertEqual(ctx2.exception.code, 503)
            ctx2.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()

