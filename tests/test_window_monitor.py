"""Pruebas unitarias e integracion HTTP/SSE para Etapa 4 (WindowMonitor y /api/profiles/*)."""

from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.compositor import save_lighting_preset  # noqa: E402
from src.monitors.window_monitor import (  # noqa: E402
    DEFAULT_PROFILES_FILENAME,
    ForegroundWindowInfo,
    WindowMonitor,
    WindowRule,
    _query_process_image_win32,
    enumerate_open_windows_win32,
    get_foreground_window_win32,
    load_window_profiles_store,
    save_window_profiles_store,
    select_matching_rule,
)
from src.xap_hid import KEY_LED_INDEX, LED_COUNT, LED_REGIONS, CtrlV2XapClient, RgbaPixel  # noqa: E402
from test_xap_hid import FakeXapTransport  # noqa: E402


class TestWindowRulesAndMonitor(unittest.TestCase):
    def test_rule_matching_priority_and_specificity(self) -> None:
        r_general = WindowRule(
            id="chrome_all",
            name="Chrome General",
            priority=100,
            process_match="chrome.exe",
            zone_colors={"underglow": [0, 120, 255, 255]},
        )
        r_specific = WindowRule(
            id="chrome_docs",
            name="Chrome Docs",
            priority=100,
            process_match="chrome",
            title_contains="DROP_CTRL | GitHub",
            zone_colors={"f_row": [255, 255, 255, 255]},
        )
        r_disabled = WindowRule(
            id="chrome_disabled",
            name="Deshabilitada",
            enabled=False,
            priority=999,
            process_match="chrome.exe",
            zone_colors={"all": [255, 0, 0, 255]},
        )
        r_glob = WindowRule(
            id="acad_glob",
            name="AutoCAD",
            priority=200,
            process_match="*acad*",
            zone_colors={"wasd": [255, 165, 0, 255]},
        )

        win_docs = ForegroundWindowInfo(
            hwnd=101,
            pid=4200,
            process_name="chrome.exe",
            exe_path=r"C:\Program Files\Google\Chrome\chrome.exe",
            window_title="PATAGONIABIM/DROP_CTRL — Mozilla/Chrome",
        )
        win_other = ForegroundWindowInfo(
            hwnd=102,
            pid=4200,
            process_name="chrome.exe",
            exe_path=r"C:\Program Files\Google\Chrome\chrome.exe",
            window_title="Nueva pestana",
        )
        win_cad = ForegroundWindowInfo(
            hwnd=103,
            pid=5200,
            process_name="my_acad_lt.exe",
            exe_path=r"C:\Program Files\Autodesk\my_acad_lt.exe",
            window_title="Plano Estructura.dwg",
        )

        rules = [r_general, r_specific, r_disabled, r_glob]
        self.assertEqual(select_matching_rule(rules, win_docs).id, "chrome_docs")
        self.assertEqual(select_matching_rule(rules, win_other).id, "chrome_all")
        self.assertEqual(select_matching_rule(rules, win_cad).id, "acad_glob")
        self.assertIsNone(select_matching_rule(rules, None))

    def test_resolve_pixels_zones_vs_preset_and_store_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # No escribe en disco mientras solo se lee la configuracion por defecto
            cfg_init, default_rules = load_window_profiles_store(root)
            self.assertFalse(cfg_init["auto_enabled"])
            self.assertGreaterEqual(len(default_rules), 3)
            self.assertFalse((root / DEFAULT_PROFILES_FILENAME).exists())

            rule_zones = WindowRule(
                id="zone_rule",
                name="Solo WASD",
                process_match="pwsh.exe",
                lighting_mode="zones",
                zone_colors={"wasd": "#00dcff"},
                brightness_mode="BOOST",
            )
            px_zones, bmode = rule_zones.resolve_pixels(root)
            self.assertEqual(bmode, "BOOST")
            self.assertEqual(px_zones[KEY_LED_INDEX["W"]], RgbaPixel(0, 220, 255, 255))
            self.assertEqual(px_zones[KEY_LED_INDEX["ESC"]], RgbaPixel.transparent())

            custom_frame = [RgbaPixel(40, 50, 60, 255) for _ in range(LED_COUNT)]
            custom_frame[0] = RgbaPixel(255, 0, 120, 255)
            save_lighting_preset("Estudio Nocturno", custom_frame, brightness_mode="ESTANDAR", profiles_dir=root)

            rule_preset = WindowRule(
                id="preset_rule",
                name="Preset Completo",
                process_match="revit.exe",
                lighting_mode="preset",
                preset_id="lighting_estudio_nocturno",
            )
            px_preset, bmode_preset = rule_preset.resolve_pixels(root)
            self.assertEqual(bmode_preset, "ESTANDAR")
            self.assertEqual(px_preset[0], RgbaPixel(255, 0, 120, 255))

            saved_path = save_window_profiles_store([rule_zones, rule_preset], auto_enabled=True, profiles_dir=root)
            self.assertTrue(saved_path.is_file())
            cfg_reloaded, rules_reloaded = load_window_profiles_store(root)
            self.assertTrue(cfg_reloaded["auto_enabled"])
            self.assertEqual([r.id for r in rules_reloaded], ["zone_rule", "preset_rule"])

    def test_window_monitor_deduplicates_events_and_win32_queries_are_safe(self) -> None:
        seq = [
            ForegroundWindowInfo(1, 100, "code.exe", "", "DROP_CTRL"),
            ForegroundWindowInfo(1, 100, "code.exe", "", "DROP_CTRL"),
            ForegroundWindowInfo(2, 200, "chrome.exe", "", "GitHub"),
        ]
        idx = {"val": 0}
        seen: list[str] = []

        def provider() -> ForegroundWindowInfo | None:
            cur = seq[min(idx["val"], len(seq) - 1)]
            idx["val"] += 1
            return cur

        monitor = WindowMonitor(
            on_change=lambda info: seen.append(f"{info.process_name}:{info.window_title}" if info else "none"),
            foreground_provider=provider,
            poll_interval_s=0.05,
        )
        monitor.sample_once()
        monitor.sample_once()  # duplicada -> no notifica
        monitor.sample_once()
        self.assertEqual(seen, ["code.exe:DROP_CTRL", "chrome.exe:GitHub"])

        # Prueba ciclo start/stop de hilo sin fugas y lectura real Win32 de PID actual
        monitor.start()
        self.assertTrue(monitor.is_running)
        time.sleep(0.06)
        monitor.stop()
        self.assertFalse(monitor.is_running)

        if sys.platform == "win32":
            proc_name, exe_path = _query_process_image_win32(os.getpid())
            self.assertEqual(proc_name, "python.exe")
            self.assertTrue(exe_path.lower().endswith("python.exe"))
            fg = get_foreground_window_win32()
            self.assertTrue(fg is None or isinstance(fg, ForegroundWindowInfo))
            wins = enumerate_open_windows_win32(limit=10)
            self.assertIsInstance(wins, list)


class TestStage4HttpIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        self.transport = FakeXapTransport()
        self.fake_window = ForegroundWindowInfo(
            hwnd=555,
            pid=9001,
            process_name="notepad.exe",
            exe_path=r"C:\Windows\notepad.exe",
            window_title="notas.txt",
        )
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
            foreground_provider=lambda: self.fake_window,
            open_windows_provider=lambda _limit: [
                {
                    "hwnd": 555,
                    "pid": 9001,
                    "process_name": "notepad.exe",
                    "exe_path": r"C:\Windows\notepad.exe",
                    "window_title": "notas.txt",
                },
                {
                    "hwnd": 777,
                    "pid": 9002,
                    "process_name": "acad.exe",
                    "exe_path": r"C:\Autodesk\acad.exe",
                    "window_title": "Plano.dwg",
                },
            ],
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

    def _get_text(self, path: str) -> tuple[int, str, str]:
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3.0) as res:
            return res.status, res.headers["Content-Type"], res.read().decode("utf-8")

    def _get_json(self, path: str) -> tuple[int, dict]:
        status, _, body = self._get_text(path)
        return status, json.loads(body)

    def _post_json(self, path: str, body: dict) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_profiles_html_and_navigation_follow_decoupling_rules(self) -> None:
        status, ctype, html = self._get_text("/profiles.html")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertNotIn("<style", html.lower())
        self.assertNotIn("style=", html.lower())
        for token in (
            "initProfilesPage",
            "autoProfileCheck",
            "openWindowsSelect",
            "currentProcVal",
            "currentTitleVal",
            "matchedRuleVal",
            "ruleNameInput",
            "ruleProcessInput",
            "ruleModeSelect",
            "ruleZoneBox",
            "rulePresetBox",
            "btnSaveRule",
            "btnClearPreview",
            "rulesBody",
            "btnApply",
            "btnStop",
            "kbdGrid",
            "logBody",
        ):
            self.assertIn(token, html)

        for nav_page in ("/", "/lighting.html", "/brightness.html", "/profiles.html"):
            _, _, page_html = self._get_text(nav_page)
            self.assertIn('href="/profiles.html"', page_html)

    def test_window_profile_lifecycle_compositor_and_sse_events(self) -> None:
        code, init_prof = self._get_json("/api/profiles")
        self.assertEqual(code, 200)
        self.assertEqual(init_prof["current_window"]["process_name"], "notepad.exe")
        self.assertEqual(len(init_prof["open_windows"]), 2)
        self.assertFalse(init_prof["auto_enabled"])

        # Base layer con ESC encendida para verificar composicion multicapa sin perder base
        self._post_json(
            "/api/overlay/apply",
            {"layer": 0, "led": 0, "color": [10, 200, 120, 255], "brightness_mode": "BOOST"},
        )

        # Crea regla nueva persistente para notepad.exe pintando bloque WASD sobre capa app_profile
        code, saved = self._post_json(
            "/api/profiles/rule",
            {
                "id": "notes_rule",
                "name": "Notas Foco",
                "enabled": True,
                "priority": 300,
                "process_match": "notepad.exe",
                "lighting_mode": "zones",
                "zone_colors": {"wasd": [255, 90, 0, 255]},
                "brightness_mode": "BOOST",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(saved["saved_rule"]["id"], "notes_rule")
        self.assertTrue((self.profiles_dir / DEFAULT_PROFILES_FILENAME).is_file())

        # Suscribe SSE para verificar `window_changed` y `profiles_updated`
        sse_conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4.0)
        sse_conn.request("GET", "/api/events")
        sse_resp = sse_conn.getresponse()
        events_seen: list[str] = []
        while len(events_seen) < 1:
            line = sse_resp.fp.readline().decode("utf-8", "replace")
            if line.startswith("event: "):
                events_seen.append(line.strip())

        # Habilita auto-cambio y evalua notepad -> combina ESC (base) + WASD (app_profile) en RAM
        code, enabled_res = self._post_json("/api/profiles/config", {"auto_enabled": True})
        self.assertEqual(code, 200)
        self.assertTrue(enabled_res["auto_enabled"])
        self.assertEqual(enabled_res["active_rule_id"], "notes_rule")
        self.assertEqual(self.transport.overlay_pixels[0][0], RgbaPixel(10, 200, 120, 255))
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["W"]], RgbaPixel(255, 90, 0, 255))
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Simula cambio de ventana a app sin regla -> limpia `app_profile`, conserva `base`
        code, unmatched = self._post_json(
            "/api/profiles/evaluate",
            {"process_name": "unmatched_app.exe", "window_title": "Sin Regla"},
        )
        self.assertEqual(code, 200)
        self.assertIsNone(unmatched["active_rule_id"])
        self.assertEqual(self.transport.overlay_pixels[0][0], RgbaPixel(10, 200, 120, 255))
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["W"]], RgbaPixel.transparent())
        self.assertEqual(self.transport.eeprom_saves, 0)

        for _ in range(40):
            line = sse_resp.fp.readline().decode("utf-8", "replace")
            if line.startswith("event: "):
                events_seen.append(line.strip())
                if "event: window_changed" in events_seen and "event: profiles_updated" in events_seen:
                    break
        sse_conn.close()
        self.assertIn("event: window_changed", events_seen)
        self.assertIn("event: profiles_updated", events_seen)

        # Previsualiza regla sin foco real -> `test_window_rule`, luego DETENER desactiva auto-cambio y restaura snapshot
        code, preview = self._post_json("/api/profiles/test", {"id": "notes_rule", "require_device": True})
        self.assertEqual(code, 200)
        self.assertEqual(preview["active_rule_id"], "notes_rule")
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["A"]], RgbaPixel(255, 90, 0, 255))

        code, stopped = self._post_json("/api/overlay/stop", {"layer": 0})
        self.assertEqual(code, 200)
        self.assertEqual(stopped["action"], "restored_snapshot")
        self.assertFalse(self.state._window_auto_enabled)
        self.assertEqual(self.transport.eeprom_saves, 0)

        # Elimina la regla y verifica que desaparece del archivo
        code, deleted = self._post_json("/api/profiles/delete", {"id": "notes_rule"})
        self.assertEqual(code, 200)
        self.assertEqual(deleted["deleted_id"], "notes_rule")
        _, persisted_rules = load_window_profiles_store(self.profiles_dir)
        self.assertNotIn("notes_rule", {r.id for r in persisted_rules})
        self.assertEqual(self.transport.eeprom_saves, 0)


if __name__ == "__main__":
    unittest.main()
