"""Pruebas unitarias e integracion HTTP/SSE para Etapa 6 (WhatsappMonitor y /api/whatsapp*)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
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

from src.bridge_server import BridgeState, CtrlBridgeServer  # noqa: E402
from src.config import DEFAULT_WHATSAPP_AUMID  # noqa: E402
from src.monitors.whatsapp_monitor import (  # noqa: E402
    WHATSAPP_GREEN_RGBA,
    WhatsappMonitor,
    WhatsappMonitorConfig,
    WhatsappNotificationSnapshot,
    is_whatsapp_window,
    list_whatsapp_handlers_sqlite_ro,
    load_whatsapp_config_store,
    query_whatsapp_sqlite_ro,
    save_whatsapp_config_store,
)
from src.monitors.window_monitor import ForegroundWindowInfo  # noqa: E402
from src.xap_hid import KEY_LED_INDEX, LED_COUNT, LED_REGIONS, CtrlV2XapClient, RgbaPixel  # noqa: E402
from test_xap_hid import FakeXapTransport  # noqa: E402


def _create_synthetic_wpn_db(db_path: Path) -> None:
    """Crea un wpndatabase.db sintetico con payloads secretos para validar privacidad RO."""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE NotificationHandler (
                RecordId INTEGER PRIMARY KEY,
                PrimaryId TEXT NOT NULL,
                HandlerType TEXT
            );
            CREATE TABLE Notification (
                [Order] INTEGER,
                Id INTEGER PRIMARY KEY,
                HandlerId INTEGER NOT NULL,
                ActivityId TEXT,
                Type TEXT,
                Payload BLOB,
                Tag TEXT,
                [Group] TEXT,
                ExpiryTime INTEGER,
                ArrivalTime INTEGER
            );
            """
        )
        conn.execute(
            "INSERT INTO NotificationHandler(RecordId, PrimaryId, HandlerType) VALUES (178, ?, 'app:immersive')",
            (DEFAULT_WHATSAPP_AUMID,),
        )
        conn.execute(
            "INSERT INTO NotificationHandler(RecordId, PrimaryId, HandlerType) VALUES (260, ?, 'app:immersive')",
            ("Microsoft.YourPhone_8wekyb3d8bbwe!YourPhoneNotifications_com.whatsapp.w4b",),
        )
        conn.execute(
            "INSERT INTO NotificationHandler(RecordId, PrimaryId, HandlerType) VALUES (99, ?, 'app:desktop')",
            ("Microsoft.OutlookForWindows!App",),
        )
        secret_xml = b"<toast><visual><binding><text>MENSAJE_CONFIDENCIAL_NO_LEER</text></binding></visual></toast>"
        conn.execute(
            "INSERT INTO Notification([Order], Id, HandlerId, Type, Payload, ArrivalTime) VALUES (1, 101, 178, 'toast', ?, 1000)",
            (secret_xml,),
        )
        conn.execute(
            "INSERT INTO Notification([Order], Id, HandlerId, Type, Payload, ArrivalTime) VALUES (2, 102, 260, 'toast', ?, 1001)",
            (secret_xml,),
        )
        conn.execute(
            "INSERT INTO Notification([Order], Id, HandlerId, Type, Payload, ArrivalTime) VALUES (3, 103, 99, 'toast', ?, 1002)",
            (secret_xml,),
        )
        # Badge / tile no cuentan como toast pendiente
        conn.execute(
            "INSERT INTO Notification([Order], Id, HandlerId, Type, Payload, ArrivalTime) VALUES (4, 104, 178, 'badge', ?, 1003)",
            (secret_xml,),
        )
        conn.commit()
    finally:
        conn.close()


class TestWhatsappPrivacyAndModels(unittest.TestCase):
    def test_window_recognition_handles_desktop_uwp_and_host_frame(self) -> None:
        self.assertTrue(
            is_whatsapp_window(ForegroundWindowInfo(1, 10, "whatsapp.exe", "", "WhatsApp"))
        )
        self.assertTrue(
            is_whatsapp_window(ForegroundWindowInfo(2, 11, "whatsapp.root.exe", "", ""))
        )
        self.assertTrue(
            is_whatsapp_window(
                ForegroundWindowInfo(3, 12, "applicationframehost.exe", "", "WhatsApp")
            )
        )
        self.assertFalse(
            is_whatsapp_window(ForegroundWindowInfo(4, 13, "chrome.exe", "", "WhatsApp Web - Docs"))
        )
        self.assertFalse(
            is_whatsapp_window(ForegroundWindowInfo(5, 14, "notepad.exe", "", "notas.txt"))
        )

    def test_config_validation_pixel_resolution_and_store(self) -> None:
        with self.assertRaises(ValueError):
            WhatsappMonitorConfig(zone_colors={"zona_inexistente": [0, 255, 0, 255]})
        with self.assertRaises(ValueError):
            WhatsappMonitorConfig(led_indices=[999])
        with self.assertRaises(ValueError):
            WhatsappMonitorConfig(backend_mode="ssh_hack")

        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            cfg = load_whatsapp_config_store(pdir)
            self.assertFalse(cfg.auto_enabled)
            self.assertEqual(cfg.aumid, DEFAULT_WHATSAPP_AUMID)

            custom = WhatsappMonitorConfig(
                auto_enabled=True,
                backend_mode="auto",
                zone_colors={"indicators": [37, 211, 102, 255]},
                led_indices=[0],
                led_color=[0, 230, 118, 255],
            )
            saved_path = save_whatsapp_config_store(custom, pdir)
            raw_txt = saved_path.read_text(encoding="utf-8")
            self.assertNotIn("Payload", raw_txt)
            self.assertNotIn("notification_ids", raw_txt)

            pixels = custom.resolve_pixels()
            self.assertEqual(len(pixels), LED_COUNT)
            for idx in LED_REGIONS["indicators"]:
                self.assertEqual(pixels[idx], RgbaPixel(37, 211, 102, 255))
            self.assertEqual(pixels[0], RgbaPixel(0, 230, 118, 255))

    def test_sqlite_readonly_queries_only_metadata_and_never_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "wpndatabase.db"
            _create_synthetic_wpn_db(db_path)

            handlers = list_whatsapp_handlers_sqlite_ro(db_path)
            self.assertEqual(len(handlers), 2)
            self.assertEqual(handlers[0]["aumid"], DEFAULT_WHATSAPP_AUMID)

            snap_all = query_whatsapp_sqlite_ro(
                DEFAULT_WHATSAPP_AUMID, include_any_whatsapp=True, db_path=db_path
            )
            self.assertTrue(snap_all.ok)
            self.assertEqual(snap_all.backend, "sqlite_ro")
            self.assertEqual(snap_all.unread_count, 2)
            self.assertEqual(snap_all.notification_ids, (101, 102))
            self.assertEqual(snap_all.total_system_toasts, 3)
            serialized = json.dumps(snap_all.to_dict())
            self.assertNotIn("MENSAJE_CONFIDENCIAL_NO_LEER", serialized)

            snap_exact = query_whatsapp_sqlite_ro(
                DEFAULT_WHATSAPP_AUMID, include_any_whatsapp=False, db_path=db_path
            )
            self.assertEqual(snap_exact.unread_count, 1)
            self.assertEqual(snap_exact.notification_ids, (101,))


class TestWhatsappMonitorFallbackAndLifecycle(unittest.TestCase):
    def test_winrt_primary_antispam_new_id_and_fallback_to_sqlite_ro(self) -> None:
        events: list[dict] = []
        winrt_state = {
            "snapshot": WhatsappNotificationSnapshot(
                backend="winrt",
                access_status="Allowed",
                unread_count=2,
                notification_ids=(501, 502),
                matched_aumids=(DEFAULT_WHATSAPP_AUMID,),
                total_system_toasts=3,
            )
        }
        sqlite_state = {
            "snapshot": WhatsappNotificationSnapshot(
                backend="sqlite_ro",
                access_status="SQLiteRO",
                unread_count=1,
                notification_ids=(601,),
                matched_aumids=(DEFAULT_WHATSAPP_AUMID,),
                total_system_toasts=2,
            )
        }
        cfg = WhatsappMonitorConfig(auto_enabled=True, backend_mode="auto")
        mon = WhatsappMonitor(
            events.append,
            winrt_provider=lambda *_args: winrt_state["snapshot"],
            sqlite_provider=lambda *_args: sqlite_state["snapshot"],
        )

        # 1. Detecta 501 y 502 via WinRT primario
        res1 = mon.sample_once(cfg)
        self.assertTrue(res1["changed"])
        self.assertTrue(res1["pending"])
        self.assertEqual(res1["unread_count"], 2)
        self.assertEqual(res1["backend_active"], "winrt")
        self.assertEqual(events[-1]["event"], "triggered")

        # 2. Usuario marca visto / enfoca WhatsApp: 501 y 502 pasan a seen_ids
        clr = mon.mark_seen_and_clear(reason="WhatsApp enfocado")
        self.assertTrue(clr["changed"])
        self.assertFalse(clr["pending"])
        self.assertEqual(events[-1]["event"], "cleared")

        # 3. Mismos IDs siguen en Action Center: NO debe re-disparar LED (anti-spam)
        res2 = mon.sample_once(cfg)
        self.assertFalse(res2["changed"])
        self.assertFalse(res2["pending"])

        # 4. WinRT es denegado -> cae automaticamente a SQLite RO y detecta ID nuevo 601
        winrt_state["snapshot"] = WhatsappNotificationSnapshot(
            backend="winrt",
            access_status="DeniedByUser",
            unread_count=0,
            error="WinRT DeniedByUser",
        )
        res3 = mon.sample_once(cfg)
        self.assertTrue(res3["changed"])
        self.assertTrue(res3["pending"])
        self.assertEqual(res3["backend_active"], "sqlite_ro_fallback")
        self.assertEqual(res3["winrt_access_status"], "DeniedByUser")
        self.assertEqual(res3["active_notification_ids"], [601])

        # 5. Cuando Action Center limpia notificaciones -> cleared automatico
        sqlite_state["snapshot"] = WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="SQLiteRO",
            unread_count=0,
            notification_ids=(),
            total_system_toasts=1,
        )
        res4 = mon.sample_once(cfg)
        self.assertTrue(res4["changed"])
        self.assertFalse(res4["pending"])
        self.assertEqual(events[-1]["event"], "cleared")


class TestStage6HttpAndCompositorIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.profiles_dir = Path(self._tmp.name)
        self.transport = FakeXapTransport()
        self.fake_winrt = WhatsappNotificationSnapshot(
            backend="winrt",
            access_status="DeniedByUser",
            unread_count=0,
            error="Access denied in headless test",
        )
        self.fake_sqlite = WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="SQLiteRO",
            unread_count=0,
            notification_ids=(),
            matched_aumids=(),
            total_system_toasts=0,
        )
        self.fake_handlers = [
            {
                "record_id": 178,
                "aumid": DEFAULT_WHATSAPP_AUMID,
                "handler_type": "app:immersive",
            }
        ]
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
            whatsapp_winrt_provider=lambda *_args: self.fake_winrt,
            whatsapp_sqlite_provider=lambda *_args: self.fake_sqlite,
            whatsapp_handlers_provider=lambda: list(self.fake_handlers),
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

    def test_whatsapp_html_and_all_six_views_follow_decoupling_rules(self) -> None:
        views = (
            "/index.html",
            "/lighting.html",
            "/brightness.html",
            "/profiles.html",
            "/alerts.html",
            "/whatsapp.html",
        )
        for view in views:
            st, html = self._get(view)
            self.assertEqual(st, 200)
            self.assertNotIn("<style", html.lower(), f"Prohibido <style> en {view}")
            self.assertNotIn("style=", html.lower(), f"Prohibido style= inline en {view}")
            self.assertIn('href="/whatsapp.html"', html, f"Falta enlace a /whatsapp.html en {view}")
            for req_id in ("deviceStatus", "btnApply", "btnStop", "logBody", "statLeds", "statMaxPwm"):
                self.assertIn(f'id="{req_id}"', html, f"Falta #{req_id} en {view}")
        _, wa_html = self._get("/whatsapp.html")
        self.assertIn("initWhatsappPage", wa_html)

    def test_priority_400_fallback_sqlite_focus_autoclear_and_zero_eeprom(self) -> None:
        # 1. Capa base (100): ESC (#0) y A (#58) en azul
        base_pixels = [[0, 0, 0, 0] for _ in range(LED_COUNT)]
        base_pixels[KEY_LED_INDEX["ESC"]] = [10, 80, 255, 255]
        base_pixels[KEY_LED_INDEX["A"]] = [10, 80, 255, 255]
        self._post_json(
            "/api/overlay/apply",
            {"layer": 0, "pixels": base_pixels, "brightness_mode": "BOOST"},
        )

        # 2. Capa alert (300): fila F1 e indicadores (CAPS) en rojo
        self._post_json(
            "/api/notify",
            {
                "title": "Compilacion critica",
                "message": "Esperando revision",
                "severity": "error",
                "zones": ["f_row", "indicators"],
                "color": "#ff3b30",
                "auto_clear_on_focus": False,
                "brightness_mode": "BOOST",
            },
        )
        caps_idx = LED_REGIONS["indicators"][0]
        f1_idx = KEY_LED_INDEX["F1"]
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(255, 59, 48, 255))

        # 3. Capa whatsapp (400): llega aviso por fallback SQLite RO cuando WinRT esta negado
        self.fake_sqlite = WhatsappNotificationSnapshot(
            backend="sqlite_ro",
            access_status="SQLiteRO",
            unread_count=1,
            notification_ids=(777,),
            matched_aumids=(DEFAULT_WHATSAPP_AUMID,),
            total_system_toasts=1,
        )
        self._post_json(
            "/api/whatsapp/config",
            {
                "auto_enabled": True,
                "backend_mode": "auto",
                "auto_clear_on_focus": True,
                "zone_colors": {
                    "indicators": list(WHATSAPP_GREEN_RGBA),
                    "underglow": list(WHATSAPP_GREEN_RGBA),
                },
            },
        )
        st, poll_res = self._post_json("/api/whatsapp/evaluate", {"action": "poll"})
        self.assertEqual(st, 200)
        self.assertTrue(poll_res["runtime"]["pending"])
        self.assertEqual(poll_res["runtime"]["backend_active"], "sqlite_ro_fallback")
        self.assertTrue(poll_res["layer"]["enabled"])
        self.assertEqual(poll_res["layer"]["priority"], 400)

        # Prioridad 400 gana sobre alert (300) en CAPS y preserva F1 (alert) + A (base)!
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(37, 211, 102, 255))
        self.assertEqual(self.transport.overlay_pixels[0][f1_idx], RgbaPixel(255, 59, 48, 255))
        self.assertEqual(self.transport.overlay_pixels[0][KEY_LED_INDEX["A"]], RgbaPixel(10, 80, 255, 255))

        # 4. Enfocar WhatsApp.exe despeja automaticamente la capa whatsapp y restaura CAPS rojo (alert)
        self._post_json(
            "/api/profiles/evaluate",
            {"process_name": "WhatsApp.exe", "window_title": "WhatsApp"},
        )
        _, wa_after_focus = self._get_json("/api/whatsapp?handlers=1")
        self.assertFalse(wa_after_focus["runtime"]["pending"])
        self.assertFalse(wa_after_focus["layer"]["enabled"])
        self.assertEqual(wa_after_focus["privacy_mode"], "metadata_only")
        self.assertEqual(len(wa_after_focus["handlers"]), 1)
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(255, 59, 48, 255))

        # 5. Simulacion visual manual + ack manual + 0 escrituras EEPROM
        st_sim, sim_res = self._post_json(
            "/api/whatsapp/evaluate",
            {"action": "test_visual", "count": 2, "require_device": True},
        )
        self.assertEqual(st_sim, 200)
        self.assertTrue(sim_res["runtime"]["pending"])
        self.assertGreater(sim_res["tx_packets"], 0)
        self.assertEqual(self.transport.overlay_pixels[0][caps_idx], RgbaPixel(37, 211, 102, 255))

        st_ack, ack_res = self._post_json(
            "/api/whatsapp/ack",
            {"reason": "Ack manual en prueba HTTP", "require_device": True},
        )
        self.assertEqual(st_ack, 200)
        self.assertFalse(ack_res["runtime"]["pending"])
        self.assertEqual(self.transport.eeprom_saves, 0)


if __name__ == "__main__":
    unittest.main()
