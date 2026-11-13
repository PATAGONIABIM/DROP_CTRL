"""Pruebas unitarias e integracion HTTP/SSE para controles de Autoarranque y System Tray."""

from __future__ import annotations

import json
from pathlib import Path
import queue
import re
import sys
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import (  # noqa: E402
    SYSTEM_SETTINGS_FILENAME,
    BridgeState,
    CtrlBridgeServer,
    load_system_settings_store,
)
from src.tray import (  # noqa: E402
    ID_EXIT,
    ID_HIDE_TRAY,
    ID_TOGGLE_AUTOSTART,
    Win32TrayIcon,
)
from src.xap_hid import CtrlV2XapClient  # noqa: E402
from test_xap_hid import FakeXapTransport  # noqa: E402


class _FakeTrayController:
    def __init__(self) -> None:
        self.visible = False
        self.starts = 0
        self.stops = 0
        self.notifications = 0

    @staticmethod
    def is_supported() -> bool:
        return True

    @property
    def is_visible(self) -> bool:
        return self.visible

    def start(self) -> None:
        self.visible = True
        self.starts += 1

    def stop(self) -> None:
        self.visible = False
        self.stops += 1

    def notify_status_changed(self, _status=None) -> None:
        self.notifications += 1


class TestSystemAutostartAndTrayControls(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        self.transport = FakeXapTransport()
        self.autostart_state = {"installed": False}
        self.tray_ctrl = _FakeTrayController()
        self.tray_ctrl.start()

        def _fake_autostart(action: str) -> dict:
            if action == "install":
                self.autostart_state["installed"] = True
            elif action == "uninstall":
                self.autostart_state["installed"] = False
            elif action != "status":
                raise ValueError(f"Accion invalida: {action}")
            return {
                "installed": self.autostart_state["installed"],
                "method": "Shortcut",
                "shortcut_path": str(self.profiles_dir / "CTRL-Studio.lnk"),
                "supported": True,
            }

        self._fake_autostart = _fake_autostart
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
            autostart_provider=_fake_autostart,
            tray_controller=self.tray_ctrl,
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

    def _post_json(self, path: str, body: dict) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_tray_separates_hide_icon_autostart_toggle_and_exit_ids(self) -> None:
        self.assertEqual(len({ID_TOGGLE_AUTOSTART, ID_HIDE_TRAY, ID_EXIT}), 3)
        toggled: list[str] = []
        tray = Win32TrayIcon(
            base_url="http://127.0.0.1:18432",
            status_getter=lambda: {},
            on_reconnect=lambda: None,
            on_stop_overlay=lambda: None,
            on_exit=lambda: toggled.append("exit"),
            on_toggle_autostart=lambda: toggled.append("autostart"),
            on_hide_tray=lambda: toggled.append("hide"),
        )
        self.assertFalse(tray.is_visible)
        if tray.is_supported():
            tray.start()
            self.assertTrue(tray.is_visible)
            tray.stop()
            self.assertFalse(tray.is_visible)
            tray.start()
            self.assertTrue(tray.is_visible)
        tray.stop()
        self.assertFalse(tray.is_visible)

    def test_autostart_and_tray_toggles_persist_and_hide_keeps_server_alive(self) -> None:
        _, bus_q = self.state.bus.subscribe()

        st, sys0 = self._get_json("/api/system")
        self.assertEqual(st, 200)
        self.assertFalse(sys0["autostart_installed"])
        self.assertTrue(sys0["tray_enabled"])
        self.assertTrue(sys0["tray_visible"])

        # 1. Activar autoarranque
        st, sys1 = self._post_json("/api/system", {"autostart": True})
        self.assertEqual(st, 200)
        self.assertTrue(sys1["autostart_installed"])

        # 2. Ocultar icono tray -> mantiene servidor vivo (/api/health == 200) y persiste preferencia
        st, sys2 = self._post_json("/api/system", {"hide_tray": True})
        self.assertEqual(st, 200)
        self.assertFalse(sys2["tray_enabled"])
        self.assertFalse(sys2["tray_visible"])
        self.assertFalse(self.tray_ctrl.is_visible)

        st_h, health = self._get_json("/api/health")
        self.assertEqual(st_h, 200)
        self.assertEqual(health["status"], "ok")

        settings_file = self.profiles_dir / SYSTEM_SETTINGS_FILENAME
        self.assertTrue(settings_file.is_file())
        self.assertFalse(load_system_settings_store(self.profiles_dir)["tray_enabled"])

        # Nueva instancia carga preferencia persistida de tray deshabilitado
        state_reloaded = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: None,
            all_interfaces_probe=lambda *_args: [],
            autostart_provider=self._fake_autostart,
            profiles_dir=self.profiles_dir,
        )
        self.assertFalse(state_reloaded.get_system_payload(refresh=False)["tray_enabled"])

        # 3. Volver a habilitar icono tray desde API/Hub y deshabilitar autoarranque
        st, sys3 = self._post_json("/api/system", {"tray_enabled": True, "autostart": False})
        self.assertEqual(st, 200)
        self.assertTrue(sys3["tray_enabled"])
        self.assertTrue(sys3["tray_visible"])
        self.assertFalse(sys3["autostart_installed"])
        self.assertGreaterEqual(self.tray_ctrl.notifications, 1)

        events: list[str] = []
        while True:
            try:
                events.append(bus_q.get_nowait()["event"])
            except queue.Empty:
                break
        self.assertIn("system_updated", events)
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_hub_html_system_card_and_core_js_decoupling(self) -> None:
        hub_html = (PROJECT_ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<style", hub_html.lower())
        self.assertNotIn("style=", hub_html.lower())
        self.assertFalse(re.search(r"[\U0001F300-\U0001FAFF]", hub_html))
        for dom_id in (
            "autostartCheck",
            "trayEnabledCheck",
            "btnHideTray",
            "btnShutdownBridge",
            "trayStatusBadge",
        ):
            self.assertIn(f'id="{dom_id}"', hub_html)
        core_js = (PROJECT_ROOT / "web" / "core.js").read_text(encoding="utf-8")
        self.assertIn("/api/system", core_js)
        self.assertIn("system_updated", core_js)


if __name__ == "__main__":
    unittest.main()
