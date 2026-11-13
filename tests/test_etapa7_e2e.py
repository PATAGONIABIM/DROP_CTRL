"""Pruebas unitarias e integracion E2E para Etapa 7 (Bandeja, USB Watcher, Reconexion RAM y Lanzadores)."""

from __future__ import annotations

import json
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import (  # noqa: E402
    BridgeState,
    CtrlBridgeServer,
    _configure_stdio_streams,
    _is_bridge_already_running,
)
from src.config import DEFAULT_WHATSAPP_AUMID  # noqa: E402
from src.monitors.usb_watcher import DBT_DEVICEARRIVAL, DBT_DEVICEREMOVECOMPLETE, UsbDeviceWatcher  # noqa: E402
from src.monitors.whatsapp_monitor import WHATSAPP_GREEN_RGBA, WhatsappNotificationSnapshot  # noqa: E402
from src.tray import (  # noqa: E402
    Win32TrayIcon,
    format_tray_status_menu_text,
    format_tray_tooltip,
)
from src.xap_hid import (  # noqa: E402
    KEY_LED_INDEX,
    LED_COUNT,
    LED_REGIONS,
    OVERLAY_LAYER_COUNT,
    CtrlV2XapClient,
    RgbaPixel,
    XapDisconnectedError,
)
from test_xap_hid import FakeXapTransport  # noqa: E402


class DisconnectableFakeTransport(FakeXapTransport):
    """Simulador XAP que emula desconexion USB y perdida de RAM del teclado al desenchufar."""

    def __init__(self) -> None:
        super().__init__()
        self.usb_unplugged = False

    def unplug_and_lose_ram(self) -> None:
        self.usb_unplugged = True
        self.overlay_enabled = False
        self.layer_enables = {layer: False for layer in range(OVERLAY_LAYER_COUNT)}
        self.overlay_pixels = {
            layer: [RgbaPixel.transparent() for _ in range(LED_COUNT)]
            for layer in range(OVERLAY_LAYER_COUNT)
        }

    def replug_usb(self) -> None:
        self.usb_unplugged = False

    def query_route(
        self, routes: tuple[int, ...] | list[int], data: bytes = b"", timeout_ms: int = 1000
    ) -> tuple[int, bytes]:
        if self.usb_unplugged:
            raise XapDisconnectedError("USB desenchufado simulado.")
        return super().query_route(routes, data=data, timeout_ms=timeout_ms)


class TestStage7UsbWatcherTrayAndHelpers(unittest.TestCase):
    def test_usb_watcher_coalesces_burst_events_and_stops_cleanly(self) -> None:
        events: list[int] = []
        done = threading.Event()

        def _on_evt(code: int) -> None:
            events.append(code)
            done.set()

        watcher = UsbDeviceWatcher(_on_evt, debounce_s=0.05)
        watcher._schedule_trigger(DBT_DEVICEREMOVECOMPLETE)
        watcher._schedule_trigger(DBT_DEVICEARRIVAL)
        self.assertTrue(done.wait(timeout=1.0))
        self.assertEqual(events, [DBT_DEVICEARRIVAL])
        watcher.stop()
        watcher._schedule_trigger(DBT_DEVICEARRIVAL)
        time.sleep(0.08)
        self.assertEqual(events, [DBT_DEVICEARRIVAL])

    def test_usb_watcher_win32_message_loop_start_stop(self) -> None:
        seen: list[int] = []
        watcher = UsbDeviceWatcher(seen.append, debounce_s=0.05)
        watcher.start()
        if sys.platform == "win32":
            self.assertTrue(watcher.is_running)
        watcher.stop()
        self.assertFalse(watcher.is_running)

    def test_tray_formatting_zero_emojis_and_concise_tooltip(self) -> None:
        dis_tip = format_tray_tooltip(None)
        self.assertIn("CTRL-Studio", dis_tip)

        ok_status = {
            "connected": True,
            "status_badge": "[BOOST]",
            "qmk": {"version": "0.23.37"},
            "lighting": {"brightness_mode": "BOOST"},
            "usb": {"reconnect_count": 3},
        }
        tip = format_tray_tooltip(ok_status)
        self.assertLessEqual(len(tip), 127)
        self.assertIn("[BOOST]", tip)
        self.assertIn("0.23.37", tip)
        self.assertIn("USB rec=3", tip)

        menu_txt = format_tray_status_menu_text(ok_status)
        self.assertIn("[BOOST]", menu_txt)
        self.assertIn("BOOST", menu_txt)
        self.assertIn("Rec USB: 3", menu_txt)

        # Verificar ausencia de emojis Unicode en src/tray.py
        tray_src = (PROJECT_ROOT / "src" / "tray.py").read_text(encoding="utf-8")
        self.assertFalse(re.search(r"[\U0001F300-\U0001FAFF]", tray_src))

    def test_tray_icon_headless_notify_safe(self) -> None:
        icon = Win32TrayIcon(
            base_url="http://127.0.0.1:18432",
            status_getter=lambda: {"connected": False, "status_badge": "[DESCONECTADO]"},
            on_reconnect=lambda: None,
            on_stop_overlay=lambda: None,
            on_exit=lambda: None,
        )
        icon.notify_status_changed({"connected": True, "status_badge": "[ACTIVO]"})
        self.assertEqual(icon.is_supported(), sys.platform == "win32")
        icon.stop()

    def test_configure_stdio_streams_handles_none_and_log_file(self) -> None:
        orig_out, orig_err = sys.stdout, sys.stderr
        try:
            with tempfile.TemporaryDirectory() as tmp:
                log_path = Path(tmp) / "logs" / "ctrl_studio.log"
                handle = _configure_stdio_streams(str(log_path))
                try:
                    print("linea_prueba_stdio_log")
                    sys.stdout.flush()
                finally:
                    sys.stdout = orig_out
                    sys.stderr = orig_err
                    if handle is not None:
                        handle.close()
                self.assertIn("linea_prueba_stdio_log", log_path.read_text(encoding="utf-8"))

                sys.stdout = None  # type: ignore[assignment]
                sys.stderr = None  # type: ignore[assignment]
                devnull_handle = _configure_stdio_streams(None)
                try:
                    self.assertIsNotNone(sys.stdout)
                    self.assertIsNotNone(sys.stderr)
                finally:
                    sys.stdout = orig_out
                    sys.stderr = orig_err
                    if devnull_handle is not None:
                        devnull_handle.close()
        finally:
            sys.stdout = orig_out
            sys.stderr = orig_err


class TestStage7LauncherScriptsAndDecoupling(unittest.TestCase):
    def test_install_autostart_ps1_install_status_uninstall_in_temp_dir(self) -> None:
        script_path = PROJECT_ROOT / "scripts" / "install_autostart.ps1"
        self.assertTrue(script_path.is_file())
        if sys.platform != "win32":
            return

        with tempfile.TemporaryDirectory() as tmp:
            base_cmd = [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-StartupDir",
                tmp,
                "-Json",
            ]

            res_install = subprocess.run(
                [*base_cmd, "-Action", "Install", "-Method", "Shortcut"],
                capture_output=True,
                text=True,
                check=True,
            )
            install_data = json.loads(res_install.stdout)
            self.assertTrue(install_data["shortcut_exists"])
            self.assertTrue(install_data["installed"])
            lnk_path = Path(install_data["shortcut_path"])
            self.assertTrue(lnk_path.is_file())
            self.assertIn("--tray", install_data["shortcut_args"])
            self.assertIn("--quiet", install_data["shortcut_args"])

            res_status = subprocess.run(
                [*base_cmd, "-Action", "Status", "-Method", "Shortcut"],
                capture_output=True,
                text=True,
                check=True,
            )
            status_data = json.loads(res_status.stdout)
            self.assertTrue(status_data["shortcut_exists"])

            res_uninstall = subprocess.run(
                [*base_cmd, "-Action", "Uninstall", "-Method", "Shortcut"],
                capture_output=True,
                text=True,
                check=True,
            )
            uninstall_data = json.loads(res_uninstall.stdout)
            self.assertFalse(uninstall_data["shortcut_exists"])
            self.assertFalse(lnk_path.exists())

    def test_iniciar_bat_and_six_web_views_contract(self) -> None:
        bat_path = PROJECT_ROOT / "INICIAR_CTRL_STUDIO.bat"
        self.assertTrue(bat_path.is_file())
        bat_txt = bat_path.read_text(encoding="utf-8")
        for flag in ("--no-browser", "--no-tray", "--console", "--stop", "/api/health", "/api/shutdown", "chcp 65001"):
            self.assertIn(flag, bat_txt)

        web_dir = PROJECT_ROOT / "web"
        for name in ("index.html", "lighting.html", "brightness.html", "profiles.html", "alerts.html", "whatsapp.html"):
            html = (web_dir / name).read_text(encoding="utf-8")
            self.assertNotIn("<style", html.lower(), f"<style> detectado en {name}")
            self.assertNotIn("style=", html.lower(), f"style= inline detectado en {name}")
            self.assertFalse(re.search(r"[\U0001F300-\U0001FAFF]", html), f"Emoji en {name}")
        hub_html = (web_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="btnReconnectUsb"', hub_html)
        core_js = (web_dir / "core.js").read_text(encoding="utf-8")
        self.assertIn("/api/reconnect", core_js)
        self.assertIn("usb_reconnected", core_js)


class TestStage7FullE2EReconnectAndShutdown(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        self.transport = DisconnectableFakeTransport()
        self.fake_winrt = WhatsappNotificationSnapshot(
            backend="winrt",
            access_status="DeniedByUser",
            unread_count=0,
        )
        self.fake_sqlite = WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="SQLiteRO",
            unread_count=0,
        )
        self.state = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: (
                None
                if self.transport.usb_unplugged
                else {
                    "vid": 0x359B,
                    "pid": 0x0009,
                    "version": 0x0200,
                    "usage_page": 0xFF51,
                    "usage": 0x0058,
                }
            ),
            all_interfaces_probe=lambda *_args: [],
            whatsapp_winrt_provider=lambda *_args: self.fake_winrt,
            whatsapp_sqlite_provider=lambda *_args: self.fake_sqlite,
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

    def test_e2e_multi_layer_usb_disconnect_replug_restores_ram_zero_eeprom(self) -> None:
        _, bus_q = self.state.bus.subscribe()

        # 0. Conexion inicial
        st0, status0 = self._get_json("/api/status?refresh=1")
        self.assertEqual(st0, 200)
        self.assertTrue(status0["connected"])
        self.assertEqual(status0["usb"]["reconnect_count"], 0)
        self.assertEqual(status0["usb"]["disconnect_count"], 0)

        # 1. Capa base L0 (azul en ESC y W) + Capa L1 RAM auxiliar (amarillo en F12)
        esc_idx = KEY_LED_INDEX["ESC"]
        w_idx = KEY_LED_INDEX["W"]
        f12_idx = KEY_LED_INDEX["F12"]
        f1_idx = KEY_LED_INDEX["F1"]
        caps_idx = LED_REGIONS["indicators"][0]

        base_pixels = [[0, 0, 0, 0] for _ in range(LED_COUNT)]
        base_pixels[esc_idx] = [0, 80, 255, 255]
        base_pixels[w_idx] = [0, 80, 255, 255]
        self._post_json(
            "/api/overlay/apply",
            {"layer": 0, "pixels": base_pixels, "brightness_mode": "BOOST"},
        )
        self._post_json(
            "/api/overlay/apply",
            {"layer": 1, "led": f12_idx, "color": [255, 220, 0, 255], "brightness_mode": "BOOST"},
        )
        # Devolver _active_layer a 0 como al navegar en el Hub
        self._post_json(
            "/api/overlay/apply",
            {"layer": 0, "pixels": base_pixels, "brightness_mode": "BOOST"},
        )

        # 2. Capa app_profile (200) + alert (300) + whatsapp (400)
        self._post_json(
            "/api/profiles/rule",
            {
                "id": "code_blue",
                "name": "Code Blue",
                "enabled": True,
                "priority": 200,
                "process_match": "Code.exe",
                "lighting_mode": "zones",
                "zone_colors": {"wasd": [0, 200, 140, 255]},
                "brightness_mode": "BOOST",
            },
        )
        self._post_json("/api/profiles/config", {"auto_enabled": True})
        self._post_json(
            "/api/profiles/evaluate",
            {"process_name": "Code.exe", "window_title": "DROP_CTRL - Visual Studio Code"},
        )
        self._post_json(
            "/api/notify",
            {
                "title": "Build warn",
                "message": "Pendiente",
                "severity": "warning",
                "zones": ["f_row", "indicators"],
                "color": "#ff3b30",
                "auto_clear_on_focus": False,
                "brightness_mode": "BOOST",
            },
        )
        self.fake_sqlite = WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="SQLiteRO",
            unread_count=1,
            notification_ids=(501,),
            matched_aumids=(DEFAULT_WHATSAPP_AUMID,),
            total_system_toasts=1,
        )
        self._post_json(
            "/api/whatsapp/config",
            {
                "auto_enabled": True,
                "backend_mode": "auto",
                "auto_clear_on_focus": True,
                "zone_colors": {"indicators": list(WHATSAPP_GREEN_RGBA)},
            },
        )
        self._post_json("/api/whatsapp/evaluate", {"action": "poll"})

        # Verificar composicion antes de desconectar
        self.assertEqual(self.transport.overlay_pixels[0][esc_idx], RgbaPixel(0, 80, 255, 255))
        self.assertEqual(self.transport.overlay_pixels[0][w_idx], RgbaPixel(0, 200, 140, 255))
        self.assertEqual(self.transport.overlay_pixels[0][f1_idx], RgbaPixel(255, 59, 48, 255))
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(37, 211, 102, 255))
        self.assertEqual(self.transport.overlay_pixels[1][f12_idx], RgbaPixel(255, 220, 0, 255))

        # Vaciar eventos previos de bus
        while True:
            try:
                bus_q.get_nowait()
            except queue.Empty:
                break

        # 3. Simular desenchufe USB (el teclado pierde toda su RAM)
        self.transport.unplug_and_lose_ram()
        _, dis_status = self._get_json("/api/status?refresh=1")
        self.assertFalse(dis_status["connected"])
        self.assertEqual(dis_status["usb"]["disconnect_count"], 1)
        self.assertEqual(self.transport.overlay_pixels[0][esc_idx], RgbaPixel.transparent())
        self.assertEqual(self.transport.overlay_pixels[1][f12_idx], RgbaPixel.transparent())

        # Si se llama /api/reconnect con require_device=true estando desenchufado, devuelve 503
        req_unplugged = Request(
            f"http://127.0.0.1:{self.port}/api/reconnect",
            data=json.dumps({"require_device": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req_unplugged, timeout=3.0)
        self.assertEqual(ctx.exception.code, 503)

        # 4. Reconectar USB -> detecta prev_connected is False y restaura L0 + L1 automaticamente en RAM
        self.transport.replug_usb()
        _, rec_status = self._get_json("/api/status?refresh=1")
        self.assertTrue(rec_status["connected"])
        self.assertTrue(rec_status["keyboard"]["rgb_overlay_enabled"])
        self.assertEqual(rec_status["usb"]["reconnect_count"], 1)
        self.assertGreater(rec_status["usb"]["last_reconnect_tx_packets"], 0)

        self.assertEqual(self.transport.overlay_pixels[0][esc_idx], RgbaPixel(0, 80, 255, 255))
        self.assertEqual(self.transport.overlay_pixels[0][w_idx], RgbaPixel(0, 200, 140, 255))
        self.assertEqual(self.transport.overlay_pixels[0][f1_idx], RgbaPixel(255, 59, 48, 255))
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(37, 211, 102, 255))
        self.assertEqual(self.transport.overlay_pixels[1][f12_idx], RgbaPixel(255, 220, 0, 255))

        emitted_events: list[str] = []
        while True:
            try:
                emitted_events.append(bus_q.get_nowait()["event"])
            except queue.Empty:
                break
        self.assertIn("usb_reconnected", emitted_events)

        # La capa base del compositor no debe quedar contaminada con app_profile/alert/whatsapp
        base_after = self.state.compositor.get_layer_pixels("base")
        self.assertEqual(base_after[w_idx], RgbaPixel(0, 80, 255, 255))
        self.assertEqual(base_after[caps_idx], RgbaPixel.transparent())

        # 5. Reconexion manual via POST /api/reconnect
        st_rec, manual_rec = self._post_json("/api/reconnect", {"require_device": True})
        self.assertEqual(st_rec, 200)
        self.assertEqual(manual_rec["usb"]["reconnect_count"], 2)

        # 6. Auto-clear de capas y CERO escrituras EEPROM
        self._post_json(
            "/api/profiles/evaluate",
            {"process_name": "WhatsApp.exe", "window_title": "WhatsApp"},
        )
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(255, 59, 48, 255))
        self._post_json("/api/alerts/ack", {"reason": "Revisado", "require_device": True})
        self._post_json("/api/overlay/stop", {"layer": 0})
        self.assertEqual(self.transport.eeprom_saves, 0)

    def test_single_instance_probe_and_http_shutdown_endpoint(self) -> None:
        state2 = BridgeState(
            client_factory=lambda: CtrlV2XapClient(transport=self.transport),
            interface_probe=lambda *_args: None,
            all_interfaces_probe=lambda *_args: [],
            profiles_dir=self.profiles_dir,
        )
        srv2 = CtrlBridgeServer(state2, host="127.0.0.1", port=0, auth_token="", poll_interval_s=0.0)
        t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
        t2.start()
        try:
            p2 = srv2.server_port
            self.assertTrue(_is_bridge_already_running("127.0.0.1", p2))
            req = Request(
                f"http://127.0.0.1:{p2}/api/shutdown",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=3.0) as res:
                self.assertEqual(res.status, 200)
                body = json.loads(res.read().decode("utf-8"))
                self.assertTrue(body["shutting_down"])
            t2.join(timeout=3.0)
            self.assertFalse(t2.is_alive())
            self.assertFalse(_is_bridge_already_running("127.0.0.1", p2))
        finally:
            srv2.server_close()


if __name__ == "__main__":
    unittest.main()
