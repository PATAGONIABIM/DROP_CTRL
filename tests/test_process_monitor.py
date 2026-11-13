"""Pruebas unitarias e integracion HTTP/SSE para Etapa 5 (ProcessMonitor, /api/alerts* y /api/notify)."""

from __future__ import annotations

import json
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
from src.monitors.process_monitor import (  # noqa: E402
    ActionDialogInfo,
    AlertEvent,
    ProcessAlertRule,
    ProcessMonitor,
    RunningProcessInfo,
    enumerate_action_dialogs_win32,
    enumerate_running_processes_win32,
    load_process_alerts_store,
    query_process_exit_code_win32,
    save_process_alerts_store,
)
from src.xap_hid import KEY_LED_INDEX, LED_REGIONS, CtrlV2XapClient, RgbaPixel  # noqa: E402
from test_xap_hid import FakeXapTransport  # noqa: E402


class TestProcessMonitorModelsAndLoop(unittest.TestCase):
    def test_rule_matching_process_exit_action_dialog_and_webhook(self) -> None:
        r_ok = ProcessAlertRule(
            id="ok_rule",
            name="Render OK",
            trigger_type="process_exit",
            process_match="blender.exe,*ffmpeg*",
            exit_code_filter="zero",
            severity="success",
            zone_colors={"f_row": [0, 230, 118, 255]},
        )
        self.assertTrue(r_ok.matches_process_exit("blender.exe", 0))
        self.assertTrue(r_ok.matches_process_exit("my_ffmpeg_cli.exe", 0))
        self.assertFalse(r_ok.matches_process_exit("blender.exe", 1))
        self.assertFalse(r_ok.matches_process_exit("notepad.exe", 0))

        r_fail = ProcessAlertRule(
            id="fail_rule",
            name="Render Fail",
            trigger_type="process_exit",
            process_match="blender.exe",
            exit_code_filter="nonzero",
            severity="error",
            led_indices=[0],
        )
        self.assertTrue(r_fail.matches_process_exit("blender.exe", 2))
        self.assertFalse(r_fail.matches_process_exit("blender.exe", 0))

        r_dlg = ProcessAlertRule(
            id="dlg_rule",
            name="Dialogo Guardar",
            trigger_type="action_required",
            process_match="acad.exe",
            title_contains="Confirmar|Guardar cambios",
            severity="action_required",
        )
        dlg_hit = ActionDialogInfo(
            hwnd=101,
            pid=500,
            process_name="acad.exe",
            class_name="#32770",
            window_title="Confirmar antes de salir",
            is_modal_or_dialog=True,
        )
        dlg_miss = ActionDialogInfo(
            hwnd=102,
            pid=500,
            process_name="acad.exe",
            class_name="AcadMain",
            window_title="Dibujo1.dwg",
            is_modal_or_dialog=False,
        )
        self.assertTrue(r_dlg.matches_action_dialog(dlg_hit))
        self.assertFalse(r_dlg.matches_action_dialog(dlg_miss))

        r_whk = ProcessAlertRule(
            id="whk_rule",
            name="Webhook Deploy",
            trigger_type="webhook",
            event_key="deploy_ready",
            severity="info",
        )
        self.assertTrue(r_whk.matches_webhook("DEPLOY_READY"))
        self.assertFalse(r_whk.matches_webhook("other_event"))

    def test_process_monitor_detects_process_exit_one_shot_watch_and_modal_dialog(self) -> None:
        current_procs = [
            RunningProcessInfo(pid=100, ppid=1, process_name="blender.exe"),
            RunningProcessInfo(pid=200, ppid=1, process_name="python.exe"),
        ]
        current_dialogs: list[ActionDialogInfo] = []
        exit_codes = {100: (False, 0), 200: (False, 1)}
        fired_events: list[AlertEvent] = []
        expired_events: list[AlertEvent] = []

        mon = ProcessMonitor(
            fired_events.append,
            on_expired=expired_events.append,
            processes_provider=lambda _max: list(current_procs),
            dialogs_provider=lambda _max: list(current_dialogs),
            exit_code_provider=lambda pid: exit_codes.get(pid, (False, 0)),
        )
        rules = [
            ProcessAlertRule(
                id="blender_done",
                name="Blender OK",
                trigger_type="process_exit",
                process_match="blender.exe",
                exit_code_filter="zero",
                severity="success",
                zone_colors={"f_row": [0, 230, 118, 255]},
            ),
            ProcessAlertRule(
                id="modal_req",
                name="Modal Req",
                trigger_type="action_required",
                process_match="*",
                title_contains="Action Required|Confirmar",
                severity="action_required",
                zone_colors={"indicators": [255, 59, 48, 255]},
            ),
        ]

        # Primer muestreo establece linea base sin disparar alertas
        self.assertEqual(len(mon.sample_once(rules)), 0)

        # Registramos vigilancia puntual sobre PID 200 (python.exe)
        watch = mon.add_watch(pid=200, process_name="python.exe", severity="success")
        self.assertEqual(len(mon.list_watches()), 1)

        # Terminan ambos procesos y aparece un dialogo modal
        current_procs.clear()
        current_dialogs.append(
            ActionDialogInfo(
                hwnd=777,
                pid=300,
                process_name="revit.exe",
                class_name="#32770",
                window_title="Confirmar sincronizacion",
                is_modal_or_dialog=True,
            )
        )

        batch = mon.sample_once(rules)
        self.assertEqual(len(batch), 3)
        sources = {e.source for e in batch}
        self.assertEqual(sources, {"WATCH", "PROCESS_EXIT", "ACTION_REQUIRED"})
        watch_evt = next(e for e in batch if e.source == "WATCH")
        # Como exit_code de PID 200 fue 1, la vigilancia cambia severidad a error
        self.assertEqual(watch_evt.severity, "error")
        self.assertEqual(watch_evt.Rule_id if hasattr(watch_evt, "Rule_id") else watch_evt.rule_id, watch.watch_id)
        self.assertEqual(len(mon.list_watches()), 0)

        # Un segundo muestreo con el mismo dialogo abierto NO vuelve a disparar spam
        self.assertEqual(len(mon.sample_once(rules)), 0)

    def test_store_roundtrip_and_win32_queries_are_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            cfg, rules = load_process_alerts_store(pdir)
            self.assertFalse(cfg["auto_enabled"])
            self.assertGreaterEqual(len(rules), 4)
            save_process_alerts_store(rules[:2], auto_enabled=True, profiles_dir=pdir)
            cfg2, rules2 = load_process_alerts_store(pdir)
            self.assertTrue(cfg2["auto_enabled"])
            self.assertEqual(len(rules2), 2)

        # Consultas Win32 reales deben ser seguras sin privilegios de administrador
        procs = enumerate_running_processes_win32(25)
        self.assertIsInstance(procs, list)
        self.assertGreater(len(procs), 0)
        alive, _code = query_process_exit_code_win32(procs[0].pid)
        self.assertIsInstance(alive, bool)
        dlgs = enumerate_action_dialogs_win32(15)
        self.assertIsInstance(dlgs, list)


class TestStage5HttpIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        self.transport = FakeXapTransport()
        self.fake_procs = [
            RunningProcessInfo(pid=4100, ppid=1, process_name="blender.exe"),
            RunningProcessInfo(pid=4200, ppid=1, process_name="python.exe"),
        ]
        self.fake_dialogs: list[ActionDialogInfo] = []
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
            processes_provider=lambda _max: list(self.fake_procs),
            dialogs_provider=lambda _max: list(self.fake_dialogs),
            exit_code_provider=lambda _pid: (False, 0),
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

    def _get(self, path: str) -> tuple[int, str]:
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3.0) as res:
            return res.status, res.read().decode("utf-8")

    def _get_json(self, path: str) -> tuple[int, dict]:
        st, txt = self._get(path)
        return st, json.loads(txt)

    def _post_json(self, path: str, body: dict) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=3.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))

    def test_alerts_html_and_navigation_follow_decoupling_rules(self) -> None:
        for view in ("/index.html", "/lighting.html", "/brightness.html", "/profiles.html", "/alerts.html"):
            st, html = self._get(view)
            self.assertEqual(st, 200)
            self.assertNotIn("<style", html.lower(), f" prohibido <style> en {view}")
            self.assertNotIn("style=", html.lower(), f" prohibido style= inline en {view}")
            self.assertIn('href="/alerts.html"', html, f"Falta enlace a /alerts.html en {view}")
            for req_id in ("deviceStatus", "btnApply", "btnStop", "logBody", "statLeds", "statMaxPwm"):
                self.assertIn(f'id="{req_id}"', html, f"Falta #{req_id} en {view}")

    def test_notify_webhook_process_watch_focus_autoclear_and_ram_safety(self) -> None:
        # 1. Configura una tecla en capa base (ESC = azul) y perfil app_profile (WASD = verde)
        base_pixels = [[0, 0, 0, 0] for _ in range(119)]
        base_pixels[KEY_LED_INDEX["ESC"]] = [10, 80, 255, 255]
        base_pixels[KEY_LED_INDEX["A"]] = [10, 80, 255, 255]
        self._post_json("/api/overlay/apply", {"layer": 0, "pixels": base_pixels, "brightness_mode": "BOOST"})

        # 2. Dispara alerta por webhook (/api/notify) sobre fila F y tecla ESC (#0)
        st, whk = self._post_json(
            "/api/notify",
            {
                "title": "Build completado",
                "message": "Artefacto generado en 12s",
                "severity": "warning",
                "zones": ["f_row"],
                "color": "#ffa500",
                "led_indices": [0],
                "process_name": "acad.exe",
                "hwnd": 5555,
                "auto_clear_on_focus": True,
                "brightness_mode": "BOOST",
            },
        )
        self.assertEqual(st, 200)
        self.assertIsNotNone(whk["active_alert"])
        # La capa alert (300) sobrescribe ESC (#0) y F1 (#1) en ambar, pero preserva A en azul de capa base!
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["ESC"]], RgbaPixel(255, 165, 0, 255))
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["F1"]], RgbaPixel(255, 165, 0, 255))
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["A"]], RgbaPixel(10, 80, 255, 255))

        # 3. Al enfocar la ventana acad.exe (HWND 5555), la alerta con auto_clear_on_focus se limpia sola
        self._post_json(
            "/api/profiles/evaluate",
            {"hwnd": 5555, "pid": 3000, "process_name": "acad.exe", "window_title": "Plano.dwg"},
        )
        st, alerts_after_focus = self._get_json("/api/alerts?processes=0")
        self.assertIsNone(alerts_after_focus["active_alert"])
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["ESC"]], RgbaPixel(10, 80, 255, 255))

        # 4. Vigilancia puntual de PID 4100 (blender.exe): al terminar, activa alerta en RAM
        self._post_json("/api/alerts/config", {"auto_enabled": True})
        st, watch_res = self._post_json(
            "/api/alerts/watch",
            {"action": "add", "pid": 4100, "process_name": "blender.exe", "color": "#00e676", "zones": ["underglow"]},
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(watch_res["watched_targets"]), 1)

        # Termina blender.exe (PID 4100) y sondeamos
        self.fake_procs = [p for p in self.fake_procs if p.pid != 4100]
        st, poll_res = self._post_json("/api/alerts/evaluate", {"action": "poll"})
        self.assertEqual(st, 200)
        self.assertIsNotNone(poll_res["active_alert"])
        ug_idx = LED_REGIONS["underglow"][0]
        self.assertEqual(self.transport.overlay_pixels[0][ug_idx], RgbaPixel(0, 230, 118, 255))

        # 5. Acusar recibo manual (/api/alerts/ack) limpia la capa alert y preserva base (0 EEPROM)
        st, ack_res = self._post_json("/api/alerts/ack", {"reason": "OK"})
        self.assertEqual(st, 200)
        self.assertIsNone(ack_res["active_alert"])
        self.assertEqual(self.transport.overlay_pixels[0][ug_idx], RgbaPixel(0, 0, 0, 0))
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["A"]], RgbaPixel(10, 80, 255, 255))
        self.assertEqual(self.transport.eeprom_saves, 0)


if __name__ == "__main__":
    unittest.main()

