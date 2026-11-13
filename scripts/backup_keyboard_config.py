"""Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del Drop CTRL v2."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.probe_xap_readonly import (
    WinXapChannel,
    enumerate_drop_hid_interfaces,
    format_qmk_version,
    read_config_blob,
)
from src.config import DROP_PID_RUNTIME, XAP_USAGE, XAP_USAGE_PAGE

# Nombres QMK basicos para lectura humana rapida (el backup siempre guarda codigo uint16 exacto)
_BASIC_KEYCODES: dict[int, str] = {
    0x0000: "KC_NO",
    0x0001: "KC_TRNS",
    0x0004: "KC_A",
    0x001B: "KC_X",
    0x001D: "KC_Z",
    0x0028: "KC_ENT",
    0x0029: "KC_ESC",
    0x002A: "KC_BSPC",
    0x002B: "KC_TAB",
    0x002C: "KC_SPC",
    0x0039: "KC_CAPS",
    0x0049: "KC_INS",
    0x004A: "KC_HOME",
    0x004B: "KC_PGUP",
    0x004C: "KC_DEL",
    0x004D: "KC_END",
    0x004E: "KC_PGDN",
    0x004F: "KC_RGHT",
    0x0050: "KC_LEFT",
    0x0051: "KC_DOWN",
    0x0052: "KC_UP",
    0x00E0: "KC_LCTL",
    0x00E1: "KC_LSFT",
    0x00E2: "KC_LALT",
    0x00E3: "KC_LGUI",
    0x00E4: "KC_RCTL",
    0x00E5: "KC_RSFT",
    0x00E6: "KC_RALT",
    0x00E7: "KC_RGUI",
    0x7E00: "RGB_OVERLAY_TOGGLE",
    0x7E01: "SOCD_TOGGLE",
}


def describe_keycode(code: int) -> str:
    """Devuelve etiqueta legible aproximada junto al codigo hex QMK."""
    if code in _BASIC_KEYCODES:
        return _BASIC_KEYCODES[code]
    if 0x0004 <= code <= 0x001D:
        return f"KC_{chr(ord('A') + code - 4)}"
    if 0x001E <= code <= 0x0026:
        return f"KC_{code - 0x1D}"
    if code == 0x0027:
        return "KC_0"
    if 0x003A <= code <= 0x0045:
        return f"KC_F{code - 0x39}"
    if 0x5220 <= code <= 0x523F:
        return f"MO({code & 0x1F})"
    if 0x5260 <= code <= 0x527F:
        return f"TG({code & 0x1F})"
    if 0x52C0 <= code <= 0x52FF:
        return f"TT({code & 0x1F})"
    return f"0x{code:04X}"


def capture_full_backup() -> dict:
    """Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM."""
    interfaces = enumerate_drop_hid_interfaces()
    xap_iface = next(
        (
            d
            for d in interfaces
            if d["pid"] == DROP_PID_RUNTIME
            and d["usage_page"] == XAP_USAGE_PAGE
            and d["usage"] == XAP_USAGE
        ),
        None,
    )
    if not xap_iface:
        raise RuntimeError("No se encontro Drop CTRL v2 conectado en interfaz XAP (PID=0x0009).")

    with WinXapChannel(xap_iface["path"], xap_iface["in_len"]) as chan:
        _, xap_ver = chan.query(0x00, 0x00)
        _, qmk_ver = chan.query(0x01, 0x00)
        _, board_id = chan.query(0x01, 0x02)
        blob = read_config_blob(chan)

        _, kb_caps_raw = chan.query(0x02, 0x01)
        kb_caps = struct.unpack_from("<I", kb_caps_raw, 0)[0]

        _, layer_cnt_raw = chan.query(0x04, 0x02)
        layer_count = layer_cnt_raw[0]

        layout_name = next(iter(blob.get("layouts", {})), "LAYOUT_tkl_ansi")
        physical_keys = blob.get("layouts", {}).get(layout_name, {}).get("layout", [])

        keymap_layers = []
        rgb_layers = []
        for layer in range(layer_count):
            keys_out = []
            for key_idx, item in enumerate(physical_keys):
                row, col = item["matrix"]
                st, kc_raw = chan.query(0x04, 0x03, bytes([layer, row, col]))
                if st != 1 or len(kc_raw) < 2:
                    raise RuntimeError(f"Error leyendo keycode L{layer}({row},{col}): status={st}")
                kc = struct.unpack_from("<H", kc_raw, 0)[0]
                keys_out.append(
                    {
                        "index": key_idx,
                        "matrix": [row, col],
                        "x": item.get("x"),
                        "y": item.get("y"),
                        "keycode": kc,
                        "keycode_hex": f"0x{kc:04X}",
                        "label": describe_keycode(kc),
                    }
                )
            keymap_layers.append({"layer": layer, "keys": keys_out})

            st_l, lr = chan.query(0x02, 0x02, bytes([layer]))
            if st_l == 1 and len(lr) >= 5:
                rgb_layers.append(
                    {
                        "layer": layer,
                        "enable": bool(lr[0]),
                        "mode": lr[1],
                        "hue": lr[2],
                        "sat": lr[3],
                        "val": lr[4],
                    }
                )

        rgb_matrix_global = None
        st_m, cfg_raw = chan.query(0x06, 0x04, bytes([3]))
        if st_m == 1 and len(cfg_raw) >= 7:
            rgb_matrix_global = {
                "enable": bool(cfg_raw[0]),
                "mode": cfg_raw[1],
                "hue": cfg_raw[2],
                "sat": cfg_raw[3],
                "val": cfg_raw[4],
                "speed": cfg_raw[5],
                "flags": cfg_raw[6],
            }

        rgb_overlay = None
        if kb_caps & (1 << 5):
            st_oe, ov_en = chan.query(0x02, 0x05)
            led_count = len(blob.get("rgb_matrix", {}).get("layout", []))
            ov_layers = []
            for layer in range(layer_count):
                st_le, le = chan.query(0x02, 0x07, bytes([layer]))
                leds = []
                for led_idx in range(led_count):
                    st_led, rgba = chan.query(0x02, 0x09, bytes([layer, led_idx]))
                    if st_led == 1 and len(rgba) >= 4:
                        leds.append(
                            {
                                "led": led_idx,
                                "r": rgba[0],
                                "g": rgba[1],
                                "b": rgba[2],
                                "a": rgba[3],
                            }
                        )
                ov_layers.append(
                    {
                        "layer": layer,
                        "enable": bool(le[0]) if (st_le == 1 and le) else False,
                        "leds": leds,
                    }
                )
            rgb_overlay = {
                "enabled": bool(ov_en[0]) if (st_oe == 1 and ov_en) else False,
                "layers": ov_layers,
            }

    return {
        "backup_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "device": {
            "vid": f"0x{xap_iface['vid']:04X}",
            "pid": f"0x{xap_iface['pid']:04X}",
            "version": f"0x{xap_iface['version']:04X}",
            "qmk_identifier": (
                f"0x{struct.unpack_from('<HHHI', board_id, 0)[3]:08x}"
                if len(board_id) >= 10
                else board_id.hex()
            ),
            "xap_version": format_qmk_version(xap_ver),
            "qmk_version": format_qmk_version(qmk_ver),
            "keyboard_capabilities": f"0x{kb_caps:x}",
        },
        "layout_name": layout_name,
        "layer_count": layer_count,
        "keymap_layers": keymap_layers,
        "rgb_matrix_global": rgb_matrix_global,
        "rgb_layers": rgb_layers,
        "rgb_overlay": rgb_overlay,
        "config_blob": blob,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Backup completo de teclas y RGB del Drop CTRL v2")
    parser.add_argument("--out", type=Path, help="Ruta de archivo JSON de salida")
    args = parser.parse_args()

    backup = capture_full_backup()
    qmk_ver = backup["device"]["qmk_version"].replace(".", "_")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = args.out or (PROJECT_ROOT / "profiles" / f"backup_ctrlv2_qmk_{qmk_ver}_{stamp}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(backup, indent=2, ensure_ascii=False), encoding="utf-8")

    layers_summary = [
        f"L{lyr['layer']}({sum(1 for k in lyr['keys'] if k['keycode'] not in (0, 1))} mapeadas)"
        for lyr in backup["keymap_layers"]
    ]
    print(f"[BACKUP OK] {out_path}")
    print(
        f"  QMK={backup['device']['qmk_version']} | Capas={backup['layer_count']} | "
        f"Teclas/capa={len(backup['keymap_layers'][0]['keys'])}"
    )
    print(f"  Resumen capas : {', '.join(layers_summary)}")
    print(f"  RGB global    : {backup['rgb_matrix_global']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
