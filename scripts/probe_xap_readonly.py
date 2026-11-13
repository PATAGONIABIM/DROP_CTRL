"""Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib + ctypes Win32."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Re-exporta utilidades compartidas desde src.xap_hid para compatibilidad hacia atrás.
from src.xap_hid import (  # noqa: E402, F401
    WinXapChannel,
    collect_telemetry,
    enumerate_drop_hid_interfaces,
    format_qmk_version,
    read_config_blob,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sonda read-only XAP para Drop CTRL v2")
    parser.add_argument("--json", action="store_true", help="Imprime salida JSON completa")
    args = parser.parse_args()

    data = collect_telemetry()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0 if data.get("connected") else 2

    if not data.get("connected"):
        print("[DESCONECTADO] No se encontro Drop CTRL v2 en modo XAP.")
        if data.get("bootloader_present"):
            print("  Se detecto el teclado en modo bootloader TinyUF2 (PID=0x0008).")
        return 2

    sec_map = {0: "Locked (0)", 1: "Unlocking (1)", 2: "Unlocked (2)"}
    print("[CONECTADO] Drop CTRL v2 (Sonda Read-Only Python stdlib Win32 HID)")
    print(f"  USB HID      : VID={data['interface']['vid']} PID={data['interface']['pid']} "
          f"Usage={data['interface']['usage_page']}/{data['interface']['usage']}")
    print(f"  Producto     : {data['qmk']['manufacturer']} - {data['qmk']['product']} (QMK ID {data['qmk']['qmk_identifier']})")
    print(f"  XAP / QMK    : XAP {data['xap']['version']} | QMK {data['qmk']['version']} "
          f"| Secure: {sec_map.get(data['xap']['secure_status'], data['xap']['secure_status'])}")
    print(f"  MCU / Driver : {data['config_blob']['processor']} | {data['config_blob']['bootloader']} "
          f"| LEDs={data['config_blob']['led_count']} | max_brightness={data['config_blob']['rgb_max_brightness']}")
    print(f"  KeyboardCaps : {data['keyboard']['capabilities']} | "
          f"RGBOverlay={'SOPORTADO' if data['keyboard']['rgb_overlay_supported'] else 'NO DISPONIBLE (requiere 1.1.0)'}")
    if data["keyboard"]["rgb_overlay_supported"]:
        print(f"  OverlayState : {'ACTIVO' if data['keyboard']['rgb_overlay_enabled'] else 'INACTIVO'}")
    print(f"  RGB Matrix   : {data['lighting']['rgb_matrix']}")
    active_layers = [l for l in data["keyboard"]["rgb_layers"] if l["enable"]]
    print(f"  RGB Layers   : {len(active_layers)} activas -> {active_layers}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
